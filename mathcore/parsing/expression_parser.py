"""Safely turn an expression string (plain, Unicode or LaTeX) into a SymPy object.

Pipeline: LaTeX -> plain, Unicode -> ASCII, |x| -> abs(x), structural guards,
name whitelisting, then SymPy's parser with a namespace that holds nothing but
math objects (no builtins).
"""

import re
import warnings
from dataclasses import dataclass

import sympy as sp
from sympy.utilities.exceptions import SymPyDeprecationWarning
from sympy.parsing.sympy_parser import (
    convert_xor,
    function_exponentiation,
    implicit_application,
    implicit_multiplication,
    parse_expr,
    rationalize,
    standard_transformations,
)

from mathcore.parsing import guards
from mathcore.parsing.errors import ExpressionParseError, fail
from mathcore.parsing.latex_normalizer import latex_to_plain
from mathcore.parsing.names import rewrite_names
from mathcore.parsing.unicode_normalizer import normalize_unicode
from mathcore.parsing.vocabulary import FUNCTIONS, KNOWN_WORDS, build_namespace
from mathcore.schema import ErrorType, SourceFormat

_TRANSFORMATIONS = standard_transformations + (
    convert_xor,
    rationalize,
    implicit_multiplication,
    implicit_application,
    function_exponentiation,
)
# Constructors emitted by the transformations (and by evaluate=False); no builtins
# are reachable. User text cannot name these: the name rewriter rejects them first.
_PARSER_GLOBALS = {
    "__builtins__": {},
    "Integer": sp.Integer,
    "Float": sp.Float,
    "Rational": sp.Rational,
    "Symbol": sp.Symbol,
    "Add": sp.Add,
    "Mul": sp.Mul,
    "Pow": sp.Pow,
}
_RELATIONS = {"=": sp.Eq, "==": sp.Eq, "<": sp.Lt, "<=": sp.Le, ">": sp.Gt, ">=": sp.Ge}
_BARE_FUNCTION_ARGUMENT = re.compile(r"\b(" + "|".join(sorted(FUNCTIONS, key=len, reverse=True)) + r")\s+[A-Za-z0-9]")
_FUNCTION_NAME = re.compile(r"^[A-Za-z]+$")
_SCIENTIFIC = re.compile(r"(?<![A-Za-z0-9.])(\d+(?:\.\d+)?)[eE]([+-]?\d+)(?![A-Za-z0-9])")


@dataclass(frozen=True)
class ParsedExpression:
    expr: sp.Basic
    normalized_text: str
    source_format: SourceFormat
    warnings: tuple[str, ...] = ()


def _validate_declared(functions: tuple[str, ...] | list[str]) -> frozenset[str]:
    for name in functions:
        if not _FUNCTION_NAME.match(name) or name in KNOWN_WORDS:
            raise fail(ErrorType.UNSUPPORTED_SYNTAX, f"無效的自訂函數名稱「{name}」：functions 只放未知函數的名稱（例如 y），不要放要計算的式子")
    return frozenset(functions)


def _expand_scientific_notation(text: str) -> tuple[str, list[str]]:
    found = _SCIENTIFIC.findall(text)
    if not found:
        return text, []
    expanded = _SCIENTIFIC.sub(lambda m: f"({m.group(1)}*10^({m.group(2)}))", text)
    return expanded, [f"{mantissa}e{exponent} 視為科學記號 {mantissa}×10^{exponent}" for mantissa, exponent in found]


def _normalize(text: str) -> tuple[str, SourceFormat, list[str]]:
    source_format = SourceFormat.LATEX if "\\" in text else SourceFormat.PLAIN
    if source_format is SourceFormat.LATEX:
        text = latex_to_plain(text)
    text, warnings = _expand_scientific_notation(normalize_unicode(text))
    return " ".join(text.split()), source_format, warnings


def _sympy_parse(code: str, namespace: dict[str, object], original: str) -> sp.Expr:
    def run(evaluate: bool) -> object:
        with warnings.catch_warnings():
            # e.g. `x(1, 2)` multiplies by a tuple: SymPy only warns; treat it as invalid.
            warnings.simplefilter("error", SymPyDeprecationWarning)
            return parse_expr(
                code,
                local_dict=dict(namespace),
                global_dict=dict(_PARSER_GLOBALS),
                transformations=_TRANSFORMATIONS,
                evaluate=evaluate,
            )

    try:
        guards.check_numeric_growth(run(evaluate=False))
        expr = run(evaluate=True)
    except ExpressionParseError:
        raise
    except Exception as exc:  # SymPy raises SyntaxError, TypeError, TokenError, ...
        message = f"無法解析運算式「{original.strip()}」"
        if _BARE_FUNCTION_ARGUMENT.search(original):
            message += "；函數的參數請加上括號，例如 sin(x^2) 或 sin(x)^2"
        raise fail(ErrorType.PARSE_ERROR, message) from exc
    if not isinstance(expr, sp.Expr):
        raise fail(ErrorType.PARSE_ERROR, f"「{original.strip()}」不是單一運算式")
    return expr


def _combine(sides: list[sp.Expr], operators: list[str]) -> sp.Basic:
    relations = [_RELATIONS[op](left, right) for op, left, right in zip(operators, sides, sides[1:])]
    return relations[0] if len(relations) == 1 else sp.And(*relations)


def parse_expression(
    text: str,
    *,
    functions: tuple[str, ...] | list[str] = (),
    allow_relational: bool = False,
) -> ParsedExpression:
    """Parse one expression, equation or inequality. Raises ExpressionParseError."""
    guards.check_length(text)
    declared = _validate_declared(functions)
    normalized, source_format, warnings = _normalize(text)
    guards.check_length(normalized)
    code = guards.convert_abs_bars(normalized)
    guards.check_characters(code)
    guards.check_parentheses(code)
    guards.check_number_sizes(code)
    guards.check_differentials(code)

    side_texts, operators = guards.split_relations(code)
    if operators and not allow_relational:
        raise fail(ErrorType.UNSUPPORTED_SYNTAX, "這裡只接受運算式，不接受等式或不等式")

    namespace = build_namespace(declared)
    sides: list[sp.Expr] = []
    for side in side_texts:
        if not side.strip():
            raise fail(ErrorType.PARSE_ERROR, "等號或不等號的一側是空的")
        rewritten = rewrite_names(side, declared)
        warnings.extend(rewritten.warnings)
        sides.append(_sympy_parse(rewritten.text, namespace, side))

    expr = _combine(sides, operators) if operators else sides[0]
    return ParsedExpression(
        expr=expr,
        normalized_text=normalized,
        source_format=source_format,
        warnings=tuple(dict.fromkeys(warnings)),
    )
