# wijntoets.nl

Open-source practice site for the SDEN level 3 wine certificate (Wijnbrevet). Questions are generated from a
knowledge graph (`facts/*.yaml`). Anyone can practise without an account; with an account (magic link) progress
is synchronised and wrong questions can be reported.

Full plan, decisions and phases: `docs/launch-plan.html`
(published copy: https://claude.ai/artifact/434Y2ZDu4Dn3cUN7Z7vQ8Z). Keep it up to date when a decision changes.
Note: the launch plan still uses the Dutch working names (`vragen/`, `generate.py` options, table names); the
names below are the current ones.

## Reference folder (private, never copy wholesale)

`~/code/personal/sden3/graph_poc` is the proof of concept: generator (`generate.py`, `kg.py`), facts, viewer,
local editor (`serve.py`) and trainer template. Port from it file by file. These stay private and must never
enter this repo or its history: `../data/bank.json`, `../index.html`, `ingest/`, `_snapshot/`, `dedupe_*.json`,
`bank_vervangen.json`, `voortgang-artifact.json`, `graph_poc.db`, `FOLLOWUP.md`, and every `bron:` field.

## Language

- Code, identifiers, file and folder names, YAML keys and field names, docstrings, comments, README and
  developer docs are in English.
- Content is in Dutch: the text inside facts (display names, `definition`, `explanation`),
  generated questions, and everything the site shows to users.

## Decisions

- Only graph-generated questions; no question with origin = bank. Free text (`explanation`, `definition`,
  display names) must be our own wording, checked against the private bank and book extracts before publishing.
- Question ID = question kind (a `key` per template, a fixed name per structural generator) + the node keys or
  edge IDs it is about. Anchors only, never chosen options or list positions. Node keys and edge IDs are
  permanent; fix spelling via `name:`, real renames go in `facts/_renamed.yaml`.
- `version` = 8 hex of hash(question + answer, plus items for map/sort/split). Distractors and explanation excluded.
- Distractors (and chosen members) are sticky: `generate.py` reads committed `questions/*.jsonl` and keeps them
  while valid. `--refresh-distractors [file]` re-picks; that is always its own commit.
- Output: `questions/<country>.jsonl`, one question per line, sorted by ID, fixed key order, plus
  `questions/index.json`.
- Contributors generate locally and commit. CI reruns the generator and fails on any difference, fails when an ID
  disappears without a deleted fact or `_renamed.yaml` entry, and posts a PR summary. CI never commits.
- Hosting: Cloudflare Worker with static assets (PR previews), one Supabase free project in EU (auth,
  `question_versions`, `rounds`, `user_answers`, `progress`, `user_reports`), Brevo SMTP, domain wijntoets.nl.
- Every practice round and exam is logged with its answers; anonymous rounds carry no identifier. Accounts without
  sign-in or answer for 6 months are deleted by a daily `pg_cron` job (progress deleted, rounds kept anonymous).
- Anyone can report a problem with a question, node or edge; reports are triaged in the Supabase dashboard.
- Licences: code MIT, content (`facts/`, `questions/`, `maps/`) CC BY-SA 4.0. No "SDEN" in name or logo;
  disclaimer that this is independent.
- Solo maintainer; `main` protected, PR + green CI required.

## Facts layout and keys

- `facts/_*.yaml` hold shared nodes (styles, grapes, EU categories, terroir factors). `facts/<country>/*.yaml` hold a
  country, split by topic (`places`, `labels`, `grapes`, `terroir`). The folder decides the country and so the
  questions file: everything under `facts/austria/` ends up in `questions/austria.jsonl`. Each shared file is one
  topic and writes to `questions/general/<topic>.jsonl` (`GENERAL_TOPICS` in `graph/loader.py`: file, Dutch name,
  exam terms; `_shared.yaml` is `grapes`, `_terroir.yaml` is `terroir`). A question goes to the file of the node or
  edge in its ID (the anchor; a synonym: the place), so moving a fact to another topic file
  moves its questions and keeps their IDs and sticky distractors.
- Node keys and edge IDs are lowercase ASCII slugs (`gruener-veltliner`, `niederoesterreich`; ä/ö/ü as ae/oe/ue).
  Display text goes in `name:`. The loader rejects anything else.
- Country prefix (`at-`) on every edge ID and on keys whose meaning is country-specific (levels, classifications:
  `at-kabinett`). Generic nodes (soils, traits, grapes) have no prefix, even when only one country uses them yet;
  move them to a shared file when a second country does, the key stays.
- `in_scope: false` = shown on the map or used as context/distractor only, no questions of its own. The SDEN exam
  term list names headline terms only (fendant is listed, chasselas is not, yet it is asked), so keep supporting facts
  in scope.
- Rankings that follow from numbers (largest area) are not stored as claims; the generator computes them.

## Graph schema

`graph/nodes.py`: one pydantic model per node type (`Place`, `Grape`, `Wine`, `Style`, `Level`, `Concept`, `Factor`,
`Aroma`, `Dish`, `Producer`); `graph/edges.py`: one thin class per hyperedge type whose roles are fields (`GrapeSet`,
`Causation`, `ZoneMember`, ...; no default = required). A field holding node keys is annotated
`Annotated[Key(s), RefTo("Place", ...)]` with the node classes allowed (`graph/fields.py`); `graph/loader.py` reads a
file into a `FactsFile` and `graph/graph.py` (`Graph`) checks those references across files and indexes the edges.
`Factor.kind` and `Concept.kind` are enums (`FactorKind`, `ConceptKind`): a new kind is added there first. The YAML
keeps roles under `roles:`; `edge.roles` gives the filled roles in declaration order. `GrapeSet` holds the important grapes of an area ("kenmerkend", "veel
verbouwd", "aangeplant" are one relation); superlatives are `MostPlanted` and `Flagship`. `Concept.question` replaces a generated question text that reads oddly, `Concept.similar` lists definitions that
also read as right. `Factor.similar` lists
factors that read as the same thing (heuvellandschap ~ glooiende hellingen); they never appear as a wrong option next
to each other. `Place` carries `lat`, `lon`, `hectares`, `hectoliters` (None = not stated) and
later `bbox`. Informal groupings (banks, north/middle/south) are `Place` nodes of kind `zone` linked via
`ZoneMember` edges; a `ZoneSet` edge groups the zones that divide one area, and `closed: true` (also on `LevelOf`) says the member lists are complete, which allows NOT and all-of questions. `Causation` takes a `Factor` or `Concept` (method, disease, practice) as cause and also an `Aroma` as effect; general causes have no `context`. `Measure` stores a number with a unit (`quantity` slug, `low`, optional `high`, `unit`; one unit per quantity) for any subject, optionally per `area` or `style`; `quantity: month` holds month numbers 1-12 per hemisphere (`northern-hemisphere`/`southern-hemisphere`, a closed zone set; each country's `ZoneMember` sits in its own `places.yaml`). `Remedy` links a problem to what helps against it. `HasAroma` links a grape, wine or place (optionally per `area` or `style`) to its typical aromas; the aroma wheel is in `facts/_aromas.yaml` (`Aroma` depth 1 category, 2 group, 3 aroma, via `parent`). `Grape.profile` and `Wine.profile` score `PROFILE_SCALES` (acidity, tannin, body, sweetness, alcohol) 0-10. A `Concept` of kind `group` (with `closed`) groups the concepts whose `group:` points at it; `sequence` + `rank` on a `Concept` make it a step of a process. Styles (white, red, sparkling, sweet, ...) are nodes, not a colour hub.

## Generator

`uv run python generate.py` writes `questions/<country>.jsonl` and `questions/index.json`; the code is in `generator/`:
`output.py` (the `Question` model, the JSONL contract), `build.py` (`Draft`: everything a kind decides about one
question; `Generator.build` picks answer and distractors), `forms.py` (set, table row, misconceptions, order),
`truth.py` (what else counts as right: the fairness rules below), `rank.py` (distractor ranking), `dutch.py` (wording)
and `kinds/` (one module per topic, listed in `kinds.KINDS`). A new kind is one `Template` line when it is "edge type,
asked role, form", else a function in `kinds/` yielding Drafts, plus a test. Every question is
single-answer with 3 options (answer + 2 distractors), like the exam. An option is a node, a set, a table row
"gebied – druif", a statement ("Welke bewering over X is juist?"), an order, or the wrong value in a NOT question ("Welke bodem hoort NIET bij de Wachau?").
Fairness rules: both wrong sets keep the same true members but one and each adds its own wrong member, so counting
members gives nothing away and no single wrong member rules out both (soil sets: only wrong members); a terroir fact listing several values of one kind
gets NOT and set questions instead of "which one"; reverse questions (grape → area) only when the grape belongs to no
other place in any fact; a wrong effect is explained by what it results from ("In Sauternes is X een gevolg van Y", `Factor.plural` for "zijn"), written
wrong effects (`distractors:`, out-of-scope factors with a `reason:`) have the shape of the answer, and two `similar` factors are never
both wrong options; effects further down a cause chain (and causes further up), other effects of the same cause
anywhere, and every cause and effect of a fact about the same or a related place count as right; `within` claims take wrong options from inside that place. A NOT question's wrong options are values the facts state for the place or a region around it
(never a merely unknown value or a relative climate); "typisch voor" asks only an area's first listed style; the two
wrong grapes of a question come from different places; a superlative (flagship) never offers a grape grown there. Unstated
is not false: a NOT answer must be placed clearly elsewhere by the facts (≥ 100 km away), and soil absence (NOT,
all-wrong soil sets, wrong soil rows and statements) is only asked for subregions and appellations without areas of
their own (not for a district like the Médoc); grapes of the whole country are never wrong for one of its areas; a
wrong grape, climate or location must be placed by the facts ≥ 100 km away and in another country, and the climate of
a country or region holds for its areas; a colour is only wrong for an area (or the region around it) whose facts give
one colour (Sancerre makes red and white, so rosé is unknown there); relative climates (`Factor.relative: true`, "wat warmer ...") are never
options; a style never appears next to its part or whole (wit and droge witte wijn, zoet and edelzoet); label terms
for the same sweetness (demi-sec, halbtrocken, feinherb) are never wrong definitions for each other; cause options
are the fact's misconceptions only (skipped with fewer than 2): `misconceptions:` lists node keys, one statement
each so a wrong cause reads like the answer (new ones go in the shared files when generic), and a statement fact
fills its own sentence with them; hand-picked
`distractors:` are ranked; NOT answers prefer values of several places; place options come from the same country
when there are enough; islands are left out of north/south, which compares places of one kind only; no NOT form for
location; wrong pair rows never use an area containing or inside another one in the question; north/south only with
≥ 0.3° latitude between options and less east-west than north-south offset; wrong soils in sets and rows also come
from ≥ 100 km away; size: only "largest", no ranking; "below" takes wrong options from the asked level up; a place
whose name gives its region away (holds it, is held by it, or shares a word used only within one area: Mâcon-Villages
/ Mâconnais, Nuits-Saint-Georges / Côte de Nuits, Languedoc / Languedoc-Roussillon) is never the answer of a place
question, and a row whose area names its value (Muscat de Rivesaltes – muscat) is never the answer; located-in never
offers a region that spreads around the parent (Zuidwest-Frankrijk around Bordeaux) or shares a zone with it;
contains never offers the area itself or a place lying in a region around it without being a part like it (Côtes du
Rhône for the Noordelijke Rhône); multi-cause answers get wrong options with as many causes, none shared; a general cause or remedy question (no place) takes
wrong options only from general facts of its own topic file; a measure's wrong values never overlap the right one
and are values of other subjects of the quantity (too few: no question); numbers in Dutch (12,5; 12–18 °C; months as
september–oktober), a month measure is asked per hemisphere only (per country it is the same question); wrong options of a
group question are members of sibling groups (members of the same kind); wrong aromas are aromas of other subjects of the same colour (another colour only when there are too few), never from a wheel group of any aroma the subject has; "most tannin" (computed from profiles) only offers grapes scoring at least 3 lower than the top. Kinds: the `TEMPLATES` table (edge type, asked role, form) plus
`from_statements`, `places`, `levels`, `groups` and `terms` (`located-in`, `contains(-all)`, `largest`,
`noordelijkst`/`zuidelijkst`, `highest`, `order` (levels, and `Concept.sequence` steps by `rank`), `below`, `zone(-member/-not/-all)` (NOT only with 3+ zones: with two it repeats zone-member of the other; no all-of over countries), `group(-not/-all)`, `level(-member/-not/-all)` (château questions end in `:producer`, so the ID stays when a level gains a place; a château holding a like-named level anywhere, out of scope too, is never a wrong option), `definition`, `synonym(-of)`) and `numbers` (`measure`, `measure-highest`/`-lowest`, `aroma`, `profile-most`).
Each question carries `exam_term` (SDEN toetsterm; template default, `exam_term:` on an edge overrides; a definition takes that of a fact about the
term in its own file, else that of its topic file), `taxonomy`
(kennis/inzicht), `topic` and `date_sensitive`; each distractor an `explanation`. Distractors are ranked by shared
neighbours (IDF cosine), map distance, spelling and country; synonyms and spelling variants of the answer are never
options. `distractors:` on an edge are used first, `misconceptions:` first in cause and statement questions.
A question is skipped when it would give the answer away or has fewer than 2 fair distractors. Wording comes from
the facts: `article` (de/het/een) and, for places, `preposition` ("bij de Neusiedlersee").
Private exam notes (never commit): `docs/private/sden-exam.md`.

## Review

- `uv run python -m graph.review [--country austria]`: duplicates and gaps in the facts (places without style,
  grapes, hectares, hectoliters or coordinates; duplicate texts, names, edges; unused nodes).
- Skills in `.claude/skills/`: `graph-review` (facts audit) and `question-review` (turn ratings exported from the
  viewer into general fixes).
- `uv run python view.py`: graph viewer and question browser with an editor (`graph/editor.py`) that writes straight into the YAML.

## Site

- `site/`: vanilla HTML/CSS and ES modules, no framework, no build step. `js/questions.js` loads the bank,
  `js/progress.js` is the only place that stores progress (localStorage, synced with the account when logged in),
  `js/backend.js` the only one that talks to Supabase (login, round logging, reports; off while `js/config.js` has no URL), `js/question-card.js`
  renders a question. Questions sharing the anchor in their ID form a family (`questions.family`): a round or exam
  takes one per family while it can, and smart practice keeps a question back for 3 days after a sibling was answered. One script per page (`oefenen.js`, `examen.js`, `voortgang.js`, `account.js`); `onKeys()` in `question-card.js` handles A/B/C and the arrow keys.
- Header and footer live once in `site/partials/`; pages hold `<!-- header -->` and `<!-- footer -->`, filled in by
  `build_site.py` (build and `--serve`), which also marks the current nav link (study pages and the
  exam page count as Leren, whose hub is `uitleg.html`).
- `pages.py` generates the study pages at build time (`oefenvragen-<land|onderwerp>.html` and `uitleg.html`): edge
  explanations, definitions, example questions and an SVG map per country (outlines in `maps/countries.json`; `js/map.js` zooms it).
  Facts, definitions and examples carry `data-report` (edge, node, question) and `data-id`; `js/study.js` adds the
  report button (`reportButton` in `question-card.js`, same `report` function, target type edge/node/question) and
  headings and facts link to `graaf.html#graaf/<node key>`. Nothing generated to commit.
- `uv run python build_site.py [--serve]` builds `build/site/` (with `sitemap.xml` listing every `site/*.html`); the graph page (`graaf.html`) and the question list (`vragen.html`) show the viewer in an iframe below the site header; framed there, the viewer hides its own tabs and a switch loads the other page. The site uses `view.build(public=True)` (`build/viewer.html`): no editor, Dutch side panel, rating tools only with `?dev=1`; `view.py` stays the local editor.
- Hosting is a Cloudflare Worker with static assets (`wrangler.jsonc`), deployed only by `.github/workflows/deploy.yml`.

## Database

- Overview of tables, functions, retention and environments: `docs/database.md`. Keep it and the `comment on`
  descriptions in the migrations up to date when the schema changes.
- Migrations never name a schema (no `public.`, no changes to `auth`, `cron` and the like; `supabase/check-migrations.sh`): prod is `public`, each PR gets `pr_<number>` in the same
  project. `sync_questions.py` syncs `questions/` into `question_versions` (CI runs it).
  The browser reads only its own `progress`; every write goes through a `security definer` function.
- `supabase start` runs it locally (Docker), `supabase test db` runs the pgTAP tests. `maintenance.yml` keeps the
  free project awake and takes an encrypted backup every 3 days. `supabase/config.toml` is for
  local runs only; never `supabase config push`.

## Conventions

- Python via uv. Site: vanilla HTML/JS, no framework.
- `uv run ruff check .` and `uv run pyright` clean; every function typed and documented, absolute imports only.
  `uvx pre-commit install` once runs ruff on every commit (`.pre-commit-config.yaml`).
- Tests mirror the code: `tests/graph/`, `tests/generator/`, `tests/generator/kinds/test_<kind module>.py`.
