"""梯度與方向導數的解題步驟：

1. 對每個變數偏微分（其他變數當成常數，底下沿用一般微分的步驟樹）
2. 把偏導數排成梯度向量
3. （有指定點）代入點的座標
4. （方向導數）把方向向量化成單位向量，再和梯度做內積
"""

import sympy as sp

from mathcore.printing import to_latex
from mathcore.schema import SolutionStep
from mathcore.steps.common import make_step
from mathcore.steps.derivative import derivative_steps

Point = dict[sp.Symbol, sp.Expr]


def _point_text(point: Point, xs: tuple[sp.Symbol, ...]) -> str:
    return "(" + ", ".join(to_latex(point[x]) for x in xs) + ")"


def gradient_steps(
    f: sp.Expr, xs: tuple[sp.Symbol, ...], general: tuple[sp.Expr, ...], point: Point | None, values: tuple[sp.Expr, ...]
) -> tuple[SolutionStep, ...]:
    """偏導數 → 梯度 →（代入點）。"""
    partials = [
        make_step(
            "partial_derivative", f"對 {x} 偏微分", f"∂f/∂{x}：其他變數當成常數", f, g, {"variable": x},
            derivative_steps(f, x),
        )
        for x, g in zip(xs, general)
    ]
    names = ", ".join(f"∂f/∂{x}" for x in xs)
    steps = [*partials, make_step("gradient", "梯度", f"∇f = ({names})", f, sp.Tuple(*general), {})]
    if point is not None:
        where = _point_text(point, xs)
        steps.append(
            make_step(
                "evaluate_at_point", f"代入點 {where}", "把每個變數換成點的座標",
                sp.Tuple(*general), sp.Tuple(*values), {"point": where},
            )
        )
    return tuple(steps)


def directional_steps(
    f: sp.Expr,
    xs: tuple[sp.Symbol, ...],
    general: tuple[sp.Expr, ...],
    point: Point | None,
    values: tuple[sp.Expr, ...],
    direction: tuple[tuple[sp.Expr, ...], sp.Expr, tuple[sp.Expr, ...]],
    value: sp.Expr,
) -> tuple[SolutionStep, ...]:
    """梯度的步驟 → 單位向量 → 內積。direction 是（方向向量, 長度, 單位向量）。"""
    v, length, u = direction
    unit = make_step("unit_vector", "化成單位向量", "u = v / |v|", sp.Tuple(*v), sp.Tuple(*u), {"length": length})
    dot = sp.Add(*[sp.Mul(g, c, evaluate=False) for g, c in zip(values, u)], evaluate=False)
    product = make_step("dot_product", "方向導數 = 梯度 · 單位向量", "D_u f = ∇f · u", dot, value, {})
    return (*gradient_steps(f, xs, general, point, values), unit, product)
