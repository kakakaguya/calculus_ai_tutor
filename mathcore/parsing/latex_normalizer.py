"""Convert the LaTeX subset students and LLMs actually write into plain notation.

Only expression-level LaTeX is accepted. Operators such as \\int or \\lim describe
*what to do*, which belongs in ParsedProblem.operation, so they are rejected
with a hint instead of being half-translated.
"""

from mathcore.parsing.errors import fail
from mathcore.schema import ErrorType

_IGNORED = frozenset(
    {"left", "right", "displaystyle", "textstyle", "big", "Big", "bigl", "bigr",
     "Bigl", "Bigr", "quad", "qquad"}
)
_FRACTIONS = frozenset({"frac", "dfrac", "tfrac"})
_TEXT_WRAPPERS = frozenset({"operatorname", "mathrm", "text", "mathit"})
_OPERATIONS = frozenset(
    {"int", "iint", "iiint", "oint", "lim", "sum", "prod", "partial", "nabla", "limsup", "liminf"}
)
_REPLACEMENTS = {
    "cdot": "*", "times": "*", "ast": "*", "div": "/",
    "le": "<=", "leq": "<=", "leqslant": "<=",
    "ge": ">=", "geq": ">=", "geqslant": ">=",
    "lt": "<", "gt": ">",
    "infty": "oo",
    "lambda": "lamda", "varepsilon": "epsilon", "vartheta": "theta", "varphi": "phi",
}
_NAMES = frozenset(
    {"sin", "cos", "tan", "cot", "sec", "csc", "arcsin", "arccos", "arctan",
     "sinh", "cosh", "tanh", "ln", "log", "exp", "pi",
     "alpha", "beta", "gamma", "delta", "epsilon", "zeta", "eta", "theta",
     "iota", "kappa", "mu", "nu", "xi", "rho", "sigma", "tau", "phi", "chi",
     "psi", "omega"}
)
_SPACING = frozenset({",", ";", ":", "!", " "})


class _LatexConverter:
    def __init__(self, text: str) -> None:
        self._text = text
        self._pos = 0

    def convert(self) -> str:
        return self._sequence(closing_from=None)

    def _sequence(self, closing_from: int | None) -> str:
        """Convert until the end, or until the `}` matching the `{` at closing_from."""
        parts: list[str] = []
        while self._pos < len(self._text):
            ch = self._text[self._pos]
            if ch == "}":
                if closing_from is None:
                    raise fail(ErrorType.UNBALANCED_PARENTHESES, "多出一個 }", self._pos)
                self._pos += 1
                return "".join(parts)
            parts.append(self._token(ch))
        if closing_from is not None:
            raise fail(ErrorType.UNBALANCED_PARENTHESES, "{ 沒有對應的 }", closing_from)
        return "".join(parts)

    def _token(self, ch: str) -> str:
        if ch == "\\":
            return self._command()
        if ch == "{":
            return f"({self._braced()})"
        if ch == "^":
            self._pos += 1
            exponent = self._argument()
            return "^" + exponent if exponent.isdigit() else f"^({exponent})"
        if ch == "_":
            raise fail(ErrorType.UNSUPPORTED_SYNTAX, "不支援下標 _（例如 log 的底數請寫成 log(x, 2)）", self._pos)
        self._pos += 1
        return "" if ch == "$" else ch

    def _braced(self) -> str:
        start = self._pos
        self._pos += 1
        return self._sequence(closing_from=start)

    def _argument(self) -> str:
        """One LaTeX argument: a {group}, a \\command, or a single character."""
        while self._pos < len(self._text) and self._text[self._pos] == " ":
            self._pos += 1
        if self._pos >= len(self._text):
            raise fail(ErrorType.PARSE_ERROR, "LaTeX 指令後缺少參數", self._pos)
        ch = self._text[self._pos]
        if ch == "{":
            return self._braced()
        if ch == "\\":
            return self._command()
        self._pos += 1
        return ch

    def _command(self) -> str:
        start = self._pos
        self._pos += 1
        name_end = self._pos
        while name_end < len(self._text) and self._text[name_end].isalpha():
            name_end += 1
        name = self._text[self._pos : name_end]
        if not name:
            return self._escaped_symbol(start)
        self._pos = name_end
        return self._named_command(name, start)

    def _escaped_symbol(self, start: int) -> str:
        if self._pos < len(self._text) and self._text[self._pos] in _SPACING:
            self._pos += 1
            return " "
        raise fail(ErrorType.UNSUPPORTED_SYNTAX, "不支援的 LaTeX 跳脫字元", start)

    def _named_command(self, name: str, start: int) -> str:
        if name in _IGNORED:
            return ""
        if name in _OPERATIONS:
            raise fail(
                ErrorType.UNSUPPORTED_SYNTAX,
                f"\\{name} 代表一種運算，請放在 operation 欄位（例如 integrate、limit），"
                "expression 只放被運算的式子",
                start,
            )
        if name in _FRACTIONS:
            numerator = self._argument()
            denominator = self._argument()
            return f"(({numerator})/({denominator}))"
        if name == "sqrt":
            return self._sqrt()
        if name in _TEXT_WRAPPERS:
            return self._argument()
        if name in _REPLACEMENTS:
            return _REPLACEMENTS[name]
        if name in _NAMES:
            return name
        raise fail(ErrorType.UNSUPPORTED_SYNTAX, f"不支援的 LaTeX 指令 \\{name}", start)

    def _sqrt(self) -> str:
        if self._pos < len(self._text) and self._text[self._pos] == "[":
            close = self._text.find("]", self._pos)
            if close == -1:
                raise fail(ErrorType.UNBALANCED_PARENTHESES, "[ 沒有對應的 ]", self._pos)
            index = latex_to_plain(self._text[self._pos + 1 : close])
            self._pos = close + 1
            return f"(({self._argument()})^(1/({index})))"
        return f"sqrt({self._argument()})"


def latex_to_plain(text: str) -> str:
    return _LatexConverter(text).convert()
