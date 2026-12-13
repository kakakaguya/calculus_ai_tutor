import json

import pytest
from langchain_core.runnables import RunnableLambda

from tutor import steps_tutor
from tutor.retrieval import ContextBlock

BLOCKS = (
    ContextBlock(chunk_id="A", section="2.5", section_title="The Chain Rule",
                 label="2.5 The Chain Rule", text="Chain rule text.", is_example=False),
)


class FakeClient:
    """假的分流模型：回傳固定的 JSON，並記下收到的訊息與格式。"""

    def __init__(self, reply: dict):
        self.reply = json.dumps(reply, ensure_ascii=False)
        self.calls = []

    def chat(self, messages, schema):
        self.calls.append((messages, schema))
        return self.reply


class FakeRetriever:
    def __init__(self, blocks=BLOCKS, log=None):
        self.blocks = blocks
        self.log = log if log is not None else []
        self.questions = []

    def retrieve(self, question):
        self.log.append("retrieve")
        self.questions.append(question)
        return self.blocks


class RecordingLlm:
    """依序回傳指定的文字，並記下每一次的提示（log 用來比對和檢索的先後順序）。"""

    def __init__(self, *replies, log=None):
        self.replies = list(replies)
        self.prompts = []
        self.log = log if log is not None else []
        self.runnable = RunnableLambda(self._call)

    def _call(self, prompt_value):
        self.log.append("llm")
        self.prompts.append(prompt_value.to_messages())
        return self.replies.pop(0)


def test_compute_route_keeps_known_skills_without_duplicates_and_at_most_three():
    client = FakeClient({"route": "compute", "skills": ["manual-limit", "manual-limit", "unknown",
                                                         "manual-differentiation", "manual-equation",
                                                         "manual-series"], "reason": "r"})

    routing = steps_tutor.route_question("題目", client)

    assert routing.route == "compute"
    assert routing.skills == ("manual-limit", "manual-differentiation", "manual-equation")
    assert routing.reason == "r"


def test_textbook_route_drops_any_skills():
    client = FakeClient({"route": "textbook", "skills": ["manual-integration"], "reason": "只問方法"})

    routing = steps_tutor.route_question("要怎麼解這類積分？", client)

    assert routing.route == "textbook"
    assert routing.skills == ()


def test_router_offers_both_routes_and_only_calculation_skills():
    client = FakeClient({"route": "textbook", "skills": [], "reason": ""})

    steps_tutor.route_question("什麼是極限？", client)

    messages, schema = client.calls[0]
    assert schema["properties"]["route"]["enum"] == ["compute", "textbook"]
    offered = schema["properties"]["skills"]["items"]["enum"]
    assert "manual-router" not in offered and "manual-format" not in offered
    assert {"manual-differentiation", "manual-integration", "manual-limit"} <= set(offered)
    assert messages[0]["content"] == steps_tutor.manual_skills()["manual-router"].body.strip()
    assert messages[1]["content"] == "什麼是極限？"


def test_router_skill_explains_when_to_use_the_textbook_route():
    body = steps_tutor.manual_skills()["manual-router"].body
    assert "沒有給具體的函數或式子" in body
    assert '"route"' in body


def test_invalid_router_output_raises():
    class BrokenClient:
        def chat(self, messages, schema):
            return "不是 JSON"

    with pytest.raises(ValueError):
        steps_tutor.route_question("q", BrokenClient())


def test_compute_first_without_textbook_then_search_and_rewrite_with_textbook():
    log = []
    llm = RecordingLlm("草稿：答案是 -15x^2 sin(5x^3)", "**題目理解**：…\n**答案**：-15x^2 sin(5x^3)", log=log)
    retriever = FakeRetriever(log=log)

    result = steps_tutor.answer_with_steps("求 cos(5x³) 的導數", ("manual-differentiation",), retriever, llm.runnable)

    assert log == ["llm", "retrieve", "llm"]  # 先算，算完才查課本，最後整理
    assert retriever.questions == ["求 cos(5x³) 的導數"]
    skills = steps_tutor.manual_skills()
    draft_system, draft_human = llm.prompts[0]
    assert skills["manual-differentiation"].body.strip() in draft_system.content
    assert skills["manual-format"].body.strip() not in draft_system.content
    assert "Chain rule text." not in draft_system.content and "參考資料" not in draft_system.content
    assert "繁體中文" in draft_system.content
    assert draft_human.content == "求 cos(5x³) 的導數"
    rewrite_system, rewrite_human = llm.prompts[1]
    assert skills["manual-format"].body.strip() in rewrite_system.content
    assert "【教材 1】2.5 The Chain Rule\nChain rule text." in rewrite_system.content
    assert "草稿：答案是 -15x^2 sin(5x^3)" in rewrite_human.content
    assert result.answer.startswith("**題目理解**")
    assert [s["label"] for s in result.sources] == ["2.5 The Chain Rule"]


def test_textbook_is_searched_with_methods_used_in_the_draft():
    draft = "令 u = x，用分部積分。分部積分後再用一次分部積分，最後整理。"
    llm = RecordingLlm(draft, "整理後")
    retriever = FakeRetriever()

    steps_tutor.answer_with_steps("求 ∫ e^(2x) sin(3x) dx", ("manual-integration",), retriever, llm.runnable)

    assert retriever.questions == ["分部積分：求 ∫ e^(2x) sin(3x) dx"]


def test_textbook_given_to_rewrite_is_limited_in_length():
    long_block = ContextBlock(chunk_id="L", section="11.8", section_title="Power Series", label="11.8 Power Series",
                              text="x" * (steps_tutor.MAX_CONTEXT_CHARS * 2), is_example=False)
    llm = RecordingLlm("草稿", "整理後")

    steps_tutor.answer_with_steps("q", ("manual-power-series",), FakeRetriever((long_block, *BLOCKS)), llm.runnable)

    rewrite_system = llm.prompts[1][0].content
    assert rewrite_system.count("x" * 100) <= steps_tutor.MAX_CONTEXT_CHARS // 100
    assert "11.8 Power Series" in rewrite_system


def test_draft_can_use_a_separate_model_for_thinking_mode():
    draft_llm = RecordingLlm("草稿")
    rewrite_llm = RecordingLlm("整理後")

    result = steps_tutor.answer_with_steps("q", ("manual-limit",), FakeRetriever(), rewrite_llm.runnable,
                                           draft_llm=draft_llm.runnable)

    assert result.answer == "整理後"
    assert len(draft_llm.prompts) == 1 and len(rewrite_llm.prompts) == 1


def test_rewrite_rules_forbid_recalculating_and_inventing_sources():
    for rule in ("不要重新計算", "照抄草稿", "不可自己新增或命名來源", "參考資料中有的編號"):
        assert rule in steps_tutor.REWRITE_RULES


def test_empty_rewrite_raises():
    llm = RecordingLlm("草稿", "   ")

    with pytest.raises(ValueError):
        steps_tutor.answer_with_steps("q", ("manual-limit",), FakeRetriever(), llm.runnable)


def test_every_calculation_skill_is_listed_in_the_router_table():
    library = steps_tutor.manual_skills()
    router = library["manual-router"].body
    for name in library:
        if name not in ("manual-router", "manual-format"):
            assert f"| {name} |" in router, name


def test_power_series_skill_covers_radius_endpoints_and_known_series():
    body = steps_tutor.manual_skills()["manual-power-series"].body
    for topic in ("收斂半徑", "端點", "比值審斂法", "arctan"):
        assert topic in body


def test_level_hint_is_passed_to_both_draft_and_rewrite_prompts():
    llm = RecordingLlm("草稿", "整理後")
    hint = "學生是初學者。重複疑問：【連鎖律】。"

    steps_tutor.answer_with_steps("求導數", ("manual-differentiation",), FakeRetriever(), llm.runnable, level_hint=hint)

    draft_system = llm.prompts[0][0].content
    rewrite_system = llm.prompts[1][0].content
    assert f"【學生程度】{hint}" in draft_system
    assert f"【學生程度】{hint}\n\n【參考資料】" in rewrite_system
