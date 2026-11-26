"""The whitelist of names an expression may use, and how each maps to SymPy.

Anything not listed here never reaches SymPy's parser, which is what keeps the
`eval` inside `parse_expr` from seeing attacker-controlled names.
"""

import string
from types import MappingProxyType

import sympy as sp

def variable_limit_integral(integrand: sp.Expr, variable: sp.Symbol, lower: sp.Expr, upper: sp.Expr) -> sp.Integral:
    """integral(f, t, a, b) → ∫_a^b f(t) dt（不計算）。上下限可以含其他變數，例如 integral(t*exp(-t), t, 0, x^2)。"""
    if not isinstance(variable, sp.Symbol):
        raise ValueError("integral 的第二個參數必須是積分變數，例如 integral(t*exp(-t), t, 0, x^2)")
    return sp.Integral(integrand, (variable, lower, upper))


FUNCTIONS = MappingProxyType(
    {
        "sin": sp.sin,
        "cos": sp.cos,
        "tan": sp.tan,
        "cot": sp.cot,
        "sec": sp.sec,
        "csc": sp.csc,
        "asin": sp.asin,
        "acos": sp.acos,
        "atan": sp.atan,
        "acot": sp.acot,
        "asec": sp.asec,
        "acsc": sp.acsc,
        "sinh": sp.sinh,
        "cosh": sp.cosh,
        "tanh": sp.tanh,
        "asinh": sp.asinh,
        "acosh": sp.acosh,
        "atanh": sp.atanh,
        "exp": sp.exp,
        "log": sp.log,
        "sqrt": sp.sqrt,
        "abs": sp.Abs,
        "sign": sp.sign,
        "floor": sp.floor,
        "ceiling": sp.ceiling,
        # 特殊函數：Engine 的結果（例如非初等積分）可能含有，必須能被讀回
        "erf": sp.erf,
        "erfc": sp.erfc,
        "erfi": sp.erfi,
        "gamma": sp.gamma,
        "fresnels": sp.fresnels,
        "fresnelc": sp.fresnelc,
        "Si": sp.Si,
        "Ci": sp.Ci,
        "Ei": sp.Ei,
        # 上下限含變數的積分（微積分基本定理的題目），不能用 Python 的 tuple 寫法，所以包成四個參數
        "integral": variable_limit_integral,
    }
)

CONSTANTS = MappingProxyType({"pi": sp.pi, "e": sp.E, "oo": sp.oo})

# Written forms that mean the same thing as a canonical name above.
ALIASES = MappingProxyType(
    {
        "ln": "log",
        "arcsin": "asin",
        "arccos": "acos",
        "arctan": "atan",
        "arccot": "acot",
        "arcsec": "asec",
        "arccsc": "acsc",
        "Abs": "abs",
        "ceil": "ceiling",
        "sgn": "sign",
        "integrate": "integral",
        "inf": "oo",
        "infinity": "oo",
        "lambda": "lamda",  # `lambda` is a Python keyword; SymPy spells the symbol `lamda`.
    }
)

GREEK = frozenset(
    {
        "alpha", "beta", "delta", "epsilon", "zeta", "eta", "theta",  # gamma 是 Γ 函數，不當變數
        "iota", "kappa", "lamda", "mu", "nu", "xi", "rho", "sigma", "tau",
        "phi", "chi", "psi", "omega",
    }
)

# Multi-letter words the name splitter recognises (single letters are always allowed).
KNOWN_WORDS = frozenset(FUNCTIONS) | frozenset(CONSTANTS) | frozenset(ALIASES) | GREEK

SINGLE_LETTERS = frozenset(string.ascii_letters)


def make_symbol(name: str) -> sp.Symbol:
    """Variables are real by default: this is a calculus course, not complex analysis."""
    return sp.Symbol(name, real=True)


def canonical(name: str) -> str:
    return ALIASES.get(name, name)


def build_namespace(declared_functions: frozenset[str]) -> dict[str, object]:
    """Every name the rewritten expression may contain, mapped to its SymPy object."""
    namespace: dict[str, object] = {letter: make_symbol(letter) for letter in SINGLE_LETTERS}
    namespace.update({name: make_symbol(name) for name in GREEK})
    namespace.update(FUNCTIONS)
    namespace.update(CONSTANTS)
    namespace.update({name: sp.Function(name) for name in declared_functions})
    return namespace
