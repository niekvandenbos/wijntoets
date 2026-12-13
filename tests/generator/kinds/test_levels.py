import json

import pytest

from generator.dutch import cap
from graph.nodes import Level
from tests.conftest import by_id, edge, generate, generator, questions, world, wrong

LEVELS = {"wl-a": "Landwijn", "wl-b": "Kwaliteitswijn", "wl-c": "Premier Cru", "wl-d": "Grand Cru"}


@pytest.fixture(scope="module")
def made(tmp_path_factory) -> dict[str, dict]:
    concepts = {"wl-klassen": {"name": "klassen", "article": "de", "kind": "classification"},
                "persing": {"name": "persing", "article": "de", "kind": "method"},
                "plukken": {"kind": "winemaking", "sequence": "persing", "rank": 1},
                "kneuzen": {"kind": "winemaking", "sequence": "persing", "rank": 2},
                "persen": {"kind": "winemaking", "sequence": "persing", "rank": 3}}
    levels = {k: {"name": name, "classification": "wl-klassen", "rank": i}
              for i, (k, name) in enumerate(LEVELS.items(), start=1)}
    producers = {k: {"name": f"Château {k[-1].upper()}", "located_in": "hoogland"}
                 for k in ("chateau-a", "chateau-b", "chateau-c", "chateau-d")}
    edges = [edge("wl-lvl-d", "LevelOf", {"wine": ["chateau-a", "chateau-b"], "level": "wl-d"}, closed=True),
             edge("wl-lvl-c", "LevelOf", {"wine": ["chateau-c", "chateau-d"], "level": "wl-c"})]
    return generate(world(tmp_path_factory.mktemp("facts"), edges, concepts=concepts, levels=levels,
                          producers=producers))


def test_ladder_highest_order_and_below(made):
    assert made["highest:wl-klassen"]["answer"] == "Grand Cru"
    assert made["order:wl-klassen"]["answer"] == "Landwijn, Kwaliteitswijn, Premier Cru, Grand Cru"
    q = made["below:wl-c"]
    assert q["answer"] == "Kwaliteitswijn" and wrong(q) == {"Grand Cru", "Landwijn"}   # one above, one further below
    assert "below:wl-b" not in made   # nothing further below the answer: only-above options give it away


def test_steps_of_a_process_in_order(made):
    q = made["order:persing"]
    assert q["question"] == "In welke regel staan de stappen van de persing in de goede volgorde?"
    assert q["answer"] == "Plukken, kneuzen, persen"


def test_level_of_a_chateau_and_closed_level_questions(made):
    assert made["level:wl-lvl-d:chateau-a"]["answer"] == "Grand Cru"
    member = made["level-member:wl-d:producer"]
    assert member["answer"] in {"Château A", "Château B"} and wrong(member) == {"Château C", "Château D"}
    q = made["level-not:wl-d:producer"]   # closed: every other château lacks the class
    assert q["answer"] in {"Château C", "Château D"} and wrong(q) == {"Château A", "Château B"}
    assert made["level-all:wl-d:producer"]["answer"] == "Château A en Château B"
    assert "level-not:wl-c:producer" not in made   # open level: no NOT question


def test_below_offers_one_level_above_and_one_further_below():
    gen, qs = generator(), by_id(questions())
    for q in qs.values():
        if q["kind"] == "below":
            level = gen.g.get(q["id"].split(":", 1)[1], Level)
            rank = {cap(n.name): n.rank for n in gen.g.nodes.values()
                    if isinstance(n, Level) and n.classification == level.classification and n.rank is not None}
            answer = rank[q["answer"]]
            ranks = sorted(rank[d["text"]] for d in q["distractors"])
            assert level.rank is not None and ranks[0] < answer and ranks[1] >= level.rank, q["id"]


def test_highest_explains_that_the_others_rank_lower():
    for q in by_id(questions()).values():
        if q["kind"] == "highest":
            assert all("lagere trap" in d["explanation"] for d in q["distractors"]), q["id"]


def test_classification_questions():
    qs = by_id(questions())
    latour = qs["level:fr-level-1855-premiers:chateau-latour"]
    assert latour["answer"] == "Premier Grand Cru Classé"
    assert wrong(latour) == {"Grand Cru Classé", "Cru Bourgeois"}   # not "gemeente"
    assert "level:fr-level-saint-emilion-top:chateau-cheval-blanc" not in qs   # left the classification: out of scope
    premiers = {"Château Lafite Rothschild", "Château Latour", "Château Margaux", "Château Haut-Brion",
                "Château Mouton Rothschild"}   # Mouton has its own edge: the closed level takes both together
    q = qs["level-not:fr-bx-premier-grand-cru-classe:producer"]   # fixed suffix per type: stable when places join
    assert q["answer"] not in premiers and wrong(q) <= premiers
    # Cheval Blanc held Saint-Émilion Premier Grand Cru Classé (out of scope): never a "not" or a wrong option here
    assert not any("Cheval Blanc" in json.dumps(q, ensure_ascii=False) for i, q in qs.items()
                   if i.startswith(("level-not:fr-bx-premier-grand-cru-classe",
                                    "level-all:fr-bx-premier-grand-cru-classe")))
    assert qs["level-member:fr-rhone-cru"]["question"].startswith("Welk gebied heeft de klasse Cru van de Rhône")
    # Yquem is the only other château: too few wrong options
    assert "level-member:fr-bx-premier-grand-cru-classe" not in qs
    assert "level-not:it-docg" not in qs   # open level: no NOT question


def test_sequence_order():
    assert by_id(questions())["order:growth-cycle"]["answer"] == "Uitbotten, bloei, vruchtzetting, véraison, oogst"
