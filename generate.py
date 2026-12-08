"""Generates practice questions from the knowledge graph (facts/) into questions/.

    uv run python generate.py                                # write questions/*.jsonl and questions/index.json
    uv run python generate.py --refresh-distractors          # re-pick all distractors and chosen members
    uv run python generate.py --refresh-distractors austria  # only for one questions file (france/bordeaux,
                                                             # general/viticulture)

Every question is single-answer multiple choice with 3 options (answer + 2 distractors), like the exam. An option is
one node, a set of nodes ("Muscat, sauvignon blanc en welschriesling"; each wrong set keeps one true member, and every
option holds equally frequent members so counting gives nothing away), a table row ("Steiermark – sauvignon blanc",
each wrong row pairs facts that don't belong together), a statement, a cause chain, an order, or the one wrong value
in a NOT question ("Welke bodem hoort NIET bij de Wachau?"). Every distractor carries a short explanation of why it is wrong.
Question ID = question kind + the edge ID or node keys it is about. Distractors and chosen members are sticky:
they are read back from the committed questions/*.jsonl; only the ones that became invalid are re-picked.
"""
from __future__ import annotations

import argparse
import difflib
import functools
import hashlib
import json
import math
import pathlib
import re
from dataclasses import dataclass
from itertools import combinations

from graph import model as m
from graph.loader import GENERAL_TOPICS, Graph

ROOT = pathlib.Path(__file__).parent
FACTS, OUT = ROOT / "facts", ROOT / "questions"
GENERAL = "general"          # questions file for nodes without a facts file (shared files go to general/<topic>)
N_DISTRACTORS = 2
SET_SIZE = 3                 # members shown in a set option (fewer when the fact has fewer)
SPELLING_VARIANT = 0.92      # text this similar to the answer is a spelling variant, never a fair distractor
GEO_KM = 300                 # closeness bonus for places on the map has dropped to 1/e at this distance
MIN_LAT_GAP = 0.3            # "northernmost of these": every other option lies at least ~33 km further south
OUTLIER_KM = 100             # a NOT answer must belong to places at least this far away (else it may be true here)
OVERLAP = 1.2                # a region whose places spread this far around another region's centre overlaps it
                             # (Zuidwest-Frankrijk around Bordeaux); a centre is a point, the edge lies further out
KEY_ORDER = ("id", "version", "kind", "exam_term", "taxonomy", "topic", "question", "answer", "distractors",
             "explanation", "date_sensitive", "nodes")
GRAPE_ADJ = {"white": "witte", "red": "blauwe", "rose": "roze"}
WINE = {"white": "witte wijn", "red": "rode wijn", "rose": "rosé"}
QUANTITY = {"temperature": "temperatuur", "pressure": "druk in de fles"}   # Measure quantity -> Dutch noun
PROFILE = {"tannin": "tannine", "acidity": "zuren", "body": "body"}   # profile scales asked, Dutch noun
PROFILE_GAP = 3              # "most tannin": every wrong grape scores at least this much lower (no contested pairs)
MONTHS = ("januari", "februari", "maart", "april", "mei", "juni", "juli", "augustus", "september", "oktober",
          "november", "december")

# exam terms (SDEN toetstermen): 1.3 grapes, 2b.3 harvest/noble rot, 2c.3 climate and soil, 3a.3 winemaking,
# 4.3 countries and regions, 5a.3 labels and terms, 6a.3 tasting
GRAPES, CLIMATE, MAKING, REGIONS, LABELS, TASTING = "1.3", "2c.3", "3a.3", "4.3", "5a.3", "6a.3"


@dataclass(frozen=True)
class Template:
    kind: str
    edge: type
    ask: str                          # role whose value is the answer
    text: str                         # {role} = name(s) with article, {role_name} = bare name, {in_role} = "in de
                                      # Wachau" / "bij de Neusiedlersee", {is} = is/zijn, {style_grape}, {style_wine}
    superlative: bool = False         # only edges of the same type make other options correct (most planted, ...)
    needs: tuple[str, ...] = ()
    without: tuple[str, ...] = ()
    factor_kind: str | None = None    # only ask factors of this kind
    pool_role: str | None = None      # distractors: values of this role in edges of the same type (all effects, ...)
    form: str = "one"                 # one: a single node; set: all members; pair: a table row (pair role, asked role);
                                      # not: the answer is a wrong node, the distractors are true ones
    pair: str | None = None           # left column of a pair question
    exam_term: str = REGIONS
    taxonomy: str = "kennis"          # kennis or inzicht, as in the exam matrix
    statement: str | None = None      # sentence for "welke bewering is juist" ({ask} = the asked value)
    single: bool = False              # one: only when the fact names one value of the kind (else the not/set forms)
    unique: str | None = None         # reverse questions: only when the node(s) in this role belong to no other place
                                      # in any fact (welschriesling: Neusiedlersee and Steiermark, so not asked)
    all_wrong: bool = False           # set: wrong options hold no true member (a partly right soil set reads as right)
    aroma_text: str | None = None     # text when every effect is an aroma ("gevolg van macération carbonique: banaan"
                                      # reads oddly)


TEMPLATES = (
    Template("grape-set", m.GrapeSet, "grape", "Welke druif wordt veel verbouwd {in_area}?",
             statement="{in_area} wordt veel {ask} verbouwd."),
    Template("grape-area", m.GrapeSet, "area", "In welk gebied {wordt} {grape} veel verbouwd?", unique="grape"),
    Template("most-planted", m.MostPlanted, "grape", "Wat is de meest aangeplante druif van {area}?",
             superlative=True, without=("style",), statement="{ask} is de meest aangeplante druif van {area}."),
    Template("most-planted-style", m.MostPlanted, "grape", "Wat is de meest aangeplante {style_grape} druif van {area}?",
             superlative=True, needs=("style",)),
    Template("flagship", m.Flagship, "grape", "Met welke druif pronkt {area} vooral?", superlative=True,
             statement="{area} pronkt vooral met {ask}."),
    Template("crossing", m.Crossing, "parent", "Welke druif is een van de ouders van {child}?", exam_term=GRAPES),
    Template("grape-style", m.GrapeStyle, "style", "Welke wijn wordt van {grape} gemaakt?", exam_term=GRAPES),
    Template("area-style", m.AreaStyle, "style", "Welke wijn is typisch voor {area}?",
             statement="{ask} is typisch voor {area}."),
    Template("production", m.Production, "method", "Hoe wordt {style_wine} {in_area} vaak gemaakt?",
             needs=("area", "style"), exam_term=MAKING),
    Template("eu-category", m.EuCategory, "eu", "Onder welke EU-categorie valt {level}?", exam_term=LABELS),
    Template("label-term", m.LabelTerm, "style", "Wat betekent {term} op een etiket uit {area}?", needs=("style",),
             exam_term=LABELS),
    Template("designation-grape", m.DesignationFor, "grape", "Voor welke druif bestaat de {designation_name} {area_name}?",
             needs=("grape",)),
    Template("designation-area", m.DesignationFor, "area", "Voor welk gebied bestaat er een {designation_name} voor {grape}?",
             needs=("grape",), unique="grape"),
    Template("terroir-soil", m.Terroir, "factor", "Op welke bodem groeien de druiven {in_area}?", factor_kind="soil",
             exam_term=CLIMATE, statement="{in_area} groeien de druiven onder meer op {ask}.", single=True),
    Template("terroir-climate", m.Terroir, "factor", "Wat kenmerkt het klimaat van {area}?", factor_kind="climate",
             exam_term=CLIMATE, single=True),
    Template("terroir-location", m.Terroir, "factor", "Wat kenmerkt de ligging van de wijngaarden {in_area}?",
             factor_kind="location", exam_term=CLIMATE, single=True),
    # NOT: when an area has several values of one kind, a single "which one" has too many arguably right options
    Template("terroir-soil-not", m.Terroir, "factor", "Welke bodem hoort NIET bij {area}?", factor_kind="soil",
             form="not", exam_term=CLIMATE),
    Template("terroir-climate-not", m.Terroir, "factor", "Welk kenmerk hoort NIET bij het klimaat van {area}?",
             factor_kind="climate", form="not", exam_term=CLIMATE),
    # no NOT form for location: slopes, terraces and south-facing sites occur in most hilly areas, so "not here"
    # can't be told from the facts
    Template("terroir-river", m.Terroir, "factor", "Aan welke rivier ligt {area}?", factor_kind="river",
             statement="{area} ligt aan {ask}."),
    Template("cause-effect", m.Causation, "effect", "Wat is {in_context} het gevolg van {cause}?", needs=("context",),
             pool_role="effect", exam_term=CLIMATE, taxonomy="inzicht"),
    # waarom: the cause(s) as one option; misconceptions of the fact are the first distractors
    Template("cause", m.Causation, "cause", "Wat is {in_context} de oorzaak van {effect}?", needs=("context",),
             pool_role="cause", form="whole", exam_term=CLIMATE, taxonomy="inzicht"),
    # general causes without a place (terraces -> less erosion)
    Template("cause-effect-general", m.Causation, "effect", "Wat is een gevolg van {cause}?", without=("context",),
             pool_role="effect", exam_term=CLIMATE, taxonomy="inzicht",
             aroma_text="Welk aroma krijgt een wijn door {cause}?"),
    Template("cause-general", m.Causation, "cause", "Waardoor {ontstaat} {effect}?", without=("context",),
             pool_role="cause", form="whole", exam_term=CLIMATE, taxonomy="inzicht",
             aroma_text="Waardoor krijgt een wijn tonen van {effect_name}?"),
    Template("remedy", m.Remedy, "remedy", "Wat helpt tegen {problem}?", pool_role="remedy", exam_term="2b.3"),
    Template("wine-grape", m.WineContains, "grape", "Welke druif zit in {wine}?"),
    Template("claim-within", m.Claim, "subject", "Wat is binnen {within} het {trait_name}?", superlative=True,
             needs=("within",)),
    Template("claim", m.Claim, "subject", "Welk gebied staat bekend als {trait}?", without=("within", "style")),
    Template("claim-style", m.Claim, "trait", "Wat geldt vaak voor {style_wine} uit {subject}?", needs=("style",),
             taxonomy="inzicht"),
    # sets: the exam's "welke druiven ..." and "in welke regel staan uitsluitend ..."
    Template("grape-set-all", m.GrapeSet, "grape", "Welke druiven worden veel verbouwd {in_area}?", form="set"),
    Template("crossing-parents", m.Crossing, "parent", "Uit welke druiven is {child} gekruist?", form="set",
             exam_term=GRAPES),
    Template("grape-styles", m.GrapeStyle, "style", "Welke wijnen worden van {grape} gemaakt?", form="set",
             exam_term=GRAPES),
    Template("area-styles", m.AreaStyle, "style", "Welke wijnen maakt men {in_area}?", form="set"),
    Template("production-methods", m.Production, "method", "Hoe wordt {style_wine} {in_area} vaak gemaakt?",
             needs=("area", "style"), form="set", exam_term=MAKING),
    Template("terroir-soils", m.Terroir, "factor", "Op welke bodems groeien de druiven {in_area}?", factor_kind="soil",
             form="set", exam_term=CLIMATE, all_wrong=True),
    # table rows: "in welke regel staat de juiste combinatie van ..."
    Template("pair-grape", m.GrapeSet, "grape", "Welke combinatie van gebied en veel verbouwde druif klopt?",
             form="pair", pair="area"),
    Template("pair-designation", m.DesignationFor, "grape", "Welke combinatie van {designation_name} en druif klopt?",
             needs=("grape",), form="pair", pair="area"),
    Template("pair-soil", m.Terroir, "factor", "Welke combinatie van gebied en bodem klopt?", factor_kind="soil",
             form="pair", pair="area", exam_term=CLIMATE),
)


def top(folder: str | None) -> str | None:
    """The country of a facts folder ("spain/rioja" -> "spain")."""
    return folder and folder.split("/")[0]


def cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def join(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " en " + names[-1]


def digest(*parts: str | tuple) -> str:
    """Stable hash; a tuple (set, row, statement option) counts as one part."""
    flat = (p if isinstance(p, str) else "+".join(map(str, p)) for p in parts)
    return hashlib.sha1("\x1f".join(flat).encode()).hexdigest()


def dutch(x: float) -> str:
    """A number as Dutch writes it: 12,5 and 1.500."""
    return f"{x:,g}".translate(str.maketrans(",.", ".,"))


def lex(a: str, b: str) -> float:
    """Spelling similarity 0..1 (Pouilly-Fuissé / Pouilly-Fumé ≈ 0.77)."""
    return difflib.SequenceMatcher(None, a.lower(), b.lower()).ratio()


def pick_any(qid: str, answer, candidates: list, country: str | None) -> list:
    """Stable arbitrary pick, for options that are all equally fair (the true values in a NOT question)."""
    return sorted(candidates, key=lambda k: digest(qid, k))[:N_DISTRACTORS]


def check(q: dict):
    """Structural problems are generator bugs, so they fail loudly (fair-question checks skip instead)."""
    options = [q["answer"], *(d["text"] for d in q["distractors"])]
    if len({o.lower() for o in options}) != len(options):
        raise ValueError(f"{q['id']}: options are not unique: {options}")
    if any("{" in t or "}" in t for t in [q["question"], *options]):
        raise ValueError(f"{q['id']}: unfilled placeholder in {q['question']!r} / {options}")
    if len(q["distractors"]) != N_DISTRACTORS or not all(d["explanation"] for d in q["distractors"]):
        raise ValueError(f"{q['id']}: needs {N_DISTRACTORS} distractors with an explanation")


class Generator:
    def __init__(self, graph: Graph, previous: dict[str, dict] | None = None, refresh: set[str] | None = None):
        """previous: committed questions by ID (for sticky picks); refresh: files whose picks are re-made."""
        self.g, self.previous, self.refresh = graph, previous or {}, refresh or set()
        self.country_nodes: dict[str | None, set[str]] = {}  # nodes defined in or used by facts of each country
        for key in graph.nodes:
            self.country_nodes.setdefault(top(graph.country(key)), set()).add(key)
        for edge in graph.edges.values():
            self.country_nodes.setdefault(top(graph.country(edge.id)), set()).update(self.keys(edge))
        self.vec = self.feature_vectors()
        self.similar_to: dict[str, set[str]] = {}   # Factor.similar in both directions
        for n in graph.nodes.values():
            for s in getattr(n, "similar", ()) or ():
                self.similar_to.setdefault(n.key, set()).add(s)
                self.similar_to.setdefault(s, set()).add(n.key)
        self._country_grapes: dict[frozenset, set[str]] = {}
        self._linked: dict[tuple, bool] = {}
        self.places_of: dict[str, set[str]] = {}   # node -> places it shares an in-scope fact with
        self.zone_mates: dict[str, set[str]] = {}  # place -> places in the same informal zone (left bank)
        for e in graph.edges.values():
            if e.in_scope:
                keys = self.keys(e)
                for k in keys:
                    self.places_of.setdefault(k, set()).update(p for p in keys if isinstance(graph.nodes[p], m.Place))
            if isinstance(e, m.ZoneMember):
                for a in e.roles["area"]:
                    self.zone_mates.setdefault(a, set()).update(e.roles["area"])
        # a word used only within one area names it (Rhône, Nuits, Rioja); one shared by unrelated places is generic
        # (côte, saint, valley)
        holders: dict[str, set[str]] = {}
        for n in graph.nodes.values():
            if isinstance(n, m.Place):
                for w in self.words(n.name, *(s.name for s in n.synonyms)):
                    holders.setdefault(w, set()).add(n.key)
        self.generic = {w for w, ps in holders.items()
                        if not any(all(p == r or r in graph.ancestors(p) for p in ps) for r in ps)}

    # --- naming ---
    def name(self, key: str) -> str:
        return self.g.nodes[key].name

    def the(self, key: str) -> str:
        node = self.g.nodes[key]
        return f"{node.article} {node.name}" if node.article else node.name

    def in_(self, key: str) -> str:
        node = self.g.nodes[key]
        default = "op" if getattr(node, "kind", None) is m.PlaceKind.ISLAND else "in"
        return f"{getattr(node, 'preposition', None) or default} {self.the(key)}"

    def names(self, keys) -> str:
        """A set option: members alphabetical, first letter capital ("Muscat, sauvignon blanc en welschriesling")."""
        return join(sorted((self.name(k) for k in keys), key=str.lower))

    def all_names(self, key: str) -> set[str]:
        node = self.g.nodes[key]
        return {node.name.lower(), *(s.name.lower() for s in node.synonyms)}

    @staticmethod
    def words(*names: str) -> set[str]:
        return {w for n in names for w in re.findall(r"\w+", n.lower()) if len(w) >= 4}

    def named(self, child: str, parent: str) -> bool:
        """One name gives the other away: it holds the other (Südsteiermark, Languedoc in Languedoc-Roussillon) or they
        share a word that names one area (Nuits-Saint-Georges in the Côte de Nuits, Mâcon-Villages in the Mâconnais,
        Alsace Grand Cru in the Elzas, also known as Alsace)."""
        a, b = self.name(child).lower(), self.name(parent).lower()
        mine, theirs = self.words(a) - self.generic, self.words(*self.all_names(parent)) - self.generic
        return b in a or a in b or any(x.startswith(y) or y.startswith(x) for x in mine for y in theirs)

    def topic(self, nodes: list[str], country: str | None) -> str:
        """"Oostenrijk – Burgenland" when the question is about one region, else the country, else "Algemeen"."""
        places = {k for n in nodes if isinstance(self.g.nodes.get(n), m.Place) for k in [n, *self.g.ancestors(n)]}
        regions = [k for k in places if self.g.place(k).kind is m.PlaceKind.REGION]
        countries = [k for k in places if self.g.place(k).kind is m.PlaceKind.COUNTRY]
        folder = (country or "").split("/")[0]   # "spain/north-east" -> the country node "spain"
        land = self.name(countries[0]) if countries else self.name(folder) if folder in self.g.nodes else None
        if len(regions) == 1:
            return f"{land} – {self.name(regions[0])}" if land else self.name(regions[0])
        return land or "Algemeen"

    @staticmethod
    def keys(edge: m.Edge) -> list[str]:
        return [k for ks in edge.roles.values() for k in ks]

    # --- similarity ---
    def feature_vectors(self) -> dict[str, dict[str, float]]:
        """Per node: the nodes it shares a fact with, its ancestors and the nodes its fields point at, weighted by
        IDF (sharing a rare neighbour says more than sharing the country)."""
        feats: dict[str, set[str]] = {k: set() for k in self.g.nodes}
        for edge in self.g.edges.values():
            keys = self.keys(edge)
            for k in keys:
                feats[k].update(x for x in keys if x != k)
        for node in self.g.nodes.values():
            feats[node.key].update(self.g.ancestors(node.key))
            for field in ("style", "classification", "part_of", "located_in"):
                if getattr(node, field, None):
                    feats[node.key].add(getattr(node, field))
        df: dict[str, int] = {}
        for fs in feats.values():
            for f in fs:
                df[f] = df.get(f, 0) + 1
        n = len(feats)
        return {k: {f: math.log(n / df[f]) for f in fs} for k, fs in feats.items()}

    def cosine(self, a: str, b: str) -> float:
        va, vb = self.vec.get(a, {}), self.vec.get(b, {})
        dot = sum(w * vb[f] for f, w in va.items() if f in vb)
        norm = math.sqrt(sum(w * w for w in va.values()) * sum(w * w for w in vb.values()))
        return dot / norm if norm else 0.0

    def km(self, a: str, b: str) -> float | None:
        pa, pb = self.g.nodes[a], self.g.nodes[b]
        if not all(getattr(p, "lat", None) is not None and getattr(p, "lon", None) is not None for p in (pa, pb)):
            return None
        dlat, dlon = math.radians(pb.lat - pa.lat), math.radians(pb.lon - pa.lon)
        h = math.sin(dlat / 2) ** 2 + math.cos(math.radians(pa.lat)) * math.cos(math.radians(pb.lat)) * math.sin(dlon / 2) ** 2
        return 12742 * math.asin(math.sqrt(h))

    # --- relations ---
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
            and e.in_scope and set(e.roles["area"]) & countries for k in e.roles["grape"]}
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
                    and set(e.roles["area"]) & above for k in e.roles["factor"] if self.g.nodes[k].kind == "climate"}
            kind = type(self.g.nodes[edge.roles[ask][0]])
            out |= self.not_wrong_here(areas, [k for k, n in self.g.nodes.items() if isinstance(n, kind)])
        for e in self.g.edges.values():
            keys = self.keys(e)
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
            ctx = edge.roles.get("context", ())
            out |= {k for e in self.g.edges.values() if isinstance(e, m.Causation) and e.in_scope
                    and any(self.related(c, x) or self.related(x, c) for c in e.roles.get("context", ()) for x in ctx)
                    for k in (*e.roles["cause"], *e.roles["effect"])}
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

    def pool(self, answer: str) -> list[str]:
        """Candidates of the same sort as the answer (same class, and same kind/classification/style shape)."""
        a = self.g.nodes[answer]
        def same(c):
            if type(c) is not type(a) or c.key == answer:
                return False
            if isinstance(a, (m.Place, m.Factor, m.Concept)):
                return c.kind == a.kind
            if isinstance(a, m.Style):
                if a.color is None:   # a sweetness level or "sparkling": compare like with like
                    return (c.color, c.sweetness is None, c.sparkling) == (None, a.sweetness is None, a.sparkling)
                return c.color is not None and c.sparkling == a.sparkling   # wines with a colour: rood, droge witte wijn
            if isinstance(a, m.Level):
                return c.classification == a.classification
            if isinstance(a, m.Aroma):   # aromas, not the groups or categories of the wheel
                return c.depth == a.depth
            return True
        return [c.key for c in self.g.nodes.values() if same(c)]

    def ranked(self, qid: str, answer: str, candidates: list[str], country: str | None) -> list[str]:
        """Most plausible first: same colour/parent/kind, then shared neighbours in the graph, closeness on the map,
        similar spelling and the same country. Spelling variants and synonyms of the answer are dropped."""
        a = self.g.nodes[answer]
        taken = self.all_names(answer)
        def ok(c):
            names = self.all_names(c)
            return not names & taken and max(lex(x, y) for x in names for y in taken) < SPELLING_VARIANT
        def score(c):
            n = self.g.nodes[c]
            similar = (isinstance(n, m.Grape) and n.style == a.style
                       or isinstance(n, m.Place) and n.located_in == a.located_in
                       or isinstance(n, m.Style) and n.color == a.color
                       or isinstance(n, m.Level) and n.classification == getattr(a, "classification", None)
                       or isinstance(n, m.Concept) and n.kind == getattr(a, "kind", None))
            km = self.km(answer, c)
            near = math.exp(-km / GEO_KM) if km is not None else 0.0
            spelling = max(0.0, lex(n.name, a.name) - 0.5)
            s = 2 * similar + self.cosine(answer, c) + 0.5 * near + 0.5 * spelling + 0.3 * self.in_country(c, country)
            return (-round(s, 6), digest(qid, c))
        if isinstance(a, m.Place):   # Burgenland as a wrong area in California is fair but silly
            local = [c for c in candidates if self.in_country(c, country)]
            candidates = local if len(local) >= N_DISTRACTORS else candidates
        out = sorted((c for c in candidates if ok(c)), key=score)
        if isinstance(a, m.Style):   # no style next to its part or whole (wit and droge witte wijn)
            out = functools.reduce(lambda kept, c: kept if any(self.nested(c, k) for k in [answer, *kept])
                                   else [*kept, c], out, [])
        return out

    def distractors(self, qid: str, answer: str, candidates: list[str], country: str | None) -> list[str]:
        return self.ranked(qid, answer, candidates, country)[:N_DISTRACTORS]

    def why(self, key: str) -> str:
        """Why a node is a wrong option here: what it does belong to."""
        node = self.g.nodes[key]
        if isinstance(node, m.Place) and node.located_in:
            return f"{cap(self.the(key))} ligt in {self.the(node.located_in)}."
        if getattr(node, "definition", None):
            return f"{cap(node.name)}: {node.definition}"
        # the places it belongs to (not countries); for a place, the grapes
        want = m.Grape if isinstance(node, m.Place) else m.Place
        partners = [k for e in self.g.edges.values() if e.in_scope and key in self.keys(e)
                    for k in self.keys(e) if k != key and isinstance(self.g.nodes[k], want)
                    and not (want is m.Place and self.g.place(k).kind is m.PlaceKind.COUNTRY)]
        if partners:
            return f"{cap(node.name)} hoort bij {join([self.name(k) for k in list(dict.fromkeys(partners))[:3]])}."
        if isinstance(node, m.Grape) and node.style:
            return f"{cap(node.name)} is een {GRAPE_ADJ.get(node.style, '')} druif die hier niet bij hoort.".replace("  ", " ")
        return f"{cap(node.name)} hoort hier niet bij."

    # --- one question ---
    def question(self, qid: str, kind: str, country: str | None, text: str, members: list, exclude: set,
                 pool, explanation: str, nodes: list[str], *, names=None, pick=None, why=None, avoid=(),
                 together: bool = False, exam_term: str = REGIONS, taxonomy: str = "kennis",
                 date_sensitive: bool = False):
        """members: valid answers; one is chosen (sticky). exclude: never a distractor. pool: candidate list, a
        function answer -> candidates, or None for nodes of the same sort. pick: how to choose among candidates.
        why: explanation per distractor. avoid: texts no option may contain (the term a definition is about).
        together: the distractors only work as a pair (sets), so one invalid old distractor re-picks both.
        explanation may be a function of the chosen answer.
        Returns (questions file, question), or None when the question can't be made fairly."""
        # other names of the answer only leak when the options show plain names (not definitions or local names)
        other_names = names is None
        names, pick, why = names or self.name, pick or self.distractors, why or self.why
        old = self.previous.get(qid) if (country or GENERAL) not in self.refresh else None
        by_text = {cap(names(k)): k for k in members}
        answer = by_text.get(old["answer"]) if old else None
        answer = answer or min(members, key=lambda k: digest(qid, k))
        said = {names(answer).lower()} | (self.all_names(answer) if isinstance(answer, str) and other_names else set())
        if any(re.search(rf"\b{re.escape(n)}\b", text.lower()) for n in said):
            return None                                      # the question gives the answer (or a synonym) away
        if any(a.lower() in names(answer).lower() for a in avoid):
            return None                                      # the answer repeats the term it should explain
        pool = pool(answer) if callable(pool) else pool if pool is not None else self.pool(answer)
        candidates = [c for c in pool if c not in exclude and not any(a.lower() in names(c).lower() for a in avoid)
                      and not self.nested(c, answer)]
        texts = {cap(names(c)): c for c in reversed(candidates)}   # same text twice: keep the first candidate
        texts.pop(cap(names(answer)), None)
        # keep every old distractor that is still valid; only the invalid ones are re-picked
        kept = [texts[t["text"]] for t in old["distractors"] if t["text"] in texts][:N_DISTRACTORS] if old else []
        kept = kept[:1] if len(kept) > 1 and self.nested(*kept) else kept
        if together and len(kept) < N_DISTRACTORS:
            kept = []
        new = pick(qid, answer, [c for c in texts.values() if c not in kept and not any(self.nested(c, k) for k in kept)],
                   country) if len(kept) < N_DISTRACTORS else []
        picked = kept + new[:N_DISTRACTORS - len(kept)]
        if len(picked) < N_DISTRACTORS:
            return None
        explanation = explanation(answer) if callable(explanation) else explanation
        q = {"id": qid, "kind": kind, "exam_term": exam_term, "taxonomy": taxonomy,
             "topic": self.topic([n for n in nodes if n in self.g.nodes], country), "question": text,
             "answer": cap(names(answer)),
             "distractors": [{"text": cap(names(c)), "explanation": why(c)} for c in picked],
             "explanation": explanation, "date_sensitive": date_sensitive, "nodes": list(dict.fromkeys(nodes))}
        q["version"] = digest(q["question"], q["answer"])[:8]
        q = {k: q[k] for k in KEY_ORDER}
        check(q)
        return country or GENERAL, q

    def set_question(self, qid, kind, country, text, members, exclude, wrong, explanation, nodes, all_wrong=False,
                     areas=(), **meta):
        """Answer: SET_SIZE members of the fact. Each wrong set keeps one different true member, shares one wrong
        member with the other wrong set and fills up with its own wrong members ({A, B}: {A, w} and {B, w}). Then every
        option holds members that appear equally often, so counting members gives nothing away (one-swap sets do:
        the answer is exactly the members seen twice). all_wrong: the wrong sets hold only wrong members, no overlap."""
        if len(members) < 2:
            return None
        size = min(len(members), SET_SIZE)
        wrong = [w for w in wrong if w not in exclude and w not in members and not any(self.nested(w, k) for k in members)]
        if all_wrong and areas:   # no true member at all claims "none of these grow here": only far-away values
            wrong = [w for w in wrong if w in set(self.outliers(areas, wrong, None))]
        answers = [tuple(sorted(c)) for c in combinations(sorted(members), size)]
        keep = 0 if all_wrong else 1   # true members per wrong set
        pool = lambda ans: [tuple(sorted(t + w)) for t in combinations(ans, keep)
                            for w in combinations(wrong, size - keep)]
        first_wrong = lambda c: next(x for x in c if x not in members)

        def pick(qid, ans, cands, country):
            rank = self.ranked(qid, ans[0], wrong, country)
            if all_wrong:
                out = [rank[:size], rank[size:2 * size]]
            else:
                t1, t2 = sorted(ans, key=lambda k: digest(qid, k))[:2]
                shared, rest = rank[:1], rank[1:]
                out = [[t1, *shared, *rest[:size - 2]], [t2, *shared, *rest[size - 2:2 * size - 4]]]
            out = [tuple(sorted(c)) for c in out if len(c) == size]
            return out if all(c in cands for c in out) else []

        return self.question(qid, kind, country, text, answers, set(), pool, explanation, nodes,
                             names=self.names, pick=pick, why=lambda c: self.why(first_wrong(c)), together=True, **meta)

    def pair_question(self, qid, kind, country, text, edge, t: Template, explanation, nodes):
        """Answer: (left, right) from this edge. Distractors: rows made of lefts and rights of other edges of the
        same type that don't belong together, each with a left and a right not used elsewhere in the question."""
        def values(e, role):
            return [k for k in e.roles.get(role, ()) if self.g.nodes[k].in_scope
                    and (t.factor_kind is None or role != t.ask or self.g.nodes[k].kind == t.factor_kind)]
        same = [e for e in self.g.edges.values() if type(e) is type(edge) and e.in_scope
                and all(r in e.roles for r in t.needs) and values(e, t.ask)]
        lefts = list(dict.fromkeys(k for e in same for k in values(e, t.pair)))
        rights = list(dict.fromkeys(k for e in same for k in values(e, t.ask)))
        # a row whose area names its value (Muscat de Rivesaltes – muscat) gives itself away
        answers = [(a, b) for a in values(edge, t.pair) for b in values(edge, t.ask)
                   if not any(re.search(rf"\b{re.escape(n)}\b", self.name(a).lower()) for n in self.all_names(b))]
        if not answers or len(lefts) < 1 + N_DISTRACTORS:
            return None
        partner_map: dict[str, list[str]] = {}
        for e in self.g.edges.values():
            for b in e.roles.get(t.ask, ()):
                partner_map.setdefault(b, []).extend(e.roles.get(t.pair, ()))
        partners = lambda b: partner_map.get(b, [])
        # true for a, a place in it or its region; a value that reads the same as b counts as b
        def linked(a, b):   # the same for every question of this template: cached on the generator
            if (t.kind, a, b) not in self._linked:
                self._linked[t.kind, a, b] = (any(self.related(k, a) for x in {b} | self.similar({b}) for k in partners(x))
                    or b in self.country_grapes([a]) or b in self.not_wrong_here([a], [b]))
            return self._linked[t.kind, a, b]
        pool = lambda ans: [(a, b) for a in lefts for b in rights if a != ans[0] and b != ans[1] and not linked(a, b)]

        def pick(qid, ans, cands, country):
            out, used = [], {ans[0], ans[1]}
            for a, b in sorted(cands, key=lambda c: (not self.in_country(c[0], country), digest(qid, *c))):
                if len(out) == N_DISTRACTORS:
                    break
                if a in used or b in used:
                    continue
                # an area that contains or lies in another area of the question shares its facts (Niederösterreich
                # next to the Kremstal), so it never makes a wrong row
                nested = any(self.related(a, x) or self.related(x, a) for x in used
                             if isinstance(self.g.nodes[x], m.Place))
                if t.factor_kind == "soil" and (self.big(a) or not self.outliers([a], [b], None)):
                    continue   # a big region's soils are never all listed; a soil from next door may grow here too
                if a not in used and b not in used and not nested:
                    out.append((a, b))
                    used |= {a, b}
            return out[:N_DISTRACTORS]

        def why(ab):
            where = list(dict.fromkeys(partners(ab[1])))
            return (f"{cap(self.name(ab[1]))} hoort bij {join([self.name(k) for k in where[:3]])}, niet bij {self.name(ab[0])}."
                    if where else f"{cap(self.name(ab[1]))} hoort niet bij {self.name(ab[0])}.")

        row = lambda ab: f"{cap(self.name(ab[0]))} – {self.name(ab[1])}"
        return self.question(qid, kind, country, text, answers, set(), pool, explanation, nodes, names=row, pick=pick,
                             why=why, exam_term=t.exam_term, taxonomy=t.taxonomy)

    def whole_question(self, qid, kind, country, text, edge, t: Template, members, exclude, pool, nodes):
        """Answer: all members as one option ("Een ligging recht op het zuiden en grote temperatuurverschillen").
        Distractors: the fact's misconceptions first, then other values of the pool role."""
        answer = tuple(sorted(members))
        # wrong causes from other facts can be physically true as well: only the fact's misconceptions are wrong
        texts = {("misconception", s.rstrip(".")) for s in edge.misconceptions}
        if len(texts) < N_DISTRACTORS:
            return None
        wrong = []
        label = lambda c: c[1] if c[0] == "misconception" else cap(join([self.the(k) for k in c]))
        # as many causes per wrong option as in the answer, or the one option with two causes is the answer
        size = len(answer)
        combos = [tuple(sorted(c)) for c in combinations(wrong, size)]

        def pick(qid, ans, cands, country):
            mis = sorted((c for c in cands if c[0] == "misconception"), key=lambda c: digest(qid, *c))
            rank = {k: i for i, k in enumerate(self.ranked(qid, ans[0], wrong, country))}
            out, used = [], set()
            for c in sorted((c for c in cands if c[0] != "misconception" and all(k in rank for k in c)),
                            key=lambda c: (sum(rank[k] for k in c), digest(qid, *c))):
                if not used & set(c):   # a cause in both wrong options would single out the answer
                    out.append(c)
                    used |= set(c)
            return (mis + out)[:N_DISTRACTORS]

        why = lambda c: ("Dit is een veelgemaakte denkfout." if c[0] == "misconception"
                         else " ".join(self.why(k) for k in c))
        return self.question(qid, kind, country, text, [answer], set(), [*texts, *combos],
                             edge.explanation, nodes, names=label, pick=pick, why=why,
                             exam_term=edge.exam_term or t.exam_term, taxonomy=t.taxonomy)

    # --- question sources ---
    def from_templates(self):
        for t in TEMPLATES:
            for edge in self.g.edges.values():
                roles = edge.roles
                if (type(edge) is not t.edge or not edge.in_scope or t.ask not in roles
                        or any(r not in roles for r in t.needs) or any(r in roles for r in t.without)):
                    continue
                members = [k for k in roles[t.ask] if self.g.nodes[k].in_scope
                           and (t.factor_kind is None or self.g.nodes[k].kind == t.factor_kind)
                           # a grape named in the wine (Trebbiano d'Abruzzo) gives itself away
                           and not any(self.words(self.name(w)) & self.words(*self.all_names(k)) for w in roles.get("wine", ()))]
                given = {r: ks for r, ks in roles.items() if r != t.ask}
                if not members or not all(self.g.nodes[k].in_scope for ks in given.values() for k in ks):
                    continue
                aromas = t.aroma_text and all(isinstance(self.g.nodes[k], m.Aroma) for k in roles.get("effect", ()))
                text = (t.aroma_text if aromas else t.text).format(**self.fill(given))
                qid, country = f"{t.kind}:{edge.id}", self.g.country(edge.id)
                nodes = [edge.id, *self.keys(edge)]
                meta = {"exam_term": edge.exam_term or t.exam_term, "taxonomy": t.taxonomy,
                        "date_sensitive": edge.date_sensitive}
                if t.form == "pair":
                    yield self.pair_question(qid, t.kind, country, text, edge, t, edge.explanation, nodes)
                    continue
                right = self.also_correct(edge, t.ask, given, t.superlative)
                exclude = right | self.similar(right)
                if t.unique and any(   # a reverse question is only fair when the given node has one place
                        isinstance(self.g.nodes[k], m.Place)
                        and not any(self.related(k, a) or self.related(a, k) for a in members)
                        for e in self.g.edges.values() if e.in_scope and set(e.roles.get(t.unique, ())) & set(given[t.unique])
                        for k in self.keys(e)):
                    continue
                if t.single and len(members) > 1:   # the fact itself lists several: asked in the not and set forms
                    continue
                pool = None
                if t.pool_role:   # e.g. all effects; fall back to nodes of the same sort when there are too few
                    # a general question takes them from general facts of its own topic: an effect of a local fact
                    # (rondere en zachtere wijn) may well hold in general too, one of winemaking is silly for terraces
                    # (aroma effects: from aroma facts in every file, a non-aroma next to vanille gives it away)
                    general = lambda e: not any(isinstance(self.g.nodes[k], m.Place) for k in self.keys(e))
                    aromatic = lambda e: all(isinstance(self.g.nodes[k], m.Aroma) for k in e.roles.get("effect", ()))
                    like = lambda e: aromatic(e) if aromas else self.g.country(e.id) == country
                    pool = list(dict.fromkeys(k for e in self.g.edges.values() if type(e) is type(edge) and e.in_scope
                                              and not (general(edge) and not (general(e) and like(e)))
                                              for k in e.roles.get(t.pool_role, ())))
                    if len(set(pool) - exclude) < N_DISTRACTORS:
                        pool = None
                if "within" in given and isinstance(self.g.nodes[members[0]], m.Place):
                    # "the most important area of the Steiermark": only places inside it are fair wrong options
                    inside = {p.key for w in given["within"] for p in self.g.descendants(w)}
                    pool = [c for c in (pool or self.pool(members[0])) if c in inside]
                if (t.form == "not" or t.all_wrong) and t.factor_kind == "soil" and any(
                        self.big(a) for a in given.get("area", ())):
                    continue   # absence of a soil is only fair for a small area
                if t.form == "not":   # true options: every stated value of this kind here or in a related place
                    stated = [k for k in right if isinstance(self.g.nodes[k], m.Factor)
                              and self.g.nodes[k].kind == t.factor_kind and self.g.nodes[k].in_scope]
                    if len(members) < 2 or len(stated) < N_DISTRACTORS:
                        continue
                    where = join([self.the(k) for k in given.get("area", ())])
                    wrong = self.outliers(given.get("area", ()), [c for c in self.pool(stated[0]) if c not in exclude], None)
                    # a value of several places reads as a real option; a very local one (albariza) is too easy
                    wrong = [w for w in wrong if len(self.places_of.get(w, ())) > 1] or wrong
                    if not wrong:
                        continue
                    say = lambda k, verdict, where=where: f"{cap(self.name(k))}: dit klopt {verdict} voor {where}."
                    yield self.question(qid, t.kind, country, text, wrong, set(), stated,
                                        lambda a, say=say, e=edge: f"{say(a, 'niet')} {e.explanation}", nodes,
                                        pick=pick_any,
                                        why=lambda k, say=say: say(k, "wel"), **meta)
                elif t.form == "whole":
                    yield self.whole_question(qid, t.kind, country, text, edge, t, members, exclude,
                                              pool or self.pool(members[0]), nodes)
                elif t.form == "set":
                    wrong = pool or list(dict.fromkeys(c for k in members for c in self.pool(k)))
                    yield self.set_question(qid, t.kind, country, text, members, exclude, wrong, edge.explanation,
                                            nodes, all_wrong=t.all_wrong, areas=given.get("area", ()), **meta)
                else:
                    hand = [x for x in edge.distractors if type(self.g.nodes[x]) is type(self.g.nodes[members[0]])]
                    if hand:   # hand-picked distractors of the fact go first while they are valid, best ranked first
                        pool = [*hand, *(pool or self.pool(members[0]))]
                        best = lambda qid, a, cands, c, hand=hand: (
                            self.ranked(qid, a, [x for x in hand if x in cands], c)
                            + self.ranked(qid, a, [x for x in cands if x not in hand], c))[:N_DISTRACTORS]
                    else:
                        best = None
                    yield self.question(qid, t.kind, country, text, members, exclude, pool, edge.explanation, nodes,
                                        pick=best, **meta)

    def fill(self, given: dict[str, tuple[str, ...]]) -> dict[str, str]:
        fill = {r: join([self.the(k) for k in ks]) for r, ks in given.items()}
        plural = any(len(ks) > 1 for ks in given.values())
        fill |= {"is": "zijn" if plural else "is", "wordt": "worden" if plural else "wordt",
                 "ontstaat": "ontstaan" if plural else "ontstaat"}
        fill |= {f"{r}_name": join([self.name(k) for k in ks]) for r, ks in given.items()}
        fill |= {f"in_{r}": join([self.in_(k) for k in ks]) for r, ks in given.items()}
        if "style" in given:
            color = self.g.style(given["style"][0]).color
            fill |= {"style_grape": GRAPE_ADJ.get(color, ""), "style_wine": WINE.get(color, "")}
        return fill

    def from_statements(self):
        """"Welke bewering over X is juist?": one true sentence from a fact about X; the wrong ones take another
        fact about X and put in a value that is wrong there. Misconceptions of X's facts go first."""
        by_area: dict[str, list] = {}
        for t in TEMPLATES:
            if not t.statement:
                continue
            for edge in self.g.edges.values():
                if (type(edge) is not t.edge or not edge.in_scope or len(edge.roles.get("area", ())) != 1
                        or any(r not in edge.roles for r in t.needs) or any(r in edge.roles for r in t.without)):
                    continue
                area = edge.roles["area"][0]
                given = {r: ks for r, ks in edge.roles.items() if r != t.ask}
                values = [k for k in edge.roles[t.ask] if t.factor_kind is None or self.g.nodes[k].kind == t.factor_kind]
                if values and self.g.nodes[area].in_scope:
                    by_area.setdefault(area, []).append((t, edge, given, values))
        for area, facts in by_area.items():
            sentence, source, true, false = {}, {}, [], []
            for t, edge, given, values in facts:
                fill = self.fill(given)
                say = lambda v, t=t, fill=fill: cap(t.statement.format(**fill, ask=self.the(v)))
                exclude = self.also_correct(edge, t.ask, given, t.superlative)
                exclude |= self.similar(exclude)
                for v in values:
                    key = (t.kind, edge.id, v)
                    sentence[key], source[key] = say(v), edge
                    true.append(key)
                wrong = [c for c in self.pool(values[0]) if c not in exclude]
                if t.factor_kind == "soil":   # as in soil rows: only a small area, only soils placed far away
                    wrong = [] if self.big(area) else self.outliers([area], wrong, None)
                for w in self.ranked(f"statement:{area}", values[0], wrong, self.g.country(edge.id))[:4]:
                    key = (t.kind, edge.id, w)
                    sentence[key], source[key] = say(w), edge
                    false.append(key)
                for i, text in enumerate(edge.misconceptions):
                    key = ("misconception", edge.id, str(i))
                    sentence[key], source[key] = cap(text), edge
                    false.insert(0, key)
            if len({k[1] for k in true}) < 1 or len(false) < N_DISTRACTORS:
                continue

            def pick(qid, ans, cands, country):   # misconceptions first, then wrong values from different facts
                out, used = [], {ans[1]}
                for c in sorted(cands, key=lambda c: (c[0] != "misconception", digest(qid, *c))):
                    if any(self.nested(c[2], o[2]) for o in [ans, *out]):
                        continue   # zoete and edelzoete witte wijn in two statements
                    if c[1] not in used or c[0] == "misconception":
                        out.append(c)
                        used.add(c[1])
                return out[:N_DISTRACTORS]

            why = lambda c: f"Onjuist. {source[c].explanation}"
            nodes = [area, *dict.fromkeys(e.id for _, e, _, _ in facts)]
            yield self.question(f"statement:{area}", "statement", self.g.country(area),
                                f"Welke bewering over {self.the(area)} is juist?", true, set(), false,
                                lambda k: source[k].explanation, nodes, names=lambda k: sentence[k], pick=pick, why=why, taxonomy="inzicht")

    def from_causes(self):
        """Cause chains: A leads to B, B leads to C in the same place. Wrong options swap A and B, or B and C (another
        cause in front can be physically true as well)."""
        causation = [e for e in self.g.edges.values() if isinstance(e, m.Causation) and e.in_scope]
        for e1 in causation:
            for e2 in causation:
                ctx = e1.roles.get("context")
                if e1 is e2 or ctx != e2.roles.get("context") or not set(e1.roles["effect"]) & set(e2.roles["cause"]):
                    continue
                a, c = e1.roles["cause"][0], e2.roles["effect"][0]
                b = next(k for k in e1.roles["effect"] if k in e2.roles["cause"])
                if not all(self.g.nodes[k].in_scope for k in (a, b, c, *(ctx or ()))):
                    continue
                # two effects of one cause (veel zon, goede afwatering) or two causes of one effect side by side
                # read as a chain that is partly true
                if c in e1.roles["effect"] or a in e2.roles["cause"]:
                    continue
                say = lambda x: " → ".join([cap(self.name(x[0])), self.name(x[1]), self.name(x[2])])
                where = f" {self.in_(ctx[0])}" if ctx else ""

                def why(x, a=a, b=b):
                    return "De volgorde is andersom." if x[0] == b else f"{cap(self.the(x[2]))} komt vóór {self.the(x[1])}."

                yield self.question(f"chain:{e1.id}+{e2.id}", "chain", self.g.country(e1.id),
                                    f"Welke keten van oorzaak en gevolg leidt{where} tot {self.the(c)}?", [(a, b, c)], set(),
                                    [(b, a, c), (a, c, b)], f"{e1.explanation} {e2.explanation}",
                                    [e1.id, e2.id, a, b, c, *(ctx or ())], names=say,
                                    pick=lambda qid, ans, cands, country, b=b: sorted(   # the swapped order first
                                        cands, key=lambda x: (x[0] != b, digest(qid, *x)))[:N_DISTRACTORS],
                                    why=why, exam_term=e1.exam_term or CLIMATE, taxonomy="inzicht")

    def order_question(self, qid, kind, country, text, ordered: list[str], explanation, nodes, **meta):
        """Order as one option ("Spätlese, Auslese, ..."); each wrong option swaps two neighbours."""
        swaps = [tuple(ordered[:i] + [ordered[i + 1], ordered[i]] + ordered[i + 2:]) for i in range(len(ordered) - 1)]
        label = lambda o: ", ".join([cap(self.name(o[0])), *(self.name(k) for k in o[1:])])
        def why(o):
            i = next(i for i, (x, y) in enumerate(zip(o, ordered)) if x != y)
            return f"{cap(self.name(ordered[i]))} komt vóór {self.name(ordered[i + 1])}."
        return self.question(qid, kind, country, text, [tuple(ordered)], set(), swaps, explanation, nodes, names=label,
                             pick=lambda qid, ans, cands, c: sorted(cands, key=lambda o: digest(qid, *o))[:N_DISTRACTORS],
                             why=why, **meta)

    def from_structure(self):
        # a place whose name gives its region away (Südsteiermark, Mâcon-Villages, Languedoc) is never the answer of
        # a "which region / which area" question (as a wrong option it's fine)
        named = lambda p: bool(p.located_in) and self.named(p.key, p.located_in)
        places = [n for n in self.g.nodes.values() if isinstance(n, m.Place)]
        for p in places:   # in which region does this area lie (not asked when the parent is the country)
            parent = p.located_in and self.g.place(p.located_in)
            if not p.in_scope or not parent or parent.kind is m.PlaceKind.COUNTRY or named(p):
                continue
            siblings = [x.key for x in places if x.kind is parent.kind and x.key != parent.key]
            # a region spreading around the parent may well hold this place too (Bordeaux in Zuidwest-Frankrijk)
            exclude = set(self.g.ancestors(p.key)) | {x for x in siblings if self.overlaps(parent.key, x)}
            yield self.question(f"located-in:{p.key}", "located-in", self.g.country(p.key),
                                f"In welke regio ligt {self.the(p.key)}?", [parent.key], exclude,
                                siblings, f"{cap(self.the(p.key))} ligt in {self.the(parent.key)}.", [p.key, parent.key],
                                why=lambda k, child=p.key: f"{cap(self.the(child))} ligt niet in {self.the(k)}.")
        def not_outside(p):
            """Never a wrong area for p: p itself, places in it or around it, and places that lie in a region around p
            but are no part of it like p (Côtes du Rhône spans the whole Rhône, so also the Noordelijke Rhône; the
            Zuidelijke Rhône is a part like the Noordelijke and lies outside it)."""
            line = [p.key, *self.g.ancestors(p.key)]
            part = {a: self.g.place(c).kind for c, a in zip(line, line[1:])
                    if self.g.place(a).kind is not m.PlaceKind.COUNTRY}
            return (set(line) | {c.key for c in self.g.descendants(p.key)}
                    | {x.key for x in places if x.located_in in part and x.kind is not part[x.located_in]})
        for p in places:   # which of these areas lies in this region (exam: region -> subregions)
            children = [c.key for c in self.g.children(p.key) if c.in_scope and not named(c)]
            if not children or p.kind is m.PlaceKind.COUNTRY:
                continue
            others = [x.key for x in places if x.kind is self.g.place(children[0]).kind]
            yield self.question(f"contains:{p.key}", "contains", self.g.country(p.key),
                                f"Welk gebied ligt in {self.the(p.key)}?", children, not_outside(p), others,
                                f"In {self.the(p.key)} liggen onder meer {join([self.name(c) for c in children])}.",
                                [p.key, *children])
        for p in places:   # all areas of a region (exam: "Hoe heten de drie subregio's van Rioja?")
            children = [c.key for c in self.g.children(p.key) if c.in_scope and not named(c)]
            if len(children) < 2 or p.kind is m.PlaceKind.COUNTRY:
                continue
            others = [x.key for x in places if x.kind is self.g.place(children[0]).kind]
            yield self.set_question(f"contains-all:{p.key}", "contains-all", self.g.country(p.key),
                                    f"Welke gebieden liggen in {self.the(p.key)}?", children, not_outside(p), others,
                                    f"In {self.the(p.key)} liggen onder meer {join([self.name(c) for c in children])}.",
                                    [p.key, *children])
        for p in places:   # largest by vineyard area among the children of a place (only the largest: 2nd/3rd is
                           # too detailed)
            sized = sorted((c for c in self.g.children(p.key) if c.hectares), key=lambda c: -c.hectares)
            if len(sized) < 1 + N_DISTRACTORS:
                continue
            figures = join([f"{c.name} {c.hectares:,.0f} ha".replace(",", ".") for c in sized])
            keys = [c.key for c in sized]
            hectares = lambda k: f"{cap(self.name(k))}: {self.g.place(k).hectares:,.0f} ha.".replace(",", ".")
            # "of these": children without a figure (Weinviertel) may be larger, so only compare the options
            yield self.question(f"largest:{p.key}", "largest", self.g.country(p.key),
                                f"Welk van deze gebieden in {self.the(p.key)} heeft de meeste wijngaarden?", [keys[0]],
                                set(), keys, f"Wijngaardoppervlakte: {figures}.", [p.key, *keys], why=hectares,
                                date_sensitive=True)
        for p in places:   # northernmost / southernmost of the areas in a place (exam: "waar in het land ...")
            # an island far off the coast (Madeira) makes north/south trivial
            located = [c for c in self.g.children(p.key) if c.in_scope and c.lat is not None
                       and c.kind is not m.PlaceKind.ISLAND]
            # compare like with like: the most common kind only (not subregions next to an appellation)
            kinds = [c.kind for c in located]
            located = [c for c in located if c.kind is max(kinds, key=lambda k: (kinds.count(k), k.value))] if kinds else []
            for word, sign in (("noordelijkst", 1), ("zuidelijkst", -1)):
                if len(located) < 1 + N_DISTRACTORS:
                    break
                top = max(located, key=lambda c: sign * c.lat)
                # the direction must be the main difference: more north-south than east-west between the options
                sideways = lambda c, top=top: abs(c.lon - top.lon) * math.cos(math.radians(top.lat))
                others = [c.key for c in located if sign * (top.lat - c.lat) >= MIN_LAT_GAP
                          and c.lon is not None and sideways(c) <= sign * (top.lat - c.lat)]
                yield self.question(f"{word}:{p.key}", word, self.g.country(p.key),
                                    f"Welk van deze gebieden {self.in_(p.key)} ligt het {word}?", [top.key], set(),
                                    others, f"{cap(self.the(top.key))} ligt het {word} van deze gebieden.",
                                    [p.key, *(c.key for c in located)],
                                    why=lambda k, top=top.key, other="zuidelijker" if sign > 0 else "noordelijker":
                                        f"{cap(self.the(k))} ligt {other} dan {self.the(top)}.")
        levels = [n for n in self.g.nodes.values() if isinstance(n, m.Level) and n.rank is not None]
        for cls in dict.fromkeys(lv.classification for lv in levels):   # levels of a classification
            ranked = sorted((lv for lv in levels if lv.classification == cls), key=lambda lv: lv.rank)
            if len(ranked) < 1 + N_DISTRACTORS:
                continue
            order = f"Van laag naar hoog: {join([lv.name for lv in ranked])}."
            keys = [lv.key for lv in ranked]
            step = lambda k, n=len(ranked): f"{cap(self.name(k))} is trap {self.g.nodes[k].rank} van {n}."
            yield self.question(f"highest:{cls}", "highest", self.g.country(cls),
                                f"Wat is de hoogste trap van {self.the(cls)}?", [keys[-1]], set(), keys, order,
                                [cls, *keys], exam_term=LABELS,
                                why=lambda k, top=keys[-1]: f"{cap(self.name(k))} is een lagere trap dan {self.name(top)}.")
            yield self.order_question(f"order:{cls}", "order", self.g.country(cls),
                                      f"In welke regel staan de trappen van {self.the(cls)} van laag naar hoog?", keys, order,
                                      [cls, *keys], exam_term=LABELS)
            for below, level in zip(ranked, ranked[1:]):   # the level directly below
                # one wrong level above and one further below: only-above options would give the lowest one away
                up = [lv.key for lv in ranked if lv.rank > level.rank] or [level.key]
                down = [lv.key for lv in ranked if lv.rank < below.rank]
                if not down:
                    continue
                yield self.question(f"below:{level.key}", "below", self.g.country(level.key),
                                    f"Welke trap komt direct onder {level.name}?", [below.key], set(),
                                    up + down, order, [cls, level.key, below.key], exam_term=LABELS, why=step,
                                    pick=lambda qid, a, cands, c, up=up, down=down: [
                                        min((k for k in ks if k in cands), key=lambda k: digest(qid, k))
                                        for ks in (up, down) if any(k in cands for k in ks)])
        steps = [n for n in self.g.nodes.values() if isinstance(n, m.Concept) and n.sequence and n.in_scope]
        for seq in dict.fromkeys(n.sequence for n in steps):   # steps of a process (traditional method)
            keys = [n.key for n in sorted((n for n in steps if n.sequence == seq), key=lambda n: n.rank)]
            if len(keys) >= 1 + N_DISTRACTORS:
                yield self.order_question(f"order:{seq}", "order", self.g.country(seq),
                                          f"In welke regel staan de stappen van {self.the(seq)} in de goede volgorde?",
                                          keys, f"De volgorde: {join([self.name(k) for k in keys])}.", [seq, *keys],
                                          exam_term=self.term_of(seq))
        members: dict[str, list[str]] = {}   # group -> its member concepts
        for n in self.g.nodes.values():
            if isinstance(n, m.Concept) and n.group and n.in_scope:
                members.setdefault(n.group, []).append(n.key)
        kinds = {g: {self.g.nodes[k].kind for k in ks} for g, ks in members.items()}
        for grp, mine in members.items():   # which concept belongs to a group; closed groups also NOT and all-of
            group = self.g.nodes[grp]
            # wrong options: members of sibling groups (whose members are of the same kind: fungal diseases / pests)
            outside = [k for g, ks in members.items() if g != grp and kinds[g] & kinds[grp] for k in ks]
            say = lambda k: f"{cap(self.name(k))} hoort bij {self.the(self.g.nodes[k].group)}."
            explanation = f"Bij {self.the(grp)} {'hoort' if len(mine) == 1 else 'horen'} {join([self.name(k) for k in mine])}."
            meta = {"exam_term": self.term_of(mine[0])}
            yield self.question(f"group:{grp}", "group", self.g.country(grp), f"Wat hoort bij {self.the(grp)}?", mine,
                                set(), outside, explanation, [grp, *mine], why=say, **meta)
            if not group.closed or not outside:
                continue
            yield self.question(f"group-not:{grp}", "group-not", self.g.country(grp),
                                f"Wat hoort NIET bij {self.the(grp)}?", outside, set(), mine,
                                lambda a: f"{say(a)} {explanation}", [grp, *mine], why=say,
                                pick=pick_any,
                                **meta)
            yield self.set_question(f"group-all:{grp}", "group-all", self.g.country(grp),
                                    f"Wat hoort allemaal bij {self.the(grp)}?", mine, set(), outside, explanation,
                                    [grp, *mine], **meta)
        zone_of: dict[str, dict[str, m.Edge]] = {}   # zone -> member area -> its ZoneMember edge
        for e in self.g.edges.values():
            if isinstance(e, m.ZoneMember) and e.in_scope:
                for z in e.roles["zone"]:
                    zone_of.setdefault(z, {}).update({a: e for a in e.roles["area"] if self.g.nodes[a].in_scope})
        for s in self.g.edges.values():   # zone sets: which zone; closed sets also which area, NOT and all-of
            if not isinstance(s, m.ZoneSet) or not s.in_scope:
                continue
            country, zones, area = self.g.country(s.id), s.roles["zone"], s.roles["area"][0]
            where = {a: z for z in zones for a in zone_of.get(z, {})}
            for z in zones:
                inside = zone_of.get(z, {})
                for a, e in inside.items():
                    yield self.question(f"zone:{s.id}:{a}", "zone", country,
                                        f"In welk deel van {self.the(area)} ligt {self.the(a)}?", [z],
                                        set(), [x for x in zones if x != z], e.explanation, [s.id, e.id, a, *zones],
                                        why=lambda k, a=a: f"{cap(self.the(a))} ligt niet {self.in_(k)}.")
                outside = [a for a in where if a not in inside]
                if not s.closed or not inside or not outside:
                    continue
                # the fact's own sentence: "De Verenigde Staten liggen ..." (a generated "ligt" gets plurals wrong)
                say = lambda k, where=where: zone_of[where[k]][k].explanation
                nodes = [s.id, *dict.fromkeys(zone_of[z][a].id for a in inside), z]
                yield self.question(f"zone-member:{z}", "zone-member", country, f"Welk gebied {self.in_(area)} ligt {self.in_(z)}?",
                                    list(inside), set(), outside, lambda a, say=say: f"{say(a)} {s.explanation}", nodes,
                                    why=say)
                if len(zones) > 2:   # with two zones, NOT in one is the same question as which area lies in the other
                    yield self.question(f"zone-not:{z}", "zone-not", country, f"Welk gebied {self.in_(area)} ligt NIET {self.in_(z)}?",
                                        outside, set(), list(inside), lambda a, say=say: f"{say(a)} {s.explanation}", nodes,
                                        pick=pick_any, why=say)
                if any(self.g.place(a).kind is m.PlaceKind.COUNTRY for a in inside):
                    continue   # "which countries lie on the northern hemisphere" lists the world: trivial, no all-of
                yield self.set_question(f"zone-all:{z}", "zone-all", country, f"Welke gebieden {self.in_(area)} liggen {self.in_(z)}?",
                                        list(inside), set(), outside, " ".join(dict.fromkeys(
                                            zone_of[z][a].explanation for a in inside)), nodes)
        holders: dict[str, dict[str, m.Edge]] = {}   # level -> subject -> its LevelOf edge (Mouton has its own edge)
        for e in self.g.edges.values():
            if isinstance(e, m.LevelOf) and e.in_scope:
                for lv in e.roles["level"]:
                    holders.setdefault(lv, {}).update({k: e for k in e.roles.get("wine", ()) if self.g.nodes[k].in_scope})
        held_by = {k: lv for lv, h in holders.items() for k in h}
        # every LevelOf, out of scope too: Cheval Blanc holds Saint-Émilion Premier Grand Cru Classé, so it is never a
        # wrong option for the 1855 Premier Grand Cru Classé
        alike = lambda level: {k for e in self.g.edges.values() if isinstance(e, m.LevelOf)
                               and any(re.search(rf"\b{re.escape(level.name)}\b", self.name(x), re.I) for x in e.roles["level"])
                               for k in e.roles.get("wine", ()) if isinstance(self.g.nodes[k], m.Producer)}
        word = {m.Producer: ("Welk château", "Welke châteaus"), m.Place: ("Welk gebied", "Welke gebieden")}
        for lv, held in holders.items():
            if not held:
                continue
            level = self.g.nodes[lv]
            cls = level.classification
            levels = [n for n in self.g.nodes.values() if isinstance(n, m.Level) and n.classification == cls]
            subjects = {k: lv2 for lv2 in holders if self.g.nodes[lv2].classification == cls for k in holders[lv2]}
            # a château class sits on top of the appellation pyramid (Latour's wine is also a Pauillac): for a
            # château only the levels above every level a place holds are wrong, for a place only those up to there
            top = max((self.g.nodes[subjects[k]].rank or 0 for k in subjects if isinstance(self.g.nodes[k], m.Place)),
                      default=None)
            split = top is not None and any(isinstance(self.g.nodes[k], m.Producer) for k in subjects)
            in_cls, called = f"in {self.the(cls)}", cap(level.name)   # as the options write it
            kind_why = lambda k, cls=cls: (f"{cap(self.name(k))} is een andere klasse; die hoort bij "
                                           f"{join([self.name(x) for x in list(holders[k])[:3]])}." if holders.get(k)
                                           else f"{cap(self.name(k))} is een andere trap van {self.the(cls)}.")
            for k, e in held.items():   # which class has this château / area
                producer = isinstance(self.g.nodes[k], m.Producer)
                others = [n.key for n in levels if n.key != lv and (
                    not split or n.rank is not None and (n.rank > top) == producer)]
                yield self.question(f"level:{e.id}:{k}", "level", self.g.country(e.id),
                                    f"Welke klasse heeft {self.the(k)} {in_cls}?", [lv],
                                    {x for x, h in holders.items() if k in h}, others, e.explanation, [e.id, k, lv, cls],
                                    why=kind_why, avoid=[self.name(k)], exam_term=e.exam_term or LABELS,
                                    date_sensitive=e.date_sensitive)
            edges = list({e.id: e for e in held.values()}.values())
            meta = {"exam_term": edges[0].exam_term or LABELS, "date_sensitive": any(e.date_sensitive for e in edges)}
            explanation = " ".join(e.explanation for e in edges)
            nodes = [*(e.id for e in edges), lv, cls]
            # members whose name is in the level's name (gemeente (zoals Pauillac)) would give the answer away
            members = [k for k in held if self.name(k).lower() not in level.name.lower()]
            for cls_type in dict.fromkeys(type(self.g.nodes[k]) for k in members):   # which château has this class
                mine = [k for k in members if isinstance(self.g.nodes[k], cls_type)]
                one, many = word.get(cls_type, ("Welke wijn", "Welke wijnen"))
                same = [k for k in subjects if k not in held and isinstance(self.g.nodes[k], cls_type)]
                # other classifications only for châteaus: a place may hold a like level there (Saint-Émilion is a
                # commune too)
                rest = [k for x, h in holders.items() for k in h if k not in held and k not in same and cls_type is not m.Place
                        and isinstance(self.g.nodes[k], cls_type) and self.in_country(k, self.g.country(lv))]
                exclude = {x for x in [*same, *rest] if any(self.related(x, k) or self.related(k, x) for k in held)}
                exclude |= alike(level)
                # fixed per type, so a level that later gains a place keeps the IDs of its château questions
                suffix = ":producer" if cls_type is m.Producer else ""
                yield self.question(f"level-member:{lv}{suffix}", "level-member", self.g.country(lv),
                                    f"{one} heeft de klasse {called} {in_cls}?", mine, exclude,
                                    same if len(set(same) - exclude) >= N_DISTRACTORS else [*same, *rest],
                                    explanation, nodes + mine, **meta,
                                    why=lambda k: f"{cap(self.name(k))} heeft de klasse {self.name(held_by[k])}.")
                if not any(e.closed for e in edges) or len(mine) < N_DISTRACTORS:
                    continue
                # closed: the edges list every member, so any other node of the same sort lacks this class
                outside = [n.key for n in self.g.nodes.values() if isinstance(n, cls_type) and n.in_scope
                           and n.key not in held and n.key not in alike(level)
                           and (cls_type is not m.Place or n.key in subjects or n.key in rest)]
                say = lambda k, verdict, level=level: f"{cap(self.name(k))} heeft {verdict} de klasse {cap(level.name)}."
                yield self.question(f"level-not:{lv}{suffix}", "level-not", self.g.country(lv),
                                    f"{one} heeft NIET de klasse {called} {in_cls}?", outside, set(), mine,
                                    lambda a, say=say: f"{say(a, 'niet')} {explanation}", nodes,
                                    pick=pick_any,
                                    why=lambda k, say=say: say(k, "wel"), **meta)
                yield self.set_question(f"level-all:{lv}{suffix}", "level-all", self.g.country(lv),
                                        f"{many} hebben de klasse {called} {in_cls}?", mine, set(), outside,
                                        explanation, nodes + mine, **meta)
        defined = [n for n in self.g.nodes.values()
                   if isinstance(n, (m.Concept, m.Level)) and n.definition and n.in_scope]
        # label terms for one sweetness (demi-sec, halbtrocken, feinherb) mean the same: never wrong for each other
        sweetness: dict[str, set] = {}
        for e in self.g.edges.values():
            if isinstance(e, m.LabelTerm):
                for t in e.roles["term"]:
                    sweetness.setdefault(t, set()).update(
                        self.g.style(s).sweetness for s in e.roles.get("style", ()) if self.g.style(s).sweetness)
        for n in defined:  # term -> definition (exam: "Wat is / wat betekent X?")
            same = {d.key for d in defined if sweetness.get(d.key, set()) & sweetness.get(n.key, set())}
            yield self.question(f"definition:{n.key}", "definition", self.g.country(n.key),
                                f"Wat betekent '{n.name}'?", [n.key], same, [d.key for d in defined],
                                f"{n.name}: {n.definition}", [n.key], names=lambda k: self.g.nodes[k].definition,
                                why=lambda k: f"Dat is {self.name(k)}.", avoid=[n.name], exam_term=self.term_of(n.key))
        for grape in self.g.nodes.values():   # local grape names
            if not isinstance(grape, m.Grape):
                continue
            seen = set()   # two local names in one place (cariñena, samsó): the first one is asked
            for syn in grape.synonyms:
                for where in [w for w in syn.where if w not in seen]:
                    seen.add(where)
                    # distractors: other local names first (Morillon, Muskateller), else plain grape names
                    same = [g for g in self.g.nodes.values() if isinstance(g, m.Grape) and g.key != grape.key
                            and g.style == grape.style]
                    others = [g.key for g in same if g.synonyms] or [g.key for g in same]
                    local = {grape.key: syn.name} | {
                        g: next((s.name for s in self.g.nodes[g].synonyms), self.name(g)) for g in others}
                    explanation = f"In {self.the(where)} heet {grape.name} ook {syn.name}."
                    local_why = lambda k, local=local: (f"{cap(local[k])} is een andere naam voor {self.name(k)}."
                                                        if local[k] != self.name(k) else self.why(k))
                    yield self.question(f"synonym:{grape.key}:{where}", "synonym", self.g.country(where),
                                        f"Hoe heet {grape.name} {self.in_(where)}?", [grape.key], set(), others,
                                        explanation, [grape.key, where], names=lambda k, local=local: local[k],
                                        why=local_why, exam_term=GRAPES)
                    # the other way round (exam: "Wat is het synoniem in Frankrijk voor spätburgunder?")
                    yield self.question(f"synonym-of:{grape.key}:{where}", "synonym-of", self.g.country(where),
                                        f"Welke druif heet {self.in_(where)} {syn.name}?", [grape.key], set(),
                                        [g.key for g in same], explanation, [grape.key, where], exam_term=GRAPES,
                                        names=self.name)   # the local name in the question is the point, no leak

    def term_of(self, key: str) -> str:
        """Exam term of a defined term: that of a fact about it in its own file (valse meeldauw: 2b.3), else that of its
        general topic file (wintersnoei: 2a.3), else labels."""
        file = self.g.files.get(key)
        return next((e.exam_term for e in self.g.edges_of(key) if e.exam_term and self.g.files[e.id] == file),
                    GENERAL_TOPICS.get(file, (None, None, (LABELS,)))[2][0])

    def from_measures(self):
        """Measure edges: the value of one subject ("Welke temperatuur hoort bij ...?"; wrong values of other subjects
        of the quantity, never overlapping the right one; too few: no question) and per quantity the subject with the
        highest and the lowest value (computed, like the largest area; only options that don't overlap the answer).
        Months are asked per hemisphere ("Wanneer valt de oogst op het zuidelijk halfrond?"), not per country: that
        would be the same question with the same options."""
        by_quantity: dict[str, list[m.Measure]] = {}
        for e in self.g.edges.values():
            if isinstance(e, m.Measure) and e.in_scope and all(self.g.nodes[k].in_scope for k in self.keys(e)):
                by_quantity.setdefault(e.quantity, []).append(e)
        for quantity, edges in by_quantity.items():
            month, unit = quantity == "month", edges[0].unit
            span = {e.id: (e.low, e.low if e.high is None else e.high) for e in edges}
            apart = lambda a, b: a[1] < b[0] or b[1] < a[0]
            say = (lambda r: "–".join(dict.fromkeys(MONTHS[int(x) - 1] for x in r))) if month else (
                lambda r, unit=unit: f"{dutch(r[0])}{'' if r[0] == r[1] else '–' + dutch(r[1])} {unit}")
            label = lambda e, areas: " ".join([self.the(e.roles["subject"][0]),
                                               *(f"van {WINE.get(self.g.style(s).color) or self.name(s)}" for s in e.roles.get("style", ())),
                                               *(self.in_(a) for a in areas)])
            for e in edges:
                mine, areas = span[e.id], e.roles.get("area", ())
                others = {span[o.id]: o for o in edges if apart(span[o.id], mine)}
                why = lambda r, others=others: f"{say(r)} hoort bij {label(others[r], others[r].roles.get('area', ()))}."
                text = f"Wanneer valt {label(e, areas)}?" if month else f"Welke {QUANTITY[quantity]} hoort bij {label(e, areas)}?"
                yield self.question(f"measure:{e.id}", "measure", self.g.country(e.id), text, [mine], set(),
                                    list(others), e.explanation, [e.id, *self.keys(e)], names=say, why=why,
                                    pick=lambda qid, a, cands, c: sorted(cands, key=lambda r: (abs(r[0] - a[0]), r))[:N_DISTRACTORS],
                                    exam_term=e.exam_term or MAKING, date_sensitive=e.date_sensitive)
            files = [self.g.country(e.id) for e in edges]
            for word, sign in () if month else (("highest", 1), ("lowest", -1)):
                noun = QUANTITY[quantity]
                top = max(edges, key=lambda e: sign * span[e.id][sign > 0])
                below = [e.id for e in edges if (span[e.id][1] < span[top.id][0] if sign > 0
                                                 else span[e.id][0] > span[top.id][1])]
                values = {e.id: f"{cap(label(e, e.roles.get('area', ())))}: {say(span[e.id])}." for e in edges}
                yield self.question(f"measure-{word}:{quantity}", f"measure-{word}", max(files, key=files.count),
                                    f"Waarbij is de {noun} het {'hoogst' if sign > 0 else 'laagst'}?", [top.id], set(),
                                    below, " ".join(values[k] for k in [top.id, *below]),
                                    [k for e in edges for k in (e.id, *self.keys(e))],
                                    names=lambda k: label(self.g.edges[k], self.g.edges[k].roles.get("area", ())),
                                    why=values.get, exam_term=top.exam_term or MAKING,
                                    pick=pick_any)

    def from_aromas(self):
        """HasAroma: "Welk aroma hoort typisch bij sauvignon blanc?" One aroma of the fact. Wrong options are aromas of
        other subjects of the same colour (rozen for sauvignon blanc; another colour only when there are too few, else
        "which one is a white-wine aroma" gives it away), never from a wheel group of any aroma the subject has: unstated
        is not false, a grape that smells of blackberry may well smell of blackcurrant."""
        facts = [e for e in self.g.edges.values() if isinstance(e, m.HasAroma)]
        has: dict[str, set[str]] = {}   # subject -> all its aromas
        for e in facts:
            for s in e.roles["subject"]:
                has.setdefault(s, set()).update(e.roles["aroma"])
        def colours(e):
            styles = e.roles.get("style") or [x for s in e.roles["subject"] for x in
                                              [getattr(self.g.nodes[s], "style", None), *getattr(self.g.nodes[s], "styles", ())] if x]
            return {self.g.style(x).color for x in styles} - {None}
        for e in facts:
            if not e.in_scope or not all(self.g.nodes[k].in_scope for k in self.keys(e)):
                continue
            subjects, mine = e.roles["subject"], set().union(*(has[s] for s in e.roles["subject"]))
            if not colours(e):
                continue   # no colour: no way to tell a fair wrong aroma
            groups = {self.g.nodes[a].parent for a in mine}
            other = [(bool(colours(f) & colours(e)), a) for f in facts if f.in_scope and not set(f.roles["subject"]) & set(subjects)
                     for a in f.roles["aroma"] if a not in mine and self.g.nodes[a].parent not in groups]
            wrong = [a for same, a in other if same]
            if len(set(wrong)) < N_DISTRACTORS:
                wrong += [a for same, a in other if not same]
            where = "".join(f" {self.in_(a)}" for a in e.roles.get("area", ()))
            style = "".join(f" ({self.name(s)})" for s in e.roles.get("style", ()))
            typical = lambda k: f"{cap(self.name(k))} is typisch voor {join([self.name(f.roles['subject'][0]) for f in facts if k in f.roles['aroma']])}."
            yield self.question(f"aroma:{e.id}", "aroma", self.g.country(e.id),
                                f"Welk aroma hoort typisch bij {join([self.the(s) for s in subjects])}{style}{where}?",
                                [a for a in e.roles["aroma"] if self.g.nodes[a].in_scope], set(),
                                list(dict.fromkeys(wrong)), e.explanation, [e.id, *self.keys(e)], why=typical,
                                exam_term=e.exam_term or TASTING, date_sensitive=e.date_sensitive)

    def from_profiles(self):
        """Grape.profile: "Welke druif geeft doorgaans de meeste tannine?" (computed, like the largest area). Only grapes
        scoring at least PROFILE_GAP lower are wrong options; grapes in between are left out, so no contested pairs."""
        grapes = [n for n in self.g.nodes.values() if isinstance(n, m.Grape) and n.in_scope and n.profile]
        for scale, noun in PROFILE.items():
            rated = {g.key: g.profile[scale] for g in grapes if scale in g.profile}
            if not rated:
                continue
            top = max(rated.values())
            best = [k for k, v in rated.items() if v == top]
            files = [self.g.country(k) for k in best]
            yield self.question(f"profile-most:{scale}", "profile-most", max(files, key=files.count),
                                f"Welke druif geeft doorgaans de meeste {noun}?", best, set(),
                                [k for k, v in rated.items() if v <= top - PROFILE_GAP],
                                lambda a, noun=noun: f"{cap(self.name(a))} geeft doorgaans wijn met veel {noun}.",
                                [*best, *rated], exam_term=GRAPES,
                                why=lambda k, noun=noun: f"{cap(self.name(k))} geeft doorgaans duidelijk minder {noun}.")

    def all(self) -> dict[str, list[dict]]:
        files: dict[str, list[dict]] = {}
        for made in [*self.from_templates(), *self.from_statements(), *self.from_causes(), *self.from_structure(),
                     *self.from_measures(), *self.from_aromas(), *self.from_profiles()]:
            if made:
                files.setdefault(made[0], []).append(made[1])
        for qs in files.values():
            qs.sort(key=lambda q: q["id"])
            ids = [q["id"] for q in qs]
            if dupes := {i for i in ids if ids.count(i) > 1}:
                raise ValueError(f"duplicate question id(s): {sorted(dupes)}")
        return files


def read_previous(folder: pathlib.Path) -> dict[str, dict]:
    return {(q := json.loads(line))["id"]: q for path in folder.rglob("*.jsonl")
            for line in path.read_text(encoding="utf-8").splitlines() if line}


def write(files: dict[str, list[dict]], folder: pathlib.Path):
    folder.mkdir(exist_ok=True)
    for stale in {p.relative_to(folder).with_suffix("").as_posix() for p in folder.rglob("*.jsonl")} - set(files):
        (folder / f"{stale}.jsonl").unlink()
    for name, qs in files.items():   # name is the facts folder: "austria" or "france/bordeaux"
        (folder / f"{name}.jsonl").parent.mkdir(parents=True, exist_ok=True)
        (folder / f"{name}.jsonl").write_text("".join(json.dumps(q, ensure_ascii=False) + "\n" for q in qs),
                                              encoding="utf-8")
    index = {name: {q["id"]: q["version"] for q in qs} for name, qs in sorted(files.items())}
    (folder / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--refresh-distractors", nargs="?", const="*", metavar="FILE",
                        help="re-pick distractors and chosen members (all files, or one: austria, france/bordeaux, "
                             "general/viticulture)")
    args = parser.parse_args()
    graph = Graph.load(FACTS)
    previous = read_previous(OUT)
    files = Generator(graph, previous).all()   # first pass only to know the file names for '*'
    refresh = set(files) if args.refresh_distractors == "*" else {args.refresh_distractors} - {None}
    if refresh:
        files = Generator(graph, previous, refresh).all()
    write(files, OUT)
    print(", ".join(f"{name}: {len(qs)}" for name, qs in sorted(files.items())))


if __name__ == "__main__":
    main()
