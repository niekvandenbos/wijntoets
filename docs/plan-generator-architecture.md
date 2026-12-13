# Plan: pydantic facts and a modular generator

Goal: facts parsed and validated by pydantic models, and a generator where adding or changing a question kind touches
one small module instead of a 1350-line class. Every step is a pure refactor: `uv run python generate.py` must leave
`questions/` byte-identical (CI already fails on any diff), so the committed bank is the regression test.

## What hurts today

- `generate.py` is one `Generator` class mixing six concerns: Dutch wording, distractor ranking, "what else is true"
  fairness logic (`also_correct`, `outliers`, `far`, `overlaps`, ...), option forms (one, set, pair, whole, NOT,
  order), the `TEMPLATES` table and seven hand-written sources (`from_structure` alone is ~290 lines, levels ~75).
- `question()` takes 15 parameters, several of which are "a value or a callable" (`pool`, `explanation`). Options are
  told apart by shape (str key, sorted tuple = set, 2-tuple = row, `("misconception", text)`).
- `Template` grows a flag per special case (`single`, `unique`, `all_wrong`, `aroma_text`, `factor_kind`, ...);
  most apply to one form only. A typo in `ask`/`needs` silently yields zero questions.
- Edge roles are `dict[str, tuple]` read by string everywhere. Role types, required roles and node references live in
  three places (`_edge(...)` arguments, `REFERENCES`/`LIST_REFERENCES` in the loader, `Graph.validate`), and the edge
  classes are built with `type()` and a fake `__annotations__` (`quantity=""` to say "str").
- Questions are plain dicts kept in order by `KEY_ORDER`, checked by an ad-hoc `check()`.
- Many loops scan every edge inside a loop over edges (`also_correct`, `edges_of`, `unique`). 4.5 s now; it grows
  quadratically with the facts.

## Target layout

```
graph/
  fields.py      shared field types; RefTo marks a field of node keys and its allowed node classes
  nodes.py       pydantic node models
  edges.py       pydantic edge models (roles are fields), AnyEdge
  loader.py      FactsFile model (one YAML file), read_facts
  graph.py       Graph (cross-file references, indexes, lookups)
  review.py
generator/       (not questions/: that is the output folder)
  output.py      Question, Distractor: the JSONL contract, validated (replaces KEY_ORDER and check())
  build.py       Draft + build(): sticky picks, give-away checks, picking, explanations -> Question
  forms.py       one / set / pair / whole / not / order: turn members + wrong values into options
  truth.py       what counts as right here: related, also_correct, outliers, far, overlaps, country_grapes, parts
  rank.py        pool, ranked, feature vectors, cosine, km
  dutch.py       name, the, in_, join, fill, numbers, months
  kinds/
    __init__.py  KINDS: the list of sources, in output order
    templates.py Template table + from_templates (edge type, asked role, form)
    places.py    located-in, contains(-all), largest, noordelijkst/zuidelijkst
    levels.py    highest, order, below, level(-member/-not/-all)
    groups.py    group(-not/-all), zone(-member/-not/-all)
    terms.py     definition, synonym(-of)
    causes.py    chain
    statements.py
    numbers.py   measure(-highest/-lowest), aroma, profile-most
generate.py      CLI only: load, Generator, write
```

Pydantic at the boundaries (YAML in, previous JSONL in, JSONL out). Internals (`Draft`, forms, truth) stay plain
dataclasses and functions: they hold callables and are built thousands of times, and validation buys nothing there.

## Facts models

One annotation per reference, read by both the loader and the viewer's editor schema:

```python
class RefTo:
    """Metadata: the node class(es) a key must point at. Checked by Graph, which sees every file."""
    def __init__(self, *types: str): self.types = types

def _tuple(v): return (v,) if isinstance(v, str) else tuple(v)

Slug = Annotated[str, StringConstraints(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$")]
def Ref(*types):  return Annotated[str, RefTo(*types)]
def Refs(*types): return Annotated[tuple[str, ...], BeforeValidator(_tuple), RefTo(*types)]

class Node(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")   # a misspelt YAML field is an error with its path
    key: Slug
    name: str
    article: Literal["de", "het", "een"] | None = None
    synonyms: tuple[Synonym, ...] = ()
    in_scope: bool = True

class Place(Node):
    kind: PlaceKind
    located_in: Ref("Place") | None = None
    lat: float | None = Field(None, ge=-90, le=90)
    ...

class Edge(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    id: Slug
    explanation: str
    ...
    ROLES: ClassVar[dict[str, tuple[str, ...]]]   # filled per subclass from the fields that carry RefTo

    @model_validator(mode="before")
    @classmethod
    def _lift_roles(cls, v):   # YAML keeps `roles: {area: x}`; the model has a field per role
        return {**{k: x for k, x in v.items() if k != "roles"}, **v.get("roles", {})}

    @property
    def roles(self) -> dict[str, tuple[str, ...]]:   # generic access, as today: only filled roles
        return {r: getattr(self, r) for r in self.ROLES if getattr(self, r)}

class GrapeSet(Edge):
    type: Literal["GrapeSet"]
    area: Refs("Place")            # no default = required
    grape: Refs("Grape")

class Measure(Edge):
    type: Literal["Measure"]
    subject: Refs("Node")
    area: Refs("Place") = ()
    quantity: Slug
    low: float
    high: float | None = None
    unit: str
    # model_validator: high > low; months 1-12

AnyEdge = Annotated[Union[tuple(Edge.__subclasses__())], Field(discriminator="type")]

class FactsFile(BaseModel):
    model_config = ConfigDict(extra="forbid")          # replaces SECTIONS
    places: dict[str, Place] = {}
    ...
    edges: list[AnyEdge] = []
    synonyms: dict[str, list[Synonym]] = {}
    # model_validator(mode="before"): put each mapping key into its node as `key`, `name` defaults to the key
```

What moves where:

| Today | After |
|---|---|
| `_node`, `_edge`, enum coercion, tuple coercion in the loader | `FactsFile.model_validate(yaml)` |
| `SECTIONS` / unknown-section check | `extra="forbid"` on `FactsFile` |
| `_edge(name, roles, required, **fields)` with `type()` | one plain class per edge type |
| `Edge.__post_init__` role checks | role fields (`extra="forbid"`, no default = required) |
| `REFERENCES`, `LIST_REFERENCES`, `ROLE_TYPES` | `RefTo` metadata; one generic walk in `Graph.validate` |
| slug, profile 0-10, style_shares 0-1, rank-with-sequence, Measure numbers | field constraints / model validators per model |
| unit per quantity, closed zone sets, zone kinds, cycles | stay in `Graph.validate` (they need the whole graph) |
| `dataclasses.replace` (synonyms from another file) | `model_copy(update=...)` |
| `view.py` schema via `dataclasses.fields` | `cls.model_fields` + `RefTo` metadata |

YAML stays exactly as it is: no content churn, contributors see nothing change. `edge.roles[...]` keeps working, so the
generator needs no edits in this step; it moves to attribute access (`edge.area`) gradually.

`Graph` gains indexes built once after loading: edges by type, edges by node, children by place. The inner
`for e in self.g.edges.values()` scans become lookups.

## Question models

```python
class Distractor(BaseModel):
    text: str
    explanation: str = Field(min_length=1)

class Question(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    id: str                                            # field order = JSONL key order
    version: str
    kind: str
    exam_term: ExamTerm                                # Literal of the toetsterm codes
    taxonomy: Literal["kennis", "inzicht", "toepassing"]
    topic: str
    question: str
    answer: str
    distractors: tuple[Distractor, Distractor]         # exactly N_DISTRACTORS
    explanation: str
    date_sensitive: bool
    nodes: list[str]
    # model_validator: options unique (case-insensitive), no "{" or "}" left
```

Written with `json.dumps(q.model_dump(), ensure_ascii=False)` so the bytes stay the same (`model_dump_json` escapes
differently). `read_previous` returns `Question`s. A JSON schema for the site tests can be exported from it later.

## Kinds

A kind is a function `(ctx) -> Iterable[Draft]`; `ctx` holds the graph, `truth`, `rank` and `dutch`. `Draft` is the
current `question()` argument list as one named object:

```python
@dataclass
class Draft:
    id: str
    kind: str
    file: str | None
    text: str
    answers: list                  # valid answers; one is chosen, sticky
    wrong: list                    # candidates (already filtered by the kind)
    explanation: str | Callable
    nodes: list[str]
    exclude: set = field(default_factory=set)
    label: Callable | None = None  # option -> text (default: node name)
    pick: Callable | None = None   # default: rank.ranked
    why: Callable | None = None    # default: truth.why
    avoid: tuple[str, ...] = ()
    together: bool = False
    exam_term: str = REGIONS
    taxonomy: str = "kennis"
    date_sensitive: bool = False
```

`Generator.build(draft) -> (file, Question) | None` is the old `question()`; `forms.as_set`, `as_pair`,
`as_misconceptions` and `as_order` were `set_question`, `pair_question`, `whole_question` and `order_question`, and
take and return a `Draft`.

Adding a kind:

1. An edge-driven kind ("edge type, asked role, form") is one `Template` line, as now. `Template` checks itself at
   import: `ask`, `needs` and `without` must be roles of `edge` (`edge.ROLES`), so a typo fails instead of yielding
   nothing. Flags that belong to one form move into that form's arguments.
2. Anything else is a function in the matching `kinds/` module, added to `KINDS`.
3. A test in `tests/test_generate.py` on a small graph, asserting the `Draft` (no ranking or stickiness involved).

The fairness rules now in one AGENTS.md paragraph move into the docstrings of `truth.py` and of each kind, where they
are enforced; AGENTS.md keeps a short pointer.

## Order of work

Done (branch `refactor-pydantic`), each step checked against a snapshot of the old generator in three modes (normal
run, `--refresh-distractors` on every file, and no previous questions): byte-identical.

Each step is its own commit with an unchanged `questions/`.

1. `pydantic` dependency, models, `FactsFile`, `RefTo` validation, `view.py` schema. Generator untouched.
2. `Question` / `Distractor` output models; drop `KEY_ORDER` and `check()`.
3. Split `generate.py` into the package, pure moves: `dutch`, `rank`, `truth`, then `build` + `forms`, then `kinds/`.
4. `Draft` replaces the `question()` argument list; `Template` validation.
5. Graph indexes; replace full edge scans.
6. Unit tests for `truth.py` (the riskiest logic, now tested only through whole questions).

New kinds (below) come after step 4, so they land in the new structure.

## Question kinds vs the 2019 practice exam

Current bank: 1567 questions, 60 kinds. Exam patterns from `docs/private/sden-exam.md`:

| Exam pattern (count of 60) | Our kinds (count) | Status |
|---|---|---|
| Tasting: identify wine/grape in a glass (6) | `aroma` (10), `profile-most` (3) | **Gap**, 10% of the exam and 2 must be right |
| Which statement is true (7) | `statement` (16) | Partial: only about an area; exam asks about a wine (cava, port), a country (Chile, Luxembourg), terms |
| Place hierarchy, child -> parent (5) | `located-in` (144), `contains` (48) | Covered, except child -> country (Mendoza -> Argentinië): skipped when the parent is the country |
| Region -> grape(s) (4) | `grape-set`, `-all`, `most-planted`, `flagship`, `wine-grape` | Covered; Q17 asks two regions at once (two-column) |
| Region -> wine type (4) | `area-style` (65), `area-styles` (4) | Covered |
| Matching row in a table (4) | `pair-grape` (146), `pair-soil` (21) | Partial: Q41/Q42 have fixed column headers (Toscane / Umbrië, wit / rood); Q13 pairs wine and serving temperature |
| Set where all share a property, "uitsluitend" (4) | `*-all` sets | Partial: no grapes-by-colour (Q39), areas-by-country (Q49), areas-by-colour (Q23) |
| Term -> definition (4) | `definition` (150) | Covered |
| Description -> term (2) | none | **Gap**, reverse of `definition`, no new facts needed |
| Geography: soil, largest, harvest timing, where in country (4) | `terroir-*`, `largest`, `measure` (month) | Mostly; Q51 "waar in Oostenrijk" (compass direction) missing |
| Process: when does a step happen (3) | `order` (22) | Partial: only full orders, not "before/during/after fermentation" |
| Number / range (2) | `measure` (4) | Covered, thin facts (7 Measure edges) |
| Hierarchy: highest class, classification fact (2) | `highest`, `below`, `level-*` | Q16 (most specific appellation: Pessac-Léognan > Graves > Bordeaux) missing |
| Technique -> region / wine (2) | `production` (9) asks the method | Reverse (method -> area/wine) missing |
| Grape -> region (1), region with property (1), synonym (1), subregions set (1), fault -> smell (1) | `grape-area`, `claim`, `synonym(-of)`, `contains-all`, `cause-effect-general` | Covered |
| Wine with property: drink young (1) | none | Gap; `Maturation` has 1 edge and no kind |
| Food pairing (1) | none | Gap; `Pairing` has 2 edges and no kind |

Facts that produce nothing: `AppliesTo` (24 edges), `Pairing` (2), `Maturation` (1); `DesignationFor` has three
templates but no edges. `_service.yaml` (6b.3) and `_alcohol.yaml` (5b.3) are listed in `GENERAL_TOPICS` but don't
exist, so the exam mode has no questions for two toetstermen.

Balance against the toetsmatrijs: 4.3 is 54% of the bank (63% of the exam), 5a.3 18% (3%), 2c.3 16% (3%); inzicht is
13% (25%). The exam mode samples per term, so this only matters for free practice, but it shows where kinds are cheap
(definitions, levels) and where they are missing (inzicht).

### Gaps by value per effort

1. `term` (description -> term): reverse of `definition`, 150 definitions ready. Exam Q8, Q11.
2. Wine kinds from `docs/plan-wine-and-country-questions.md` (`wine-grapes`, `wine-made`, `Maturation`) plus an
   `AppliesTo` kind ("Welk classificatiesysteem geldt in ...?"): facts already there.
3. Country level: `area-country` and `country-areas` (Q47, Q49, Q56), also in the wine/country plan.
4. Two-column form: two given subjects, the answer is the pair of values (Q17 Haut-Médoc / Pomerol, Q41, Q42). Reuses
   the pair machinery.
5. Property sets: grapes all of one colour (Q39), areas all making red (Q23).
6. Statements keyed on any subject (wine, country, concept), not only an area (Q45, Q48, Q50, Q53).
7. Step timing from `Concept.sequence` ranks: "Wanneer gebeurt X?" -> "voor / tijdens / na de gisting" (Q7, Q10, Q46).
8. Facts tasks: `_service.yaml` (serving temperatures, glassware, bottle sizes, pairings) with a `Pairing` kind and
   wine–temperature rows (Q13, Q58); `_alcohol.yaml` (Q59).
9. Tasting (6a.3): "Welke wijn past bij deze proefnotitie?", the note built from `Wine.profile`, `HasAroma` and style,
   the options from the SDEN tasting list. Biggest gap by exam weight; needs `Wine` nodes for the tasting list first.
10. Compass direction from coordinates and hectares (Q51) and most specific appellation from `located_in` (Q16).

## Also noticed

AGENTS.md says `version` hashes "question + answer, plus items for map/sort/split"; the code hashes question + answer
only and there are no map/sort/split forms. One of the two should change.
