-- Answer log, progress, reports and retention.
-- Never qualify names with a schema: CI applies these files to `public` (prod) and to `pr_<number>` (PR previews),
-- and functions take the schema they were created in (`set search_path from current`).

-- Every question version the site ever served, synced from questions/*.jsonl. Rows are never deleted, so an answer
-- or report can always be traced to the text that was shown.
create table question_versions (
  id          text not null,
  version     text not null,
  kind        text not null,
  exam_term   text,
  topic       text,
  nodes       text[] not null default '{}',
  question    text not null,
  answer      text not null,                  -- the right option
  distractors text[] not null,                -- the current wrong options; they change without a new version
  current     boolean not null default true,  -- in the latest questions/*.jsonl
  first_seen  timestamptz not null default now(),
  last_seen   timestamptz not null default now(),
  primary key (id, version)
);

-- One practice round or exam. user_id null = anonymous (or an account that was deleted).
create table rounds (
  id         uuid primary key default gen_random_uuid(),
  user_id    uuid references auth.users on delete set null,
  mode       text not null check (mode in ('oefenen', 'examen')),
  topic      text check (length(topic) <= 200),     -- what was practised, as the site names it
  seconds    int check (seconds between 0 and 86400),
  completed  boolean not null,                       -- false: the tab closed mid-round
  created_at timestamptz not null default now()
);
create index on rounds (user_id);

-- What people answered (not to be confused with the right answer in question_versions).
-- No foreign key to question_versions: an answer for a version the sync has not seen yet is kept, not lost.
create table user_answers (
  id          bigint generated always as identity primary key,
  round_id    uuid not null references rounds on delete cascade,
  question_id text not null check (length(question_id) <= 200),
  version     text not null check (version ~ '^[0-9a-f]{8}$'),
  correct     boolean not null,
  choice      text check (length(choice) <= 500),     -- the option picked, to see which wrong option fools people
  ms          int check (ms between 0 and 3600000)
);
create index on user_answers (round_id);
create index on user_answers (question_id, version);

-- Progress per account, the same JSON as localStorage: {questionId: {right, wrong, last, at}}.
-- updated_at is the last activity, used by the retention job.
create table progress (
  user_id    uuid primary key references auth.users on delete cascade,
  data       jsonb not null default '{}',
  updated_at timestamptz not null default now()
);

create table user_reports (
  id          bigint generated always as identity primary key,
  user_id     uuid references auth.users on delete set null,
  target_type text not null check (target_type in ('question', 'node', 'edge')),
  target_id   text not null check (length(target_id) <= 200),
  version     text check (version ~ '^[0-9a-f]{8}$'),  -- for questions: which text was reported
  message     text not null check (length(message) between 1 and 2000),
  status      text not null default 'open' check (status in ('open', 'fixed', 'rejected')),
  created_at  timestamptz not null default now()
);
create index on user_reports (user_id);

-- The browser only reads its own progress; everything else goes through the functions below.
alter table question_versions enable row level security;
alter table rounds enable row level security;
alter table user_answers enable row level security;
alter table progress enable row level security;
alter table user_reports enable row level security;

create policy "read own progress" on progress for select to authenticated using ((select auth.uid()) = user_id);

do $$
begin
  execute format('grant usage on schema %I to anon, authenticated', current_schema());
end
$$;
revoke all on question_versions, rounds, user_answers, progress, user_reports from anon, authenticated;
grant select on progress to authenticated;


-- Log one round with its answers (1 to 200), for anyone. For an account, also add the answers to its progress.
create function log_round(mode text, topic text, seconds int, completed boolean, items jsonb)
returns uuid
language plpgsql security definer set search_path from current
as $$
declare
  uid uuid := auth.uid();
  new_round uuid;
  old jsonb;
  patch jsonb;
begin
  if jsonb_typeof(items) is distinct from 'array' or jsonb_array_length(items) not between 1 and 200 then
    raise exception 'items must be an array of 1 to 200 answers';
  end if;

  insert into rounds (user_id, mode, topic, seconds, completed)
  values (uid, log_round.mode, log_round.topic, log_round.seconds, log_round.completed)
  returning id into new_round;

  insert into user_answers (round_id, question_id, version, correct, choice, ms)
  select new_round, a.id, a.version, a.correct, a.choice, a.ms
  from jsonb_to_recordset(items) as a (id text, version text, correct boolean, choice text, ms int);

  if uid is not null then
    select data into old from progress where user_id = uid for update;
    old := coalesce(old, '{}');
    select jsonb_object_agg(q.id, jsonb_build_object(
             'right', coalesce((old -> q.id ->> 'right')::int, 0) + q.r,
             'wrong', coalesce((old -> q.id ->> 'wrong')::int, 0) + q.w,
             'last', q.last,
             'at', (extract(epoch from now()) * 1000)::bigint))
      into patch
    from (
      select e.v ->> 'id' as id,
             count(*) filter (where (e.v ->> 'correct')::boolean) as r,
             count(*) filter (where not (e.v ->> 'correct')::boolean) as w,
             (array_agg((e.v ->> 'correct')::boolean order by e.n desc))[1] as last
      from jsonb_array_elements(items) with ordinality as e (v, n)
      group by 1
    ) q;
    insert into progress (user_id, data) values (uid, old || patch)
    on conflict (user_id) do update set data = excluded.data, updated_at = now();
  end if;

  return new_round;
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

  select data into old from progress where user_id = uid for update;
  old := coalesce(old, '{}');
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

  insert into progress (user_id, data) values (uid, merged)
  on conflict (user_id) do update set data = excluded.data, updated_at = now();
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

-- The daily retention job runs in prod only: a preview schema shares auth.users with prod.
do $$
begin
  if current_schema() = 'public' then
    create extension if not exists pg_cron with schema pg_catalog;
    perform cron.schedule('purge-inactive', '0 3 * * *', format('select %I.purge_inactive()', current_schema()));
  end if;
end
$$;
