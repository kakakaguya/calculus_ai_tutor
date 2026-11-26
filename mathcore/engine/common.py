"""所有 Engine 運算共用的工具函式（在沙箱子程序內執行）。

包含：運算結果的資料結構、可預期的錯誤類型、解析運算式、決定運算變數、
檢查整數參數、化簡結果、偵測特殊函數。
"""

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import sympy as sp

from mathcore.parsing import ParsedExpression, make_symbol, parse_expression
from mathcore.printing import to_text  # noqa: F401（engine 各模組從這裡匯入）
from mathcore.parsing.vocabulary import canonical
from mathcore.schema import ErrorType, SolutionStep, VerificationResult

# 變數名稱只能是英文字母開頭、後接字母或數字
_IDENTIFIER = re.compile(r"^[A-Za-z][A-Za-z0-9]*$")

# 結果中若出現這些函數，代表答案正確但不是初等函數，需提醒助教向學生說明
SPECIAL_FUNCTIONS = (
    sp.fresnels, sp.fresnelc, sp.erf, sp.erfc, sp.erfi, sp.Si, sp.Ci, sp.Shi, sp.Chi,
    sp.Ei, sp.li, sp.gamma, sp.uppergamma, sp.lowergamma, sp.hyper, sp.meijerg,
    sp.LambertW, sp.polylog, sp.elliptic_e, sp.elliptic_f, sp.besselj, sp.bessely,
)


@dataclass(frozen=True)
class Outcome:
    """一次運算的計算成果，之後由 worker 轉成統一格式的 EngineResult。

    value：SymPy 計算出的結果
    warnings：要提醒使用者的注意事項（例如「省略了積分常數 C」）
    details：各運算的額外資訊（例如左右極限、所有解、化簡前的形式）
    check：驗證這個結果的函式（由 worker 在時間上限內呼叫），沒有則為 None
    steps：解題步驟（目前只有微分與積分）
    """

    value: sp.Basic
    warnings: tuple[str, ...] = ()
    details: dict[str, Any] = field(default_factory=dict)
    check: Callable[[], VerificationResult] | None = None
    steps: tuple[SolutionStep, ...] = ()


class EngineFailure(Exception):
    """可預期、能向使用者解釋的失敗（例如極限不存在、缺少變數）。

    與程式錯誤或 SymPy 內部崩潰不同，這類失敗會帶有明確的錯誤類型與中文說明，
    必要時也附上未計算完成的結果（result）與替代方案（fallback）。
    """

    def __init__(
        self,
        error_type: ErrorType,
        message: str,
        *,
        result: sp.Basic | None = None,
        fallback: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.error_type = error_type
        self.message = message
        self.result = result
        self.fallback = fallback
        self.details = details or {}


def parse(text: Any, functions: tuple[str, ...] | list[str] = (), allow_relational: bool = False) -> ParsedExpression:
    """把運算式字串解析成 SymPy 物件（失敗時拋出 ExpressionParseError）。

    functions：使用者自訂的函數名稱，例如隱函數的 y(x)
    allow_relational：是否接受等式或不等式（解方程式時才需要）
    """
    return parse_expression(str(text), functions=functions, allow_relational=allow_relational)


def parse_value(text: Any, functions: tuple[str, ...] | list[str] = ()) -> sp.Expr:
    """解析單一數值或式子，用於積分上下限、極限趨近點、代入值，例如 "0"、"pi/2"、"oo"、3。"""
    return parse(text, functions).expr


def symbol_named(name: str) -> sp.Symbol:
    """依名稱建立實數變數；名稱不合法時回報 INVALID_ARGUMENT。"""
    if not isinstance(name, str) or not _IDENTIFIER.match(name):
        raise EngineFailure(ErrorType.INVALID_ARGUMENT, f"無效的變數名稱：{name!r}")
    return make_symbol(canonical(name))


def resolve_variable(expr: sp.Basic, name: str | None) -> sp.Symbol:
    """決定要對哪個變數運算。

    - 有指定名稱：直接使用
    - 沒指定且運算式只有一個變數：自動使用該變數
    - 運算式沒有變數（常數）：預設為 x
    - 有多個變數卻沒指定：回報 MISSING_VARIABLE，不自行猜測
    """
    if name is not None:
        return symbol_named(name)
    symbols = sorted(expr.free_symbols, key=str)
    if len(symbols) == 1:
        return symbols[0]
    if not symbols:
        return make_symbol("x")
    names = ", ".join(str(s) for s in symbols)
    raise EngineFailure(ErrorType.MISSING_VARIABLE, f"運算式有多個變數（{names}），請指定要對哪個變數運算")


def check_int(value: Any, name: str, low: int, high: int) -> int:
    """確認參數是介於 low 與 high 之間的整數（例如微分階數、精確度），否則回報 INVALID_ARGUMENT。"""
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise EngineFailure(ErrorType.INVALID_ARGUMENT, f"{name} 必須是 {low} 到 {high} 之間的整數，收到 {value!r}")
    return value


def tidy(expr: sp.Basic) -> tuple[sp.Basic, sp.Basic | None]:
    """嘗試化簡結果，回傳（建議使用的形式, 化簡前的形式）。

    只有在化簡後的式子不比原本複雜時才採用化簡結果；
    若化簡有改變式子，第二個值會是原本的形式，方便助教說明過程，否則為 None。
    """
    simplified = sp.simplify(expr)
    if simplified != expr and sp.count_ops(simplified) <= sp.count_ops(expr):
        return simplified, expr
    return expr, None


def special_function_warnings(expr: sp.Basic) -> tuple[str, ...]:
    """結果含特殊函數（如 fresnels、erf）時，回傳提醒文字；否則回傳空 tuple。"""
    if expr.has(*SPECIAL_FUNCTIONS):
        return ("結果含特殊函數（非初等函數），這是正確的表示法，不代表計算錯誤",)
    return ()
