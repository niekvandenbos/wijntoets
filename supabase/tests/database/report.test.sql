-- report: anyone can report a problem with a question, node or edge. Anonymous: at most 10 an hour per IP and 50 an
-- hour in total; an account: at most 10 an hour.
begin;
select plan(6);

-- Start from empty tables, whatever supabase/seed.sql loaded (all rolled back at the end)
truncate question_versions, rounds, user_answers, progress, user_reports, throttle;
delete from auth.users;
insert into auth.users (id, email) values ('00000000-0000-0000-0000-0000000a11ce', 'alice@example.com');

set local role anon;
set local request.jwt.claims = '{"role": "anon"}';
set local request.headers = '{"x-forwarded-for": "198.51.100.7, 10.0.0.1"}';

select lives_ok($$ select report('question', 'q:1', '0000000a', 'Het antwoord klopt niet') $$, 'anon reports a question');
select throws_ok($$ select report('fact', 'x', null, 'Klopt niet') $$, '23514', null, 'an unknown target type is refused');
select report('node', 'n' || i, null, 'nog een') from generate_series(1, 9) i;
select throws_ok($$ select report('node', 'x', null, 'Nog een') $$, 'P0001', 'too many anonymous reports, log in to send yours',
  'the 11th report from one IP within an hour is refused');

-- Another IP is still fine, until 50 anonymous reports in total
set local request.headers = '{"x-forwarded-for": "203.0.113.9"}';
select lives_ok($$ select report('node', 'y', null, 'Van iemand anders') $$, 'another IP can still report');
reset role;
insert into user_reports (target_type, target_id, message) select 'node', 'n' || i, 'spam' from generate_series(1, 40) i;
set local role anon;
select throws_ok($$ select report('node', 'z', null, 'Nog een') $$, 'P0001', 'too many anonymous reports, log in to send yours',
  'more than 50 anonymous reports an hour are refused');

-- An account is not held back by the anonymous limits
set local role authenticated;
set local request.jwt.claims = '{"role": "authenticated", "sub": "00000000-0000-0000-0000-0000000a11ce"}';
select lives_ok($$ select report('node', 'z', null, 'Wel met account') $$, 'logged in, reporting still works');

select * from finish();
rollback;
