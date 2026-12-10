-- Limits against filling the free 500 MB database or switching features off for everyone (security review 2026-12-10):
-- - log_round stores only answers to real questions (id and version in question_versions), and a choice only when it
--   is one of that question's options;
-- - merge_progress keeps only real question IDs and runs at most 5 times an hour per account;
-- - report: anonymous at most 10 an hour per IP and 50 an hour in total, an account at most 10 an hour;
-- - every write stops when the database passes 400 MB;
-- - accounts that never confirmed their email are deleted after a day.

-- Recent calls per bucket, for limits that can't be counted from the data itself (per IP, merges). Rows live an hour.
create table throttle (
  bucket     text not null,
  created_at timestamptz not null default now()
);
create index on throttle (bucket, created_at);
alter table throttle enable row level security;
revoke all on throttle from anon, authenticated;
do $$
begin
  -- public gets this from Supabase default privileges, a pr_<number> schema does not
  execute format('grant all on table %I.throttle to service_role', current_schema());
end
$$;
comment on table throttle is 'Recent calls per bucket (merge:<user id>, report-ip:<sha256 of IP>), for rate limits. Rows are deleted after an hour; never linked to answers or reports.';

-- True when `bucket` already had `max` calls in the last hour; otherwise records this call.
create function throttled(bucket text, max int)
returns boolean
language plpgsql security definer set search_path from current
as $$
begin
  delete from throttle where created_at < now() - interval '1 hour';
  if (select count(*) from throttle t where t.bucket = throttled.bucket) >= max then
    return true;
  end if;
  insert into throttle (bucket) values (throttled.bucket);
  return false;
end
$$;

-- Stops every write before the free plan's 500 MB is reached (Supabase makes the project read-only then).
create function check_space()
returns void
language plpgsql security definer set search_path from current
as $$
begin
  if pg_database_size(current_database()) > 400 * 1024 * 1024 then
    raise exception 'database full, try again later';
  end if;
end
$$;

create or replace function log_round(round_id uuid, mode text, topic text, seconds int, completed boolean, items jsonb)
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
  perform check_space();
  -- the token of an account deleted a moment ago is still valid: log the round anonymously
  if uid is not null and not exists (select from auth.users where id = uid) then
    uid := null;
  end if;
  if exists (select from rounds r where r.id = log_round.round_id and r.user_id is distinct from uid) then
    raise exception 'round belongs to someone else';
  end if;
  -- only answers to questions that exist: a made-up round stores nothing
  if not exists (select from jsonb_array_elements(items) e (v)
                 join question_versions q on q.id = e.v ->> 'id' and q.version = e.v ->> 'version') then
    return 0;
  end if;
  if not exists (select from rounds r where r.id = log_round.round_id) then
    if uid is null and (select count(*) from rounds where user_id is null and created_at > now() - interval '1 hour') >= 200 then
      raise exception 'too many rounds, try again later';
    end if;
    if uid is not null and (select count(*) from rounds where user_id = uid and created_at > now() - interval '1 hour') >= 100 then
      raise exception 'too many rounds, try again later';
    end if;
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
    select log_round.round_id, e.n, q.id, q.version, (e.v ->> 'correct')::boolean,
           case when e.v ->> 'choice' = q.answer or e.v ->> 'choice' = any (q.distractors) then e.v ->> 'choice' end,
           (e.v ->> 'ms')::int
    from jsonb_array_elements(items) with ordinality as e (v, n)
    join question_versions q on q.id = e.v ->> 'id' and q.version = e.v ->> 'version'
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

create or replace function merge_progress(local jsonb)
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
  if jsonb_typeof(local) is distinct from 'object' or (select count(*) from jsonb_object_keys(local)) > 5000 then
    raise exception 'local progress must be an object with at most 5000 questions';
  end if;
  perform check_space();
  if throttled('merge:' || uid, 5) then
    raise exception 'too many merges, try again later';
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
  where k.id in (select id from question_versions);  -- only real questions: the row stays as small as the bank

  update progress set data = merged, updated_at = now() where user_id = uid;
  return merged;
end
$$;

-- Anonymous reports: at most 10 an hour per IP (only a hash of it, kept an hour in throttle) and 50 an hour in total;
-- past that the site asks to log in. An account: at most 10 an hour.
create or replace function report(target_type text, target_id text, version text, message text)
returns bigint
language plpgsql security definer set search_path from current
as $$
declare
  uid uuid := auth.uid();
  ip text := split_part(current_setting('request.headers', true)::json ->> 'x-forwarded-for', ',', 1);
  report_id bigint;
begin
  perform check_space();
  if uid is not null then
    if (select count(*) from user_reports where user_id = uid and created_at > now() - interval '1 hour') >= 10 then
      raise exception 'too many reports from this account, try again later';
    end if;
  elsif (select count(*) from user_reports where user_id is null and created_at > now() - interval '1 hour') >= 50
        or throttled('report-ip:' || encode(sha256(convert_to(coalesce(ip, ''), 'UTF8')), 'hex'), 10) then
    raise exception 'too many anonymous reports, log in to send yours';
  end if;
  insert into user_reports (user_id, target_type, target_id, version, message)
  values (uid, report.target_type, report.target_id, report.version, report.message)
  returning id into report_id;
  return report_id;
end
$$;

-- Retention: also deletes accounts that never confirmed their email after a day (login links requested for someone
-- else's address).
create or replace function purge_inactive()
returns int
language sql security definer set search_path from current
as $$
  with gone as (
    delete from auth.users u
    where greatest(u.created_at, u.last_sign_in_at, (select p.updated_at from progress p where p.user_id = u.id))
          < now() - interval '6 months'
       or (u.email_confirmed_at is null and u.created_at < now() - interval '1 day')
    returning 1
  )
  select count(*)::int from gone;
$$;

revoke execute on function throttled, check_space from public, anon, authenticated;

comment on function throttled is 'Rate limit helper: true when the bucket had max calls in the last hour, else records this call.';
comment on function check_space is 'Raises when the database passes 400 MB, before the free plan''s 500 MB makes it read-only.';
comment on function log_round is 'Log a round (1 to 200 answers so far). Anyone; only answers to existing question versions are stored; safe to send again. At most 200 anonymous rounds an hour in total, 100 per account.';
comment on function merge_progress is 'First login on a device: add its local progress (real question IDs only) to the account. At most 5 an hour. Returns the merged progress.';
comment on function report is 'Report a problem with a question, node or edge. Anonymous: at most 10 an hour per IP and 50 in total; an account: 10 an hour.';
comment on function purge_inactive is 'Retention: delete accounts without sign-in or answer for 6 months, and unconfirmed ones after a day. Run daily by pg_cron in prod.';
