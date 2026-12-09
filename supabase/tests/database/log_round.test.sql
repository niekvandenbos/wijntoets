-- log_round: anyone can log a round; sending it again stores only new answers; for an account it updates progress.
begin;
select plan(13);

-- Start from empty tables, whatever supabase/seed.sql loaded (all rolled back at the end)
truncate question_versions, rounds, user_answers, progress, user_reports;
delete from auth.users;

insert into auth.users (id, email) values ('00000000-0000-0000-0000-0000000a11ce', 'alice@example.com');

-- Anonymous visitor
set local role anon;
set local request.jwt.claims = '{"role": "anon"}';

select is(log_round('10000000-0000-0000-0000-000000000001', 'oefenen', 'Oostenrijk', 60, true,
  '[{"id": "q:1", "version": "0000000a", "correct": true, "choice": "Wit", "ms": 900}]'), 1, 'anon logs a round');
select throws_ok($$ select log_round(gen_random_uuid(), 'oefenen', null, 1, true, '[]') $$,
  'P0001', null, 'an empty round is refused');
select throws_ok($$ select log_round(gen_random_uuid(), 'quiz', null, 1, true,
  '[{"id": "q:1", "version": "0000000a", "correct": true}]') $$, '23514', null, 'an unknown mode is refused');
select throws_ok($$ select log_round(gen_random_uuid(), 'oefenen', null, 1, true,
  '[{"id": "q:1", "version": "nothex!!", "correct": true}]') $$, '23514', null, 'a malformed version is refused');

-- Alice: the tab hides after one answer (pagehide), then she finishes the round and it is sent again
set local role authenticated;
set local request.jwt.claims = '{"role": "authenticated", "sub": "00000000-0000-0000-0000-0000000a11ce"}';

select is(log_round('20000000-0000-0000-0000-000000000002', 'examen', null, 30, false, '[
  {"id": "q:1", "version": "0000000a", "correct": false, "choice": "Rood", "ms": 1500}]'), 1, 'pagehide logs 1 answer');
select is(log_round('20000000-0000-0000-0000-000000000002', 'examen', null, 120, true, '[
  {"id": "q:1", "version": "0000000a", "correct": false, "choice": "Rood", "ms": 1500},
  {"id": "q:1", "version": "0000000a", "correct": true, "choice": "Wit", "ms": 800}]'), 1, 'the full round adds only the new answer');
select is(log_round('20000000-0000-0000-0000-000000000002', 'examen', null, 120, true, '[
  {"id": "q:1", "version": "0000000a", "correct": false, "choice": "Rood", "ms": 1500},
  {"id": "q:1", "version": "0000000a", "correct": true, "choice": "Wit", "ms": 800}]'), 0, 'a retry adds nothing');
select results_eq($$ select data -> 'q:1' ->> 'right', data -> 'q:1' ->> 'wrong', data -> 'q:1' ->> 'last' from progress $$,
  $$ values ('1', '1', 'true') $$, 'progress counts each answer once; last is her final answer');
select throws_ok($$ select log_round('10000000-0000-0000-0000-000000000001', 'oefenen', null, 1, true,
  '[{"id": "q:2", "version": "0000000a", "correct": true}]') $$, 'P0001', 'round belongs to someone else',
  'nobody can add to another round');

reset role;
select results_eq($$ select completed, seconds from rounds where id = '20000000-0000-0000-0000-000000000002' $$,
  $$ values (true, 120) $$, 'the round is updated to completed');
select results_eq('select user_id is null, count(*) from rounds group by 1 order by 1',
  $$ values (false, 1::bigint), (true, 1::bigint) $$, 'one anonymous round and one of alice');
select is((select count(*) from user_answers), 3::bigint, 'refused rounds left no answers behind');

-- Too many rounds in the last hour
insert into rounds (user_id, mode, completed) select null, 'oefenen', true from generate_series(1, 2000);
set local role anon;
select throws_ok($$ select log_round(gen_random_uuid(), 'oefenen', null, 1, true,
  '[{"id": "q:1", "version": "0000000a", "correct": true}]') $$, 'P0001', 'too many rounds, try again later',
  'more than 2000 rounds an hour are refused');

select * from finish();
rollback;
