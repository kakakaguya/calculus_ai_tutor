"""SymPy 模式的「相關觀念」：放在解題步驟之前，格式和一般模式相同；計算失敗時不附。"""

import unittest

from tutor.engine_concepts import ConceptExplainer, ConceptNote, answer_with_concepts, clean_explanation
from tutor.engine_tutor import AnswerKind, EngineAnswer
from tutor.retrieval import ContextBlock

ANSWER = "\n".join([
    "**題目理解**：求導數", "",
    "**解題步驟**", "1. **乘積法則**：…", "   理由：…", "",
    "**答案**：", "", "$$", "x", "$$",
])


class FakeExplainer:
    def __init__(self, note: ConceptNote | None):
        self.note = note
        self.calls = 0

    def explain(self, question: str, reply: EngineAnswer) -> ConceptNote | None:
        self.calls += 1
        return self.note


class ConceptSectionTests(unittest.TestCase):
    def test_concept_section_sits_between_task_and_steps(self):
        reply = EngineAnswer(AnswerKind.COMPUTED, ANSWER, topic_names=("乘積法則",))
        note = ConceptNote("兩個函數相乘用乘積法則［1］。", ({"number": 1, "label": "2.3"},), ())

        text = answer_with_concepts("求導數", reply, FakeExplainer(note)).answer

        self.assertIn("**相關觀念**：兩個函數相乘用乘積法則［1］。", text)
        self.assertLess(text.index("**題目理解**"), text.index("**相關觀念**"))
        self.assertLess(text.index("**相關觀念**"), text.index("**解題步驟**"))

    def test_concept_section_goes_before_answer_when_there_are_no_steps(self):
        reply = EngineAnswer(AnswerKind.COMPUTED, "**題目理解**：積分\n\n**答案**：\n\n$$\nx\n$$")
        note = ConceptNote("部分分式。", (), ())

        text = answer_with_concepts("積分", reply, FakeExplainer(note)).answer

        self.assertLess(text.index("**相關觀念**"), text.index("**答案**"))

    def test_topic_names_are_used_when_textbook_explanation_is_unavailable(self):
        reply = EngineAnswer(AnswerKind.COMPUTED, ANSWER, topic_names=("乘積法則", "冪次法則"))

        text = answer_with_concepts("求導數", reply, FakeExplainer(None)).answer

        self.assertIn("**相關觀念**：這題用到乘積法則、冪次法則。", text)

    def test_failed_computation_gets_no_concept_section(self):
        reply = EngineAnswer(AnswerKind.FAILED, "**無法完成計算**：逾時")
        explainer = FakeExplainer(ConceptNote("不應出現", (), ()))

        result = answer_with_concepts("積分", reply, explainer)

        self.assertEqual(result.answer, reply.answer)
        self.assertEqual(explainer.calls, 0)


BLOCK = ContextBlock("c1", "3.2", "The Product Rule", "3.2 The Product Rule", "If f and g are differentiable...", False)
TASK_ANSWER = "**題目理解**：\\(x^{2} \\sin{\\left(x \\right)}\\)\n\n**答案**：\n\n$$\nx\n$$"


class FakeRetriever:
    def __init__(self, blocks: tuple[ContextBlock, ...]):
        self.blocks = blocks

    def retrieve(self, question: str) -> tuple[ContextBlock, ...]:
        return self.blocks

    def similar_examples(self, concepts, problem):
        return ()


class FakeTextClient:
    """純文字輸出的 LLM：只記錄送出的訊息，回傳固定文字。"""

    def __init__(self, reply: str):
        self.reply = reply
        self.messages: list[list[dict[str, str]]] = []

    def complete(self, messages: list[dict[str, str]]) -> str:
        self.messages.append(messages)
        return self.reply


def explain(reply_text: str, blocks: tuple[ContextBlock, ...] = (BLOCK,)) -> tuple[ConceptNote | None, FakeTextClient]:
    client = FakeTextClient(reply_text)
    reply = EngineAnswer(AnswerKind.COMPUTED, TASK_ANSWER, topics=("product rule",), topic_names=("乘積法則",))
    return ConceptExplainer(FakeRetriever(blocks), client).explain("求四階導數", reply), client


class ConceptExplainerTests(unittest.TestCase):
    def test_latex_commands_are_kept_as_written(self):
        # JSON 結構化輸出會把 \sin 擋成 \tan（JSON 字串的反斜線後面只能接 b f n r t u 等），所以改用純文字輸出
        note, _ = explain("\\(x^{2} \\sin x\\) 是兩個函數相乘，要用乘積法則［1］。")

        self.assertEqual(note.text, "\\(x^{2} \\sin x\\) 是兩個函數相乘，要用乘積法則［1］。")

    def test_prompt_shows_the_task_and_does_not_ask_for_json(self):
        _, client = explain("乘積法則［1］。")

        system = client.messages[0][0]["content"]
        self.assertIn("\\sin{\\left(x \\right)}", system)
        self.assertNotIn("JSON", system)

    def test_unknown_citation_numbers_are_removed(self):
        note, _ = explain("乘積法則［1］，見公式［14］。")

        self.assertEqual(note.text, "乘積法則［1］，見公式。")

    def test_empty_reply_gives_no_note(self):
        note, _ = explain("  \n")

        self.assertIsNone(note)

    def test_no_textbook_passages_skips_the_llm(self):
        note, client = explain("不應出現", blocks=())

        self.assertIsNone(note)
        self.assertEqual(client.messages, [])


class CleanExplanationTests(unittest.TestCase):
    def test_opening_line_and_section_heading_are_removed(self):
        text = "好的，以下是說明：\n\n**相關觀念**：兩個函數相乘用乘積法則［1］。"

        self.assertEqual(clean_explanation(text), "兩個函數相乘用乘積法則［1］。")

    def test_heading_on_its_own_line_is_removed(self):
        text = "**相關觀念**（參考課本）\n\n兩個函數相乘用乘積法則。\n\n再用冪次法則。"

        self.assertEqual(clean_explanation(text), "兩個函數相乘用乘積法則。\n\n再用冪次法則。")

    def test_plain_explanation_is_unchanged(self):
        text = "以乘積法則處理兩個函數相乘［1］。"

        self.assertEqual(clean_explanation(text), text)


if __name__ == "__main__":
    unittest.main()
