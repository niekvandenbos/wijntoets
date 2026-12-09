-- delete_account and the retention job: progress goes, rounds and answers stay anonymous.
begin;
select plan(5);

-- Alice is active; bob has not signed in or answered for a year
insert into auth.users (id, email, created_at, last_sign_in_at) values
  ('00000000-0000-0000-0000-0000000a11ce', 'alice@example.com', now(), now()),
  ('00000000-0000-0000-0000-000000000b0b', 'bob@example.com', now() - interval '1 year', now() - interval '1 year');
insert into progress (user_id, data, updated_at)
values ('00000000-0000-0000-0000-000000000b0b', '{}', now() - interval '1 year');

-- Alice plays a round, then deletes her account
set local role authenticated;
set local request.jwt.claims = '{"role": "authenticated", "sub": "00000000-0000-0000-0000-0000000a11ce"}';
select log_round('oefenen', null, 30, true, '[{"id": "q:1", "version": "0000000a", "correct": true}]');
select delete_account();

reset role;
select is((select count(*) from progress where user_id = '00000000-0000-0000-0000-0000000a11ce'), 0::bigint,
  'deleting an account deletes its progress');
select is((select count(*) from rounds where user_id is null), 1::bigint, 'its round stays, anonymous');
select is((select count(*) from user_answers), 1::bigint, 'and so do its answers');

select is(purge_inactive(), 1, 'retention deletes bob, inactive for a year');
select is((select count(*) from auth.users where email like '%@example.com'), 0::bigint, 'no test accounts left');

select * from finish();
rollback;
