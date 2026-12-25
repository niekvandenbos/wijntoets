// Smart practice order (site/js/progress.js priority). Run: node --test tests/*.test.mjs
import assert from 'node:assert/strict';
import { beforeEach, test } from 'node:test';

const store = {};
globalThis.localStorage = {
  getItem: (key) => store[key] ?? null,
  setItem: (key, value) => { store[key] = value; },
  removeItem: (key) => { delete store[key]; },
};
const { newest, priority, record, reset, smartRound } = await import('../site/js/progress.js');

const DAY = 24 * 60 * 60 * 1000;
const q = (id) => ({ id });

beforeEach(reset);

test('wrong last time > never seen > right long ago > right just now', () => {
  record(q('wrong'), false);
  record(q('old'), true);
  record(q('fresh'), true);
  const now = Date.now();
  for (let i = 0; i < 200; i++) {  // the random spread must never swap these bands
    const old = priority(q('old'), now + 30 * DAY);
    assert.ok(priority(q('wrong'), now) > priority(q('unseen'), now));
    assert.ok(priority(q('unseen'), now) > old);
    assert.ok(old > priority(q('fresh'), now));
  }
});

test('a question answered right after being wrong drops behind unseen ones', () => {
  record(q('fixed'), false);
  record(q('fixed'), true);
  for (let i = 0; i < 200; i++) assert.ok(priority(q('fixed')) < priority(q('unseen')));
});

test('progress saved before timestamps counts as long ago', () => {
  store['wijntoets.progress'] = JSON.stringify({ legacy: { right: 1, wrong: 0, last: true } });
  // progress.js reads storage once at import: import a fresh copy
  return import('../site/js/progress.js?legacy').then(({ priority: fresh }) => {
    const p = fresh(q('legacy'));
    assert.ok(p >= 45 && p <= 53, `priority ${p}`);
  });
});

test('a smart round is at most half failed questions, the rest by priority', () => {
  const all = Array.from({ length: 100 }, (_, i) => q(`q${i}`));
  all.slice(0, 60).forEach((x) => record(x, true));
  all.slice(0, 20).forEach((x) => record(x, false));  // q0-q19 failed, q20-q59 right, q60-q99 unseen
  const round = smartRound(all, 10);
  const num = (x) => Number(x.id.slice(1));
  assert.equal(round.length, 10);
  assert.equal(round.filter((x) => num(x) < 20).length, 5);
  assert.equal(round.filter((x) => num(x) >= 60).length, 5, 'the other half are unseen questions');
});

test('few other questions: the round is topped up with failed ones', () => {
  const all = Array.from({ length: 12 }, (_, i) => q(`q${i}`));
  all.slice(0, 10).forEach((x) => record(x, false));
  const round = smartRound(all, 10);
  assert.equal(round.length, 10);
  assert.ok(round.includes(all[10]) && round.includes(all[11]));
  assert.equal(new Set(round).size, 10);
});

test('a small selection gives all its questions once', () => {
  const all = [q('a'), q('b'), q('c')];
  record(all[0], false);
  assert.deepEqual(new Set(smartRound(all, 10)), new Set(all));
});

test('newest keeps per question the entry with the most answers', () => {
  const server = { a: { right: 3, wrong: 1, last: true, at: 5 }, b: { right: 1, wrong: 0, last: true, at: 5 } };
  const local = { a: { right: 2, wrong: 1, last: false, at: 9 }, b: { right: 1, wrong: 1, last: false, at: 9 }, c: { right: 0, wrong: 1, last: false, at: 9 } };
  assert.deepEqual(newest(server, local), { a: server.a, b: local.b, c: local.c });
});

const { family, spreadFamilies, subject } = await import('../site/js/questions.js');

test('a family is the anchor of the ID', () => {
  assert.equal(family('contains:niederoesterreich'), 'niederoesterreich');
  assert.equal(family('contains-all:niederoesterreich'), 'niederoesterreich');
  assert.equal(family('synonym-of:muscat:italy'), 'muscat');
  assert.equal(family('chain:at-cause-a+at-cause-b'), 'at-cause-a');
});

test('facts about one area share a subject', () => {
  for (const id of ['pair-grape:es-grapes-priorat', 'cause:es-cause-priorat-2', 'statement:priorat']) {
    assert.equal(subject(id), 'priorat');
  }
});

test('spreadFamilies puts one question per family first, siblings after', () => {
  const ids = ['contains:a', 'largest:a', 'contains:b', 'contains-all:b', 'contains:c'];
  assert.deepEqual(spreadFamilies(ids.map(q)).map((x) => x.id),
    ['contains:a', 'contains:b', 'contains:c', 'largest:a', 'contains-all:b']);
});

test('a question waits after a sibling was answered, not after itself', () => {
  record(q('contains:a'), false);
  const now = Date.now();
  for (let i = 0; i < 200; i++) {
    assert.ok(priority(q('contains-all:a'), now) < priority(q('contains:z'), now), 'sibling of a fresh answer drops');
    assert.ok(priority(q('contains:a'), now) > priority(q('contains:z'), now), 'the failed question itself stays up');
  }
  const later = now + 4 * DAY;
  for (let i = 0; i < 200; i++) assert.ok(priority(q('contains-all:a'), later) > 50, 'cooldown over');
});

test('a smart round takes one question per family while there are enough', () => {
  const all = ['contains:a', 'contains-all:a', 'largest:a', 'contains:b', 'contains-all:b', 'contains:c'].map(q);
  assert.equal(new Set(smartRound(all, 3).map((x) => family(x.id))).size, 3);
  assert.equal(smartRound(all, 6).length, 6, 'too few families: siblings fill up');
});
