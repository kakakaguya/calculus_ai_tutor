"""Calculation Skills：給 LLM 讀的計算方法說明，以及由此產生的工具定義。

    skill_for_operation("differentiate").body   # 把 Skill 內容放進 LLM 的提示
    build_tools()                               # 給 Ollama tool calling 的工具定義
"""

from mathcore.skills.registry import Parameter, Skill, get_skill, load_skills, skill_for_operation
from mathcore.skills.tools import build_tool, build_tools

__all__ = ["Parameter", "Skill", "build_tool", "build_tools", "get_skill", "load_skills", "skill_for_operation"]
