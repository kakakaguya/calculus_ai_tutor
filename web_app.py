"""簡易網頁問答介面（含使用者登入與對話管理）。

啟動：python web_app.py
開啟：http://127.0.0.1:8000
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import threading
from collections.abc import Generator
from contextlib import contextmanager
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from urllib.parse import urlparse, parse_qs

from tutor.concept_topics import OPERATION_TOPICS, RULE_TOPICS
from tutor.glossary import Glossary, load_glossary


BASE_DIR = Path(__file__).resolve().parent
DB_PATH = Path(os.environ.get("CALCULUS_TUTOR_DB", BASE_DIR / "database" / "calculus_tutor.db"))
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434/api/chat")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "qwen3:8b")
OLLAMA_VISION_MODEL = os.environ.get("OLLAMA_VISION_MODEL", "qwen2.5vl:7b")
# 和 tutor.main_rag、mathcore.llm.client 相同：不同的 num_ctx 會讓 Ollama 重新載入整個模型
NUM_CTX = int(os.environ.get("OLLAMA_NUM_CTX", "8192"))


@contextmanager
def connect_db() -> Generator[sqlite3.Connection, None, None]:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def initialize_database() -> None:
    with connect_db() as conn:
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(qa_records)")}
        if "answer_source" not in columns:
            conn.execute("ALTER TABLE qa_records ADD COLUMN answer_source TEXT NOT NULL DEFAULT 'ollama'")
        if "sources" not in columns:
            conn.execute("ALTER TABLE qa_records ADD COLUMN sources TEXT NOT NULL DEFAULT '[]'")
        if "passages" not in columns:
            # 回答當時送給模型的教材原文。重新切塊後 chunk id 會改變，所以存原文而不是 id
            conn.execute("ALTER TABLE qa_records ADD COLUMN passages TEXT NOT NULL DEFAULT '[]'")
        if "tags" not in columns:
            conn.execute("ALTER TABLE qa_records ADD COLUMN tags TEXT NOT NULL DEFAULT '[]'")
        conn.execute(
            "CREATE TABLE IF NOT EXISTS user_profiles ("
            "user_id INTEGER PRIMARY KEY, level TEXT NOT NULL, summary TEXT NOT NULL DEFAULT '', "
            "strengths TEXT NOT NULL DEFAULT '[]', weaknesses TEXT NOT NULL DEFAULT '[]', "
            "recommendations TEXT NOT NULL DEFAULT '[]', analyzed_count INTEGER NOT NULL DEFAULT 0, "
            "updated_at TEXT DEFAULT CURRENT_TIMESTAMP)"
        )
        conn.execute(
            "CREATE TABLE IF NOT EXISTS user_concepts ("
            "user_id INTEGER NOT NULL, term TEXT NOT NULL, "
            "ask_count INTEGER NOT NULL DEFAULT 1, "
            "last_asked TEXT DEFAULT CURRENT_TIMESTAMP, "
            "PRIMARY KEY (user_id, term))"
        )


# --- 資料庫操作：使用者與對話 ---

def login_or_register(username: str) -> dict:
    with connect_db() as conn:
        user = conn.execute("SELECT user_id, username FROM users WHERE username = ?", (username,)).fetchone()
        if user:
            return dict(user)
        # 不存在則註冊並建立第一筆對話
        cursor = conn.execute("INSERT INTO users (username) VALUES (?)", (username,))
        user_id = cursor.lastrowid
        conn.execute("INSERT INTO conversations (user_id, title) VALUES (?, ?)", (user_id, "新對話"))
        return {"user_id": user_id, "username": username}

def get_conversations(user_id: int) -> list[dict]:
    with connect_db() as conn:
        rows = conn.execute(
            "SELECT conversation_id, title FROM conversations WHERE user_id = ? ORDER BY conversation_id DESC",
            (user_id,)
        ).fetchall()
        return [dict(row) for row in rows]

def create_conversation(user_id: int, title: str) -> dict:
    with connect_db() as conn:
        cursor = conn.execute("INSERT INTO conversations (user_id, title) VALUES (?, ?)", (user_id, title))
        return {"conversation_id": cursor.lastrowid, "title": title}

# --- 資料庫操作：問答紀錄 ---

def get_history(conversation_id: int, limit: int | None = None) -> list[dict]:
    with connect_db() as conn:
        sql = (
            "SELECT record_id, question, answer, answer_source, sources, tags, created_at FROM qa_records "
            "WHERE conversation_id = ? ORDER BY record_id DESC"
        )
        params: list[object] = [conversation_id]
        if limit is not None:
            sql += " LIMIT ?"
            params.append(limit)
        rows = list(conn.execute(sql, params))
    rows.reverse()
    return [
        {**dict(row), "sources": parse_sources(row["sources"]), "tags": parse_tags(row["tags"])}
        for row in rows
    ]

def _parse_json_list(raw: str | None) -> list:
    try:
        items = json.loads(raw or "[]")
    except json.JSONDecodeError:
        return []
    return items if isinstance(items, list) else []


def parse_sources(raw: str | None) -> list[dict]:
    return _parse_json_list(raw)


def parse_tags(raw: str | None) -> list[str]:
    return [str(tag) for tag in _parse_json_list(raw)]


def save_record(conversation_id: int, question: str, answer: str, source: str,
                sources: list[dict], passages: list[dict] | None = None,
                tags: list[str] | None = None) -> int:
    with connect_db() as conn:
        cursor = conn.execute(
            "INSERT INTO qa_records (conversation_id, question, answer, answer_source, sources, "
            "passages, tags) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (conversation_id, question, answer, source,
             json.dumps(sources, ensure_ascii=False),
             json.dumps(passages or [], ensure_ascii=False),
             json.dumps(tags or [], ensure_ascii=False)),
        )
        return int(cursor.lastrowid)


def get_passages(record_id: int, number: int) -> list[dict] | None:
    """某則回答第 number 個來源的教材原文；找不到這則回答時回傳 None。"""
    with connect_db() as conn:
        row = conn.execute(
            "SELECT passages FROM qa_records WHERE record_id = ?", (record_id,)
        ).fetchone()
    if row is None:
        return None
    return [{"label": p.get("label", ""), "text": p.get("text", "")}
            for p in parse_sources(row["passages"])
            if isinstance(p, dict) and p.get("number") == number]


# --- 學習程度判斷 ---

LEVELS = ("初學", "中級", "進階")
MIN_QUESTIONS = 3      # 至少問幾題才開始分析
REFRESH_EVERY = 5      # 每新增幾題自動重新分析
_analyzing: set[int] = set()
_analyzing_lock = threading.Lock()


def user_id_of(conversation_id: int) -> int | None:
    with connect_db() as conn:
        row = conn.execute("SELECT user_id FROM conversations WHERE conversation_id = ?", (conversation_id,)).fetchone()
    return row["user_id"] if row else None


def count_questions(user_id: int) -> int:
    with connect_db() as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS n FROM qa_records q JOIN conversations c ON c.conversation_id = q.conversation_id "
            "WHERE c.user_id = ?", (user_id,)
        ).fetchone()
    return row["n"]


def recent_questions(user_id: int, limit: int = 30) -> list[str]:
    with connect_db() as conn:
        rows = conn.execute(
            "SELECT q.question FROM qa_records q JOIN conversations c ON c.conversation_id = q.conversation_id "
            "WHERE c.user_id = ? ORDER BY q.record_id DESC LIMIT ?", (user_id, limit)
        ).fetchall()
    return [row["question"] for row in reversed(rows)]


def get_profile(user_id: int) -> dict | None:
    with connect_db() as conn:
        row = conn.execute("SELECT * FROM user_profiles WHERE user_id = ?", (user_id,)).fetchone()
    if not row:
        return None
    profile = dict(row)
    for key in ("strengths", "weaknesses", "recommendations"):
        profile[key] = parse_sources(profile[key])
    return profile


def profile_status(user_id: int) -> dict:
    total = count_questions(user_id)
    profile = get_profile(user_id)
    if profile:
        profile["question_count"] = total
        return profile
    if total < MIN_QUESTIONS:
        return {"level": None, "message": f"目前累積 {total} 題，至少需要 {MIN_QUESTIONS} 題才能分析。"}
    return {"level": None, "message": "已有足夠提問，請按「重新分析」產生報告。"}


def ollama_json(system: str, prompt: str) -> dict:
    body = json.dumps({
        "model": OLLAMA_MODEL, "stream": False, "think": False, "format": "json",
        "options": {"temperature": 0.2, "num_ctx": NUM_CTX},
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
    }).encode("utf-8")
    request = Request(OLLAMA_URL, data=body, headers={"Content-Type": "application/json"})
    with urlopen(request, timeout=180) as response:
        text = json.loads(response.read().decode("utf-8"))["message"]["content"]
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
    return json.loads(text)


def ocr_image(image_base64: str) -> dict:
    """呼叫 Ollama 視覺模型辨識圖片中的微積分題目與 LaTeX 公式。"""
    if "," in image_base64:
        image_base64 = image_base64.split(",", 1)[1]

    prompt = (
        "你是一個精準的數學題目 OCR 轉錄員。請辨識圖片中的微積分題目或數學公式。\n"
        "嚴格遵守以下規則：\n"
        "1. 不要計算答案、化簡或給出解題步驟，只忠實轉錄圖片內容。\n"
        "2. 輸出 JSON 格式，包含兩個欄位：\n"
        '   - "text"：完整題目文字（含中文或英文敘述，行內數學公式請用 $...$ 包起來）。\n'
        '   - "latex"：如果圖片中只有單純的數學式（沒有文字敘述），請填入純 LaTeX（不含 $ 符號）；如果有文字敘述，此欄留空字串 ""。'
    )
    body = json.dumps({
        "model": OLLAMA_VISION_MODEL,
        "stream": False,
        "format": "json",
        "options": {"temperature": 0.1, "num_ctx": NUM_CTX},
        "messages": [
            {"role": "user", "content": prompt, "images": [image_base64]}
        ],
    }).encode("utf-8")

    request = Request(OLLAMA_URL, data=body, headers={"Content-Type": "application/json"})
    with urlopen(request, timeout=180) as response:
        content = json.loads(response.read().decode("utf-8"))["message"]["content"]
    result = json.loads(content)
    return {
        "text": str(result.get("text", "")).strip(),
        "latex": str(result.get("latex", "")).strip(),
    }

def analyze_profile(user_id: int) -> dict | None:
    questions = recent_questions(user_id)
    if len(questions) < MIN_QUESTIONS:
        return None
    listing = "\n".join(f"{i}. {q}" for i, q in enumerate(questions, 1))
    prompt = (
        f"以下是一位學生依時間順序問過的微積分問題（可能含 LaTeX）：\n{listing}\n\n"
        "請輸出 JSON，欄位如下：\n"
        "- level：只能是「初學」「中級」「進階」其中之一\n"
        "- summary：50 字內的程度描述\n"
        "- strengths：學生看起來掌握較好的主題（陣列，最多 3 項）\n"
        "- weaknesses：學生看起來觀念不清或反覆發問的主題（陣列，最多 3 項）\n"
        "- recommendations：建議複習的微積分章節或主題（陣列，最多 3 項）\n"
        "判斷依據：問題的基礎程度、是否反覆問同類概念、是否涉及進階技巧。"
    )
    result = ollama_json("你是微積分教學評估專家，根據學生的提問紀錄判斷其學習程度。只輸出 JSON。", prompt)
    level = result.get("level")
    if level not in LEVELS:
        raise ValueError(f"模型回傳了無效的程度：{level}")

    def as_list(value: object) -> list[str]:
        return [str(item) for item in value][:3] if isinstance(value, list) else []

    with connect_db() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO user_profiles "
            "(user_id, level, summary, strengths, weaknesses, recommendations, analyzed_count, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)",
            (user_id, level, str(result.get("summary", "")),
             json.dumps(as_list(result.get("strengths")), ensure_ascii=False),
             json.dumps(as_list(result.get("weaknesses")), ensure_ascii=False),
             json.dumps(as_list(result.get("recommendations")), ensure_ascii=False),
             count_questions(user_id)),
        )
    return get_profile(user_id)


def maybe_refresh_profile(user_id: int) -> None:
    """提問數累積到門檻時，在背景重新分析（不拖慢回答）。"""
    total = count_questions(user_id)
    profile = get_profile(user_id)
    due = total >= MIN_QUESTIONS if profile is None else total - profile["analyzed_count"] >= REFRESH_EVERY
    if not due:
        return
    with _analyzing_lock:
        if user_id in _analyzing:
            return
        _analyzing.add(user_id)

    def worker() -> None:
        try:
            analyze_profile(user_id)
        except Exception as error:
            print("[profile] 分析失敗：", error)
        finally:
            with _analyzing_lock:
                _analyzing.discard(user_id)

    threading.Thread(target=worker, daemon=True).start()


@lru_cache(maxsize=1)
def _topic_glossary() -> Glossary:
    """以 concept_topics.py 的中文主題建立固定詞表；另外遮罩「微積分」，避免被誤拆出「積分」。"""
    topics = {zh: zh for _, zh in (*RULE_TOPICS.values(), *OPERATION_TOPICS.values())}
    topics.setdefault("微積分", "")
    return Glossary(topics)


def track_question_concepts(user_id: int | None, question: str) -> list[str]:
    """抽取問題中的專有名詞與標準觀念標籤，並累計使用者的專有名詞提問次數。"""
    glossary_terms = [term for term, _ in load_glossary().matches(question)]
    if user_id and glossary_terms:
        with connect_db() as conn:
            conn.executemany(
                "INSERT INTO user_concepts (user_id, term, ask_count) VALUES (?, ?, 1) "
                "ON CONFLICT(user_id, term) DO UPDATE SET "
                "ask_count = ask_count + 1, last_asked = CURRENT_TIMESTAMP",
                [(user_id, term) for term in glossary_terms],
            )
    topic_tags = [zh for _, zh in _topic_glossary().matches(question) if zh]
    return list(dict.fromkeys([*glossary_terms, *topic_tags]))


def get_repeated_concepts(user_id: int | None, min_count: int = 2) -> list[str]:
    """查詢該使用者累計提問至少 min_count 次的專有名詞（最多 5 個）。"""
    if not user_id:
        return []
    with connect_db() as conn:
        rows = conn.execute(
            "SELECT term FROM user_concepts WHERE user_id = ? AND ask_count >= ? "
            "ORDER BY ask_count DESC, last_asked DESC LIMIT 5",
            (user_id, min_count),
        ).fetchall()
    return [row["term"] for row in rows]


def build_level_hint(profile: dict | None, repeated_terms: list[str] | tuple[str, ...] = ()) -> str:
    tone_map = {
        "初學": "學生是初學者：用淺顯的語言，先講直觀概念再給公式，步驟拆細，避免跳步。",
        "中級": "學生是中級程度：簡要帶過基本概念，重點放在解題步驟與常見錯誤。",
        "進階": "學生是進階程度：直接切入重點，可使用嚴謹推導，並補充延伸或更一般化的觀點。",
    }
    parts: list[str] = []
    if profile and profile.get("level") in tone_map:
        parts.append(tone_map[profile["level"]])
        if profile.get("summary"):
            parts.append(f"學生近期學習狀況摘要：{profile['summary']}。")
        if profile.get("weaknesses"):
            parts.append("學生較弱的主題：" + "、".join(profile["weaknesses"]) + "，遇到相關內容請多加說明。")
    if repeated_terms:
        parts.append(
            f"學生過去曾多次對以下專有名詞產生疑問：【{'、'.join(repeated_terms)}】。"
            "若本題或教材中涉及這些觀念，請務必用白話額外補充其核心定義與直覺意義，不要直接跳過。"
        )
    return "".join(parts)


# --- 呼叫 LLM 邏輯 ---

def friendly_ollama_error(error: Exception) -> str:
    if isinstance(error, (RuntimeError, FileNotFoundError)):
        return str(error)
    if isinstance(error, HTTPError):
        return f"Ollama 回傳 HTTP {error.code}；請確認模型 {OLLAMA_MODEL} 已下載。"
    if isinstance(error, URLError):
        return "無法連線到 Ollama；請確認 Ollama 服務已啟動。"
    return "Ollama 回覆格式異常，請稍後再試。"

def call_ollama(question: str, profile: dict | None = None, think: bool = False,
                repeated_terms: list[str] | tuple[str, ...] = ()):
    from tutor.main_rag import ask
    hint = build_level_hint(profile, repeated_terms)
    if hint:
        return ask(question, level_hint=hint, think=think)
    return ask(question, think=think)

def demo_answer(question: str) -> str:
    return f"目前 Ollama 尚未就緒，因此這是一則示範回覆。你剛才問的是：「{question}」"


# 回答模式：
# steps＝網頁預設：分流 Skill 判斷走純 RAG（教材講解）或計算（Qwen 先推導，再整理成解題步驟），見 tutor/steps_tutor.py
# rag＝只用教材講解；engine＝SymPy 模式（Qwen 理解題目，SymPy 計算；網頁打開「SymPy 模式」開關時使用）
ANSWER_MODES = ("rag", "engine", "steps")
DEFAULT_MODE = "steps"
_ENGINE_LLM_NOTICE = "無法連線到 Ollama；計算引擎模式需要 Ollama 理解題目。"


def call_engine(question: str):
    """計算引擎模式：先計算，再附上課本觀念說明（RAG）。"""
    from tutor.engine_concepts import answer_with_concepts
    from tutor.engine_tutor import answer
    return answer_with_concepts(question, answer(question))


def rag_reply(question: str, profile: dict | None, think: bool = False,
              repeated_terms: list[str] | tuple[str, ...] = ()) -> tuple[str, list[dict], list[dict], str, str | None]:
    """教材講解：回傳（回答, 來源, 原文, 回答來源, 提示）。think 為思考模式（較完整但較慢）。"""
    try:
        result = call_ollama(question, profile, think=think, repeated_terms=repeated_terms)
        return result.answer, list(result.sources), list(getattr(result, "passages", ())), "ollama", None
    except Exception as error:  # 把攔截的範圍擴大，捕捉 LangChain 可能的錯誤
        return demo_answer(question), [], [], "demo", friendly_ollama_error(error)


def call_route(question: str):
    from tutor.steps_tutor import route
    return route(question)


def call_steps(question: str, skills: tuple[str, ...], profile: dict | None, think: bool = False,
               repeated_terms: list[str] | tuple[str, ...] = ()):
    from tutor.steps_tutor import ask
    return ask(question, skills, level_hint=build_level_hint(profile, repeated_terms), think=think)


def steps_reply(question: str, profile: dict | None, think: bool = False,
                repeated_terms: list[str] | tuple[str, ...] = ()) -> tuple[str, list[dict], list[dict], str, str | None]:
    """預設的回答方式：分流 Skill 判斷走純 RAG 或計算。回傳（回答, 來源, 原文, 回答來源, 提示）。"""
    from tutor.steps_tutor import COMPUTE

    try:
        routing = call_route(question)
        if routing.route != COMPUTE:  # 沒有具體要算的題目：只用課本講解
            return rag_reply(question, profile, think, repeated_terms)
        result = call_steps(question, routing.skills, profile, think, repeated_terms=repeated_terms)
        return result.answer, list(result.sources), list(result.passages), "steps", None
    except Exception as error:  # 出錯不應讓整個請求失敗
        return demo_answer(question), [], [], "demo", friendly_ollama_error(error)


def engine_reply(question: str, profile: dict | None, think: bool = False,
                 repeated_terms: list[str] | tuple[str, ...] = ()) -> tuple[str, list[dict], list[dict], str, str | None]:
    """SymPy 模式：分流 Skill 判斷要計算（計算引擎＋課本內容）、只用課本講解，或問學生要做什麼。"""
    from tutor.engine_tutor import AnswerKind

    try:
        result = call_engine(question)
    except ModuleNotFoundError as error:  # 最常見的原因：沒有用專案的虛擬環境啟動
        notice = (f"缺少套件 {error.name}：請用專案的虛擬環境啟動（.venv/bin/python web_app.py），"
                  "或執行 pip install -r requirement.txt")
        return demo_answer(question), [], [], "demo", notice
    except Exception as error:  # 計算引擎模式出錯不應讓整個請求失敗
        return demo_answer(question), [], [], "demo", f"計算引擎模式發生錯誤（{type(error).__name__}）"
    if result.kind is AnswerKind.UNSUPPORTED:  # 分流 Skill 判斷沒有要計算的東西：只用課本講解
        return rag_reply(question, profile, think, repeated_terms)
    if result.llm_failed:
        return demo_answer(question), [], [], "demo", _ENGINE_LLM_NOTICE
    return result.answer, list(result.sources), list(result.passages), "engine", None


def answer_question(conversation_id: int, question: str, mode: str = DEFAULT_MODE, think: bool = False) -> dict:
    question = question.strip()
    if not question:
        raise ValueError("問題不可空白")
    if not conversation_id:
        raise ValueError("無效的對話紀錄 ID")
    if mode not in ANSWER_MODES:
        raise ValueError(f"未知的回答模式：{mode}")

    user_id = user_id_of(conversation_id)
    tags = track_question_concepts(user_id, question)
    repeated_terms = get_repeated_concepts(user_id)
    profile = get_profile(user_id) if user_id else None
    reply = {"engine": engine_reply, "rag": rag_reply, "steps": steps_reply}[mode]
    answer, sources, passages, source, notice = reply(question, profile, think, repeated_terms)

    record_id = save_record(conversation_id, question, answer, source, sources, passages, tags=tags)
    if user_id:
        maybe_refresh_profile(user_id)

    with connect_db() as conn:
        conv = conn.execute("SELECT title FROM conversations WHERE conversation_id = ?", (conversation_id,)).fetchone()
        if conv and (conv["title"] == "新對話" or conv["title"] == "訪客問答"):
            new_title = question[:15] + ("..." if len(question) > 15 else "")
            conn.execute("UPDATE conversations SET title = ? WHERE conversation_id = ?", (new_title, conversation_id))

    return {"record_id": record_id, "question": question, "answer": answer, "source": source,
            "sources": sources, "tags": tags, "notice": notice, "mode": mode, "think": think}

# --- 前端網頁版型 ---

FRONTEND_DIR = BASE_DIR / "frontend"
PAGE_PATH = FRONTEND_DIR / "index.html"
_MIME = {".html": "text/html", ".css": "text/css", ".js": "application/javascript"}



class AppHandler(BaseHTTPRequestHandler):
    def send_json(self, status: int, data: object) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)

        if parsed.path == "/":
            body = PAGE_PATH.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        elif parsed.path in ("/styles.css", "/app.js"):
            file_path = FRONTEND_DIR / parsed.path.lstrip("/")
            if not file_path.exists():
                self.send_json(404, {"error": "找不到靜態檔案"})
                return
            body = file_path.read_bytes()
            mime = _MIME.get(file_path.suffix, "application/octet-stream")
            self.send_response(200)
            self.send_header("Content-Type", f"{mime}; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        elif parsed.path == "/api/conversations":
            qs = parse_qs(parsed.query)
            user_id = int(qs.get("user_id", [0])[0])
            self.send_json(200, get_conversations(user_id))

        elif parsed.path == "/api/profile":
            qs = parse_qs(parsed.query)
            self.send_json(200, profile_status(int(qs.get("user_id", [0])[0])))

        elif parsed.path == "/api/history":
            qs = parse_qs(parsed.query)
            conv_id = int(qs.get("conversation_id", [0])[0])
            self.send_json(200, get_history(conv_id))

        elif parsed.path == "/api/passages":
            self.send_passages(parse_qs(parsed.query))

        else:
            self.send_json(404, {"error": "找不到路徑"})

    def send_passages(self, query: dict[str, list[str]]) -> None:
        record, number = query.get("record", [""])[0], query.get("number", [""])[0]
        if not (record.isdigit() and number.isdigit()):
            self.send_json(400, {"error": "需要數字參數 record 與 number"})
            return
        passages = get_passages(int(record), int(number))
        if passages is None:
            self.send_json(404, {"error": "找不到這則回答"})
            return
        self.send_json(200, {"passages": passages})

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        try:
            length = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(length).decode("utf-8")) if length > 0 else {}

            if parsed.path == "/api/login":
                username = payload.get("username", "").strip()
                if not username:
                    self.send_json(400, {"error": "請輸入使用者名稱"})
                else:
                    self.send_json(200, login_or_register(username))

            elif parsed.path == "/api/conversations":
                self.send_json(200, create_conversation(payload.get("user_id"), payload.get("title", "新對話")))

            elif parsed.path == "/api/profile/refresh":
                user_id = int(payload.get("user_id") or 0)
                try:
                    analyze_profile(user_id)
                except Exception as error:
                    self.send_json(502, {"error": friendly_ollama_error(error)})
                else:
                    self.send_json(200, profile_status(user_id))

            elif parsed.path == "/api/chat":
                mode = str(payload.get("mode") or DEFAULT_MODE)  # 網頁不傳 mode：由分流 Skill 決定純 RAG 或計算
                think = payload.get("think") is True  # 思考模式開關（網頁右下角）
                self.send_json(200, answer_question(payload.get("conversation_id"), str(payload.get("question", "")), mode, think))

            elif parsed.path == "/api/ocr":
                image_data = str(payload.get("image") or "").strip()
                if not image_data:
                    self.send_json(400, {"error": "未收到圖片資料"})
                    return
                try:
                    self.send_json(200, ocr_image(image_data))
                except Exception as error:
                    self.send_json(502, {"error": friendly_ollama_error(error)})

            else:
                self.send_json(404, {"error": "找不到路徑"})

        except (ValueError, json.JSONDecodeError, KeyError) as error:
            self.send_json(400, {"error": str(error)})

    def log_message(self, format: str, *args: object) -> None:
        print("[web]", format % args)


if __name__ == "__main__":
    initialize_database()
    print("請開啟 http://127.0.0.1:8000")
    ThreadingHTTPServer(("127.0.0.1", 8000), AppHandler).serve_forever()