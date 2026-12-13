import functools
import json
import pathlib
import re
import shutil
import tempfile

from generator import Generator
from generator.dutch import cap
from generator.kinds.templates import TEMPLATES
from generator.output import N_DISTRACTORS, Distractor, Question, read_previous, write
from graph.edges import AreaStyle, Causation, HasAroma, LabelTerm, ZoneMember
from graph.nodes import Aroma, Factor, Grape, Level, Place, PlaceKind, Style
from graph.graph import Graph

FACTS = pathlib.Path(__file__).parent.parent / "facts"


@functools.cache
def generator() -> Generator:
    """The generator over the real facts, made once: generating every country takes seconds."""
    return Generator(Graph.load(FACTS))


@functools.cache
def _questions():
    return generator().all()


def questions() -> dict[str, list[Question]]:
    return _questions()   # frozen models: a test can't change what the next one sees


def small_facts(folder: pathlib.Path) -> pathlib.Path:
    """The shared facts plus Austria and Germany: generates in a fraction of a second, for tests that regenerate."""
    folder.mkdir(parents=True, exist_ok=True)
    for path in FACTS.glob("_*.yaml"):
        shutil.copy(path, folder)
    for country in ("austria", "germany"):   # wrong grapes must come from another country
        shutil.copytree(FACTS / country, folder / country)
    return folder


@functools.cache
def small() -> Generator:
    return Generator(Graph.load(small_facts(pathlib.Path(tempfile.mkdtemp()) / "facts")))


def by_id(files) -> dict[str, dict]:
    """Questions by ID, as the dicts written to questions/*.jsonl."""
    return {q.id: q.model_dump() for qs in files.values() for q in qs}


def previous_of(q: dict, **changes) -> dict[str, Question]:
    """A committed question as the generator reads it back, with changes (old picks)."""
    return {q["id"]: Question.model_validate({**q, **changes})}


def old_distractors(*texts) -> list[Distractor]:
    return [Distractor(text=t, explanation="x") for t in texts]


def test_questions_are_well_formed():
    files = questions()
    assert "austria" in files
    for q in by_id(files).values():
        assert tuple(q) == tuple(Question.model_fields)
        options = [q["answer"], *(d["text"] for d in q["distractors"])]
        assert len(q["distractors"]) == N_DISTRACTORS and len(set(options)) == len(options), q["id"]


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


def test_no_distractor_is_also_right():
    qs = by_id(questions())
    # zweigelt and blaufränkisch are grown in Burgenland, so they are no distractor for the Neusiedlersee in it
    assert not {"Zweigelt", "Blaufränkisch"} & {d["text"] for d in qs["grape-set:at-typical-neusiedlersee"]["distractors"]}


def test_out_of_scope_places_get_no_questions():
    ids = by_id(questions())
    assert not [i for i in ids if "weinviertel" in i or "carnuntum" in i or i.endswith(":wien")]


def test_written_files_are_sorted_jsonl(tmp_path):
    write(questions(), tmp_path)
    lines = (tmp_path / "austria.jsonl").read_text(encoding="utf-8").splitlines()
    ids = [json.loads(line)["id"] for line in lines]
    assert ids == sorted(ids)
    index = json.loads((tmp_path / "index.json").read_text(encoding="utf-8"))
    assert set(index["austria"]) == set(ids)


def split(text):
    return frozenset(text.replace(" en ", ", ").lower().split(", "))


SET_KINDS = {t.kind for t in TEMPLATES if t.form == "set"} | {"contains-all"}


def test_set_distractors_keep_one_true_member():
    q = by_id(questions())["grape-set-all:at-grapes-steiermark"]
    answer = split(q["answer"])
    assert answer <= {"welschriesling", "sauvignon blanc", "muscat", "chardonnay"}
    kept = [split(d["text"]) & answer for d in q["distractors"]]
    assert all(len(k) == 1 for k in kept) and kept[0] != kept[1]


def test_counting_set_members_never_gives_the_answer_away():
    """A one-swap set leaks: the answer is exactly the members seen in two options. Every option must score the same
    when each member counts how many options hold it."""
    qs = [q for q in by_id(questions()).values() if q["kind"] in SET_KINDS]
    assert {q["kind"] for q in qs} >= {"crossing-parents", "grape-set-all", "terroir-soils"}
    for q in qs:
        options = [split(q["answer"]), *(split(d["text"]) for d in q["distractors"])]
        count = {x: sum(x in o for o in options) for o in options for x in o}
        scores = [sorted(count[x] for x in o) for o in options]
        assert scores[0] == scores[1] == scores[2], (q["id"], options)


def test_soil_sets_hold_only_wrong_soils():
    graph = generator().g
    for q in (q for q in by_id(questions()).values() if q["kind"] == "terroir-soils"):
        edge = graph.edges[q["id"].split(":", 1)[1]]
        true = {graph.nodes[k].name.lower() for k in edge.roles["factor"]}
        assert all(not split(d["text"]) & true for d in q["distractors"]), q["id"]


def test_pair_rows_are_wrong_facts():
    qs = by_id(questions())
    q = qs["pair-soil:at-soil-kremstal"]
    assert q["answer"] == "Kremstal – löss"
    for d in q["distractors"]:
        area, soil = d["text"].split(" – ")
        assert area != "Kremstal" and soil != "löss"
        assert (area, soil) not in {("Niederösterreich", "löss"), ("Kamptal", "löss"), ("Wachau", "graniet")}


def test_styles_count_with_their_parts():
    q = by_id(questions())["grape-style:at-style-welschriesling"]
    # welschriesling makes dry and noble sweet white: white, dry, sweet white are never wrong options
    assert not {d["text"] for d in q["distractors"]} & {"Wit", "Droog", "Zoete witte wijn", "Droge witte wijn"}


def test_place_preposition():
    q = by_id(questions())["cause-effect:at-cause-neusiedlersee-1"]
    assert q["question"].startswith("Wat is bij de Neusiedlersee")


def test_reverse_questions_only_when_the_place_is_unique(tmp_path):
    graph = generator().g
    qs = by_id(questions())
    for q in qs.values():   # the given grape is linked to the answer area only (or places inside/around it)
        if q["kind"] == "grape-area":
            edge = graph.edges[q["id"].split(":", 1)[1]]
            places = {k for e in graph.edges.values() if e.in_scope and set(e.roles.get("grape", ())) & set(edge.roles["grape"])
                      for k in e.node_keys if isinstance(graph.nodes[k], Place)}
            area = edge.roles["area"][0]
            assert all(p == area or area in graph.ancestors(p) or p in graph.ancestors(area) for p in places), q["id"]
    extra = """grapes:
  test-grape: {style: red}
edges:
  - {id: at-test-unique, type: GrapeSet, roles: {area: kremstal, grape: test-grape}, explanation: "Test."}
"""
    assert make(tmp_path, extra)["grape-area:at-test-unique"]["answer"] == "Kremstal"


def test_downstream_effects_and_upstream_causes_are_no_distractors():
    graph = generator().g
    causation = [e for e in graph.edges.values() if isinstance(e, Causation)]
    def reach(start, src, dst):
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
    assert "Edelrot" not in {d["text"] for d in qs["cause-effect:at-cause-neusiedlersee-1"]["distractors"]}


def test_several_values_of_one_kind_are_asked_with_not():
    graph = generator().g
    qs = by_id(questions())
    single = {t.kind: t.factor_kind for t in TEMPLATES if t.single}
    for q in qs.values():
        if q["kind"] in single:   # one right value in the fact, else no single question
            edge = graph.edges[q["id"].split(":", 1)[1]]
            assert len([k for k in edge.roles["factor"] if graph.nodes[k].kind == single[q["kind"]]]) == 1, q["id"]
    assert "terroir-soil:at-soil-burgenland" not in qs and "terroir-soil:at-soil-kremstal" in qs
    # a region's soil list is never complete (Burgenland: "lopen sterk uiteen"), so NOT and all-wrong soil sets are
    # only asked for subregions
    assert "terroir-soil-not:at-soil-burgenland" not in qs and "terroir-soils:at-soil-burgenland" not in qs
    q = qs["terroir-soil-not:at-soil-kamptal"]
    assert q["question"] == "Welke bodem hoort NIET bij het Kamptal?"
    true = {"löss", "kiezel", "rode zandsteen"}
    assert q["answer"].lower() not in true and {d["text"].lower() for d in q["distractors"]} <= true


def test_similar_factors_never_appear_next_to_each_other():
    graph = generator()
    by_name = {n.name.lower(): k for k, n in graph.g.nodes.items()}
    for q in by_id(questions()).values():
        keys = [by_name.get(t.lower().removeprefix("een ")) for t in [q["answer"], *(d["text"] for d in q["distractors"])]]
        if q["kind"].endswith("-not"):   # the true options may be similar to each other, not to the wrong answer
            keys = keys[:1] + [k for k in keys[1:] if k]
            assert not graph.truth.similar({keys[0]}) & set(keys[1:]), q["id"]
        elif keys[0]:
            assert not graph.truth.similar({keys[0]}) & set(keys[1:]), q["id"]


def test_claim_within_distractors_lie_inside():
    graph = generator().g
    qs = by_id(questions())
    assert "claim-within:at-important-suedsteiermark" not in qs   # the Steiermark has one other area: too few
    by_name = {n.name: k for k, n in graph.nodes.items()}
    for d in qs["claim-within:at-prestige-wachau"]["distractors"]:
        assert "austria" in graph.ancestors(by_name[d["text"]])


def test_only_invalid_distractors_are_replaced():
    gen = small()
    q = by_id(gen.all())["located-in:wachau"]
    keep = q["distractors"][0]["text"]
    old = previous_of(q, distractors=old_distractors(keep, "Wachau"))   # second one is invalid (the place itself)
    again = by_id(Generator(gen.g, old).all())["located-in:wachau"]
    assert again["distractors"][0]["text"] == keep and len(again["distractors"]) == N_DISTRACTORS


def make(tmp_path, extra: str):
    """small_facts() plus one extra yaml file under austria/."""
    facts = small_facts(tmp_path / "facts")
    (facts / "austria" / "extra.yaml").write_text(extra, encoding="utf-8")
    return by_id(Generator(Graph.load(facts)).all())


def test_metadata_and_distractor_explanations():
    qs = by_id(questions())
    q = qs["terroir-soil-not:at-soil-wachau"]
    assert q["exam_term"] == "2c.3" and q["topic"] == "Oostenrijk – Niederösterreich"
    assert all(d["explanation"] for d in q["distractors"])
    assert qs["largest:austria"]["date_sensitive"] is True
    assert qs["statement:wachau"]["taxonomy"] == "inzicht"


def test_synonyms_and_spelling_variants_are_never_distractors(tmp_path):
    # a grape whose local name equals another option, and a spelling variant of the answer
    qs = make(tmp_path, "grapes:\n  gruener-veltlinner: {name: grüner veltlinner, style: white}\n")
    texts = {d["text"] for d in qs["grape-set:at-typical-wachau"]["distractors"]}
    assert "Grüner veltlinner" not in texts


def test_hand_picked_distractors_and_misconceptions_go_first(tmp_path):
    extra = """edges:
  - {id: at-test-flagship, type: Flagship, roles: {area: burgenland, grape: blaufraenkisch}, distractors: [merlot],
     explanation: "Test."}
  - {id: at-test-cause, type: Causation, roles: {cause: shallow-lake, effect: noble-rot, context: neusiedlersee},
     misconceptions: ["Door de zure grond.", "Door de droge wind."], explanation: "Test."}
"""
    qs = make(tmp_path, extra)
    assert "Merlot" in {d["text"] for d in qs["flagship:at-test-flagship"]["distractors"]}
    # only misconceptions, without their period (the answer has none either)
    assert {d["text"] for d in qs["cause:at-test-cause"]["distractors"]} == {"Door de zure grond", "Door de droge wind"}


def test_definition_never_names_the_term():
    qs = by_id(questions())
    for q in (q for q in qs.values() if q["kind"] == "definition"):
        term = q["question"].split("'")[1].lower()
        assert all(term not in o.lower() for o in [q["answer"], *(d["text"] for d in q["distractors"])]), q["id"]


def test_chain_and_order_distractors():
    qs = by_id(questions())
    chain = qs["chain:at-cause-neusiedlersee-1+at-cause-neusiedlersee-2"]
    assert chain["answer"] == "Ondiep meer dichtbij → herfstmist → edelrot"
    assert "Herfstmist → ondiep meer dichtbij → edelrot" in {d["text"] for d in chain["distractors"]}
    order = qs["order:at-wachau-categories"]
    assert order["answer"] == "Steinfeder, Federspiel, Smaragd"
    assert all(sorted(d["text"].split(", ")) == sorted(order["answer"].split(", ")) for d in order["distractors"])


def options(q):
    return [q["answer"], *(d["text"] for d in q["distractors"])]


def test_country_wide_grape_is_never_wrong_for_an_area():
    # zweigelt is the most planted red grape of all Austria: no wrong row may pair it with an Austrian area
    graph = generator().g
    austrian = {cap(n.name) for k, n in graph.nodes.items() if isinstance(n, Place) and "austria" in [k, *graph.ancestors(k)]}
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


def test_pair_rows_never_nest_areas():
    gen = generator()
    by_name = {n.name.lower(): k for k, n in gen.g.nodes.items() if isinstance(n, Place)}
    for q in by_id(questions()).values():
        if q["kind"].startswith("pair-"):
            areas = [by_name[t.split(" – ")[0].lower()] for t in options(q)]
            assert not any(gen.truth.related(a, b) for a in areas for b in areas if a != b), q["id"]


def test_multi_cause_options_have_equal_size():
    gen = generator()
    names = sorted((n.name for n in gen.g.nodes.values() if isinstance(n, Factor)), key=len, reverse=True)
    def count(text):   # how many cause names an option holds (longest names first, so "dag en nacht" stays one)
        text, n = text.lower(), 0
        for name in names:
            if name.lower() in text:
                text, n = text.replace(name.lower(), ""), n + 1
        return n
    for q in by_id(questions()).values():
        if q["kind"] == "cause" and count(q["answer"]) > 1:
            assert len({count(o) for o in options(q)}) == 1, q["id"]


def test_structure_rules():
    qs = by_id(questions())
    assert not [i for i in qs if i.startswith("order-size:")]          # only the largest, never a size ranking
    assert "contains:steiermark" not in qs                               # Südsteiermark gives itself away
    gen = generator()
    lat = {n.name: n.lat for n in gen.g.nodes.values() if isinstance(n, Place)}
    for q in qs.values():
        if q["kind"] in ("noordelijkst", "zuidelijkst"):
            assert all(abs(lat[q["answer"]] - lat[d["text"]]) >= 0.3 for d in q["distractors"]), q["id"]


def test_direction_is_the_main_difference():
    import math
    gen = generator()
    place = {n.name: n for n in gen.g.nodes.values() if isinstance(n, Place)}
    for q in by_id(questions()).values():
        if q["kind"] in ("noordelijkst", "zuidelijkst"):
            a = place[q["answer"]]
            for d in q["distractors"]:
                b = place[d["text"]]
                assert abs(a.lon - b.lon) * math.cos(math.radians(a.lat)) <= abs(a.lat - b.lat), q["id"]


def test_wrong_soils_come_from_far_away():
    # a soil from next door (gneis/graniet of the Wachau for the Kamptal) may grow there too: never "wrong"
    gen = generator()
    by_name = {n.name.lower(): k for k, n in gen.g.nodes.items()}
    for q in by_id(questions()).values():
        if q["kind"] == "pair-soil":
            for d in q["distractors"]:
                area, soil = (by_name[x.lower()] for x in d["text"].split(" – "))
                assert gen.truth.outliers([area], [soil], None), (q["id"], d["text"])


def test_region_folder_writes_nested_questions_file(tmp_path):
    q = Question(id="x", version="0", kind="k", exam_term="4.3", taxonomy="kennis", topic="t", question="?",
                 answer="a", distractors=old_distractors("b", "c"), explanation="e", date_sensitive=False, nodes=[])
    write({"france/bordeaux": [q]}, tmp_path)
    assert read_previous(tmp_path) == {"x": q}
    write({"austria": [q]}, tmp_path)                           # stale nested file is removed
    assert not (tmp_path / "france" / "bordeaux.jsonl").exists()


def test_wrong_grapes_and_climates_are_placed_far_away_in_another_country():
    gen = generator()
    by_name = {n.name.lower(): k for k, n in gen.g.nodes.items()}
    for q in by_id(questions()).values():
        if q["kind"] in ("grape-set", "terroir-climate"):
            area = next(n for n in q["nodes"] if isinstance(gen.g.nodes.get(n), Place))
            for d in q["distractors"]:
                assert gen.truth.far((area,), by_name[d["text"].lower()]), (q["id"], d["text"])


def test_chain_options_only_swap_the_order():
    for q in by_id(questions()).values():
        if q["kind"] == "chain":
            steps = sorted(q["answer"].lower().split(" → "))
            assert all(sorted(d["text"].lower().split(" → ")) == steps for d in q["distractors"]), q["id"]


def places_by_name(gen):
    return {n.name.lower(): k for k, n in gen.g.nodes.items() if isinstance(n, Place)}


def test_located_in_never_offers_an_overlapping_region():
    # Zuidwest-Frankrijk spreads around Bordeaux; the Graves shares the left bank with the Médoc
    gen, qs = generator(), by_id(questions())
    place = places_by_name(gen)
    for q in qs.values():
        if q["kind"] == "located-in":
            parent = place[q["answer"].lower()]
            assert not any(gen.truth.overlaps(parent, place[d["text"].lower()]) for d in q["distractors"]), q["id"]
    assert "Zuidwest-Frankrijk" not in {d["text"] for d in qs["located-in:medoc"]["distractors"]}


def test_names_never_give_the_answer_away():
    gen, qs = generator(), by_id(questions())
    place = places_by_name(gen)
    for q in qs.values():
        if q["kind"] == "located-in":
            assert not gen.words.named(q["nodes"][0], place[q["answer"].lower()]), q["id"]
        elif q["kind"] in ("contains", "contains-all"):
            assert not any(gen.words.named(place[x], q["nodes"][0]) for x in split(q["answer"])), q["id"]
        elif q["kind"].startswith("pair-"):
            area, value = q["answer"].lower().split(" – ")
            assert not re.search(rf"\b{re.escape(value)}\b", area), q["id"]
    for gone in ("located-in:nuits-saint-georges", "located-in:macon-villages", "located-in:languedoc",
                 "contains:alsace", "contains-all:languedoc-roussillon", "pair-grape:fr-grapes-muscat-de-rivesaltes"):
        assert gone not in qs


def test_contains_never_offers_the_area_or_a_place_spanning_it():
    # Côtes du Rhône lies in the Rhône without a closer location: it may cover the Noordelijke Rhône too
    gen, qs = generator(), by_id(questions())
    place = places_by_name(gen)
    for q in qs.values():
        if q["kind"] not in ("contains", "contains-all"):
            continue
        p = q["nodes"][0]
        line = [p, *gen.g.ancestors(p)]
        part = {a: gen.g.place(c).kind for c, a in zip(line, line[1:]) if gen.g.place(a).kind is not PlaceKind.COUNTRY}
        inside = {d.key for d in gen.g.descendants(p)}
        for d in q["distractors"]:
            for x in (place[t] for t in split(d["text"])):
                node = gen.g.place(x)
                assert x not in line, (q["id"], x)
                assert x in inside or node.located_in not in part or node.kind is part[node.located_in], (q["id"], x)
    assert "Côtes du Rhône" not in {d["text"] for d in qs["contains:northern-rhone"]["distractors"]}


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
        colors = {gen.g.style(s).color for e in gen.g.edges.values() if isinstance(e, AreaStyle) and e.in_scope
                  and any(gen.truth.related(a, x) for a in e.roles["area"] for x in areas) for s in e.roles["style"]} - {None}
        wrong = {gen.g.style(style[x]).color for d in q["distractors"] for x in split(d["text"])} - colors - {None}
        assert not wrong or len(colors) == 1, q["id"]
    assert "area-styles:fr-style-sancerre" not in qs


def test_below_offers_one_level_above_and_one_further_below():
    gen, qs = generator(), by_id(questions())
    for q in qs.values():
        if q["kind"] == "below":
            level = gen.g.nodes[q["id"].split(":", 1)[1]]
            rank = {cap(n.name): n.rank for n in gen.g.nodes.values()
                    if isinstance(n, Level) and n.classification == level.classification}
            answer = rank[q["answer"]]
            ranks = sorted(rank[d["text"]] for d in q["distractors"])
            assert ranks[0] < answer and ranks[1] >= level.rank, q["id"]


def test_highest_explains_that_the_others_rank_lower():
    for q in by_id(questions()).values():
        if q["kind"] == "highest":
            assert all("lagere trap" in d["explanation"] for d in q["distractors"]), q["id"]


def test_direction_compares_places_of_one_kind():
    gen, qs = generator(), by_id(questions())
    place = places_by_name(gen)
    for q in qs.values():
        if q["kind"] in ("noordelijkst", "zuidelijkst"):
            assert len({gen.g.place(place[o.lower()]).kind for o in options(q)}) == 1, q["id"]
    assert "noordelijkst:rhone" not in qs


def test_other_causes_and_effects_of_one_story_are_never_wrong():
    # Médoc: kiezel -> cabernet -> bewaarpotentieel; edelrot -> zoete wijn here and -> ingedroogde bessen elsewhere
    gen, qs = generator(), by_id(questions())
    causation = [e for e in gen.g.edges.values() if isinstance(e, Causation) and e.in_scope]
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


def test_chains_never_put_two_effects_of_one_cause_side_by_side():
    gen, qs = generator(), by_id(questions())
    causation = [e for e in gen.g.edges.values() if isinstance(e, Causation)]
    for q in qs.values():
        if q["kind"] == "chain":
            steps = set(q["nodes"][2:5])
            assert all(len(steps & set(e.roles[r])) < 2 for e in causation for r in ("cause", "effect")), q["id"]


def test_wrong_soils_need_a_small_area_and_a_far_soil():
    # Médoc – kalkmergel and "Graves: onder meer op klei" are not clearly wrong: the Médoc and the Graves are districts
    gen, qs = generator(), by_id(questions())
    place = places_by_name(gen)
    soils = {n.name.lower(): k for k, n in gen.g.nodes.items() if isinstance(n, Factor) and n.kind == "soil"}
    for q in qs.values():
        for d in q["distractors"]:
            if q["kind"] == "statement" and " groeien de druiven onder meer op " in d["text"]:
                area, tail = q["nodes"][0], d["text"].lower().rstrip(".")
                soil = next(k for n, k in soils.items() if tail.endswith(" " + n))
            elif q["kind"] == "pair-soil":
                left, right = d["text"].lower().split(" – ")
                area, soil = place[left], soils[right]
            else:
                continue
            assert not gen.truth.big(area) and gen.truth.outliers([area], [soil], None), (q["id"], d["text"])


def test_definitions_never_offer_a_term_of_the_same_sweetness():
    # demi-sec, halbtrocken and feinherb all mean off-dry
    gen, qs = generator(), by_id(questions())
    sweet: dict[str, set] = {}
    for e in gen.g.edges.values():
        if isinstance(e, LabelTerm):
            for t in e.roles["term"]:
                sweet.setdefault(t, set()).update(gen.g.style(s).sweetness for s in e.roles.get("style", ()))
    by_definition = {cap(n.definition): k for k, n in gen.g.nodes.items() if getattr(n, "definition", None)}
    for q in qs.values():
        if q["kind"] == "definition":
            term = q["id"].split(":", 1)[1]
            for d in q["distractors"]:
                same = sweet.get(by_definition[d["text"]], set()) & sweet.get(term, set()) - {None}
                assert not same, (q["id"], d["text"])


def test_zone_sets_ask_the_zone_and_closed_sets_also_not_and_all():
    qs = by_id(questions())
    zone = qs["zone:cl-zones:casablanca"]
    assert zone["answer"] == "Costa" and {d["text"] for d in zone["distractors"]} == {"Andes", "Entre Cordilleras"}
    assert not any(i.startswith(("zone-not:costa", "zone-all:costa")) for i in qs)   # the Chile set is open
    left, right = {"Hermitage", "Crozes-Hermitage"}, {"Côte-Rôtie", "Condrieu"}
    q = qs["zone-member:rhone-right-bank"]
    assert q["answer"] in right and {d["text"] for d in q["distractors"]} <= left
    assert "zone-not:rhone-left-bank" not in qs   # two zones: the same question as zone-member:rhone-right-bank
    assert qs["zone-all:rhone-left-bank"]["answer"] == "Crozes-Hermitage en Hermitage"
    # the member's own sentence, so plurals read right; no all-of over the countries of the world
    said = {e.explanation for e in generator().g.edges.values() if isinstance(e, ZoneMember)}
    assert "De Verenigde Staten liggen op het noordelijk halfrond." in said
    assert all(d["explanation"] in said for d in qs["zone-member:southern-hemisphere"]["distractors"])
    assert "zone-all:northern-hemisphere" not in qs
    assert not any("De Verenigde Staten ligt" in json.dumps(q, ensure_ascii=False) for q in qs.values())


def test_classification_questions():
    qs = by_id(questions())
    latour = qs["level:fr-level-1855-premiers:chateau-latour"]
    assert latour["answer"] == "Premier Grand Cru Classé"
    assert {d["text"] for d in latour["distractors"]} == {"Grand Cru Classé", "Cru Bourgeois"}   # not "gemeente"
    assert "level:fr-level-saint-emilion-top:chateau-cheval-blanc" not in qs   # left the classification: out of scope
    premiers = {"Château Lafite Rothschild", "Château Latour", "Château Margaux", "Château Haut-Brion",
                "Château Mouton Rothschild"}   # Mouton has its own edge: the closed level takes both together
    q = qs["level-not:fr-bx-premier-grand-cru-classe:producer"]   # fixed suffix per type: stable when places join
    assert q["answer"] not in premiers and {d["text"] for d in q["distractors"]} <= premiers
    # Cheval Blanc held Saint-Émilion Premier Grand Cru Classé (out of scope): never a "not" or a wrong option here
    assert not any("Cheval Blanc" in json.dumps(q, ensure_ascii=False) for i, q in qs.items()
                   if i.startswith(("level-not:fr-bx-premier-grand-cru-classe", "level-all:fr-bx-premier-grand-cru-classe")))
    assert qs["level-member:fr-rhone-cru"]["question"].startswith("Welk gebied heeft de klasse Cru van de Rhône")
    assert "level-member:fr-bx-premier-grand-cru-classe" not in qs   # Yquem is the only other château: too few wrong options
    assert "level-not:it-docg" not in qs   # open level: no NOT question


def test_shared_terroir_fact_lands_in_its_topic_file(tmp_path):
    assert generator().g.files["cause-terraces-erosion"] == "_terroir.yaml"
    write(questions(), tmp_path)
    lines = (tmp_path / "general" / "terroir.jsonl").read_text(encoding="utf-8").splitlines()
    assert "cause-general:cause-terraces-erosion" in {json.loads(line)["id"] for line in lines}
    assert not (tmp_path / "general.jsonl").exists()


def test_general_causes_are_asked_without_a_place():
    general = by_id({"general/terroir": questions()["general/terroir"]})
    assert general["cause-effect-general:cause-terraces-erosion"]["answer"] == "Minder erosie"
    assert general["cause-general:cause-terraces-erosion"]["answer"] == "Terrassen"


def test_measure_values_never_overlap_and_extremes_are_computed(tmp_path):
    qs = by_id(questions())
    # too few other subjects of the quantity: no question (no made-up shifted values)
    assert "measure:wm-temp-white-fermentation" not in qs and "measure:sf-pressure-traditional-method" not in qs
    assert "measure-highest:temperature" not in qs
    extra = """concepts:
  test-cold: {kind: winemaking, name: proef koud}
  test-cool: {kind: winemaking, name: proef koel}
edges:
  - {id: at-test-cold, type: Measure, roles: {subject: test-cold}, quantity: temperature, low: -4, high: 0, unit: "°C", explanation: "Test."}
  - {id: at-test-cool, type: Measure, roles: {subject: test-cool}, quantity: temperature, low: 2.5, unit: "°C", explanation: "Test."}
"""
    made = make(tmp_path, extra)
    assert made["measure:at-test-cool"]["answer"] == "2,5 °C"
    white = made["measure:wm-temp-white-fermentation"]
    assert white["question"] == "Welke temperatuur hoort bij de alcoholische gisting van witte wijn?"
    assert white["answer"] == "16–22 °C" and {d["text"] for d in white["distractors"]} == {"2,5 °C", "26–32 °C"}
    highest, lowest = made["measure-highest:temperature"], made["measure-lowest:temperature"]
    assert highest["answer"] == "De alcoholische gisting van rode wijn" and lowest["answer"] == "Proef koud"
    assert lowest["question"] == "Waarbij is de temperatuur het laagst?"


def test_general_causes_take_wrong_options_from_their_own_topic():
    graph, files = generator().g, questions()
    for name in ("general/viticulture", "general/winemaking"):
        effects = {cap(graph.nodes[k].name) for e in graph.edges.values() if isinstance(e, Causation)
                   and graph.country(e.id) == name and "context" not in e.roles for k in e.roles["effect"]}
        asked = [q for q in files[name] if q.kind == "cause-effect-general" and not q.question.startswith("Welk aroma")]
        assert asked and all(d.text in effects for q in asked for d in q.distractors), name
    # aroma effects: wrong options are aromas (of other general causes), never "zachter zuur" next to vanille
    aromas = {cap(n.name) for n in graph.nodes.values() if isinstance(n, Aroma)}
    oak = by_id(files)["cause-effect-general:wm-cause-new-oak"]
    assert oak["question"] == "Welk aroma krijgt een wijn door de rijping op nieuw eikenhout?"
    assert {d["text"] for d in oak["distractors"]} <= aromas


def test_definitions_take_the_exam_term_of_their_topic():
    qs = by_id(questions())
    assert qs["definition:downy-mildew"]["exam_term"] == "2b.3"   # from its fact (vt-cause-humid-diseases)
    assert qs["definition:winter-pruning"]["exam_term"] == "2a.3"  # no fact: the topic's first term
    assert qs["definition:cuve-close"]["exam_term"] == "3b.3" and qs["definition:aop"]["exam_term"] == "5a.3"


def test_months_per_hemisphere_only():
    qs = by_id(questions())
    south = qs["measure:vt-harvest-south"]
    assert south["question"] == "Wanneer valt de oogst op het zuidelijk halfrond?" and south["answer"] == "Februari–april"
    assert "September–oktober" in {d["text"] for d in south["distractors"]}
    assert qs["measure:vt-harvest-north"]["answer"] == "September–oktober"
    assert "measure:vt-harvest-south:chile" not in qs   # per country: the same question again
    assert "measure-highest:month" not in qs   # "the highest month" means nothing


def test_sequence_order_remedies_and_groups():
    qs = by_id(questions())
    assert qs["order:growth-cycle"]["answer"] == "Uitbotten, bloei, vruchtzetting, véraison, oogst"
    remedy = qs["remedy:vt-remedy-oidium"]
    assert remedy["question"] == "Wat helpt tegen oïdium?" and remedy["answer"] == "Spuiten met zwavel"
    oxidation = qs["remedy:wm-remedy-oxidation"]
    assert oxidation["answer"] in {"Toevoegen van sulfiet (SO₂)", "Afdekken met inert gas (zoals stikstof)"}
    vineyard = {cap(n.name) for n in generator().g.nodes.values() if getattr(n, "kind", None) == "viticulture"}
    assert not {d["text"] for d in oxidation["distractors"]} & vineyard   # a cellar problem: cellar options only
    mandatory = {"Alcoholpercentage", "Allergenen (zoals sulfieten)", "Botteleerder", "Nominale inhoud", "Herkomst"}
    q = qs["group:label-mandatory"]
    assert q["answer"] in mandatory and not {d["text"] for d in q["distractors"]} & mandatory
    q = qs["group-not:label-mandatory"]
    assert q["answer"] not in mandatory and {d["text"] for d in q["distractors"]} <= mandatory
    assert qs["group:pests"]["answer"] == "Phylloxera" and qs["group:pests"]["explanation"] == "Bij de plagen hoort phylloxera."
    assert "group-not:pests" not in qs and "group:fungal-diseases" not in qs   # open; one pest: too few wrong options


def test_aromas_take_wrong_options_from_other_groups_of_the_same_colour():
    graph, qs = generator().g, by_id(questions())
    q = qs["aroma:aroma-sauvignon-blanc"]
    assert q["question"] == "Welk aroma hoort typisch bij sauvignon blanc?" and q["answer"] in {"Kruisbes", "Gras"}
    assert qs["aroma:nz-aroma-marlborough"]["question"] == "Welk aroma hoort typisch bij sauvignon blanc in Marlborough?"
    by_name = {cap(n.name): n for n in graph.nodes.values() if isinstance(n, Aroma) and n.depth == 3}
    for q in (q for q in qs.values() if q["kind"] == "aroma"):
        edge = graph.edges[q["nodes"][0]]
        subject = graph.nodes[edge.roles["subject"][0]]
        mine = {a for e in graph.edges.values() if isinstance(e, HasAroma) and subject.key in e.roles["subject"]
                for a in e.roles["aroma"]}
        for d in q["distractors"]:
            wrong = by_name[d["text"]]
            assert wrong.key not in mine and wrong.parent not in {graph.nodes[a].parent for a in mine}, q["id"]
            owners = [graph.nodes[e.roles["subject"][0]] for e in graph.edges.values()
                      if isinstance(e, HasAroma) and wrong.key in e.roles["aroma"]]
            # same colour, or "which one is a white-wine aroma" gives it away (every subject here has enough)
            assert any(o.style == subject.style for o in owners), q["id"]
    assert qs["cause-effect-general:fr-aroma-maceration-carbonique"]["question"] == \
        "Welk aroma krijgt een wijn door macération carbonique?"
    assert qs["cause-general:fr-aroma-maceration-carbonique"]["question"] == \
        "Waardoor krijgt een wijn tonen van banaan en kersensnoep?"


def test_profile_most_only_with_a_clear_gap():
    graph, qs = generator().g, by_id(questions())
    q = qs["profile-most:tannin"]
    assert q["question"] == "Welke druif geeft doorgaans de meeste tannine?" and q["answer"] in {"Nebbiolo", "Tannat"}
    score = {cap(n.name): n.profile.get("tannin") for n in graph.nodes.values() if isinstance(n, Grape) and n.profile}
    assert all(score[d["text"]] <= 9 - 3 for d in q["distractors"])
    assert "Cabernet sauvignon" not in {d["text"] for d in q["distractors"]}   # 8: too close to call
