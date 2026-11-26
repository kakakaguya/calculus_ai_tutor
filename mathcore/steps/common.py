"""建立解題步驟的共用工具。"""

from collections.abc import Iterable

import sympy as sp

from mathcore.parsing import make_symbol
from mathcore.printing import to_latex, to_text
from mathcore.schema import SolutionStep
from mathcore.steps.reasons import reason_for

# 合成函數內層的代號：優先用 u，若題目本身已有變數 u 就換下一個
_PLACEHOLDER_NAMES = ("u", "w", "t", "s")


def make_step(
    rule: str,
    title: str,
    formula: str,
    expression: sp.Basic,
    result: sp.Basic | None,
    parts: dict[str, sp.Basic | str] | None = None,
    substeps: Iterable[SolutionStep] = (),
) -> SolutionStep:
    """建立一個步驟：式子同時轉成文字與 LaTeX，parts 中的式子也轉成文字，並依規則附上說明。"""
    return SolutionStep(
        reason=reason_for(rule, parts or {}),
        rule=rule,
        title=title,
        formula=formula,
        expression=to_text(expression),
        result=None if result is None else to_text(result),
        expression_latex=to_latex(expression),
        result_latex="" if result is None else to_latex(result),
        parts={key: value if isinstance(value, str) else to_text(value) for key, value in (parts or {}).items()},
        substeps=tuple(substeps),
    )


def placeholder_for(expr: sp.Basic) -> sp.Symbol:
    """挑一個題目中沒用到的變數名稱，當作合成函數的內層代號。"""
    used = {str(s) for s in expr.free_symbols}
    name = next((n for n in _PLACEHOLDER_NAMES if n not in used), "u")
    return make_symbol(name)
