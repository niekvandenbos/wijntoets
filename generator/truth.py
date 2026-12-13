"""What the facts make true here, beyond what they state: the rules that keep a wrong option wrong.

Unstated is not false. A value is only a wrong option when the facts place it clearly elsewhere: OUTLIER_KM away (soils,
NOT answers) and for grapes, climates and locations also in another country. Facts of a related place (a region around
an area, the areas inside it) count as right, and so do the parts and wholes of a right style, values that read the same
(`Factor.similar`), and every step of a cause chain.
"""
import math
from collections.abc import Iterable

from generator.build import Option
from generator.output import N_DISTRACTORS
from graph.edges import AreaStyle, Causation, Edge, Flagship, GrapeSet, MostPlanted, Terroir, ZoneMember
from graph.graph import Graph
from graph.nodes import Factor, Grape, Place, PlaceKind, Style

OUTLIER_KM = 100             # a NOT answer must belong to places at least this far away (else it may be true here)
OVERLAP = 1.2                # a region whose places spread this far around another region's centre overlaps it
                             # (Zuidwest-Frankrijk around Bordeaux); a centre is a point, the edge lies further out


def top(folder: str | None) -> str | None:
    """The country of a facts folder ("spain/rioja" -> "spain")."""
    return folder and folder.split("/")[0]


class Truth:
    """The fairness rules: what else counts as right, and which values the facts place clearly elsewhere."""

    def __init__(self, graph: Graph) -> None:
        self.g = graph
        self.country_nodes: dict[str | None, set[str]] = {}  # nodes defined in or used by facts of each country
        for key in graph.nodes:
            self.country_nodes.setdefault(top(graph.country(key)), set()).add(key)
        for edge in graph.edges.values():
            self.country_nodes.setdefault(top(graph.country(edge.id)), set()).update(edge.node_keys)
        self.similar_to: dict[str, set[str]] = {}   # Factor.similar in both directions
        for n in graph.nodes.values():
            if isinstance(n, Factor):
                for s in n.similar:
                    self.similar_to.setdefault(n.key, set()).add(s)
                    self.similar_to.setdefault(s, set()).add(n.key)
        self.places_of: dict[str, set[str]] = {}   # node -> places it shares an in-scope fact with
        self.zone_mates: dict[str, set[str]] = {}  # place -> places in the same informal zone (left bank)
        for e in graph.edges.values():
            if e.in_scope:
                keys = e.node_keys
                places = [p for p in keys if isinstance(graph.nodes[p], Place)]
                for k in keys:
                    self.places_of.setdefault(k, set()).update(places)
            if isinstance(e, ZoneMember):
                for a in e.area:
                    self.zone_mates.setdefault(a, set()).update(e.area)
        # memos
        self._country_grapes: dict[frozenset[str], set[str]] = {}
        self._parts: dict[str, frozenset[str]] = {}
        self._spread: dict[str, float] = {}
        self._country_of: dict[str, str | None] = {}
        self._far: dict[tuple[tuple[str, ...], str], bool] = {}

    def km(self, a: str, b: str) -> float | None:
        """Great-circle distance between two places in km; None when either is not a place on the map."""
        pa, pb = self.g.nodes[a], self.g.nodes[b]
        if not (isinstance(pa, Place) and isinstance(pb, Place)):
            return None
        if pa.lat is None or pa.lon is None or pb.lat is None or pb.lon is None:
            return None
        dlat, dlon = math.radians(pb.lat - pa.lat), math.radians(pb.lon - pa.lon)
        h = (math.sin(dlat / 2) ** 2
             + math.cos(math.radians(pa.lat)) * math.cos(math.radians(pb.lat)) * math.sin(dlon / 2) ** 2)
        return 12742 * math.asin(math.sqrt(h))

    def related(self, key: str, given: str) -> bool:
        """key counts as `given` in a fact: the same node, a place inside it, or a region it lies in below country
        level (a grape of Niederösterreich is a fair answer for the Wachau; "Austria makes red wine" does not make
        red typical for every Austrian area; grapes of the whole country are handled in country_grapes)."""
        if key == given:
            return True
        if not (isinstance(self.g.nodes[key], Place) and isinstance(self.g.nodes[given], Place)):
            return False
        return given in self.g.ancestors(key) or (
            key in self.g.ancestors(given) and self.g.place(key).kind is not PlaceKind.COUNTRY)

    def country_grapes(self, places: Iterable[str]) -> set[str]:
        """Grapes the facts give for the whole country (zweigelt, its most planted red): grown all over it, so never a
        wrong answer for one of its areas."""
        places = frozenset(places)
        if places not in self._country_grapes:
            countries = self._countries_around(places)
            grapes: set[str] = set()
            for e in self.g.edges.values():
                if isinstance(e, (GrapeSet, MostPlanted, Flagship)) and e.in_scope and set(e.area) & countries:
                    grapes.update(e.grape)
            self._country_grapes[places] = grapes
        return self._country_grapes[places]

    def _countries_around(self, places: Iterable[str]) -> set[str]:
        """The countries these places are (or lie in); keys that aren't places are skipped."""
        countries: set[str] = set()
        for p in places:
            if p in self.g.nodes and isinstance(self.g.nodes[p], Place):
                countries.update(a for a in [p, *self.g.ancestors(p)] if self.g.place(a).kind is PlaceKind.COUNTRY)
        return countries

    def also_correct(self, edge: Edge, ask: str, given: dict[str, tuple[str, ...]], superlative: bool) -> set[str]:
        """Nodes that would also be a right answer: they share an edge with (something related to) every given node."""
        if superlative:
            return self._same_claim(edge, ask, given)
        asked = edge.roles[ask]
        areas = given.get("area", ())
        out = set(asked) | self.country_grapes(areas)
        if areas and asked and isinstance(self.g.nodes[asked[0]], (Grape, Factor)):
            out |= self._unstated_here(areas, asked[0])
        out |= self._sharing_a_fact(given)
        if isinstance(edge, Causation) and ask in ("cause", "effect"):
            out |= self._along_chain(edge, ask, out)
            out |= self._same_story(edge)
        out |= self._inside_right_regions(out)
        if isinstance(edge, AreaStyle):
            out |= self._unknown_colors(out)
        return out | self._right_styles(out)

    def _same_claim(self, edge: Edge, ask: str, given: dict[str, tuple[str, ...]]) -> set[str]:
        """Superlatives (most planted, flagship): only the same claim about the same subject competes."""
        out: set[str] = set()
        for e in self.g.of_type(type(edge)):
            if all(e.roles.get(r) == ks for r, ks in given.items()):
                out.update(e.roles[ask])
        return out

    def _unstated_here(self, areas: tuple[str, ...], example: str) -> set[str]:
        """Grapes or factors (the class of example) that can't be called wrong for these areas: the climate of a
        country or region around them holds for every area in it (Mediterranean South Africa), and values the facts
        don't place far enough away may be true here (see not_wrong_here)."""
        above = {a for area in areas for a in self.g.ancestors(area)}
        out: set[str] = set()
        for e in self.g.of_type(Terroir):
            if e.in_scope and set(e.area) & above:
                out.update(k for k in e.factor if self._is_climate(k))
        kind = type(self.g.nodes[example])
        same_kind = [k for k, n in self.g.nodes.items() if isinstance(n, kind)]
        return out | self.not_wrong_here(areas, same_kind)

    def _is_climate(self, key: str) -> bool:
        """The node is a climate factor."""
        node = self.g.nodes[key]
        return isinstance(node, Factor) and node.kind == "climate"

    def _sharing_a_fact(self, given: dict[str, tuple[str, ...]]) -> set[str]:
        """Every node of a fact that mentions (something related to) every given node."""
        out: set[str] = set()
        for e in self.g.edges.values():
            keys = e.node_keys
            if all(any(self.related(k, g) for k in keys) for gs in given.values() for g in gs):
                out.update(keys)
        return out

    def _along_chain(self, edge: Causation, ask: str, known: set[str]) -> set[str]:
        """A cause chain makes what follows an effect an effect too (ondiep meer -> herfstmist -> edelrot), and what
        precedes a cause a cause too. Another effect of the same cause anywhere (edelrot -> ingedroogde bessen) is
        right as well. known: what is right already (the walk stops there)."""
        via = "cause" if ask == "effect" else "effect"
        step: set[str] = set()
        for e in self.g.of_type(Causation):
            if e.in_scope and set(e.roles[via]) & set(edge.roles[via]):
                step.update(e.roles[ask])
        found = set(step)
        while step:
            nxt: set[str] = set()
            for e in self.g.of_type(Causation):
                if set(e.roles[via]) & step:
                    nxt.update(e.roles[ask])
            step = nxt - known - found
            found |= step
        return found

    def _same_story(self, edge: Causation) -> set[str]:
        """The facts of one place form one story (gravel -> cabernet -> ageing in the Médoc, noble rot -> sweet wine
        and several picking rounds in Sauternes): another cause or effect there is never a wrong option."""
        out: set[str] = set()
        for e in self.g.of_type(Causation):
            if e.in_scope and any(self.related(c, x) or self.related(x, c) for c in e.context for x in edge.context):
                out.update((*e.cause, *e.effect))
        return out

    def _inside_right_regions(self, right: set[str]) -> set[str]:
        """A right region makes the places inside it right too (grüner veltliner in Niederösterreich -> Kamptal);
        not a whole country."""
        out: set[str] = set()
        for k in right:
            if isinstance(self.g.nodes[k], Place) and self.g.place(k).kind is not PlaceKind.COUNTRY:
                out.update(p.key for p in self.g.descendants(k))
        return out

    def _styles(self) -> list[Style]:
        """Every style node."""
        return [n for n in self.g.nodes.values() if isinstance(n, Style)]

    def _unknown_colors(self, right: set[str]) -> set[str]:
        """Unstated is not false: a colour is only wrong for an area whose facts give it one colour (red-only
        Gevrey); Sancerre makes red and white, so its rosé is unknown, not wrong."""
        colors: set[str | None] = set()
        for k in right:
            node = self.g.nodes[k]
            if isinstance(node, Style):
                colors.add(node.color)
        colors -= {None}
        if len(colors) <= 1:
            return set()
        return {s.key for s in self._styles() if s.color and s.color not in colors}

    def _right_styles(self, right: set[str]) -> set[str]:
        """A right style makes its parts right (droge witte wijn -> wit, droog), styles built on it, and styles made
        only of its parts (edelzoete witte wijn -> zoete witte wijn, because edelzoet is a kind of zoet)."""
        parts: set[str] = set()
        for k in right:
            if isinstance(self.g.nodes[k], Style):
                parts |= self.parts(k)
        built: set[str] = set()
        for s in self._styles():
            if s.components and (self.parts(s.key) - {s.key} <= parts or set(s.components) & right):
                built.add(s.key)
        return parts | built

    def parts(self, key: str) -> frozenset[str]:
        """A style and the simpler styles it is made of (edelzoete witte wijn: wit, edelzoet, zoet)."""
        if key not in self._parts:
            node = self.g.nodes[key]
            found = {key}
            for component in node.components if isinstance(node, Style) else ():
                found |= self.parts(component)
            self._parts[key] = frozenset(found)
        return self._parts[key]

    def nested(self, a: Option, b: Option) -> bool:
        """Two styles of which one is part of the other (wit, droge witte wijn) or made only of its parts (zoete and
        edelzoete witte wijn): never two separate options. False for anything that isn't two style keys."""
        if a == b or not (self._is_style(a) and self._is_style(b)):
            return False
        pa, pb = self.parts(a), self.parts(b)
        return a in pb or b in pa or bool(pa - {a}) and pa - {a} <= pb or bool(pb - {b}) and pb - {b} <= pa

    def _is_style(self, option: Option) -> bool:
        """The option is the key of a style node."""
        return isinstance(option, str) and option in self.g.nodes and isinstance(self.g.nodes[option], Style)

    def similar(self, keys: Iterable[str]) -> set[str]:
        """Nodes that read as (nearly) the same as one of keys (Factor.similar, both directions)."""
        return {s for k in keys if k in self.similar_to for s in self.similar_to[k]}

    def outliers(self, areas: Iterable[str], candidates: list[str], limit: int | None = 1 + N_DISTRACTORS) -> list[str]:
        """Values the facts place clearly elsewhere, far from these areas: the only safe "not here" (a NOT answer, a
        wrong soil in a set or table row). A value the facts are merely silent about here (gneis and graniet in the
        Kamptal, next to the Wachau) may well be true. Farthest first."""
        areas = list(areas)
        far: list[tuple[float, str]] = []
        for c in candidates:
            km = self._nearest_km(self.places_of.get(c, set()), areas)
            if km is not None and km >= OUTLIER_KM:
                far.append((-km, c))
        return [c for _, c in sorted(far)][:limit]

    def _nearest_km(self, places: set[str], areas: list[str]) -> float | None:
        """The shortest distance between any of places and any of areas; None when there is no pair, or a place
        or area is not on the map (then nothing is known to be far)."""
        distances: list[float] = []
        for p in places:
            for a in areas:
                km = self.km(p, a)
                if km is None:
                    return None
                distances.append(km)
        return min(distances) if distances else None

    def big(self, place: str) -> bool:
        """Countries and regions are too varied for "doesn't have this soil": the facts never list all of them
        (Burgenland: "lopen sterk uiteen"). So is a district made of several areas (the Médoc: gravel, but clay at
        Saint-Estèphe). Subregions and appellations of their own are small enough."""
        return (self.g.place(place).kind in (PlaceKind.COUNTRY, PlaceKind.REGION)
                or any(c.in_scope for c in self.g.children(place)))

    def spread(self, place: str) -> float:
        """How far the places inside this one lie from its centre (0 without places on the map)."""
        if place not in self._spread:
            distances = [0.0]   # the floor when no place inside is on the map
            for p in self.g.descendants(place):
                km = self.km(place, p.key)
                if km is not None:
                    distances.append(km)
            self._spread[place] = max(distances)
        return self._spread[place]

    def overlaps(self, a: str, b: str) -> bool:
        """b spreads around a or shares an informal zone with it: Zuidwest-Frankrijk around Bordeaux, the Bourgogne
        down to the Beaujolais, the Médoc next to the Graves on the left bank. Merely bordering is not overlapping."""
        if a in self.zone_mates and b in self.zone_mates[a]:
            return True
        km = self.km(a, b)
        return km is not None and km < OVERLAP * self.spread(b)

    def in_country(self, key: str, country: str | None) -> bool:
        """The node is defined in or used by facts of the country of this facts folder."""
        return key in self.country_nodes.get(top(country), ())

    def country_of(self, place: str) -> str | None:
        """The country a place is or lies in (None for a zone outside any country)."""
        if place not in self._country_of:
            chain = [place, *self.g.ancestors(place)]
            self._country_of[place] = next((a for a in chain if self.g.place(a).kind is PlaceKind.COUNTRY), None)
        return self._country_of[place]

    def far(self, areas: tuple[str, ...], key: str) -> bool:
        """Unstated is not false: a grape or climate is only wrong for these areas when the facts place it at least
        OUTLIER_KM away and in another country (müller-thurgau of Rheinhessen may well grow in the Mosel)."""
        if (areas, key) not in self._far:
            countries = {self.country_of(a) for a in areas}
            elsewhere = bool(self.outliers(list(areas), [key], None))
            same_country = any(self.country_of(p) in countries for p in self.places_of.get(key, ()))
            self._far[areas, key] = elsewhere and not same_country
        return self._far[areas, key]

    def not_wrong_here(self, areas: Iterable[str], keys: Iterable[str]) -> set[str]:
        """Grapes, climates and locations that can't be called wrong for these areas (see far). A relative climate
        ("wat warmer en droger klimaat") only means something next to its own place, so it is never an option."""
        areas = tuple(areas)
        out: set[str] = set()
        for k in keys:
            node = self.g.nodes[k]
            if not (isinstance(node, Grape) or isinstance(node, Factor) and node.kind in ("climate", "location")):
                continue
            if node.name.lower().startswith("wat ") or not self.far(areas, k):
                out.add(k)
        return out
