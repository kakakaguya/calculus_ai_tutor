"""SymPy 模式的分流結果：算不出來時標成 FAILED，提示改用一般模式，也不附課本觀念。"""

import unittest
from unittest.mock import patch

from mathcore.llm import ParseOutcome, ParseStatus
from mathcore.llm.planner import PlanOutcome, PlanStatus
from mathcore.schema import EngineResult, ErrorInfo, ErrorType, Operation, ParsedProblem
from tutor import engine_tutor
from tutor.engine_format import SWITCH_MODE_HINT
from tutor.engine_tutor import AnswerKind

PROBLEM = ParsedProblem(operation=Operation.INTEGRATE, expression="ln(1+x)/(1+x^2)", variables=("x",),
                        parameters={"lower": "0", "upper": "1"})


def _failure(error_type: ErrorType, message: str, details: dict | None = None) -> EngineResult:
    return EngineResult(success=False, operation=Operation.INTEGRATE, expression=PROBLEM.expression,
                        error=ErrorInfo(error_type=error_type, message=message), details=details or {})


class EngineTutorFailureTests(unittest.TestCase):
    def _answer(self, result: EngineResult):
        with patch.object(engine_tutor, "parse_problem", return_value=ParseOutcome(ParseStatus.OK, PROBLEM)), \
                patch.object(engine_tutor, "execute", return_value=result):
            return engine_tutor.answer("求 ∫₀¹ ln(1+x)/(1+x²) dx", client=object())

    def test_engine_failure_is_marked_failed_with_switch_hint(self):
        reply = self._answer(_failure(ErrorType.TIMEOUT, "計算超過 18 秒，已中止"))

        self.assertIs(reply.kind, AnswerKind.FAILED)
        self.assertIn(SWITCH_MODE_HINT, reply.answer)
        self.assertFalse(reply.llm_failed)

    def test_limit_that_does_not_exist_is_still_an_answer(self):
        result = _failure(ErrorType.LIMIT_DOES_NOT_EXIST, "左右極限不相等", {"left": "-1", "right": "1"})

        reply = self._answer(result)

        self.assertIs(reply.kind, AnswerKind.COMPUTED)
        self.assertNotIn(SWITCH_MODE_HINT, reply.answer)

    def test_unfinished_compound_plan_is_marked_failed(self):
        plan = PlanOutcome(PlanStatus.STEP_LIMIT, (), message="超過 12 輪仍未完成")
        with patch.object(engine_tutor, "parse_problem", return_value=ParseOutcome(ParseStatus.COMPOUND)), \
                patch.object(engine_tutor, "solve_compound", return_value=plan):
            reply = engine_tutor.answer("求極值", client=object())

        self.assertIs(reply.kind, AnswerKind.FAILED)
        self.assertIn(SWITCH_MODE_HINT, reply.answer)

    def test_unparseable_question_suggests_general_mode(self):
        outcome = ParseOutcome(ParseStatus.FAILED, message="運算式解析失敗：x^^2")
        with patch.object(engine_tutor, "parse_problem", return_value=outcome):
            reply = engine_tutor.answer("x^^2", client=object())

        self.assertIs(reply.kind, AnswerKind.FAILED)
        self.assertIn(SWITCH_MODE_HINT, reply.answer)


if __name__ == "__main__":
    unittest.main()
