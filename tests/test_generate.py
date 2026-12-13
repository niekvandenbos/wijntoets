import json
import sys

import generate
from generator import Generator
from generator.output import N_DISTRACTORS, read_previous, write
from tests.conftest import by_id, old_distractors, previous_of, world, wrong


def test_distractors_and_chosen_member_are_sticky(tmp_path):
    graph = world(tmp_path)
    q = by_id(Generator(graph).all())["contains:hoogland"]       # two right answers: one member is chosen
    other = next(c for c in ("Kalkberg", "Steenrijk") if c != q["answer"])
    previous = previous_of(q, answer=other, distractors=old_distractors("Laagland", "Zandvlakte"))
    again = by_id(Generator(graph, previous).all())["contains:hoogland"]
    assert again["answer"] == other
    # old distractors that are not valid candidates (regions, not subregions) are re-picked
    assert not wrong(again) & {"Laagland", "Zandvlakte"}
    refreshed = by_id(Generator(graph, previous, refresh={"wijnland"}).all())["contains:hoogland"]
    assert refreshed == q


def test_only_invalid_distractors_are_replaced(tmp_path):
    graph = world(tmp_path)
    q = by_id(Generator(graph).all())["located-in:kalkberg"]
    keep = q["distractors"][0]["text"]
    old = previous_of(q, distractors=old_distractors(keep, "Kalkberg"))   # second one is invalid (the place itself)
    again = by_id(Generator(graph, old).all())["located-in:kalkberg"]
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
