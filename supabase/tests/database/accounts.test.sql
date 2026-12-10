-- delete_account and the retention job: progress goes, rounds and answers stay anonymous.
begin;
select plan(9);

-- Start from empty tables, whatever supabase/seed.sql loaded (all rolled back at the end)
truncate question_versions, rounds, user_answers, progress, user_reports;
delete from auth.users;

-- Two questions; answers count only for question versions that exist
insert into question_versions (id, version, kind, question, answer, distractors) values
  ('q:1', '0000000a', 'test', 'Welke kleur?', 'Wit', '{Rood,Rosé}'),
  ('q:2', '0000000a', 'test', 'Welke druif?', 'Riesling', '{Merlot,Syrah}');

-- alice: active; bob: no sign-in or answer for a year; carol: signed in a year ago but answered today;
-- dave: brand new, not confirmed yet; erin: a login link for her address, never confirmed, two days ago
insert into auth.users (id, email, created_at, last_sign_in_at, email_confirmed_at) values
  ('00000000-0000-0000-0000-0000000a11ce', 'alice@example.com', now(), now(), now()),
  ('00000000-0000-0000-0000-000000000b0b', 'bob@example.com', now() - interval '1 year', now() - interval '1 year', now() - interval '1 year'),
  ('00000000-0000-0000-0000-0000000ca201', 'carol@example.com', now() - interval '1 year', now() - interval '1 year', now() - interval '1 year'),
  ('00000000-0000-0000-0000-00000000da7e', 'dave@example.com', now(), null, null),
  ('00000000-0000-0000-0000-0000000e4100', 'erin@example.com', now() - interval '2 days', null, null);
insert into progress (user_id, data, updated_at) values
  ('00000000-0000-0000-0000-000000000b0b', '{}', now() - interval '1 year'),
  ('00000000-0000-0000-0000-0000000ca201', '{}', now());

-- Alice plays a round, then deletes her account
set local role authenticated;
set local request.jwt.claims = '{"role": "authenticated", "sub": "00000000-0000-0000-0000-0000000a11ce"}';
select log_round('30000000-0000-0000-0000-000000000003', 'oefenen', null, 30, true,
  '[{"id": "q:1", "version": "0000000a", "correct": true}]');
select delete_account();

-- Her token is still valid for a while: a round sent with it is logged anonymously
select is(log_round(gen_random_uuid(), 'oefenen', null, 30, true, '[{"id": "q:1", "version": "0000000a", "correct": true}]'),
  1, 'a deleted account''s token logs anonymously');

reset role;
select is((select count(*) from progress where user_id = '00000000-0000-0000-0000-0000000a11ce'), 0::bigint,
  'deleting an account deletes its progress');
select is((select count(*) from rounds where user_id is null), 2::bigint, 'her rounds stay, anonymous');
select is((select count(*) from user_answers), 2::bigint, 'and so do their answers');

select is(purge_inactive(), 2, 'retention deletes two accounts');
select ok(not exists (select from auth.users where email = 'bob@example.com'), 'bob, inactive for a year, is gone');
select ok(exists (select from auth.users where email = 'carol@example.com'), 'carol, who answered today, stays');
select ok(exists (select from auth.users where email = 'dave@example.com'), 'dave, new and not confirmed yet, stays');
select ok(not exists (select from auth.users where email = 'erin@example.com'), 'erin, never confirmed after two days, is gone');

select * from finish();
rollback;
