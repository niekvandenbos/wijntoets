// Zooming the study page maps (site/js/map.js). Run: node --test tests/*.test.mjs
import assert from 'node:assert/strict';
import { test } from 'node:test';

const { MAX_ZOOM, replaced, zoomAt } = await import('../site/js/map.js');

const base = [0, 0, 600, 400];

test('zooming keeps the point under the pointer in place', () => {
  assert.deepEqual(zoomAt(base, 150, 100, 2, base), [75, 50, 300, 200]);
});

test('the view stays inside the map and between the zoom limits', () => {
  assert.deepEqual(zoomAt(base, 0, 0, 0.5, base), base);
  assert.equal(zoomAt(base, 300, 200, 1000, base)[2], 600 / MAX_ZOOM);
  assert.deepEqual(zoomAt([-50, 900, 300, 200], 0, 0, 1, base), [0, 200, 300, 200]);
});

test('an area makes way for the areas inside it once those are named', () => {
  assert.equal(replaced({ depth: '1', group: '' }, 2), false);
  assert.equal(replaced({ depth: '1', group: '' }, 3), true);
  assert.equal(replaced({ depth: '1' }, 20), false);
});
