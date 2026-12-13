"""Kinds from groupings: group(-not/-all) for concepts of a group (fungal diseases), zone(-member/-not/-all) for the
zones that divide an area (left and right bank). NOT and all-of only when the group or zone set is closed."""
from graph.edges import Edge, ZoneMember, ZoneSet
from graph.nodes import Concept, PlaceKind

from ..build import Draft, term_of
from ..dutch import cap, join
from ..forms import as_set
from ..rank import pick_any


def groups(ctx):
    g, words = ctx.g, ctx.words
    members: dict[str, list[str]] = {}   # group -> its member concepts
    for n in g.nodes.values():
        if isinstance(n, Concept) and n.group and n.in_scope:
            members.setdefault(n.group, []).append(n.key)
    kinds = {grp: {g.nodes[k].kind for k in ks} for grp, ks in members.items()}
    for grp, mine in members.items():   # which concept belongs to a group; closed groups also NOT and all-of
        group = g.nodes[grp]
        # wrong options: members of sibling groups (whose members are of the same kind: fungal diseases / pests)
        outside = [k for x, ks in members.items() if x != grp and kinds[x] & kinds[grp] for k in ks]
        say = lambda k: f"{cap(words.name(k))} hoort bij {words.the(g.nodes[k].group)}."
        explanation = f"Bij {words.the(grp)} {'hoort' if len(mine) == 1 else 'horen'} {join([words.name(k) for k in mine])}."
        base = dict(file=g.country(grp), nodes=[grp, *mine], exam_term=term_of(g, mine[0]))
        yield Draft(id=f"group:{grp}", kind="group", text=f"Wat hoort bij {words.the(grp)}?", answers=mine,
                    wrong=outside, explanation=explanation, why=say, **base)
        if not group.closed or not outside:
            continue
        yield Draft(id=f"group-not:{grp}", kind="group-not", text=f"Wat hoort NIET bij {words.the(grp)}?",
                    answers=outside, wrong=mine, explanation=lambda a: f"{say(a)} {explanation}", why=say,
                    pick=pick_any, **base)
        yield as_set(ctx, Draft(id=f"group-all:{grp}", kind="group-all", text=f"Wat hoort allemaal bij {words.the(grp)}?",
                                answers=mine, wrong=outside, explanation=explanation, **base))


def zones(ctx):
    g, words = ctx.g, ctx.words
    zone_of: dict[str, dict[str, Edge]] = {}   # zone -> member area -> its ZoneMember edge
    for e in g.edges.values():
        if isinstance(e, ZoneMember) and e.in_scope:
            for z in e.zone:
                zone_of.setdefault(z, {}).update({a: e for a in e.area if g.nodes[a].in_scope})
    for s in g.edges.values():   # zone sets: which zone; closed sets also which area, NOT and all-of
        if not isinstance(s, ZoneSet) or not s.in_scope:
            continue
        country, zones, area = g.country(s.id), s.zone, s.area[0]
        where = {a: z for z in zones for a in zone_of.get(z, {})}
        for z in zones:
            inside = zone_of.get(z, {})
            for a, e in inside.items():
                yield Draft(id=f"zone:{s.id}:{a}", kind="zone", file=country,
                            text=f"In welk deel van {words.the(area)} ligt {words.the(a)}?", answers=[z],
                            wrong=[x for x in zones if x != z], explanation=e.explanation, nodes=[s.id, e.id, a, *zones],
                            why=lambda k, a=a: f"{cap(words.the(a))} ligt niet {words.in_(k)}.")
            outside = [a for a in where if a not in inside]
            if not s.closed or not inside or not outside:
                continue
            # the fact's own sentence: "De Verenigde Staten liggen ..." (a generated "ligt" gets plurals wrong)
            say = lambda k, where=where: zone_of[where[k]][k].explanation
            nodes = [s.id, *dict.fromkeys(zone_of[z][a].id for a in inside), z]
            yield Draft(id=f"zone-member:{z}", kind="zone-member", file=country,
                        text=f"Welk gebied {words.in_(area)} ligt {words.in_(z)}?", answers=list(inside), wrong=outside,
                        explanation=lambda a, say=say: f"{say(a)} {s.explanation}", nodes=nodes, why=say)
            if len(zones) > 2:   # with two zones, NOT in one is the same question as which area lies in the other
                yield Draft(id=f"zone-not:{z}", kind="zone-not", file=country,
                            text=f"Welk gebied {words.in_(area)} ligt NIET {words.in_(z)}?", answers=outside,
                            wrong=list(inside), explanation=lambda a, say=say: f"{say(a)} {s.explanation}", nodes=nodes,
                            pick=pick_any, why=say)
            if any(g.place(a).kind is PlaceKind.COUNTRY for a in inside):
                continue   # "which countries lie on the northern hemisphere" lists the world: trivial, no all-of
            yield as_set(ctx, Draft(id=f"zone-all:{z}", kind="zone-all", file=country,
                                    text=f"Welke gebieden {words.in_(area)} liggen {words.in_(z)}?", answers=list(inside),
                                    wrong=outside, explanation=" ".join(dict.fromkeys(zone_of[z][a].explanation for a in inside)),
                                    nodes=nodes))
