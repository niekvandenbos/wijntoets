"""Dutch wording: names with their article and preposition, lists, numbers, the topic line, and why a node is a
wrong option."""
import re
from collections.abc import Iterable

from graph.edges import Causation, GrapeSet
from graph.graph import Graph, country_folder
from graph.nodes import Aroma, Concept, Factor, Grape, Level, Place, PlaceKind, Wine

GRAPE_ADJ = {"white": "witte", "red": "blauwe", "rose": "roze"}
WINE = {"white": "witte wijn", "red": "rode wijn", "rose": "rosé"}
MONTHS = ("januari", "februari", "maart", "april", "mei", "juni", "juli", "augustus", "september", "oktober",
          "november", "december")


def cap(s: str) -> str:
    """s with its first letter capitalised (the rest untouched: "Côte de Nuits", not "Côte De Nuits")."""
    return s[:1].upper() + s[1:]


def join(names: list[str]) -> str:
    """A Dutch list: "a", "a en b", "a, b en c"."""
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " en " + names[-1]


def dutch(x: float) -> str:
    """A number as Dutch writes it: 12,5 and 1.500."""
    return f"{x:,g}".translate(str.maketrans(",.", ".,"))


class Words:
    """How questions write nodes: names, articles, prepositions, and which words of a place name give it away."""

    def __init__(self, graph: Graph) -> None:
        self.g = graph
        # a word used only within one area names it (Rhône, Nuits, Rioja); one shared by unrelated places is generic
        # (côte, saint, valley)
        holders: dict[str, set[str]] = {}
        for n in graph.nodes_of(Place):
            for w in self.words(n.name, *(s.name for s in n.synonyms)):
                holders.setdefault(w, set()).add(n.key)
        self.generic = {w for w, ps in holders.items()
                        if not any(all(p == r or r in graph.ancestors(p) for p in ps) for r in ps)}

    def name(self, key: str) -> str:
        """The display name of a node."""
        return self.g.nodes[key].name

    def the(self, key: str) -> str:
        """The name with its article ("de Wachau"), or the bare name when it has none."""
        node = self.g.nodes[key]
        return f"{node.article} {node.name}" if node.article else node.name

    def in_(self, key: str) -> str:
        """The node with its preposition: "in de Wachau", "bij de Neusiedlersee" (its own), "op Sicilië" (an island)."""
        node = self.g.nodes[key]
        preposition = "in"
        if isinstance(node, Place) and node.preposition:
            preposition = node.preposition
        elif isinstance(node, Place) and node.kind is PlaceKind.ISLAND:
            preposition = "op"
        return f"{preposition} {self.the(key)}"

    def names(self, keys: Iterable[str]) -> str:
        """A set option: members alphabetical, first letter capital ("Muscat, sauvignon blanc en welschriesling")."""
        return join(sorted((self.name(k) for k in keys), key=str.lower))

    def all_names(self, key: str) -> set[str]:
        """The name and synonyms of a node, lowercase."""
        node = self.g.nodes[key]
        return {node.name.lower(), *(s.name.lower() for s in node.synonyms)}

    @staticmethod
    def words(*names: str) -> set[str]:
        """The words of 4+ letters in these names, lowercase (shorter ones are articles and the like: de, la, sur)."""
        return {w for n in names for w in re.findall(r"\w+", n.lower()) if len(w) >= 4}

    def named(self, child: str, parent: str) -> bool:
        """One name gives the other away: it holds the other (Südsteiermark, Languedoc in Languedoc-Roussillon) or they
        share a word that names one area (Nuits-Saint-Georges in the Côte de Nuits, Mâcon-Villages in the Mâconnais,
        Alsace Grand Cru in the Elzas, also known as Alsace)."""
        a, b = self.name(child).lower(), self.name(parent).lower()
        mine, theirs = self.words(a) - self.generic, self.words(*self.all_names(parent)) - self.generic
        return b in a or a in b or any(x.startswith(y) or y.startswith(x) for x in mine for y in theirs)

    def topic(self, nodes: list[str], file: str) -> str:
        """"Oostenrijk – Burgenland" when the question is about one region, else the country, else "Algemeen"."""
        places: set[str] = set()
        for n in nodes:
            if n in self.g.nodes and isinstance(self.g.nodes[n], Place):
                places.update([n, *self.g.ancestors(n)])
        regions = [k for k in places if self.g.place(k).kind is PlaceKind.REGION]
        countries = [k for k in places if self.g.place(k).kind is PlaceKind.COUNTRY]
        folder = country_folder(file)   # "spain/north-east" -> the country node "spain"
        land = self.name(countries[0]) if countries else self.name(folder) if folder in self.g.nodes else None
        if len(regions) == 1:
            return f"{land} – {self.name(regions[0])}" if land else self.name(regions[0])
        return land or "Algemeen"

    def fill(self, given: dict[str, tuple[str, ...]]) -> dict[str, str]:
        """Template placeholders for the given roles: {role} with article, {role_name} bare, {in_role} with preposition,
        verb forms, and {style_grape} / {style_wine} for a style."""
        fill = {r: join([self.the(k) for k in ks]) for r, ks in given.items()}
        plural = any(len(ks) > 1 for ks in given.values())
        fill |= {"is": "zijn" if plural else "is", "wordt": "worden" if plural else "wordt",
                 "ontstaat": "ontstaan" if plural else "ontstaat"}
        fill |= {f"{r}_name": join([self.name(k) for k in ks]) for r, ks in given.items()}
        fill |= {f"in_{r}": join([self.in_(k) for k in ks]) for r, ks in given.items()}
        if "style" in given:
            color = self.g.style(given["style"][0]).color
            fill["style_grape"] = GRAPE_ADJ[color] if color else ""
            fill["style_wine"] = WINE[color] if color else ""
        return fill

    def why(self, key: str) -> str:
        """Why a node is a wrong option here: what it does belong to."""
        node = self.g.nodes[key]
        partners = self._partners(key)
        grown = self._grown(key)
        if isinstance(node, Grape) and grown:
            return f"{cap(node.name)} wordt veel verbouwd {join([self.in_(k) for k in grown[:3]])}."
        if isinstance(node, Place) and node.located_in:
            return f"{cap(self.the(key))} ligt in {self.the(node.located_in)}."
        if isinstance(node, (Grape, Wine, Level, Concept)) and node.definition:
            return f"{cap(node.name)}: {node.definition}"
        belongs = "horen" if self.plural(key) else "hoort"
        if partners:
            return f"{cap(node.name)} {belongs} bij {join([self.name(k) for k in partners[:3]])}."
        if isinstance(node, Grape) and node.style:
            adjective = GRAPE_ADJ.get(node.style, "")   # a style key: only white, red and rose have one
            return f"{cap(node.name)} is een {adjective} druif die hier niet bij hoort.".replace("  ", " ")
        return f"{cap(node.name)} {belongs} hier niet bij."

    def why_effect(self, key: str) -> str:
        """Why a wrong effect is wrong: what it is a result of according to the first fact that states it (one with an
        absolute cause when there is one), in that fact's place: "In Sauternes is geconcentreerde zoete wijn een gevolg
        van edelrot." An effect no fact states gives its own `reason`."""
        node = self.g.nodes[key]
        facts = [e for e in self.g.of_type(Causation) if e.in_scope and key in e.roles.get("effect", ())]
        if not facts:
            return node.reason if isinstance(node, Factor) and node.reason else self.why(key)

        def relative(k: str) -> bool:
            """Whether a cause only compares with its neighbours ("wat warmer en droger klimaat")."""
            cause = self.g.nodes[k]
            return isinstance(cause, Factor) and cause.relative

        fact = min(facts, key=lambda e: any(relative(k) for k in e.roles["cause"]))
        if isinstance(node, Aroma):
            subject, verb = f"tonen van {node.name}", "zijn"
        else:
            subject, verb = self.the(key), "zijn" if self.plural(key) else "is"
        causes = join([self.the(k) for k in fact.roles["cause"]])
        context = fact.roles.get("context", ())
        if context:
            return f"{cap(join([self.in_(k) for k in context]))} {verb} {subject} een gevolg van {causes}."
        return f"{cap(subject)} {verb} een gevolg van {causes}."

    def plural(self, key: str) -> bool:
        """Whether a node's name takes a plural verb (`Factor.plural`)."""
        node = self.g.nodes[key]
        return isinstance(node, Factor) and node.plural

    def why_grapes(self, key: str) -> str:
        """Why an area is a wrong option in a question about grapes: what it does grow (other questions about areas are
        about where they lie, so `why` says that)."""
        grown = self._grown(key)
        if not grown:
            return self.why(key)
        return f"{cap(self.in_(key))} wordt veel {join([self.name(k) for k in grown[:3]])} verbouwd."

    def _grown(self, key: str) -> list[str]:
        """For a grape the areas that grow much of it, for a place the grapes it grows much of (no countries), in fact
        order without repeats."""
        place = isinstance(self.g.nodes[key], Place)
        found: list[str] = []
        for e in self.g.of_type(GrapeSet):
            if e.in_scope and key in e.roles["area" if place else "grape"]:
                found += [k for k in e.roles["grape" if place else "area"] if k not in found
                          and not (isinstance(self.g.nodes[k], Place) and self.g.place(k).kind is PlaceKind.COUNTRY)]
        return found

    def _partners(self, key: str) -> list[str]:
        """What a node belongs to, in fact order without repeats: the places it shares an in-scope fact with (not
        countries); for a place, the grapes."""
        want = Grape if isinstance(self.g.nodes[key], Place) else Place
        partners: list[str] = []
        for e in self.g.edges.values():
            if not e.in_scope or key not in e.node_keys:
                continue
            for k in e.node_keys:
                if k == key or not isinstance(self.g.nodes[k], want):
                    continue
                if want is Place and self.g.place(k).kind is PlaceKind.COUNTRY:
                    continue
                partners.append(k)
        return list(dict.fromkeys(partners))
