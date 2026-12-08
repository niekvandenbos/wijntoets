"""Loads facts/*.yaml into dataclasses and validates references."""
from __future__ import annotations

import pathlib
import re
from dataclasses import replace

import yaml

from . import model as m

# yaml section -> node class
NODE_SECTIONS = {
    "places": m.Place, "grapes": m.Grape, "wines": m.Wine, "styles": m.Style, "levels": m.Level,
    "concepts": m.Concept, "factors": m.Factor, "aromas": m.Aroma, "dishes": m.Dish,
    "producers": m.Producer,
}
EDGE_TYPES = {e.__name__: e for e in m.Edge.__subclasses__()}
SECTIONS = {*NODE_SECTIONS, "edges", "synonyms"}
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
SLUG = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
# node fields that hold the key of another node, and the node class that key must have.
# Keys stay plain strings (YAML-friendly, frozen); the loader checks them.
REFERENCES = {
    "located_in": m.Place, "origin": m.Place, "style": m.Style, "classification": m.Concept,
    "parent": m.Aroma, "part_of": m.Level, "sequence": m.Concept,
}
LIST_REFERENCES = {"styles": m.Style, "components": m.Style, "similar": m.Factor}


def _synonyms(raw):
    return tuple(m.Synonym(name=s["name"], where=tuple(s.get("where", ())), language=s.get("language"))
                 for s in raw)


def _node(cls, key, raw):
    v = dict(raw or {})
    if cls is m.Place:
        v["kind"] = m.PlaceKind(v["kind"])
    if "color" in v:
        v["color"] = m.Color(v["color"])
    if "sweetness" in v:
        v["sweetness"] = m.Sweetness(v["sweetness"])
    if "synonyms" in v:
        v["synonyms"] = _synonyms(v["synonyms"])
    for field in ("styles", "components", "bbox", "similar"):
        if field in v:
            v[field] = tuple(v[field])
    v.setdefault("name", key)
    return cls(key=key, **v)


def _edge(raw):
    v = dict(raw)
    if v.get("type") not in EDGE_TYPES:
        raise ValueError(f"unknown edge type {v.get('type')!r}")
    cls = EDGE_TYPES[v.pop("type")]
    v["roles"] = {role: tuple(x) if isinstance(x, list) else (x,) for role, x in v["roles"].items()}
    for field in ("distractors", "misconceptions"):
        if field in v:
            v[field] = tuple(v[field])
    return cls(**v)


class Graph:
    def __init__(self, nodes: dict[str, m.Node], edges: dict[str, m.Edge], files: dict[str, str] | None = None):
        self.nodes, self.edges = nodes, edges
        self.files = files or {}     # node key / edge id -> yaml file it came from, relative to the facts folder
        self._ancestors: dict[str, list[str]] = {}
        self.validate()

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
            except ValueError as e:
                raise ValueError(f"{rel}: {e}") from None
            if unknown := set(data) - SECTIONS:
                raise ValueError(f"{rel}: unknown section(s) {sorted(unknown)}; expected one of {sorted(SECTIONS)}")
            for section, node_class in NODE_SECTIONS.items():
                for key, raw in (data.get(section) or {}).items():
                    if key in nodes:
                        raise ValueError(f"{rel}: duplicate key {key!r} (also in {files[key]})")
                    try:
                        nodes[key] = _node(node_class, key, raw)
                    except (TypeError, ValueError, KeyError) as e:
                        raise ValueError(f"{rel}: {section}.{key}: {e}") from None
                    files[key] = rel
            for raw in data.get("edges") or []:
                try:
                    edge = _edge(raw)
                except (TypeError, ValueError, KeyError) as e:
                    raise ValueError(f"{rel}: edge {raw.get('id')!r}: {e}") from None
                if edge.id in edges:
                    raise ValueError(f"{rel}: duplicate edge id {edge.id!r} (also in {files[edge.id]})")
                if edge.id in nodes:
                    raise ValueError(f"{rel}: edge id {edge.id!r} is also a node key")
                edges[edge.id] = edge
                files[edge.id] = rel
            extra += [(rel, key, syns) for key, syns in (data.get("synonyms") or {}).items()]
        for rel, key, synonyms in extra:  # synonyms added to a node defined in another file
            if key not in nodes:
                raise ValueError(f"{rel}: synonyms: unknown key {key!r}")
            nodes[key] = replace(nodes[key], synonyms=nodes[key].synonyms + _synonyms(synonyms))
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
        for key in [*self.nodes, *self.edges]:
            if not SLUG.fullmatch(key):
                raise ValueError(f"{self._where(key)}: keys and edge ids are lowercase ASCII slugs (a-z, 0-9, -)")
        for node in self.nodes.values():
            at = self._where(node.key)
            for field, cls in REFERENCES.items():
                ref = getattr(node, field, None)
                if ref is not None:
                    self._check(f"{at}.{field}", ref, (cls,))
            for field, cls in LIST_REFERENCES.items():
                for ref in getattr(node, field, ()):
                    self._check(f"{at}.{field}", ref, (cls,))
            shares = getattr(node, "style_shares", None) or {}
            for key, share in shares.items():
                self._check(f"{at}.style_shares", key, (m.Style,))
                if not 0 <= share <= 1:
                    raise ValueError(f"{at}.style_shares[{key!r}]: {share} is not between 0 and 1")
            for scale, value in (getattr(node, "profile", None) or {}).items():
                if scale not in m.PROFILE_SCALES or not 0 <= value <= 10:
                    raise ValueError(f"{at}.profile[{scale!r}]: scales are {m.PROFILE_SCALES}, values 0-10")
            if sum(shares.values()) > 1.01:
                raise ValueError(f"{at}.style_shares add up to more than 1")
            for syn in node.synonyms:
                for key in syn.where:
                    self._check(f"{at}: synonym {syn.name!r} where", key, (m.Place,))
            if isinstance(node, m.Level) and self.nodes[node.classification].kind != "classification":
                raise ValueError(f"{at}.classification: {node.classification!r} is not a concept of kind classification")
            if isinstance(node, m.Concept) and node.group:
                self._check(f"{at}.group", node.group, (m.Concept,))
                if self.nodes[node.group].kind != "group":
                    raise ValueError(f"{at}.group: {node.group!r} is not a concept of kind group")
            if isinstance(node, m.Concept) and node.sequence and node.rank is None:
                raise ValueError(f"{at}: a step of a sequence needs a rank")
            parent = getattr(node, "located_in", None)
            if parent is not None and isinstance(self.nodes[parent], m.Place) and self.nodes[parent].kind is m.PlaceKind.ZONE:
                raise ValueError(f"{at}.located_in: {parent!r} is a zone; use a ZoneMember edge")
            self.ancestors(node.key)  # fails on cycles
        units: dict[str, str] = {}   # Measure quantity -> its unit
        for edge in self.edges.values():
            for role, keys in edge.roles.items():
                allowed = edge.ROLE_TYPES.get(role)
                for key in keys:
                    self._check(f"{self._where(edge.id)}, role {role!r}", key, allowed or (m.Node,))
            if isinstance(edge, (m.ZoneMember, m.ZoneSet)):
                for key in edge.roles.get("zone", ()):
                    if self.nodes[key].kind is not m.PlaceKind.ZONE:
                        raise ValueError(f"{self._where(edge.id)}: {key!r} is not a place of kind zone")
            if isinstance(edge, m.Measure):   # the generator compares and formats these numbers
                number = lambda x: isinstance(x, (int, float)) and not isinstance(x, bool)
                if not (SLUG.fullmatch(edge.quantity) and edge.unit and number(edge.low)
                        and (edge.high is None or number(edge.high) and edge.high > edge.low)):
                    raise ValueError(f"{self._where(edge.id)}: a Measure needs a quantity slug, a unit, a number low "
                                     "and optionally a larger number high")
                if edge.quantity == "month" and not all(1 <= x <= 12 for x in (edge.low, edge.high or edge.low)):
                    raise ValueError(f"{self._where(edge.id)}: months are numbered 1-12")
                if units.setdefault(edge.quantity, edge.unit) != edge.unit:
                    raise ValueError(f"{self._where(edge.id)}: {edge.quantity!r} is measured in {units[edge.quantity]!r}")
            if isinstance(edge, m.ZoneSet) and edge.closed:   # closed: every area lies in one zone of the set
                seen: dict[str, str] = {}
                for e in self.edges.values():
                    if isinstance(e, m.ZoneMember) and set(e.roles["zone"]) & set(edge.roles["zone"]):
                        for area in e.roles["area"]:
                            for zone in e.roles["zone"]:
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
        return [n for n in self.nodes.values() if isinstance(n, m.Place) and n.located_in == key]

    def descendants(self, key: str) -> list[m.Place]:
        return [n for n in self.nodes.values() if isinstance(n, m.Place) and key in self.ancestors(n.key)]

    def edges_of(self, key: str, edge_type: type | None = None) -> list[m.Edge]:
        """All edges that mention this node in any role."""
        return [e for e in self.edges.values()
                if (edge_type is None or isinstance(e, edge_type)) and any(key in ks for ks in e.roles.values())]
