#!/usr/bin/env node
// Tests for the display helpers of the leaderboard pages (leaderboards/site/display.js): short names, the
// outlier rule of the best-over-time chart, which modality groups get a colour, the "best in this column"
// rule, round axis ticks and the axis label.
//
// Usage: node leaderboards/tests/display.test.js   (also run by test_display.py, so scripts/run_tests.py covers it)

'use strict';
const assert = require('assert');
const path = require('path');
const D = require(path.join(__dirname, '..', 'site', 'display.js'));

function run(name, fn) { fn(); console.log('ok   ' + name); }

// ---- short names ------------------------------------------------------------------------
run('a title with a colon is shortened to the part before it', () => {
  assert.strictEqual(D.shortName('Flow4D: Leveraging 4D Voxel Network for LiDAR Scene Flow Estimation'), 'Flow4D');
  assert.strictEqual(D.shortName('UniFlow: Zero-Shot LiDAR Scene Flow for Autonomous Vehicles'), 'UniFlow');
});

run('short names and names without a subtitle are left alone', () => {
  assert.strictEqual(D.shortName('SSF'), 'SSF');
  assert.strictEqual(D.shortName('ReAL-AD (VAD + MiniCPM-V)'), 'ReAL-AD (VAD + MiniCPM-V)');
  assert.strictEqual(D.shortName('Metric3Dv2 ViT-g CSTM_label (fine-tuned)'), 'Metric3Dv2 ViT-g CSTM_label (fine-tuned)'); // 40 characters
});

run('a row that is called "Baseline: X" keeps its method name', () => {
  assert.strictEqual(D.shortName('Baseline: NavFormer'), 'Baseline: NavFormer');
  assert.strictEqual(D.shortName('Baseline: Ego Status MLP'), 'Baseline: Ego Status MLP');
  assert.strictEqual(D.shortName('Flow4D: Baseline for scene flow estimation'), 'Flow4D');
});

run('a colon inside a token is not a subtitle', () => {
  assert.strictEqual(D.shortName('ratio 1:2 model'), 'ratio 1:2 model');
  assert.strictEqual(D.shortName('A: something'), 'A: something'); // a one-letter head tells nothing
});

run('a long name without a colon is cut at a word boundary with an ellipsis', () => {
  const s = D.shortName('Rethinking the Open-Loop Evaluation of End-to-End Autonomous Driving in nuScenes');
  assert.ok(s.endsWith('…'));
  assert.ok(s.length <= 38, s);
  assert.ok(!/\s…$/.test(s), s);
  assert.strictEqual(s, 'Rethinking the Open-Loop Evaluation…');
});

run('a long unbroken name is cut at the limit', () => {
  const s = D.shortName('x'.repeat(80));
  assert.strictEqual(s, 'x'.repeat(37) + '…');
});

run('a long head before the colon is cut too, and empty input is empty', () => {
  assert.ok(D.shortName('A very long method name that goes on and on and on: with a subtitle').endsWith('…'));
  assert.strictEqual(D.shortName(''), '');
  assert.strictEqual(D.shortName(null), '');
});

run('the paper line is left out when it only repeats the method name', () => {
  assert.strictEqual(D.repeatsMethod('Flow4D', 'Flow4D: Leveraging 4D Voxel Network'), true);
  assert.strictEqual(D.repeatsMethod('UniFlow-ssf', 'UniFlow: Zero-Shot LiDAR Scene Flow'), true);
  assert.strictEqual(D.repeatsMethod('Senna*', 'Senna: Bridging Large Vision-Language Models'), true);
  assert.strictEqual(D.repeatsMethod('BEV-Planner', 'Is Ego Status All You Need for Open-Loop End-to-End Driving'), false);
  assert.strictEqual(D.repeatsMethod('AD-MLP', 'Rethinking the Open-Loop Evaluation of End-to-End Autonomous Driving'), false);
});

// ---- outliers ---------------------------------------------------------------------------
const pts = vals => vals.map((v, i) => ({ v, i }));
const split = vals => D.splitOutliers(pts(vals), p => p.v);

run('one huge value of a lower-is-better metric is split off', () => {
  const r = split([0.22, 0.24, 0.26, 0.27, 0.3, 0.44, 0.47, 0.58, 0.61, 0.7, 0.7, 0.73, 0.74, 2.43]);
  assert.deepStrictEqual(r.dropped.map(p => p.v), [2.43]);
  assert.strictEqual(r.kept.length, 13);
});

run('one tiny value of a higher-is-better metric is split off', () => {
  const r = split([0.41, 0.72, 0.73, 0.74, 0.74, 0.75, 0.76, 0.77, 0.78]);
  assert.deepStrictEqual(r.dropped.map(p => p.v), [0.41]);
});

run('ordinary spread is not an outlier', () => {
  const r = split([0.1, 0.12, 0.15, 0.2, 0.22, 0.3, 0.31, 0.45, 0.5, 0.52]);
  assert.strictEqual(r.dropped.length, 0);
  assert.strictEqual(r.kept.length, 10);
});

run('the rule stays off with too few values or no spread', () => {
  assert.strictEqual(split([1, 1.1, 1.2, 1.1, 50]).dropped.length, 0);
  assert.strictEqual(split([2, 2, 2, 2, 2, 2, 2, 9]).dropped.length, 0);
});

run('the rule stays off when it would drop a quarter of the points', () => {
  assert.strictEqual(split([1, 1.01, 1.02, 1.03, 1.04, 1.05, 9, 9.1, 9.2]).dropped.length, 0);
});

run('input order is kept and the input is not changed', () => {
  const items = pts([0.3, 0.2, 9, 0.25, 0.28, 0.22, 0.27, 0.21]);
  const before = items.map(p => p.i).join();
  const r = D.splitOutliers(items, p => p.v);
  assert.strictEqual(items.map(p => p.i).join(), before);
  assert.deepStrictEqual(r.kept.map(p => p.i), [0, 1, 3, 4, 5, 6, 7]);
});

// ---- modality ---------------------------------------------------------------------------
run('a set of inputs has one key whatever order it was listed in', () => {
  assert.strictEqual(D.modalityKey(['lidar', 'camera']), 'camera+lidar');
  assert.strictEqual(D.modalityKey(['camera', 'lidar']), 'camera+lidar');
  assert.strictEqual(D.modalityKey(['radar', 'camera', 'lidar']), 'camera+lidar+radar');
  assert.strictEqual(D.modalityKey([]), 'unknown');
  assert.strictEqual(D.modalityKey(undefined), 'unknown');
});

const keys = spec => { const out = []; Object.keys(spec).forEach(k => { for (let i = 0; i < spec[k]; i++) out.push({ k }); }); return out; };
const groups = spec => D.modalityGroups(keys(spec), it => it.k);

run('one modality means one colour and no legend', () => {
  assert.strictEqual(groups({ lidar: 15 }).colored, false);
  assert.strictEqual(groups({ lidar: 15, unknown: 4 }).colored, false);
});

run('two sizeable groups get colours, ordered by size', () => {
  const g = groups({ 'camera+lidar': 21, camera: 18, unknown: 16, lidar: 2 });
  assert.strictEqual(g.colored, true);
  assert.deepStrictEqual(g.groups, ['camera+lidar', 'camera']);
});

run('a group needs at least 3 entries and 3% of the entries that name their inputs', () => {
  assert.deepStrictEqual(groups({ camera: 27, lidar: 71, 'camera+lidar': 71, 'camera+lidar+radar': 4 }).groups, ['camera+lidar', 'lidar', 'camera']);
  assert.deepStrictEqual(groups({ camera: 20, lidar: 20, 'camera+lidar+radar': 4 }).groups, ['camera', 'lidar', 'camera+lidar+radar']); // 4 of 44 is more than 3%
  assert.strictEqual(groups({ 'camera+lidar': 9, camera: 2, lidar: 1 }).colored, false);
  assert.strictEqual(groups({ camera: 3, lidar: 3 }).colored, true);
});

run('colours: a coloured group has its own, everything else is grey', () => {
  const g = groups({ camera: 30, lidar: 30, radar: 1 });
  assert.strictEqual(D.modalityColor('camera', g.groups), D.MODALITY_COLORS.camera);
  assert.strictEqual(D.modalityColor('lidar', g.groups), D.MODALITY_COLORS.lidar);
  assert.strictEqual(D.modalityColor('radar', g.groups), D.OTHER_COLOR);
  assert.strictEqual(D.modalityColor('unknown', g.groups), D.OTHER_COLOR);
  assert.notStrictEqual(D.MODALITY_COLORS.camera, D.MODALITY_COLORS.lidar);
});

// ---- best in a column ---------------------------------------------------------------------
run('the best is the highest or lowest value by direction, as displayed', () => {
  assert.strictEqual(D.bestValue([0.788, 0.777, 0.776], 'higher', 3), 0.788);
  assert.strictEqual(D.bestValue([0.22, 0.2421, 0.2566], 'lower', 4), 0.22);
  assert.strictEqual(D.bestValue([null, undefined, 3, 5], 'lower', 1), 3);
});

run('values that look equal are all best', () => {
  const best = D.bestValue([0.7881, 0.7884, 0.77], 'higher', 3);
  assert.strictEqual(best, 0.788);
  assert.strictEqual(D.isBest(0.7881, best, 3), true);
  assert.strictEqual(D.isBest(0.7884, best, 3), true);
  assert.strictEqual(D.isBest(0.77, best, 3), false);
});

run('nothing is best when there is nothing to compare', () => {
  assert.strictEqual(D.bestValue([0.5], 'higher', 3), null);
  assert.strictEqual(D.bestValue([], 'higher', 3), null);
  assert.strictEqual(D.isBest(0.5, null, 3), false);
  assert.strictEqual(D.isBest(null, 0.5, 3), false);
});

// ---- axis ---------------------------------------------------------------------------------
run('ticks are round numbers inside the range', () => {
  const a = D.niceTicks(0.1, 0.8, 4);
  assert.deepStrictEqual(a.ticks, [0.2, 0.4, 0.6, 0.8]);
  assert.strictEqual(a.decimals, 1);
  const b = D.niceTicks(0.638, 0.795, 4);
  assert.deepStrictEqual(b.ticks, [0.65, 0.7, 0.75]);
  assert.strictEqual(b.decimals, 2);
  assert.deepStrictEqual(D.niceTicks(55, 98, 4).ticks, [60, 70, 80, 90]);
});

run('the axis names the metric, its unit and which way is better', () => {
  assert.strictEqual(D.axisLabel({ label: 'Dyn', direction: 'lower', unit: 'score' }), 'Dyn (lower is better)');
  assert.strictEqual(D.axisLabel({ label: 'NDS', direction: 'higher', unit: 'fraction' }), 'NDS (higher is better)');
  assert.strictEqual(D.axisLabel({ label: 'L2 3s', direction: 'lower', unit: 'm' }), 'L2 3s (m, lower is better)');
  assert.strictEqual(D.axisLabel({ label: 'Fl-all', direction: 'lower', unit: 'percent' }), 'Fl-all (%, lower is better)');
  assert.strictEqual(D.axisLabel({ label: 'X', direction: 'higher' }), 'X (higher is better)');
});

// ---- code links -------------------------------------------------------------------------
run('a code link says whose code it is', () => {
  assert.strictEqual(D.codeKindInfo('official', true).tip, 'Official code on GitHub');
  assert.strictEqual(D.codeKindInfo('official', false).tip, 'Official code');
  assert.ok(/Community code on GitHub/.test(D.codeKindInfo('community', true).tip));
  assert.strictEqual(D.codeKindInfo('community', true).text, 'Community code');
  assert.ok(/not confirmed/.test(D.codeKindInfo('unclear', true).tip));
  assert.strictEqual(D.codeKindInfo(undefined, true).tip, 'Code on GitHub');
  assert.strictEqual(D.codeKindInfo(undefined, true).cls, '');
});

run('the code filter has one value per kind, and links that were never checked count as unconfirmed', () => {
  assert.strictEqual(D.codeAtom({}), 'no');
  assert.strictEqual(D.codeAtom({ code_url: 'https://github.com/a/b', code_kind: 'official' }), 'official');
  assert.strictEqual(D.codeAtom({ code_url: 'https://github.com/a/b', code_kind: 'community' }), 'community');
  assert.strictEqual(D.codeAtom({ code_url: 'https://github.com/a/b', code_kind: 'unclear' }), 'unclear');
  assert.strictEqual(D.codeAtom({ code_url: 'https://github.com/a/b' }), 'unclear');
});

// ---- the overview of all leaderboards ---------------------------------------------------
run('a task loses a closing remark in brackets', () => {
  assert.strictEqual(D.taskBase('LiDAR scene flow (five datasets)'), 'LiDAR scene flow');
  assert.strictEqual(D.taskRemark('LiDAR scene flow (five datasets)'), 'Five datasets');   // a card shows the remark, not the task again
  assert.strictEqual(D.taskRemark('LiDAR semantic segmentation (val)'), 'Val');
  assert.strictEqual(D.taskRemark('3D object detection'), '');
  assert.strictEqual(D.taskRemark(null), '');
  assert.strictEqual(D.taskBase('3D object detection'), '3D object detection');
  assert.strictEqual(D.taskBase(null), '');
});

run('a date becomes a month and year', () => {
  assert.strictEqual(D.monthLabel('2026-10-21'), 'Oct 2026');
  assert.strictEqual(D.monthLabel('2019-01-01'), 'Jan 2019');
  assert.strictEqual(D.monthLabel(''), '');
  assert.strictEqual(D.monthLabel('2026-13-01'), '');
});

run('a dataset mark is two capital letters and the same every time', () => {
  assert.strictEqual(D.datasetMark('nuScenes').text, 'NS');
  assert.strictEqual(D.datasetMark('Waymo Open Dataset').text, 'WO');
  assert.strictEqual(D.datasetMark('KITTI 2015').text, 'KI');
  assert.strictEqual(D.datasetMark('Argoverse 2').text, 'AR');
  assert.strictEqual(D.datasetMark('Cityscapes').text, 'CI');
  assert.strictEqual(D.datasetMark('').text, '?');
  assert.strictEqual(D.datasetMark('nuScenes').hue, D.datasetMark('nuScenes').hue);
  assert.ok(D.datasetMark('nuScenes').hue >= 0 && D.datasetMark('nuScenes').hue < 360);
});

const BOX = { W: 1000, H: 250, L: 64, R: 14, T: 10, B: 26, PADX: 10 };
const day = d => Date.parse(d);

run('the best-over-time picture needs at least three points', () => {
  assert.strictEqual(D.plotModel([], 'higher', BOX), null);
  assert.strictEqual(D.plotModel([{ t: day('2020-01-01'), v: 1 }, { t: day('2021-01-01'), v: 2 }], 'higher', BOX), null);
});

run('values go up the page as they grow, so a lower-is-better metric falls over time', () => {
  const pts = [['2020-01-01', 0.5], ['2021-01-01', 0.4], ['2022-01-01', 0.3], ['2023-01-01', 0.2]].map(p => ({ t: day(p[0]), v: p[1] }));
  const m = D.plotModel(pts, 'lower', BOX);
  assert.ok(m.y(0.2) > m.y(0.5));                       // the best (lowest) value is lower on the page
  const up = D.plotModel(pts.map(p => ({ t: p.t, v: 1 - p.v })), 'higher', BOX);
  assert.ok(up.y(0.8) < up.y(0.5));                     // a higher-is-better value rises
});

run('the curve starts at the first result and runs on level to the right edge', () => {
  const pts = [['2020-01-01', 0.5], ['2021-01-01', 0.6], ['2022-01-01', 0.7], ['2023-01-01', 0.65]].map(p => ({ t: day(p[0]), v: p[1] }));
  const m = D.plotModel(pts, 'higher', BOX);
  const first = /^M([\d.]+) ([\d.]+)/.exec(m.curve);
  assert.ok(Math.abs(+first[1] - m.x(day('2020-01-01'))) < 0.01 && Math.abs(+first[2] - m.y(0.5)) < 0.01);
  const last = m.curve.trim().split(' ').slice(-2).map(Number);
  assert.ok(Math.abs(last[0] - (BOX.W - BOX.R)) < 0.01 && Math.abs(last[1] - m.y(0.7)) < 0.01);   // level at the best value
  assert.ok(!/[Zz]/.test(m.curve));                                                               // never closed down to a baseline
});

run('one far-out value is left out of the picture and reported', () => {
  const vals = [0.50, 0.52, 0.51, 0.53, 0.54, 0.55, 9.0];
  const pts = vals.map((v, i) => ({ t: day('2020-0' + (i + 1) + '-01'), v }));
  const m = D.plotModel(pts, 'higher', BOX);
  assert.strictEqual(m.pts.length, 6);
  assert.strictEqual(m.out.length, 1);
  assert.ok(m.v1 < 1);                                  // the axis is not stretched to the wrong number
});

run('the card and the board page draw from one model', () => {
  const MINI = { W: 136, H: 34, L: 2, R: 3, T: 3, B: 3, PADX: 3 };
  const pts = [['2020-01-01', 0.5], ['2021-01-01', 0.6], ['2022-01-01', 0.7]].map(p => ({ t: day(p[0]), v: p[1] }));
  const big = D.plotModel(pts, 'higher', BOX), small = D.plotModel(pts, 'higher', MINI);
  const rel = (m, g, v) => (m.y(v) - g.T) / (g.H - g.T - g.B);
  assert.ok(Math.abs(rel(big, BOX, 0.6) - rel(small, MINI, 0.6)) < 1e-9);      // the same height on the page, in proportion
  assert.strictEqual(big.pts.length, small.pts.length);
});

run('boards are grouped by task or by dataset, areas first, bigger groups first', () => {
  const boards = [
    { dataset: 'nuScenes', task: '3D object detection', area: 'Perception', entries: 200 },
    { dataset: 'Waymo', task: '3D object detection', area: 'Perception', entries: 10 },
    { dataset: 'nuScenes', task: 'Open-loop planning', area: 'Planning', entries: 30 },
    { dataset: 'KITTI Odometry', task: 'Visual odometry', area: 'Localisation', entries: 20 },
    { dataset: 'AV2 challenge', task: 'LiDAR scene flow (five datasets)', area: 'Perception', entries: 15 },
    { dataset: 'Argoverse 2', task: 'LiDAR scene flow', area: 'Perception', entries: 23 },
  ];
  const order = ['Perception', 'Prediction', 'Planning', 'Localisation'];
  const byTask = D.groupBoards(boards, 'task', 'results', order);
  assert.deepStrictEqual(byTask.map(g => g.title), ['3D object detection', 'LiDAR scene flow', 'Open-loop planning', 'Visual odometry']);
  assert.deepStrictEqual(byTask[0].items.map(b => b.dataset), ['nuScenes', 'Waymo']);          // most results first
  assert.strictEqual(byTask[1].items.length, 2);                                                  // the challenge joins its task
  assert.strictEqual(byTask[0].label(byTask[0].items[0]), 'nuScenes');                            // the card shows the dataset
  const byData = D.groupBoards(boards, 'dataset', 'name', order);
  assert.deepStrictEqual(byData.find(g => g.title === 'nuScenes').items.map(b => b.task), ['3D object detection', 'Open-loop planning']);
  assert.strictEqual(byData.find(g => g.title === 'nuScenes').label(byData[0].items[0]) !== '', true);
  assert.strictEqual(D.groupBoards(boards, 'task', 'newest', order).length, 4);
});

run('variants of a dataset share one group in the dataset view', () => {
  const boards = [
    { dataset: 'KITTI 2012', family: 'KITTI', task: 'Stereo matching', area: 'Perception', entries: 25 },
    { dataset: 'KITTI 2015', family: 'KITTI', task: 'Stereo matching', area: 'Perception', entries: 35 },
    { dataset: 'KITTI Odometry', family: 'KITTI', task: 'Visual odometry', area: 'Localisation', entries: 20 },
    { dataset: 'Cityscapes', task: 'Semantic segmentation', area: 'Perception', entries: 30 },
  ];
  const g = D.groupBoards(boards, 'dataset', 'results', ['Perception', 'Localisation']);
  assert.deepStrictEqual(g.map(x => x.title).sort(), ['Cityscapes', 'KITTI']);
  assert.strictEqual(g.find(x => x.title === 'KITTI').items.length, 3);
  assert.strictEqual(g.find(x => x.title === 'KITTI').area, 'Perception');                       // the area most of its boards have
});

run('the order of the areas comes from the data when it is given', () => {
  const boards = [
    { dataset: 'A', task: 'T1', area: 'Planning and driving', entries: 50 },
    { dataset: 'B', task: 'T2', area: 'Detection and tracking', entries: 10 },
  ];
  assert.deepStrictEqual(D.groupBoards(boards, 'task', 'results', ['Detection and tracking', 'Planning and driving']).map(g => g.title), ['T2', 'T1']);
  assert.deepStrictEqual(D.groupBoards(boards, 'task', 'results', ['Planning and driving', 'Detection and tracking']).map(g => g.title), ['T1', 'T2']);
  assert.deepStrictEqual(D.groupBoards(boards, 'task', 'results').map(g => g.title), ['T2', 'T1']);         // without an order, the built-in list
});

run('a table and row added to a method name is shown apart from the name', () => {
  assert.deepStrictEqual(D.splitVariant('VLOD-TTA (table S4.T1 row 17)'), { name: 'VLOD-TTA', variant: 'Table S4.T1, row 17' });
  assert.deepStrictEqual(D.splitVariant('FooNet'), { name: 'FooNet', variant: '' });
  assert.deepStrictEqual(D.splitVariant('Foo (table A1.T2 row 3)  '), { name: 'Foo', variant: 'Table A1.T2, row 3' });
  assert.deepStrictEqual(D.splitVariant('Foo (ResNet-50)'), { name: 'Foo (ResNet-50)', variant: '' });      // a setup remark stays
  assert.strictEqual(D.shortName('Student-Pointmap (table S4.T5 row 12)'), 'Student-Pointmap');
  assert.strictEqual(D.shortName(null), '');
});

run('the inputs column is shown only when the methods differ in their inputs', () => {
  assert.strictEqual(D.inputsInformative([{ modality: ['camera'] }, { modality: ['camera', 'lidar'] }, {}]), true);
  assert.strictEqual(D.inputsInformative([{ modality: ['camera'] }, { modality: ['camera'] }, {}, {}]), false);
  assert.strictEqual(D.inputsInformative([{}, {}]), false);
  assert.strictEqual(D.inputsInformative([]), false);
  assert.strictEqual(D.inputsInformative([{ modality: ['lidar', 'camera'] }, { modality: ['camera', 'lidar'] }]), false);   // the same set in another order
});

run('footnote symbols after a name are not shown', () => {
  assert.strictEqual(D.shortName('ReflectDrive\u2020'), 'ReflectDrive');
  assert.strictEqual(D.shortName('R2SE-RS\u2021'), 'R2SE-RS');
  assert.strictEqual(D.shortName('Hydra-MDP-C (256x1024 ViT-L*)'), 'Hydra-MDP-C (256x1024 ViT-L)');
  assert.strictEqual(D.shortName('FSHNetbase \u2020'), 'FSHNetbase');
  assert.strictEqual(D.shortName('DeepInteraction++'), 'DeepInteraction++');                // a plus is part of a name
  assert.strictEqual(D.shortName('A*'), 'A');
});

run('the variant column is there when a method has a setup', () => {
  assert.strictEqual(D.setupInformative([{ method: 'A' }, { method: 'B', setup: 'ViT-L' }]), true);
  assert.strictEqual(D.setupInformative([{ method: 'A' }, { method: 'B', setup: '' }]), false);
  assert.strictEqual(D.setupInformative([]), false);
  assert.strictEqual(D.setupInformative(null), false);
});

// ---- the variants of a method: best, all, manual -------------------------------------------------------------------
const VPM = { id: 'ds', direction: 'higher' };
const ve = (method, setup, ds, extra) => Object.assign({ method, setup, split: 'test', arxiv_id: '2501.00001', table: 'S4.T1', row: 1, date: '2025-01-01', values: { ds: { v: ds } } }, extra || {});

run('rows of one method in one paper and split are its variants', () => {
  const a = ve('TFv6', '140', 90), b = ve('TFv6', '360', 95, { row: 2 }), c = ve('TFv6', '360', 80, { arxiv_id: '2501.00002' }), d = ve('TFv6', '360', 70, { split: 'val' });
  assert.strictEqual(D.hasVariants([a, c]), false);
  assert.strictEqual(D.hasVariants([a, b]), true);
  assert.strictEqual(D.variantGroups([a, b, c, d]).size, 3);                  // another paper and another split are other methods
  assert.strictEqual(D.methodKey(ve('MindDrive\u2020', '', 1)), D.methodKey(ve('MindDrive', '', 1)));      // a footnote symbol is no other method
});

run('best keeps one row per method, the best by the primary metric in either direction', () => {
  const a = ve('A', 'x', 90), b = ve('A', 'y', 95, { row: 2 }), c = ve('B', '', 50);
  assert.deepStrictEqual(D.pickVariants([a, b, c], 'best', null, VPM), [b, c]);
  assert.deepStrictEqual(D.pickVariants([a, b, c], 'best', null, { id: 'ds', direction: 'lower' }), [a, c]);
  const none = ve('N', 'x', 0, { values: {} }), none2 = ve('N', 'y', 0, { values: {}, row: 2 });
  assert.deepStrictEqual(D.pickVariants([none, none2], 'best', null, VPM), [none]);       // no value anywhere: the first row
});

run('all keeps every row and leaves the input alone', () => {
  const a = ve('A', 'x', 90), b = ve('A', 'y', 95, { row: 2 }), list = [a, b];
  const out = D.pickVariants(list, 'all', null, VPM);
  assert.deepStrictEqual(out, [a, b]);
  assert.notStrictEqual(out, list);
});

run('manual keeps the ticked variants of a method with several and every row of a method with one', () => {
  const a = ve('A', 'x', 90), b = ve('A', 'y', 95, { row: 2 }), c = ve('A', 'z', 80, { row: 3 }), s = ve('S', '', 10);
  assert.deepStrictEqual(D.pickVariants([a, b, c, s], 'manual', new Set([D.variantKey(a), D.variantKey(c)]), VPM), [a, c, s]);
  assert.deepStrictEqual(D.pickVariants([a, b, c, s], 'manual', new Set(), VPM), [s]);      // all unticked: the method is hidden
  assert.deepStrictEqual(D.pickVariants([a, b, c, s], 'manual', null, VPM), [s]);
});

run('variant keys tell rows of one method apart', () => {
  const a = ve('A', 'x', 90), b = ve('A', 'x', 91, { row: 2 });
  assert.notStrictEqual(D.variantKey(a), D.variantKey(b));
  assert.strictEqual(D.variantKey(a), D.variantKey(Object.assign({}, a)));
});

run('ranks are per split, by the primary metric, equal values share a rank', () => {
  const a = ve('A', '', 90), b = ve('B', '', 95), c = ve('C', '', 90), v = ve('V', '', 10, { split: 'val' });
  const r = D.rankEntries([a, b, c, v], VPM);
  assert.deepStrictEqual([r.get(b), r.get(a), r.get(c), r.get(v)], [1, 2, 2, 1]);
  const low = D.rankEntries([a, b], { id: 'ds', direction: 'lower' });
  assert.deepStrictEqual([low.get(a), low.get(b)], [1, 2]);
});

// ---- group titles -------------------------------------------------------------------------
run('every task of the config has a title that fits above the cards of its group', () => {
  const cfg = JSON.parse(require('fs').readFileSync(path.join(__dirname, '..', 'benchmarks.json'), 'utf8'));
  cfg.benchmarks.forEach(b => {
    const t = D.shortTask(b.task);
    assert.ok(t.length > 0 && t.length <= D.MAX_TITLE, b.id + ': "' + t + '" has ' + t.length + ' characters');
  });
});

run('a long task is shown shorter, a short one and its group are left alone', () => {
  assert.strictEqual(D.shortTask('Online Vectorized HD Map Construction'), 'HD Map Construction');
  assert.strictEqual(D.shortTask('Scenario Mining, Temporal Track'), 'Temporal Scenario Mining');
  assert.strictEqual(D.shortTask('Stereo Matching'), 'Stereo Matching');
  assert.strictEqual(D.shortTask('LiDAR Scene Flow (Five Datasets)'), 'LiDAR Scene Flow');
  const g = D.groupBoards([{ task: 'LiDAR Semantic Segmentation', dataset: 'A', entries: 1 }, { task: 'LiDAR Panoptic Segmentation', dataset: 'B', entries: 1 }], 'task', 'results');
  assert.deepStrictEqual(g.map(x => x.short).sort(), ['LiDAR Panoptic', 'LiDAR Semantic']);     // still two groups
  assert.ok(g.every(x => x.title.length > x.short.length));                                    // the full task stays as the group's name
});
