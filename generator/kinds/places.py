"""Kinds from the place tree and the map: located-in, contains(-all), largest, noordelijkst/zuidelijkst."""
import math
from collections.abc import Callable, Iterator
from typing import TYPE_CHECKING

from generator.build import Draft
from generator.dutch import cap, dutch, join
from generator.forms import Members, as_set
from generator.output import N_DISTRACTORS
from graph.fields import Number
from graph.nodes import Place, PlaceKind

if TYPE_CHECKING:
    from generator import Generator

MIN_LAT_GAP = 0.3            # "northernmost of these": every other option lies at least ~33 km further south


def _named(ctx: Generator, p: Place) -> bool:
    """A place whose name gives its region away (Südsteiermark, Mâcon-Villages, Languedoc) is never the answer of a
    "which region / which area" question (as a wrong option it's fine)."""
    return bool(p.located_in) and ctx.words.named(p.key, p.located_in)


def located_in(ctx: Generator) -> Iterator[Draft[str]]:
    """In which region does this area lie (not asked when the parent is the country)."""
    g, words, places = ctx.g, ctx.words, ctx.g.nodes_of(Place)
    for p in places:
        parent = g.parent(p.key)
        if not p.in_scope or not parent or parent.kind is PlaceKind.COUNTRY or _named(ctx, p):
            continue
        siblings = [x.key for x in places if x.kind is parent.kind and x.key != parent.key]
        # a region spreading around the parent may well hold this place too (Bordeaux in Zuidwest-Frankrijk)
        exclude = set(g.ancestors(p.key)) | {x for x in siblings if ctx.truth.overlaps(parent.key, x)}
        yield Draft(id=f"located-in:{p.key}", kind="located-in", file=g.questions_file(p.key),
                    text=f"In welke regio ligt {words.the(p.key)}?", answers=[parent.key], exclude=exclude,
                    wrong=siblings, explanation=f"{cap(words.the(p.key))} ligt in {words.the(parent.key)}.",
                    nodes=[p.key, parent.key], why=_not_in(ctx, p.key))


def _not_in(ctx: Generator, child: str) -> Callable[[str], str]:
    """Why a wrong region is wrong: the child doesn't lie in it."""
    words = ctx.words

    def why(k: str) -> str:
        """"De Wachau ligt niet in het Burgenland."""
        return f"{cap(words.the(child))} ligt niet in {words.the(k)}."
    return why


def _not_outside(ctx: Generator, p: Place, places: list[Place]) -> set[str]:
    """Never a wrong area for p: p itself, places in it or around it, and places that lie in a region around p
    but are no part of it like p (Côtes du Rhône spans the whole Rhône, so also the Noordelijke Rhône; the
    Zuidelijke Rhône is a part like the Noordelijke and lies outside it)."""
    g = ctx.g
    line = [p.key, *g.ancestors(p.key)]
    # region around p -> the kind of p's line in it (the part p belongs to)
    part = {}
    for c, a in zip(line, line[1:], strict=False):
        if g.place(a).kind is not PlaceKind.COUNTRY:
            part[a] = g.place(c).kind
    unlike = {x.key for x in places if x.located_in in part and x.kind is not part[x.located_in]}
    return set(line) | {c.key for c in g.descendants(p.key)} | unlike


def _children(ctx: Generator, p: Place) -> list[str]:
    """The in-scope children of p whose name doesn't give p away."""
    return [c.key for c in ctx.g.children(p.key) if c.in_scope and not _named(ctx, c)]


def contains(ctx: Generator) -> Iterator[Draft[str]]:
    """Which of these areas lies in this region (exam: region -> subregions)."""
    g, words, places = ctx.g, ctx.words, ctx.g.nodes_of(Place)
    for p in places:
        children = _children(ctx, p)
        if not children or p.kind is PlaceKind.COUNTRY:
            continue
        others = [x.key for x in places if x.kind is g.place(children[0]).kind]
        verb = "ligt" if len(children) == 1 else "liggen"
        yield Draft(id=f"contains:{p.key}", kind="contains", file=g.questions_file(p.key),
                    text=f"Welk gebied ligt in {words.the(p.key)}?", answers=children,
                    exclude=_not_outside(ctx, p, places), wrong=others,
                    explanation=f"In {words.the(p.key)} {verb} onder meer {join([words.name(c) for c in children])}.",
                    nodes=[p.key, *children])


def contains_all(ctx: Generator) -> Iterator[Draft[Members] | None]:
    """All areas of a region (exam: "Hoe heten de drie subregio's van Rioja?")."""
    g, words, places = ctx.g, ctx.words, ctx.g.nodes_of(Place)
    for p in places:
        children = _children(ctx, p)
        if len(children) < 2 or p.kind is PlaceKind.COUNTRY:
            continue
        others = [x.key for x in places if x.kind is g.place(children[0]).kind]
        yield as_set(ctx, Draft(
            id=f"contains-all:{p.key}", kind="contains-all", file=g.questions_file(p.key),
            text=f"Welke gebieden liggen in {words.the(p.key)}?", answers=children,
            exclude=_not_outside(ctx, p, places), wrong=others,
            explanation=f"In {words.the(p.key)} liggen onder meer {join([words.name(c) for c in children])}.",
            nodes=[p.key, *children]))


def largest(ctx: Generator) -> Iterator[Draft[str]]:
    """Largest by vineyard area among the children of a place (only the largest: 2nd/3rd is too detailed)."""
    g, words = ctx.g, ctx.words
    for p in g.nodes_of(Place):
        sized = {c.key: c.hectares for c in g.children(p.key) if c.hectares}

        def hectares(k: str, sized: dict[str, Number] = sized) -> str:
            """"Kamptal: 3.800 ha." (Dutch thousands separator)."""
            return f"{cap(words.name(k))}: {dutch(round(sized[k]))} ha."

        if len(sized) < 1 + N_DISTRACTORS:
            continue
        keys = sorted(sized, key=lambda k: -sized[k])
        figures = join([f"{words.name(k)} {dutch(round(sized[k]))} ha" for k in keys])
        # "of these": children without a figure (Weinviertel) may be larger, so only compare the options
        yield Draft(id=f"largest:{p.key}", kind="largest", file=g.questions_file(p.key),
                    text=f"Welk van deze gebieden in {words.the(p.key)} heeft de meeste wijngaarden?",
                    answers=[keys[0]], wrong=keys, explanation=f"Wijngaardoppervlakte: {figures}.",
                    nodes=[p.key, *keys], why=hectares, date_sensitive=True)


def compass(ctx: Generator) -> Iterator[Draft[str]]:
    """Northernmost / southernmost of the areas in a place (exam: "waar in het land ...")."""
    for p in ctx.g.nodes_of(Place):
        located = _comparable(ctx, p)
        for word, sign in (("noordelijkst", 1), ("zuidelijkst", -1)):
            if len(located) < 1 + N_DISTRACTORS:
                break
            yield _compass(ctx, p, located, word, sign)


def _comparable(ctx: Generator, p: Place) -> dict[str, Place]:
    """The children of p on the map that north/south compares, by key and with a latitude: no islands (Madeira far
    off the coast makes it trivial), and only the most common kind (not subregions next to an appellation)."""
    located = [c for c in ctx.g.children(p.key)
               if c.in_scope and c.lat is not None and c.kind is not PlaceKind.ISLAND]
    if not located:
        return {}
    kinds = [c.kind for c in located]
    common = max(kinds, key=lambda k: (kinds.count(k), k.value))
    return {c.key: c for c in located if c.kind is common}


def _compass(ctx: Generator, p: Place, located: dict[str, Place], word: str, sign: int) -> Draft[str]:
    """The northernmost (sign 1) or southernmost (sign -1) of the located places. Wrong options lie at least
    MIN_LAT_GAP further south (north), and less east-west than north-south from the answer: the direction must be
    the main difference."""
    g, words = ctx.g, ctx.words
    lat = {k: c.lat for k, c in located.items() if c.lat is not None}
    top = max(located.values(), key=lambda c: sign * lat[c.key])
    others = []
    for c in located.values():
        gap = sign * (lat[top.key] - lat[c.key])
        if gap < MIN_LAT_GAP or c.lon is None or top.lon is None:
            continue
        sideways = abs(c.lon - top.lon) * math.cos(math.radians(lat[top.key]))
        if sideways <= gap:
            others.append(c.key)
    other = "zuidelijker" if sign > 0 else "noordelijker"

    def why(k: str) -> str:
        """"Het Kamptal ligt zuidelijker dan het Weinviertel."""
        return f"{cap(words.the(k))} ligt {other} dan {words.the(top.key)}."

    return Draft(id=f"{word}:{p.key}", kind=word, file=g.questions_file(p.key),
                 text=f"Welk van deze gebieden {words.in_(p.key)} ligt het {word}?", answers=[top.key],
                 wrong=others, explanation=f"{cap(words.the(top.key))} ligt het {word} van deze gebieden.",
                 nodes=[p.key, *located], why=why)
