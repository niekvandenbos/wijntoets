from generator.dutch import Words, cap, dutch, join
from tests.conftest import by_id, questions, world


def test_cap_join_and_numbers():
    assert cap("löss") == "Löss" and cap("") == ""
    assert join(["a"]) == "a" and join(["a", "b", "c"]) == "a, b en c"
    assert dutch(12.5) == "12,5" and dutch(1500) == "1.500" and dutch(-4) == "-4"


def test_names_with_article_and_preposition(tmp_path):
    graph = world(tmp_path, places={"meer": {"name": "Meer", "article": "het", "kind": "subregion",
                                             "located_in": "laagland", "preposition": "bij"}})
    words = Words(graph)
    assert words.the("hoogland") == "het Hoogland" and words.the("wijnland") == "Wijnland"
    assert words.in_("hoogland") == "in het Hoogland" and words.in_("meer") == "bij het Meer"
    assert words.names(["nera", "alba"]) == "alba en nera"   # alphabetical
    assert words.fill({"area": ("hoogland",)})["in_area"] == "in het Hoogland"


def test_named_and_topic(tmp_path):
    graph = world(tmp_path, places={"hoogland-noord": {"name": "Hoogland-Noord", "kind": "subregion",
                                                       "located_in": "hoogland"}})
    words = Words(graph)
    assert words.named("hoogland-noord", "hoogland") and not words.named("kalkberg", "hoogland")
    assert words.topic(["kalkberg"], "wijnland") == "Wijnland – Hoogland"
    assert words.topic(["alba"], "wijnland") == "Wijnland" and words.topic([], "general") == "Algemeen"


def test_why_says_what_a_wrong_option_belongs_to(tmp_path):
    words = Words(world(tmp_path))
    assert words.why("kalkberg") == "De Kalkberg ligt in het Hoogland."
    assert words.why("ferra") == "Ferra hoort bij Kustgebied."


def test_place_preposition():
    q = by_id(questions())["cause-effect:at-cause-neusiedlersee-1"]
    assert q["question"].startswith("Wat is bij de Neusiedlersee")
