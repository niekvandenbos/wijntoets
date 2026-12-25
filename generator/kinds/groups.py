"""Kinds from groupings: group(-not/-all) for concepts of a group (fungal diseases), zone(-member/-not/-all) for the
zones that divide an area (left and right bank). NOT and all-of only when the group or zone set is closed."""
from collections.abc import Iterator
from typing import TYPE_CHECKING

from generator.build import Draft, term_of
from generator.dutch import cap, join
from generator.forms import Members, as_set
from generator.rank import pick_any
from graph.edges import ZoneMember, ZoneSet
from graph.nodes import Concept, PlaceKind

if TYPE_CHECKING:
    from generator import Generator


def groups(ctx: Generator) -> Iterator[Draft[str] | Draft[Members] | None]:
    """Which concept belongs to a group; closed groups also NOT and all-of."""
    g = ctx.g
    members: dict[str, list[str]] = {}   # group -> its member concepts
    for n in g.nodes_of(Concept):
        if n.group and n.in_scope:
            members.setdefault(n.group, []).append(n.key)
    group_of = {k: grp for grp, ks in members.items() for k in ks}
    kinds = {grp: {g.get(k, Concept).kind for k in ks} for grp, ks in members.items()}
    for grp, mine in members.items():
        # wrong options: members of sibling groups (whose members are of the same kind: fungal diseases / pests)
        outside = [k for x, ks in members.items() if x != grp and kinds[x] & kinds[grp] for k in ks]
        yield from _group(ctx, grp, mine, outside, group_of)


def _group(ctx: Generator, grp: str, mine: list[str], outside: list[str], group_of: dict[str, str]
           ) -> Iterator[Draft[str] | Draft[Members] | None]:
    """The group, group-not and group-all questions about one group."""
    g, words = ctx.g, ctx.words
    verb = "hoort" if len(mine) == 1 else "horen"
    explanation = f"Bij {words.the(grp)} {verb} {join([words.name(k) for k in mine])}."
    file, nodes, exam_term = g.questions_file(grp), [grp, *mine], term_of(g, mine[0])

    def say(k: str) -> str:
        """The group a concept belongs to."""
        return f"{cap(words.name(k))} hoort bij {words.the(group_of[k])}."

    def not_explanation(answer: str) -> str:
        """Where the answer belongs, then the members."""
        return f"{say(answer)} {explanation}"

    asked = g.get(grp, Concept).question or f"Wat hoort bij {words.the(grp)}?"
    yield Draft(id=f"group:{grp}", kind="group", file=file, text=asked, answers=mine,
                wrong=outside, explanation=explanation, nodes=nodes, why=say, exam_term=exam_term)
    if not g.get(grp, Concept).closed or not outside:
        return
    yield Draft(id=f"group-not:{grp}", kind="group-not", file=file, text=f"Wat hoort NIET bij {words.the(grp)}?",
                answers=outside, wrong=mine, explanation=not_explanation, nodes=nodes, why=say, pick=pick_any,
                exam_term=exam_term)
    yield as_set(ctx, Draft(id=f"group-all:{grp}", kind="group-all", file=file,
                            text=f"Wat hoort allemaal bij {words.the(grp)}?", answers=mine, wrong=outside,
                            explanation=explanation, nodes=nodes, exam_term=exam_term))


def zones(ctx: Generator) -> Iterator[Draft[str] | Draft[Members] | None]:
    """Zone sets: which zone an area lies in; closed sets also which area, NOT and all-of."""
    g = ctx.g
    zone_of: dict[str, dict[str, ZoneMember]] = {}   # zone -> member area -> its ZoneMember edge
    for e in g.of_type(ZoneMember):
        if e.in_scope:
            for z in e.zone:
                zone_of.setdefault(z, {}).update({a: e for a in e.area if g.nodes[a].in_scope})
    for s in g.of_type(ZoneSet):
        if s.in_scope:
            yield from _zone_set(ctx, s, zone_of)


def _zone_set(ctx: Generator, s: ZoneSet, zone_of: dict[str, dict[str, ZoneMember]]
              ) -> Iterator[Draft[str] | Draft[Members] | None]:
    """The questions about the zones of one zone set."""
    g, words = ctx.g, ctx.words
    file, area = g.questions_file(s.id), s.area[0]
    where = {a: z for z in s.zone for a in zone_of.get(z, {})}   # member area -> its zone

    def say(k: str) -> str:
        """The fact's own sentence: "De Verenigde Staten liggen ..." (a generated "ligt" gets plurals wrong)."""
        return zone_of[where[k]][k].explanation

    def explanation(answer: str) -> str:
        """Where the answer lies, then the zone set."""
        return f"{say(answer)} {s.explanation}"

    for z in s.zone:
        inside = zone_of.get(z, {})
        for a, e in inside.items():
            yield _zone(ctx, s, z, a, e)
        outside = [a for a in where if a not in inside]
        if not s.closed or not inside or not outside:
            continue
        nodes = [s.id, *dict.fromkeys(inside[a].id for a in inside), z]
        yield Draft(id=f"zone-member:{z}", kind="zone-member", file=file,
                    text=f"Welk gebied {words.in_(area)} ligt {words.in_(z)}?", answers=list(inside), wrong=outside,
                    explanation=explanation, nodes=nodes, why=say)
        if len(s.zone) > 2:   # with two zones, NOT in one is the same question as which area lies in the other
            yield Draft(id=f"zone-not:{z}", kind="zone-not", file=file,
                        text=f"Welk gebied {words.in_(area)} ligt NIET {words.in_(z)}?", answers=outside,
                        wrong=list(inside), explanation=explanation, nodes=nodes, pick=pick_any, why=say)
        if any(g.place(a).kind is PlaceKind.COUNTRY for a in inside):
            continue   # "which countries lie on the northern hemisphere" lists the world: trivial, no all-of
        texts = " ".join(dict.fromkeys(inside[a].explanation for a in inside))
        yield as_set(ctx, Draft(id=f"zone-all:{z}", kind="zone-all", file=file,
                                text=f"Welke gebieden {words.in_(area)} liggen {words.in_(z)}?", answers=list(inside),
                                wrong=outside, explanation=texts, nodes=nodes, why=say))


def _zone(ctx: Generator, s: ZoneSet, z: str, a: str, e: ZoneMember) -> Draft[str]:
    """In which zone of the set an area lies."""
    words = ctx.words
    area = s.area[0]

    def why(k: str) -> str:
        """The area doesn't lie in this zone."""
        return f"{cap(words.the(a))} ligt niet {words.in_(k)}."

    return Draft(id=f"zone:{s.id}:{a}", kind="zone", file=ctx.g.questions_file(s.id),
                 text=f"In welk deel van {words.the(area)} ligt {words.the(a)}?", answers=[z],
                 wrong=[x for x in s.zone if x != z], explanation=e.explanation, nodes=[s.id, e.id, a, *s.zone],
                 why=why)
