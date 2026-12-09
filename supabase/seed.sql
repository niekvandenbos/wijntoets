-- Local demo data, loaded by `supabase start` and `supabase db reset` (never in prod).
-- Log in locally as alice@example.com through the magic link in Mailpit (http://127.0.0.1:54324).

insert into question_versions (id, version, kind, exam_term, topic, nodes, question, answer, distractors, explanation)
values
  ('area-style:at-style-steiermark', 'db038136', 'area-style', '4.3', 'Oostenrijk – Steiermark',
   '{at-style-steiermark,steiermark,white}', 'Welke wijn is typisch voor de Steiermark?', 'Wit', '{Rood,Rosé}',
   'De Steiermark is vooral geschikt voor witte druiven.'),
  ('below:at-beerenauslese', '79625dc0', 'below', '5a.3', 'Oostenrijk', '{at-beerenauslese}',
   'Welke trap komt direct onder Beerenauslese?', 'Auslese', '{Trockenbeerenauslese,Spätlese}', null);

insert into auth.users (id, email, aud, role, email_confirmed_at, created_at, last_sign_in_at)
values ('00000000-0000-0000-0000-0000000a11ce', 'alice@example.com', 'authenticated', 'authenticated', now(), now(), now());

-- One anonymous round and one of alice, through the same function the site calls
set role anon;
select log_round('10000000-0000-0000-0000-000000000001', 'oefenen', 'Oostenrijk', 45, true, '[
  {"id": "area-style:at-style-steiermark", "version": "db038136", "correct": false, "choice": "Rood", "ms": 2100},
  {"id": "below:at-beerenauslese", "version": "79625dc0", "correct": true, "choice": "Auslese", "ms": 1300}]');
select report('question', 'below:at-beerenauslese', '79625dc0', 'Demo-melding: klopt dit antwoord wel?');

set role authenticated;
set request.jwt.claims = '{"role": "authenticated", "sub": "00000000-0000-0000-0000-0000000a11ce"}';
select log_round('20000000-0000-0000-0000-000000000002', 'examen', null, 90, true, '[
  {"id": "area-style:at-style-steiermark", "version": "db038136", "correct": true, "choice": "Wit", "ms": 900},
  {"id": "below:at-beerenauslese", "version": "79625dc0", "correct": false, "choice": "Spätlese", "ms": 3000}]');
reset role;
reset request.jwt.claims;
