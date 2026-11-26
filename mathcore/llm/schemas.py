"""限制 LLM 輸出的 JSON Schema。

兩階段解析各有自己的格式：
1. 分流（選運算）：只能從所有運算、compound、unsupported、ask 中選一個，判斷規則在 router Skill
2. 填欄位：parameters 只能有該運算真正接受的參數（來自 Skill 參數表），模型無法自己發明參數
"""

from typing import Any

from mathcore.schema import Operation
from mathcore.skills import skill_for_operation
from mathcore.skills.tools import json_schema_for

UNSUPPORTED = "unsupported"
COMPOUND = "compound"  # 需要兩個以上運算的題目，交給多步驟規劃（planner）
ASK = "ask"  # 看不出要做什麼（只給式子、沒附題目）：問學生
# 這些參數在 ParsedProblem 中有自己的欄位，不放在 parameters 裡
_TOP_LEVEL_FIELDS = {"expression", "variable", "variables", "conditions"}
_STRING_LIST = {"type": "array", "items": {"type": "string"}}


def required_parameter_names(operation: Operation) -> list[str]:
    """放在 parameters 裡、Skill 參數表標為必填的參數（例如方向導數的 vector）。"""
    table = skill_for_operation(operation).parameters[operation]
    return [name for name, p in table.items() if p.required and name not in _TOP_LEVEL_FIELDS]


def operation_schema() -> dict[str, Any]:
    """第一階段：選運算。reason 放在前面，讓模型先說明判斷理由再選擇。"""
    return {
        "type": "object",
        "properties": {
            "reason": {"type": "string", "description": "一句話說明判斷理由，不要計算或化簡"},
            "operation": {"type": "string", "enum": [op.value for op in Operation] + [COMPOUND, UNSUPPORTED, ASK]},
        },
        "required": ["reason", "operation"],
    }


def fill_schema(operation: Operation) -> dict[str, Any]:
    """第二階段：依運算填欄位。只有解方程式有 conditions。"""
    table = skill_for_operation(operation).parameters[operation]
    parameters = {name: json_schema_for(p) for name, p in table.items() if name not in _TOP_LEVEL_FIELDS}
    required_parameters = required_parameter_names(operation)
    properties: dict[str, Any] = {
        "expression": {"type": "string", "description": "運算式本身，不含 f(x)=、dy/dx、∫、dx、lim"},
        "variables": {**_STRING_LIST, "description": "變數，要運算的變數放第一個"},
    }
    if operation is Operation.SOLVE:
        properties["conditions"] = {**_STRING_LIST, "description": "題目給的限制條件，例如 x > 0"}
    properties.update(
        {
            "parameters": {
                "type": "object", "properties": parameters, "additionalProperties": False,
                **({"required": required_parameters} if required_parameters else {}),
            },
            "ambiguities": {**_STRING_LIST, "description": "需要向學生確認的問題（用問句）；觀察或說明不要寫在這裡"},
            "missing_information": {**_STRING_LIST, "description": "題目缺少、無法計算的必要資訊，用問句問學生；沒有缺少就給空列表"},
        }
    )
    required = ["expression", "variables", "parameters", "ambiguities", "missing_information"]
    return {"type": "object", "properties": properties, "required": required}
