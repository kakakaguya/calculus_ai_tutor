"""測試題集（tests/data/problems.json）的讀取與答案比對。

題集的標準答案是人工手算的，用來檢查 Engine（以及之後 LLM 解析）是否正確；
比對方式依答案種類而定，例如不定積分允許相差常數、解集合不計順序。
"""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import sympy as sp

from mathcore.parsing import ExpressionParseError, parse_expression
from mathcore.schema import EngineResult, ErrorType, VerificationStatus
from mathcore.verifier.checks import verify_equivalent

DEFAULT_PATH = Path(__file__).resolve().parents[1] / "tests" / "data" / "problems.json"
_NUMERIC_TOLERANCE = 1e-9
_ACCEPTED = (VerificationStatus.VERIFIED, VerificationStatus.PARTIALLY_VERIFIED)


@dataclass(frozen=True)
class GoldenProblem:
    """題集中的一題。expected_parse 為 None 代表題目資訊不足，正確做法是向學生確認。"""

    id: str
    category: str
    language: str
    question: str
    tags: tuple[str, ...]
    expected_parse: dict[str, Any] | None
    expected: dict[str, Any]
    accept: dict[str, list[Any]]


def load_golden(path: Path = DEFAULT_PATH) -> tuple[GoldenProblem, ...]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return tuple(
        GoldenProblem(
            id=item["id"],
            category=item["category"],
            language=item["language"],
            question=item["question"],
            tags=tuple(item.get("tags", ())),
            expected_parse=item.get("expected_parse"),
            expected=item["expected"],
            accept=item.get("accept", {}),
        )
        for item in data["problems"]
    )


def _expr(text: str) -> sp.Expr:
    return parse_expression(text).expr


def _equivalent(a: sp.Expr, b: sp.Expr) -> bool:
    return verify_equivalent(a, b).status in _ACCEPTED


def equivalent(a: str, b: str) -> bool:
    """兩個式子（文字）是否等價；任一個無法解析時視為不等價。"""
    try:
        return _equivalent(_expr(a), _expr(b))
    except (ExpressionParseError, TypeError, ValueError):
        return False


def check_answer(problem: GoldenProblem, result: EngineResult) -> tuple[bool, str]:
    """比對 Engine 結果與標準答案，回傳（是否正確, 說明）。"""
    expected = problem.expected
    kind = expected["kind"]
    if kind == "does_not_exist":
        ok = not result.success and result.error.error_type is ErrorType.LIMIT_DOES_NOT_EXIST
        return ok, "應回報極限不存在" if not ok else "正確回報極限不存在"
    if not result.success:
        return False, f"計算失敗：{result.error.message}"
    try:
        ok = _compare(kind, expected, result)
    except (ExpressionParseError, KeyError, TypeError, ValueError) as exc:
        return False, f"無法比對結果 {result.result}（{type(exc).__name__}）"
    if ok is None:
        return False, f"答案種類 {kind} 不能直接比對"
    return ok, f"結果 {result.result}，標準答案 {expected.get('answer')}"


def _compare(kind: str, expected: dict[str, Any], result: EngineResult) -> bool | None:
    """依答案種類比對；缺少欄位或無法解析時拋出例外，由呼叫端轉成「不正確」。"""
    if kind == "expression" or kind == "value":
        return _equivalent(_expr(result.result), _expr(expected["answer"]))
    if kind == "antiderivative":
        x = sp.Symbol(result.details.get("variable", "x"), real=True)
        return _equivalent(sp.diff(_expr(result.result), x), sp.diff(_expr(expected["answer"]), x))
    if kind == "numeric":
        return abs(float(_expr(result.result)) - float(expected["answer"])) < _NUMERIC_TOLERANCE
    if kind == "solutions":
        got = sorted(sp.N(_expr(s)) for s in result.details["solutions"])
        want = sorted(sp.N(_expr(s)) for s in expected["answer"])
        return len(got) == len(want) and all(abs(g - w) < _NUMERIC_TOLERANCE for g, w in zip(got, want))
    if kind == "polynomial":
        return _equivalent(_expr(result.details["polynomial"]), _expr(expected["answer"]))
    return None
