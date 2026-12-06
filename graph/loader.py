"""Loads facts/*.yaml into dataclasses and validates references."""
from __future__ import annotations

import pathlib
from dataclasses import replace

import yaml

from . import model as m

# yaml section -> node class
NODE_SECTIONS = {
    "places": m.Place, "grapes": m.Grape, "wines": m.Wine, "styles": m.Style, "levels": m.Level,
    "concepts": m.Concept, "factors": m.Factor, "aromas": m.Aroma, "dishes": m.Dish,
    "producers": m.Producer,
}
EDGE_TYPES = {e.__name__: e for e in (
    m.ZoneMember, m.WineContains, m.Characteristic, m.GrapeSet, m.HasStyle, m.Causation, m.LevelOf,
    m.Production, m.Terroir, m.Pairing, m.Claim, m.SelfCheck, m.AppliesTo, m.Crossing, m.Maturation,
    m.Other)}
# node fields that hold the key of another node, and the node class that key must have.
# Keys stay plain strings (YAML-friendly, frozen); the loader checks them.
REFERENCES = {
    "located_in": m.Place, "origin": m.Place, "style": m.Style, "classification": m.Concept,
    "parent": m.Aroma,
}
LIST_REFERENCES = {"styles": m.Style}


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
    for field in ("styles", "bbox"):
        if field in v:
            v[field] = tuple(v[field])
    v.setdefault("name", key)
    return cls(key=key, **v)


def _edge(raw):
    v = dict(raw)
    cls = EDGE_TYPES[v.pop("type")]
    v["roles"] = {role: tuple(x) if isinstance(x, list) else (x,) for role, x in v["roles"].items()}
    for field in ("distractors", "misconceptions"):
        if field in v:
            v[field] = tuple(v[field])
    return cls(**v)


class Graph:
    def __init__(self, nodes: dict[str, m.Node], edges: dict[str, m.Edge]):
        self.nodes, self.edges = nodes, edges
        self.validate()

    @classmethod
    def load(cls, folder: pathlib.Path) -> "Graph":
        nodes, edges, extra = {}, {}, {}
        for path in sorted(pathlib.Path(folder).glob("*.yaml")):
            data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            for section, node_class in NODE_SECTIONS.items():
                for key, raw in (data.get(section) or {}).items():
                    if key in nodes:
                        raise ValueError(f"duplicate key {key!r} ({path.name})")
                    nodes[key] = _node(node_class, key, raw)
            for raw in data.get("edges") or []:
                edge = _edge(raw)
                if edge.id in edges:
                    raise ValueError(f"duplicate edge id {edge.id!r} ({path.name})")
                edges[edge.id] = edge
            for key, synonyms in (data.get("synonyms") or {}).items():
                extra.setdefault(key, []).extend(synonyms)
        for key, synonyms in extra.items():  # synonyms added to a node defined in another file
            if key not in nodes:
                raise ValueError(f"synonyms: unknown key {key!r}")
            nodes[key] = replace(nodes[key], synonyms=nodes[key].synonyms + _synonyms(synonyms))
        return cls(nodes, edges)

    def _check(self, where: str, key: str, expected: tuple[type, ...]):
        node = self.nodes.get(key)
        if node is None:
            raise ValueError(f"{where}: unknown key {key!r}")
        if not isinstance(node, expected):
            names = "/".join(c.__name__ for c in expected)
            raise ValueError(f"{where}: {key!r} is a {type(node).__name__}, expected {names}")

    def validate(self):
        for node in self.nodes.values():
            for field, cls in REFERENCES.items():
                ref = getattr(node, field, None)
                if ref is not None:
                    self._check(f"{node.key}.{field}", ref, (cls,))
            for field, cls in LIST_REFERENCES.items():
                for ref in getattr(node, field, ()):
                    self._check(f"{node.key}.{field}", ref, (cls,))
            for syn in node.synonyms:
                for key in syn.where:
                    self._check(f"{node.key}: synonym {syn.name!r} where", key, (m.Place,))
            if isinstance(node, m.Level) and self.nodes[node.classification].kind != "classification":
                raise ValueError(f"{node.key}.classification: {node.classification!r} is not a concept of kind classification")
            parent = getattr(node, "located_in", None)
            if parent is not None and isinstance(self.nodes[parent], m.Place) and self.nodes[parent].kind is m.PlaceKind.ZONE:
                raise ValueError(f"{node.key}.located_in: {parent!r} is a zone; use a ZoneMember edge")
            self.ancestors(node.key)  # fails on cycles
        for edge in self.edges.values():
            for role, keys in edge.roles.items():
                allowed = edge.ROLE_TYPES.get(role)
                for key in keys:
                    self._check(f"{edge.id}, role {role!r}", key, allowed or (m.Node,))
            zone = edge if isinstance(edge, m.ZoneMember) else None
            if zone:
                for key in zone.roles.get("zone", ()):
                    if self.nodes[key].kind is not m.PlaceKind.ZONE:
                        raise ValueError(f"{edge.id}: {key!r} is not a place of kind zone")

    def ancestors(self, key: str) -> list[str]:
        seen, node = [], self.nodes[key]
        while parent := getattr(node, "located_in", None) or getattr(node, "parent", None):
            if parent in seen or parent == key:
                raise ValueError(f"cycle at {key}: {' -> '.join(seen)}")
            seen.append(parent)
            node = self.nodes[parent]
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
