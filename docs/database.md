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

- **`question_versions`**: question `id` + `version`, kind, exam term, topic, node keys, question text, right `answer`,
  and the current `distractors` and `explanation`. Rows are never deleted, so every answer and report maps to the
  question and answer text that was shown. `version` changes only when question or answer text changes; distractors
  and explanation can change underneath it, and the table keeps only their latest text.
- **`rounds`**: mode (`oefenen`/`examen`), topic, duration, completed, `user_id` (null = anonymous). The usage log.
  The `id` is made by the browser when the round starts, so the round can be sent more than once.
- **`user_answers`**: `position` in the round, question `id` + `version`, right/wrong, the option picked (`choice`)
  and time to answer. One answer per position, which is what makes re-sending a round safe. No
  foreign key to `question_versions`: an answer for a version the sync hasn't seen yet is kept rather than lost.
- **`progress`**: per account the same JSON as localStorage (`{questionId: {right, wrong, last, at}}`) and
  `updated_at`, the last activity.
- **`user_reports`**: target (`question`/`node`/`edge` + ID, plus `version` for questions), message, status
  (`open`/`fixed`/`rejected`).
- **`throttle`**: recent calls per bucket (`merge:<user id>`, `report-ip:<sha256 of IP>`) for rate limits that can't
  be counted from the data itself. Rows are deleted after an hour and never linked to answers or reports.

## Functions

The browser calls these through supabase-js (`rpc`). All are `security definer`, so they can write tables the
browser itself cannot touch.

| Function | Who | What |
|---|---|---|
| `log_round(round_id, mode, topic, seconds, completed, items)` | anyone | Logs a round. `items` holds all answers of the round so far, in order (`[{id, version, correct, choice, ms}]`, at most 200). Sending the same `round_id` again (on `pagehide`, then at the end of the round, or a retry) updates `seconds`/`completed` and stores only the new answers. For an account the new answers are added to `progress`: the only write path for progress during play. Returns the number of new answers. Only answers to an existing question `id` + `version` are stored (a made-up round stores nothing), and `choice` only when it is one of that question's options. At most 200 anonymous rounds an hour in total and 100 per account. A token of an account deleted a moment ago logs anonymously. |
| `merge_progress(local)` | account | Once per device, on first login: adds the device's anonymous progress (real question IDs only, at most 5,000; at most 5 calls an hour). Counts are summed; `last`/`at` come from the most recent side. Returns the merged progress; from then on the server is the truth and localStorage a cache. The server cannot tell whether a device merged before, so the site must clear the local anonymous progress in the same step, or a second call counts it twice. |
| `report(target_type, target_id, version, message)` | anyone | Files a report. Anonymous: at most 10 an hour per IP and 50 an hour in total; past that the site asks to log in. An account: at most 10 an hour. |
| `delete_account()` | account | Deletes the account now: progress goes, rounds, answers and reports stay without `user_id`. The site signs out right after. |
| `purge_inactive()` | owner only | Retention: same as `delete_account` for every account without sign-in or answer for 6 months, and for accounts that never confirmed their email after a day (login links requested for someone else's address). Runs daily at 03:00 UTC via `pg_cron`, prod only. |

## Privacy and retention

- Anonymous rounds carry no identifier: no session ID, no IP, nothing stored on the device for this. A round ID only
  groups the answers of that one round.
- An account is deleted 6 months after its last sign-in or answer (`auth.users.last_sign_in_at`,
  `progress.updated_at`). Its rounds and answers stay, anonymous, for question stats.
- No raw-answer rollup: at the expected volume (~10 users a month, about 1 MB a month) the log stays small.
- The anonymous report limit keeps a SHA-256 of the IP for an hour in `throttle`, apart from the report itself.
- Every write (`log_round`, `merge_progress`, `report`) stops once the database passes 400 MB, before the free
  plan's 500 MB limit makes the project read-only.

## Setup

What the project needs before the first deploy (all done for prod):

- Repo secrets: `SUPABASE_ACCESS_TOKEN` (personal token, Account → Access Tokens), `SUPABASE_DB_PASSWORD`,
  `SUPABASE_PROJECT_REF` (the ID in the project URL). Without them the `db` deploy job fails.
- Branch rule on `main`: required checks `test` and `db-test`.
- Dashboard, Authentication: email magic link on, password sign-in off; Site URL `https://wijntoets.nl`; redirect
  URLs `https://wijntoets.nl/**`, `http://localhost:*/**` and `https://*-wijntoets.niekvdbos.workers.dev/**` (PR
  previews); SMTP via Brevo
  (`smtp-relay.brevo.com:587`, sender `noreply@wijntoets.nl`); Attack Protection: CAPTCHA on with Cloudflare
  Turnstile (secret key from the Turnstile widget), its site key as repo variable `TURNSTILE_SITE_KEY`. Turn the
  CAPTCHA on only after a deploy with the site key, or logins fail.
- Data API on, with automatic RLS for new tables.

## Environments

- **Prod**: schema `public`. After CI passes on `main`, the `db` job in `deploy.yml` runs `supabase db push` and the
  question sync, then the site deploys, so the live site never calls a function that doesn't exist yet. Two merges in quick succession can finish CI out of
  order; re-run the deploy of the latest commit if that happens.
- **PR previews**: on every push to a PR (not from forks), the `db` job drops and recreates schema `pr_<number>` in the
  same project, applies `supabase/migrations/*.sql` to it in order with `search_path` set to it, syncs the questions
  into it, and sets the Data API's exposed schemas (Management API, `db_schema`) to `public,graphql_public` plus every
  `pr_` schema that exists, so each run also repairs the list. When the PR closes it leaves that PR's schema out of the
  list and then drops it. The job refuses any list without `public`. Preview data is reset on every push. The job connects through the session
  pooler (port 5432) as `postgres`, so a PR's SQL runs on the prod database: only same-repo PRs get there, the
  migration schema-name check runs again before the build, and secrets are passed only to the steps that need them
  (actions are pinned to commit SHAs). The free plan has no restorable backups of its own; see
  Backups below. That is why migrations never name a schema or change Supabase's own schemas
  (`supabase/check-migrations.sh`, run by CI and again by the preview deploy) and
  functions use `set search_path from current`, and the grants `public` gets from Supabase defaults (`service_role`)
  are given explicitly. Previews share `auth.users` with prod, so the retention job is only scheduled in `public`, and
  **logging in on a preview uses your real account: `delete_account` there deletes it, including its prod progress.**
  Test account deletion with a throwaway address.
- **Local**: `supabase start` (Docker), then Studio at http://127.0.0.1:54323 to browse tables and run SQL, and
  Mailpit at http://127.0.0.1:54324 for magic-link mails. `supabase db reset` rebuilds from the migrations plus the
  demo data in `supabase/seed.sql`. `supabase test db` runs the pgTAP tests in `supabase/tests/database/` (one file
  per topic); each starts from empty tables and rolls back, so the seed data stays.

## The site

`site/js/backend.js` is the only module that talks to Supabase (supabase-js, vendored in `site/js/vendor/` and
loaded only when configured). `js/config.js` holds the project URL, the publishable key and the schema:
`build_site.py` writes it from `SUPABASE_URL`, `SUPABASE_KEY`, `SUPABASE_SCHEMA` and `TURNSTILE_SITE_KEY`; the
deploy sets them (key from the Management API, schema `pr_<number>` on previews, Turnstile from the repo variable).
`build_site.py` also writes `_headers` (Content-Security-Policy and friends; `--serve` sends them too). The committed `config.js` has no URL, so local development
and the node tests run without accounts, logging or reports. To try them locally:

```bash
supabase start
```

```bash
SUPABASE_URL=http://127.0.0.1:54321 SUPABASE_KEY=<PUBLISHABLE_KEY from supabase status> uv run python build_site.py --serve
```

- **Rounds**: every practice round and exam is sent through `log_round` (`backend.startRound`): a practice round when
  it ends, is stopped, or the page is hidden (then `completed` false); an exam when it is handed in (an exam left
  halfway is not logged: its answers can still change). Logging failures are ignored.
- **Login**: magic link to `account.html` (PKCE: the link only works in the browser that asked for it; with a
  Turnstile site key the form shows a CAPTCHA). The first login on a device adds the device's progress to the account
  (`merge_progress`, once per account and device); after that each page load takes the account's progress
  (`progress.js` `synced`). Logging out or deleting the account clears progress from the browser.
- **Reports**: "Meld een fout" under a question opens a form that calls `report` with the question's ID and version.

## Question sync

`sync_questions.py` prints one SQL transaction that upserts every line of `questions/**/*.jsonl` into
`question_versions`: new versions are added, known ones get the current distractors and explanation, and versions no
longer in the files get `current = false`. Nothing is deleted. The schema comes from psql's `search_path`:

```bash
uv run python sync_questions.py | psql "$DB_URL" -v ON_ERROR_STOP=1
```

CI runs it against the local database on every PR (`db-test`), into `pr_<number>` for previews, and into `public`
after each deploy of `main`.

## Backups and keep-alive

`.github/workflows/maintenance.yml` runs every 3 days (and on demand: Actions → Maintenance → Run workflow):

- It queries the database, which keeps the free project from pausing (it pauses after 7 days without activity).
- It dumps the data (`pg_dump --data-only`) of every `public` table plus `auth.users` and `auth.identities`, encrypts
  it with [age](https://github.com/FiloSottile/age) for the public key in repo variable `BACKUP_AGE_RECIPIENT`, and
  keeps it as an Actions artifact for 90 days (the maximum). The dump holds email addresses; only the encrypted file
  leaves the job. Preview schemas are left out; the schema itself comes from the migrations.
- GitHub turns off scheduled workflows after 60 days without commits in a public repo; it mails before it does.

The private key is not in the repo or in GitHub: keep it in your password manager. Setup, once:

```bash
age-keygen -o wijntoets-backup.key
```

```bash
gh variable set BACKUP_AGE_RECIPIENT --repo niekvandenbos/wijntoets --body "$(age-keygen -y wijntoets-backup.key)"
```

Then put `wijntoets-backup.key` in the password manager and delete the file.

Restore (into prod after data loss, or into a new project):

1. Download the artifact from the Maintenance run, unzip it, and decrypt:
   `age -d -i wijntoets-backup.key -o wijntoets.dump wijntoets-<date>.dump.age`.
2. Make sure the schema exists: `supabase db push` (a new project), or nothing (prod).
3. Empty the tables you restore into:
   `truncate question_versions, rounds, user_answers, progress, user_reports; delete from auth.users;`
   (`delete from auth.users` also removes identities and sessions).
4. `pg_restore --data-only --single-transaction --exit-on-error -d "<session pooler connection string>" wijntoets.dump`.
   Auth tables come first in the dump, so foreign keys hold; identity counters continue after the restored rows.

Tested locally (dump, empty, restore, counts and new IDs); not yet against the hosted project.

## Changing the schema

- Add a new file with `supabase migration new <name>`; never edit a migration that is on `main`.
- There are no down migrations: undo a change with a new migration that reverses it. For data, see Backups.
- `supabase/config.toml` is for local runs only. Prod auth, SMTP and redirect URLs are set in the dashboard; never run
  `supabase config push`.
