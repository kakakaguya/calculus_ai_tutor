"""讀取 Skill 文件（library/<name>/SKILL.md）。

每份 SKILL.md 包含：
- YAML frontmatter：name、description、operations（負責的 Engine 運算）、topic、difficulty、version
- 內容：給 LLM 讀的使用說明
- 「## 參數（運算名稱）」表格：與 Engine 函式參數一一對應（由測試確保一致）
- 「## 範例」中的 ```json 區塊：ParsedProblem 範例（由測試確保都能執行成功）
"""

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from mathcore.schema import Operation

LIBRARY_DIR = Path(__file__).resolve().parent / "library"
_FRONTMATTER = re.compile(r"\A---\n(.*?)\n---\n(.*)\Z", re.DOTALL)
_PARAMETER_HEADING = re.compile(r"^## 參數（(\w+)）\s*$", re.MULTILINE)
_EXAMPLE_BLOCK = re.compile(r"```json\n(.*?)\n```", re.DOTALL)


@dataclass(frozen=True)
class Parameter:
    """Skill 文件參數表中的一列。"""

    name: str
    type: str
    required: bool
    description: str


@dataclass(frozen=True)
class Skill:
    """一份 Skill 文件。operations 為空的 Skill（math-parser、verifier）是通用指引，不對應單一運算。"""

    name: str
    description: str
    operations: tuple[Operation, ...]
    topic: str
    difficulty: str
    version: str
    body: str
    path: Path
    parameters: dict[Operation, dict[str, Parameter]] = field(default_factory=dict)
    examples: tuple[dict[str, Any], ...] = ()


def _parse_table(section: str) -> dict[str, Parameter]:
    """解析參數表：| `名稱` | 型別 | 是/否 | 說明 |。"""
    parameters: dict[str, Parameter] = {}
    for line in section.splitlines():
        # 以未跳脫的 | 分欄；儲存格內的 \| 代表文字中的 |（例如型別 string\|array）
        cells = [cell.strip().replace("\\|", "|") for cell in re.split(r"(?<!\\)\|", line.strip().strip("|"))]
        if len(cells) < 4 or not cells[0].startswith("`"):
            continue
        name = cells[0].strip("`")
        parameters[name] = Parameter(name=name, type=cells[1], required=cells[2] == "是", description=cells[3])
    return parameters


def _parse_parameters(body: str) -> dict[Operation, dict[str, Parameter]]:
    """找出每個「## 參數（運算）」段落，解析到下一個 ## 標題為止。"""
    headings = list(_PARAMETER_HEADING.finditer(body))
    tables: dict[Operation, dict[str, Parameter]] = {}
    for heading in headings:
        rest = body[heading.end() :]
        next_heading = re.search(r"^## ", rest, re.MULTILINE)
        section = rest[: next_heading.start()] if next_heading else rest
        tables[Operation(heading.group(1))] = _parse_table(section)
    return tables


def _parse_examples(body: str) -> tuple[dict[str, Any], ...]:
    """「## 範例」段落中的每個 ```json 區塊都是一個 ParsedProblem 範例。"""
    start = body.find("## 範例")
    if start == -1:
        return ()
    return tuple(json.loads(block) for block in _EXAMPLE_BLOCK.findall(body[start:]))


def parse_skill(path: Path) -> Skill:
    """讀取並解析一份 SKILL.md；格式錯誤時拋出 ValueError，指出是哪個檔案。"""
    match = _FRONTMATTER.match(path.read_text(encoding="utf-8"))
    if match is None:
        raise ValueError(f"{path} 缺少 YAML frontmatter")
    meta = yaml.safe_load(match.group(1))
    body = match.group(2)
    return Skill(
        name=meta["name"],
        description=" ".join(str(meta["description"]).split()),
        operations=tuple(Operation(op) for op in meta.get("operations") or ()),
        topic=meta.get("topic", ""),
        difficulty=meta.get("difficulty", ""),
        version=str(meta.get("version", "")),
        body=body,
        path=path,
        parameters=_parse_parameters(body),
        examples=_parse_examples(body),
    )


@lru_cache(maxsize=1)
def _library() -> tuple[Skill, ...]:
    return tuple(parse_skill(path) for path in sorted(LIBRARY_DIR.glob("*/SKILL.md")))


def load_skills() -> tuple[Skill, ...]:
    """所有 Skill（依資料夾名稱排序，讀一次後快取）。"""
    return _library()


def get_skill(name: str) -> Skill:
    """依名稱取得 Skill；找不到時拋出 KeyError。"""
    for skill in _library():
        if skill.name == name:
            return skill
    raise KeyError(f"找不到 Skill：{name}")


def skill_for_operation(operation: Operation | str) -> Skill:
    """取得負責某個運算的 Skill（每個運算剛好由一個 Skill 負責）。"""
    target = Operation(operation)
    for skill in _library():
        if target in skill.operations:
            return skill
    raise KeyError(f"沒有 Skill 負責運算：{target.value}")
