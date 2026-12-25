"""Edge-driven kinds: one Template per (edge type, asked role, form). Adding such a kind is one line in TEMPLATES."""
from collections.abc import Iterator
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Literal

from generator.build import Draft
from generator.dutch import cap, join
from generator.forms import Members, Misconception, Row, as_misconceptions, as_pair, as_set
from generator.output import CLIMATE, GRAPES, LABELS, MAKING, N_DISTRACTORS, REGIONS
from generator.rank import pick_any
from graph.edges import (
    AreaStyle,
    Causation,
    Claim,
    Crossing,
    DesignationFor,
    Edge,
    EuCategory,
    Flagship,
    GrapeSet,
    GrapeStyle,
    LabelTerm,
    MostPlanted,
    Production,
    Remedy,
    Terroir,
    WineContains,
)
from graph.nodes import Aroma, Factor, FactorKind, Node, Place

if TYPE_CHECKING:
    from generator import Generator

type Form = Literal["one", "set", "pair", "not", "whole"]
type TemplateDraft = Draft[str] | Draft[Members] | Draft[Row] | Draft[Misconception] | None


@dataclass(frozen=True)
class Template:
    """One edge-driven question kind: which edges it asks about, which role is the answer and in what form."""

    kind: str
    edge: type[Edge]
    ask: str                          # role whose value is the answer
    text: str                         # {role} = name(s) with article, {role_name} = bare name, {in_role} = "in de
                                      # Wachau" / "bij de Neusiedlersee", {is} = is/zijn, {style_grape}, {style_wine}
    superlative: bool = False         # only edges of the same type make other options correct (most planted, ...)
    needs: tuple[str, ...] = ()       # roles the edge must fill
    without: tuple[str, ...] = ()     # roles the edge must leave empty
    factor_kind: FactorKind | None = None   # only ask factors of this kind
    pool_role: str | None = None      # distractors: values of this role in edges of the same type (all effects, ...)
    form: Form = "one"                # one: a single node; set: all members; pair: a table row (pair role, asked role);
                                      # not: the answer is a wrong node, the distractors are true ones; whole: all
                                      # values as one option, the misconceptions as wrong ones
    pair: str | None = None           # left column of a pair question
    exam_term: str = REGIONS
    taxonomy: str = "kennis"          # kennis or inzicht, as in the exam matrix
    statement: str | None = None      # sentence for "welke bewering is juist" ({ask} = the asked value)
    single: bool = False              # one: only when the fact names one value of the kind (else the not/set forms)
    unique: str | None = None         # reverse questions: only when the node(s) in this role belong to no other place
                                      # in any fact (welschriesling: Neusiedlersee and Steiermark, so not asked)
    all_wrong: bool = False           # set: wrong options hold no true member (a partly right soil set reads as right)
    main: bool = False                # one: only the first listed value is the answer (Hermitage: rood, not wit)
    aroma_text: str | None = None     # text when every effect is an aroma ("gevolg van macération carbonique: banaan"
                                      # reads oddly)

    def __post_init__(self) -> None:
        """Reject unknown roles and a pair form without `pair`: a misspelt role would silently yield no questions."""
        optional = [role for role in (self.pool_role, self.pair, self.unique) if role]
        unknown = {self.ask, *self.needs, *self.without, *optional} - self.edge.ROLES
        if unknown:
            raise ValueError(f"template {self.kind}: {self.edge.__name__} has no role(s) {sorted(unknown)}")
        if (self.form == "pair") != bool(self.pair):
            raise ValueError(f"template {self.kind}: form {self.form!r}: pair needs `pair`, and only pair")

    def fits(self, edge: Edge) -> bool:
        """Whether this template asks about the edge: its type, in scope, the needed roles filled, the others not."""
        roles = edge.roles
        return (type(edge) is self.edge and edge.in_scope and self.ask in roles
                and all(r in roles for r in self.needs) and not any(r in roles for r in self.without))

    def of_kind(self, node: Node) -> bool:
        """Whether a node is of the factor kind this template asks (every node when it asks no kind)."""
        return self.factor_kind is None or (isinstance(node, Factor) and node.kind is self.factor_kind)


TEMPLATES = (
    Template("grape-set", GrapeSet, "grape", "Welke druif wordt veel verbouwd {in_area}?",
             statement="{in_area} wordt veel {ask} verbouwd."),
    Template("grape-area", GrapeSet, "area", "In welk gebied {wordt} {grape} veel verbouwd?", unique="grape"),
    Template("most-planted", MostPlanted, "grape", "Wat is de meest aangeplante druif van {area}?",
             superlative=True, without=("style",), statement="{ask} is de meest aangeplante druif van {area}."),
    Template("most-planted-style", MostPlanted, "grape", "Wat is de meest aangeplante {style_grape} druif van {area}?",
             superlative=True, needs=("style",)),
    Template("flagship", Flagship, "grape", "Met welke druif pronkt {area} vooral?", superlative=True,
             statement="{area} pronkt vooral met {ask}."),
    Template("crossing", Crossing, "parent", "Welke druif is een van de ouders van {child}?", exam_term=GRAPES),
    Template("grape-style", GrapeStyle, "style", "Welke wijn wordt van {grape} gemaakt?", exam_term=GRAPES),
    Template("area-style", AreaStyle, "style", "Welke wijn is typisch voor {area}?",
             statement="{ask} is typisch voor {area}.", main=True),
    Template("production", Production, "method", "Hoe wordt {style_wine} {in_area} vaak gemaakt?",
             needs=("area", "style"), exam_term=MAKING),
    Template("eu-category", EuCategory, "eu", "Onder welke EU-categorie valt {level}?", exam_term=LABELS),
    Template("label-term", LabelTerm, "style", "Wat betekent {term} op een etiket uit {area}?", needs=("style",),
             exam_term=LABELS),
    Template("designation-grape", DesignationFor, "grape",
             "Voor welke druif bestaat de {designation_name} {area_name}?", needs=("grape",)),
    Template("designation-area", DesignationFor, "area",
             "Voor welk gebied bestaat er een {designation_name} voor {grape}?", needs=("grape",), unique="grape"),
    Template("terroir-soil", Terroir, "factor", "Op welke bodem groeien de druiven {in_area}?",
             factor_kind=FactorKind.SOIL, exam_term=CLIMATE,
             statement="{in_area} groeien de druiven onder meer op {ask}.", single=True),
    Template("terroir-climate", Terroir, "factor", "Wat kenmerkt het klimaat van {area}?",
             factor_kind=FactorKind.CLIMATE, exam_term=CLIMATE, single=True),
    Template("terroir-location", Terroir, "factor", "Wat kenmerkt de ligging van de wijngaarden {in_area}?",
             factor_kind=FactorKind.LOCATION, exam_term=CLIMATE, single=True),
    # NOT: when an area has several values of one kind, a single "which one" has too many arguably right options
    Template("terroir-soil-not", Terroir, "factor", "Welke bodem hoort NIET bij {area}?", factor_kind=FactorKind.SOIL,
             form="not", exam_term=CLIMATE),
    Template("terroir-climate-not", Terroir, "factor", "Welk kenmerk hoort NIET bij het klimaat van {area}?",
             factor_kind=FactorKind.CLIMATE, form="not", exam_term=CLIMATE),
    # no NOT form for location: slopes, terraces and south-facing sites occur in most hilly areas, so "not here"
    # can't be told from the facts
    Template("terroir-river", Terroir, "factor", "Aan welke rivier ligt {area}?", factor_kind=FactorKind.RIVER,
             statement="{area} ligt aan {ask}."),
    Template("cause-effect", Causation, "effect", "Wat is {in_context} het gevolg van {cause}?", needs=("context",),
             pool_role="effect", exam_term=CLIMATE, taxonomy="inzicht"),
    # waarom: the cause(s) as one option; misconceptions of the fact are the wrong options
    Template("cause", Causation, "cause", "Wat is {in_context} de oorzaak van {effect}?", needs=("context",),
             pool_role="cause", form="whole", exam_term=CLIMATE, taxonomy="inzicht"),
    # general causes without a place (terraces -> less erosion)
    Template("cause-effect-general", Causation, "effect", "Wat is een gevolg van {cause}?", without=("context",),
             pool_role="effect", exam_term=CLIMATE, taxonomy="inzicht",
             aroma_text="Welk aroma krijgt een wijn door {cause}?"),
    Template("cause-general", Causation, "cause", "Waardoor {ontstaat} {effect}?", without=("context",),
             pool_role="cause", form="whole", exam_term=CLIMATE, taxonomy="inzicht",
             aroma_text="Waardoor krijgt een wijn tonen van {effect_name}?"),
    Template("remedy", Remedy, "remedy", "Wat helpt tegen {problem}?", pool_role="remedy", exam_term="2b.3"),
    Template("wine-grape", WineContains, "grape", "Welke druif zit in {wine}?"),
    Template("claim-within", Claim, "subject", "Wat is binnen {within} het {trait_name}?", superlative=True,
             needs=("within",)),
    Template("claim", Claim, "subject", "Welk gebied staat bekend als {trait}?", without=("within", "style")),
    Template("claim-style", Claim, "trait", "Wat geldt vaak voor {style_wine} uit {subject}?", needs=("style",),
             taxonomy="inzicht"),
    # sets: the exam's "welke druiven ..." and "in welke regel staan uitsluitend ..."
    Template("grape-set-all", GrapeSet, "grape", "Welke druiven worden veel verbouwd {in_area}?", form="set"),
    Template("crossing-parents", Crossing, "parent", "Uit welke druiven is {child} gekruist?", form="set",
             exam_term=GRAPES),
    Template("grape-styles", GrapeStyle, "style", "Welke wijnen worden van {grape} gemaakt?", form="set",
             exam_term=GRAPES),
    Template("area-styles", AreaStyle, "style", "Welke wijnen maakt men {in_area}?", form="set"),
    Template("production-methods", Production, "method", "Hoe wordt {style_wine} {in_area} vaak gemaakt?",
             needs=("area", "style"), form="set", exam_term=MAKING),
    Template("terroir-soils", Terroir, "factor", "Op welke bodems groeien de druiven {in_area}?",
             factor_kind=FactorKind.SOIL, form="set", exam_term=CLIMATE, all_wrong=True),
    # table rows: "in welke regel staat de juiste combinatie van ..."
    Template("pair-grape", GrapeSet, "grape", "Welke combinatie van gebied en veel verbouwde druif klopt?",
             form="pair", pair="area"),
    Template("pair-designation", DesignationFor, "grape", "Welke combinatie van {designation_name} en druif klopt?",
             needs=("grape",), form="pair", pair="area"),
    Template("pair-soil", Terroir, "factor", "Welke combinatie van gebied en bodem klopt?", factor_kind=FactorKind.SOIL,
             form="pair", pair="area", exam_term=CLIMATE),
)

def from_templates(ctx: Generator) -> Iterator[TemplateDraft]:
    """One question per (template, fitting edge), in the template's form."""
    for t in TEMPLATES:
        for edge in ctx.g.edges.values():
            if t.fits(edge):
                yield from _from_edge(ctx, t, edge)


def _from_edge(ctx: Generator, t: Template, edge: Edge) -> Iterator[TemplateDraft]:
    """The question of one template about one edge, or nothing when it would be unfair."""
    g, truth, rank = ctx.g, ctx.truth, ctx.rank
    members = _members(ctx, t, edge)
    given = {r: ks for r, ks in edge.roles.items() if r != t.ask}
    given_in_scope = all(g.nodes[k].in_scope for ks in given.values() for k in ks)
    if not members or not given_in_scope:
        return
    aromas = bool(t.aroma_text) and all(isinstance(g.nodes[k], Aroma) for k in edge.roles.get("effect", ()))
    base = _base(ctx, t, edge, members, given, aromas)
    if t.edge is LabelTerm:   # "Roséwijn" next to "Rode wijn" and "Witte wijn"
        base = replace(base, label=lambda k: "Roséwijn" if k == "rose" else ctx.words.name(k))
    if t.kind == "grape-area":
        base = replace(base, why=ctx.words.why_grapes)
    if t.edge is Causation and t.ask == "effect":   # asked for a result, so say what a wrong one results from
        base = replace(base, why=ctx.words.why_effect)
    if t.form == "pair":   # rows take the template's exam term, not the fact's
        yield as_pair(ctx, replace(base, exam_term=t.exam_term, date_sensitive=False), edge, t)
        return
    right = truth.same_claim(edge, t.ask, given) if t.superlative else truth.also_correct(edge, t.ask, given)
    exclude = right | truth.similar(right)
    if t.superlative and "area" in given:   # a grape that also grows here reads as right next to the flagship
        exclude |= {k for e in g.of_type(GrapeSet) if set(e.roles.get("area", ())) & set(given["area"])
                    for k in e.roles["grape"]}
    if t.unique and _elsewhere(ctx, t.unique, given[t.unique], members):
        return   # a reverse question is only fair when the given node has one place
    if t.single and len(members) > 1:
        return   # the fact itself lists several: asked in the not and set forms
    pool = _pool(ctx, t, edge, aromas, base.file, exclude) if t.pool_role else None
    if "within" in given and isinstance(g.nodes[members[0]], Place):
        # "the most important area of the Steiermark": only places inside it are fair wrong options
        inside = {p.key for w in given["within"] for p in g.descendants(w)}
        pool = [c for c in (pool or rank.pool(members[0])) if c in inside]
    areas = given.get("area", ())
    if (t.form == "not" or t.all_wrong) and t.factor_kind is FactorKind.SOIL and not truth.absence_fair(areas):
        return   # absence of a soil is only fair for a small area
    if t.form == "not":
        yield _not_form(ctx, t, base, edge, members, exclude, areas)
    elif t.form == "whole":
        yield as_misconceptions(ctx, base, edge)
    elif t.form == "set":
        wrong = pool or list(dict.fromkeys(c for k in members for c in rank.pool(k)))
        yield as_set(ctx, replace(base, wrong=wrong, exclude=exclude), all_wrong=t.all_wrong, areas=areas)
    else:
        yield _one_form(ctx, base, edge, members, pool, exclude)


def _members(ctx: Generator, t: Template, edge: Edge) -> list[str]:
    """The values of the asked role that can be an answer: in scope, of the asked kind, and not named in the wine
    (Trebbiano d'Abruzzo gives its grape away)."""
    g, words = ctx.g, ctx.words
    wine_words = [words.words(words.name(w)) for w in edge.roles.get("wine", ())]
    members = []
    for k in edge.roles[t.ask]:
        named = any(ws & words.words(*words.all_names(k)) for ws in wine_words)
        if g.nodes[k].in_scope and t.of_kind(g.nodes[k]) and not named:
            members.append(k)
    return members[:1] if t.main else members


def _base(ctx: Generator, t: Template, edge: Edge, members: list[str], given: dict[str, tuple[str, ...]],
          aromas: bool) -> Draft[str]:
    """The Draft every form starts from: the question text, the members as answers and the fact's metadata."""
    text = (t.aroma_text if aromas and t.aroma_text else t.text).format(**ctx.words.fill(given))
    return Draft(id=f"{t.kind}:{edge.id}", kind=t.kind, file=ctx.g.questions_file(edge.id), text=text, answers=members,
                 wrong=None, explanation=edge.explanation, nodes=[edge.id, *edge.node_keys],
                 exam_term=edge.exam_term or t.exam_term, taxonomy=t.taxonomy, date_sensitive=edge.date_sensitive)


def _elsewhere(ctx: Generator, role: str, given: tuple[str, ...], members: list[str]) -> bool:
    """Whether a node given in `role` shares a fact with a place unrelated to every member (welschriesling grows in
    the Neusiedlersee and the Steiermark, so "where does it grow" has no single answer)."""
    g, truth = ctx.g, ctx.truth
    for e in g.edges.values():
        if not e.in_scope or not set(e.roles.get(role, ())) & set(given):
            continue
        for k in e.node_keys:
            related = any(truth.related(k, a) or truth.related(a, k) for a in members)
            if isinstance(g.nodes[k], Place) and not related:
                return True
    return False


def _pool(ctx: Generator, t: Template, edge: Edge, aromas: bool, file: str, exclude: set[str]
          ) -> list[str] | None:
    """Wrong options from the pool role (all effects, ...) of edges of the same type; None (nodes of the answer's
    sort) when there are too few.

    A general question takes them from general facts of its own topic: an effect of a local fact (rondere en
    zachtere wijn) may well hold in general too, one of winemaking is silly for terraces (aroma effects: from aroma
    facts in every file, a non-aroma next to vanille gives it away)."""
    g = ctx.g
    assert t.pool_role is not None   # only called for templates with a pool role

    def general(e: Edge) -> bool:
        """A fact without a place."""
        return not any(isinstance(g.nodes[k], Place) for k in e.node_keys)

    def like(e: Edge) -> bool:
        """A fact of the same sort as this one: all-aroma effects, else the same questions file."""
        if aromas:
            return all(isinstance(g.nodes[k], Aroma) for k in e.roles.get("effect", ()))
        return g.questions_file(e.id) == file

    def sorts(e: Edge, role: str) -> set[tuple[str, object]]:
        """The sorts of an edge's nodes in a role (a soil, a climate, a disease, ...)."""
        return {(type(g.nodes[k]).__name__, getattr(g.nodes[k], "kind", None)) for k in e.roles.get(role, ())}

    keys: list[str] = []
    near: list[str] = []   # like effects of like causes: a soil's effect next to other soil effects
    alike: list[str] = []   # effects of the answer's sort, whatever caused them: a grape choice next to grape choices
    for e in g.of_type(type(edge)):
        if not e.in_scope or (general(edge) and not (general(e) and like(e))):
            continue
        keys.extend(e.roles.get(t.pool_role, ()))
        if t.pool_role == "effect":
            same = [k for k in e.roles["effect"] if sorts(e, "effect") & sorts(edge, "effect")]
            alike.extend(same)
            if sorts(e, "cause") & sorts(edge, "cause"):
                near.extend(same)
    for pool in (list(dict.fromkeys(near)), list(dict.fromkeys(alike)), list(dict.fromkeys(keys))):
        if len(set(pool) - exclude) >= N_DISTRACTORS:
            return pool
    return None


def _not_form(ctx: Generator, t: Template, base: Draft[str], edge: Edge, members: list[str],
              exclude: set[str], areas: tuple[str, ...]) -> Draft[str] | None:
    """NOT: the answer is a value placed clearly elsewhere, the wrong options are values the facts state for this
    place or a region around it ("klopt wel"); values that are merely not wrong here, and relative climates, are
    never options."""
    g, words, truth = ctx.g, ctx.words, ctx.truth
    here = {a for area in areas for a in (area, *g.ancestors(area))}
    stated = []
    for e in g.of_type(type(edge)):
        if not e.in_scope or not here & set(e.roles.get("area", ())):
            continue
        for k in e.roles.get(t.ask, ()):
            node = g.nodes[k]
            if (isinstance(node, Factor) and node.kind is t.factor_kind and node.in_scope and not node.relative
                    and k not in stated):
                stated.append(k)
    if len(members) < 2 or len(stated) < N_DISTRACTORS:
        return None
    where = join([words.the(k) for k in areas])
    candidates = [c for c in ctx.rank.pool(stated[0]) if c not in exclude]
    wrong = truth.outliers(areas, candidates, None)
    # a value of several places reads as a real option; a very local one (albariza) is too easy
    wrong = [w for w in wrong if len(truth.places_of.get(w, ())) > 1] or wrong
    if not wrong:
        return None

    def say(k: str, verdict: str) -> str:
        """"Kalk: dit klopt niet voor de Wachau."""
        return f"{cap(words.name(k))}: dit klopt {verdict} voor {where}."

    def explanation(answer: str) -> str:
        """Why the answer is not here, then the fact."""
        return f"{say(answer, 'niet')} {edge.explanation}"

    def why(k: str) -> str:
        """A wrong option is a value that does hold here."""
        return say(k, "wel")

    return replace(base, answers=wrong, wrong=stated, pick=pick_any, explanation=explanation, why=why)


def _one_form(ctx: Generator, base: Draft[str], edge: Edge, members: list[str], pool: list[str] | None,
              exclude: set[str]) -> Draft[str]:
    """A single node as the answer. Hand-picked distractors of the fact go first while they are valid, best ranked
    first."""
    g, rank = ctx.g, ctx.rank
    hand = [x for x in edge.distractors if type(g.nodes[x]) is type(g.nodes[members[0]])]
    if not hand:
        return replace(base, wrong=pool, exclude=exclude)

    def hand_first(qid: str, answer: str, cands: list[str], file: str) -> list[str]:
        """The valid hand-picked distractors, then the rest, each part best ranked first."""
        mine = rank.ranked(qid, answer, [x for x in hand if x in cands], file)
        rest = rank.ranked(qid, answer, [x for x in cands if x not in hand], file)
        return rank.without_similar(mine + rest)[:N_DISTRACTORS]

    return replace(base, wrong=[*hand, *(pool or rank.pool(members[0]))], exclude=exclude, pick=hand_first)
