"""The knowledge graph: all nodes and edges of facts/, checks across files, and lookups."""
import math
import pathlib
from typing import Self

from graph.edges import Edge, Measure, ZoneMember, ZoneSet
from graph.fields import refs
from graph.loader import GENERAL_TOPICS, read_facts
from graph.nodes import Aroma, Concept, ConceptKind, Grape, Level, Node, Place, PlaceKind, Producer, Style

GENERAL = "general"   # questions file of a key without a facts file (shared files go to general/<topic>)


def country_folder(questions_file: str) -> str:
    """The country part of a questions file: "spain/rioja" -> "spain" (and "general/terroir" -> "general")."""
    return questions_file.split("/")[0]


class Graph:
    """Nodes by key and edges by id, checked on creation and indexed for the generator. Never changes after loading."""

    def __init__(self, nodes: dict[str, Node], edges: dict[str, Edge], files: dict[str, str] | None = None) -> None:
        self.nodes = nodes
        self.edges = edges
        self.files = files or {}     # node key / edge id -> yaml file it came from, relative to the facts folder
        self._ancestors: dict[str, list[str]] = {}
        self.validate()
        # indexes; lists keep the order of the facts
        self._by_type: dict[type[Edge], list[Edge]] = {}
        self._mentions: dict[str, list[Edge]] = {}
        for edge in edges.values():
            self._by_type.setdefault(type(edge), []).append(edge)
            for key in dict.fromkeys(edge.node_keys):
                self._mentions.setdefault(key, []).append(edge)
        self._children: dict[str, list[Place]] = {}
        for node in nodes.values():
            if isinstance(node, Place) and node.located_in:
                self._children.setdefault(node.located_in, []).append(node)
        self._descendants: dict[str, list[Place]] = {}
        self._country_of: dict[str, str | None] = {}

    @classmethod
    def load(cls, folder: pathlib.Path | str) -> Self:
        """The graph of every facts file in folder."""
        nodes, edges, files = read_facts(pathlib.Path(folder))
        return cls(nodes, edges, files)

    def questions_file(self, key: str) -> str:
        """The questions file a node or edge belongs to.

        The folder it comes from ("austria", or "france/bordeaux" for a region folder inside a country), or
        "general/<topic>" for the shared files at the top of facts/ (GENERAL_TOPICS, else the file name without "_").
        "general" for a key without a file.
        """
        if key not in self.files:
            return GENERAL
        folder, _, name = self.files[key].rpartition("/")
        if folder:
            return folder
        if name in GENERAL_TOPICS:
            return f"general/{GENERAL_TOPICS[name][0]}"
        return f"general/{name.removesuffix('.yaml').lstrip('_')}"

    # --- checks ---

    def _where(self, key: str) -> str:
        """File and key, for an error message."""
        if key in self.files:
            return f"{self.files[key]}: {key}"
        return key

    def _check(self, where: str, key: str, expected: tuple[type, ...]) -> None:
        """Fail unless key names a node of one of the expected classes."""
        if key not in self.nodes:
            raise ValueError(f"{where}: unknown key {key!r}")
        node = self.nodes[key]
        if not isinstance(node, expected):
            names = "/".join(cls.__name__ for cls in expected)
            raise ValueError(f"{where}: {key!r} is a {type(node).__name__}, expected {names}")

    def validate(self) -> None:
        """What a single model can't check.

        Keys pointing at nodes of the right class (fields annotated with RefTo, edge roles included), and rules over
        several nodes or edges.
        """
        for node in self.nodes.values():
            self._validate_refs(node, self._where(node.key))
        for edge in self.edges.values():
            self._validate_refs(edge, self._where(edge.id))
            for key in edge.misconceptions:   # wrong causes are nodes too: one statement each, named like the answer
                self._check(f"{self._where(edge.id)}.misconceptions", key, (Node,))
        for node in self.nodes.values():   # after the refs: these rules look up the nodes a node points at
            self._validate_node(node)
        self._validate_zones()
        self._validate_units()

    def _validate_refs(self, item: Node | Edge, at: str) -> None:
        """Every key in a field annotated with RefTo names a node of an allowed class."""
        for field, keys, types in refs(item):
            for key in keys:
                self._check(f"{at}.{field}", key, types)

    def _validate_node(self, node: Node) -> None:
        """Rules about the nodes one node points at."""
        at = self._where(node.key)
        if isinstance(node, Place):
            for key in node.style_shares or {}:
                self._check(f"{at}.style_shares", key, (Style,))
        # the refs are checked already, so these keys name nodes of the right class
        located_in = node.located_in if isinstance(node, (Place, Producer)) else None
        if located_in and self.place(located_in).kind is PlaceKind.ZONE:
            raise ValueError(f"{at}.located_in: {located_in!r} is a zone; use a ZoneMember edge")
        if isinstance(node, Level) and self.get(node.classification, Concept).kind is not ConceptKind.CLASSIFICATION:
            raise ValueError(f"{at}.classification: {node.classification!r} is not a concept of kind classification")
        if isinstance(node, Concept) and node.group and self.get(node.group, Concept).kind is not ConceptKind.GROUP:
            raise ValueError(f"{at}.group: {node.group!r} is not a concept of kind group")
        self.ancestors(node.key)   # fails on cycles

    def _validate_zones(self) -> None:
        """Zones are places of kind zone; in a closed zone set every area lies in one zone."""
        for edge in self.edges.values():
            if not isinstance(edge, (ZoneMember, ZoneSet)):
                continue
            for key in edge.zone:
                if self.place(key).kind is not PlaceKind.ZONE:
                    raise ValueError(f"{self._where(edge.id)}: {key!r} is not a place of kind zone")
            if isinstance(edge, ZoneSet) and edge.closed:
                self._validate_closed(edge)

    def _validate_closed(self, zone_set: ZoneSet) -> None:
        """No area lies in two zones of a closed set."""
        zone_of: dict[str, str] = {}
        for member in self.edges.values():
            if not isinstance(member, ZoneMember) or not set(member.zone) & set(zone_set.zone):
                continue
            for area in member.area:
                for zone in member.zone:
                    if zone_of.setdefault(area, zone) != zone:
                        raise ValueError(f"{self._where(zone_set.id)}: {area!r} lies in two zones of a closed set "
                                         f"({zone_of[area]}, {zone})")

    def _validate_units(self) -> None:
        """One unit per Measure quantity, so values of a quantity can be compared."""
        units: dict[str, str] = {}
        for edge in self.edges.values():
            if not isinstance(edge, Measure):
                continue
            unit = units.setdefault(edge.quantity, edge.unit)
            if unit != edge.unit:
                raise ValueError(f"{self._where(edge.id)}: {edge.quantity!r} is measured in {unit!r}")

    # --- lookups ---

    def ancestors(self, key: str) -> list[str]:
        """The keys above a node, nearest first: the places it lies in, or the parents of an aroma."""
        if key in self._ancestors:
            return self._ancestors[key]
        seen: list[str] = []
        node = self.nodes[key]
        while parent := self._up(node):
            if parent in seen or parent == key:
                raise ValueError(f"cycle at {key}: {' -> '.join(seen)}")
            seen.append(parent)
            node = self.nodes[parent]
        self._ancestors[key] = seen
        return seen

    @staticmethod
    def _up(node: Node) -> str | None:
        """The key one step up the tree of a node."""
        if isinstance(node, (Place, Producer)):
            return node.located_in
        if isinstance(node, Aroma):
            return node.parent
        return None

    def get[N: Node](self, key: str, cls: type[N]) -> N:
        """The node of a key, which must be of class cls."""
        node = self.nodes[key]
        if not isinstance(node, cls):
            raise TypeError(f"{key!r} is a {type(node).__name__}, not a {cls.__name__}")
        return node

    def place(self, key: str) -> Place:
        """The Place of a key."""
        return self.get(key, Place)

    def grape(self, key: str) -> Grape:
        """The Grape of a key."""
        return self.get(key, Grape)

    def style(self, key: str) -> Style:
        """The Style of a key."""
        return self.get(key, Style)

    def parent(self, key: str) -> Place | None:
        """The Place this Place lies in (None for countries and zones)."""
        up = self.place(key).located_in
        if up is None:
            return None
        return self.place(up)

    def country_of(self, key: str) -> str | None:
        """The country a place is or lies in (None for a zone outside any country)."""
        if key not in self._country_of:
            chain = [key, *self.ancestors(key)]
            self._country_of[key] = next((a for a in chain if self.place(a).kind is PlaceKind.COUNTRY), None)
        return self._country_of[key]

    def km(self, a: str, b: str) -> float | None:
        """Great-circle distance between two places in km; None when either is not a place on the map."""
        pa, pb = self.nodes[a], self.nodes[b]
        if not (isinstance(pa, Place) and isinstance(pb, Place)):
            return None
        if pa.lat is None or pa.lon is None or pb.lat is None or pb.lon is None:
            return None
        dlat, dlon = math.radians(pb.lat - pa.lat), math.radians(pb.lon - pa.lon)
        h = (math.sin(dlat / 2) ** 2
             + math.cos(math.radians(pa.lat)) * math.cos(math.radians(pb.lat)) * math.sin(dlon / 2) ** 2)
        return 12742 * math.asin(math.sqrt(h))

    def children(self, key: str) -> list[Place]:
        """The places directly inside a place."""
        return list(self._children.get(key, ()))

    def descendants(self, key: str) -> list[Place]:
        """Every place inside a place, at any depth."""
        if key not in self._descendants:
            places = self.nodes_of(Place)
            self._descendants[key] = [place for place in places if key in self.ancestors(place.key)]
        return list(self._descendants[key])

    def nodes_of[N: Node](self, cls: type[N]) -> list[N]:
        """The nodes of one class, in the order of the facts."""
        return [node for node in self.nodes.values() if isinstance(node, cls)]

    def of_type[E: Edge](self, edge_type: type[E]) -> list[E]:
        """The edges of one type, in the order of the facts."""
        return self._by_type.get(edge_type, [])   # type: ignore[return-value]  # indexed by type(edge)

    def edges_of(self, key: str, edge_type: type[Edge] | None = None) -> list[Edge]:
        """All edges that mention this node in any role, optionally of one type."""
        edges = self._mentions.get(key, [])
        if edge_type is None:
            return list(edges)
        return [edge for edge in edges if isinstance(edge, edge_type)]
