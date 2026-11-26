"""計算引擎模式的課本觀念說明（RAG）：依解題用到的觀念檢索課本，由 LLM（不開思考）簡短說明並標註來源。

答案仍然只來自計算引擎；這裡的 LLM 被要求只說明觀念、不計算本題，避免出現和引擎不一致的數字。
任何失敗（沒有向量資料庫、LLM 連不上、找不到課本內容）都只是不加這一段，不影響計算結果。
"""

import logging
import re
from dataclasses import dataclass, replace
from functools import lru_cache
from typing import Any, Protocol

from mathcore.llm import ChatClient, OllamaClient
from mathcore.llm.json_text import load_json
from tutor.concept_topics import search_topics
from tutor.engine_tutor import AnswerKind, EngineAnswer
from tutor.retrieval import ContextBlock, example_statement, format_context, passage_list, source_list

logger = logging.getLogger(__name__)

SECTION_TITLE = "**相關觀念**（參考課本）"
EXAMPLES_TITLE = "**課本相似例題**（點資料來源可以看完整解答）"
_TASK_PREFIX = "**題目理解**："
# 觀念說明放在這些段落之前（答案之後）；都沒有時放在最後
_INSERT_BEFORE = ("**解題步驟**", "**計算過程**", "**驗證**")
_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"explanation": {"type": "string"}},
    "required": ["explanation"],
}
_SYSTEM = """你是微積分助教。學生問了一題計算題，計算引擎已經算出答案與步驟。
請根據下面的課本段落，用繁體中文（台灣用語）寫 3 到 5 句話，說明這題用到的基本觀念：{names}。

- 只說明觀念本身，以及為什麼這類題目要用這個觀念
- 如果學生的訊息裡有觀念上的提問（例如「為什麼…」），要直接回答那個提問
- 不要計算這一題，也不要寫出這一題的答案或任何數值結果（答案已由計算引擎提供）
- 提到題目的式子時照抄下面「本題」的式子，不要寫課本例題裡的式子
- 引用課本時在句尾標註［n］，n 是課本段落的編號
- 不要提例題的編號（相似例題會另外列在下面）
- 數學式用 \\( \\) 包住的 LaTeX

【本題】
{task}

【課本段落】
{context}"""


class BlockSource(Protocol):
    def retrieve(self, question: str) -> tuple[ContextBlock, ...]: ...

    def similar_examples(self, concepts: tuple[ContextBlock, ...], problem: str) -> tuple[ContextBlock, ...]: ...


@dataclass(frozen=True)
class ConceptNote:
    text: str
    sources: tuple[dict, ...]
    passages: tuple[dict, ...]
    examples: tuple[str, ...] = ()  # 「［n］標籤：例題題目」，顯示在課本相似例題


def topics_for(reply: EngineAnswer) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """（英文主題, 中文主題）。"""
    return reply.topics, reply.topic_names


def search_query(question: str, reply: EngineAnswer) -> str:
    """單一運算用規則對應的英文主題檢索（比翻譯整題更準）；複合題或沒有對應規則時加上題目本身。"""
    parts = list(search_topics(reply.topics))
    if reply.search_with_question or not parts:
        parts.append(question)
    return " ".join(parts)


_CITATION = re.compile(r"［(\d+)］")


def _valid_citations(text: str, sources: tuple[dict, ...]) -> str:
    """移除不存在的引用編號（模型有時會抄到課本內文裡的方程式編號，例如［14］）。"""
    valid = {str(source["number"]) for source in sources}
    return _CITATION.sub(lambda m: m.group(0) if m.group(1) in valid else "", text)


def _example_lines(examples: tuple[ContextBlock, ...], sources: tuple[dict, ...]) -> tuple[str, ...]:
    """「［n］2.6 Implicit Differentiation | Example 2：(a) Find y' if …」，n 和資料來源的編號一致。"""
    numbers = {source["label"]: source["number"] for source in sources}
    return tuple(
        f"［{numbers[block.section_name]}］{block.label}：{example_statement(block.text)}" for block in examples
    )


def _task(question: str, reply: EngineAnswer) -> str:
    """計算引擎整理過的題目（「題目理解」那一行）；複合題沒有這一行時用學生的原題。"""
    for line in reply.answer.splitlines():
        if line.startswith(_TASK_PREFIX):
            return line.removeprefix(_TASK_PREFIX).strip()
    return question


class ConceptExplainer:
    def __init__(self, retriever: BlockSource, client: ChatClient) -> None:
        self._retriever = retriever
        self._client = client

    def _example_sources(self, concepts: tuple[ContextBlock, ...], reply: EngineAnswer) -> tuple[ContextBlock, ...]:
        """找例題的小節：觀念說明用的小節，再加上每個主題各自檢索到的小節（避免合併查詢時被擠掉）。"""
        found = {block.chunk_id: block for block in concepts}
        for topic in reply.topics:
            for block in self._retriever.retrieve(topic):
                found.setdefault(block.chunk_id, block)
        return tuple(found.values())

    def explain(self, question: str, reply: EngineAnswer) -> ConceptNote | None:
        """檢索課本並產生說明；找不到課本內容或 LLM 沒有產生文字時回傳 None。"""
        concepts = self._retriever.retrieve(search_query(question, reply))
        if not concepts:
            return None
        task = _task(question, reply)
        examples = self._retriever.similar_examples(self._example_sources(concepts, reply), task)
        blocks = (*concepts, *examples)
        names = "、".join(reply.topic_names) or "這題的主題"
        system = _SYSTEM.format(names=names, task=task, context=format_context(blocks))
        raw = self._client.chat([{"role": "system", "content": system}, {"role": "user", "content": question}], _SCHEMA)
        sources = source_list(blocks)
        text = _valid_citations(str(load_json(raw).get("explanation", "")).strip(), sources)
        if not text:
            return None
        return ConceptNote(text, sources, passage_list(blocks), _example_lines(examples, sources))


@lru_cache(maxsize=1)
def default_explainer() -> ConceptExplainer:
    """沿用教材講解模式的檢索器（同一個向量資料庫與中翻英），LLM 不開思考。"""
    from tutor.main_rag import _tutor

    retriever, _ = _tutor()
    return ConceptExplainer(retriever, OllamaClient())


def _insert(answer: str, section: str) -> str:
    positions = [answer.find(marker) for marker in _INSERT_BEFORE if marker in answer]
    if not positions:
        return f"{answer}\n\n{section}"
    cut = min(positions)
    return f"{answer[:cut]}{section}\n\n{answer[cut:]}"


def answer_with_concepts(question: str, reply: EngineAnswer, explainer: ConceptExplainer | None = None) -> EngineAnswer:
    """為計算結果加上課本觀念說明與資料來源；只處理成功的計算（單一運算、複合題）。"""
    if reply.kind not in (AnswerKind.COMPUTED, AnswerKind.COMPOUND):
        return reply
    try:
        note = (explainer or default_explainer()).explain(question, reply)
    except Exception:  # 觀念說明是附加內容：失敗時記錄下來，回答仍然照常顯示
        logger.warning("無法產生課本觀念說明", exc_info=True)
        return reply
    if note is None:
        return reply
    section = f"{SECTION_TITLE}\n\n{note.text}"
    if note.examples:
        section += "\n\n" + "\n".join([EXAMPLES_TITLE, *[f"- {line}" for line in note.examples]])
    return replace(reply, answer=_insert(reply.answer, section), sources=note.sources, passages=note.passages)
