"""隱函數微分的解題步驟（課本的作法）：

1. 把 y 看成 x 的函數，等號兩邊同時對 x 微分（含 y 的項用連鎖律乘上 y'）
2. 把含 y' 的項移到同一邊，除以 y' 的係數，得到 y'
3. （二階）把 y' 再對 x 微分一次，並把 y' 代回
4. （有指定點）把點的座標代入

兩邊的微分步驟沿用一般微分的步驟樹（y(x) 會標示為 implicit_function 規則），
最後把顯示用的 y(x)、d/dx y(x) 換成課本的寫法 y、y'。
"""

import re

import sympy as sp

from mathcore.printing import to_latex, to_text
from mathcore.schema import SolutionStep
from mathcore.steps.common import make_step
from mathcore.steps.derivative import derivative_steps, prefer_simpler


def prime_symbol(y: sp.Symbol, order: int = 1) -> sp.Symbol:
    """顯示用的 y'、y''（只用在步驟的式子裡，不會再被解析）。"""
    return sp.Symbol(f"{y.name}{chr(39) * order}")


def _display(expr: sp.Expr, x: sp.Symbol, y: sp.Symbol) -> sp.Expr:
    """把 d/dx y(x) 換成 y'、y(x) 換成 y。"""
    function = sp.Function(y.name)(x)
    return expr.subs(sp.Derivative(function, x), prime_symbol(y)).subs(function, y)


class _Notation:
    """把步驟文字中的 y(x) 寫法換成 y、y'（LaTeX 與純文字都處理）。"""

    def __init__(self, x: sp.Symbol, y: sp.Symbol) -> None:
        function = sp.Function(y.name)(x)
        self._pairs = [
            (to_latex(sp.Derivative(function, x)), f"{to_latex(y)}'"),
            (to_text(sp.Derivative(function, x)), f"{y}'"),
            (to_text(function), str(y)),
        ]
        # y{\left(x \right)} 和 y^{2}{\left(x \right)}：拿掉後面的 {\left(x \right)}
        argument = re.escape(f"{{\\left({to_latex(x)} \\right)}}")
        self._latex_call = re.compile(f"({re.escape(to_latex(y))}(?:\\^{{[^{{}}]*}})?){argument}")

    def text(self, value: str) -> str:
        for old, new in self._pairs:
            value = value.replace(old, new)
        return self._latex_call.sub(r"\1", value)

    def step(self, step: SolutionStep) -> SolutionStep:
        return step.model_copy(
            update={
                "expression": self.text(step.expression),
                "result": None if step.result is None else self.text(step.result),
                "expression_latex": self.text(step.expression_latex),
                "result_latex": self.text(step.result_latex),
                "reason": self.text(step.reason),
                "parts": {key: self.text(value) for key, value in step.parts.items()},
                "substeps": tuple(self.step(sub) for sub in step.substeps),
            }
        )


def _point_text(mapping: dict[sp.Symbol, sp.Expr], x: sp.Symbol, y: sp.Symbol) -> str:
    return f"({to_latex(mapping[x])}, {to_latex(mapping[y])})"


def point_step(
    answer: sp.Expr, mapping: dict[sp.Symbol, sp.Expr], value: sp.Expr, x: sp.Symbol, y: sp.Symbol, order: int
) -> SolutionStep:
    """把點的座標代入 y'（或 y''）的式子。"""
    where = _point_text(mapping, x, y)
    return make_step(
        "substitute_point", f"代入點 {where}", f"{x} = {mapping[x]}、{y} = {mapping[y]}",
        sp.Eq(prime_symbol(y, order), answer, evaluate=False), value, {"variable": x, "dependent": y, "point": where},
    )


def implicit_steps(
    lhs: sp.Expr, rhs: sp.Expr, x: sp.Symbol, y: sp.Symbol, first: sp.Expr, answer: sp.Expr, order: int
) -> tuple[SolutionStep, ...]:
    """first 是化簡後的 y'，answer 是最後的答案（一階時與 first 相同）。"""
    function = sp.Function(y.name)(x)
    left, right = lhs.subs(y, function), rhs.subs(y, function)
    sides = derivative_steps(left, x) + derivative_steps(right, x)
    differentiated = sp.Eq(_display(sp.diff(left, x), x, y), _display(sp.diff(right, x), x, y), evaluate=False)
    names = {"variable": x, "dependent": y}
    steps = [
        make_step(
            "implicit_differentiation", f"等號兩邊同時對 {x} 微分", f"{y} 是 {x} 的函數，含 {y} 的項要乘上 {y}'",
            sp.Eq(lhs, rhs, evaluate=False), differentiated, names, sides,
        )
    ]
    F = lhs - rhs
    coefficient, rest = prefer_simpler(sp.diff(F, y)), prefer_simpler(-sp.diff(F, x))
    collected = sp.Eq(sp.Mul(coefficient, prime_symbol(y), evaluate=False), rest, evaluate=False)
    steps.append(
        make_step(
            "solve_for_derivative", f"解出 {y}'", f"把含 {y}' 的項移到同一邊，再除以 {y}' 的係數",
            collected, sp.Eq(prime_symbol(y), first, evaluate=False), {**names, "coefficient": coefficient},
        )
    )
    if order == 2:
        steps.append(
            make_step(
                "implicit_second_derivative", f"再對 {x} 微分一次", f"{y}'' = d/d{x}({y}')，過程中出現的 {y}' 代回上式",
                sp.Eq(prime_symbol(y), first, evaluate=False), sp.Eq(prime_symbol(y, 2), answer, evaluate=False), names,
            )
        )
    notation = _Notation(x, y)
    return tuple(notation.step(step) for step in steps)
