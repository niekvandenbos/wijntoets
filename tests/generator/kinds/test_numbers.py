from typing import get_args

import pytest

from generator.kinds.numbers import QUANTITY
from graph.edges import Quantity
from tests.conftest import edge, generate, world, wrong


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
    assert q["question"] == "Welke druif geeft doorgaans de meeste tannine?"
    assert q["answer"] == "Nera" and wrong(q) == {"Tinta", "Ferra"}   # rubra (8) is too close to call


def test_too_few_values_give_no_question_and_decimals_read_dutch(made, tmp_path):
    assert made["measure:wl-temp-persen"]["answer"] == "12–18 °C"
    pressure = {"quantity": "pressure", "unit": "bar"}
    edges = [edge("wl-bar-snoei", "Measure", {"subject": "snoei"}, low=2.5, **pressure),
             edge("wl-bar-oogst", "Measure", {"subject": "oogst"}, low=6, **pressure)]
    qs = generate(world(tmp_path, edges, concepts={"snoei": {"kind": "method"}, "oogst": {"kind": "method"}}))
    # one other subject of the quantity: no question (no made-up shifted values)
    assert not [i for i in qs if i.startswith(("measure:", "measure-highest:", "measure-lowest:"))]
    edges.append(edge("wl-bar-persen", "Measure", {"subject": "persen"}, low=9, **pressure))
    concepts = {k: {"kind": "method"} for k in ("snoei", "oogst", "persen")}
    qs = generate(world(tmp_path / "more", edges, concepts=concepts))
    assert qs["measure:wl-bar-snoei"]["answer"] == "2,5 bar" and qs["measure-highest:pressure"]["answer"] == "Persen"


def test_months_per_hemisphere_only(tmp_path):
    places = {"noord": {"name": "noordelijk halfrond", "kind": "zone", "article": "het", "preposition": "op"},
              "zuid": {"name": "zuidelijk halfrond", "kind": "zone", "article": "het", "preposition": "op"}}
    concepts = {"oogst": {"kind": "viticulture", "article": "de"}, "bloei": {"kind": "viticulture", "article": "de"}}
    month = {"quantity": "month", "unit": "maand"}
    edges = [edge("oogst-noord", "Measure", {"subject": "oogst", "area": "noord"}, low=9, high=10, **month),
             edge("oogst-zuid", "Measure", {"subject": "oogst", "area": "zuid"}, low=2, high=4, **month),
             edge("bloei-noord", "Measure", {"subject": "bloei", "area": "noord"}, low=6, **month),
             edge("bloei-zuid", "Measure", {"subject": "bloei", "area": "zuid"}, low=12, **month)]
    qs = generate(world(tmp_path, edges, places=places, concepts=concepts))
    south = qs["measure:oogst-zuid"]
    assert south["question"] == "Wanneer valt de oogst op het zuidelijk halfrond?"
    assert south["answer"] == "Februari–april" and "September–oktober" in wrong(south)
    assert qs["measure:oogst-noord"]["answer"] == "September–oktober"
    assert "measure-highest:month" not in qs   # "the highest month" means nothing


def test_aroma_of_a_grape_in_one_area(tmp_path):
    aromas = {"fruit": {"depth": 1}, "citrus": {"depth": 2, "parent": "fruit"},
              "tropisch": {"depth": 2, "parent": "fruit"}, "citroen": {"depth": 3, "parent": "citrus"},
              "ananas": {"depth": 3, "parent": "tropisch"}, "mango": {"depth": 3, "parent": "tropisch"}}
    edges = [edge("wl-aroma-alba", "HasAroma", {"subject": "alba", "area": "kalkberg", "aroma": "citroen"}),
             edge("wl-aroma-bianca", "HasAroma", {"subject": "bianca", "aroma": "ananas"}),
             edge("wl-aroma-gialla", "HasAroma", {"subject": "gialla", "aroma": "mango"})]
    q = generate(world(tmp_path, edges, aromas=aromas))["aroma:wl-aroma-alba"]
    assert q["question"] == "Welk aroma hoort typisch bij alba in de Kalkberg?" and q["answer"] == "Citroen"


def test_every_quantity_but_month_has_a_dutch_noun():
    assert set(QUANTITY) == set(get_args(Quantity.__value__)) - {"month"}
