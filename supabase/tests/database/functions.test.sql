-- What anonymous visitors and accounts can and cannot do. Run with: supabase test db
begin;
select plan(19);

insert into auth.users (id, email, created_at, last_sign_in_at) values
  ('00000000-0000-0000-0000-00000000000a', 'a@example.com', now(), now()),
  ('00000000-0000-0000-0000-00000000000b', 'b@example.com', now() - interval '1 year', now() - interval '1 year');
insert into progress (user_id, data, updated_at)
values ('00000000-0000-0000-0000-00000000000b', '{"q:b": {"right": 1, "wrong": 0, "last": true, "at": 1}}', now() - interval '1 year');

-- Anonymous visitor
set local role anon;
set local request.jwt.claims = '{"role": "anon"}';

select lives_ok($$ select log_round('oefenen', 'Oostenrijk', 60, true,
  '[{"id": "q:1", "version": "0000000a", "correct": true, "choice": "Wit", "ms": 900}]') $$, 'anon logs a round');
select throws_ok($$ select log_round('oefenen', null, 1, true, '[]') $$, 'P0001', null, 'empty round is refused');
select throws_ok($$ select log_round('quiz', null, 1, true, '[{"id": "q:1", "version": "0000000a", "correct": true}]') $$,
  '23514', null, 'unknown mode is refused');
select throws_ok($$ select log_round('oefenen', null, 1, true, '[{"id": "q:1", "version": "nothex!!", "correct": true}]') $$,
  '23514', null, 'bad version is refused');
select throws_ok('select * from rounds', '42501', null, 'anon cannot read rounds');
select throws_ok('select * from answers', '42501', null, 'anon cannot read answers');
select throws_ok('select * from progress', '42501', null, 'anon cannot read progress');
select throws_ok($$ select merge_progress('{}') $$, '42501', null, 'anon cannot merge progress');
select throws_ok('select purge_inactive()', '42501', null, 'anon cannot run retention');
select lives_ok($$ select report('question', 'q:1', '0000000a', 'Het antwoord klopt niet') $$, 'anon reports a question');

-- Account a
set local role authenticated;
set local request.jwt.claims = '{"role": "authenticated", "sub": "00000000-0000-0000-0000-00000000000a"}';

select log_round('examen', null, 120, true, '[
  {"id": "q:1", "version": "0000000a", "correct": false, "choice": "Rood", "ms": 1500},
  {"id": "q:1", "version": "0000000a", "correct": true, "choice": "Wit", "ms": 800}]');
select results_eq($$ select data -> 'q:1' ->> 'right', data -> 'q:1' ->> 'wrong', data -> 'q:1' ->> 'last' from progress $$,
  $$ values ('1', '1', 'true') $$, 'round adds to own progress; last is the final answer');
select is((select count(*) from progress), 1::bigint, 'account sees only its own progress');

select merge_progress('{"q:1": {"right": 2, "wrong": 0, "last": false, "at": 1}, "q:2": {"right": 1, "wrong": 0, "last": true, "at": 5}}');
select results_eq($$ select data -> 'q:1' ->> 'right', data -> 'q:1' ->> 'wrong', data -> 'q:1' ->> 'last', data -> 'q:2' ->> 'right'
                     from progress $$,
  $$ values ('3', '1', 'true', '1') $$, 'merge sums counts and keeps the newest last answer');
select throws_ok($$ select merge_progress('[]') $$, 'P0001', null, 'merge refuses a non-object');

select delete_account();

-- Back to the owner to check the effects
reset role;
select is((select count(*) from progress where user_id = '00000000-0000-0000-0000-00000000000a'), 0::bigint,
  'deleting an account deletes its progress');
select is((select count(*) from rounds where user_id is null), 2::bigint, 'its rounds stay, anonymous');
select is((select count(*) from answers), 3::bigint, 'and so do their answers');

select is(purge_inactive(), 1, 'retention deletes the account inactive for a year');
select is((select count(*) from auth.users where email like '%@example.com'), 0::bigint, 'no test accounts left');

select * from finish();
rollback;
