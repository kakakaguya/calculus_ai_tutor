"""計算引擎模式：Qwen（不開思考）負責理解與規劃，所有計算由 SymPy 計算引擎完成。

    from tutor.engine_tutor import answer
    reply = answer("求 f(x) = x³ − 3x 的局部極值")
    reply.kind      # computed / compound / clarification / unsupported / failed
    reply.answer    # Markdown，可直接顯示

路線：
- 單一運算：解析 → 計算（含步驟與驗證）
- 複合題：多步驟規劃，每一步交給計算引擎
- 題意不清：列出要確認的問題
- 不是計算題（unsupported）：回答留空，由呼叫端改用教材講解模式
- 看不出要做什麼（ask）：問學生要對式子做什麼
- 算不出來（逾時、無法解析、複合題沒完成）：標成 failed，提示關閉「SymPy 模式」改用一般模式
分流由 router Skill 判斷（模型），程式不用關鍵字決定
"""

import re
from dataclasses import dataclass
from enum import Enum

import sympy as sp

from mathcore.engine import execute
from mathcore.llm import ChatClient, OllamaClient, ParseStatus, parse_problem
from mathcore.llm.planner import PlanStatus, solve_compound
from mathcore.parsing import ExpressionParseError, parse_expression
from tutor.concept_topics import has_rule_topics, topics_from
from tutor.engine_format import (
    SWITCH_MODE_HINT, format_ask, format_clarification, format_compound, format_single, is_answer,
)

_LLM_FAILURE_PREFIX = "LLM 呼叫失敗"
# 解析器把英文單字拆成字母相乘時的警告，例如「what」解讀為 w * h * a * t：代表這其實是一句話，不是式子
_WORD_SPLIT = re.compile(r"」解讀為 .*\*")


class AnswerKind(str, Enum):
    COMPUTED = "computed"
    COMPOUND = "compound"
    CLARIFICATION = "clarification"
    UNSUPPORTED = "unsupported"
    FAILED = "failed"


@dataclass(frozen=True)
class EngineAnswer:
    """計算引擎模式的回答。

    topics／topic_names：解題用到的觀念（英文用於檢索課本，中文告訴 LLM 要說明什麼）
    search_with_question：檢索課本時是否也用題目本身（複合題、或步驟中沒有可對應的規則時）
    sources／passages：附上課本觀念說明後的資料來源與原文（格式同教材講解模式）
    """

    kind: AnswerKind
    answer: str
    llm_failed: bool = False  # 連不上 LLM（呼叫端可顯示示範回覆與連線提示）
    topics: tuple[str, ...] = ()
    topic_names: tuple[str, ...] = ()
    search_with_question: bool = True
    sources: tuple[dict, ...] = ()
    passages: tuple[dict, ...] = ()


def bare_expression(question: str) -> sp.Basic | None:
    """輸入能讀成一個數學式時回傳該式子（只用來把式子顯示給學生看，不決定分流），否則回傳 None。"""
    try:
        parsed = parse_expression(question, allow_relational=True)
    except ExpressionParseError:
        return None
    if any(_WORD_SPLIT.search(warning) for warning in parsed.warnings):
        return None
    return parsed.expr


def answer(question: str, client: ChatClient | None = None) -> EngineAnswer:
    """用計算引擎模式回答一題。不會拋出例外。"""
    client = client or OllamaClient()
    outcome = parse_problem(question, client)
    if outcome.status is ParseStatus.OK:
        result = execute(outcome.problem)
        text = format_single(outcome.problem, result, outcome.notes)
        if not is_answer(result):  # 算不出來：不附課本觀念（沒有答案可以說明），提示改用一般模式
            return EngineAnswer(AnswerKind.FAILED, text)
        topics, names = topics_from([outcome.problem.operation], result.steps)
        return EngineAnswer(
            AnswerKind.COMPUTED, text, topics=topics, topic_names=names,
            search_with_question=not has_rule_topics(result.steps),
        )
    if outcome.status is ParseStatus.NEEDS_CLARIFICATION:
        return EngineAnswer(AnswerKind.CLARIFICATION, format_clarification(outcome))
    if outcome.status is ParseStatus.COMPOUND:
        plan = solve_compound(question, client)
        llm_failed = plan.message.startswith(_LLM_FAILURE_PREFIX)
        topics, names = topics_from([s.result.operation for s in plan.steps if s.result is not None])
        kind = AnswerKind.COMPOUND if plan.status is PlanStatus.FINISHED else AnswerKind.FAILED
        return EngineAnswer(kind, format_compound(plan, question), llm_failed, topics=topics, topic_names=names)
    if outcome.status is ParseStatus.ASK:  # 分流 Skill 判斷看不出要做什麼
        return EngineAnswer(AnswerKind.CLARIFICATION, format_ask(bare_expression(question)))
    if outcome.status is ParseStatus.UNSUPPORTED:
        return EngineAnswer(AnswerKind.UNSUPPORTED, "")
    failed = outcome.message.startswith(_LLM_FAILURE_PREFIX)
    return EngineAnswer(AnswerKind.FAILED, f"**無法理解這個題目**：{outcome.message}\n\n{SWITCH_MODE_HINT}", failed)
