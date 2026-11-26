"""微積分運算：微分、積分、極限、級數展開。

每個公開函式都回傳 Outcome；可預期的失敗（例如極限不存在）以 EngineFailure 拋出，
由 worker 統一轉換成 EngineResult。
"""

from functools import partial
from typing import Any

import sympy as sp
from sympy.calculus.accumulationbounds import AccumulationBounds

from mathcore.engine.common import (
    EngineFailure,
    Outcome,
    check_int,
    parse,
    parse_value,
    resolve_variable,
    special_function_warnings,
    tidy,
    to_text,
)
from mathcore.schema import ErrorType, SolutionStep
from mathcore.steps import build_integral_steps, derivative_steps
from mathcore.verifier import checks
from mathcore.verifier.budget import DEFAULT_STEPS_SECONDS, call_with_time_limit
from mathcore.verifier.symbolic import symbolic_zero

MAX_DERIVATIVE_ORDER = 10  # 微分階數上限
MAX_SERIES_ORDER = 20  # 級數展開階數上限
# 使用者可能寫的極限方向 → SymPy 的寫法（"+-" 代表雙側極限）
_DIRECTIONS = {None: "+-", "both": "+-", "+-": "+-", "+": "+", "right": "+", "-": "-", "left": "-"}
_NO_STEPS = "此題無法產生逐步解題過程"
_INCONSISTENT_STEPS = "解題步驟的結果與計算結果不一致，已省略步驟"


def differentiate(expression: str, variable: str | None = None, order: int = 1, functions: tuple[str, ...] = ()) -> Outcome:
    """對運算式微分。

    expression：要微分的函數，例如 "e^(x²)sin(x)"
    variable：微分變數；不填且只有一個變數時自動判斷（多變數即為偏微分）
    order：微分階數，1 到 10
    functions：自訂函數名稱，例如 ["y"] 讓 y(x) 被當成未知函數（隱函數微分用）

    結果會自動化簡；若化簡有改變式子，化簡前的形式放在 details["unsimplified"]。
    """
    check_int(order, "order", 1, MAX_DERIVATIVE_ORDER)
    parsed = parse(expression, functions)
    x = resolve_variable(parsed.expr, variable)
    best, raw = tidy(sp.diff(parsed.expr, x, order))
    warnings = list(parsed.warnings)
    if x not in parsed.expr.free_symbols:
        warnings.append(f"運算式不含變數 {x}，導數為 0")
    details: dict[str, Any] = {"variable": str(x), "order": order}
    if raw is not None:
        details["unsimplified"] = to_text(raw)
    check = partial(checks.verify_derivative, parsed.expr, x, order, best)
    steps = call_with_time_limit(lambda: derivative_steps(parsed.expr, x, order), DEFAULT_STEPS_SECONDS)
    if steps is None:
        warnings.append(_NO_STEPS)
    return Outcome(best, tuple(warnings), details, check, steps or ())


def _integral_steps(
    f: sp.Expr, x: sp.Symbol, answer: sp.Expr, warnings: list[str], lower: sp.Expr | None = None, upper: sp.Expr | None = None
) -> tuple[SolutionStep, ...]:
    """產生積分步驟，並確認步驟的結果與 Engine 的答案一致。

    不定積分允許相差常數（步驟與 sp.integrate 的寫法可能不同）；定積分則必須相等。
    無法產生或不一致時回傳空的 tuple，並在 warnings 加上說明。
    """
    built = call_with_time_limit(lambda: build_integral_steps(f, x, lower, upper), DEFAULT_STEPS_SECONDS)
    if built is None:
        warnings.append(_NO_STEPS)
        return ()
    step, value = built
    difference = value - answer if lower is not None else sp.diff(value - answer, x)
    if symbolic_zero(difference) is not True:
        warnings.append(_INCONSISTENT_STEPS)
        return ()
    return (step,)


def _indefinite(f: sp.Expr, x: sp.Symbol, warnings: list[str]) -> Outcome:
    """計算不定積分。

    求不出初等函數解時回報 UNEVALUATED_RESULT，並保留未計算的積分式；
    成功時附上提醒：積分常數 C、log 應理解為 ln|u|、分段結果、特殊函數。
    """
    antiderivative = sp.integrate(f, x)
    if antiderivative.has(sp.Integral):
        raise EngineFailure(
            ErrorType.UNEVALUATED_RESULT,
            "無法求得初等函數形式的不定積分",
            result=antiderivative,
            fallback="unevaluated_expression",
        )
    best, raw = tidy(antiderivative)
    warnings.append("不定積分省略了積分常數，答案應寫成「結果 + C」")
    if best.has(sp.log):
        warnings.append("實數範圍內 log(u) 應理解為 ln|u|（例如 ∫1/x dx = ln|x| + C）")
    if best.has(sp.Piecewise):
        warnings.append("結果依參數條件分段，請檢查題目給的條件")
    warnings.extend(special_function_warnings(best))
    details: dict[str, Any] = {"variable": str(x), "definite": False}
    if raw is not None:
        details["unsimplified"] = to_text(raw)
    steps = _integral_steps(f, x, best, warnings)
    return Outcome(best, tuple(warnings), details, partial(checks.verify_antiderivative, f, x, best), steps)


def _numeric_definite(f: sp.Expr, x: sp.Symbol, a: sp.Expr, b: sp.Expr, warnings: list[str]) -> Outcome:
    """定積分求不出解析解時，改用數值積分求近似值（精確到 15 位）。

    數值積分也失敗（結果不是有限實數）時，回報 UNEVALUATED_RESULT。
    成功時 details["exact"] 為 False，讓後續流程知道這是近似值。
    """
    approximation = sp.Integral(f, (x, a, b)).evalf(15)
    if not (approximation.is_number and approximation.is_real and approximation.is_finite):
        raise EngineFailure(
            ErrorType.UNEVALUATED_RESULT,
            "無法求得定積分的解析解，數值積分也失敗",
            result=sp.Integral(f, (x, a, b)),
            fallback="unevaluated_expression",
        )
    warnings.append("無法求得解析解，結果為數值近似值")
    details = {"variable": str(x), "definite": True, "exact": False, "lower": to_text(a), "upper": to_text(b)}
    return Outcome(approximation, tuple(warnings), details, partial(checks.verify_definite_integral, f, x, a, b, approximation))


def _definite(f: sp.Expr, x: sp.Symbol, lower: Any, upper: Any, warnings: list[str]) -> Outcome:
    """計算定積分（含瑕積分）。

    - 求不出解析解 → 改用數值積分
    - 結果為 nan 或複數無窮（例如 ∫₋₁¹ 1/x dx）→ 回報 DOMAIN_ERROR，積分不存在
    - 結果為 ±∞ → 成功，但提醒積分發散
    """
    a, b = parse_value(lower), parse_value(upper)
    value = sp.integrate(f, (x, a, b))
    if value.has(sp.Integral):
        return _numeric_definite(f, x, a, b, warnings)
    if value is sp.nan or value.has(sp.zoo):
        raise EngineFailure(ErrorType.DOMAIN_ERROR, "定積分不存在：被積函數在區間內有奇點，或積分發散")
    if value in (sp.oo, -sp.oo):
        warnings.append("積分發散（瑕積分不收斂）")
    warnings.extend(special_function_warnings(value))
    details = {"variable": str(x), "definite": True, "exact": True, "lower": to_text(a), "upper": to_text(b)}
    best = tidy(value)[0]
    steps = _integral_steps(f, x, best, warnings, a, b)
    return Outcome(best, tuple(warnings), details, partial(checks.verify_definite_integral, f, x, a, b, best), steps)


def integrate(
    expression: str,
    variable: str | None = None,
    lower: Any = None,
    upper: Any = None,
    functions: tuple[str, ...] = (),
) -> Outcome:
    """對運算式積分。

    expression：被積函數，例如 "x e^x"
    variable：積分變數；不填且只有一個變數時自動判斷
    lower / upper：積分下限與上限，兩者都不填為不定積分，都填為定積分（可用 "oo" 表示無窮）
    只填其中一個會回報 INVALID_ARGUMENT。
    """
    if (lower is None) != (upper is None):
        raise EngineFailure(ErrorType.INVALID_ARGUMENT, "定積分需要同時提供上限與下限")
    parsed = parse(expression, functions)
    x = resolve_variable(parsed.expr, variable)
    warnings = list(parsed.warnings)
    if lower is None:
        return _indefinite(parsed.expr, x, warnings)
    return _definite(parsed.expr, x, lower, upper, warnings)


def _one_sided(f: sp.Expr, x: sp.Symbol, point: sp.Expr) -> dict[str, str]:
    """分別計算左極限與右極限，回傳 {"left": ..., "right": ...}。"""
    return {"left": to_text(sp.limit(f, x, point, "-")), "right": to_text(sp.limit(f, x, point, "+"))}


def _does_not_exist(f: sp.Expr, x: sp.Symbol, point: sp.Expr) -> EngineFailure:
    """建立「左右極限不相等，極限不存在」的錯誤，並把左右極限放進 details 供助教說明。"""
    sides = _one_sided(f, x, point)
    return EngineFailure(
        ErrorType.LIMIT_DOES_NOT_EXIST,
        f"左極限（{sides['left']}）與右極限（{sides['right']}）不相等，極限不存在",
        details=sides,
    )


def limit(
    expression: str,
    variable: str | None = None,
    point: Any = "0",
    direction: str | None = None,
    functions: tuple[str, ...] = (),
) -> Outcome:
    """計算極限。

    expression：函數，例如 "sin(x)/x"
    variable：極限變數；不填且只有一個變數時自動判斷
    point：趨近值，例如 "0"、"oo"、"pi/2"
    direction："+" 或 "right"（右極限）、"-" 或 "left"（左極限），不填為雙側極限

    可能的結果：
    - 左右極限不相等 → LIMIT_DOES_NOT_EXIST，details 附上左右極限
    - 函數振盪（例如 sin(1/x) 在 0）→ LIMIT_DOES_NOT_EXIST，details 附上振盪範圍
    - SymPy 算不出來 → UNEVALUATED_RESULT
    - 結果為 ±∞ → 成功，但提醒函數發散
    """
    if direction not in _DIRECTIONS:
        raise EngineFailure(ErrorType.INVALID_ARGUMENT, f"direction 只能是 +、-、left、right 或不填，收到 {direction!r}")
    parsed = parse(expression, functions)
    x = resolve_variable(parsed.expr, variable)
    p = parse_value(point)
    # 趨近無窮時沒有左右之分，只有趨近有限值時才是雙側極限
    two_sided = _DIRECTIONS[direction] == "+-" and not p.is_infinite
    try:
        value = sp.limit(parsed.expr, x, p) if p.is_infinite else sp.limit(parsed.expr, x, p, _DIRECTIONS[direction])
    except ValueError as exc:
        # SymPy 在左右極限不同時，有時會直接拋出 ValueError
        if "does not exist" in str(exc):
            raise _does_not_exist(parsed.expr, x, p) from exc
        raise
    # SymPy 在左右極限為 -∞ 與 +∞ 時回傳 zoo（複數無窮），代表雙側極限不存在
    if two_sided and value is sp.zoo:
        raise _does_not_exist(parsed.expr, x, p)
    if isinstance(value, AccumulationBounds):
        raise EngineFailure(
            ErrorType.LIMIT_DOES_NOT_EXIST,
            f"函數在趨近時於 {value.min} 與 {value.max} 之間振盪，極限不存在",
            details={"bounds": [to_text(value.min), to_text(value.max)]},
        )
    if value.has(sp.Limit):
        raise EngineFailure(ErrorType.UNEVALUATED_RESULT, "SymPy 無法計算此極限", result=value, fallback="unevaluated_expression")
    warnings = list(parsed.warnings)
    if value in (sp.oo, -sp.oo):
        warnings.append("極限為無窮大：函數發散（嚴格來說極限不存在，習慣記作 ±∞）")
    details = {"variable": str(x), "point": to_text(p), "direction": _DIRECTIONS[direction]}
    check = partial(checks.verify_limit, parsed.expr, x, p, _DIRECTIONS[direction], value)
    return Outcome(value, tuple(warnings), details, check)


def series(
    expression: str,
    variable: str | None = None,
    point: Any = "0",
    order: int = 6,
    functions: tuple[str, ...] = (),
) -> Outcome:
    """泰勒（Taylor）／麥克勞林（Maclaurin）級數展開。

    expression：要展開的函數，例如 "e^x"
    variable：展開變數；不填且只有一個變數時自動判斷
    point：展開中心，預設 0（即麥克勞林級數）
    order：展開到 (x - point)^order 之前，1 到 20；結果含 O(...) 餘項
    details["polynomial"] 為去掉餘項後的泰勒多項式。
    """
    check_int(order, "order", 1, MAX_SERIES_ORDER)
    parsed = parse(expression, functions)
    x = resolve_variable(parsed.expr, variable)
    p = parse_value(point)
    expansion = sp.series(parsed.expr, x, p, n=order)
    details = {"variable": str(x), "point": to_text(p), "order": order, "polynomial": to_text(expansion.removeO())}
    return Outcome(expansion, parsed.warnings, details, partial(checks.verify_series, parsed.expr, x, p, order, expansion))
