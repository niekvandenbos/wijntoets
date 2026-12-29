// Zooming the study page maps (site/js/map.js). Run: node --test tests/*.test.mjs
import assert from 'node:assert/strict';
import { test } from 'node:test';

const { MAX_ZOOM, named, placeLabels, replaced, zoomAt } = await import('../site/js/map.js');

const base = [0, 0, 600, 400];

test('zooming keeps the point under the pointer in place', () => {
  assert.deepEqual(zoomAt(base, 150, 100, 2, base), [75, 50, 300, 200]);
});

test('the view stays inside the map and between the zoom limits', () => {
  assert.deepEqual(zoomAt(base, 0, 0, 0.5, base), base);
  assert.equal(zoomAt(base, 300, 200, 1000, base)[2], 600 / MAX_ZOOM);
  assert.deepEqual(zoomAt([-50, 900, 300, 200], 0, 0, 1, base), [0, 200, 300, 200]);
});

test('areas are named from their tier\'s zoom and make way for finer areas inside them', () => {
  assert.equal(named({ tier: '3' }, 2), false);
  assert.equal(replaced({ tier: '3' }, 1), false);
  assert.equal(named({ tier: '3' }, 6), true);
  assert.equal(named({ tier: '1', group: '' }, 2), true);
  assert.equal(replaced({ tier: '1', group: '' }, 3), true);
  assert.equal(named({ tier: '1' }, 20), true);
});

test('names that would cover each other or a dot move aside', () => {
  const dot = { x: 100, y: 100 };
  const label = { ...dot, width: 50, height: 14 };
  const [first, second] = placeLabels([label, label], [dot]);
  assert.deepEqual(first, { left: 108, middle: 100 });
  assert.deepEqual(second, { left: 42, middle: 100 });
});

test('names keep off the buttons and inside the map', () => {
  const label = { x: 100, y: 100, width: 50, height: 14 };
  const [beyond] = placeLabels([label], [], [], [0, 130]);
  assert.deepEqual(beyond, { left: 42, middle: 100 });
  const [under] = placeLabels([label], [], [[140, 90, 170, 110]]);
  assert.deepEqual(under, { left: 42, middle: 100 });
});
