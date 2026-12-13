from typing import get_args

import pytest

from generator.dutch import cap
from generator.kinds.numbers import QUANTITY
from graph.edges import HasAroma, Quantity
from graph.nodes import Aroma, Grape
from tests.conftest import by_id, edge, generate, generator, make, questions, world, wrong


@pytest.fixture(scope="module")
def made(tmp_path_factory) -> dict[str, dict]:
    concepts = {k: {"kind": "method"} for k in ("snoei", "oogst", "persen", "gisten")}
    aromas = {"fruit": {"depth": 1}, "citrus": {"depth": 2, "parent": "fruit"},
              "rood-fruit": {"depth": 2, "parent": "fruit"}, "steenfruit": {"depth": 2, "parent": "fruit"},
              "citroen": {"depth": 3, "parent": "citrus"}, "limoen": {"depth": 3, "parent": "citrus"},
              "aardbei": {"depth": 3, "parent": "rood-fruit"}, "kers": {"depth": 3, "parent": "rood-fruit"},
              "pruim": {"depth": 3, "parent": "steenfruit"}}
    grapes = {"nera": {"style": "red", "profile": {"tannin": 9}},
              "rubra": {"style": "red", "profile": {"tannin": 8}},
              "tinta": {"style": "red", "profile": {"tannin": 5}},
              "ferra": {"style": "white", "profile": {"tannin": 1}}}
    temperature = {"quantity": "temperature", "unit": "°C"}
    edges = [edge("wl-temp-snoei", "Measure", {"subject": "snoei"}, low=-4, high=0, **temperature),
             edge("wl-temp-oogst", "Measure", {"subject": "oogst"}, low=10, high=14, **temperature),
             edge("wl-temp-persen", "Measure", {"subject": "persen"}, low=12, high=18, **temperature),
             edge("wl-temp-gisten", "Measure", {"subject": "gisten"}, low=25, **temperature),
             edge("wl-aroma-alba", "HasAroma", {"subject": "alba", "aroma": "citroen"}),
             edge("wl-aroma-bianca", "HasAroma", {"subject": "bianca", "aroma": "aardbei"}),
             edge("wl-aroma-ferra", "HasAroma", {"subject": "ferra", "aroma": "kers"}),
             edge("wl-aroma-gialla", "HasAroma", {"subject": "gialla", "aroma": "limoen"}),
             edge("wl-aroma-nera", "HasAroma", {"subject": "nera", "aroma": "pruim"})]
    return generate(world(tmp_path_factory.mktemp("facts"), edges, concepts=concepts, aromas=aromas, grapes=grapes))


def test_measure_values_never_overlap(made):
    q = made["measure:wl-temp-oogst"]
    assert q["question"] == "Welke temperatuur hoort bij oogst?" and q["answer"] == "10–14 °C"
    assert wrong(q) == {"-4–0 °C", "25 °C"}   # 12–18 °C overlaps the answer
    assert made["measure:wl-temp-gisten"]["answer"] == "25 °C"


def test_highest_and_lowest_are_computed(made):
    assert made["measure-highest:temperature"]["answer"] == "Gisten"
    assert made["measure-lowest:temperature"]["answer"] == "Snoei"
    assert made["measure-lowest:temperature"]["question"] == "Waarbij is de temperatuur het laagst?"


def test_aromas_of_the_same_colour_outside_the_subjects_groups(made):
    q = made["aroma:wl-aroma-alba"]
    assert q["question"] == "Welk aroma hoort typisch bij alba?" and q["answer"] == "Citroen"
    # limoen is citrus like citroen (alba may well smell of it); pruim belongs to a red grape
    assert wrong(q) == {"Aardbei", "Kers"}


def test_profile_most_only_with_a_clear_gap(made):
    q = made["profile-most:tannin"]
    assert q["answer"] == "Nera" and wrong(q) == {"Tinta", "Ferra"}   # rubra (8) is too close to call


def test_measure_values_never_overlap_and_extremes_are_computed(tmp_path):
    qs = by_id(questions())
    # too few other subjects of the quantity: no question (no made-up shifted values)
    assert "measure:wm-temp-white-fermentation" not in qs and "measure:sf-pressure-traditional-method" not in qs
    assert "measure-highest:temperature" not in qs
    extra = """concepts:
  test-cold: {kind: winemaking, name: proef koud}
  test-cool: {kind: winemaking, name: proef koel}
edges:
  - {id: at-test-cold, type: Measure, roles: {subject: test-cold}, quantity: temperature, low: -4, high: 0,
     unit: "°C", explanation: "Test."}
  - {id: at-test-cool, type: Measure, roles: {subject: test-cool}, quantity: temperature, low: 2.5, unit: "°C",
     explanation: "Test."}
"""
    made = make(tmp_path, extra)
    assert made["measure:at-test-cool"]["answer"] == "2,5 °C"
    white = made["measure:wm-temp-white-fermentation"]
    assert white["question"] == "Welke temperatuur hoort bij de alcoholische gisting van witte wijn?"
    assert white["answer"] == "16–22 °C" and wrong(white) == {"2,5 °C", "26–32 °C"}
    highest, lowest = made["measure-highest:temperature"], made["measure-lowest:temperature"]
    assert highest["answer"] == "De alcoholische gisting van rode wijn" and lowest["answer"] == "Proef koud"
    assert lowest["question"] == "Waarbij is de temperatuur het laagst?"


def test_months_per_hemisphere_only():
    qs = by_id(questions())
    south = qs["measure:vt-harvest-south"]
    assert south["question"] == "Wanneer valt de oogst op het zuidelijk halfrond?"
    assert south["answer"] == "Februari–april"
    assert "September–oktober" in wrong(south)
    assert qs["measure:vt-harvest-north"]["answer"] == "September–oktober"
    assert "measure:vt-harvest-south:chile" not in qs   # per country: the same question again
    assert "measure-highest:month" not in qs   # "the highest month" means nothing


def test_aromas_take_wrong_options_from_other_groups_of_the_same_colour():
    graph, qs = generator().g, by_id(questions())
    q = qs["aroma:aroma-sauvignon-blanc"]
    assert q["question"] == "Welk aroma hoort typisch bij sauvignon blanc?" and q["answer"] in {"Kruisbes", "Gras"}
    marlborough = qs["aroma:nz-aroma-marlborough"]
    assert marlborough["question"] == "Welk aroma hoort typisch bij sauvignon blanc in Marlborough?"
    by_name = {cap(n.name): n for n in graph.nodes.values() if isinstance(n, Aroma) and n.depth == 3}
    for q in (q for q in qs.values() if q["kind"] == "aroma"):
        edge_ = graph.edges[q["nodes"][0]]
        subject = graph.nodes[edge_.roles["subject"][0]]
        mine = {a for e in graph.of_type(HasAroma) if subject.key in e.roles["subject"] for a in e.roles["aroma"]}
        for d in q["distractors"]:
            wrong_aroma = by_name[d["text"]]
            assert wrong_aroma.key not in mine, q["id"]
            assert wrong_aroma.parent not in {graph.get(a, Aroma).parent for a in mine}, q["id"]
            owners = [graph.nodes[e.roles["subject"][0]] for e in graph.of_type(HasAroma)
                      if wrong_aroma.key in e.roles["aroma"]]
            # same colour, or "which one is a white-wine aroma" gives it away (every subject here has enough)
            assert any(isinstance(o, Grape) and isinstance(subject, Grape) and o.style == subject.style
                       for o in owners), q["id"]
    assert qs["cause-effect-general:fr-aroma-maceration-carbonique"]["question"] == \
        "Welk aroma krijgt een wijn door macération carbonique?"
    assert qs["cause-general:fr-aroma-maceration-carbonique"]["question"] == \
        "Waardoor krijgt een wijn tonen van banaan en kersensnoep?"



def test_profile_most_only_with_a_clear_gap_on_the_real_grapes():
    graph, qs = generator().g, by_id(questions())
    q = qs["profile-most:tannin"]
    assert q["question"] == "Welke druif geeft doorgaans de meeste tannine?" and q["answer"] in {"Nebbiolo", "Tannat"}
    score = {cap(n.name): n.profile["tannin"] for n in graph.nodes.values()
             if isinstance(n, Grape) and n.profile and "tannin" in n.profile}
    assert all(score[d["text"]] <= 9 - 3 for d in q["distractors"])
    assert "Cabernet sauvignon" not in wrong(q)   # 8: too close to call


def test_every_quantity_but_month_has_a_dutch_noun():
    assert set(QUANTITY) == set(get_args(Quantity.__value__)) - {"month"}
