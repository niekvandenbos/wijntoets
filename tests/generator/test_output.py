import json

import pytest
from pydantic import ValidationError

from generator.output import N_DISTRACTORS, Question, digest, read_previous, write
from tests.conftest import by_id, generator, old_distractors, questions


def question(**changes) -> Question:
    fields = dict(id="x", version="0", kind="k", exam_term="4.3", taxonomy="kennis", topic="t", question="?",
                  answer="a", distractors=old_distractors("b", "c"), explanation="e", date_sensitive=False, nodes=[])
    return Question.model_validate(fields | changes)


def test_questions_are_well_formed():
    files = questions()
    assert "austria" in files
    for q in by_id(files).values():
        assert tuple(q) == tuple(Question.model_fields)
        options = [q["answer"], *(d["text"] for d in q["distractors"])]
        assert len(q["distractors"]) == N_DISTRACTORS and len(set(options)) == len(options), q["id"]


def test_written_files_are_sorted_jsonl(tmp_path):
    write(questions(), tmp_path)
    lines = (tmp_path / "austria.jsonl").read_text(encoding="utf-8").splitlines()
    ids = [json.loads(line)["id"] for line in lines]
    assert ids == sorted(ids)
    index = json.loads((tmp_path / "index.json").read_text(encoding="utf-8"))
    assert set(index["austria"]) == set(ids)


def test_region_folder_writes_nested_questions_file(tmp_path):
    q = question()
    write({"france/bordeaux": [q]}, tmp_path)
    assert read_previous(tmp_path) == {"x": q}
    write({"austria": [q]}, tmp_path)                           # stale nested file is removed
    assert not (tmp_path / "france" / "bordeaux.jsonl").exists()


def test_shared_terroir_fact_lands_in_its_topic_file(tmp_path):
    assert generator().g.files["cause-terraces-erosion"] == "_terroir.yaml"
    write(questions(), tmp_path)
    lines = (tmp_path / "general" / "terroir.jsonl").read_text(encoding="utf-8").splitlines()
    assert "cause-general:cause-terraces-erosion" in {json.loads(line)["id"] for line in lines}
    assert not (tmp_path / "general.jsonl").exists()


def test_question_rejects_repeated_options_placeholders_and_wrong_counts():
    with pytest.raises(ValidationError, match="not unique"):
        question(distractors=old_distractors("A", "c"))   # the same option in another case
    with pytest.raises(ValidationError, match="placeholder"):
        question(question="Waar ligt {area}?")
    with pytest.raises(ValidationError):
        question(distractors=old_distractors("b"))
    with pytest.raises(ValidationError):
        question(exam_term="9.9")


def test_version_and_digest_are_stable():
    assert Question.version_of("Vraag?", "Antwoord") == digest("Vraag?", "Antwoord")[:8]
    assert len(Question.version_of("Vraag?", "Antwoord")) == 8
    assert Question.version_of("Vraag?", "Antwoord") != Question.version_of("Vraag?", "Ander antwoord")
    assert digest("q", ("a", "b")) == digest("q", "a+b")   # a tuple option counts as one part
