"""What the facts make true here, beyond what they state: the rules that keep a wrong option wrong.

Unstated is not false. A value is only a wrong option when the facts place it clearly elsewhere: OUTLIER_KM away (soils,
NOT answers) and for grapes, climates and locations also in another country. Facts of a related place (a region around
an area, the areas inside it) count as right, and so do the parts and wholes of a right style, values that read the same
(`Factor.similar`), and every step of a cause chain.
"""
import functools
import math

from graph import model as m
from graph.loader import Graph

from .output import N_DISTRACTORS

OUTLIER_KM = 100             # a NOT answer must belong to places at least this far away (else it may be true here)
OVERLAP = 1.2                # a region whose places spread this far around another region's centre overlaps it
                             # (Zuidwest-Frankrijk around Bordeaux); a centre is a point, the edge lies further out


def top(folder: str | None) -> str | None:
    """The country of a facts folder ("spain/rioja" -> "spain")."""
    return folder and folder.split("/")[0]


class Truth:
    def __init__(self, graph: Graph):
        self.g = graph
        self.country_nodes: dict[str | None, set[str]] = {}  # nodes defined in or used by facts of each country
        for key in graph.nodes:
            self.country_nodes.setdefault(top(graph.country(key)), set()).add(key)
        for edge in graph.edges.values():
            self.country_nodes.setdefault(top(graph.country(edge.id)), set()).update(edge.node_keys)
        self.similar_to: dict[str, set[str]] = {}   # Factor.similar in both directions
        for n in graph.nodes.values():
            for s in getattr(n, "similar", ()) or ():
                self.similar_to.setdefault(n.key, set()).add(s)
                self.similar_to.setdefault(s, set()).add(n.key)
        self._country_grapes: dict[frozenset, set[str]] = {}
        self.places_of: dict[str, set[str]] = {}   # node -> places it shares an in-scope fact with
        self.zone_mates: dict[str, set[str]] = {}  # place -> places in the same informal zone (left bank)
        for e in graph.edges.values():
            if e.in_scope:
                keys = e.node_keys
                for k in keys:
                    self.places_of.setdefault(k, set()).update(p for p in keys if isinstance(graph.nodes[p], m.Place))
            if isinstance(e, m.ZoneMember):
                for a in e.area:
                    self.zone_mates.setdefault(a, set()).update(e.area)

    def km(self, a: str, b: str) -> float | None:
        pa, pb = self.g.nodes[a], self.g.nodes[b]
        if not all(getattr(p, "lat", None) is not None and getattr(p, "lon", None) is not None for p in (pa, pb)):
            return None
        dlat, dlon = math.radians(pb.lat - pa.lat), math.radians(pb.lon - pa.lon)
        h = math.sin(dlat / 2) ** 2 + math.cos(math.radians(pa.lat)) * math.cos(math.radians(pb.lat)) * math.sin(dlon / 2) ** 2
        return 12742 * math.asin(math.sqrt(h))

    def related(self, key: str, given: str) -> bool:
        """key counts as `given` in a fact: the same node, a place inside it, or a region it lies in below country
        level (a grape of Niederösterreich is a fair answer for the Wachau; "Austria makes red wine" does not make
        red typical for every Austrian area; grapes of the whole country are handled in country_grapes)."""
        if key == given:
            return True
        if not (isinstance(self.g.nodes[key], m.Place) and isinstance(self.g.nodes[given], m.Place)):
            return False
        return given in self.g.ancestors(key) or (
            key in self.g.ancestors(given) and self.g.place(key).kind is not m.PlaceKind.COUNTRY)

    def country_grapes(self, places) -> set[str]:
        """Grapes the facts give for the whole country (zweigelt, its most planted red): grown all over it, so never a
        wrong answer for one of its areas."""
        places = frozenset(places)
        if places in self._country_grapes:
            return self._country_grapes[places]
        countries = {a for p in places if isinstance(self.g.nodes.get(p), m.Place) for a in [p, *self.g.ancestors(p)]
                     if self.g.place(a).kind is m.PlaceKind.COUNTRY}
        out = self._country_grapes[places] = {
            k for e in self.g.edges.values() if isinstance(e, (m.GrapeSet, m.MostPlanted, m.Flagship))
            and e.in_scope and set(e.area) & countries for k in e.grape}
        return out

    def also_correct(self, edge: m.Edge, ask: str, given: dict[str, tuple[str, ...]], superlative: bool) -> set[str]:
        """Nodes that would also be a right answer: they share an edge with (something related to) every given node."""
        if superlative:   # only the same claim about the same subject competes
            return {k for e in self.g.edges.values() if type(e) is type(edge)
                    and all(e.roles.get(r) == ks for r, ks in given.items()) for k in e.roles[ask]}
        areas = given.get("area", ())
        out = set(edge.roles[ask]) | self.country_grapes(areas)
        if areas and edge.roles[ask] and isinstance(self.g.nodes[edge.roles[ask][0]], (m.Grape, m.Factor)):
            # the climate of a country or region holds for every area in it (Mediterranean South Africa)
            above = {a for g in areas for a in self.g.ancestors(g)}
            out |= {k for e in self.g.edges.values() if isinstance(e, m.Terroir) and e.in_scope
                    and set(e.area) & above for k in e.factor if self.g.nodes[k].kind == "climate"}
            kind = type(self.g.nodes[edge.roles[ask][0]])
            out |= self.not_wrong_here(areas, [k for k, n in self.g.nodes.items() if isinstance(n, kind)])
        for e in self.g.edges.values():
            keys = e.node_keys
            if all(any(self.related(k, g) for k in keys) for gs in given.values() for g in gs):
                out |= set(keys)
        # a cause chain makes what follows an effect an effect too (ondiep meer -> herfstmist -> edelrot), and what
        # precedes a cause a cause too
        if isinstance(edge, m.Causation) and ask in ("cause", "effect"):
            via = "cause" if ask == "effect" else "effect"
            # another effect of the same cause anywhere (edelrot -> ingedroogde bessen) is right as well
            step = {k for e in self.g.edges.values() if isinstance(e, m.Causation) and e.in_scope
                    and set(e.roles[via]) & set(edge.roles[via]) for k in e.roles[ask]}
            out |= step
            while step:
                step = {k for e in self.g.edges.values() if isinstance(e, m.Causation) and set(e.roles[via]) & step
                        for k in e.roles[ask]} - out
                out |= step
            # the facts of one place form one story (gravel -> cabernet -> ageing in the Médoc, noble rot -> sweet wine
            # and several picking rounds in Sauternes): another cause or effect there is never a wrong option
            ctx = edge.context
            out |= {k for e in self.g.edges.values() if isinstance(e, m.Causation) and e.in_scope
                    and any(self.related(c, x) or self.related(x, c) for c in e.context for x in ctx)
                    for k in (*e.cause, *e.effect)}
        # a right region makes the places inside it right too (grüner veltliner in Niederösterreich -> Kamptal)
        out |= {p.key for k in out if isinstance(self.g.nodes[k], m.Place)
                and self.g.place(k).kind is not m.PlaceKind.COUNTRY for p in self.g.descendants(k)}
        styles = [n for n in self.g.nodes.values() if isinstance(n, m.Style)]
        if isinstance(edge, m.AreaStyle):
            # unstated is not false: a colour is only wrong for an area whose facts give it one colour (red-only
            # Gevrey); Sancerre makes red and white, so its rosé is unknown, not wrong
            colors = {self.g.nodes[k].color for k in out if isinstance(self.g.nodes[k], m.Style)} - {None}
            if len(colors) > 1:
                out |= {s.key for s in styles if s.color and s.color not in colors}
        # a right style makes its parts right (droge witte wijn -> wit, droog), styles built on it, and styles made
        # only of its parts (edelzoete witte wijn -> zoete witte wijn, because edelzoet is a kind of zoet)
        right = set().union(*(self.parts(k) for k in out if isinstance(self.g.nodes[k], m.Style)))
        return out | right | {s.key for s in styles
                              if s.components and (self.parts(s.key) - {s.key} <= right or set(s.components) & out)}

    @functools.cache
    def parts(self, key: str) -> frozenset[str]:
        """A style and the simpler styles it is made of (edelzoete witte wijn: wit, edelzoet, zoet)."""
        return frozenset({key}.union(*(self.parts(c) for c in getattr(self.g.nodes[key], "components", ()))))

    def nested(self, a, b) -> bool:
        """Two styles of which one is part of the other (wit, droge witte wijn) or made only of its parts (zoete and
        edelzoete witte wijn): never two separate options."""
        if a == b or not all(isinstance(k, str) and isinstance(self.g.nodes.get(k), m.Style) for k in (a, b)):
            return False
        pa, pb = self.parts(a), self.parts(b)
        return a in pb or b in pa or bool(pa - {a}) and pa - {a} <= pb or bool(pb - {b}) and pb - {b} <= pa

    def similar(self, keys) -> set[str]:
        """Nodes that read as (nearly) the same as one of keys (Factor.similar, both directions)."""
        return {s for k in keys for s in self.similar_to.get(k, ())}

    def outliers(self, areas, candidates: list[str], limit: int | None = 1 + N_DISTRACTORS) -> list[str]:
        """Values the facts place clearly elsewhere, far from these areas: the only safe "not here" (a NOT answer, a
        wrong soil in a set or table row). A value the facts are merely silent about here (gneis and graniet in the
        Kamptal, next to the Wachau) may well be true. Farthest first."""
        far = []
        for c in candidates:
            places = self.places_of.get(c, set())
            km = [self.km(p, a) for p in places for a in areas]
            if places and None not in km and min(km) >= OUTLIER_KM:
                far.append((-min(km), c))
        return [c for _, c in sorted(far)][:limit]

    def big(self, place: str) -> bool:
        """Countries and regions are too varied for "doesn't have this soil": the facts never list all of them
        (Burgenland: "lopen sterk uiteen"). So is a district made of several areas (the Médoc: gravel, but clay at
        Saint-Estèphe). Subregions and appellations of their own are small enough."""
        return (self.g.place(place).kind in (m.PlaceKind.COUNTRY, m.PlaceKind.REGION)
                or any(c.in_scope for c in self.g.children(place)))

    @functools.cache
    def spread(self, place: str) -> float:
        """How far the places inside this one lie from its centre (0 without places on the map)."""
        return max([d for p in self.g.descendants(place) if (d := self.km(place, p.key)) is not None] or [0.0])

    def overlaps(self, a: str, b: str) -> bool:
        """b spreads around a or shares an informal zone with it: Zuidwest-Frankrijk around Bordeaux, the Bourgogne
        down to the Beaujolais, the Médoc next to the Graves on the left bank. Merely bordering is not overlapping."""
        km = self.km(a, b)
        return b in self.zone_mates.get(a, ()) or km is not None and km < OVERLAP * self.spread(b)

    def in_country(self, key: str, country: str | None) -> bool:
        return key in self.country_nodes.get(top(country), ())

    @functools.cache
    def country_of(self, place: str) -> str | None:
        return next((a for a in [place, *self.g.ancestors(place)] if self.g.place(a).kind is m.PlaceKind.COUNTRY), None)

    @functools.cache
    def far(self, areas: tuple, key: str) -> bool:
        """Unstated is not false: a grape or climate is only wrong for these areas when the facts place it at least
        OUTLIER_KM away and in another country (müller-thurgau of Rheinhessen may well grow in the Mosel)."""
        countries = {self.country_of(a) for a in areas}
        return (bool(self.outliers(list(areas), [key], None))
                and not any(self.country_of(p) in countries for p in self.places_of.get(key, ())))

    def not_wrong_here(self, areas, keys) -> set[str]:
        """Grapes, climates and locations that can't be called wrong for these areas (see far). A relative climate
        ("wat warmer en droger klimaat") only means something next to its own place, so it is never an option."""
        out = set()
        for k in keys:
            node = self.g.nodes[k]
            if isinstance(node, m.Grape) or isinstance(node, m.Factor) and node.kind in ("climate", "location"):
                if node.name.lower().startswith("wat ") or not self.far(tuple(areas), k):
                    out.add(k)
        return out
