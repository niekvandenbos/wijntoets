import json

import pytest

import sync_questions
from generator.output import read_previous
from tests.conftest import FACTS

QUESTIONS = FACTS.parent / "questions"


def test_rows_match_the_questions_contract(tmp_path):
    (tmp_path / "general").mkdir()
    line = (QUESTIONS / "austria.jsonl").read_text(encoding="utf-8").splitlines()[0]
    (tmp_path / "general" / "x.jsonl").write_text(line + "\n", encoding="utf-8")
    [row] = sync_questions.rows(tmp_path)
    [q] = read_previous(tmp_path).values()
    assert row["id"] == q.id and row["exam_term"] == q.exam_term and row["nodes"] == q.nodes
    assert row["distractors"] == [d.text for d in q.distractors]
    assert json.dumps(row, ensure_ascii=False) in sync_questions.sql([row])


def test_sql_refuses_empty_and_tagged_input(tmp_path):
    with pytest.raises(ValueError, match="no questions"):
        sync_questions.sql(sync_questions.rows(tmp_path))
    with pytest.raises(ValueError, match="dollar-quote"):
        sync_questions.sql([{"question": f"a {sync_questions.TAG} b"}])


def test_rows_fail_on_a_missing_field(tmp_path):
    (tmp_path / "x.jsonl").write_text('{"id": "a", "version": "1", "kind": "k"}\n', encoding="utf-8")
    with pytest.raises(KeyError):
        sync_questions.rows(tmp_path)
