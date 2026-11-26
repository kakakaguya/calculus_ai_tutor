"""Structural checks that run before (and right after) SymPy sees the text.

These are the safety boundary: after `check_characters`, the text can only hold
letters, digits, arithmetic operators, parentheses, commas and decimal points.
"""

import math
import re

import sympy as sp

from mathcore.parsing.errors import fail
from mathcore.schema import ErrorType

MAX_LENGTH = 1000
MAX_DEPTH = 30
MAX_DIGITS_PER_NUMBER = 30
MAX_RESULT_DIGITS = 10_000
_MAX_EXPONENT_LOG10 = 6

_ALLOWED = re.compile(r"[A-Za-z0-9 .+\-*/^(),=<>]")
_OPERATOR_BEFORE_BAR = set("+-*/^(,=<>")
_RELATION = re.compile(r"<=|>=|==|=|<|>")
# dy/dx, d/dx, d^2y/dx^2 (also after LaTeX conversion: ((d)/(dx))).
_DERIVATIVE_NOTATION = re.compile(
    r"(?<![A-Za-z])d(?:\^\(?\d+\)?)?[A-Za-z]?\)*\s*/\s*\(*d[A-Za-z](?![A-Za-z])"
)
_TRAILING_DIFFERENTIAL = re.compile(r"(?<![A-Za-z])d[A-Za-z]\s*$")


def check_length(text: str) -> None:
    if not text.strip():
        raise fail(ErrorType.EMPTY_INPUT, "運算式是空的")
    if len(text) > MAX_LENGTH:
        raise fail(ErrorType.INPUT_TOO_LONG, f"運算式超過 {MAX_LENGTH} 個字元")


def convert_abs_bars(text: str) -> str:
    """|x - 1| -> abs(x - 1). A bar opens after an operator (or nothing open), else closes."""
    out: list[str] = []
    open_bars: list[int] = []
    previous = ""
    for index, ch in enumerate(text):
        if ch != "|":
            out.append(ch)
            previous = ch if not ch.isspace() else previous
            continue
        if open_bars and previous not in _OPERATOR_BEFORE_BAR:
            out.append(")")
            open_bars.pop()
            previous = ")"
        else:
            out.append(" abs(")  # Leading space keeps `ln|x|` from gluing into `lnabs`.
            open_bars.append(index)
            previous = "("
    if open_bars:
        raise fail(ErrorType.UNBALANCED_PARENTHESES, "絕對值符號 | 沒有成對", open_bars[-1])
    return "".join(out)


def check_characters(text: str) -> None:
    for index, ch in enumerate(text):
        if not _ALLOWED.fullmatch(ch):
            raise fail(ErrorType.INVALID_CHARACTER, f"不支援的字元「{ch}」", index)
        if ch == "." and not (index + 1 < len(text) and text[index + 1].isdigit()):
            raise fail(ErrorType.INVALID_CHARACTER, "小數點後面必須是數字", index)
    if "//" in text:
        raise fail(ErrorType.UNSUPPORTED_SYNTAX, "不支援 //，除法請用 /", text.index("//"))


def check_differentials(text: str) -> None:
    """Calculus notation that would otherwise silently parse as products of d and x."""
    if match := _DERIVATIVE_NOTATION.search(text):
        raise fail(
            ErrorType.UNSUPPORTED_SYNTAX,
            "導數記號（如 dy/dx）代表運算，請用 operation=differentiate，expression 只放函數",
            match.start(),
        )
    if match := _TRAILING_DIFFERENTIAL.search(text):
        raise fail(
            ErrorType.UNSUPPORTED_SYNTAX,
            f"「{match.group().strip()}」是積分變數，請放在 variable 欄位，expression 只放被積函數",
            match.start(),
        )


def check_parentheses(text: str) -> None:
    open_positions: list[int] = []
    for index, ch in enumerate(text):
        if ch == "(":
            open_positions.append(index)
            if len(open_positions) > MAX_DEPTH:
                raise fail(ErrorType.UNSUPPORTED_SYNTAX, f"括號巢狀超過 {MAX_DEPTH} 層", index)
        elif ch == ")":
            if not open_positions:
                raise fail(ErrorType.UNBALANCED_PARENTHESES, "多出一個右括號 )", index)
            open_positions.pop()
    if open_positions:
        raise fail(ErrorType.UNBALANCED_PARENTHESES, "左括號 ( 沒有對應的右括號", open_positions[-1])


def check_number_sizes(text: str) -> None:
    for match in re.finditer(r"\d+", text):
        if len(match.group()) > MAX_DIGITS_PER_NUMBER:
            raise fail(
                ErrorType.UNSUPPORTED_SYNTAX,
                f"數字超過 {MAX_DIGITS_PER_NUMBER} 位",
                match.start(),
            )


def split_relations(text: str) -> tuple[list[str], list[str]]:
    """Split `a <= b < c` at top-level relation operators into sides and operators."""
    sides: list[str] = []
    operators: list[str] = []
    depth = 0
    start = 0
    index = 0
    while index < len(text):
        ch = text[index]
        depth += (ch == "(") - (ch == ")")
        match = _RELATION.match(text, index) if ch in "<>=" else None
        if match is None:
            index += 1
            continue
        if depth:
            raise fail(ErrorType.UNSUPPORTED_SYNTAX, "括號內不能有 = 或不等號", index)
        sides.append(text[start:index])
        operators.append(match.group())
        index = start = match.end()
    sides.append(text[start:])
    return sides, operators


def _log10_bound(node: sp.Basic) -> float:
    """Upper bound on log10 of |value| (and of its denominator) for a symbol-free tree."""
    if isinstance(node, sp.Rational):
        return math.log10(max(abs(int(node.p)), abs(int(node.q)), 1))
    if isinstance(node, sp.Float):
        return max(math.log10(abs(float(node))), 0) if node else 0.0
    if isinstance(node, sp.Pow):
        exponent_bound = _log10_bound(node.exp)
        if exponent_bound > _MAX_EXPONENT_LOG10:
            return math.inf
        return abs(float(node.exp)) * _log10_bound(node.base)
    child_bounds = [_log10_bound(arg) for arg in node.args]
    if isinstance(node, (sp.Add, sp.Mul)):
        return sum(child_bounds) + 1
    return max(child_bounds, default=0.0)


def check_numeric_growth(unevaluated: sp.Basic) -> None:
    """Reject inputs like 9^9^9^9 before SymPy tries to evaluate them (and hangs)."""
    if not unevaluated.free_symbols:
        if _log10_bound(unevaluated) > MAX_RESULT_DIGITS:
            raise fail(ErrorType.UNSUPPORTED_SYNTAX, "數值過大（例如多層次方），無法計算")
        return
    for arg in unevaluated.args:
        check_numeric_growth(arg)
