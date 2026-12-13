import json

import pytest

import sync_questions
from generator.output import Question, read_previous, write
from tests.conftest import old_distractors


def test_rows_match_the_questions_contract(tmp_path):
    q = Question.model_validate({"id": "x:a", "version": "0", "kind": "x", "exam_term": "4.3", "taxonomy": "kennis",
                                 "topic": "t", "question": "Vraag?", "answer": "A",
                                 "distractors": old_distractors("B", "C"), "explanation": "Uitleg.",
                                 "date_sensitive": False, "nodes": ["a"]})
    write({"general/x": [q]}, tmp_path)
    [row] = sync_questions.rows(tmp_path)
    assert read_previous(tmp_path) == {q.id: q}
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
