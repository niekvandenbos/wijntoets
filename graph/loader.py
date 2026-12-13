"""Reads facts/*.yaml into nodes and edges, one file at a time; graph.graph.Graph checks them across files."""
import pathlib
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, ValidationError, model_validator

from graph.edges import EDGE_TYPES, AnyEdge, Edge
from graph.nodes import Aroma, Concept, Dish, Factor, Grape, Level, Node, Place, Producer, Style, Synonym, Wine

# yaml section -> node class
NODE_SECTIONS: dict[str, type[Node]] = {
    "places": Place, "grapes": Grape, "wines": Wine, "styles": Style, "levels": Level,
    "concepts": Concept, "factors": Factor, "aromas": Aroma, "dishes": Dish, "producers": Producer,
}
# shared facts file at the top of facts/ -> (questions file general/<topic>, Dutch display name, SDEN exam terms)
GENERAL_TOPICS = {
    "_viticulture.yaml": ("viticulture", "Wijnbouw", ("2a.3", "2b.3")),
    "_terroir.yaml": ("terroir", "Terroir", ("2c.3",)),
    "_winemaking.yaml": ("winemaking", "Wijnmaken", ("3a.3",)),
    "_sparkling-fortified.yaml": ("sparkling-fortified", "Mousserend en versterkt", ("3b.3",)),
    "_shared.yaml": ("grapes", "Druiven", ("1.3",)),
    "_aromas.yaml": ("aromas", "Aroma's", ("6a.3",)),
    "_service.yaml": ("service", "Service", ("6b.3",)),
    "_labels.yaml": ("labels", "Etiketten", ("5a.3",)),
    "_alcohol.yaml": ("alcohol", "Alcohol en gezondheid", ("5b.3",)),
}


class StrictLoader(getattr(yaml, "CSafeLoader", yaml.SafeLoader)):  # pyright: ignore[reportGeneralTypeIssues]  # libyaml: ~10x faster
    """safe_load that rejects a key written twice in one mapping (plain YAML keeps the last one silently)."""

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[Any, Any]:
        """The mapping of a node, failing on a duplicate key."""
        keys = [self.construct_object(key, deep=deep) for key, _ in node.value]
        dupes = {key for key in keys if keys.count(key) > 1}
        if dupes:
            raise ValueError(f"line {node.start_mark.line + 1}: duplicate key(s) {sorted(map(str, dupes))}")
        return super().construct_mapping(node, deep)


class FactsFile(BaseModel):
    """One facts file. A node's key is its mapping key; `name` defaults to the key."""

    model_config = ConfigDict(extra="forbid")
    places: dict[str, Place] = {}
    grapes: dict[str, Grape] = {}
    wines: dict[str, Wine] = {}
    styles: dict[str, Style] = {}
    levels: dict[str, Level] = {}
    concepts: dict[str, Concept] = {}
    factors: dict[str, Factor] = {}
    aromas: dict[str, Aroma] = {}
    dishes: dict[str, Dish] = {}
    producers: dict[str, Producer] = {}
    edges: list[AnyEdge] = []
    synonyms: dict[str, list[Synonym]] = {}   # synonyms added to a node defined in another file

    @model_validator(mode="before")
    @classmethod
    def _keys(cls, data: Any) -> Any:
        """Drop empty sections and give every node its key (and its key as default name)."""
        if not isinstance(data, dict):
            return data
        sections = {name: section for name, section in data.items() if section is not None}
        for name in NODE_SECTIONS:
            nodes = sections.get(name)
            if isinstance(nodes, dict):
                sections[name] = {key: {"name": key, **(raw or {}), "key": key} for key, raw in nodes.items()}
        return sections

    def nodes(self) -> dict[str, Node]:
        """Every node of the file by key."""
        out: dict[str, Node] = {}
        for section in NODE_SECTIONS:
            out.update(getattr(self, section))
        return out


def _explain(error: ValidationError, data: dict[str, Any]) -> str:
    """Pydantic errors as one line per problem: where (section.key or edge 'id') and what."""
    return "; ".join(_explain_one(err, data) for err in error.errors())


def _explain_one(err: Any, data: dict[str, Any]) -> str:
    """One pydantic error as 'where: what'."""
    loc = list(err["loc"])
    kind = err["type"]
    msg = err["msg"].removeprefix("Value error, ")
    if len(loc) == 1 and kind == "extra_forbidden":
        return f"unknown section {loc[0]!r}; expected one of {sorted(FactsFile.model_fields)}"
    is_edge = loc[0] == "edges" and len(loc) > 1
    raw: Any = {}
    if is_edge:
        raw = (data.get("edges") or [])[loc[1]]
    if not isinstance(raw, dict):
        raw = {}
    edge_type = EDGE_TYPES.get(raw.get("type", ""))
    if is_edge:
        where = f"edge {raw.get('id')!r}"
        field = ".".join(map(str, loc[3:]))
    else:
        where = ".".join(map(str, loc[:2]))
        field = ".".join(map(str, loc[2:]))
    if kind.startswith("union_tag"):
        msg = f"unknown edge type {raw.get('type')!r}"
    elif kind == "extra_forbidden":
        msg = f"unknown {'role or field' if is_edge else 'field'} {field!r}"
    elif kind == "missing":
        is_role = edge_type is not None and field in edge_type.ROLES
        msg = f"missing required {'role' if is_role else 'field'} {field!r}"
    elif field:
        msg = f"{field}: {msg}"
    return f"{where}: {msg}"


def read_file(path: pathlib.Path, rel: str) -> FactsFile:
    """One facts file, with errors prefixed by its path relative to the facts folder."""
    data: Any = {}
    try:
        data = yaml.load(path.read_text(encoding="utf-8"), Loader=StrictLoader) or {}
        return FactsFile.model_validate(data)
    except ValidationError as e:
        raise ValueError(f"{rel}: {_explain(e, data)}") from None
    except ValueError as e:
        raise ValueError(f"{rel}: {e}") from None


def read_facts(folder: pathlib.Path) -> tuple[dict[str, Node], dict[str, Edge], dict[str, str]]:
    """Nodes, edges and the file of each key from facts/*.yaml (shared), facts/<country>/*.yaml and
    facts/<country>/<region>/*.yaml. The folder decides the questions file."""
    nodes: dict[str, Node] = {}
    edges: dict[str, Edge] = {}
    files: dict[str, str] = {}
    added_synonyms: list[tuple[str, str, list[Synonym]]] = []
    for path in sorted(folder.rglob("*.yaml")):
        rel = path.relative_to(folder).as_posix()
        facts = read_file(path, rel)
        for key, node in facts.nodes().items():
            if key in nodes:
                raise ValueError(f"{rel}: duplicate key {key!r} (also in {files[key]})")
            nodes[key] = node
            files[key] = rel
        for edge in facts.edges:
            if edge.id in edges:
                raise ValueError(f"{rel}: duplicate edge id {edge.id!r} (also in {files[edge.id]})")
            if edge.id in nodes:
                raise ValueError(f"{rel}: edge id {edge.id!r} is also a node key")
            edges[edge.id] = edge
            files[edge.id] = rel
        for key, synonyms in facts.synonyms.items():
            added_synonyms.append((rel, key, synonyms))
    for rel, key, synonyms in added_synonyms:   # synonyms added to a node defined in another file
        if key not in nodes:
            raise ValueError(f"{rel}: synonyms: unknown key {key!r}")
        node = nodes[key]
        nodes[key] = node.model_copy(update={"synonyms": node.synonyms + tuple(synonyms)})
    return nodes, edges, files
