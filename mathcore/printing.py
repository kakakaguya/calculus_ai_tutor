"""SymPy 物件 → 文字。整個 mathcore 共用，確保輸出的式子都能再被解析器讀回。"""

from typing import Any

import sympy as sp
from sympy.printing.str import StrPrinter


class _TutorPrinter(StrPrinter):
    """輸出格式與 SymPy 預設相同，只把自然常數印成 e（預設是 E），讓結果能再被解析器讀回。"""

    def _print_Exp1(self, expr: sp.Basic) -> str:
        return "e"


def to_latex(expr: Any) -> str:
    """SymPy 物件 → LaTeX。自然對數寫成 \\ln（台灣課本的寫法），避免學生誤以為是以 10 為底。"""
    return sp.latex(expr, ln_notation=True)


def to_text(expr: Any) -> str:
    """把 SymPy 物件轉成文字（結果、details、解題步驟中的式子都用這個）。"""
    return _TutorPrinter().doprint(expr)
