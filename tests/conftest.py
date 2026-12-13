"""Shared test helpers: the generator over the real facts (made once), small fact sets written to a tmp folder, and
questions by ID as the dicts written to questions/*.jsonl."""
import functools
import pathlib
import shutil
import tempfile
from typing import Any

import yaml

from generator import Generator
from generator.output import Distractor, Question
from graph.graph import Graph
from graph.nodes import Place

FACTS = pathlib.Path(__file__).parent.parent / "facts"

# A small hand-made world for the kind tests: one country with three regions (two with subregions), a far-away
# second country, styles, grapes and soils. Tests add the facts of their kind with `world(...)`.
WORLD: dict[str, Any] = {
    "styles": {
        "white": {"name": "wit", "color": "white"},
        "red": {"name": "rood", "color": "red"},
        "sweet": {"name": "zoet", "sweetness": "sweet"},
        "white-sweet": {"name": "zoete witte wijn", "color": "white", "sweetness": "sweet",
                        "components": ["white", "sweet"]},
    },
    "places": {
        "wijnland": {"name": "Wijnland", "kind": "country", "lat": 48.0, "lon": 15.0},
        "hoogland": {"name": "Hoogland", "article": "het", "kind": "region", "located_in": "wijnland",
                     "lat": 49.0, "lon": 15.0, "hectares": 3000},
        "laagland": {"name": "Laagland", "article": "het", "kind": "region", "located_in": "wijnland",
                     "lat": 47.0, "lon": 15.0, "hectares": 2000},
        "zandvlakte": {"name": "Zandvlakte", "article": "de", "kind": "region", "located_in": "wijnland",
                       "lat": 47.5, "lon": 15.2, "hectares": 500},
        "oostrand": {"name": "Oostrand", "article": "de", "kind": "region", "located_in": "wijnland",
                     "lat": 48.0, "lon": 17.0},   # 1° south of Hoogland but 1.3° east: never a compass option
        "kalkberg": {"name": "Kalkberg", "article": "de", "kind": "subregion", "located_in": "hoogland",
                     "lat": 49.1, "lon": 15.0},
        "steenrijk": {"name": "Steenrijk", "article": "het", "kind": "subregion", "located_in": "hoogland",
                      "lat": 48.9, "lon": 15.3},
        "rivierdal": {"name": "Rivierdal", "article": "het", "kind": "subregion", "located_in": "laagland",
                      "lat": 47.1, "lon": 15.0},
        "moerasgrond": {"name": "Moerasgrond", "article": "de", "kind": "subregion", "located_in": "laagland",
                        "lat": 46.9, "lon": 15.1},
        "verland": {"name": "Verland", "kind": "country", "lat": 40.0, "lon": -4.0},
        "kustgebied": {"name": "Kustgebied", "article": "het", "kind": "region", "located_in": "verland",
                       "lat": 40.0, "lon": -4.0},
        "bergstreek": {"name": "Bergstreek", "article": "de", "kind": "region", "located_in": "verland",
                       "lat": 41.0, "lon": -3.0},
    },
    "grapes": {
        "alba": {"style": "white"}, "bianca": {"style": "white"}, "nera": {"style": "red"},
        "ferra": {"style": "white"}, "gialla": {"style": "white"}, "rubra": {"style": "red"},
        "tinta": {"style": "red"},
    },
    "factors": {
        "leisteen": {"kind": "soil"}, "graniet": {"kind": "soil"}, "loess": {"name": "löss", "kind": "soil"},
        "klei": {"kind": "soil"}, "kalk": {"kind": "soil"}, "zand": {"kind": "soil"},
    },
    "edges": [
        {"id": "wl-grapes-hoogland", "type": "GrapeSet", "roles": {"area": "hoogland", "grape": ["alba", "nera"]},
         "explanation": "In het Hoogland groeien alba en nera."},
        {"id": "wl-grapes-laagland", "type": "GrapeSet", "roles": {"area": "laagland", "grape": "bianca"},
         "explanation": "In het Laagland groeit bianca."},
        {"id": "vl-grapes-kustgebied", "type": "GrapeSet", "roles": {"area": "kustgebied", "grape": ["ferra", "rubra"]},
         "explanation": "In het Kustgebied groeien ferra en rubra."},
        {"id": "vl-grapes-bergstreek", "type": "GrapeSet",
         "roles": {"area": "bergstreek", "grape": ["gialla", "tinta"]},
         "explanation": "In de Bergstreek groeien gialla en tinta."},
        {"id": "wl-soil-kalkberg", "type": "Terroir", "roles": {"area": "kalkberg", "factor": ["leisteen", "loess"]},
         "explanation": "De Kalkberg heeft leisteen en löss."},
        {"id": "wl-soil-rivierdal", "type": "Terroir", "roles": {"area": "rivierdal", "factor": "klei"},
         "explanation": "Het Rivierdal heeft klei."},
        {"id": "vl-soil-kustgebied", "type": "Terroir", "roles": {"area": "kustgebied", "factor": ["graniet", "zand"]},
         "explanation": "Het Kustgebied heeft graniet en zand."},
        {"id": "vl-soil-bergstreek", "type": "Terroir", "roles": {"area": "bergstreek", "factor": "kalk"},
         "explanation": "De Bergstreek heeft kalk."},
    ],
}


@functools.cache
def generator() -> Generator:
    """The generator over the real facts, made once: generating every country takes seconds."""
    return Generator(Graph.load(FACTS))


@functools.cache
def _questions() -> dict[str, list[Question]]:
    return generator().all()


def questions() -> dict[str, list[Question]]:
    """Every question over the real facts by questions file (frozen models: a test can't change what the next one
    sees)."""
    return _questions()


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
    """The generator over small_facts(), made once."""
    return Generator(Graph.load(small_facts(pathlib.Path(tempfile.mkdtemp()) / "facts")))


def make(tmp_path: pathlib.Path, extra: str) -> dict[str, dict]:
    """Questions by ID of small_facts() plus one extra yaml file under austria/."""
    facts = small_facts(tmp_path / "facts")
    (facts / "austria" / "extra.yaml").write_text(extra, encoding="utf-8")
    return by_id(Generator(Graph.load(facts)).all())


def write_facts(folder: pathlib.Path, files: dict[str, dict]) -> Graph:
    """Write hand-made facts (relative path -> yaml data) into folder and load them."""
    for name, data in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return Graph.load(folder)


def load_with_shared(folder: pathlib.Path, **files: dict) -> Graph:
    """Load the real shared facts plus extra yaml files given as name=data."""
    shutil.copy(FACTS / "_shared.yaml", folder / "_shared.yaml")
    return write_facts(folder, {f"{name}.yaml": data for name, data in files.items()})


def world(folder: pathlib.Path, edges: list[dict] | None = None, **sections: dict) -> Graph:
    """WORLD plus extra edges and node sections, as one facts file of the country Wijnland (wijnland/facts.yaml)."""
    data: dict[str, Any] = {name: dict(nodes) for name, nodes in WORLD.items() if name != "edges"}
    for name, nodes in sections.items():
        data[name] = {**data.get(name, {}), **nodes}
    data["edges"] = [*WORLD["edges"], *(edges or [])]
    return write_facts(folder, {"wijnland/facts.yaml": data})


def edge(edge_id: str, edge_type: str, roles: dict, **fields: Any) -> dict:
    """A hand-made edge as the YAML writes it, with a default explanation."""
    return {"id": edge_id, "type": edge_type, "roles": roles, "explanation": f"Uitleg bij {edge_id}.", **fields}


def generate(graph: Graph, kind: str | None = None) -> dict[str, dict]:
    """Questions by ID of a graph, optionally only those of one kind."""
    made = by_id(Generator(graph).all())
    return {i: q for i, q in made.items() if kind is None or q["kind"] == kind}


def by_id(files: dict[str, list[Question]]) -> dict[str, dict]:
    """Questions by ID, as the dicts written to questions/*.jsonl."""
    return {q.id: q.model_dump() for qs in files.values() for q in qs}


def options(q: dict) -> list[str]:
    """The answer and the distractor texts of a question."""
    return [q["answer"], *(d["text"] for d in q["distractors"])]


def wrong(q: dict) -> set[str]:
    """The distractor texts of a question."""
    return {d["text"] for d in q["distractors"]}


def split(text: str) -> frozenset[str]:
    """The members of a set option ("Muscat, sauvignon blanc en welschriesling"), lowercase."""
    return frozenset(text.replace(" en ", ", ").lower().split(", "))


def places_by_name(gen: Generator) -> dict[str, str]:
    """Place keys by lowercase name."""
    return {n.name.lower(): k for k, n in gen.g.nodes.items() if isinstance(n, Place)}


def previous_of(q: dict, **changes: Any) -> dict[str, Question]:
    """A committed question as the generator reads it back, with changes (old picks)."""
    return {q["id"]: Question.model_validate({**q, **changes})}


def old_distractors(*texts: str) -> list[Distractor]:
    """Distractors as they were committed earlier."""
    return [Distractor(text=t, explanation="x") for t in texts]
