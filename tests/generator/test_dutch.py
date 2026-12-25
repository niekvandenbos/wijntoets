from generator.dutch import Words, cap, dutch, join
from tests.conftest import edge, world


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
    assert words.why("ferra") == "Ferra wordt veel verbouwd in het Kustgebied."


def test_why_effect_names_the_cause_and_agrees_with_the_number(tmp_path):
    graph = world(tmp_path,
                  factors={"rot": {"kind": "trait", "name": "edelrot"},
                           "zoet": {"kind": "wine", "name": "zoete wijn"},
                           "druiven": {"kind": "fruit", "name": "rijpe druiven", "plural": True},
                           "niets": {"kind": "wine", "name": "bittere wijn", "in_scope": False,
                                     "reason": "Niets wordt bitter."}},
                  edges=[{"id": "wl-cause-rot", "type": "Causation",
                          "roles": {"cause": "rot", "effect": ["zoet", "druiven"]}, "explanation": "Rot."}])
    words = Words(graph)
    assert words.why_effect("zoet") == "Zoete wijn is een gevolg van edelrot."
    assert words.why_effect("druiven") == "Rijpe druiven zijn een gevolg van edelrot."
    assert words.why_effect("niets") == "Niets wordt bitter."


def test_why_effect_names_the_place_of_a_local_fact(tmp_path):
    graph = world(tmp_path, factors={"rot": {"kind": "trait", "name": "edelrot"},
                                     "zoet": {"kind": "wine", "name": "zoete wijn"}},
                  edges=[edge("wl-cause-rot", "Causation",
                              {"cause": "rot", "effect": "zoet", "context": "kalkberg"})])
    assert Words(graph).why_effect("zoet") == "In de Kalkberg is zoete wijn een gevolg van edelrot."
