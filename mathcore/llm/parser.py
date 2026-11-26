"""LLM 解析題目：問題文字 → ParsedProblem（或需要向學生確認的問題）。

流程：
1. LLM 選運算（只能從固定清單中選）
2. LLM 依該運算的 Skill 填欄位（輸出格式限制在該運算真正接受的參數）
3. 程式檢查：運算式、條件、上下限都必須能被解析器讀懂，讀不懂就把錯誤訊息交回 LLM 修正
4. 程式補強：解析器發現的歧義（例如 log 沒寫底數）、缺少上下限，一律轉成需要確認的問題，
   不依賴 LLM 自己發現（小模型常忽略這類指示）
"""

import json
import re
from dataclasses import dataclass
from enum import Enum
from typing import Any

from pydantic import ValidationError

from mathcore.llm import prompts
from mathcore.llm.client import ChatClient
from mathcore.llm.json_text import load_json
from mathcore.parsing.names import called_as_functions
from mathcore.llm.schemas import ASK, COMPOUND, UNSUPPORTED, fill_schema, operation_schema, required_parameter_names
from mathcore.parsing import ExpressionParseError, parse_expression
from mathcore.schema import RELATIONAL_OPERATIONS, Operation, ParsedProblem, SourceFormat

MAX_FILL_ATTEMPTS = 3  # 第一次 + 最多兩次修正
# 運算式或數值型的參數：都必須能被解析器讀懂
_EXPRESSION_PARAMETERS = ("lower", "upper", "point", "vector")
# 解析器警告中代表題意不明的關鍵字 → （要問學生的問題, 判斷 LLM 是否已問過的主題詞）
# 問題為 None 時直接使用警告內容（例如 g(x) 被當成乘法）
_AMBIGUOUS_WARNINGS = {
    "未指定底數": ("log 的底數未指定：是自然對數 ln，還是以 10 為底的 log₁₀？", "底數"),
    "被視為": (None, "函數"),
}


class ParseStatus(str, Enum):
    OK = "ok"  # 可以直接計算
    NEEDS_CLARIFICATION = "needs_clarification"  # 需要先向學生確認
    COMPOUND = "compound"  # 需要多個運算，交給 planner.solve_compound
    UNSUPPORTED = "unsupported"  # 沒有要計算的東西：交給教材講解
    ASK = "ask"  # 看不出要做什麼：問學生
    FAILED = "failed"  # LLM 無法給出可用的解析


@dataclass(frozen=True)
class ParseOutcome:
    """解析結果。

    problem：解析出的題目；需要確認但已能計算時（例如歧義）仍會提供，缺少資訊時為 None
    questions：要問學生的問題
    notes：LLM 寫在 ambiguities／missing_information、但不是問句的說明（例如「被積函數是常數」），
           不擋住計算，顯示在「注意」
    attempts：第二階段（填欄位）嘗試的次數
    raw_replies：LLM 的原始輸出，方便除錯
    """

    status: ParseStatus
    problem: ParsedProblem | None = None
    questions: tuple[str, ...] = ()
    message: str = ""
    attempts: int = 0
    raw_replies: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()


class _LLMError(Exception):
    """LLM 無法連線或輸出不是 JSON。"""


class _FieldError(Exception):
    """LLM 輸出的欄位無法使用，訊息會交回 LLM 修正。"""


def _ask(client: ChatClient, messages: list[dict[str, str]], schema: dict[str, Any], replies: list[str]) -> dict[str, Any]:
    try:
        reply = client.chat(messages, schema)
    except Exception as exc:  # 連線失敗、模型不存在等：轉成清楚的錯誤
        raise _LLMError(f"LLM 呼叫失敗：{exc}") from exc
    replies.append(reply)
    try:
        data = load_json(reply)
    except json.JSONDecodeError as exc:
        raise _LLMError("LLM 的輸出不是 JSON") from exc
    if not isinstance(data, dict):
        raise _LLMError("LLM 的輸出不是 JSON 物件")
    return data


def _clean_parameters(parameters: Any, variables: list[str], expression: str = "") -> dict[str, Any]:
    """整理 LLM 填的參數。

    - 去掉空值（""、null、[]），避免把「沒有」當成參數傳給引擎
    - 變數不能同時是未知函數：LLM 有時把 x、積分變數 t 也寫進 functions，導致式子無法解析，
      所以移除變數，以及在式子裡沒有以 name(...) 形式出現的名稱
    """
    if not isinstance(parameters, dict):
        return {}
    cleaned = dict(parameters)
    if isinstance(cleaned.get("functions"), list):
        names = [name for name in cleaned["functions"] if isinstance(name, str) and name not in variables]
        cleaned["functions"] = called_as_functions(names, expression)
    return {key: value for key, value in cleaned.items() if value not in (None, "", [], {})}


def _strings(value: Any) -> list[str]:
    return [str(item).strip() for item in value if str(item).strip()] if isinstance(value, list) else []


def _check(text: str, field: str, functions: list[str], allow_relational: bool = False) -> tuple[str, ...]:
    """確認一段文字能被解析器讀懂，回傳解析器的警告；讀不懂時拋出 _FieldError。"""
    try:
        return parse_expression(text, functions=functions, allow_relational=allow_relational).warnings
    except ExpressionParseError as exc:
        raise _FieldError(f"{field}「{text}」：{exc.error.message}") from exc


def _validate(operation: Operation, fields: dict[str, Any], parameters: dict[str, Any]) -> list[str]:
    """檢查必填參數與所有運算式欄位，回傳解析器的警告。"""
    missing = [name for name in required_parameter_names(operation) if name not in parameters]
    if missing:
        raise _FieldError(f"parameters 缺少必填的 {'、'.join(missing)}（請看參數表的說明與範例）")
    functions = _strings(parameters.get("functions"))
    expression = str(fields.get("expression", "")).strip()
    is_solve = operation is Operation.SOLVE
    parts = [p for p in expression.split(";") if p.strip()] if is_solve else [expression]
    relational = operation in RELATIONAL_OPERATIONS
    warnings: list[str] = []
    for part in parts or [""]:
        warnings.extend(_check(part, "expression", functions, allow_relational=relational))
    for condition in _strings(fields.get("conditions")):
        _check(condition, "conditions", functions, allow_relational=True)
    for name in _EXPRESSION_PARAMETERS:
        value = parameters.get(name)
        if isinstance(value, dict):  # 隱函數微分、梯度的 point 是座標表，例如 {"x": "1", "y": "2"}
            for key, coordinate in value.items():
                _check(str(coordinate), f"parameters.{name}.{key}", functions)
        elif isinstance(value, list):  # 方向導數的 vector，例如 ["3", "-4"]
            for i, component in enumerate(value, start=1):
                _check(str(component), f"parameters.{name}[{i}]", functions)
        elif name in parameters:
            _check(str(value), f"parameters.{name}", functions)
    return warnings


def _build(question: str, operation: Operation, fields: dict[str, Any]) -> tuple[ParsedProblem, list[str]]:
    """把 LLM 的欄位組成 ParsedProblem；任何欄位無法使用時拋出 _FieldError。"""
    parameters = _clean_parameters(fields.get("parameters"), _strings(fields.get("variables")), str(fields.get("expression", "")))
    warnings = _validate(operation, fields, parameters)
    try:
        problem = ParsedProblem(
            operation=operation,
            expression=str(fields.get("expression", "")).strip(),
            variables=_strings(fields.get("variables")),
            conditions=_strings(fields.get("conditions")),
            parameters=parameters,
            source_format=SourceFormat.LATEX if "\\" in question else SourceFormat.NATURAL_LANGUAGE,
            ambiguities=_strings(fields.get("ambiguities")),
            original_text=question,
        )
    except ValidationError as exc:
        raise _FieldError(f"欄位格式錯誤：{exc.errors()[0]['msg']}") from exc
    return problem, warnings


_WROTE_LN = re.compile(r"(?<![a-z])ln(?![a-z])")


def _warning_questions(warnings: list[str], already_asked: tuple[str, ...], question: str = "") -> list[str]:
    """把解析器的歧義警告轉成問題；LLM 已經問過同一主題時不重複。

    學生自己寫的是 ln（沒有寫 log）時，底數已經很明確，不再問。
    """
    if _WROTE_LN.search(question) and "log" not in question.lower():
        warnings = [w for w in warnings if "未指定底數" not in w]
    questions = []
    for warning in warnings:
        for keyword, (question, topic) in _AMBIGUOUS_WARNINGS.items():
            if keyword in warning and not any(topic in asked for asked in already_asked):
                questions.append(question or warning)
    return list(dict.fromkeys(questions))


# 問句的特徵：問號、「還是」「是否」「嗎」「哪」「多少」
_QUESTION = re.compile(r"[？?]|還是|是否|嗎|哪|多少")


def _split_questions(items: list[str] | tuple[str, ...]) -> tuple[list[str], list[str]]:
    """LLM 寫的項目分成（要問學生的問題, 只是說明）。只有問句才會擋住計算。"""
    questions = [item for item in items if _QUESTION.search(item)]
    return questions, [item for item in items if item not in questions]


def _missing(operation: Operation, missing: list[str], parameters: dict[str, Any]) -> list[str]:
    """缺少的資訊：LLM 提出的問題，加上程式檢查到的（定積分只有一個上下限）。"""
    missing = list(missing)
    if operation is Operation.INTEGRATE and ("lower" in parameters) != ("upper" in parameters):
        missing.append("定積分缺少積分" + ("上限" if "lower" in parameters else "下限"))
    return missing


def _finish(problem: ParsedProblem, warnings: list[str], fields: dict[str, Any], attempts: int, replies: list[str]) -> ParseOutcome:
    """依歧義與缺少的資訊決定最終狀態。

    LLM 寫的項目不是問句時（例如「被積函數中不包含 x」），只是說明，不向學生確認，改成 notes。
    解析器警告與程式檢查到的缺漏一律要確認。
    """
    asked, ambiguity_notes = _split_questions(problem.ambiguities)
    missing_questions, missing_notes = _split_questions(_strings(fields.get("missing_information")))
    extra = _warning_questions(warnings, tuple(asked), problem.original_text or "")
    problem = problem.model_copy(update={"ambiguities": tuple(asked + extra)})
    missing = _missing(problem.operation, missing_questions, dict(problem.parameters))
    notes = tuple(dict.fromkeys(missing_notes + ambiguity_notes))
    common = {"attempts": attempts, "raw_replies": tuple(replies), "notes": notes}
    if missing:
        questions = tuple(dict.fromkeys(missing + list(problem.ambiguities)))
        return ParseOutcome(ParseStatus.NEEDS_CLARIFICATION, None, questions, "題目缺少必要資訊", **common)
    if problem.ambiguities:
        return ParseOutcome(ParseStatus.NEEDS_CLARIFICATION, problem, problem.ambiguities, "題目有不確定的地方", **common)
    return ParseOutcome(ParseStatus.OK, problem, (), "", **common)


def parse_problem(question: str, client: ChatClient) -> ParseOutcome:
    """解析一題。不會拋出例外，所有失敗都以 ParseOutcome 回報。"""
    replies: list[str] = []
    try:
        choice = _ask(client, prompts.operation_messages(question), operation_schema(), replies)
    except _LLMError as exc:
        return ParseOutcome(ParseStatus.FAILED, message=str(exc), raw_replies=tuple(replies))
    if choice.get("operation") == ASK:
        return ParseOutcome(ParseStatus.ASK, message=str(choice.get("reason", "")), raw_replies=tuple(replies))
    if choice.get("operation") == COMPOUND:
        return ParseOutcome(ParseStatus.COMPOUND, message=str(choice.get("reason", "")), raw_replies=tuple(replies))
    if choice.get("operation") not in {op.value for op in Operation}:
        reason = str(choice.get("reason", "")) if choice.get("operation") == UNSUPPORTED else "LLM 選了不存在的運算"
        status = ParseStatus.UNSUPPORTED if choice.get("operation") == UNSUPPORTED else ParseStatus.FAILED
        return ParseOutcome(status, message=reason, raw_replies=tuple(replies))

    operation = Operation(choice["operation"])
    messages = prompts.fill_messages(question, operation)
    last_error = ""
    for attempt in range(1, MAX_FILL_ATTEMPTS + 1):
        try:
            fields = _ask(client, messages, fill_schema(operation), replies)
            problem, warnings = _build(question, operation, fields)
        except _LLMError as exc:
            return ParseOutcome(ParseStatus.FAILED, message=str(exc), attempts=attempt, raw_replies=tuple(replies))
        except _FieldError as exc:
            last_error = str(exc)
            messages = messages + [{"role": "assistant", "content": replies[-1]}, prompts.retry_message(last_error)]
            continue
        return _finish(problem, warnings, fields, attempt, replies)
    return ParseOutcome(
        ParseStatus.FAILED, message=f"運算式解析失敗：{last_error}", attempts=MAX_FILL_ATTEMPTS, raw_replies=tuple(replies)
    )
