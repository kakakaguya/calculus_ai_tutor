"""隱函數微分：由方程式 F(x, y) = G(x, y) 求 dy/dx（或 d²y/dx²），y 是 x 的函數。

公式：令 H = F − G，dy/dx = −H_x / H_y（H_x、H_y 是把 y 當成獨立變數的偏導數）；
二階時把 y' 再對 x 微分一次（y 的偏導數乘上 y'）。
解題步驟則照課本的作法呈現（兩邊同時微分 → 解出 y'），見 mathcore.steps.implicit。
"""

from functools import partial
from typing import Any

import sympy as sp
from sympy.core.function import AppliedUndef

from mathcore.engine.algebra import substitution_map
from mathcore.engine.common import EngineFailure, Outcome, check_int, parse, symbol_named, tidy, to_text
from mathcore.parsing import make_symbol
from mathcore.schema import ErrorType, SolutionStep
from mathcore.steps.implicit import implicit_steps, point_step
from mathcore.verifier import checks
from mathcore.verifier.budget import DEFAULT_STEPS_SECONDS, call_with_time_limit
from mathcore.verifier.symbolic import symbolic_zero

MAX_IMPLICIT_ORDER = 2  # 隱函數微分的階數上限（一階、二階）
_NO_STEPS = "此題無法產生逐步解題過程"


def equation_sides(relation: sp.Basic) -> tuple[sp.Expr, sp.Expr]:
    """等式 → (左邊, 右邊)；沒有等號時視為「式子 = 0」；不等式不接受。"""
    if isinstance(relation, sp.Equality):
        return relation.lhs, relation.rhs
    if isinstance(relation, sp.Rel) or relation in (sp.true, sp.false):
        raise EngineFailure(ErrorType.INVALID_ARGUMENT, "隱函數微分需要一個等式（例如 x^2 + y^2 = 25），不能是不等式")
    return relation, sp.Integer(0)


def dependent_as_symbol(expr: sp.Expr, y: sp.Symbol) -> sp.Expr:
    """題目寫成 y(x) 時，換回變數 y（計算時 y 當成獨立變數，步驟中再看成 x 的函數）。"""
    return expr.replace(lambda e: isinstance(e, AppliedUndef) and e.func.__name__ == y.name, lambda e: y)


def independent_variable(H: sp.Expr, y: sp.Symbol, variable: str | None) -> sp.Symbol:
    """決定自變數：有指定就用；沒指定時取除了 y 以外唯一的變數。"""
    if variable is not None:
        x = symbol_named(variable)
        if x == y:
            raise EngineFailure(ErrorType.INVALID_ARGUMENT, f"自變數 variable 和應變數 dependent 不能都是 {y}")
        return x
    others = sorted(H.free_symbols - {y}, key=str)
    if len(others) == 1:
        return others[0]
    if not others:
        return make_symbol("x")
    names = ", ".join(str(s) for s in others)
    raise EngineFailure(ErrorType.MISSING_VARIABLE, f"方程式除了 {y} 還有多個變數（{names}），請指定要對哪個變數微分")


def implicit_derivative(H: sp.Expr, x: sp.Symbol, y: sp.Symbol, order: int) -> tuple[sp.Expr, sp.Expr]:
    """回傳（y', 第 order 階導數），都以 x、y 表示，尚未化簡。"""
    first = -sp.diff(H, x) / sp.diff(H, y)
    current = first
    for _ in range(order - 1):
        current = sp.diff(current, x) + sp.diff(current, y) * first
    return first, current


def point_map(point: dict[str, Any] | None, x: sp.Symbol, y: sp.Symbol) -> dict[sp.Symbol, sp.Expr] | None:
    """{"x": "1", "y": "2"} → {x: 1, y: 2}；一定要同時有 x 和 y 的座標。"""
    if point is None:
        return None
    mapping = substitution_map(point)
    if set(mapping) != {x, y}:
        raise EngineFailure(ErrorType.INVALID_ARGUMENT, f'point 要同時給 {x} 和 {y} 的座標，例如 {{"{x}": "1", "{y}": "2"}}')
    return mapping


def _value_at(
    H: sp.Expr, general: sp.Expr, mapping: dict[sp.Symbol, sp.Expr], x: sp.Symbol, y: sp.Symbol, warnings: list[str]
) -> sp.Expr:
    """導數在指定點的值；點不在曲線上時加上提醒，分母為 0（鉛直切線）時回報 DOMAIN_ERROR。"""
    where = f"({mapping[x]}, {mapping[y]})"
    if symbolic_zero(H.subs(mapping, simultaneous=True)) is False:
        warnings.append(f"點 {where} 不在曲線上（代入方程式兩邊不相等），以下只是公式在該點的值")
    value = sp.simplify(general.subs(mapping, simultaneous=True))
    if value.has(sp.zoo, sp.nan) or value.is_finite is False:
        raise EngineFailure(ErrorType.DOMAIN_ERROR, f"在點 {where}，{y}' 的分母為 0（切線是鉛直的或該點不光滑），導數不存在")
    return value


def implicit_differentiate(
    expression: str,
    variable: str | None = None,
    dependent: str = "y",
    order: int = 1,
    point: dict[str, Any] | None = None,
    functions: tuple[str, ...] = (),
) -> Outcome:
    """隱函數微分：由方程式求 dy/dx。

    expression：方程式，例如 "x^2 + y^2 = 25"（沒有等號時視為「= 0」）
    variable：自變數，不填時自動取 y 以外唯一的變數（通常是 x）
    dependent：應變數（x 的函數）的名稱，預設 "y"
    order：1 為 dy/dx，2 為 d²y/dx²
    point：要求值的點，例如 {"x": "1", "y": "2"}（切線斜率）；不填時回傳以 x、y 表示的式子
    functions：自訂函數名稱；題目把 y 寫成 y(x) 時可放 ["y"]

    結果以 x 與 y 表示（有 point 時為該點的值，式子放在 details["general"]）；
    化簡前的形式放在 details["unsimplified"]。
    """
    check_int(order, "order", 1, MAX_IMPLICIT_ORDER)
    parsed = parse(expression, functions, allow_relational=True)
    y = symbol_named(dependent)
    lhs, rhs = (dependent_as_symbol(side, y) for side in equation_sides(parsed.expr))
    H = lhs - rhs
    if y not in H.free_symbols:
        raise EngineFailure(ErrorType.INVALID_ARGUMENT, f"方程式不含 {y}，不是隱函數（一般函數請用 differentiate）")
    x = independent_variable(H, y, variable)
    mapping = point_map(point, x, y)
    first, raw = implicit_derivative(H, x, y, order)
    best, unsimplified = tidy(raw)
    first_shown = best if order == 1 else tidy(first)[0]
    details: dict[str, Any] = {"variable": str(x), "dependent": str(y), "order": order}
    if unsimplified is not None:
        details["unsimplified"] = to_text(unsimplified)
    warnings = list(parsed.warnings)
    steps = call_with_time_limit(lambda: implicit_steps(lhs, rhs, x, y, first_shown, best, order), DEFAULT_STEPS_SECONDS)
    if steps is None:
        warnings.append(_NO_STEPS)
    if mapping is None:
        check = partial(checks.verify_implicit_derivative, H, x, y, order, best)
        return Outcome(best, tuple(warnings), details, check, steps or ())
    value = _value_at(H, best, mapping, x, y, warnings)
    details["general"] = to_text(best)
    details["point"] = {str(k): to_text(v) for k, v in mapping.items()}
    shown: tuple[SolutionStep, ...] = (*steps, point_step(best, mapping, value, x, y, order)) if steps else ()
    check = partial(checks.verify_implicit_at_point, H, x, y, order, best, mapping, value)
    return Outcome(value, tuple(warnings), details, check, shown)
