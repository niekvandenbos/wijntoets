-- merge_progress: on first login a device adds its anonymous progress to the account once.
begin;
select plan(6);

-- Start from empty tables, whatever supabase/seed.sql loaded (all rolled back at the end)
truncate question_versions, rounds, user_answers, progress, user_reports;
delete from auth.users;

-- Two questions; answers count only for question versions that exist
insert into question_versions (id, version, kind, question, answer, distractors) values
  ('q:1', '0000000a', 'test', 'Welke kleur?', 'Wit', '{Rood,Rosé}'),
  ('q:2', '0000000a', 'test', 'Welke druif?', 'Riesling', '{Merlot,Syrah}');

insert into auth.users (id, email) values ('00000000-0000-0000-0000-0000000a11ce', 'alice@example.com');
-- On the server: q:1 answered right at t=10
insert into progress (user_id, data)
values ('00000000-0000-0000-0000-0000000a11ce', '{"q:1": {"right": 1, "wrong": 1, "last": true, "at": 10}}');

set local role authenticated;
set local request.jwt.claims = '{"role": "authenticated", "sub": "00000000-0000-0000-0000-0000000a11ce"}';

-- On the device: q:1 answered wrong earlier (t=1), q:2 only answered here
select merge_progress('{
  "q:1": {"right": 2, "wrong": 0, "last": false, "at": 1},
  "q:2": {"right": 1, "wrong": 0, "last": true, "at": 5},
  "made:up": {"right": 9, "wrong": 0, "last": true, "at": 5}}');

select results_eq($$ select (data -> 'q:1' ->> 'right')::int, (data -> 'q:1' ->> 'wrong')::int from progress $$,
  $$ values (3, 1) $$, 'counts are summed');
select is((select data -> 'q:1' ->> 'last' from progress), 'true', 'the newest last answer wins');
select is((select data -> 'q:2' from progress), '{"right": 1, "wrong": 0, "last": true, "at": 5}'::jsonb,
  'a question only on the device is copied');
select ok(not (select data ? 'made:up' from progress), 'a question that does not exist is dropped');
select throws_ok($$ select merge_progress('[]') $$, 'P0001', null, 'anything but an object is refused');
select merge_progress('{}') from generate_series(1, 4);
select throws_ok($$ select merge_progress('{}') $$, 'P0001', 'too many merges, try again later',
  'more than 5 merges an hour are refused');

select * from finish();
rollback;
