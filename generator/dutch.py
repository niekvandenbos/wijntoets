"""Dutch wording: names with their article and preposition, lists, numbers, the topic line, and why a node is a
wrong option."""
import re

from graph import model as m
from graph.loader import Graph

GRAPE_ADJ = {"white": "witte", "red": "blauwe", "rose": "roze"}
WINE = {"white": "witte wijn", "red": "rode wijn", "rose": "rosé"}
MONTHS = ("januari", "februari", "maart", "april", "mei", "juni", "juli", "augustus", "september", "oktober",
          "november", "december")


def cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def join(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " en " + names[-1]


def dutch(x: float) -> str:
    """A number as Dutch writes it: 12,5 and 1.500."""
    return f"{x:,g}".translate(str.maketrans(",.", ".,"))


class Words:
    def __init__(self, graph: Graph):
        self.g = graph
        # a word used only within one area names it (Rhône, Nuits, Rioja); one shared by unrelated places is generic
        # (côte, saint, valley)
        holders: dict[str, set[str]] = {}
        for n in graph.nodes.values():
            if isinstance(n, m.Place):
                for w in self.words(n.name, *(s.name for s in n.synonyms)):
                    holders.setdefault(w, set()).add(n.key)
        self.generic = {w for w, ps in holders.items()
                        if not any(all(p == r or r in graph.ancestors(p) for p in ps) for r in ps)}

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
            fill |= {"style_grape": GRAPE_ADJ.get(color, ""), "style_wine": WINE.get(color, "")}
        return fill

    def why(self, key: str) -> str:
        """Why a node is a wrong option here: what it does belong to."""
        node = self.g.nodes[key]
        if isinstance(node, m.Place) and node.located_in:
            return f"{cap(self.the(key))} ligt in {self.the(node.located_in)}."
        if getattr(node, "definition", None):
            return f"{cap(node.name)}: {node.definition}"
        # the places it belongs to (not countries); for a place, the grapes
        want = m.Grape if isinstance(node, m.Place) else m.Place
        partners = [k for e in self.g.edges.values() if e.in_scope and key in e.node_keys
                    for k in e.node_keys if k != key and isinstance(self.g.nodes[k], want)
                    and not (want is m.Place and self.g.place(k).kind is m.PlaceKind.COUNTRY)]
        if partners:
            return f"{cap(node.name)} hoort bij {join([self.name(k) for k in list(dict.fromkeys(partners))[:3]])}."
        if isinstance(node, m.Grape) and node.style:
            return f"{cap(node.name)} is een {GRAPE_ADJ.get(node.style, '')} druif die hier niet bij hoort.".replace("  ", " ")
        return f"{cap(node.name)} hoort hier niet bij."
