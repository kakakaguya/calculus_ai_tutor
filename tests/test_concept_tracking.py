import gc
import importlib
import json
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest

from tutor.main_rag import TutorAnswer
from tutor.steps_tutor import Routing


@pytest.fixture
def app(monkeypatch):
    tempdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
    db_path = Path(tempdir.name) / "test.db"
    monkeypatch.setenv("CALCULUS_TUTOR_DB", str(db_path))

    import web_app
    module = importlib.reload(web_app)
    with module.connect_db() as conn:
        conn.executescript("""
            CREATE TABLE users (user_id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL, email TEXT UNIQUE, created_at DATETIME DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE conversations (conversation_id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, title TEXT, created_at DATETIME DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE qa_records (record_id INTEGER PRIMARY KEY AUTOINCREMENT, conversation_id INTEGER NOT NULL, material_id INTEGER, question TEXT NOT NULL, answer TEXT, created_at DATETIME DEFAULT CURRENT_TIMESTAMP);
        """)
    module.initialize_database()
    try:
        yield module
    finally:
        gc.collect()
        tempdir.cleanup()


def test_initialize_database_creates_tags_column_and_user_concepts(app):
    with app.connect_db() as conn:
        qa_cols = {row["name"] for row in conn.execute("PRAGMA table_info(qa_records)")}
        tables = {row["name"] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "tags" in qa_cols
    assert "user_concepts" in tables


def test_track_question_concepts_counts_glossary_and_collects_closed_vocab_tags(app):
    user = app.login_or_register("小明")
    user_id = user["user_id"]

    tags1 = app.track_question_concepts(user_id, "請問羅必達法則和乘積法則怎麼用？")
    tags2 = app.track_question_concepts(user_id, "我還是不懂羅必達法則")
    tags3 = app.track_question_concepts(user_id, "微積分好難，但微積分基本定理跟積分有關嗎？")

    assert tags1 == ["羅必達法則", "乘積法則"]
    assert tags2 == ["羅必達法則"]
    assert "微積分基本定理" in tags3
    assert "積分" in tags3

    assert app.get_repeated_concepts(user_id) == ["羅必達法則"]
    assert app.get_repeated_concepts(user_id, min_count=3) == []


def test_track_question_concepts_does_not_false_match_integral_from_calculus(app):
    user = app.login_or_register("小華")
    tags = app.track_question_concepts(user["user_id"], "請問微積分應該怎麼準備？")
    assert tags == []


def test_get_repeated_concepts_orders_by_count_and_limits_to_five(app):
    user = app.login_or_register("阿美")
    uid = user["user_id"]
    with app.connect_db() as conn:
        for idx, (term, count) in enumerate(
            [("極限", 2), ("導數", 5), ("連鎖律", 3), ("分部積分", 4), ("泰勒級數", 6), ("偏導數", 2), ("連續", 1)]
        ):
            conn.execute(
                "INSERT INTO user_concepts (user_id, term, ask_count, last_asked) VALUES (?, ?, ?, ?)",
                (uid, term, count, f"2026-01-01 00:00:0{idx}"),
            )

    repeated = app.get_repeated_concepts(uid, min_count=2)
    assert repeated == ["泰勒級數", "導數", "分部積分", "連鎖律", "偏導數"]


def test_build_level_hint_includes_level_summary_weaknesses_and_repeated_terms(app):
    profile = {
        "level": "初學",
        "summary": "剛開始學導數，對複合函數容易卡關",
        "weaknesses": ["連鎖律", "隱函數微分"],
    }
    hint = app.build_level_hint(profile, ["連鎖律", "極限"])
    assert "初學者" in hint
    assert "學生近期學習狀況摘要：剛開始學導數，對複合函數容易卡關。" in hint
    assert "學生較弱的主題：連鎖律、隱函數微分" in hint
    assert "【連鎖律、極限】" in hint
    assert "白話額外補充其核心定義與直覺意義" in hint

    assert app.build_level_hint(None, []) == ""
    only_repeated = app.build_level_hint(None, ["連鎖律"])
    assert "【連鎖律】" in only_repeated


def test_answer_question_saves_tags_and_passes_repeated_concepts_to_rag_and_steps(app):
    user = app.login_or_register("測試員")
    conv_id = app.get_conversations(user["user_id"])[0]["conversation_id"]

    with patch.object(app, "call_route", return_value=Routing("textbook", (), "觀念")), \
         patch("tutor.main_rag.ask", return_value=TutorAnswer("首次回答", ())) as rag_ask:
        first = app.answer_question(conv_id, "什麼是連鎖律？")
    assert first["tags"] == ["連鎖律"]
    assert rag_ask.call_args.kwargs.get("level_hint") is None

    with patch.object(app, "call_route", return_value=Routing("textbook", (), "觀念")), \
         patch("tutor.main_rag.ask", return_value=TutorAnswer("第二次回答", ())) as rag_ask2:
        second = app.answer_question(conv_id, "連鎖律還是不懂")
    assert second["tags"] == ["連鎖律"]
    assert "【連鎖律】" in rag_ask2.call_args.kwargs["level_hint"]

    with patch.object(app, "call_route", return_value=Routing("compute", ("manual-differentiation",), "計算")), \
         patch("tutor.steps_tutor.ask", return_value=TutorAnswer("步驟回答", ())) as steps_ask:
        third = app.answer_question(conv_id, "用連鎖律求 cos(2x) 的導數")
    assert third["tags"] == ["連鎖律", "導數"]
    assert "【連鎖律】" in steps_ask.call_args.kwargs["level_hint"]

    history = app.get_history(conv_id)
    assert [row["tags"] for row in history] == [
        ["連鎖律"],
        ["連鎖律"],
        ["連鎖律", "導數"],
    ]
