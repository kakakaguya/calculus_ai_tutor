"""多步驟計算中的參照：讓 LLM 用 $1、$2[1] 引用前面步驟的結果，而不是自己抄寫式子。

    $k      第 k 步的結果（級數用去掉餘項的多項式）
    $k[i]   第 k 步（解方程式）的第 i 個解；梯度則是第 i 個分量。i 從 1 開始

代入時一律加上括號，避免 $1^2 這類寫法改變運算順序。
"""

import re
from typing import Any

from mathcore.schema import EngineResult, Operation

_REFERENCE = re.compile(r"\$(\d+)(?:\[(\d+)\])?")


class ReferenceError_(Exception):
    """參照無效（步驟不存在、沒有第 i 個解、解集合沒有指定第幾個）。訊息會回傳給 LLM。"""


def _value(token: str, step: int, index: str | None, steps: dict[int, EngineResult]) -> str:
    if step not in steps:
        raise ReferenceError_(f"{token} 參照的步驟 {step} 不存在或沒有成功")
    result = steps[step]
    solutions = result.details.get("solutions")
    if result.operation is Operation.GRADIENT:
        solutions = result.details.get("components")
    if index is not None:
        if not isinstance(solutions, list) or not 1 <= int(index) <= len(solutions):
            count = len(solutions) if isinstance(solutions, list) else 0
            raise ReferenceError_(f"{token} 無效：步驟 {step} 只有 {count} 個解（或分量）")
        return str(solutions[int(index) - 1])
    if result.operation is Operation.GRADIENT:
        raise ReferenceError_(f"{token} 是向量，請用 ${step}[1]、${step}[2] 指定第幾個分量")
    if result.operation is Operation.SOLVE:
        raise ReferenceError_(f"{token} 是解集合，請用 ${step}[1]、${step}[2] 指定第幾個解")
    if result.operation is Operation.SERIES and "polynomial" in result.details:
        return result.details["polynomial"]
    return result.result or ""


def resolve_references(value: Any, steps: dict[int, EngineResult]) -> Any:
    """把字串（以及 dict、list 裡的字串）中的 $k、$k[i] 換成對應結果；其他型別原樣傳回。"""
    if isinstance(value, str):
        return _REFERENCE.sub(lambda m: f"({_value(m.group(0), int(m.group(1)), m.group(2), steps)})", value)
    if isinstance(value, dict):
        return {key: resolve_references(item, steps) for key, item in value.items()}
    if isinstance(value, list):
        return [resolve_references(item, steps) for item in value]
    return value
