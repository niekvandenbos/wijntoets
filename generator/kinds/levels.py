"""Kinds from ranked levels and steps: highest, order, below (a classification), order (the steps of a process), and
level(-member/-not/-all) from LevelOf edges (which class a château or area holds)."""
import re

from graph.edges import Edge, LevelOf
from graph.nodes import Concept, Level, Place, Producer

from ..build import Draft, term_of
from ..dutch import cap, join
from ..forms import as_order, as_set
from ..output import LABELS, N_DISTRACTORS, digest
from ..rank import pick_any


def ladders(ctx):
    """The levels of a classification, low to high: the highest one, the order, and the level directly below one."""
    g, words = ctx.g, ctx.words
    levels = [n for n in g.nodes.values() if isinstance(n, Level) and n.rank is not None]
    for cls in dict.fromkeys(lv.classification for lv in levels):
        ranked = sorted((lv for lv in levels if lv.classification == cls), key=lambda lv: lv.rank)
        if len(ranked) < 1 + N_DISTRACTORS:
            continue
        order = f"Van laag naar hoog: {join([lv.name for lv in ranked])}."
        keys = [lv.key for lv in ranked]
        step = lambda k, n=len(ranked): f"{cap(words.name(k))} is trap {g.nodes[k].rank} van {n}."
        yield Draft(id=f"highest:{cls}", kind="highest", file=g.country(cls),
                    text=f"Wat is de hoogste trap van {words.the(cls)}?", answers=[keys[-1]], wrong=keys,
                    explanation=order, nodes=[cls, *keys], exam_term=LABELS,
                    why=lambda k, top=keys[-1]: f"{cap(words.name(k))} is een lagere trap dan {words.name(top)}.")
        yield as_order(ctx, Draft(id=f"order:{cls}", kind="order", file=g.country(cls),
                                  text=f"In welke regel staan de trappen van {words.the(cls)} van laag naar hoog?",
                                  answers=[], wrong=[], explanation=order, nodes=[cls, *keys], exam_term=LABELS), keys)
        for below, level in zip(ranked, ranked[1:]):   # the level directly below
            # one wrong level above and one further below: only-above options would give the lowest one away
            up = [lv.key for lv in ranked if lv.rank > level.rank] or [level.key]
            down = [lv.key for lv in ranked if lv.rank < below.rank]
            if not down:
                continue
            yield Draft(id=f"below:{level.key}", kind="below", file=g.country(level.key),
                        text=f"Welke trap komt direct onder {level.name}?", answers=[below.key], wrong=up + down,
                        explanation=order, nodes=[cls, level.key, below.key], exam_term=LABELS, why=step,
                        pick=lambda qid, a, cands, c, up=up, down=down: [
                            min((k for k in ks if k in cands), key=lambda k: digest(qid, k))
                            for ks in (up, down) if any(k in cands for k in ks)])


def sequences(ctx):
    """The steps of a process in order (traditional method), from Concept.sequence and rank."""
    g, words = ctx.g, ctx.words
    steps = [n for n in g.nodes.values() if isinstance(n, Concept) and n.sequence and n.in_scope]
    for seq in dict.fromkeys(n.sequence for n in steps):
        keys = [n.key for n in sorted((n for n in steps if n.sequence == seq), key=lambda n: n.rank)]
        if len(keys) >= 1 + N_DISTRACTORS:
            yield as_order(ctx, Draft(id=f"order:{seq}", kind="order", file=g.country(seq),
                                      text=f"In welke regel staan de stappen van {words.the(seq)} in de goede volgorde?",
                                      answers=[], wrong=[], explanation=f"De volgorde: {join([words.name(k) for k in keys])}.",
                                      nodes=[seq, *keys], exam_term=term_of(g, seq)), keys)


def level_of(ctx):
    """LevelOf: which class a château or area has (level), which château or area has a class (level-member), and for
    closed levels also NOT and all-of. Château questions end in `:producer`, so their IDs stay when a level gains a
    place."""
    g, words, truth = ctx.g, ctx.words, ctx.truth
    holders: dict[str, dict[str, Edge]] = {}   # level -> subject -> its LevelOf edge (Mouton has its own edge)
    for e in g.edges.values():
        if isinstance(e, LevelOf) and e.in_scope:
            for lv in e.level:
                holders.setdefault(lv, {}).update({k: e for k in e.wine if g.nodes[k].in_scope})
    held_by = {k: lv for lv, h in holders.items() for k in h}
    # every LevelOf, out of scope too: Cheval Blanc holds Saint-Émilion Premier Grand Cru Classé, so it is never a
    # wrong option for the 1855 Premier Grand Cru Classé
    alike = lambda level: {k for e in g.edges.values() if isinstance(e, LevelOf)
                           and any(re.search(rf"\b{re.escape(level.name)}\b", words.name(x), re.I) for x in e.level)
                           for k in e.wine if isinstance(g.nodes[k], Producer)}
    word = {Producer: ("Welk château", "Welke châteaus"), Place: ("Welk gebied", "Welke gebieden")}
    for lv, held in holders.items():
        if not held:
            continue
        level = g.nodes[lv]
        cls = level.classification
        levels = [n for n in g.nodes.values() if isinstance(n, Level) and n.classification == cls]
        subjects = {k: lv2 for lv2 in holders if g.nodes[lv2].classification == cls for k in holders[lv2]}
        # a château class sits on top of the appellation pyramid (Latour's wine is also a Pauillac): for a
        # château only the levels above every level a place holds are wrong, for a place only those up to there
        top = max((g.nodes[subjects[k]].rank or 0 for k in subjects if isinstance(g.nodes[k], Place)), default=None)
        split = top is not None and any(isinstance(g.nodes[k], Producer) for k in subjects)
        in_cls, called = f"in {words.the(cls)}", cap(level.name)   # as the options write it
        kind_why = lambda k, cls=cls: (f"{cap(words.name(k))} is een andere klasse; die hoort bij "
                                       f"{join([words.name(x) for x in list(holders[k])[:3]])}." if holders.get(k)
                                       else f"{cap(words.name(k))} is een andere trap van {words.the(cls)}.")
        for k, e in held.items():   # which class has this château / area
            producer = isinstance(g.nodes[k], Producer)
            others = [n.key for n in levels if n.key != lv and (
                not split or n.rank is not None and (n.rank > top) == producer)]
            yield Draft(id=f"level:{e.id}:{k}", kind="level", file=g.country(e.id),
                        text=f"Welke klasse heeft {words.the(k)} {in_cls}?", answers=[lv],
                        exclude={x for x, h in holders.items() if k in h}, wrong=others, explanation=e.explanation,
                        nodes=[e.id, k, lv, cls], why=kind_why, avoid=(words.name(k),),
                        exam_term=e.exam_term or LABELS, date_sensitive=e.date_sensitive)
        edges = list({e.id: e for e in held.values()}.values())
        meta = {"exam_term": edges[0].exam_term or LABELS, "date_sensitive": any(e.date_sensitive for e in edges)}
        explanation = " ".join(e.explanation for e in edges)
        nodes = [*(e.id for e in edges), lv, cls]
        # members whose name is in the level's name (gemeente (zoals Pauillac)) would give the answer away
        members = [k for k in held if words.name(k).lower() not in level.name.lower()]
        for cls_type in dict.fromkeys(type(g.nodes[k]) for k in members):   # which château has this class
            mine = [k for k in members if isinstance(g.nodes[k], cls_type)]
            one, many = word.get(cls_type, ("Welke wijn", "Welke wijnen"))
            same = [k for k in subjects if k not in held and isinstance(g.nodes[k], cls_type)]
            # other classifications only for châteaus: a place may hold a like level there (Saint-Émilion is a
            # commune too)
            rest = [k for x, h in holders.items() for k in h if k not in held and k not in same and cls_type is not Place
                    and isinstance(g.nodes[k], cls_type) and truth.in_country(k, g.country(lv))]
            exclude = {x for x in [*same, *rest] if any(truth.related(x, k) or truth.related(k, x) for k in held)}
            exclude |= alike(level)
            suffix = ":producer" if cls_type is Producer else ""
            yield Draft(id=f"level-member:{lv}{suffix}", kind="level-member", file=g.country(lv),
                        text=f"{one} heeft de klasse {called} {in_cls}?", answers=mine, exclude=exclude,
                        wrong=same if len(set(same) - exclude) >= N_DISTRACTORS else [*same, *rest],
                        explanation=explanation, nodes=nodes + mine, **meta,
                        why=lambda k: f"{cap(words.name(k))} heeft de klasse {words.name(held_by[k])}.")
            if not any(e.closed for e in edges) or len(mine) < N_DISTRACTORS:
                continue
            # closed: the edges list every member, so any other node of the same sort lacks this class
            outside = [n.key for n in g.nodes.values() if isinstance(n, cls_type) and n.in_scope
                       and n.key not in held and n.key not in alike(level)
                       and (cls_type is not Place or n.key in subjects or n.key in rest)]
            say = lambda k, verdict, level=level: f"{cap(words.name(k))} heeft {verdict} de klasse {cap(level.name)}."
            yield Draft(id=f"level-not:{lv}{suffix}", kind="level-not", file=g.country(lv),
                        text=f"{one} heeft NIET de klasse {called} {in_cls}?", answers=outside, wrong=mine,
                        explanation=lambda a, say=say: f"{say(a, 'niet')} {explanation}", nodes=nodes,
                        pick=pick_any, why=lambda k, say=say: say(k, "wel"), **meta)
            yield as_set(ctx, Draft(id=f"level-all:{lv}{suffix}", kind="level-all", file=g.country(lv),
                                    text=f"{many} hebben de klasse {called} {in_cls}?", answers=mine, wrong=outside,
                                    explanation=explanation, nodes=nodes + mine, **meta))
