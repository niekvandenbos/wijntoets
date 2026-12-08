// Smart practice order (site/js/progress.js priority). Run: node --test tests/*.test.mjs
import assert from 'node:assert/strict';
import { beforeEach, test } from 'node:test';

const store = {};
globalThis.localStorage = {
  getItem: (key) => store[key] ?? null,
  setItem: (key, value) => { store[key] = value; },
  removeItem: (key) => { delete store[key]; },
};
const { priority, record, reset } = await import('../site/js/progress.js');

const DAY = 864e5;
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

test('a smart round of 20 picks every question answered wrong first', () => {
  const all = Array.from({ length: 100 }, (_, i) => q(`q${i}`));
  const wrongOnes = all.slice(0, 5);
  all.slice(0, 60).forEach((x) => record(x, true));
  wrongOnes.forEach((x) => record(x, false));
  const now = Date.now();
  const round = all.map((x) => [priority(x, now), x]).sort((a, b) => b[0] - a[0]).slice(0, 20).map(([, x]) => x);
  for (const x of wrongOnes) assert.ok(round.includes(x));
  assert.equal(round.filter((x) => Number(x.id.slice(1)) >= 60).length, 15, 'the rest are unseen questions');
});
