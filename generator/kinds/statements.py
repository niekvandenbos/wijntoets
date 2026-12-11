"""statement: "Welke bewering over X is juist?" One true sentence from a fact about area X; the wrong ones take
another fact about X and put in a value that is wrong there. Misconceptions of X's facts go first."""
from ..build import Draft
from ..dutch import cap
from ..output import N_DISTRACTORS, digest
from .templates import TEMPLATES


def from_statements(ctx):
    g, words, truth, rank = ctx.g, ctx.words, ctx.truth, ctx.rank
    by_area: dict[str, list] = {}
    for t in TEMPLATES:
        if not t.statement:
            continue
        for edge in g.edges.values():
            if (type(edge) is not t.edge or not edge.in_scope or len(edge.roles.get("area", ())) != 1
                    or any(r not in edge.roles for r in t.needs) or any(r in edge.roles for r in t.without)):
                continue
            area = edge.roles["area"][0]
            given = {r: ks for r, ks in edge.roles.items() if r != t.ask}
            values = [k for k in edge.roles[t.ask] if t.factor_kind is None or g.nodes[k].kind == t.factor_kind]
            if values and g.nodes[area].in_scope:
                by_area.setdefault(area, []).append((t, edge, given, values))
    for area, facts in by_area.items():
        sentence, source, true, false = {}, {}, [], []
        for t, edge, given, values in facts:
            fill = words.fill(given)
            say = lambda v, t=t, fill=fill: cap(t.statement.format(**fill, ask=words.the(v)))
            exclude = truth.also_correct(edge, t.ask, given, t.superlative)
            exclude |= truth.similar(exclude)
            for v in values:
                key = (t.kind, edge.id, v)
                sentence[key], source[key] = say(v), edge
                true.append(key)
            wrong = [c for c in rank.pool(values[0]) if c not in exclude]
            if t.factor_kind == "soil":   # as in soil rows: only a small area, only soils placed far away
                wrong = [] if truth.big(area) else truth.outliers([area], wrong, None)
            for w in rank.ranked(f"statement:{area}", values[0], wrong, g.country(edge.id))[:4]:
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
                if any(truth.nested(c[2], o[2]) for o in [ans, *out]):
                    continue   # zoete and edelzoete witte wijn in two statements
                if c[1] not in used or c[0] == "misconception":
                    out.append(c)
                    used.add(c[1])
            return out[:N_DISTRACTORS]

        yield Draft(id=f"statement:{area}", kind="statement", file=g.country(area),
                    text=f"Welke bewering over {words.the(area)} is juist?", answers=true, wrong=false,
                    explanation=lambda k, source=source: source[k].explanation,
                    nodes=[area, *dict.fromkeys(e.id for _, e, _, _ in facts)],
                    label=lambda k, sentence=sentence: sentence[k], pick=pick,
                    why=lambda c, source=source: f"Onjuist. {source[c].explanation}", taxonomy="inzicht")
