from tutor import steps_tutor
from tutor.draft_methods import method_names, methods_in_draft, search_query

SKILL_BODY = """# 積分

## 步驟名稱

| 步驟名稱 | 規則 |
|---|---|
| 分部積分 | ∫u dv = uv − ∫v du |
| 部分分式 | 寫出分解後的形式 |
| 取對數／取指數 | 兩邊取對數 |
| 整理 | 化簡 |

## 常見錯誤

| 不是步驟名稱 | 說明 |
|---|---|
"""


def test_method_names_reads_first_column_of_step_table_only():
    names = method_names((SKILL_BODY,))

    assert names == ("分部積分", "部分分式", "取對數", "取指數")  # 「整理」太籠統、其他表格不算


def test_method_names_of_real_skills_include_key_methods():
    names = set(steps_tutor.step_vocabulary())

    assert {"分部積分", "部分分式", "羅必達法則", "連鎖律", "乘積法則"} <= names
    assert not names & {"整理", "常數倍", "代入求值"}


def test_methods_in_draft_ranks_by_count_then_first_appearance_and_caps():
    draft = "先用部分分式。再分部積分，分部積分後取對數，最後再分部積分。取指數"

    assert methods_in_draft(draft, ("取指數", "部分分式", "分部積分", "取對數"), limit=3) == (
        "分部積分", "部分分式", "取對數")


def test_methods_in_draft_accepts_common_alternative_spellings():
    draft = "使用鏈鎖律與洛必達法則"

    assert methods_in_draft(draft, ("連鎖律", "羅必達法則")) == ("連鎖律", "羅必達法則")


def test_methods_in_draft_drops_names_contained_in_a_longer_match():
    assert methods_in_draft("用三角代換", ("三角代換", "代換")) == ("三角代換",)


def test_methods_in_draft_is_empty_when_nothing_matches():
    assert methods_in_draft("直接算出答案 3", ("分部積分",)) == ()


def test_search_query_puts_methods_before_question():
    assert search_query("求 ∫ e^(2x) sin(3x) dx", ("分部積分",)) == "分部積分：求 ∫ e^(2x) sin(3x) dx"
    assert search_query("題目", ()) == "題目"
