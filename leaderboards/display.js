// Small pure helpers for what the leaderboard pages show, kept apart from benchmark.js so they can be
// tested in plain Node (leaderboards/tests/display.test.js): short method names, the outlier rule of the
// best-over-time chart, which modality groups get their own colour, and the "best in this column" rule.
(function (root) {
  'use strict';

  // ---- short names ----------------------------------------------------------------------
  // Some entries are named by their full paper title. The page shows the part before the first ": ",
  // else the text cut at a word boundary (names up to 40 characters are left alone); the caller keeps
  // the full text in a tooltip.
  const NAME_MAX = 40, NAME_CUT = 37;
  // A head that only says what kind of row it is: the method is named after the colon, so the whole text is kept.
  const GENERIC_HEAD = /^(baselines?|ours?|ablations?|reproduced|reimplemented|official)$/i;

  function clip(s) {
    if (s.length <= NAME_MAX) return s;
    let cut = s.slice(0, NAME_CUT);
    const sp = cut.lastIndexOf(' ');
    if (sp >= 24) cut = cut.slice(0, sp);
    return cut.replace(/[\s,;:(\-–]+$/, '') + '…';
  }

  // A paper can have several rows with the same method name; the build then adds where the row is, as in
  // "FooNet (table S4.T1 row 17)". The name and that place are shown apart: {name: 'FooNet', variant: 'Table S4.T1, row 17'}.
  const VARIANT_RE = /\s*\(table ([A-Za-z0-9.]+) row (\d+)\)\s*$/i;
  function splitVariant(method) {
    const text = String(method == null ? '' : method), m = VARIANT_RE.exec(text);
    return m ? { name: text.slice(0, m.index), variant: 'Table ' + m[1] + ', row ' + m[2] } : { name: text, variant: '' };
  }

  function shortName(text) {
    // footnote symbols (a dagger, a star) after a name mean something only with the caption beside them: not shown
    const t = splitVariant(String(text == null ? '' : text).replace(/\s+/g, ' ').trim()).name.replace(/\s*[\u2020\u2021*\u2217\u22c6\u00a7\u00b6\u2666\u2660]+(?=\)?\s*$)/, '');
    const m = /:\s/.exec(t);
    // "Baseline: NavFormer" names the method after the colon, so cutting there would leave many rows called "Baseline"
    if (m && m.index >= 2 && !GENERIC_HEAD.test(t.slice(0, m.index).trim())) return clip(t.slice(0, m.index).trim());
    return clip(t);
  }

  const norm = s => String(s == null ? '' : s).toLowerCase().replace(/[^a-z0-9]+/g, '');

  // True when the paper's short name only repeats the method's name ("Flow4D" / "Flow4D: Leveraging ...",
  // "UniFlow-ssf" / "UniFlow: ..."), so the page can leave the paper line out.
  function repeatsMethod(method, paperTitle) {
    const a = norm(method), b = norm(shortName(paperTitle));
    if (!b) return true;
    if (a === b) return true;
    return b.length >= 3 && a.length >= 3 && (a.indexOf(b) >= 0 || b.indexOf(a) >= 0);
  }

  // ---- outliers of the best-over-time chart ----------------------------------------------
  // Tukey's far-out fences: a value is plotted outside the range when it lies more than 3 interquartile
  // ranges below the first or above the third quartile. That works for either direction of a metric (one
  // huge value of a lower-is-better metric, one tiny value of a higher-is-better one). The rule stays off
  // when there are too few values for quartiles to mean anything, when the middle half is one single
  // value, and when it would drop a quarter of the points or more (then the spread is real).
  const FENCE_K = 3, FENCE_MIN_N = 6, FENCE_MAX_SHARE = 0.25;

  function quantile(sorted, q) {
    const pos = (sorted.length - 1) * q, lo = Math.floor(pos), hi = Math.min(lo + 1, sorted.length - 1);
    return sorted[lo] + (sorted[hi] - sorted[lo]) * (pos - lo);
  }

  // {kept, dropped}: the items split by the fences of valueOf(item).
  function splitOutliers(items, valueOf) {
    const all = { kept: items.slice(), dropped: [] };
    if (items.length < FENCE_MIN_N) return all;
    const sorted = items.map(valueOf).sort((a, b) => a - b);
    const q1 = quantile(sorted, 0.25), q3 = quantile(sorted, 0.75), iqr = q3 - q1;
    if (!(iqr > 0)) return all;
    const lo = q1 - FENCE_K * iqr, hi = q3 + FENCE_K * iqr;
    const kept = [], dropped = [];
    items.forEach(it => { const v = valueOf(it); (v < lo || v > hi ? dropped : kept).push(it); });
    if (!dropped.length || dropped.length >= items.length * FENCE_MAX_SHARE) return all;
    return { kept, dropped };
  }

  // ---- modality groups and colours ------------------------------------------------------
  const MODALITY_ORDER = ['camera', 'lidar', 'radar'];
  const MODALITY_COLORS = {
    camera: '#0ea5e9', lidar: '#4f46e5', 'camera+lidar': '#16a34a', 'camera+radar': '#a855f7',
    'camera+lidar+radar': '#e11d48', radar: '#0d9488', 'lidar+radar': '#78716c',
  };
  const OTHER_COLOR = '#94a3b8';

  // One key per set of inputs, in a fixed order ("camera+lidar" whichever way the source listed them);
  // 'unknown' when the entry does not say.
  function modalityKey(list) {
    const have = new Set(list || []);
    const parts = MODALITY_ORDER.filter(m => have.has(m));
    (list || []).forEach(m => { if (parts.indexOf(m) < 0) parts.push(m); });
    return parts.length ? parts.join('+') : 'unknown';
  }

  // Which groups get a colour. Only groups that say what they use count, and a group needs at least 3
  // entries and 3% of those entries. Colours are used only when there are at least two such groups; the
  // page then shows a legend of just those. `colored` false means one colour and no legend.
  // Does the inputs column say anything on this board: at least two different sets of inputs are known among
  // the entries. One set for everyone (a camera-only simulator) or no information at all is no column.
  function inputsInformative(entries) {
    const known = new Set();
    (entries || []).forEach(e => { const k = modalityKey(e.modality); if (k !== 'unknown') known.add(k); });
    return known.size >= 2;
  }

  // The Variant column is there when at least one method has a setup text (a backbone, a size, an ablation, a run).
  function setupInformative(entries) {
    return (entries || []).some(e => e && e.setup);
  }

  // ---- the variants of one method -------------------------------------------------------------
  // The rows of one method in one paper and one split are its variants (a backbone, a size, an ablation, a run). The page
  // shows the best variant of each method, all of them, or the ones the reader ticks.
  function variantKey(e) {
    return [e.method, e.setup || '', e.table || '', e.row == null ? '' : e.row, e.split, e.date || ''].join('|');
  }
  function methodKey(e) {
    return norm(e.arxiv_id || e.paper_url || '') + '|' + norm(e.method) + '|' + e.split;
  }
  function variantGroups(entries) {
    const groups = new Map();
    (entries || []).forEach(e => { const k = methodKey(e); if (!groups.has(k)) groups.set(k, []); groups.get(k).push(e); });
    return groups;
  }
  function hasVariants(entries) {
    for (const g of variantGroups(entries).values()) if (g.length > 1) return true;
    return false;
  }
  // The best row of a group by the primary metric pm = {id, direction}; the first row when none has a value.
  function bestOf(group, pm) {
    let best = null;
    group.forEach(e => {
      const v = e.values && e.values[pm.id] ? e.values[pm.id].v : null;
      if (v == null) return;
      if (best == null || (pm.direction === 'higher' ? v > best.v : v < best.v)) best = { e, v };
    });
    return best ? best.e : group[0];
  }
  // mode 'best': one row per method; 'all': every row; 'manual': the rows whose variantKey is in `chosen` (a Set) for a
  // method with several variants, and every row of a method that has only one. The order of the input is kept.
  function pickVariants(entries, mode, chosen, pm) {
    const list = entries || [];
    if (mode === 'all') return list.slice();
    const keep = new Set();
    variantGroups(list).forEach(g => {
      if (g.length === 1) keep.add(g[0]);
      else if (mode === 'manual') g.forEach(e => { if (chosen && chosen.has(variantKey(e))) keep.add(e); });
      else keep.add(bestOf(g, pm));
    });
    return list.filter(e => keep.has(e));
  }
  // Rank by the primary metric within each split, equal values sharing a rank (the build ranks the same way): Map(entry -> rank).
  function rankEntries(entries, pm) {
    const ranks = new Map(), bySplit = {};
    (entries || []).forEach(e => { if (e.values && e.values[pm.id]) (bySplit[e.split] = bySplit[e.split] || []).push(e); });
    Object.keys(bySplit).forEach(s => {
      const rows = bySplit[s].slice().sort((a, b) => pm.direction === 'higher' ? b.values[pm.id].v - a.values[pm.id].v : a.values[pm.id].v - b.values[pm.id].v);
      let last = null, rank = 0;
      rows.forEach((e, i) => { const v = Math.round(e.values[pm.id].v * 1e6) / 1e6; if (v !== last) { rank = i + 1; last = v; } ranks.set(e, rank); });
    });
    return ranks;
  }

  function modalityGroups(items, keyOf) {
    const count = {};
    let known = 0;
    items.forEach(it => { const k = keyOf(it); if (k !== 'unknown') { count[k] = (count[k] || 0) + 1; known++; } });
    const need = Math.max(3, Math.ceil(known * 0.03));
    const groups = Object.keys(count).filter(k => count[k] >= need).sort((a, b) => count[b] - count[a] || (a < b ? -1 : 1));
    return { colored: groups.length >= 2, groups, count };
  }

  function modalityColor(key, groups) {
    if (groups.indexOf(key) < 0) return OTHER_COLOR;
    return MODALITY_COLORS[key] || OTHER_COLOR;
  }

  // ---- the best-over-time picture: one geometry for the board page and the overview cards -------------
  // A smooth, non-overshooting curve (monotone cubic) through points given as [x, y] pairs.
  function smooth(pts) {
    const r = n => Math.round(n * 100) / 100;
    const n = pts.length;
    if (n < 3) return pts.map((p, i) => (i ? 'L' : 'M') + r(p[0]) + ' ' + r(p[1])).join(' ');
    const dx = [], m = [];
    for (let i = 0; i < n - 1; i++) { dx.push(pts[i + 1][0] - pts[i][0]); m.push((pts[i + 1][1] - pts[i][1]) / (dx[i] || 1)); }
    const t = [m[0]];
    for (let i = 1; i < n - 1; i++) t.push(m[i - 1] * m[i] <= 0 ? 0 : (m[i - 1] + m[i]) / 2);
    t.push(m[n - 2]);
    for (let i = 0; i < n - 1; i++) {
      if (m[i] === 0) { t[i] = 0; t[i + 1] = 0; continue; }
      const a = t[i] / m[i], b = t[i + 1] / m[i], s = a * a + b * b;
      if (s > 9) { const k = 3 / Math.sqrt(s); t[i] = k * a * m[i]; t[i + 1] = k * b * m[i]; }
    }
    let d = 'M' + r(pts[0][0]) + ' ' + r(pts[0][1]);
    for (let i = 0; i < n - 1; i++) {
      const h = dx[i] / 3;
      d += ' C' + r(pts[i][0] + h) + ' ' + r(pts[i][1] + t[i] * h) + ' ' + r(pts[i + 1][0] - h) + ' ' + r(pts[i + 1][1] - t[i + 1] * h) + ' ' + r(pts[i + 1][0]) + ' ' + r(pts[i + 1][1]);
    }
    return d;
  }

  // The geometry of the picture. points: [{t (a time in ms), v (the value), ...}], direction of the metric,
  // g: the drawing box {W, H, L, R, T, B, PADX}. A value far outside the rest (splitOutliers) is left out.
  // Values go up the page as they grow, whatever the direction of the metric, so a lower-is-better metric
  // falls over time. The curve is the best-so-far frontier, from the first result on, running on level to
  // the right edge. Returns null with fewer than three points left. The board page draws its axes and dots
  // from this, and so does the miniature on the overview: the two always show the same picture.
  function plotModel(points, direction, g) {
    const sp = splitOutliers(points, p => p.v);
    const pts = sp.kept;
    if (pts.length < 3) return null;
    const t0 = Math.min.apply(null, pts.map(p => p.t)), t1 = Math.max.apply(null, pts.map(p => p.t));
    let v0 = Math.min.apply(null, pts.map(p => p.v)), v1 = Math.max.apply(null, pts.map(p => p.v));
    const pad = (v1 - v0) * .06 || .01; v0 -= pad; v1 += pad;
    const x = t => g.L + g.PADX + (t1 === t0 ? 0 : (t - t0) / (t1 - t0)) * (g.W - g.L - g.R - 2 * g.PADX);
    const y = v => g.T + (1 - (v - v0) / (v1 - v0)) * (g.H - g.T - g.B);
    const order = pts.slice().sort((a, b) => a.t - b.t || (direction === 'higher' ? b.v - a.v : a.v - b.v));
    let best = null; const front = [];
    order.forEach(p => { if (best == null || (direction === 'higher' ? p.v > best : p.v < best)) { front.push([x(p.t), y(p.v)]); best = p.v; } });
    front.push([g.W - g.R, front[front.length - 1][1]]);
    return { pts, out: sp.dropped, t0, t1, v0, v1, x, y, curve: smooth(front) };
  }

  // ---- "best in this column" -------------------------------------------------------------
  const roundTo = (v, decimals) => Number(v.toFixed(decimals == null ? 3 : decimals));

  // The best value of a column as displayed (rounded to the metric's decimals), so values that look equal
  // are all best. null when fewer than two methods have a value (nothing to compare).
  function bestValue(values, direction, decimals) {
    const r = values.filter(v => v != null && isFinite(v)).map(v => roundTo(v, decimals));
    if (r.length < 2) return null;
    return direction === 'higher' ? Math.max.apply(null, r) : Math.min.apply(null, r);
  }
  const isBest = (v, best, decimals) => best != null && v != null && roundTo(v, decimals) === best;

  // ---- chart axis ---------------------------------------------------------------------
  // Round tick values (1, 2 or 5 times a power of ten) inside [lo, hi], with the decimals to print them.
  function niceTicks(lo, hi, want) {
    const n = want || 4, range = hi - lo;
    if (!(range > 0)) return { ticks: [lo], decimals: 3 };
    const raw = range / n, mag = Math.pow(10, Math.floor(Math.log10(raw))), f = raw / mag;
    const step = (f < 1.5 ? 1 : f < 3 ? 2 : f < 7 ? 5 : 10) * mag;
    const decimals = Math.max(0, -Math.floor(Math.log10(step) + 1e-9));
    const ticks = [];
    for (let v = Math.ceil(lo / step - 1e-9) * step; v <= hi + step * 1e-9; v += step) ticks.push(Number(v.toFixed(decimals)));
    return { ticks, decimals };
  }

  // The unit worth printing next to a metric name: fractions, counts and plain scores have none.
  function unitText(metric) {
    const u = metric && metric.unit;
    if (!u || u === 'fraction' || u === 'count' || u === 'score') return '';
    return u === 'percent' ? '%' : u;
  }

  // "Dyn (lower is better)", "L2 3s (m, lower is better)", "Fl-all (%, lower is better)".
  function axisLabel(metric) {
    const u = unitText(metric);
    return metric.label + ' (' + (u ? u + ', ' : '') + (metric.direction === 'higher' ? 'higher' : 'lower') + ' is better)';
  }

  // ---- code links ------------------------------------------------------------------------
  // What a code link says about whose code it is. kind is "official", "unclear" (about the paper, but nothing
  // says who wrote it) or "community" (a fork or reimplementation); none when the link was never checked.
  // Returns the tooltip, the text next to the icon in the detail view and a CSS class for the icon.
  function codeKindInfo(kind, onGithub) {
    const where = onGithub ? ' on GitHub' : '';
    if (kind === 'official') return { tip: 'Official code' + where, text: 'Code', cls: 'official' };
    if (kind === 'community') return { tip: 'Community code' + where + ' (a reimplementation or fork, not by the authors)', text: 'Community code', cls: 'community' };
    if (kind === 'unclear') return { tip: 'Code' + where + ' (not confirmed as the authors’)', text: 'Code (author not confirmed)', cls: 'unclear' };
    return { tip: 'Code' + where, text: 'Code', cls: '' };
  }

  // The value of the "Code" filter for an entry.
  function codeAtom(entry) {
    if (!entry.code_url) return 'no';
    return entry.code_kind === 'official' || entry.code_kind === 'community' ? entry.code_kind : 'unclear';
  }

  // ---- the overview of all leaderboards --------------------------------------------------
  // The order of the areas normally comes from benchmarks.json ("areas"); this is the fallback.
  const AREA_ORDER = ['Detection and tracking', 'Segmentation and occupancy', 'Depth, flow and geometry', 'Prediction', 'Planning and driving', 'Localisation', 'Scene understanding'];
  const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

  // "LiDAR scene flow (five datasets)" -> "LiDAR scene flow": the task without a closing remark in brackets.
  function taskBase(task) { return String(task == null ? '' : task).replace(/\s*\([^)]*\)\s*$/, '').trim(); }
  // The remark in the brackets at the end of a task ("LiDAR scene flow (five datasets)" -> "Five datasets"), else ''. A card shows
  // this under its name: the task itself is already the heading of its group.
  function taskRemark(task) {
    const m = /\(([^)]*)\)\s*$/.exec(String(task == null ? '' : task));
    return m && m[1].trim() ? m[1].trim().charAt(0).toUpperCase() + m[1].trim().slice(1) : '';
  }

  // "2026-10-21" -> "Oct 2026"; '' for anything else.
  function monthLabel(date) {
    const m = /^(\d{4})-(\d{2})/.exec(String(date || ''));
    return m && +m[2] >= 1 && +m[2] <= 12 ? MONTHS[+m[2] - 1] + ' ' + m[1] : '';
  }

  // Two letters and a hue for a dataset, the same every time: "nuScenes" NS, "Waymo Open Dataset" WO,
  // "KITTI 2015" KI, "Argoverse 2" AR. Stands in for a logo.
  function datasetMark(name) {
    const words = String(name || '').match(/[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+/g) || [];
    let text = '?';
    if (words.length >= 2 && !/^\d+$/.test(words[1]) && words[1].length > 1) text = words[0][0] + words[1][0];
    else if (words.length) text = words[0].slice(0, 2);
    let h = 5381;
    for (let i = 0; i < String(name || '').length; i++) h = ((h * 33) ^ String(name).charCodeAt(i)) >>> 0;
    return { text: text.toUpperCase(), hue: h % 360 };
  }

  // The long tasks under a shorter name, so that the heading of a group fits above its cards (21 characters at most, a test
  // checks every task of the config). Only the text that is shown changes: the groups keep the full task.
  const SHORT_TASKS = {
    'online vectorized hd map construction': 'HD Map Construction',
    'scenario mining, temporal track': 'Temporal Scenarios',
    '3d semantic occupancy prediction': '3D Semantic Occupancy',
    '3d occupancy prediction': '3D Occupancy',
    'point cloud registration': 'Registration',
    'driving video generation': 'Video Generation',
    'lidar scene generation': 'LiDAR Generation',
    'monocular 3d object detection': 'Mono 3D Detection',
    '3d multi-object tracking': '3D Object Tracking',
    '4d occupancy forecasting': 'Occupancy Forecast',
    'lidar semantic segmentation': 'LiDAR Semantic',
    'lidar panoptic segmentation': 'LiDAR Panoptic',
    'monocular depth estimation': 'Monocular Depth',
    'spatial question answering': 'Spatial QA',
    'driving question answering': 'Driving QA',
    'driving visual question answering': 'Driving VQA',
    'bev future instance prediction': 'BEV Future Instances',
    'vehicle trajectory prediction': 'Vehicle Trajectory',
    'driving scene reconstruction': 'Scene Reconstruction',
    'future object localization': 'Future Localization',
  };
  const MAX_TITLE = 21;
  function shortTask(task) {
    const t = taskBase(task);
    return SHORT_TASKS[t.toLowerCase()] || t;
  }

  // Group the boards for the overview. mode "task" (the group is the task, the card shows the dataset) or
  // "dataset" (the opposite); sort "results", "newest" or "name" orders the cards inside a group. Groups are
  // ordered by area, then by how many results they hold.
  function groupBoards(boards, mode, sort, areaOrder) {
    const order = areaOrder && areaOrder.length ? areaOrder : AREA_ORDER;
    const byDataset = mode === 'dataset';
    const groups = new Map();
    boards.forEach(b => {
      const key = byDataset ? (b.family || b.dataset) : taskBase(b.task);
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(b);
    });
    const label = b => byDataset ? shortTask(b.task) : b.dataset;
    const cmp = {
      results: (a, b) => b.entries - a.entries || label(a).localeCompare(label(b)),
      newest: (a, b) => String(b.newest || '').localeCompare(String(a.newest || '')) || label(a).localeCompare(label(b)),
      name: (a, b) => label(a).localeCompare(label(b)),
    }[sort] || ((a, b) => b.entries - a.entries);
    const areaRank = a => { const i = order.indexOf(a); return i < 0 ? order.length : i; };
    const out = [];
    groups.forEach((items, title) => {
      items.sort(cmp);
      const count = {};
      items.forEach(b => { count[b.area || 'Other'] = (count[b.area || 'Other'] || 0) + 1; });
      const area = Object.keys(count).sort((a, b) => count[b] - count[a] || areaRank(a) - areaRank(b))[0];
      out.push({ title, short: byDataset ? title : shortTask(title), area, items, total: items.reduce((s, b) => s + b.entries, 0), label });
    });
    out.sort((a, b) => areaRank(a.area) - areaRank(b.area) || b.total - a.total || a.title.localeCompare(b.title));
    return out;
  }

  const api = {
    shortName, splitVariant, repeatsMethod, splitOutliers, modalityKey, modalityGroups, modalityColor, inputsInformative, setupInformative, variantKey, methodKey, variantGroups, hasVariants, bestOf, pickVariants, rankEntries, OTHER_COLOR,
    MODALITY_COLORS, bestValue, isBest, niceTicks, unitText, axisLabel, codeKindInfo, codeAtom,
    AREA_ORDER, taskBase, taskRemark, shortTask, MAX_TITLE, monthLabel, datasetMark, smooth, plotModel, groupBoards,
  };
  root.LBDisplay = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
})(typeof window !== 'undefined' ? window : globalThis);
