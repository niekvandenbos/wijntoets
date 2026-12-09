-- Who can read and call what. The browser may only read its own progress; all writes go through functions.
begin;
select plan(11);

-- Start from empty tables, whatever supabase/seed.sql loaded (all rolled back at the end)
truncate question_versions, rounds, user_answers, progress, user_reports;
delete from auth.users;

insert into auth.users (id, email) values
  ('00000000-0000-0000-0000-0000000a11ce', 'alice@example.com'),
  ('00000000-0000-0000-0000-000000000b0b', 'bob@example.com');
insert into progress (user_id, data) values
  ('00000000-0000-0000-0000-0000000a11ce', '{"q:1": {"right": 1, "wrong": 0, "last": true, "at": 1}}'),
  ('00000000-0000-0000-0000-000000000b0b', '{"q:1": {"right": 0, "wrong": 1, "last": false, "at": 1}}');

-- Anonymous visitor
set local role anon;
set local request.jwt.claims = '{"role": "anon"}';

select throws_ok('select * from rounds', '42501', null, 'anon cannot read rounds');
select throws_ok('select * from user_answers', '42501', null, 'anon cannot read answers');
select throws_ok('select * from progress', '42501', null, 'anon cannot read progress');
select throws_ok('select * from question_versions', '42501', null, 'anon cannot read the question bank');
select throws_ok($$ select merge_progress('{}') $$, '42501', null, 'anon cannot merge progress');
select throws_ok('select delete_account()', '42501', null, 'anon cannot delete an account');
select throws_ok('select purge_inactive()', '42501', null, 'anon cannot run retention');

-- Alice
set local role authenticated;
set local request.jwt.claims = '{"role": "authenticated", "sub": "00000000-0000-0000-0000-0000000a11ce"}';

select results_eq('select user_id from progress', $$ values ('00000000-0000-0000-0000-0000000a11ce'::uuid) $$,
  'alice sees only her own progress');
select throws_ok('select purge_inactive()', '42501', null, 'an account cannot run retention');

-- Every table, also ones added later: RLS on, and the browser roles hold nothing but select on progress
reset role;
select is(array(select c.relname::text from pg_class c
                where c.relnamespace = current_schema()::regnamespace and c.relkind = 'r' and not c.relrowsecurity),
          '{}'::text[], 'every table has row level security');
select is(array(select distinct table_name || ' ' || grantee || ' ' || privilege_type
                from information_schema.role_table_grants
                where table_schema = current_schema() and grantee in ('anon', 'authenticated')),
          array['progress authenticated SELECT'], 'anon and authenticated may only read progress');

select * from finish();
rollback;
