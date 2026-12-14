import json

import pytest

from tests.conftest import edge, generate, world, wrong

LEVELS = {"wl-a": "Landwijn", "wl-b": "Kwaliteitswijn", "wl-c": "Premier Cru", "wl-d": "Grand Cru"}


@pytest.fixture(scope="module")
def made(tmp_path_factory) -> dict[str, dict]:
    concepts = {"wl-klassen": {"name": "klassen", "article": "de", "kind": "classification"},
                "wl-oud": {"name": "oude klassen", "article": "de", "kind": "classification"},
                "wl-herkomst": {"name": "herkomst", "article": "de", "kind": "classification"},
                "persing": {"name": "persing", "article": "de", "kind": "method"},
                "plukken": {"kind": "winemaking", "sequence": "persing", "rank": 1},
                "kneuzen": {"kind": "winemaking", "sequence": "persing", "rank": 2},
                "persen": {"kind": "winemaking", "sequence": "persing", "rank": 3}}
    levels = {k: {"name": name, "classification": "wl-klassen", "rank": i}
              for i, (k, name) in enumerate(LEVELS.items(), start=1)}
    levels |= {"wl-oud-grand": {"name": "Oude Grand Cru", "classification": "wl-oud"},
               "wl-cru": {"name": "Cru", "classification": "wl-herkomst"},
               "wl-gewoon": {"name": "Gewoon", "classification": "wl-herkomst"}}
    producers = {k: {"name": f"Château {k[-1].upper()}", "located_in": "hoogland"}
                 for k in ("chateau-a", "chateau-b", "chateau-c", "chateau-d", "chateau-f")}
    edges = [edge("wl-lvl-d", "LevelOf", {"wine": "chateau-a", "level": "wl-d"}, closed=True),
             edge("wl-lvl-d-b", "LevelOf", {"wine": "chateau-b", "level": "wl-d"}),   # its own edge, same level
             edge("wl-lvl-c", "LevelOf", {"wine": ["chateau-c", "chateau-d"], "level": "wl-c"}),
             # an old class of the same name, out of scope: Château F may well be called Grand Cru
             edge("wl-lvl-oud", "LevelOf", {"wine": "chateau-f", "level": "wl-oud-grand"}, in_scope=False),
             edge("wl-lvl-cru", "LevelOf", {"wine": "kalkberg", "level": "wl-cru"}),
             edge("wl-lvl-gewoon", "LevelOf", {"wine": ["steenrijk", "rivierdal"], "level": "wl-gewoon"})]
    return generate(world(tmp_path_factory.mktemp("facts"), edges, concepts=concepts, levels=levels,
                          producers=producers))


def test_ladder_highest_order_and_below(made):
    highest = made["highest:wl-klassen"]
    assert highest["answer"] == "Grand Cru"
    assert all("staat lager dan Grand Cru" in d["explanation"] for d in highest["distractors"])
    order = made["order:wl-klassen"]
    assert order["answer"] == "Landwijn, Kwaliteitswijn, Premier Cru, Grand Cru"
    assert all(sorted(d["text"].split(", ")) == sorted(LEVELS.values()) for d in order["distractors"])
    q = made["below:wl-c"]
    assert q["answer"] == "Kwaliteitswijn" and wrong(q) == {"Grand Cru", "Landwijn"}   # one above, one further below
    assert "below:wl-b" not in made   # nothing further below the answer: only-above options give it away
    top = made["below:wl-d"]   # nothing above the top: both wrong options from further below, never the top itself
    assert top["answer"] == "Premier Cru" and wrong(top) == {"Kwaliteitswijn", "Landwijn"}
    assert "Wat komt in" in top["question"] and "trap" not in top["question"]


def test_steps_of_a_process_in_order(made):
    q = made["order:persing"]
    assert q["question"] == "In welke regel staan de stappen van de persing in de goede volgorde?"
    assert q["answer"] == "Plukken, kneuzen, persen"


def test_level_of_a_chateau_and_closed_level_questions(made):
    q = made["level:wl-lvl-d:chateau-a"]
    assert q["answer"] == "Grand Cru" and wrong(q) <= set(LEVELS.values())
    assert "level:wl-lvl-oud:chateau-f" not in made   # out of scope: no question
    member = made["level-member:wl-d:producer"]
    assert member["answer"] in {"Château A", "Château B"} and wrong(member) == {"Château C", "Château D"}
    q = made["level-not:wl-d:producer"]   # closed: every other château lacks the class; both edges count
    assert q["answer"] in {"Château C", "Château D"} and wrong(q) == {"Château A", "Château B"}
    assert made["level-all:wl-d:producer"]["answer"] == "Château A en Château B"
    assert "level-not:wl-c:producer" not in made   # open level: no NOT question
    # a château holding a like-named class anywhere is never a "not" or a wrong option
    assert not any("Château F" in json.dumps(q, ensure_ascii=False) for q in made.values())


def test_level_member_of_a_place(made):
    q = made["level-member:wl-cru"]   # places: no :producer suffix
    assert q["question"] == "Welk gebied heeft de klasse Cru in de herkomst?" and q["answer"] == "Kalkberg"
    assert wrong(q) == {"Steenrijk", "Rivierdal"}
    assert "level-member:wl-gewoon" not in made   # one other place: too few wrong options
