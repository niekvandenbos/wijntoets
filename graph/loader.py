"""Loads facts/*.yaml into the pydantic models of graph.model and checks what one file can't: references between
nodes, units per quantity, closed zone sets, cycles."""
from __future__ import annotations

import pathlib

import yaml
from pydantic import BaseModel, ConfigDict, ValidationError, model_validator

from . import model as m

# yaml section -> node class
NODE_SECTIONS = {
    "places": m.Place, "grapes": m.Grape, "wines": m.Wine, "styles": m.Style, "levels": m.Level,
    "concepts": m.Concept, "factors": m.Factor, "aromas": m.Aroma, "dishes": m.Dish,
    "producers": m.Producer,
}
EDGE_TYPES = {e.__name__: e for e in m.Edge.__subclasses__()}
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


class StrictLoader(getattr(yaml, "CSafeLoader", yaml.SafeLoader)):   # libyaml when installed: ~10x faster
    """safe_load that rejects a key written twice in one mapping (plain YAML keeps the last one silently)."""

    def construct_mapping(self, node, deep=False):
        keys = [self.construct_object(k, deep=deep) for k, _ in node.value]
        if dupes := {k for k in keys if keys.count(k) > 1}:
            raise ValueError(f"line {node.start_mark.line + 1}: duplicate key(s) {sorted(map(str, dupes))}")
        return super().construct_mapping(node, deep)


class FactsFile(BaseModel):
    """One facts file. A node's key is its mapping key; `name` defaults to the key."""
    model_config = ConfigDict(extra="forbid")
    places: dict[str, m.Place] = {}
    grapes: dict[str, m.Grape] = {}
    wines: dict[str, m.Wine] = {}
    styles: dict[str, m.Style] = {}
    levels: dict[str, m.Level] = {}
    concepts: dict[str, m.Concept] = {}
    factors: dict[str, m.Factor] = {}
    aromas: dict[str, m.Aroma] = {}
    dishes: dict[str, m.Dish] = {}
    producers: dict[str, m.Producer] = {}
    edges: list[m.AnyEdge] = []
    synonyms: dict[str, list[m.Synonym]] = {}   # synonyms added to a node defined in another file

    @model_validator(mode="before")
    @classmethod
    def _keys(cls, v):
        if not isinstance(v, dict):
            return v
        out = {k: x for k, x in v.items() if x is not None}   # an empty section (`edges:`) is no section
        for section in NODE_SECTIONS:
            if isinstance(out.get(section), dict):
                out[section] = {k: {"name": k, **(raw or {}), "key": k} for k, raw in out[section].items()}
        return out


def _explain(e: ValidationError, data: dict) -> str:
    """Pydantic errors as one line per problem: where (section.key or edge 'id') and what."""
    out = []
    for err in e.errors():
        loc, kind, msg = list(err["loc"]), err["type"], err["msg"].removeprefix("Value error, ")
        if len(loc) == 1 and kind == "extra_forbidden":
            out.append(f"unknown section {loc[0]!r}; expected one of {sorted(FactsFile.model_fields)}")
            continue
        edge = loc[0] == "edges" and len(loc) > 1
        raw = (data.get("edges") or [])[loc[1]] if edge else {}
        raw = raw if isinstance(raw, dict) else {}
        cls = EDGE_TYPES.get(raw.get("type"))
        where = f"edge {raw.get('id')!r}" if edge else ".".join(map(str, loc[:2]))
        field = ".".join(map(str, loc[3:] if edge else loc[2:]))
        if kind.startswith("union_tag"):
            msg = f"unknown edge type {raw.get('type')!r}"
        elif kind == "extra_forbidden":
            msg = f"unknown {'role or field' if edge else 'field'} {field!r}"
        elif kind == "missing":
            msg = f"missing required {'role' if cls and field in cls.ROLES else 'field'} {field!r}"
        elif field:
            msg = f"{field}: {msg}"
        out.append(f"{where}: {msg}")
    return "; ".join(out)


class Graph:
    def __init__(self, nodes: dict[str, m.Node], edges: dict[str, m.Edge], files: dict[str, str] | None = None):
        self.nodes, self.edges = nodes, edges
        self.files = files or {}     # node key / edge id -> yaml file it came from, relative to the facts folder
        self._ancestors: dict[str, list[str]] = {}
        self.validate()
        # indexes; the graph doesn't change after loading. Lists keep the order of the facts.
        self._by_type: dict[type, list[m.Edge]] = {}
        self._mentions: dict[str, list[m.Edge]] = {}
        for e in edges.values():
            self._by_type.setdefault(type(e), []).append(e)
            for k in dict.fromkeys(e.node_keys):
                self._mentions.setdefault(k, []).append(e)
        self._children: dict[str, list[m.Place]] = {}
        for n in nodes.values():
            if isinstance(n, m.Place) and n.located_in:
                self._children.setdefault(n.located_in, []).append(n)
        self._descendants: dict[str, list[m.Place]] = {}

    @classmethod
    def load(cls, folder: pathlib.Path) -> "Graph":
        """Reads facts/*.yaml (shared), facts/<country>/*.yaml and facts/<country>/<region>/*.yaml. The folder decides
        the questions file."""
        folder = pathlib.Path(folder)
        nodes, edges, files, extra = {}, {}, {}, []
        for path in sorted(folder.rglob("*.yaml")):
            rel = path.relative_to(folder).as_posix()
            try:
                data = yaml.load(path.read_text(encoding="utf-8"), Loader=StrictLoader) or {}
                facts = FactsFile.model_validate(data)
            except ValidationError as e:
                raise ValueError(f"{rel}: {_explain(e, data)}") from None
            except ValueError as e:
                raise ValueError(f"{rel}: {e}") from None
            for section in NODE_SECTIONS:
                for key, node in getattr(facts, section).items():
                    if key in nodes:
                        raise ValueError(f"{rel}: duplicate key {key!r} (also in {files[key]})")
                    nodes[key], files[key] = node, rel
            for edge in facts.edges:
                if edge.id in edges:
                    raise ValueError(f"{rel}: duplicate edge id {edge.id!r} (also in {files[edge.id]})")
                if edge.id in nodes:
                    raise ValueError(f"{rel}: edge id {edge.id!r} is also a node key")
                edges[edge.id], files[edge.id] = edge, rel
            extra += [(rel, key, syns) for key, syns in facts.synonyms.items()]
        for rel, key, synonyms in extra:  # synonyms added to a node defined in another file
            if key not in nodes:
                raise ValueError(f"{rel}: synonyms: unknown key {key!r}")
            nodes[key] = nodes[key].model_copy(update={"synonyms": nodes[key].synonyms + tuple(synonyms)})
        return cls(nodes, edges, files)

    def country(self, key: str) -> str | None:
        """Folder a node or edge comes from ("austria", or "france/bordeaux" for a region folder inside a country);
        "general/<topic>" for the shared files at the top of facts/ (GENERAL_TOPICS, else the file name without "_").
        None for a key without a file. It names the questions file."""
        folder, _, name = self.files.get(key, "").rpartition("/")
        if folder or not name:
            return folder or None
        return f"general/{GENERAL_TOPICS[name][0] if name in GENERAL_TOPICS else name.removesuffix('.yaml').lstrip('_')}"

    def _check(self, where: str, key: str, expected: tuple[type, ...]):
        node = self.nodes.get(key)
        if node is None:
            raise ValueError(f"{where}: unknown key {key!r}")
        if not isinstance(node, expected):
            names = "/".join(c.__name__ for c in expected)
            raise ValueError(f"{where}: {key!r} is a {type(node).__name__}, expected {names}")

    def _where(self, key: str) -> str:
        return f"{self.files[key]}: {key}" if key in self.files else key

    def validate(self):
        """What a single model can't check: keys pointing at nodes of the right class (fields typed Ref/Refs, edge
        roles included), and rules over several nodes or edges."""
        for item in [*self.nodes.values(), *self.edges.values()]:
            at = self._where(getattr(item, "key", None) or item.id)
            for field, keys, types in m.refs(item):
                for key in keys:
                    self._check(f"{at}.{field}", key, types)
        for node in self.nodes.values():
            at = self._where(node.key)
            for key in getattr(node, "style_shares", None) or {}:
                self._check(f"{at}.style_shares", key, (m.Style,))
            if isinstance(node, m.Level) and self.nodes[node.classification].kind != "classification":
                raise ValueError(f"{at}.classification: {node.classification!r} is not a concept of kind classification")
            if isinstance(node, m.Concept) and node.group and self.nodes[node.group].kind != "group":
                raise ValueError(f"{at}.group: {node.group!r} is not a concept of kind group")
            parent = getattr(node, "located_in", None)
            if parent is not None and self.nodes[parent].kind is m.PlaceKind.ZONE:
                raise ValueError(f"{at}.located_in: {parent!r} is a zone; use a ZoneMember edge")
            self.ancestors(node.key)  # fails on cycles
        units: dict[str, str] = {}   # Measure quantity -> its unit
        for edge in self.edges.values():
            if isinstance(edge, (m.ZoneMember, m.ZoneSet)):
                for key in edge.zone:
                    if self.nodes[key].kind is not m.PlaceKind.ZONE:
                        raise ValueError(f"{self._where(edge.id)}: {key!r} is not a place of kind zone")
            if isinstance(edge, m.Measure) and units.setdefault(edge.quantity, edge.unit) != edge.unit:
                raise ValueError(f"{self._where(edge.id)}: {edge.quantity!r} is measured in {units[edge.quantity]!r}")
            if isinstance(edge, m.ZoneSet) and edge.closed:   # closed: every area lies in one zone of the set
                seen: dict[str, str] = {}
                for e in self.edges.values():
                    if isinstance(e, m.ZoneMember) and set(e.zone) & set(edge.zone):
                        for area in e.area:
                            for zone in e.zone:
                                if seen.setdefault(area, zone) != zone:
                                    raise ValueError(f"{self._where(edge.id)}: {area!r} lies in two zones of a closed "
                                                     f"set ({seen[area]}, {zone})")

    def ancestors(self, key: str) -> list[str]:
        if key in self._ancestors:   # the graph doesn't change after loading
            return self._ancestors[key]
        seen, node = [], self.nodes[key]
        while parent := getattr(node, "located_in", None) or getattr(node, "parent", None):
            if parent in seen or parent == key:
                raise ValueError(f"cycle at {key}: {' -> '.join(seen)}")
            seen.append(parent)
            node = self.nodes[parent]
        self._ancestors[key] = seen
        return seen

    # --- lookups (keys -> typed nodes) ---
    def get(self, key: str, cls: type = m.Node):
        node = self.nodes[key]
        if not isinstance(node, cls):
            raise TypeError(f"{key!r} is a {type(node).__name__}, not a {cls.__name__}")
        return node

    def place(self, key: str) -> m.Place:
        return self.get(key, m.Place)

    def grape(self, key: str) -> m.Grape:
        return self.get(key, m.Grape)

    def style(self, key: str) -> m.Style:
        return self.get(key, m.Style)

    def parent(self, key: str) -> m.Place | None:
        """The Place this Place lies in (None for countries and zones)."""
        up = self.place(key).located_in
        return self.place(up) if up else None

    def children(self, key: str) -> list[m.Place]:
        return list(self._children.get(key, ()))

    def descendants(self, key: str) -> list[m.Place]:
        if key not in self._descendants:
            self._descendants[key] = [n for n in self.nodes.values()
                                      if isinstance(n, m.Place) and key in self.ancestors(n.key)]
        return list(self._descendants[key])

    def of_type(self, edge_type: type) -> list[m.Edge]:
        """The edges of one type, in the order of the facts."""
        return self._by_type.get(edge_type, [])

    def edges_of(self, key: str, edge_type: type | None = None) -> list[m.Edge]:
        """All edges that mention this node in any role."""
        return [e for e in self._mentions.get(key, ()) if edge_type is None or isinstance(e, edge_type)]
