import os
import tempfile
import unittest
from pathlib import Path
from threading import Thread
from unittest.mock import patch
from http.server import ThreadingHTTPServer
from urllib.request import Request, urlopen
import json

from tutor.main_rag import TutorAnswer
from tutor.steps_tutor import Routing

TEXTBOOK = Routing("textbook", (), "只問觀念")
COMPUTE = Routing("compute", ("manual-differentiation",), "有一個導數要算")


class WebAppTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        os.environ["CALCULUS_TUTOR_DB"] = str(Path(self.tempdir.name) / "test.db")
        # 匯入放在環境變數之後，測試不碰正式資料庫。
        import importlib
        import web_app

        self.app = importlib.reload(web_app)
        # 預設把分流固定為「純 RAG」，測試不連到真的 Ollama；需要計算的測試再自行替換
        route_patch = patch.object(self.app, "call_route", return_value=TEXTBOOK)
        self.route = route_patch.start()
        self.addCleanup(route_patch.stop)
        with self.app.connect_db() as conn:
            conn.executescript("""
                CREATE TABLE users (user_id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL, email TEXT UNIQUE, created_at DATETIME DEFAULT CURRENT_TIMESTAMP);
                CREATE TABLE conversations (conversation_id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, title TEXT, created_at DATETIME DEFAULT CURRENT_TIMESTAMP);
                CREATE TABLE qa_records (record_id INTEGER PRIMARY KEY AUTOINCREMENT, conversation_id INTEGER NOT NULL, material_id INTEGER, question TEXT NOT NULL, answer TEXT, created_at DATETIME DEFAULT CURRENT_TIMESTAMP);
            """)
        self.app.initialize_database()
        user = self.app.login_or_register("測試學生")
        self.conv_id = self.app.get_conversations(user["user_id"])[0]["conversation_id"]
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), self.app.AppHandler)
        self.server_thread = Thread(target=self.server.serve_forever, daemon=True)
        self.server_thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.server_thread.join()
        os.environ.pop("CALCULUS_TUTOR_DB", None)
        self.tempdir.cleanup()

    def test_ollama_answer_is_saved(self):
        with patch.object(self.app, "call_ollama", return_value=TutorAnswer("這是真實回答", ())):
            result = self.app.answer_question(self.conv_id, "什麼是極限？")
        self.assertEqual(result["source"], "ollama")
        self.assertEqual(self.app.get_history(self.conv_id)[0]["answer"], "這是真實回答")

    def test_unavailable_ollama_uses_marked_demo(self):
        from urllib.error import URLError
        with patch.object(self.app, "call_ollama", side_effect=URLError("refused")):
            result = self.app.answer_question(self.conv_id, "測試問題")
        self.assertEqual(result["source"], "demo")
        self.assertIn("無法連線", result["notice"])
        self.assertEqual(self.app.get_history(self.conv_id)[0]["answer_source"], "demo")

    def test_missing_vector_database_message_is_shown(self):
        error = RuntimeError("向量資料庫不存在，請先執行 python -m ingestion.build_vector_db")
        with patch.object(self.app, "call_ollama", side_effect=error):
            result = self.app.answer_question(self.conv_id, "測試問題")
        self.assertEqual(result["source"], "demo")
        self.assertIn("build_vector_db", result["notice"])

    def test_sources_are_returned_and_kept_in_history(self):
        sources = ({"number": 1, "type": "教材", "label": "6.8 L'Hospital's Rule", "chunk_id": "c1"},)
        with patch.object(self.app, "call_ollama", return_value=TutorAnswer("答［1］", sources)):
            result = self.app.answer_question(self.conv_id, "羅必達法則？")
        self.assertEqual(result["sources"], list(sources))
        self.assertEqual(self.app.get_history(self.conv_id)[0]["sources"], list(sources))

    def _get(self, path):
        from urllib.error import HTTPError
        try:
            with urlopen(f"http://127.0.0.1:{self.server.server_port}{path}") as response:
                return response.status, json.loads(response.read().decode())
        except HTTPError as error:
            return error.code, json.loads(error.read().decode())

    def test_clicking_a_source_returns_the_text_the_model_saw(self):
        sources = ({"number": 1, "section": "6.8", "title": "L'Hospital's Rule",
                    "label": "6.8 L'Hospital's Rule"},)
        passages = ({"number": 1, "chunk_id": "chunk-000001", "label": "6.8 L'Hospital's Rule | A",
                     "text": "Concept A."},
                    {"number": 1, "chunk_id": "chunk-000002", "label": "6.8 L'Hospital's Rule | B",
                     "text": "Concept B."})
        with patch.object(self.app, "call_ollama",
                          return_value=TutorAnswer("答［1］", sources, passages)):
            result = self.app.answer_question(self.conv_id, "羅必達法則？")
        record_id = result["record_id"]
        self.assertEqual(self.app.get_history(self.conv_id)[0]["record_id"], record_id)
        self.assertNotIn("passages", self.app.get_history(self.conv_id)[0])

        status, body = self._get(f"/api/passages?record={record_id}&number=1")

        self.assertEqual(status, 200)
        self.assertEqual([p["text"] for p in body["passages"]], ["Concept A.", "Concept B."])
        self.assertEqual(body["passages"][0]["label"], "6.8 L'Hospital's Rule | A")

    def test_record_without_saved_text_returns_an_empty_list(self):
        with patch.object(self.app, "call_ollama", return_value=TutorAnswer("答", ())):
            record_id = self.app.answer_question(self.conv_id, "舊格式？")["record_id"]

        status, body = self._get(f"/api/passages?record={record_id}&number=1")

        self.assertEqual((status, body["passages"]), (200, []))

    def test_passages_request_is_validated(self):
        for query in ("", "?record=abc&number=1", "?record=1", "?record=1;drop&number=1"):
            status, body = self._get("/api/passages" + query)
            self.assertEqual(status, 400, query)
            self.assertIn("error", body)
        status, _ = self._get("/api/passages?record=999999&number=1")
        self.assertEqual(status, 404)

    def test_demo_answer_has_no_sources(self):
        from urllib.error import URLError
        with patch.object(self.app, "call_ollama", side_effect=URLError("refused")):
            result = self.app.answer_question(self.conv_id, "測試問題")
        self.assertEqual(result["sources"], [])
        self.assertEqual(self.app.get_history(self.conv_id)[0]["sources"], [])

    def test_blank_question_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "不可空白"):
            self.app.answer_question(self.conv_id, "   ")

    def test_http_chat_and_history_endpoints(self):
        base_url = f"http://127.0.0.1:{self.server.server_port}"
        request = Request(
            base_url + "/api/chat",
            data=json.dumps({"question": "HTTP 測試", "conversation_id": self.conv_id}).encode(),
            headers={"Content-Type": "application/json"},
        )
        with patch.object(self.app, "call_ollama", return_value=TutorAnswer("API 回答", ())):
            with urlopen(request) as response:
                chat = json.loads(response.read().decode())
        with urlopen(f"{base_url}/api/history?conversation_id={self.conv_id}") as response:
            history = json.loads(response.read().decode())
        self.assertEqual(chat["source"], "ollama")
        self.assertEqual(history[-1]["question"], "HTTP 測試")

    def test_default_route_textbook_uses_plain_rag_and_never_computes(self):
        with patch.object(self.app, "call_ollama", return_value=TutorAnswer("觀念回答", ())), \
             patch.object(self.app, "call_steps") as steps:
            result = self.app.answer_question(self.conv_id, "要怎麼解這類積分？")
        self.assertEqual(result["source"], "ollama")
        self.assertEqual(result["mode"], "steps")
        steps.assert_not_called()
        self.route.assert_called_once_with("要怎麼解這類積分？")

    def test_default_route_compute_answers_with_steps_and_sources(self):
        sources = ({"number": 1, "label": "2.5 The Chain Rule"},)
        self.route.return_value = COMPUTE
        with patch.object(self.app, "call_steps", return_value=TutorAnswer("**答案**：1［1］", sources)) as call, \
             patch.object(self.app, "call_ollama") as rag:
            result = self.app.answer_question(self.conv_id, "求導數", think=True)
        self.assertEqual(result["source"], "steps")
        self.assertEqual(result["answer"], "**答案**：1［1］")
        self.assertEqual(result["sources"], list(sources))
        self.assertEqual(call.call_args.args[:2], ("求導數", ("manual-differentiation",)))
        self.assertTrue(call.call_args.args[3])
        rag.assert_not_called()
        self.assertEqual(self.app.get_history(self.conv_id)[-1]["answer_source"], "steps")

    def test_compute_failure_uses_marked_demo_with_notice(self):
        from urllib.error import URLError
        self.route.return_value = COMPUTE
        with patch.object(self.app, "call_steps", side_effect=URLError("refused")):
            result = self.app.answer_question(self.conv_id, "求導數")
        self.assertEqual(result["source"], "demo")
        self.assertIn("無法連線到 Ollama", result["notice"])

    def test_routing_failure_uses_marked_demo_with_notice(self):
        from urllib.error import URLError
        self.route.side_effect = URLError("refused")
        result = self.app.answer_question(self.conv_id, "求導數")
        self.assertEqual(result["source"], "demo")
        self.assertIn("無法連線到 Ollama", result["notice"])

    def test_page_has_sympy_switch_with_tradeoff_label_and_labels_step_answers(self):
        html, js, _ = self._read_frontend()
        self.assertIn('id="sympy-toggle"', html)
        self.assertIn("SymPy 模式", html)
        self.assertIn("計算較快", html)
        self.assertIn("非計算部分錯誤較多", html)
        self.assertIn('mode: sympyToggle.checked ? "engine" : undefined', js)
        self.assertIn('source === "steps"', js)

    def test_http_chat_with_engine_mode_uses_sympy(self):
        base_url = f"http://127.0.0.1:{self.server.server_port}"
        request = Request(
            base_url + "/api/chat",
            data=json.dumps({"question": "求導數", "conversation_id": self.conv_id, "mode": "engine"}).encode(),
            headers={"Content-Type": "application/json"},
        )
        reply = ("**題目理解**：求導數\n\n**答案**：x", [], [], "engine", None)
        with patch.object(self.app, "engine_reply", return_value=reply) as engine, \
             patch.object(self.app, "steps_reply") as steps:
            with urlopen(request) as response:
                chat = json.loads(response.read().decode())
        self.assertEqual(chat["source"], "engine")
        self.assertEqual(chat["mode"], "engine")
        engine.assert_called_once()
        steps.assert_not_called()

    def test_list_items_keep_their_numbers_and_indented_continuation_lines(self):
        _, js, _ = self._read_frontend()
        self.assertIn('<li value="${ordered[1]}">', js)
        self.assertIn("const continuation = list && /^\\s{2,}\\S/.test(line);", js)

    def test_latex_and_newlines_are_sent_and_saved_verbatim(self):
        base_url = f"http://127.0.0.1:{self.server.server_port}"
        question = "請計算：\n\\int_{0}^{1} x^2 \\, dx\n結果為何？"
        request = Request(
            base_url + "/api/chat",
            data=json.dumps({"question": question, "conversation_id": self.conv_id},
                            ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json; charset=utf-8"},
        )
        with patch.object(self.app, "call_ollama", return_value=TutorAnswer("\\(1/3\\)", ())) as call:
            with urlopen(request) as response:
                chat = json.loads(response.read().decode("utf-8"))
        self.assertEqual(call.call_args.args[0], question)
        self.assertEqual(chat["question"], question)
        self.assertEqual(self.app.get_history(self.conv_id)[-1]["question"], question)

    def _read_frontend(self):
        frontend_dir = Path(self.app.FRONTEND_DIR)
        return (
            (frontend_dir / "index.html").read_text(encoding="utf-8"),
            (frontend_dir / "app.js").read_text(encoding="utf-8"),
            (frontend_dir / "styles.css").read_text(encoding="utf-8"),
        )

    def test_page_contains_mathlive_tabbed_keyboard_and_mathjax(self):
        html, js, css = self._read_frontend()
        self.assertIn("<math-field", html)
        self.assertIn('id="question"', html)
        self.assertIn('math-virtual-keyboard-policy="manual"', html)
        self.assertIn('https://unpkg.com/mathlive?module', html)
        self.assertIn('role="tablist"', html)
        self.assertIn('data-tab="calculus"', html)
        self.assertIn('key-panel', html)
        self.assertIn('grid-template-columns', css)
        self.assertIn('grid-auto-flow: column', css)
        self.assertIn(r'\\placeholder{?}', js)
        self.assertIn('selectionMode: "placeholder"', js)
        self.assertIn('input.getValue("latex")', js)
        self.assertIn('placeholder-box', html)
        self.assertIn('textContent =', js)
        self.assertIn('MathJax.typesetPromise', js)
        self.assertIn('renderSources', js)
        self.assertIn('/api/passages', js)

    def test_page_restores_markdown_and_math_block_rendering(self):
        _, js, _ = self._read_frontend()
        self.assertIn("function renderInline(text)", js)
        self.assertIn("function renderMarkdown(markdown)", js)
        self.assertIn("line.match(/^(#{1,6})\\s+(.+)$/)", js)
        self.assertIn("<strong>", js)
        self.assertIn("<blockquote>", js)
        self.assertIn("<pre><code>", js)
        self.assertIn('if (line.trim() === "$$")', js)
        self.assertIn("math.push(line);", js)
        self.assertIn('escapeHtml(math.join("\\n"))', js)

    def test_all_keyboard_buttons_use_named_templates(self):
        import re
        html, js, css = self._read_frontend()
        self.assertNotIn("data-latex=", html)
        self.assertIn("button.dataset.template", js)

        expected_counts = {"basic": 24, "functions": 7, "trig": 13, "calculus": 16}
        for panel, count in expected_counts.items():
            match = re.search(
                rf'<div id="panel-{panel}"[^>]*>(.*?)</div>', html, re.DOTALL
            )
            self.assertIsNotNone(match, f"找不到 panel-{panel}")
            panel_templates = re.findall(r'data-template="([^"]+)"', match.group(1))
            self.assertEqual(len(panel_templates), count, f"panel-{panel} 按鈕數量不符")
            for name in panel_templates:
                has_key = f'"{name}":' in js or f"{name}:" in js
                self.assertTrue(has_key, f"templates 缺少 {name}")

        for template in (
            "digit-0", "times", "lt", "gt", "le", "ge", "power", "fraction",
            "function", "log", "square", "abs",
            "sin", "cos", "tan", "cot", "sec", "csc",
            "arcsin", "arccos", "arctan", "arccot", "arcsec", "arccsc", "pi",
            "limit", "limit-right", "limit-left", "infinity",
            "derivative", "derivative-var", "higher-derivative", "partial-derivative",
            "indefinite-integral", "indefinite-integral-var", "integral", "sum",
            "leibniz-derivative", "lagrange-derivative", "differential", "sequence-term",
        ):
            self.assertIn(f'data-template="{template}"', html)

        self.assertIn('selectionMode: "placeholder"', js)
        self.assertIn(r'power: "x^{\\placeholder{?}}"', js)
        self.assertIn(r'square: "^{2}"', js)
        self.assertIn(r'abs: "\\left|\\placeholder{?}\\right|"', js)
        self.assertIn(r'arccot: "\\operatorname{arccot}(\\placeholder{?})"', js)
        self.assertIn(r'"limit-right": "\\lim_{\\placeholder{?}\\to\\placeholder{?}^{+}} \\placeholder{?}"', js)
        self.assertIn(r'integral: "\\int_{\\placeholder{?}}^{\\placeholder{?}} \\placeholder{?} \\, d\\placeholder{?}"', js)
        self.assertIn(r'sum: "\\sum_{\\placeholder{?}=\\placeholder{?}}^{\\placeholder{?}} \\placeholder{?}"', js)
        self.assertIn("background: #fff;\n  color: #000;", css)
        self.assertIn("math-field::part(virtual-keyboard-toggle)", css)
        self.assertIn("math-field::part(menu-toggle)", css)
        self.assertNotIn("background:linear-gradient", css)

    def test_ocr_results_fill_visual_math_field(self):
        html, js, _ = self._read_frontend()
        self.assertNotIn('id="ocr-text-input"', html)
        self.assertIn("function ocrTextToMathLive(text)", js)
        self.assertIn("const value = data.latex || (data.text ? ocrTextToMathLive(data.text) : \"\");", js)
        self.assertIn("input.setValue(value);", js)


if __name__ == "__main__":
    unittest.main()
