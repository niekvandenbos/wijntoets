-- report: anyone can report a problem with a question, node or edge.
begin;
select plan(3);

-- Start from empty tables, whatever supabase/seed.sql loaded (all rolled back at the end)
truncate question_versions, rounds, user_answers, progress, user_reports;
delete from auth.users;

set local role anon;
set local request.jwt.claims = '{"role": "anon"}';

select lives_ok($$ select report('question', 'q:1', '0000000a', 'Het antwoord klopt niet') $$, 'anon reports a question');
select throws_ok($$ select report('fact', 'x', null, 'Klopt niet') $$, '23514', null, 'an unknown target type is refused');

reset role;
insert into user_reports (target_type, target_id, message)
select 'node', 'n' || i, 'spam' from generate_series(1, 30) i;
set local role anon;
select throws_ok($$ select report('node', 'x', null, 'Nog een') $$, 'P0001', null, 'more than 30 reports an hour are refused');

select * from finish();
rollback;
