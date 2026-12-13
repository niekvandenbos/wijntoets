"""Edge-driven kinds: one Template per (edge type, asked role, form). Adding such a kind is one line in TEMPLATES."""
from dataclasses import dataclass, replace

from graph.edges import AreaStyle, Causation, Claim, Crossing, DesignationFor, EuCategory, Flagship, GrapeSet, GrapeStyle, LabelTerm, MostPlanted, Production, Remedy, Terroir, WineContains
from graph.nodes import Aroma, Factor, Place

from ..build import Draft
from ..dutch import cap, join
from ..forms import as_misconceptions, as_pair, as_set
from ..output import CLIMATE, GRAPES, LABELS, MAKING, N_DISTRACTORS, REGIONS
from ..rank import pick_any

FORMS = ("one", "set", "pair", "not", "whole")


@dataclass(frozen=True)
class Template:
    kind: str
    edge: type
    ask: str                          # role whose value is the answer
    text: str                         # {role} = name(s) with article, {role_name} = bare name, {in_role} = "in de
                                      # Wachau" / "bij de Neusiedlersee", {is} = is/zijn, {style_grape}, {style_wine}
    superlative: bool = False         # only edges of the same type make other options correct (most planted, ...)
    needs: tuple[str, ...] = ()       # roles the edge must fill
    without: tuple[str, ...] = ()     # roles the edge must leave empty
    factor_kind: str | None = None    # only ask factors of this kind
    pool_role: str | None = None      # distractors: values of this role in edges of the same type (all effects, ...)
    form: str = "one"                 # one: a single node; set: all members; pair: a table row (pair role, asked role);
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
    aroma_text: str | None = None     # text when every effect is an aroma ("gevolg van macération carbonique: banaan"
                                      # reads oddly)

    def __post_init__(self):   # a misspelt role would silently yield no questions
        roles = [self.ask, *self.needs, *self.without, *filter(None, (self.pool_role, self.pair, self.unique))]
        if unknown := set(roles) - self.edge.ROLES:
            raise ValueError(f"template {self.kind}: {self.edge.__name__} has no role(s) {sorted(unknown)}")
        if self.form not in FORMS or (self.form == "pair") != bool(self.pair):
            raise ValueError(f"template {self.kind}: form {self.form!r} (pair needs `pair`, and only pair)")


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
             statement="{ask} is typisch voor {area}."),
    Template("production", Production, "method", "Hoe wordt {style_wine} {in_area} vaak gemaakt?",
             needs=("area", "style"), exam_term=MAKING),
    Template("eu-category", EuCategory, "eu", "Onder welke EU-categorie valt {level}?", exam_term=LABELS),
    Template("label-term", LabelTerm, "style", "Wat betekent {term} op een etiket uit {area}?", needs=("style",),
             exam_term=LABELS),
    Template("designation-grape", DesignationFor, "grape", "Voor welke druif bestaat de {designation_name} {area_name}?",
             needs=("grape",)),
    Template("designation-area", DesignationFor, "area", "Voor welk gebied bestaat er een {designation_name} voor {grape}?",
             needs=("grape",), unique="grape"),
    Template("terroir-soil", Terroir, "factor", "Op welke bodem groeien de druiven {in_area}?", factor_kind="soil",
             exam_term=CLIMATE, statement="{in_area} groeien de druiven onder meer op {ask}.", single=True),
    Template("terroir-climate", Terroir, "factor", "Wat kenmerkt het klimaat van {area}?", factor_kind="climate",
             exam_term=CLIMATE, single=True),
    Template("terroir-location", Terroir, "factor", "Wat kenmerkt de ligging van de wijngaarden {in_area}?",
             factor_kind="location", exam_term=CLIMATE, single=True),
    # NOT: when an area has several values of one kind, a single "which one" has too many arguably right options
    Template("terroir-soil-not", Terroir, "factor", "Welke bodem hoort NIET bij {area}?", factor_kind="soil",
             form="not", exam_term=CLIMATE),
    Template("terroir-climate-not", Terroir, "factor", "Welk kenmerk hoort NIET bij het klimaat van {area}?",
             factor_kind="climate", form="not", exam_term=CLIMATE),
    # no NOT form for location: slopes, terraces and south-facing sites occur in most hilly areas, so "not here"
    # can't be told from the facts
    Template("terroir-river", Terroir, "factor", "Aan welke rivier ligt {area}?", factor_kind="river",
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
    Template("terroir-soils", Terroir, "factor", "Op welke bodems groeien de druiven {in_area}?", factor_kind="soil",
             form="set", exam_term=CLIMATE, all_wrong=True),
    # table rows: "in welke regel staat de juiste combinatie van ..."
    Template("pair-grape", GrapeSet, "grape", "Welke combinatie van gebied en veel verbouwde druif klopt?",
             form="pair", pair="area"),
    Template("pair-designation", DesignationFor, "grape", "Welke combinatie van {designation_name} en druif klopt?",
             needs=("grape",), form="pair", pair="area"),
    Template("pair-soil", Terroir, "factor", "Welke combinatie van gebied en bodem klopt?", factor_kind="soil",
             form="pair", pair="area", exam_term=CLIMATE),
)


def from_templates(ctx):
    g, words, truth, rank = ctx.g, ctx.words, ctx.truth, ctx.rank
    for t in TEMPLATES:
        for edge in g.edges.values():
            roles = edge.roles
            if (type(edge) is not t.edge or not edge.in_scope or t.ask not in roles
                    or any(r not in roles for r in t.needs) or any(r in roles for r in t.without)):
                continue
            members = [k for k in roles[t.ask] if g.nodes[k].in_scope
                       and (t.factor_kind is None or g.nodes[k].kind == t.factor_kind)
                       # a grape named in the wine (Trebbiano d'Abruzzo) gives itself away
                       and not any(words.words(words.name(w)) & words.words(*words.all_names(k)) for w in roles.get("wine", ()))]
            given = {r: ks for r, ks in roles.items() if r != t.ask}
            if not members or not all(g.nodes[k].in_scope for ks in given.values() for k in ks):
                continue
            aromas = t.aroma_text and all(isinstance(g.nodes[k], Aroma) for k in roles.get("effect", ()))
            text = (t.aroma_text if aromas else t.text).format(**words.fill(given))
            base = Draft(id=f"{t.kind}:{edge.id}", kind=t.kind, file=g.country(edge.id), text=text, answers=members,
                         wrong=None, explanation=edge.explanation, nodes=[edge.id, *edge.node_keys],
                         exam_term=edge.exam_term or t.exam_term, taxonomy=t.taxonomy,
                         date_sensitive=edge.date_sensitive)
            if t.form == "pair":   # rows take the template's exam term, not the fact's
                yield as_pair(ctx, replace(base, exam_term=t.exam_term, date_sensitive=False), edge, t)
                continue
            right = truth.also_correct(edge, t.ask, given, t.superlative)
            exclude = right | truth.similar(right)
            if t.unique and any(   # a reverse question is only fair when the given node has one place
                    isinstance(g.nodes[k], Place)
                    and not any(truth.related(k, a) or truth.related(a, k) for a in members)
                    for e in g.edges.values() if e.in_scope and set(e.roles.get(t.unique, ())) & set(given[t.unique])
                    for k in e.node_keys):
                continue
            if t.single and len(members) > 1:   # the fact itself lists several: asked in the not and set forms
                continue
            pool = None
            if t.pool_role:   # e.g. all effects; fall back to nodes of the same sort when there are too few
                # a general question takes them from general facts of its own topic: an effect of a local fact
                # (rondere en zachtere wijn) may well hold in general too, one of winemaking is silly for terraces
                # (aroma effects: from aroma facts in every file, a non-aroma next to vanille gives it away)
                general = lambda e: not any(isinstance(g.nodes[k], Place) for k in e.node_keys)
                aromatic = lambda e: all(isinstance(g.nodes[k], Aroma) for k in e.roles.get("effect", ()))
                like = lambda e: aromatic(e) if aromas else g.country(e.id) == base.file
                pool = list(dict.fromkeys(k for e in g.of_type(type(edge)) if e.in_scope
                                          and not (general(edge) and not (general(e) and like(e)))
                                          for k in e.roles.get(t.pool_role, ())))
                if len(set(pool) - exclude) < N_DISTRACTORS:
                    pool = None
            if "within" in given and isinstance(g.nodes[members[0]], Place):
                # "the most important area of the Steiermark": only places inside it are fair wrong options
                inside = {p.key for w in given["within"] for p in g.descendants(w)}
                pool = [c for c in (pool or rank.pool(members[0])) if c in inside]
            if (t.form == "not" or t.all_wrong) and t.factor_kind == "soil" and any(
                    truth.big(a) for a in given.get("area", ())):
                continue   # absence of a soil is only fair for a small area
            if t.form == "not":   # true options: every stated value of this kind here or in a related place
                stated = [k for k in right if isinstance(g.nodes[k], Factor)
                          and g.nodes[k].kind == t.factor_kind and g.nodes[k].in_scope]
                if len(members) < 2 or len(stated) < N_DISTRACTORS:
                    continue
                where = join([words.the(k) for k in given.get("area", ())])
                wrong = truth.outliers(given.get("area", ()), [c for c in rank.pool(stated[0]) if c not in exclude], None)
                # a value of several places reads as a real option; a very local one (albariza) is too easy
                wrong = [w for w in wrong if len(truth.places_of.get(w, ())) > 1] or wrong
                if not wrong:
                    continue
                say = lambda k, verdict, where=where: f"{cap(words.name(k))}: dit klopt {verdict} voor {where}."
                yield replace(base, answers=wrong, wrong=stated, pick=pick_any,
                              explanation=lambda a, say=say, e=edge: f"{say(a, 'niet')} {e.explanation}",
                              why=lambda k, say=say: say(k, "wel"))
            elif t.form == "whole":
                yield as_misconceptions(ctx, base, edge)
            elif t.form == "set":
                wrong = pool or list(dict.fromkeys(c for k in members for c in rank.pool(k)))
                yield as_set(ctx, replace(base, wrong=wrong, exclude=exclude), all_wrong=t.all_wrong,
                             areas=given.get("area", ()))
            else:
                hand = [x for x in edge.distractors if type(g.nodes[x]) is type(g.nodes[members[0]])]
                best = None
                if hand:   # hand-picked distractors of the fact go first while they are valid, best ranked first
                    pool = [*hand, *(pool or rank.pool(members[0]))]
                    best = lambda qid, a, cands, c, hand=hand: (
                        rank.ranked(qid, a, [x for x in hand if x in cands], c)
                        + rank.ranked(qid, a, [x for x in cands if x not in hand], c))[:N_DISTRACTORS]
                yield replace(base, wrong=pool, exclude=exclude, pick=best)
