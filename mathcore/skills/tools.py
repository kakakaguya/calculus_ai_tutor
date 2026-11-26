"""從 Skill 文件產生 Ollama 的工具定義（tool calling 用）。

參數名稱、型別、說明來自 SKILL.md 的參數表；測試會確認參數表與 Engine 函式一致，
因此這裡產生的工具定義一定是 Engine 真的接受的參數。
"""

from typing import Any

import mathcore.engine as engine
from mathcore.schema import Operation
from mathcore.skills.registry import Parameter, skill_for_operation

# 參數表中的型別 → JSON Schema
_TYPES: dict[str, dict[str, Any]] = {
    "string": {"type": "string"},
    "integer": {"type": "integer"},
    "number": {"type": "number"},
    "object": {"type": "object"},
    "array": {"type": "array", "items": {"type": "string"}},
    "string|array": {"anyOf": [{"type": "string"}, {"type": "array", "items": {"type": "string"}}]},
}


def json_schema_for(parameter: Parameter) -> dict[str, Any]:
    """參數表的一列 → JSON Schema（含說明）。"""
    if parameter.type not in _TYPES:
        raise ValueError(f"參數 {parameter.name} 的型別「{parameter.type}」不在支援清單中")
    return {**_TYPES[parameter.type], "description": parameter.description}


def build_tool(operation: Operation) -> dict[str, Any]:
    """產生一個運算的工具定義（Ollama／OpenAI function calling 格式）。"""
    skill = skill_for_operation(operation)
    parameters = skill.parameters[operation]
    summary = (getattr(engine, operation.value).__doc__ or "").strip().splitlines()[0]
    return {
        "type": "function",
        "function": {
            "name": operation.value,
            "description": f"{summary}（{skill.name} skill）",
            "parameters": {
                "type": "object",
                "properties": {name: json_schema_for(p) for name, p in parameters.items()},
                "required": [name for name, p in parameters.items() if p.required],
            },
        },
    }


def build_tools(operations: list[Operation] | None = None) -> list[dict[str, Any]]:
    """產生多個運算的工具定義；不指定時產生全部運算。"""
    return [build_tool(op) for op in (operations or list(Operation))]
