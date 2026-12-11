"""SymPy 模式的「相關觀念」：放在解題步驟之前，格式和一般模式相同；計算失敗時不附。"""

import unittest

from tutor.engine_concepts import ConceptNote, answer_with_concepts
from tutor.engine_tutor import AnswerKind, EngineAnswer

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


if __name__ == "__main__":
    unittest.main()
