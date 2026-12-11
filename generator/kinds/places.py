"""Kinds from the place tree and the map: located-in, contains(-all), largest, noordelijkst/zuidelijkst."""
import math

from graph import model as m

from ..build import Draft
from ..dutch import cap, join
from ..forms import as_set
from ..output import N_DISTRACTORS

MIN_LAT_GAP = 0.3            # "northernmost of these": every other option lies at least ~33 km further south


def _places(ctx) -> list[m.Place]:
    return [n for n in ctx.g.nodes.values() if isinstance(n, m.Place)]


def _named(ctx, p: m.Place) -> bool:
    """A place whose name gives its region away (Südsteiermark, Mâcon-Villages, Languedoc) is never the answer of a
    "which region / which area" question (as a wrong option it's fine)."""
    return bool(p.located_in) and ctx.words.named(p.key, p.located_in)


def located_in(ctx):
    """In which region does this area lie (not asked when the parent is the country)."""
    g, words, places = ctx.g, ctx.words, _places(ctx)
    for p in places:
        parent = p.located_in and g.place(p.located_in)
        if not p.in_scope or not parent or parent.kind is m.PlaceKind.COUNTRY or _named(ctx, p):
            continue
        siblings = [x.key for x in places if x.kind is parent.kind and x.key != parent.key]
        # a region spreading around the parent may well hold this place too (Bordeaux in Zuidwest-Frankrijk)
        exclude = set(g.ancestors(p.key)) | {x for x in siblings if ctx.truth.overlaps(parent.key, x)}
        yield Draft(id=f"located-in:{p.key}", kind="located-in", file=g.country(p.key),
                    text=f"In welke regio ligt {words.the(p.key)}?", answers=[parent.key], exclude=exclude,
                    wrong=siblings, explanation=f"{cap(words.the(p.key))} ligt in {words.the(parent.key)}.",
                    nodes=[p.key, parent.key], why=lambda k, child=p.key: f"{cap(words.the(child))} ligt niet in {words.the(k)}.")


def _not_outside(ctx, p: m.Place, places) -> set[str]:
    """Never a wrong area for p: p itself, places in it or around it, and places that lie in a region around p
    but are no part of it like p (Côtes du Rhône spans the whole Rhône, so also the Noordelijke Rhône; the
    Zuidelijke Rhône is a part like the Noordelijke and lies outside it)."""
    g = ctx.g
    line = [p.key, *g.ancestors(p.key)]
    part = {a: g.place(c).kind for c, a in zip(line, line[1:]) if g.place(a).kind is not m.PlaceKind.COUNTRY}
    return (set(line) | {c.key for c in g.descendants(p.key)}
            | {x.key for x in places if x.located_in in part and x.kind is not part[x.located_in]})


def _children(ctx, p: m.Place) -> list[str]:
    return [c.key for c in ctx.g.children(p.key) if c.in_scope and not _named(ctx, c)]


def contains(ctx):
    """Which of these areas lies in this region (exam: region -> subregions)."""
    g, words, places = ctx.g, ctx.words, _places(ctx)
    for p in places:
        children = _children(ctx, p)
        if not children or p.kind is m.PlaceKind.COUNTRY:
            continue
        others = [x.key for x in places if x.kind is g.place(children[0]).kind]
        yield Draft(id=f"contains:{p.key}", kind="contains", file=g.country(p.key),
                    text=f"Welk gebied ligt in {words.the(p.key)}?", answers=children,
                    exclude=_not_outside(ctx, p, places), wrong=others,
                    explanation=f"In {words.the(p.key)} liggen onder meer {join([words.name(c) for c in children])}.",
                    nodes=[p.key, *children])


def contains_all(ctx):
    """All areas of a region (exam: "Hoe heten de drie subregio's van Rioja?")."""
    g, words, places = ctx.g, ctx.words, _places(ctx)
    for p in places:
        children = _children(ctx, p)
        if len(children) < 2 or p.kind is m.PlaceKind.COUNTRY:
            continue
        others = [x.key for x in places if x.kind is g.place(children[0]).kind]
        yield as_set(ctx, Draft(
            id=f"contains-all:{p.key}", kind="contains-all", file=g.country(p.key),
            text=f"Welke gebieden liggen in {words.the(p.key)}?", answers=children,
            exclude=_not_outside(ctx, p, places), wrong=others,
            explanation=f"In {words.the(p.key)} liggen onder meer {join([words.name(c) for c in children])}.",
            nodes=[p.key, *children]))


def largest(ctx):
    """Largest by vineyard area among the children of a place (only the largest: 2nd/3rd is too detailed)."""
    g, words = ctx.g, ctx.words
    for p in _places(ctx):
        sized = sorted((c for c in g.children(p.key) if c.hectares), key=lambda c: -c.hectares)
        if len(sized) < 1 + N_DISTRACTORS:
            continue
        figures = join([f"{c.name} {c.hectares:,.0f} ha".replace(",", ".") for c in sized])
        keys = [c.key for c in sized]
        hectares = lambda k: f"{cap(words.name(k))}: {g.place(k).hectares:,.0f} ha.".replace(",", ".")
        # "of these": children without a figure (Weinviertel) may be larger, so only compare the options
        yield Draft(id=f"largest:{p.key}", kind="largest", file=g.country(p.key),
                    text=f"Welk van deze gebieden in {words.the(p.key)} heeft de meeste wijngaarden?", answers=[keys[0]],
                    wrong=keys, explanation=f"Wijngaardoppervlakte: {figures}.", nodes=[p.key, *keys], why=hectares,
                    date_sensitive=True)


def compass(ctx):
    """Northernmost / southernmost of the areas in a place (exam: "waar in het land ...")."""
    g, words = ctx.g, ctx.words
    for p in _places(ctx):
        # an island far off the coast (Madeira) makes north/south trivial
        located = [c for c in g.children(p.key) if c.in_scope and c.lat is not None and c.kind is not m.PlaceKind.ISLAND]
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
            yield Draft(id=f"{word}:{p.key}", kind=word, file=g.country(p.key),
                        text=f"Welk van deze gebieden {words.in_(p.key)} ligt het {word}?", answers=[top.key],
                        wrong=others, explanation=f"{cap(words.the(top.key))} ligt het {word} van deze gebieden.",
                        nodes=[p.key, *(c.key for c in located)],
                        why=lambda k, top=top.key, other="zuidelijker" if sign > 0 else "noordelijker":
                            f"{cap(words.the(k))} ligt {other} dan {words.the(top)}.")
