from generator import Generator
from generator.rank import SPELLING_VARIANT, lex, pick_any
from tests.conftest import world


def test_lex_and_pick_any():
    assert lex("Pouilly-Fuissé", "pouilly-fuissé") == 1.0
    assert 0.5 < lex("Pouilly-Fuissé", "Pouilly-Fumé") < SPELLING_VARIANT
    picked = pick_any("q", "a", ["x", "y", "z"], "general")
    assert len(picked) == 2 and picked == pick_any("q", "b", ["z", "y", "x"], "elders")   # stable, order-free


def test_pool_takes_the_answers_sort(tmp_path):
    rank = Generator(world(tmp_path)).rank
    assert set(rank.pool("alba")) == {"bianca", "nera", "ferra", "gialla", "rubra", "tinta"}
    assert set(rank.pool("kalkberg")) == {"steenrijk", "rivierdal", "moerasgrond"}   # subregions only
    assert "red" in rank.pool("white") and "sweet" not in rank.pool("white")


def test_ranked_prefers_the_same_colour_and_drops_spelling_variants(tmp_path):
    graph = world(tmp_path, grapes={"giallla": {"style": "white"}})
    rank = Generator(graph).rank
    ranked = rank.ranked("q", "gialla", ["rubra", "tinta", "ferra", "giallla", "alba"], "wijnland")
    assert "giallla" not in ranked                      # a spelling variant of the answer
    assert set(ranked[:2]) == {"ferra", "alba"}         # white like the answer first
    assert rank.distractors("q", "gialla", ["rubra", "tinta", "ferra", "alba"], "wijnland") == ranked[:2]


def test_ranked_never_offers_two_factors_that_read_the_same(tmp_path):
    graph = world(tmp_path, factors={"heet": {"kind": "climate", "name": "heet klimaat"},
                                     "zwoel": {"kind": "climate", "name": "zwoele zomers", "similar": ["heet"]},
                                     "guur": {"kind": "climate", "name": "gure wind"},
                                     "nat": {"kind": "climate", "name": "natte herfst"}})
    ranked = Generator(graph).rank.ranked("q", "nat", ["heet", "zwoel", "guur"], "wijnland")
    assert len(ranked) == 2 and "guur" in ranked
