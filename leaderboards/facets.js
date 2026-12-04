// Small pure helpers for the leaderboard filters, kept apart from benchmark.js so they can be tested
// in plain Node (leaderboards/tests/facets.test.js).
//
// A "facet" is a board-specific dropdown (supervision, test-time tricks, ...). The board's JSON carries its
// definition ({label, values, order, tips, note}) and every entry may carry tags: {facet id: value id}.
// An entry without a value for a facet is shown as "Not stated".
(function (root) {
  'use strict';
  const UNKNOWN = 'unknown';

  // The filter object benchmark.js keeps for a facet, same shape as its built-in filters.
  function facetFilter(id, def) {
    const values = (def && def.values) || {};
    const order = ((def && def.order) || Object.keys(values)).filter(v => v !== UNKNOWN);
    order.push(UNKNOWN);
    const names = Object.assign({}, values, { unknown: 'Not stated' });
    const tips = Object.assign({ unknown: 'Neither the source nor the paper says' }, (def && def.tips) || {});
    return {
      label: (def && def.label) || id, order, names, tips, note: (def && def.note) || '', open: true,
      hiddenByDefault: ((def && def.hidden_by_default) || []).slice(), caveats: Object.assign({}, (def && def.caveats) || {}), id,
      atoms: e => [(e && e.tags && e.tags[id]) || UNKNOWN],
    };
  }

  // The options a filter starts with: all of them except the ones the facet keeps out until the reader ticks them
  // (ground-truth inputs are not comparable with the rest).
  function defaultAtoms(filter, atoms) {
    const off = (filter && filter.hiddenByDefault) || [];
    const on = atoms.filter(a => off.indexOf(a) < 0);
    return on.length ? on : atoms.slice();
  }

  // The caveats of an entry: what its facet values say makes the number not directly comparable ("Oracle inputs").
  function caveatsOf(filters, entry) {
    const out = [];
    Object.keys(filters || {}).forEach(fid => {
      const f = filters[fid];
      if (!f || !f.caveats) return;
      const v = entry && entry.tags && entry.tags[fid];
      if (v && f.caveats[v]) out.push(f.caveats[v]);
    });
    return out;
  }

  // Filters shown for a board, in order: split first, the board's own list, code last.
  // `known` maps every filter id the page can build to its definition; other ids are ignored.
  function activeFilterIds(listed, known) {
    const mid = (listed || []).filter(f => known[f] && f !== 'split' && f !== 'code');
    return ['split'].concat(mid, ['code']);
  }

  // The options of a filter that occur in the entries. A filter with a fixed order keeps it; a facet also
  // lists a value the entries use but the definition does not (appended); year-like filters sort descending.
  function atomList(filter, entries) {
    const seen = new Set();
    (entries || []).forEach(e => filter.atoms(e).forEach(a => seen.add(a)));
    if (!filter.order) return Array.from(seen).sort().reverse();
    const list = filter.order.filter(a => seen.has(a));
    if (filter.open) Array.from(seen).filter(a => filter.order.indexOf(a) < 0).sort().forEach(a => list.push(a));
    return list;
  }

  // Selection <-> text for the page address: "a,b" in the order of `atoms`; the empty text means none ticked.
  function encodeSelection(sel, atoms) {
    return atoms.filter(a => sel.has(a)).join(',');
  }

  // null when the text names no option of this board (so a stale link falls back to the defaults).
  function decodeSelection(text, atoms) {
    if (text === '' || text == null) return new Set();
    const want = String(text).split(',').filter(a => atoms.indexOf(a) >= 0);
    return want.length ? new Set(want) : null;
  }

  const api = { UNKNOWN, facetFilter, activeFilterIds, atomList, defaultAtoms, caveatsOf, encodeSelection, decodeSelection };
  root.LBFacets = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
})(typeof window !== 'undefined' ? window : globalThis);
