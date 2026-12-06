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
- Content is in Dutch: the text inside facts (display names, `definition`, `explanation`, `misconceptions`),
  generated questions, and everything the site shows to users.

## Decisions

- Only graph-generated questions; no question with origin = bank. Free text (`explanation`, `definition`,
  `misconceptions`) must be our own wording, checked against the private bank and book extracts before publishing.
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
- Hosting: Cloudflare Pages (static, PR previews, no build step), Supabase free in EU (auth, `progress`,
  `answers`, `answers_daily`, `reports`), Brevo SMTP, domain wijntoets.nl.
- Every answer is logged; anonymous answers without any identifier. Accounts inactive 6 months are deleted
  (answers anonymised). Raw answers older than 6 months are summed into `answers_daily`.
- Licences: code MIT, content (`facts/`, `questions/`, `maps/`) CC BY-SA 4.0. No "SDEN" in name or logo;
  disclaimer that this is independent.
- Solo maintainer; `main` protected, PR + green CI required.

## Graph schema

`graph/model.py`: one dataclass per node type (`Place`, `Grape`, `Wine`, `Style`, `Level`, `Concept`, `Factor`,
`Aroma`, `Dish`, `Producer`) and one thin class per hyperedge type with fixed roles (`Characteristic`, `GrapeSet`,
`Causation`, `ZoneMember`, ...). `Place` carries `lat`, `lon`, `hectares`, `hectoliters` (None = not stated) and
later `bbox`. Informal groupings (banks, north/middle/south) are `Place` nodes of kind `zone` linked via
`ZoneMember` edges. Styles (white, red, sparkling, sweet, ...) are nodes, not a colour hub.

## Conventions

- Python via uv. Site: vanilla HTML/JS, no framework.
