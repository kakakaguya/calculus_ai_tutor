"""多變數函數：梯度 ∇f 與方向導數 D_u f。

梯度是向量，結果以 sp.Tuple 表示；每個分量另外放在 details["components"]（文字），
讓多步驟計算可以用 $k[1]、$k[2] 引用。
方向導數 = 梯度 · 單位向量；方向向量不是單位向量時會先除以長度。
"""

from functools import partial
from typing import Any

import sympy as sp

from mathcore.engine.algebra import substitution_map
from mathcore.engine.common import EngineFailure, Outcome, parse, parse_value, symbol_named, tidy, to_text
from mathcore.schema import ErrorType
from mathcore.steps.multivariable import directional_steps, gradient_steps
from mathcore.verifier import checks
from mathcore.verifier.budget import DEFAULT_STEPS_SECONDS, call_with_time_limit
from mathcore.verifier.symbolic import symbolic_zero

_NO_STEPS = "此題無法產生逐步解題過程"
Point = dict[sp.Symbol, sp.Expr]


def variables_of(f: sp.Expr, names: list[str] | None) -> tuple[sp.Symbol, ...]:
    """梯度的變數順序：有指定就照指定，否則依名稱排序（x, y, z）。"""
    if names:
        symbols = tuple(symbol_named(name) for name in names)
        if len(set(symbols)) != len(symbols):
            raise EngineFailure(ErrorType.INVALID_ARGUMENT, "variables 有重複的變數")
        return symbols
    symbols = tuple(sorted(f.free_symbols, key=str))
    if not symbols:
        raise EngineFailure(ErrorType.INVALID_ARGUMENT, "函數沒有變數，無法求梯度")
    return symbols


def point_of(point: dict[str, Any] | None, xs: tuple[sp.Symbol, ...]) -> Point | None:
    """{"x": "1", "y": "1"} → {x: 1, y: 1}；每個變數都要有座標。"""
    if point is None:
        return None
    mapping = substitution_map(point)
    if set(mapping) != set(xs):
        names = "、".join(str(x) for x in xs)
        raise EngineFailure(ErrorType.INVALID_ARGUMENT, f"point 要給每個變數（{names}）的座標，例如 {{\"x\": \"1\", \"y\": \"2\"}}")
    return mapping


def _at(expr: sp.Expr, point: Point | None) -> sp.Expr:
    """代入點（沒有點時原樣傳回）；結果無定義時回報 DOMAIN_ERROR。"""
    if point is None:
        return expr
    value = sp.simplify(expr.subs(point, simultaneous=True))
    if value.has(sp.zoo, sp.nan) or value.is_finite is False:
        raise EngineFailure(ErrorType.DOMAIN_ERROR, "函數在這個點不可微分（偏導數無定義）")
    return value


def unit_vector(vector: list[Any], n: int) -> tuple[tuple[sp.Expr, ...], sp.Expr, tuple[sp.Expr, ...]]:
    """回傳（方向向量, 長度, 單位向量）。"""
    if not isinstance(vector, list) or len(vector) != n:
        raise EngineFailure(ErrorType.INVALID_ARGUMENT, f"vector 要有 {n} 個分量（和變數個數相同），例如 [\"3\", \"-4\"]")
    v = tuple(parse_value(component) for component in vector)
    length = sp.sqrt(sum(c**2 for c in v))
    if symbolic_zero(length) is True:
        raise EngineFailure(ErrorType.INVALID_ARGUMENT, "方向向量不能是零向量")
    return v, sp.simplify(length), tuple(sp.simplify(c / length) for c in v)


def _partials(f: sp.Expr, xs: tuple[sp.Symbol, ...]) -> tuple[sp.Expr, ...]:
    return tuple(tidy(sp.diff(f, x))[0] for x in xs)


def _details(xs: tuple[sp.Symbol, ...], point: Point | None) -> dict[str, Any]:
    details: dict[str, Any] = {"variables": [str(x) for x in xs]}
    if point is not None:
        details["point"] = {str(x): to_text(point[x]) for x in xs}
    return details


def gradient(
    expression: str, variables: list[str] | None = None, point: dict[str, Any] | None = None, functions: tuple[str, ...] = ()
) -> Outcome:
    """梯度：∇f = (∂f/∂x, ∂f/∂y, …)。

    expression：多變數函數，例如 "ln(x^2 + y^2) + e^(x*y)"
    variables：變數順序，例如 ["x", "y"]；不填時依名稱排序
    point：要求值的點，例如 {"x": "1", "y": "1"}；不填時回傳以變數表示的梯度
    """
    parsed = parse(expression, functions)
    f = parsed.expr
    xs = variables_of(f, variables)
    mapping = point_of(point, xs)
    general = _partials(f, xs)
    values = tuple(_at(g, mapping) for g in general)
    details = {**_details(xs, mapping), "components": [to_text(v) for v in values]}
    if mapping is not None:
        details["general"] = [to_text(g) for g in general]
    warnings = list(parsed.warnings)
    steps = call_with_time_limit(lambda: gradient_steps(f, xs, general, mapping, values), DEFAULT_STEPS_SECONDS)
    if steps is None:
        warnings.append(_NO_STEPS)
    check = partial(checks.verify_gradient, f, xs, values, mapping)
    return Outcome(sp.Tuple(*values), tuple(warnings), details, check, steps or ())


def directional_derivative(
    expression: str,
    vector: list[Any],
    variables: list[str] | None = None,
    point: dict[str, Any] | None = None,
    functions: tuple[str, ...] = (),
) -> Outcome:
    """方向導數：D_u f = ∇f · u（u 是 vector 方向的單位向量），同時算出梯度。

    expression：多變數函數
    vector：方向向量，例如 ["3", "-4"]；不是單位向量時自動除以長度
    variables：變數順序（和 vector、point 對應），不填時依名稱排序
    point：要求值的點，例如 {"x": "1", "y": "1"}；不填時回傳以變數表示的式子
    """
    parsed = parse(expression, functions)
    f = parsed.expr
    xs = variables_of(f, variables)
    mapping = point_of(point, xs)
    v, length, u = unit_vector(vector, len(xs))
    general = _partials(f, xs)
    values = tuple(_at(g, mapping) for g in general)
    general_value = tidy(sum(g * c for g, c in zip(general, u)))[0]
    value = tidy(sum(g * c for g, c in zip(values, u)))[0] if mapping is not None else general_value
    details = {
        **_details(xs, mapping),
        "gradient": [to_text(g) for g in values],
        "unit_vector": [to_text(c) for c in u],
    }
    if mapping is not None:
        details["general"] = to_text(general_value)
    warnings = list(parsed.warnings)
    steps = call_with_time_limit(
        lambda: directional_steps(f, xs, general, mapping, values, (v, length, u), value), DEFAULT_STEPS_SECONDS
    )
    if steps is None:
        warnings.append(_NO_STEPS)
    check = partial(checks.verify_directional_derivative, f, xs, u, value, mapping)
    return Outcome(value, tuple(warnings), details, check, steps or ())
