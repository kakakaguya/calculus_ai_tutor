"""網頁預設的回答方式：分流 Skill 判斷走「純 RAG」或「計算」，計算時不用 SymPy，由 Qwen 自己解題。

    from tutor.steps_tutor import route, ask
    routing = route("求 y = cos(5x³) 的導數")       # Routing(route="compute", skills=(...), reason=...)
    reply = ask("求 y = cos(5x³) 的導數", routing.skills)

流程（對照實驗見 data/quality_runs/sympy_ab/report.md 第五組）：
1. 分流：manual-router Skill 判斷 route（compute＝有具體要算的題目；textbook＝純 RAG），compute 時挑出 1～3 份計算 Skill。
   textbook 由呼叫端交給一般的教材講解（tutor.main_rag）
2. 草稿：只給挑中的計算 Skill，不查課本，讓模型完整寫出推導（不限制格式，限制格式會讓模型跳步而算錯）。
   課本內容對計算幾乎沒有幫助，卻佔掉大半的提示長度，會讓推導變慢
3. 算完才查課本：用「草稿用到的方法名稱＋題目」檢索（tutor.draft_methods），取回的段落限制在 MAX_CONTEXT_CHARS 字以內。
   只用題目檢索時，純算式的題目會找到和解題方法無關的章節
4. 整理：題目、草稿、課本段落，依格式 Skill（manual-format）整理成「題目理解／相關觀念／解題步驟／答案」，
   照抄草稿的數字與式子、不重新計算；課本只用來寫「相關觀念」，只能標註參考資料中有的編號

Skill 放在 mathcore/skills/manual/，和計算引擎（SymPy）用的 Skill 分開。
"""

from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path

from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import Runnable

from mathcore.llm.client import ChatClient, OllamaClient
from mathcore.llm.json_text import load_json
from mathcore.skills.registry import Skill, parse_skill
from tutor import main_rag
from tutor.draft_methods import method_names, methods_in_draft, search_query
from tutor.main_rag import BlockSource, TutorAnswer
from tutor.retrieval import ContextBlock, format_context, passage_list, source_list

MANUAL_DIR = Path(__file__).resolve().parents[1] / "mathcore" / "skills" / "manual"
ROUTER = "manual-router"
FORMAT = "manual-format"
COMPUTE = "compute"
TEXTBOOK = "textbook"
MAX_SKILLS = 3
MAX_CONTEXT_CHARS = 3000  # 整理時附上的課本段落上限：只用來寫「相關觀念」，太長會拖慢整理、擠掉其他指示

DRAFT_NOTE = "【計算方法參考】以下是這類題目的方法。你需要完整寫出推導，遇到複雜運算必須詳細列出每一步。"
REWRITE_RULES = """## 你現在的工作

使用者會給你一道題目和它的「解答草稿」。請把草稿整理成上面的固定結構。

- 不要重新計算，也不要修改任何數字或式子：每一步的原式與結果、最後答案都照抄草稿
- 草稿中寫在同一行的幾個運算，可以拆成幾步；草稿沒有寫出的中間式子不要自己補算
- 「相關觀念」根據下方的【參考資料】（課本）和草稿，說明這題用到的觀念；題目有問觀念時一定要寫
- 來源標註：引用課本時在句末標註［n］，n 只能是參考資料中有的編號；不可自己新增或命名來源
- 只輸出整理後的結果"""

# 草稿只用助教的基本指示（繁體中文、LaTeX、列出步驟），不含「優先使用參考資料」與課本段落
_REFERENCE_PART = "請務必「優先」使用以下提供的參考資料"
if _REFERENCE_PART not in main_rag.SYSTEM_PROMPT:
    raise RuntimeError("main_rag.SYSTEM_PROMPT 的參考資料段落改變了，請同步更新 steps_tutor 的草稿提示")
_TUTOR_RULES = main_rag.SYSTEM_PROMPT.split(_REFERENCE_PART)[0].rstrip()
DRAFT_PROMPT = ChatPromptTemplate.from_messages([("system", _TUTOR_RULES + "\n\n{skill}\n\n{level_hint}"),
                                                 ("human", "{input}")])
# Skill 與課本內容含有 LaTeX 的大括號，一律當成變數傳入，不直接寫進樣板
REWRITE_PROMPT = ChatPromptTemplate.from_messages([("system", "{system}"), ("human", "{input}")])


@dataclass(frozen=True)
class Routing:
    """分流結果：route 為 compute 或 textbook；skills 是挑中的計算 Skill（textbook 時為空）。"""

    route: str
    skills: tuple[str, ...] = ()
    reason: str = ""


@lru_cache(maxsize=1)
def manual_skills() -> dict[str, Skill]:
    """分流與解題用的 Skill（名稱 → Skill），讀一次後快取。"""
    return {skill.name: skill for skill in (parse_skill(p) for p in sorted(MANUAL_DIR.glob("*/SKILL.md")))}


def _calculation_skills() -> list[str]:
    return [name for name in manual_skills() if name not in (ROUTER, FORMAT)]


@lru_cache(maxsize=1)
def step_vocabulary() -> tuple[str, ...]:
    """所有計算 Skill 步驟名稱表裡的方法名稱，用來從草稿找出用到的方法。"""
    return method_names(manual_skills()[name].body for name in _calculation_skills())


def route_question(question: str, client: ChatClient) -> Routing:
    """由分流 Skill 判斷走純 RAG 或計算。計算時只保留存在的 Skill、去掉重複、最多 MAX_SKILLS 個。

    模型輸出不是 JSON 物件時拋出 ValueError。
    """
    names = _calculation_skills()
    schema = {"type": "object", "required": ["route", "skills", "reason"], "properties": {
        "route": {"type": "string", "enum": [COMPUTE, TEXTBOOK]},
        "skills": {"type": "array", "items": {"type": "string", "enum": names}},
        "reason": {"type": "string"}}}
    messages = [{"role": "system", "content": manual_skills()[ROUTER].body.strip()},
                {"role": "user", "content": question}]
    data = load_json(client.chat(messages, schema))
    if not isinstance(data, dict):
        raise ValueError("分流的輸出不是 JSON 物件")
    reason = str(data.get("reason", ""))
    if data.get("route") != COMPUTE:
        return Routing(TEXTBOOK, (), reason)
    chosen = [name for name in data.get("skills") or [] if name in names]
    return Routing(COMPUTE, tuple(dict.fromkeys(chosen))[:MAX_SKILLS], reason)


def _text(llm: Runnable, prompt: ChatPromptTemplate, values: dict) -> str:
    return (prompt | llm | StrOutputParser()).invoke(values)


def limit_blocks(blocks: tuple[ContextBlock, ...], limit: int = MAX_CONTEXT_CHARS) -> tuple[ContextBlock, ...]:
    """依序保留課本段落，總字數超過 limit 時截斷最後一段、捨去其餘段落。"""
    kept: list[ContextBlock] = []
    remaining = limit
    for block in blocks:
        if remaining <= 0:
            break
        kept.append(block if len(block.text) <= remaining else replace(block, text=block.text[:remaining] + "…"))
        remaining -= len(block.text)
    return tuple(kept)


def answer_with_steps(question: str, skills: tuple[str, ...], retriever: BlockSource, llm: Runnable,
                      level_hint: str = "", draft_llm: Runnable | None = None) -> TutorAnswer:
    """計算題的回答：先算（不查課本）→ 查課本 → 整理成固定格式。llm 用於整理；draft_llm 用於寫草稿，預設同 llm。"""
    library = manual_skills()
    methods = "\n\n---\n\n".join([DRAFT_NOTE, *(library[name].body.strip() for name in skills)])
    draft = _text(draft_llm or llm, DRAFT_PROMPT, {
        "skill": methods, "level_hint": main_rag._hint_text(level_hint), "input": question})
    blocks = limit_blocks(retriever.retrieve(search_query(question, methods_in_draft(draft, step_vocabulary()))))
    final = _text(llm, REWRITE_PROMPT, {
        "system": (
            f"{library[FORMAT].body.strip()}\n\n---\n\n{REWRITE_RULES}\n\n"
            f"{main_rag._hint_text(level_hint)}【參考資料】\n{format_context(blocks)}"
        ),
        "input": f"題目：{question}\n\n解答草稿：\n{draft}"})
    if not final.strip():
        raise ValueError("沒有收到 AI 的回覆")
    return TutorAnswer(final, source_list(blocks), passage_list(blocks))


def route(question: str) -> Routing:
    """網頁用：連到 Ollama 分流。"""
    return route_question(question, OllamaClient())


def ask(question: str, skills: tuple[str, ...], level_hint: str = "", think: bool = False) -> TutorAnswer:
    """網頁用：連到 Ollama 與課本資料庫回答計算題。think 只影響寫草稿（先思考再推導）。"""
    retriever, llm = main_rag._tutor()
    draft_llm = main_rag._thinking_llm() if think else llm
    return answer_with_steps(question, skills, retriever, llm, level_hint, draft_llm)
