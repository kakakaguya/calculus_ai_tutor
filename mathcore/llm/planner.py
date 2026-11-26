"""複合題：LLM 一步一步決定要做的運算，每一步交給 Engine 計算，結果再回傳給 LLM。

    outcome = solve_compound("求 f(x) = x³ − 3x 的局部極值", OllamaClient(think=True))

每一輪 LLM 回覆一個動作：
- compute：做一個運算（欄位同 ParsedProblem），可用 $1、$2[1] 引用前面的結果
- finish：給出結論與最終答案（final_values）

最終答案必須「有根據」：每個 final_value 都要等於某一步 Engine 算出的結果，
否則代表 LLM 自己計算了答案（grounded 為 False）。
"""

import inspect
import json
import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from pydantic import ValidationError

import mathcore.engine as engine
from mathcore.engine.worker import OPERATIONS
from mathcore.golden import equivalent
from mathcore.llm.client import ChatClient
from mathcore.llm.json_text import load_json
from mathcore.llm.references import ReferenceError_, resolve_references
from mathcore.parsing import ExpressionParseError, parse_expression
from mathcore.parsing.names import called_as_functions
from mathcore.schema import RELATIONAL_OPERATIONS, EngineResult, Operation, ParsedProblem
from mathcore.skills import get_skill, skill_for_operation
from mathcore.skills.tools import json_schema_for

DEFAULT_MAX_STEPS = 12
MAX_REPEATED_ERRORS = 3  # 連續出現同樣的錯誤就停止，代表模型不會自己修正
MAX_FINISH_REJECTIONS = 2  # 最終答案沒有根據時，最多退回幾次讓模型修正
MAX_REPEATED_STEPS = 3  # 模型送出和之前完全相同的步驟達到這個次數就停止
# 這些運算的結果和輸入一樣時，代表再做一次也不會變
_REWRITE_OPERATIONS = {Operation.SIMPLIFY, Operation.EXPAND, Operation.FACTOR}
_TOP_LEVEL = {"expression", "variable", "variables", "conditions"}
_STRING_LIST = {"type": "array", "items": {"type": "string"}}

_SYSTEM = """你是微積分助教系統的解題規劃者。你不能自己計算，所有計算都要交給計算引擎。
每一輪只做一件事，所有欄位都要輸出。thought 是寫給學生看的：用一句話說明「為什麼要做這一步」
（例如「導數為 0 的點可能是極值點，所以先解 f'(x) = 0」），不要寫計算結果。
- 需要計算時：action 填 "compute"，operation 填運算，expression 填要計算的式子（不可空白），
  variables、conditions、parameters 依運算填寫；answer_text 填 ""，final_values 填 []
- 所有需要的結果都算出後：action 填 "finish"，填 answer_text 與 final_values；
  operation 任選一個、expression 填 ""，其餘計算欄位填空

可用的運算與參數：
{operations}

運算式寫法：x^2、sqrt(x)、exp(x)、ln(x)、sin(x)、pi、oo；等式用 =，不等式用 <、<=；
上下限含 x 的積分（例如從 0 積到 x²）寫成 integral(f(t), t, 0, x^2)。
一個 expression 只能是一個式子：向量（例如梯度）的每個分量要分開計算，不能寫成 (a, b)。

{analysis}"""

_OBSERVATION_OK = "步驟 {index}（{operation}）結果：{result}"
_OBSERVATION_ERROR = "步驟 {index} 失敗：{error}\n請修正後重新送出這一步。"
_EQUATION_HINT = (
    "{operation} 只接受運算式，不接受等式或不等式。要寫出直線 y = …（切線、法線、線性近似）時，"
    "expression 只放等號右邊的式子，例如 \"2 + (-1/4)*(x - 1)\"；要解方程式請改用 solve。"
)
_PARTIAL_HINT = (
    "如果要對另一個變數偏微分，variables 的第一個要放那個變數，"
    "例如對 {other} 偏微分寫成 variables {order}（第一個就是微分變數）"
)
_UNCHANGED = "（式子沒有改變，不需要再對它做同樣的運算）"
_REPEATED = (
    "這一步和步驟 {index} 完全相同，結果仍是：{result}\n"
    "不要重複計算。如果需要的結果都已經算出來，請用 finish 回答（final_values 可以用 ${index} 引用）；"
    "否則請做下一個不同的步驟。"
)
_FINISH_REJECTED = (
    "final_values 中的 {values} 不等於任何一步的計算結果（或無法解析）。"
    "每個最終答案都必須是前面步驟算出的值，請修正 final_values；需要的話先用 compute 算出來。"
)


class PlanStatus(str, Enum):
    FINISHED = "finished"
    STEP_LIMIT = "step_limit"
    FAILED = "failed"


@dataclass(frozen=True)
class StepRecord:
    """一輪 compute：LLM 送出的請求、引擎結果（成功時）或錯誤訊息。"""

    index: int
    request: dict[str, Any]
    result: EngineResult | None = None
    error: str | None = None


@dataclass(frozen=True)
class PlanOutcome:
    status: PlanStatus
    steps: tuple[StepRecord, ...] = ()
    answer_text: str = ""
    final_values: tuple[str, ...] = ()
    ungrounded_values: tuple[str, ...] = ()
    message: str = ""
    raw_replies: tuple[str, ...] = field(default=(), repr=False)

    @property
    def grounded(self) -> bool:
        return self.status is PlanStatus.FINISHED and not self.ungrounded_values


def _operation_lines() -> str:
    lines = []
    for operation in Operation:
        names = [n for n in inspect.signature(OPERATIONS[operation]).parameters if n not in _TOP_LEVEL]
        summary = (getattr(engine, operation.value).__doc__ or "").strip().splitlines()[0]
        lines.append(f"- {operation.value}（parameters：{', '.join(names) or '無'}）：{summary}")
    return "\n".join(lines)


def _all_parameters() -> dict[str, Any]:
    """所有運算可能用到的參數（格式限制用），型別與說明取自 Skill 參數表。

    個別運算不接受的參數由 execute 檢查並回報給 LLM。
    """
    merged: dict[str, Any] = {}
    for operation in Operation:
        for name, parameter in skill_for_operation(operation).parameters[operation].items():
            if name not in _TOP_LEVEL and name not in merged:
                merged[name] = json_schema_for(parameter)
    return merged


def action_schema() -> dict[str, Any]:
    properties = {
        "thought": {"type": "string", "description": "寫給學生看：用一句話說明為什麼要做這一步"},
        "action": {"type": "string", "enum": ["compute", "finish"]},
        "operation": {"type": "string", "enum": [op.value for op in Operation]},
        "expression": {"type": "string"},
        "variables": _STRING_LIST,
        "conditions": _STRING_LIST,
        "parameters": {"type": "object", "properties": _all_parameters(), "additionalProperties": False},
        "answer_text": {"type": "string"},
        "final_values": _STRING_LIST,
    }
    # 全部必填：格式限制下，非必填欄位常被模型直接略過（例如不填 expression）
    return {"type": "object", "properties": properties, "required": list(properties)}


def initial_messages(question: str) -> list[dict[str, str]]:
    system = _SYSTEM.format(operations=_operation_lines(), analysis=get_skill("function-analysis").body.strip())
    return [{"role": "system", "content": system}, {"role": "user", "content": question}]


_FUNCTION_NAME = re.compile(r"^[A-Za-z]+$")


def _clean(parameters: Any, operation: Operation, expression: str = "") -> dict[str, Any]:
    """整理模型填的參數。

    - 只保留該運算接受的參數：所有運算共用一個輸出格式，模型常順手填入其他運算的參數
      （例如積分填了 direction），直接移除比退回重填省下好幾輪
    - 去掉空值；functions 只保留合法的函數名稱（模型有時會把整個式子放進去）
    """
    if not isinstance(parameters, dict):
        return {}
    accepted = set(inspect.signature(OPERATIONS[operation]).parameters) - _TOP_LEVEL
    cleaned = {k: v for k, v in parameters.items() if k in accepted}
    if isinstance(cleaned.get("functions"), list):
        names = [f for f in cleaned["functions"] if isinstance(f, str) and _FUNCTION_NAME.match(f)]
        cleaned["functions"] = called_as_functions(names, expression)
    return {k: v for k, v in cleaned.items() if v not in (None, "", [], {})}


def _describe(result: EngineResult) -> str:
    """回報給 LLM 的結果：解方程式附上編號，方便用 $k[i] 引用。"""
    if result.operation is Operation.SOLVE and isinstance(result.details.get("solutions"), list):
        numbered = "、".join(f"[{i}] {s}" for i, s in enumerate(result.details["solutions"], start=1))
        return f"解為 {numbered or '無實數解'}"
    if result.operation is Operation.SERIES:
        return result.details.get("polynomial", result.result or "")
    if result.operation is Operation.GRADIENT and isinstance(result.details.get("components"), list):
        numbered = "、".join(f"[{i}] {c}" for i, c in enumerate(result.details["components"], start=1))
        return f"梯度的分量為 {numbered}"
    return result.result or ""


def _run_step(index: int, action: dict[str, Any], done: dict[int, EngineResult]) -> StepRecord:
    """執行一步 compute；任何問題（缺欄位、參照錯誤、解析或計算失敗）都轉成錯誤訊息。"""
    if action.get("operation") not in {op.value for op in Operation}:
        return StepRecord(index, action, error="compute 必須指定 operation")
    if not str(action.get("expression", "")).strip():
        return StepRecord(index, action, error="expression 是空白的：請填入要計算的式子，例如 \"x^3 - 3*x\" 或引用前面結果的 \"$1 = 0\"")
    try:
        fields = resolve_references(
            {
                "expression": str(action.get("expression", "")),
                "conditions": action.get("conditions") or [],
                "parameters": _clean(action.get("parameters"), Operation(action["operation"]), str(action.get("expression", ""))),
            },
            done,
        )
        problem = ParsedProblem(
            operation=action["operation"],
            expression=fields["expression"],
            variables=[v for v in action.get("variables") or [] if isinstance(v, str)],
            conditions=fields["conditions"],
            parameters=fields["parameters"],
        )
    except ReferenceError_ as exc:
        return StepRecord(index, action, error=str(exc))
    except ValidationError as exc:
        return StepRecord(index, action, error=f"欄位格式錯誤：{exc.errors()[0]['msg']}")
    if problem.operation not in RELATIONAL_OPERATIONS and re.search(r"[=<>]", problem.expression):
        return StepRecord(index, action, error=_EQUATION_HINT.format(operation=problem.operation.value))
    result = engine.execute(problem, verify=False)
    if not result.success:
        return StepRecord(index, action, result=None, error=result.error.message)
    return StepRecord(index, action, result=result)


def _signature(action: dict[str, Any]) -> str:
    """比較兩個 compute 是否完全相同用（不含 thought）。"""
    keys = ("operation", "expression", "variables", "conditions", "parameters")
    return json.dumps({key: action.get(key) for key in keys}, sort_keys=True, ensure_ascii=False, default=str)


def _repeat_of(action: dict[str, Any], records: list[StepRecord]) -> StepRecord | None:
    """之前成功做過、且和這次完全相同的步驟（沒有時回傳 None）。"""
    signature = _signature(action)
    return next((r for r in records if r.result is not None and _signature(r.request) == signature), None)


def _unchanged(result: EngineResult) -> bool:
    """化簡／展開／因式分解的結果和輸入完全一樣。"""
    if result.operation not in _REWRITE_OPERATIONS or result.result is None:
        return False
    try:
        return parse_expression(result.expression).expr == parse_expression(result.result).expr
    except ExpressionParseError:
        return False


def _observation(record: StepRecord) -> str:
    """把這一步的結果（或錯誤）回報給模型。"""
    if record.result is None:
        return _OBSERVATION_ERROR.format(index=record.index, error=record.error)
    text = _OBSERVATION_OK.format(index=record.index, operation=record.result.operation.value, result=_describe(record.result))
    return text + _UNCHANGED if _unchanged(record.result) else text


def _known_values(done: dict[int, EngineResult]) -> list[str]:
    """引擎算出的所有值：結果本身、每個解、展開多項式。"""
    values: list[str] = []
    for result in done.values():
        values.append(result.result or "")
        values.extend(str(s) for s in result.details.get("solutions", []) if isinstance(s, str))
        values.extend(str(c) for c in result.details.get("components", []) if isinstance(c, str))
        if "polynomial" in result.details:
            values.append(result.details["polynomial"])
    return [v for v in values if v]


def _ungrounded(final_values: list[str], done: dict[int, EngineResult]) -> tuple[str, ...]:
    known = _known_values(done)
    return tuple(v for v in final_values if not any(equivalent(v, k) for k in known))


def _final_values(raw: Any, done: dict[int, EngineResult]) -> list[str]:
    """整理最終答案。

    - 去掉開頭的 / 或 \\：模型想寫 \\$1（LaTeX 習慣），但 JSON 不允許 \\$，
      格式限制會把它變成合法的 \\/，解碼後就多了一個 /
    - 允許用 $k、$k[i] 引用前面的結果，代入實際值（引用無效時保留原樣，之後會被判定沒有根據）
    """
    values = []
    for item in raw if isinstance(raw, list) else []:
        text = str(item).strip().lstrip("/\\").strip()
        if not text:
            continue
        try:
            resolved = resolve_references(text, done)
        except ReferenceError_:
            resolved = text
        values.append(resolved[1:-1] if resolved != text and resolved.startswith("(") and resolved.endswith(")") else resolved)
    return values


def readable_text(text: str, done: dict[int, EngineResult]) -> str:
    """文字中的 $k 換成實際的值（無效的參照保留原樣），讓學生看得懂。用於結論與每一步的理由。"""
    def replace(match: re.Match[str]) -> str:
        try:
            return resolve_references(match.group(0), done)[1:-1]
        except ReferenceError_:
            return match.group(0)

    # 模型常用 LaTeX 習慣寫成 $3$：連同後面多出來的 $ 一起換掉
    return re.sub(r"\$\d+(?:\[\d+\])?\$?", lambda m: replace(re.match(r"\$\d+(?:\[\d+\])?", m.group(0))), text)


def _ask(client: ChatClient, messages: list[dict[str, str]], replies: list[str]) -> dict[str, Any]:
    reply = client.chat(messages, action_schema())
    replies.append(reply)
    data = load_json(reply)
    if not isinstance(data, dict):
        raise ValueError("LLM 的輸出不是 JSON 物件")
    return data


def _repeated_message(item: dict[str, Any], previous: StepRecord) -> str:
    """重複的計算：提醒模型；多變數的微分通常是想對另一個變數偏微分，順便說明 variables 的寫法。"""
    message = _REPEATED.format(index=previous.index, result=_describe(previous.result))
    variables = [v for v in item.get("variables") or [] if isinstance(v, str)]
    if item.get("operation") == Operation.DIFFERENTIATE.value and len(variables) > 1:
        reordered = [variables[1], variables[0], *variables[2:]]
        message += "\n" + _PARTIAL_HINT.format(other=variables[1], order=json.dumps(reordered, ensure_ascii=False))
    return message


@dataclass(frozen=True)
class _Round:
    """一輪的執行結果：新的步驟（重複的步驟不執行）、回報給模型的訊息、是否為重複。"""

    record: StepRecord | None
    observation: str
    repeated: bool


def _run_round(action: dict[str, Any], records: list[StepRecord], done: dict[int, EngineResult]) -> _Round:
    """執行這一輪的運算。和之前完全相同的運算不再執行，改成提醒模型。"""
    previous = _repeat_of(action, records)
    if previous is not None:
        return _Round(None, _repeated_message(action, previous), True)
    record = _run_step(len(records) + 1, action, done)
    return _Round(record, _observation(record), False)


def _stuck(records: list[StepRecord]) -> str | None:
    """最近幾步都是同一個錯誤時，回傳停止的原因。"""
    recent = [r.error for r in records[-MAX_REPEATED_ERRORS:]]
    if len(recent) == MAX_REPEATED_ERRORS and recent[0] is not None and len(set(recent)) == 1:
        return f"連續 {MAX_REPEATED_ERRORS} 次出現相同錯誤：{recent[0]}"
    return None


def solve_compound(question: str, client: ChatClient, max_steps: int = DEFAULT_MAX_STEPS) -> PlanOutcome:
    """逐步解一題複合題。不會拋出例外，所有失敗都以 PlanOutcome 回報。"""
    messages = initial_messages(question)
    replies: list[str] = []
    records: list[StepRecord] = []
    done: dict[int, EngineResult] = {}
    rejections = repeats = 0
    for _ in range(max_steps):
        try:
            action = _ask(client, messages, replies)
        except Exception as exc:  # 連線失敗或輸出不是 JSON：結束並回報
            return PlanOutcome(PlanStatus.FAILED, tuple(records), message=f"LLM 呼叫失敗：{exc}", raw_replies=tuple(replies))
        messages = messages + [{"role": "assistant", "content": replies[-1]}]
        if action.get("action") == "finish":
            values = _final_values(action.get("final_values"), done)
            ungrounded = _ungrounded(values, done)
            if ungrounded and rejections < MAX_FINISH_REJECTIONS:
                rejections += 1
                messages = messages + [{"role": "user", "content": _FINISH_REJECTED.format(values="、".join(ungrounded))}]
                continue
            return PlanOutcome(
                PlanStatus.FINISHED, tuple(records), readable_text(str(action.get("answer_text", "")), done),
                tuple(values), ungrounded, raw_replies=tuple(replies),
            )
        current = _run_round(action, records, done)
        if current.record is not None:
            records = records + [current.record]
            if current.record.result is not None:
                done = {**done, current.record.index: current.record.result}
        repeats += current.repeated
        stop = _stuck(records) or (
            f"模型一直重複同樣的步驟（{repeats} 次），已停止" if repeats >= MAX_REPEATED_STEPS else None
        )
        if stop:
            return PlanOutcome(PlanStatus.FAILED, tuple(records), message=stop, raw_replies=tuple(replies))
        messages = messages + [{"role": "user", "content": current.observation}]
    return PlanOutcome(PlanStatus.STEP_LIMIT, tuple(records), message=f"超過 {max_steps} 輪仍未完成", raw_replies=tuple(replies))
