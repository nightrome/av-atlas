#!/usr/bin/env node
// Tests for the filter helpers of the leaderboard page (leaderboards/site/facets.js): the dropdown a facet
// becomes, which options it lists, and how a selection is written to and read from the page address.
//
// Usage: node leaderboards/tests/facets.test.js   (also run by test_facets.py, so scripts/run_tests.py covers it)

'use strict';
const assert = require('assert');
const path = require('path');
const F = require(path.join(__dirname, '..', 'site', 'facets.js'));

const DEF = {
  label: 'Supervision', note: 'How it was trained.',
  values: { supervised: 'Supervised', unsupervised: 'Unsupervised', test_time_opt: 'Test-time optimisation' },
  order: ['supervised', 'unsupervised', 'test_time_opt'], tips: { supervised: 'labels' },
};
const entries = [
  { method: 'A', tags: { supervision: 'unsupervised' } },
  { method: 'B', tags: { supervision: 'unsupervised' } },
  { method: 'C' },
  { method: 'D', tags: { other: 'x' } },
];

function run(name, fn) { fn(); console.log('ok   ' + name); }

run('a facet becomes a filter with Not stated last', () => {
  const f = F.facetFilter('supervision', DEF);
  assert.deepStrictEqual(f.order, ['supervised', 'unsupervised', 'test_time_opt', 'unknown']);
  assert.strictEqual(f.label, 'Supervision');
  assert.strictEqual(f.names.unknown, 'Not stated');
  assert.strictEqual(f.names.supervised, 'Supervised');
  assert.strictEqual(f.tips.supervised, 'labels');
  assert.ok(f.tips.unknown);
  assert.strictEqual(f.note, 'How it was trained.');
});

run('entries without a value for the facet are Not stated', () => {
  const f = F.facetFilter('supervision', DEF);
  assert.deepStrictEqual(f.atoms(entries[0]), ['unsupervised']);
  assert.deepStrictEqual(f.atoms(entries[2]), ['unknown']);
  assert.deepStrictEqual(f.atoms(entries[3]), ['unknown']);
  assert.deepStrictEqual(f.atoms({ tags: { supervision: '' } }), ['unknown']);
  assert.deepStrictEqual(f.atoms(null), ['unknown']);
});

run('the options listed are the ones the entries use, in the facet order', () => {
  const f = F.facetFilter('supervision', DEF);
  assert.deepStrictEqual(F.atomList(f, entries), ['unsupervised', 'unknown']);
  assert.deepStrictEqual(F.atomList(f, [{ tags: { supervision: 'supervised' } }].concat(entries)), ['supervised', 'unsupervised', 'unknown']);
  assert.deepStrictEqual(F.atomList(f, []), []);
});

run('a value the definition does not know is still listed, after the known ones', () => {
  const f = F.facetFilter('supervision', DEF);
  assert.deepStrictEqual(F.atomList(f, entries.concat([{ tags: { supervision: 'weird' } }])), ['unsupervised', 'unknown', 'weird']);
});

run('a facet without order uses the order of its values', () => {
  const f = F.facetFilter('x', { values: { b: 'B', a: 'A' } });
  assert.deepStrictEqual(f.order, ['b', 'a', 'unknown']);
  assert.strictEqual(f.label, 'x');
});

run('filters without a fixed order (years) sort newest first', () => {
  const years = { order: null, atoms: e => [e.date.slice(0, 4)] };
  assert.deepStrictEqual(F.atomList(years, [{ date: '2023-01-01' }, { date: '2025-01-01' }, { date: '2023-05-05' }]), ['2025', '2023']);
});

run('split comes first, code last, unknown ids are ignored', () => {
  const known = { split: 1, code: 1, supervision: 1, year: 1 };
  assert.deepStrictEqual(F.activeFilterIds(['year', 'supervision', 'nonsense', 'code', 'split'], known), ['split', 'year', 'supervision', 'code']);
  assert.deepStrictEqual(F.activeFilterIds(undefined, known), ['split', 'code']);
});

run('a selection round-trips through the page address text', () => {
  const atoms = ['supervised', 'unsupervised', 'unknown'];
  assert.strictEqual(F.encodeSelection(new Set(['unknown', 'supervised']), atoms), 'supervised,unknown');
  assert.strictEqual(F.encodeSelection(new Set(), atoms), '');
  assert.deepStrictEqual(Array.from(F.decodeSelection('supervised,unknown', atoms)), ['supervised', 'unknown']);
});

run('an empty address value means none ticked; a stale one falls back to the defaults', () => {
  const atoms = ['supervised', 'unknown'];
  assert.strictEqual(F.decodeSelection('', atoms).size, 0);
  assert.strictEqual(F.decodeSelection('gone,removed', atoms), null);
  assert.deepStrictEqual(Array.from(F.decodeSelection('supervised,gone', atoms)), ['supervised']);
});

run('a facet can keep values out of the default selection until they are ticked', () => {
  const f = F.facetFilter('privileged', { values: { no: 'None', yes: 'Oracle' }, hidden_by_default: ['yes'] });
  assert.deepStrictEqual(F.defaultAtoms(f, ['no', 'yes', 'unknown']), ['no', 'unknown']);
  assert.deepStrictEqual(F.defaultAtoms(F.facetFilter('x', { values: { a: 'A' } }), ['a', 'unknown']), ['a', 'unknown']);
  assert.deepStrictEqual(F.defaultAtoms(f, ['yes']), ['yes']);                      // never an empty default
});

run('the caveats of an entry come from the facet values that say it is not comparable', () => {
  const filters = {
    privileged: F.facetFilter('privileged', { values: { no: 'None', yes: 'Oracle' }, caveats: { yes: 'Oracle inputs' } }),
    test_time: F.facetFilter('test_time', { values: { none: 'None', tta: 'TTA' }, caveats: { tta: 'Test-time augmentation' } }),
    year: { atoms: () => ['2025'] },
  };
  assert.deepStrictEqual(F.caveatsOf(filters, { tags: { privileged: 'yes', test_time: 'tta' } }), ['Oracle inputs', 'Test-time augmentation']);
  assert.deepStrictEqual(F.caveatsOf(filters, { tags: { privileged: 'no', test_time: 'none' } }), []);
  assert.deepStrictEqual(F.caveatsOf(filters, {}), []);
});

console.log('\nAll facet tests passed.');
