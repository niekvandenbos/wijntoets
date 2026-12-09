-- log_round: anyone can log a round; for an account it also updates progress.
begin;
select plan(7);

insert into auth.users (id, email) values ('00000000-0000-0000-0000-0000000a11ce', 'alice@example.com');

-- Anonymous visitor
set local role anon;
set local request.jwt.claims = '{"role": "anon"}';

select lives_ok($$ select log_round('oefenen', 'Oostenrijk', 60, true,
  '[{"id": "q:1", "version": "0000000a", "correct": true, "choice": "Wit", "ms": 900}]') $$, 'anon logs a round');
select throws_ok($$ select log_round('oefenen', null, 1, true, '[]') $$,
  'P0001', null, 'an empty round is refused');
select throws_ok($$ select log_round('quiz', null, 1, true, '[{"id": "q:1", "version": "0000000a", "correct": true}]') $$,
  '23514', null, 'an unknown mode is refused');
select throws_ok($$ select log_round('oefenen', null, 1, true, '[{"id": "q:1", "version": "nothex!!", "correct": true}]') $$,
  '23514', null, 'a malformed version is refused');

-- Alice answers q:1 wrong, then right
set local role authenticated;
set local request.jwt.claims = '{"role": "authenticated", "sub": "00000000-0000-0000-0000-0000000a11ce"}';

select log_round('examen', null, 120, true, '[
  {"id": "q:1", "version": "0000000a", "correct": false, "choice": "Rood", "ms": 1500},
  {"id": "q:1", "version": "0000000a", "correct": true, "choice": "Wit", "ms": 800}]');
select results_eq($$ select data -> 'q:1' ->> 'right', data -> 'q:1' ->> 'wrong', data -> 'q:1' ->> 'last' from progress $$,
  $$ values ('1', '1', 'true') $$, 'the round is added to her progress; last is her final answer');

reset role;
select results_eq('select user_id is null, count(*) from rounds group by 1 order by 1',
  $$ values (false, 1::bigint), (true, 1::bigint) $$, 'one anonymous round and one of alice');
select is((select count(*) from user_answers), 3::bigint, 'refused rounds left no answers behind');

select * from finish();
rollback;
