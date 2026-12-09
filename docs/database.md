# Database

One Supabase free project in the EU holds accounts (magic link), the answer log, progress per account and reports.
The site stays static: if Supabase is down, practising still works and only logging and syncing pause.

Schema: `supabase/migrations/`. Every table, column and function also has a description in the database itself
(`comment on`), visible in the Supabase dashboard.

## Tables

| Table | One row per | Written by | Readable by the browser |
|---|---|---|---|
| `question_versions` | question version ever served | CI question sync | no |
| `rounds` | practice round or exam | `log_round` | no |
| `user_answers` | answer in a round | `log_round` | no |
| `progress` | account | `log_round`, `merge_progress` | own row only |
| `user_reports` | reported problem | `report` | no |

```mermaid
erDiagram
  auth_users ||--o| progress : "has"
  auth_users |o--o{ rounds : "plays (null = anonymous)"
  rounds ||--|{ user_answers : "contains"
  auth_users |o--o{ user_reports : "files (null = anonymous)"
  question_versions ||..o{ user_answers : "id + version (no FK)"
  question_versions ||..o{ user_reports : "target_id + version (no FK)"
```

- **`question_versions`**: question `id` + `version`, kind, exam term, topic, node keys, question text, right `answer`
  and current `distractors`. Rows are never deleted, so every answer and report maps to the text that was shown.
  `version` changes only when question or answer text changes; distractors can change underneath it.
- **`rounds`**: mode (`oefenen`/`examen`), topic, duration, completed, `user_id` (null = anonymous). The usage log.
- **`user_answers`**: question `id` + `version`, right/wrong, the option picked (`choice`) and time to answer. No
  foreign key to `question_versions`: an answer for a version the sync hasn't seen yet is kept rather than lost.
- **`progress`**: per account the same JSON as localStorage (`{questionId: {right, wrong, last, at}}`) and
  `updated_at`, the last activity.
- **`user_reports`**: target (`question`/`node`/`edge` + ID, plus `version` for questions), message, status
  (`open`/`fixed`/`rejected`).

## Functions

The browser calls these through supabase-js (`rpc`). All are `security definer`, so they can write tables the
browser itself cannot touch.

| Function | Who | What |
|---|---|---|
| `log_round(mode, topic, seconds, completed, items)` | anyone | Logs one round with 1–200 answers (`items`: `[{id, version, correct, choice, ms}]`). For an account it also adds them to `progress`: the only write path for progress during play, so nothing is counted twice. Called at the end of a round and on `pagehide` for an abandoned one. |
| `merge_progress(local)` | account | Once per device, on first login: adds the device's anonymous progress. Counts are summed; `last`/`at` come from the most recent side. Returns the merged progress; from then on the server is the truth and localStorage a cache. |
| `report(target_type, target_id, version, message)` | anyone | Files a report. At most 30 an hour across everyone (per-person limits if spam shows up). |
| `delete_account()` | account | Deletes the account now: progress goes, rounds, answers and reports stay without `user_id`. |
| `purge_inactive()` | owner only | Retention: same as `delete_account` for every account without sign-in or answer for 6 months. Runs daily at 03:00 UTC via `pg_cron`, prod only. |

## Privacy and retention

- Anonymous rounds carry no identifier: no session ID, no IP, nothing stored on the device for this. A round ID only
  groups the answers of that one round.
- An account is deleted 6 months after its last sign-in or answer (`auth.users.last_sign_in_at`,
  `progress.updated_at`). Its rounds and answers stay, anonymous, for question stats.
- No raw-answer rollup: at the expected volume (~10 users a month, about 1 MB a month) the log stays small.

## Environments

- **Prod**: schema `public`, deployed with `supabase db push` after the tests pass on `main`.
- **PR previews** (next step): each PR gets a schema `pr_<number>` in the same project, built from the same migration
  files and dropped when the PR closes. That is why migrations never name a schema (CI checks for `public.`) and
  functions use `set search_path from current`. Previews share `auth.users` with prod, so the retention job is only
  scheduled in `public`.
- **Local**: `supabase start` (Docker), `supabase db reset` rebuilds from the migrations, `supabase test db` runs the
  pgTAP tests in `supabase/tests/database/` (one file per topic).

## Changing the schema

- Add a new file with `supabase migration new <name>`; never edit a migration that is on `main`.
- There are no down migrations: undo a change with a new migration that reverses it. The free plan has no restorable
  backups, so data safety comes from the weekly `pg_dump` (planned).
- `supabase/config.toml` is for local runs only. Prod auth, SMTP and redirect URLs are set in the dashboard; never run
  `supabase config push`.
