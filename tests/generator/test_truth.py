"""The fairness rules of generator/truth.py on a small hand-made graph: two countries, a region with a subregion,
places far apart and close together."""
import pytest
import yaml

from generator.dutch import cap
from generator.truth import Truth
from graph.edges import AreaStyle, Causation
from graph.graph import Graph
from graph.nodes import Place, Style
from tests.conftest import by_id, edge, generator, options, questions, split, wrong

FACTS = {
    "styles": {"white": {"color": "white"}, "dry": {"sweetness": "dry"},
               "white-dry": {"color": "white", "sweetness": "dry", "components": ["white", "dry"]}},
    "places": {
        "land": {"kind": "country", "lat": 48.0, "lon": 15.0},
        "region": {"kind": "region", "located_in": "land", "lat": 48.4, "lon": 15.5},
        "sub": {"kind": "subregion", "located_in": "region", "lat": 48.4, "lon": 15.4},
        "next-door": {"kind": "subregion", "located_in": "region", "lat": 48.45, "lon": 15.6},   # ~15 km from sub
        "far-same-land": {"kind": "region", "located_in": "land", "lat": 46.6, "lon": 15.4},   # ~200 km, same country
        "abroad": {"kind": "country", "lat": 40.0, "lon": -4.0},
        "abroad-region": {"kind": "region", "located_in": "abroad", "lat": 40.0, "lon": -4.0},   # ~1700 km
        "zone": {"kind": "zone"},
    },
    "grapes": {"local": {"style": "white"}, "neighbour": {"style": "white"}, "southern": {"style": "white"},
               "foreign": {"style": "white"}, "national": {"style": "white"}},
    "factors": {"slate": {"kind": "soil"}, "granite": {"kind": "soil"}, "fog": {"kind": "climate"},
                "lake": {"kind": "location"}, "rot": {"kind": "trait"}, "sweet-wine": {"kind": "trait"},
                "hot": {"kind": "climate"}, "hotter": {"kind": "climate", "relative": True}},
    "edges": [
        edge("e-local", "GrapeSet", {"area": "sub", "grape": "local"}),
        edge("e-neighbour", "GrapeSet", {"area": "next-door", "grape": "neighbour"}),
        edge("e-southern", "GrapeSet", {"area": "far-same-land", "grape": "southern"}),
        edge("e-foreign", "GrapeSet", {"area": "abroad-region", "grape": "foreign"}),
        edge("e-national", "GrapeSet", {"area": "land", "grape": "national"}),
        edge("e-slate", "Terroir", {"area": "sub", "factor": "slate"}),
        edge("e-granite", "Terroir", {"area": "abroad-region", "factor": "granite"}),
        edge("e-hot", "Terroir", {"area": "abroad-region", "factor": ["hot", "hotter"]}),
        edge("c1", "Causation", {"cause": "lake", "effect": "fog", "context": "sub"}),
        edge("c2", "Causation", {"cause": "fog", "effect": "rot", "context": "sub"}),
        edge("c3", "Causation", {"cause": "rot", "effect": "sweet-wine"}),
        edge("z", "ZoneMember", {"zone": "zone", "area": ["sub", "far-same-land"]}),
    ],
}


@pytest.fixture(scope="module")
def truth(tmp_path_factory):
    folder = tmp_path_factory.mktemp("facts")
    (folder / "facts.yaml").write_text(yaml.safe_dump(FACTS, allow_unicode=True), encoding="utf-8")
    return Truth(Graph.load(folder))


def test_related_is_inside_or_a_region_around_below_country(truth):
    assert truth.related("sub", "sub") and truth.related("sub", "region")   # a place inside the given one
    assert truth.related("region", "sub")                                    # the region around it
    assert not truth.related("land", "sub")                                  # the country is too broad
    assert not truth.related("next-door", "sub") and not truth.related("local", "sub")


def test_outliers_are_placed_far_away(truth):
    assert truth.outliers(["sub"], ["granite", "slate"], None) == ["granite"]
    assert truth.outliers(["sub"], ["neighbour"], None) == []    # 15 km: may well grow here too
    assert truth.outliers(["sub"], ["fog"], None) == []          # placed nowhere else: unstated, not false


def test_far_needs_distance_and_another_country(truth):
    assert truth.far(("sub",), "foreign")
    assert not truth.far(("sub",), "southern")    # 200 km away, but in the same country
    assert {"neighbour", "southern"} <= truth.not_wrong_here(["sub"], ["neighbour", "southern", "foreign"])
    assert "foreign" not in truth.not_wrong_here(["sub"], ["foreign"])
    # a relative climate only means something next to its own place, however far away that is
    assert truth.not_wrong_here(["sub"], ["hot", "hotter"]) == {"hotter"}


def test_country_grapes_are_right_everywhere_in_the_country(truth):
    assert truth.country_grapes(["sub"]) == {"national"}
    assert truth.country_grapes(["abroad-region"]) == set()


def test_styles_count_with_their_parts(truth):
    assert truth.parts("white-dry") == {"white-dry", "white", "dry"}
    assert truth.nested("white", "white-dry") and not truth.nested("white", "dry")


def test_cause_chain_and_story_of_the_place_are_right(truth):
    edge = truth.g.edges["c1"]
    right = truth.also_correct(edge, "effect", {"cause": ("lake",), "context": ("sub",)})
    assert {"fog", "rot", "sweet-wine"} <= right   # downstream effects count as effects of the lake


def test_zone_mates_overlap(truth):
    assert truth.overlaps("sub", "far-same-land")      # same informal zone
    assert not truth.overlaps("sub", "abroad-region")



def test_big_and_country_of(truth):
    assert truth.big("land") and truth.big("region") and not truth.big("sub")
    assert truth.absence_fair(["sub"]) and not truth.absence_fair(["sub", "region"])
    assert truth.g.country_of("sub") == "land" and truth.g.country_of("zone") is None
    assert truth.g.km("sub", "sub") == 0 and truth.g.km("sub", "local") is None


# The rules on the generated questions over the real facts


def test_no_distractor_is_also_right():
    qs = by_id(questions())
    # zweigelt and blaufränkisch are grown in Burgenland, so they are no distractor for the Neusiedlersee in it
    assert not {"Zweigelt", "Blaufränkisch"} & wrong(qs["grape-set:at-typical-neusiedlersee"])


def test_grape_style_options_count_with_their_parts():
    q = by_id(questions())["grape-style:at-style-welschriesling"]
    # welschriesling makes dry and noble sweet white: white, dry, sweet white are never wrong options
    assert not wrong(q) & {"Wit", "Droog", "Zoete witte wijn", "Droge witte wijn"}


def test_downstream_effects_and_upstream_causes_are_no_distractors():
    graph = generator().g
    causation = graph.of_type(Causation)

    def reach(start: tuple[str, ...], src: str, dst: str) -> set[str]:
        out, step = set(), set(start)
        while step:
            step = {k for e in causation if set(e.roles[src]) & step for k in e.roles[dst]} - out
            out |= step
        return {graph.nodes[k].name.lower() for k in out}
    qs = by_id(questions())
    for q in qs.values():
        if q["kind"] not in ("cause-effect", "cause"):
            continue
        edge = graph.edges[q["id"].split(":", 1)[1]]
        ask, src, dst = ("effect", "cause", "effect") if q["kind"] == "cause-effect" else ("cause", "effect", "cause")
        chained = reach(edge.roles[ask], src, dst)
        assert not {d["text"].lower().removeprefix("een ") for d in q["distractors"]} & chained, q["id"]
    assert "Edelrot" not in wrong(qs["cause-effect:at-cause-neusiedlersee-1"])


def test_similar_factors_never_appear_next_to_each_other():
    gen = generator()
    by_name = {n.name.lower(): k for k, n in gen.g.nodes.items()}
    for q in by_id(questions()).values():
        answer, *others = [by_name.get(t.lower().removeprefix("een ")) for t in options(q)]
        if answer is None:   # not a node name (a set, row or statement)
            continue
        # in a NOT question the true options may be similar to each other, just not to the wrong answer
        assert not gen.truth.similar({answer}) & set(others), q["id"]


def test_country_wide_grape_is_never_wrong_for_an_area():
    # zweigelt is the most planted red grape of all Austria: no wrong row may pair it with an Austrian area
    graph = generator().g
    austrian = {cap(n.name) for k, n in graph.nodes.items()
                if isinstance(n, Place) and "austria" in [k, *graph.ancestors(k)]}
    for q in by_id(questions()).values():
        if q["kind"].startswith("pair-grape"):
            rows = [d["text"].rsplit(" – ", 1) for d in q["distractors"]]
            assert not any(area in austrian and grape == "zweigelt" for area, grape in rows), q["id"]


def test_not_answers_belong_far_away():
    gen = generator()
    by_name = {n.name.lower(): k for k, n in gen.g.nodes.items()}
    for q in by_id(questions()).values():
        if q["kind"].endswith("-not") and q["kind"] not in ("zone-not", "level-not", "group-not"):   # closed sets
            area = next(n for n in q["nodes"] if n in gen.g.nodes and isinstance(gen.g.nodes[n], Place))
            assert gen.truth.outliers([area], [by_name[q["answer"].lower()]]), q["id"]


def test_wrong_grapes_and_climates_are_placed_far_away_in_another_country():
    gen = generator()
    by_name = {n.name.lower(): k for k, n in gen.g.nodes.items()}
    for q in by_id(questions()).values():
        if q["kind"] in ("grape-set", "terroir-climate"):
            area = next(n for n in q["nodes"] if isinstance(gen.g.nodes.get(n), Place))
            for d in q["distractors"]:
                assert gen.truth.far((area,), by_name[d["text"].lower()]), (q["id"], d["text"])


def test_a_style_never_appears_next_to_its_part():
    # wit next to droge witte wijn, zoet next to edelzoet: two options that mean nearly the same
    gen, qs = generator(), by_id(questions())
    style = {n.name.lower(): k for k, n in gen.g.nodes.items() if isinstance(n, Style)}
    for q in qs.values():
        opts = [[style.get(x) for x in split(o)] for o in options(q)]
        if not all(all(o) for o in opts):
            continue
        for i, a in enumerate(opts):
            assert not any(gen.truth.nested(x, y) for b in opts[i + 1:] for x in a for y in b), q["id"]


def test_an_unstated_colour_is_never_wrong():
    # Sancerre makes red and white: its rosé is unknown, not wrong. Only an area with one stated colour excludes others
    gen, qs = generator(), by_id(questions())
    style = {n.name.lower(): k for k, n in gen.g.nodes.items() if isinstance(n, Style)}
    for q in qs.values():
        if q["kind"] not in ("area-style", "area-styles"):
            continue
        areas = gen.g.edges[q["id"].split(":", 1)[1]].roles["area"]
        colors = {gen.g.style(s).color for e in gen.g.of_type(AreaStyle) if e.in_scope
                  and any(gen.truth.related(a, x) for a in e.roles["area"] for x in areas)
                  for s in e.roles["style"]} - {None}
        wrong_colors = {gen.g.style(style[x]).color for d in q["distractors"] for x in split(d["text"])}
        wrong_colors -= colors | {None}
        assert not wrong_colors or len(colors) == 1, q["id"]
    assert "area-styles:fr-style-sancerre" not in qs


def test_other_causes_and_effects_of_one_story_are_never_wrong():
    # Médoc: kiezel -> cabernet -> bewaarpotentieel; edelrot -> zoete wijn here and -> ingedroogde bessen elsewhere
    gen, qs = generator(), by_id(questions())
    causation = [e for e in gen.g.of_type(Causation) if e.in_scope]
    name = {cap(gen.g.nodes[k].name): k for e in causation for k in e.node_keys}
    for q in qs.values():
        if q["kind"] != "cause-effect":
            continue
        edge = gen.g.edges[q["id"].split(":", 1)[1]]
        ctx = edge.roles.get("context", ())
        story = {k for e in causation if any(gen.truth.related(c, x) or gen.truth.related(x, c)
                                             for c in e.roles.get("context", ()) for x in ctx)
                 for k in (*e.roles["cause"], *e.roles["effect"])}
        story |= {k for e in causation if set(e.roles["cause"]) & set(edge.roles["cause"]) for k in e.roles["effect"]}
        assert not {name.get(d["text"]) for d in q["distractors"]} & story, q["id"]

