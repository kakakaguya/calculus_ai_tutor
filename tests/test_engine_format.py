"""SymPy 模式的回答格式：和一般模式相同的四段（題目理解 → 相關觀念 → 解題步驟 → 答案）。"""

import unittest

from mathcore.llm.planner import PlanOutcome, PlanStatus, StepRecord
from mathcore.schema import (
    EngineResult, ErrorInfo, ErrorType, Operation, ParsedProblem, SolutionStep, VerificationResult, VerificationStatus,
)
from tutor.engine_format import SWITCH_MODE_HINT, format_compound, format_single

PROBLEM = ParsedProblem(operation=Operation.DIFFERENTIATE, expression="x^2*sin(x)", variables=("x",))
POWER = SolutionStep(rule="power", title="冪次法則", expression="x**2", result="2*x",
                     expression_latex="x^{2}", result_latex="2 x", reason="這是變數的 2 次方，直接套用冪次法則。")
TRIG = SolutionStep(rule="trig", title="三角函數的導數", expression="sin(x)", result="cos(x)",
                    expression_latex="\\sin{x}", result_latex="\\cos{x}", reason="這是基本函數，直接套用公式。")
PRODUCT = SolutionStep(rule="product_rule", title="乘積法則", expression="x**2*sin(x)", result="x**2*cos(x) + 2*x*sin(x)",
                       expression_latex="x^{2} \\sin{x}", result_latex="x^{2} \\cos{x} + 2 x \\sin{x}",
                       substeps=(POWER, TRIG), reason="兩個含變數的式子相乘，用乘積法則。")
SUCCESS = EngineResult(
    success=True, operation=Operation.DIFFERENTIATE, expression="x^2*sin(x)",
    result="x**2*cos(x) + 2*x*sin(x)", latex="x^{2} \\cos{x} + 2 x \\sin{x}", steps=(PRODUCT,),
    verification=VerificationResult(status=VerificationStatus.VERIFIED, method="symbolic", details="符號檢查成立"),
)
TIMEOUT = EngineResult(
    success=False, operation=Operation.DIFFERENTIATE, expression="x^2*sin(x)",
    error=ErrorInfo(error_type=ErrorType.TIMEOUT, message="計算超過 18 秒，已中止"),
)


def _sections(text: str) -> list[str]:
    """回答中出現的段落標題（依出現順序）。"""
    titles = ("**題目理解**", "**相關觀念**", "**解題步驟**", "**答案**")
    return sorted((t for t in titles if t in text), key=text.index)


class SingleFormatTests(unittest.TestCase):
    def test_sections_follow_general_mode_order_with_answer_last(self):
        text = format_single(PROBLEM, SUCCESS)

        self.assertEqual(_sections(text), ["**題目理解**", "**解題步驟**", "**答案**"])

    def test_steps_are_numbered_bottom_up_with_reason_lines(self):
        text = format_single(PROBLEM, SUCCESS)

        self.assertIn("1. **冪次法則**：\\(x^{2}\\) → \\(2 x\\)", text)
        self.assertIn("2. **三角函數的導數**", text)
        self.assertIn("3. **乘積法則**", text)
        self.assertIn("   理由：兩個含變數的式子相乘，用乘積法則。", text)
        self.assertNotIn("⟪why⟫", text)

    def test_verification_stays_inside_the_answer_section(self):
        text = format_single(PROBLEM, SUCCESS)

        self.assertGreater(text.index("**驗證**"), text.index("**答案**"))

    def test_failure_tells_student_to_turn_off_sympy_mode(self):
        text = format_single(PROBLEM, TIMEOUT)

        self.assertIn("計算超過 18 秒", text)
        self.assertIn(SWITCH_MODE_HINT, text)
        self.assertIn("SymPy 模式", SWITCH_MODE_HINT)


def _step(index: int, operation: Operation, expression: str, result: str, thought: str) -> StepRecord:
    engine = EngineResult(success=True, operation=operation, expression=expression, result=result, latex=result)
    return StepRecord(index, {"operation": operation.value, "expression": expression, "thought": thought}, engine)


class CompoundFormatTests(unittest.TestCase):
    def setUp(self):
        self.steps = (
            _step(1, Operation.DIFFERENTIATE, "x^3 - 3*x", "3*x**2 - 3", "導數為 0 的點可能是極值點"),
            _step(2, Operation.SOLVE, "3*x**2 - 3 = 0", "-1", "解 f'(x) = 0 找臨界點"),
        )

    def test_finished_plan_uses_four_sections_with_question_as_task(self):
        plan = PlanOutcome(PlanStatus.FINISHED, self.steps, "極大值 2、極小值 −2", ("2", "-2"))

        text = format_compound(plan, "求 f(x) = x³ − 3x 的局部極值")

        self.assertEqual(_sections(text), ["**題目理解**", "**解題步驟**", "**答案**"])
        self.assertIn("**題目理解**：求 f(x) = x³ − 3x 的局部極值", text)
        self.assertIn("1. **微分**", text)
        self.assertIn("   理由：導數為 0 的點可能是極值點", text)
        self.assertIn("極大值 2、極小值 −2", text[text.index("**答案**"):])

    def test_unfinished_plan_tells_student_to_turn_off_sympy_mode(self):
        plan = PlanOutcome(PlanStatus.STEP_LIMIT, self.steps, message="超過 12 輪仍未完成")

        text = format_compound(plan, "求極值")

        self.assertIn("超過 12 輪仍未完成", text)
        self.assertIn(SWITCH_MODE_HINT, text)


if __name__ == "__main__":
    unittest.main()
