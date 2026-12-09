-- Answer log, progress, reports and retention.
-- Never qualify names with a schema: CI applies these files to `public` (prod) and to `pr_<number>` (PR previews),
-- and functions take the schema they were created in (`set search_path from current`).

-- Descriptions live in `comment on` statements, so they show in the Supabase dashboard; docs/database.md is the overview.

create table question_versions (
  id          text not null check (length(id) <= 200),
  version     text not null check (version ~ '^[0-9a-f]{8}$'),
  kind        text not null,
  exam_term   text,
  topic       text,
  nodes       text[] not null default '{}',
  question    text not null,
  answer      text not null,
  distractors text[] not null,
  explanation text,
  current     boolean not null default true,
  first_seen  timestamptz not null default now(),
  last_seen   timestamptz not null default now(),
  primary key (id, version)
);
comment on table question_versions is
  'Every question version the site ever served, synced from questions/*.jsonl by CI. Never deleted, so an answer or report can always be traced to the text that was shown.';
comment on column question_versions.id is 'Question ID: question kind + the node keys or edge IDs it is about (e.g. area-style:at-style-steiermark).';
comment on column question_versions.version is '8 hex of hash(question + answer); changes when the text changes, not when distractors do.';
comment on column question_versions.kind is 'Template key or structural generator name (the part of id before the colon).';
comment on column question_versions.exam_term is 'SDEN exam term code (e.g. 4.3).';
comment on column question_versions.topic is 'Topic as the site shows it (e.g. Oostenrijk – Steiermark).';
comment on column question_versions.nodes is 'Node keys the question is about, for stats per node.';
comment on column question_versions.question is 'Question text (Dutch).';
comment on column question_versions.answer is 'The right option.';
comment on column question_versions.distractors is 'The current two wrong options; they can change without a new version.';
comment on column question_versions.explanation is 'The current explanation shown after answering; it can change without a new version.';
comment on column question_versions.current is 'True when this version is in the latest questions/*.jsonl.';
comment on column question_versions.first_seen is 'First sync that saw this version.';
comment on column question_versions.last_seen is 'Last sync that saw this version.';

create table rounds (
  id         uuid primary key default gen_random_uuid(),
  user_id    uuid references auth.users on delete set null,
  mode       text not null check (mode in ('oefenen', 'examen')),
  topic      text check (length(topic) <= 200),
  seconds    int check (seconds between 0 and 86400),
  completed  boolean not null,
  created_at timestamptz not null default now()
);
create index on rounds (user_id);
create index on rounds (created_at);
comment on table rounds is 'One practice round or exam: the usage log. Written only by log_round.';
comment on column rounds.user_id is 'The account; null for anonymous visitors and for deleted accounts.';
comment on column rounds.mode is 'oefenen (practice) or examen (practice exam).';
comment on column rounds.topic is 'What was practised, as the site names it; null for a mixed round.';
comment on column rounds.seconds is 'Duration of the round.';
comment on column rounds.completed is 'False when the tab closed mid-round.';
comment on column rounds.id is 'Made by the browser when the round starts, so sending the round again (pagehide, retry) updates it instead of adding a second one.';
comment on column rounds.created_at is 'When the round was first logged.';

create table user_answers (
  id          bigint generated always as identity primary key,
  round_id    uuid not null references rounds on delete cascade,
  position    int not null check (position between 1 and 200),
  question_id text not null check (length(question_id) <= 200),
  version     text not null check (version ~ '^[0-9a-f]{8}$'),
  correct     boolean not null,
  choice      text check (length(choice) <= 500),
  ms          int check (ms between 0 and 3600000),
  constraint one_answer_per_position unique (round_id, position)
);
create index on user_answers (question_id, version);
comment on table user_answers is
  'What people answered, per question in a round (not the right answer: that is question_versions.answer). No foreign key to question_versions, so an answer is kept when the sync lags.';
comment on column user_answers.round_id is 'The round this answer belongs to; the round says who and when.';
comment on column user_answers.position is 'Order of the answer in its round (1-based); makes re-sending a round safe.';
comment on column user_answers.question_id is 'question_versions.id';
comment on column user_answers.version is 'question_versions.version that was shown.';
comment on column user_answers.correct is 'Whether the right option was picked.';
comment on column user_answers.choice is 'Text of the option picked, to see which wrong option fools people.';
comment on column user_answers.ms is 'Time to answer in milliseconds.';

create table progress (
  user_id    uuid primary key references auth.users on delete cascade,
  data       jsonb not null default '{}',
  updated_at timestamptz not null default now()
);
comment on table progress is 'Progress per account, synced to every device. Written only by log_round and merge_progress.';
comment on column progress.data is 'Same JSON as localStorage in site/js/progress.js: {questionId: {right, wrong, last, at}}, at in ms since epoch.';
comment on column progress.updated_at is 'Last activity; the retention job deletes accounts inactive for 6 months.';

create table user_reports (
  id          bigint generated always as identity primary key,
  user_id     uuid references auth.users on delete set null,
  target_type text not null check (target_type in ('question', 'node', 'edge')),
  target_id   text not null check (length(target_id) <= 200),
  version     text check (version ~ '^[0-9a-f]{8}$'),
  message     text not null check (length(message) between 1 and 2000),
  status      text not null default 'open' check (status in ('open', 'fixed', 'rejected')),
  created_at  timestamptz not null default now()
);
create index on user_reports (user_id);
comment on table user_reports is 'Problems people report with a question, node or edge. Written only by report; triaged in the dashboard.';
comment on column user_reports.user_id is 'The account; null when reported anonymously or the account was deleted.';
comment on column user_reports.target_type is 'question, node or edge.';
comment on column user_reports.target_id is 'Question ID, node key or edge ID.';
comment on column user_reports.version is 'For questions: the version that was shown, to see whether the report is about the current text.';
comment on column user_reports.message is 'What the person wrote (Dutch, free text).';
comment on column user_reports.status is 'open, fixed or rejected; set by the maintainer.';

-- The browser only reads its own progress; everything else goes through the functions below.
alter table question_versions enable row level security;
alter table rounds enable row level security;
alter table user_answers enable row level security;
alter table progress enable row level security;
alter table user_reports enable row level security;

create policy "read own progress" on progress for select to authenticated using ((select auth.uid()) = user_id);

do $$
begin
  execute format('grant usage on schema %I to anon, authenticated, service_role', current_schema());
  -- public gets these from Supabase default privileges, a pr_<number> schema does not
  execute format('grant all on all tables in schema %I to service_role', current_schema());
  execute format('grant usage, select on all sequences in schema %I to service_role', current_schema());
end
$$;
revoke all on question_versions, rounds, user_answers, progress, user_reports from anon, authenticated;
grant select on progress to authenticated;

-- Log a round with its answers, for anyone. `items` holds all answers of the round so far, in order; sending the round
-- again (pagehide, then the end of the round, or a retry) stores only the new answers. For an account the new answers
-- are also added to its progress. Returns the number of new answers.
create function log_round(round_id uuid, mode text, topic text, seconds int, completed boolean, items jsonb)
returns int
language plpgsql security definer set search_path from current
as $$
declare
  uid uuid := auth.uid();
  old jsonb;
  patch jsonb;
  added int;
begin
  if jsonb_typeof(items) is distinct from 'array' or jsonb_array_length(items) not between 1 and 200 then
    raise exception 'items must be an array of 1 to 200 answers';
  end if;
  -- the token of an account deleted a moment ago is still valid: log the round anonymously
  if uid is not null and not exists (select from auth.users where id = uid) then
    uid := null;
  end if;
  if exists (select from rounds r where r.id = log_round.round_id and r.user_id is distinct from uid) then
    raise exception 'round belongs to someone else';
  end if;
  -- shortcut: one limit for everyone together, no per-person limit; add one if abuse shows up
  if (select count(*) from rounds where created_at > now() - interval '1 hour') >= 2000 then
    raise exception 'too many rounds, try again later';
  end if;

  insert into rounds (id, user_id, mode, topic, seconds, completed)
  values (log_round.round_id, uid, log_round.mode, log_round.topic, log_round.seconds, log_round.completed)
  on conflict (id) do update set seconds = excluded.seconds, completed = excluded.completed;

  if uid is not null then
    -- create the row first, so the lock also holds for a new account's first write
    insert into progress (user_id) values (uid) on conflict do nothing;
    select data into old from progress where user_id = uid for update;
  end if;

  with new as (
    insert into user_answers (round_id, position, question_id, version, correct, choice, ms)
    select log_round.round_id, e.n, e.v ->> 'id', e.v ->> 'version', (e.v ->> 'correct')::boolean, e.v ->> 'choice',
           (e.v ->> 'ms')::int
    from jsonb_array_elements(items) with ordinality as e (v, n)
    on conflict on constraint one_answer_per_position do nothing
    returning question_id, position, correct
  )
  select coalesce(sum(q.r + q.w), 0)::int,
         jsonb_object_agg(q.id, jsonb_build_object(
           'right', coalesce((old -> q.id ->> 'right')::int, 0) + q.r,
           'wrong', coalesce((old -> q.id ->> 'wrong')::int, 0) + q.w,
           'last', q.last,
           'at', (extract(epoch from now()) * 1000)::bigint))
    into added, patch
  from (
    select question_id as id,
           count(*) filter (where correct) as r,
           count(*) filter (where not correct) as w,
           (array_agg(correct order by position desc))[1] as last
    from new
    group by 1
  ) q;

  if uid is not null and patch is not null then
    update progress set data = old || patch, updated_at = now() where user_id = uid;
  end if;
  return added;
end
$$;

-- First login on a device: add its anonymous progress to the account once. Counts are summed; `last` and `at` come
-- from whichever side answered the question most recently. Returns the merged progress.
create function merge_progress(local jsonb)
returns jsonb
language plpgsql security definer set search_path from current
as $$
declare
  uid uuid := auth.uid();
  old jsonb;
  merged jsonb;
begin
  if uid is null then
    raise exception 'not logged in';
  end if;
  if jsonb_typeof(local) is distinct from 'object' or (select count(*) from jsonb_object_keys(local)) > 20000 then
    raise exception 'local progress must be an object with at most 20000 questions';
  end if;

  insert into progress (user_id) values (uid) on conflict do nothing;
  select data into old from progress where user_id = uid for update;
  select coalesce(jsonb_object_agg(k.id, jsonb_build_object(
           'right', coalesce((o ->> 'right')::int, 0) + coalesce((l ->> 'right')::int, 0),
           'wrong', coalesce((o ->> 'wrong')::int, 0) + coalesce((l ->> 'wrong')::int, 0),
           'last', case when coalesce((l ->> 'at')::bigint, 0) > coalesce((o ->> 'at')::bigint, 0)
                        then coalesce((l ->> 'last')::boolean, false)
                        else coalesce((o ->> 'last')::boolean, false) end,
           'at', greatest((l ->> 'at')::bigint, (o ->> 'at')::bigint))), '{}')
    into merged
  from (select jsonb_object_keys(old) as id union select jsonb_object_keys(local)) k,
       lateral (select old -> k.id as o, local -> k.id as l) e
  where length(k.id) <= 200;

  update progress set data = merged, updated_at = now() where user_id = uid;
  return merged;
end
$$;

-- Report a problem with a question, node or edge. Open to anyone, so the bar stays low.
create function report(target_type text, target_id text, version text, message text)
returns bigint
language plpgsql security definer set search_path from current
as $$
declare
  report_id bigint;
begin
  -- shortcut: one limit for everyone together, no per-person limit; add one if spam shows up
  if (select count(*) from user_reports where created_at > now() - interval '1 hour') >= 30 then
    raise exception 'too many reports, try again later';
  end if;
  insert into user_reports (user_id, target_type, target_id, version, message)
  values (auth.uid(), report.target_type, report.target_id, report.version, report.message)
  returning id into report_id;
  return report_id;
end
$$;

-- "Delete my account": progress goes, rounds and reports stay without user_id.
create function delete_account()
returns void
language sql security definer set search_path from current
as $$
  delete from auth.users where id = auth.uid();
$$;

-- Retention: delete accounts without sign-in or answer for 6 months, with the same effect as delete_account.
create function purge_inactive()
returns int
language sql security definer set search_path from current
as $$
  with gone as (
    delete from auth.users u
    where greatest(u.created_at, u.last_sign_in_at, (select p.updated_at from progress p where p.user_id = u.id))
          < now() - interval '6 months'
    returning 1
  )
  select count(*)::int from gone;
$$;

revoke execute on function log_round, merge_progress, report, delete_account, purge_inactive from public, anon, authenticated;
grant execute on function log_round, report to anon, authenticated;
grant execute on function merge_progress, delete_account to authenticated;

comment on function log_round is 'Log a round (1 to 200 answers so far). Anyone; safe to send again, only new answers are stored and added to an account''s progress.';
comment on function merge_progress is 'First login on a device: add its local progress to the account once. Returns the merged progress.';
comment on function report is 'Report a problem with a question, node or edge. Anyone; at most 30 reports an hour in total.';
comment on function delete_account is 'Delete the calling account now: progress goes, rounds and reports stay without user_id.';
comment on function purge_inactive is 'Retention: delete accounts without sign-in or answer for 6 months. Run daily by pg_cron in prod.';

-- The daily retention job runs in prod only: a preview schema shares auth.users with prod.
do $$
begin
  if current_schema() = 'public' then
    create extension if not exists pg_cron with schema pg_catalog;
    perform cron.schedule('purge-inactive', '0 3 * * *', format('select %I.purge_inactive()', current_schema()));
  end if;
end
$$;
