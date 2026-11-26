"""讀取 LLM 輸出的 JSON。

模型常把 LaTeX 指令直接寫進 JSON 字串（"\\frac{1}{2}" 只寫了一個反斜線），
JSON 會把 \\f、\\t、\\b、\\r 當成跳脫字元，結果變成「跳頁字元 + rac{1}{2}」。
這裡在 json.loads 之前，把「反斜線 + 兩個以上字母」補成兩個反斜線；
真正的跳脫字元（單一字母如 \\n、\\t，以及 \\uXXXX）保持不變。
"""

import json
import re
from typing import Any

# 已經正確的 \\\\，或「反斜線 + 字母」
_BACKSLASH_WORD = re.compile(r"\\\\|\\([a-zA-Z]+)")
_UNICODE_ESCAPE = re.compile(r"u[0-9a-fA-F]{4}")
# 以 n 開頭的 LaTeX 指令；其他 \n + 英文字母（例如換行後接 The）視為真正的換行
_N_COMMANDS = frozenset({"neq", "ne", "nabla", "not", "nu", "ni", "newline", "notin"})


def _fix(match: re.Match[str]) -> str:
    word = match.group(1)
    if word is None or len(word) == 1 or _UNICODE_ESCAPE.match(word):
        return match.group(0)
    if word[0] == "n" and word not in _N_COMMANDS:
        return match.group(0)
    return "\\" + match.group(0)


def keep_latex(raw: str) -> str:
    """把 JSON 文字中 LaTeX 指令的反斜線補成兩個。"""
    return _BACKSLASH_WORD.sub(_fix, raw)


def load_json(raw: str) -> Any:
    """json.loads，但保留字串中的 LaTeX 指令。格式錯誤時拋出 ValueError（json.JSONDecodeError）。"""
    return json.loads(keep_latex(raw))
