"""Resolve every word in the expression to a whitelisted name.

`xy` becomes `x y`, `sinx` becomes `sin x`, aliases become canonical names, and
unknown function calls such as `foo(x)` or `eval(x)` are rejected. After this
step, every identifier SymPy sees is a key of `vocabulary.build_namespace`.
"""

import re
from dataclasses import dataclass

from mathcore.parsing.errors import fail
from mathcore.parsing.vocabulary import FUNCTIONS, KNOWN_WORDS, canonical
from mathcore.schema import ErrorType

_WORD = re.compile(r"[A-Za-z]+")
_TOKEN = re.compile(r"\d+(?:\.\d+)?|[A-Za-z]+|\*\*|\S")
_NUMBER = re.compile(r"\d+(?:\.\d+)?")


@dataclass(frozen=True)
class RewrittenNames:
    text: str
    warnings: tuple[str, ...]


def _split_word(word: str, known: frozenset[str]) -> list[str]:
    """Greedy longest-match split into known words and single letters."""
    pieces: list[str] = []
    index = 0
    while index < len(word):
        for length in range(len(word) - index, 1, -1):
            candidate = word[index : index + length]
            if candidate in known:
                pieces.append(candidate)
                index += length
                break
        else:
            pieces.append(word[index])
            index += 1
    return pieces


def _call_arguments(text: str, open_paren: int) -> str:
    depth = 0
    for index in range(open_paren, len(text)):
        depth += (text[index] == "(") - (text[index] == ")")
        if depth == 0:
            return text[open_paren + 1 : index]
    return text[open_paren + 1 :]


def _has_top_level_comma(arguments: str) -> bool:
    depth = 0
    for ch in arguments:
        depth += (ch == "(") - (ch == ")")
        if ch == "," and depth == 0:
            return True
    return False


def _bare_argument(tokens: list[str], start: int) -> list[str]:
    """`sin 2x cos x`: a function without parentheses takes [number][name], nothing more."""
    argument: list[str] = []
    index = start
    if index < len(tokens) and _NUMBER.fullmatch(tokens[index]):
        argument.append(tokens[index])
        index += 1
    if index < len(tokens) and tokens[index].isalpha() and tokens[index] not in FUNCTIONS:
        argument.append(tokens[index])
    return argument


def _wrap_bare_arguments(text: str) -> str:
    """Make `sin x cos x` mean sin(x)*cos(x) rather than SymPy's sin(x*cos(x))."""
    tokens = _TOKEN.findall(text)
    out: list[str] = []
    index = 0
    while index < len(tokens):
        token = tokens[index]
        out.append(token)
        index += 1
        argument = _bare_argument(tokens, index) if token in FUNCTIONS else []
        if not argument:
            continue
        index += len(argument)
        if index < len(tokens) and tokens[index] in ("^", "**"):
            raise fail(
                ErrorType.PARSE_ERROR,
                f"「{token} {' '.join(argument)}^…」有歧義；函數的參數請加上括號，"
                f"例如 {token}({' '.join(argument)}^2) 或 {token}({' '.join(argument)})^2",
            )
        out.append(f"({' '.join(argument)})")
    return " ".join(out)


def _log_warning(text: str, word_end: int) -> str | None:
    rest = text[word_end:]
    stripped = rest.lstrip()
    if stripped.startswith("("):
        open_paren = word_end + len(rest) - len(stripped)
        if _has_top_level_comma(_call_arguments(text, open_paren)):
            return None
    return "log 未指定底數，視為自然對數 ln"


class _NameRewriter:
    def __init__(self, text: str, declared: frozenset[str]) -> None:
        self._text = text
        self._declared = declared
        self._known = KNOWN_WORDS | declared
        self._warnings: list[str] = []
        self._called_letters: set[str] = set()
        self._plain_letters: set[str] = set()

    def rewrite(self) -> RewrittenNames:
        rewritten = _wrap_bare_arguments(_WORD.sub(self._replace, self._text))
        self._warn_letter_calls()
        return RewrittenNames(text=rewritten, warnings=tuple(dict.fromkeys(self._warnings)))

    def _replace(self, match: re.Match[str]) -> str:
        word = match.group()
        is_call = self._text[match.end() :].lstrip().startswith("(")
        pieces = [word] if word in self._known else _split_word(word, self._known)
        if len(pieces) > 1:
            self._check_split_call(word, pieces, is_call, match.start())
            self._warnings.append(f"「{word}」解讀為 {' * '.join(canonical(p) for p in pieces)}")
        if word == "log" or pieces[-1] == "log":
            warning = _log_warning(self._text, match.end())
            if warning:
                self._warnings.append(warning)
        self._track_letters(pieces, is_call)
        return " " + " ".join(canonical(piece) for piece in pieces) + " "

    def _check_split_call(self, word: str, pieces: list[str], is_call: bool, position: int) -> None:
        last = pieces[-1]
        if is_call and last not in FUNCTIONS and canonical(last) not in FUNCTIONS and last not in self._declared:
            raise fail(
                ErrorType.UNSUPPORTED_SYNTAX,
                f"未知的函數「{word}」；若是自訂函數請在 functions 宣告，若是乘法請加 *",
                position,
            )

    def _track_letters(self, pieces: list[str], is_call: bool) -> None:
        if "e" in pieces:
            self._warnings.append("e 解讀為自然常數 e ≈ 2.718")
        for index, piece in enumerate(pieces):
            if len(piece) != 1 or piece in self._declared:
                continue
            followed_by_call = is_call and index == len(pieces) - 1
            (self._called_letters if followed_by_call else self._plain_letters).add(piece)

    def _warn_letter_calls(self) -> None:
        for letter in sorted(self._called_letters - self._plain_letters - {"e"}):
            self._warnings.append(
                f"「{letter}(…)」被視為 {letter} 乘以括號內容；若 {letter} 是函數，請在 functions 宣告"
            )


def rewrite_names(text: str, declared: frozenset[str]) -> RewrittenNames:
    return _NameRewriter(text, declared).rewrite()


def called_as_functions(names: list[str], text: str) -> list[str]:
    """只保留在 text 中「每次出現都接著括號」的名稱，例如 y(x)。

    LLM 常把變數（x、積分變數 t）也宣告成函數；它們在式子裡會單獨出現（cos(t)/t），
    宣告成函數反而讓式子無法解析，所以移除。
    """
    return [name for name in names if not re.search(rf"(?<![A-Za-z]){re.escape(name)}(?![A-Za-z(])(?!\s*\()", text)]
