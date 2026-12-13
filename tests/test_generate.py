import json
import sys

import generate
from generator import Generator
from generator.output import N_DISTRACTORS, read_previous, write
from tests.conftest import by_id, generator, old_distractors, previous_of, questions, small, world


def test_generating_from_committed_output_changes_nothing(tmp_path):
    """The CI check: running the generator on its own output is a no-op."""
    write(questions(), tmp_path)
    before = {p: p.read_text() for p in tmp_path.rglob("*.*")}
    write(Generator(generator().g, read_previous(tmp_path)).all(), tmp_path)
    assert before == {p: p.read_text() for p in tmp_path.rglob("*.*")}


def test_distractors_and_chosen_member_are_sticky():
    graph = small()
    q = by_id(graph.all())["contains:niederoesterreich"]       # several right answers: one member is chosen
    other = next(c for c in ("Wachau", "Kremstal", "Kamptal") if c != q["answer"])
    previous = previous_of(q, answer=other, distractors=old_distractors("Burgenland", "Steiermark"))
    again = by_id(Generator(graph.g, previous).all())["contains:niederoesterreich"]
    assert again["answer"] == other
    # old distractors that are not valid candidates (regions, not subregions) are re-picked
    assert not {d["text"] for d in again["distractors"]} & {"Burgenland", "Steiermark"}
    refreshed = by_id(Generator(graph.g, previous, refresh={"austria"}).all())["contains:niederoesterreich"]
    assert refreshed == q


def test_only_invalid_distractors_are_replaced():
    gen = small()
    q = by_id(gen.all())["located-in:wachau"]
    keep = q["distractors"][0]["text"]
    old = previous_of(q, distractors=old_distractors(keep, "Wachau"))   # second one is invalid (the place itself)
    again = by_id(Generator(gen.g, old).all())["located-in:wachau"]
    assert again["distractors"][0]["text"] == keep and len(again["distractors"]) == N_DISTRACTORS


def run(monkeypatch, tmp_path, *args: str) -> dict[str, dict]:
    """generate.py main() on the hand-made world; the questions it wrote by ID."""
    monkeypatch.setattr(generate, "FACTS", tmp_path / "facts")
    monkeypatch.setattr(generate, "OUT", tmp_path / "questions")
    monkeypatch.setattr(sys, "argv", ["generate.py", *args])
    generate.main()
    return {q.id: q.model_dump() for q in read_previous(tmp_path / "questions").values()}


def test_main_writes_questions_and_keeps_picks_unless_refreshed(tmp_path, monkeypatch, capsys):
    world(tmp_path / "facts")
    first = run(monkeypatch, tmp_path)
    assert "wijnland: " in capsys.readouterr().out
    index = json.loads((tmp_path / "questions" / "index.json").read_text(encoding="utf-8"))
    assert set(index["wijnland"]) == set(first)
    # an old pick that is still valid stays; --refresh-distractors makes it again
    q = first["contains:hoogland"]
    other = next(c for c in ("Kalkberg", "Steenrijk") if c != q["answer"])
    write({"wijnland": list(previous_of(q, answer=other).values())}, tmp_path / "questions")
    assert run(monkeypatch, tmp_path)["contains:hoogland"]["answer"] == other
    write({"wijnland": list(previous_of(q, answer=other).values())}, tmp_path / "questions")
    assert run(monkeypatch, tmp_path, "--refresh-distractors", "wijnland")["contains:hoogland"] == q
    write({"wijnland": list(previous_of(q, answer=other).values())}, tmp_path / "questions")
    assert run(monkeypatch, tmp_path, "--refresh-distractors")["contains:hoogland"] == q
