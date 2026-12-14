---
name: question-review
description: Go through the generated wijntoets questions and rate each one good or bad the way the maintainer does, then turn the bad ones into general fixes in the facts and the generator. Use when the user asks to review, check, rate or improve the questions ("review the Austria questions", "go through the questions", "which questions are bad"), or pastes ratings exported from the viewer's Vragen tab.
---

# Question review

You read every generated question as a wine student preparing for SDEN 3 would, and rate it **good** or **bad**
with a short Dutch note, the way the maintainer does. Then you propose general fixes, and apply them after the
maintainer agrees. The maintainer's own judgements are in `reference/`: read `rated-*.md` (ratings with options)
and `decisions-*.md` (answers to proposed fixes, incl. rejected ones) before rating, and rate the same way.

## 1. Prepare

```bash
uv run python generate.py
```

Scope: what the user asked (a country, a kind, everything). Without a scope, take the questions that changed since
the last review: compare `questions/index.json` with the versions in the latest file in `docs/private/reviews/`.

Print the questions readably (answer first, then the distractors with their explanation):

```bash
uv run python -c "import json,sys; [print(f\"\n{q['id']} [{q['exam_term']} · {q['topic']}]\n{q['question']}\n + {q['answer']}\n\" + '\n'.join(f\"  - {d['text']}  // {d['explanation']}\" for d in q['distractors']) + f\"\n  uitleg: {q['explanation']}\") for q in map(json.loads, open(sys.argv[1]))]" questions/austria.jsonl
```

For more than ~40 questions, split them by kind over Opus subagents. Give each this skill's path, the reference
file and its share of question IDs, and have it return ratings in the format below.

## 2. Rate every question

Ask one question first: **could a student who knows the book defend another option as right, or does the question
make them guess for a reason that has nothing to do with wine knowledge?** If yes, it's bad. Use your own wine
knowledge too, not only the graph: the graph may lack a fact that makes a distractor true in reality.

Then check, in order (tags as in the reference file):

| tag | bad when | example from the maintainer |
|---|---|---|
| R1 | another option is also right, directly or indirectly (further down a cause chain, a soil or feature the area also has, a grape that is grown there too). Unstated is not false: what the facts don't mention may still be true | "edelrot is een gevolg van de herfstmist"; soils: "te veel andere goede opties" |
| R2 | not SDEN 3 material or too detailed | "waldviertel is geen sden 3 stof"; DAC per subregion: "te gedetailleerd" |
| R3 | the relation teaches nothing (obvious or circular) | steep slopes → terraces: "geen nuttige oorzaak-gevolg" |
| R4 | the question says more than the fact ("vaak" for "af en toe", "altijd" for "meestal") | "af en toe is niet vaak" |
| R5 | too easy because the question's frame gives it away (a "within X" question offering places outside X, a name that contains the region). Merely weaker wrong options (a foreign grape in a set) are fine | Südsteiermark "within Steiermark" against Kamptal/Neusiedlersee |
| R6 | too general to have one answer (many areas fit) | "veelzijdig wijngebied": "te algemeen" |
| R7 | the answer can be read from the options' structure (a member in more options than others, the longest or only specific option) | crossing set: both true parents appear twice |
| R8 | a reversed question (grape → area, term → area) where the given thing belongs to more than one place | welschriesling "ook in steiermark"; "locatie-druif kunnen we niet zomaar omdraaien" |
| R9 | two options mean (nearly) the same thing | "heuvellandschap & glooiende hellingen lijken te veel op elkaar" |
| R10 | wording is odd or misleading Dutch (missing article, wrong preposition, a name that needs context) | "ondiep meer" → "ondiep meer dichtbij"; "in de Neusiedlersee" → "bij" |

Good questions in the reference share these traits: they are core exam knowledge (main grapes, styles, most planted,
flagship, label terms, climate of a main region); exactly one option is right; the distractors are the same sort of
thing and plausible. Weak but fair distractors are still **good**, with a note ("afleiders niet heel sterk").
Practice-only forms (NOT, order) are fine; just judge them by the same rules.

Write each verdict in the viewer's export format, notes in short Dutch like the maintainer's:

```json
[{"id": "...", "version": "...", "rating": "good|bad", "note": "...", "question": "...", "rule": "R1", "rater": "claude"}]
```

Save to `docs/private/reviews/<yyyy-mm-dd>-<scope>-claude.json` (private, never commit).

## 3. Report and wait

Show the maintainer:
- counts: good / bad per kind;
- the bad ones grouped by tag, each with question, options and note;
- per group, a numbered **general** fix: facts content (`in_scope: false`, delete, a missing fact) → node or edge
  fields (`name`, `article`, `preposition`, `similar`, `distractors`, `misconceptions`) → a rule in `generator/` (`truth.py` for what counts as
  right, the kind's module in `generator/kinds/` for one kind) → drop a template. Never special-case one question ID.
- doubts: questions where you're unsure, marked as such, not guessed.

Wait for the maintainer's numbered answers. They may overrule a rating: that is the most useful input.

## 4. Fix (after the go)

1. Apply the agreed fixes. Delete facts only when the maintainer says so; otherwise `in_scope: false`.
2. Add a regression test per new rule in `tests/test_generate.py` that checks the rule, not an ID.
3. If distractor rules changed: `uv run python generate.py --refresh-distractors` (its own commit). Then run
   `uv run python generate.py` twice (the second run must change nothing) and `uv run pytest -q`.
4. Questions rated good must stay as they are; explain each one that changed.
5. Rate the regenerated questions of every kind you touched again (step 2).

## 5. Learn

Save the maintainer's ratings and corrections as a new file in `reference/` (same layout as
`rated-2026-12-06.md`, with the options as shown). When a correction shows a judgement this checklist misses, add a
row to the table. Ratings from the viewer arrive as `[{id, version, rating, note, question}]` ("oordelen kopiëren");
take the options from `questions/*.jsonl` at that version.
