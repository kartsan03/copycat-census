'use strict';
// The real visuals.js cohort flow and timeline on a stub canvas, drawn once under reduced motion.
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

function cohortUi(data) {
  const texts = [], handlers = {};
  const ctx = new Proxy({fillText: (text, x, y) => texts.push(String(text))}, {
    get: (target, key) => (key in target ? target[key] : () => {}), set: () => true});
  const canvas = {getContext: () => ctx, getBoundingClientRect: () => ({left: 0, top: 0, width: 1000, height: 600}),
    addEventListener: (type, fn) => { handlers[type] = fn; }, setAttribute() {}};
  const readout = {textContent: ''};
  const buttons = ['all', 'live', 'feed', 'links'].map(filter => {
    const button = {dataset: {filter}, listeners: {}, addEventListener: (type, fn) => { button.listeners[type] = fn; }, setAttribute() {}};
    return button;
  });
  const ids = {'flow-canvas': canvas, 'cohort-data': {textContent: JSON.stringify(data)}, 'flow-readout': readout};
  const document = {documentElement: {}, hidden: false, getElementById: id => ids[id] || null, addEventListener() {},
    querySelectorAll: selector => (selector === '[data-filter]' ? buttons : [])};
  const window = {matchMedia: () => ({matches: true}), addEventListener() {}, location: {hash: ''}, devicePixelRatio: 1};
  // Reduced motion: a frame is drawn synchronously on load and after a filter press; pointer moves only read the hit
  // areas of the last frame.
  let draw = true;
  vm.runInNewContext(fs.readFileSync(`${__dirname}/../census/static/visuals.js`, 'utf8'), {window, document,
    getComputedStyle: () => ({getPropertyValue: () => '#888888'}), requestAnimationFrame: frame => { if (draw) frame(16); return 0; }});
  draw = false;
  // Every readout the pointer can raise across the canvas.
  const sweep = () => {
    const seen = new Set();
    for (let x = 0; x <= 1000; x += 2) for (let y = 0; y <= 600; y += 4) { handlers.pointermove({clientX: x, clientY: y}); seen.add(readout.textContent); }
    handlers.pointerleave();
    return [...seen];
  };
  const press = filter => { draw = true; buttons.find(button => button.dataset.filter === filter).listeners.click(); draw = false; };
  return {texts, readout, sweep, press};
}

// As cohort_data() writes it: [minute from the window start, feed, links, agrees, read, mint number].
const DEC10 = 3 * 1440 + 40;  // the 10 Dec feed's enrollments, 00:40 UTC, after the 68-hour launch window closed
const data = {from: '2026-12-07T00:00:00Z', to: '2026-12-09T20:00:00Z', as_of: '2026-12-10T12:12:16Z', due_hours: 48, due: [],
  s: [[60, 0, 1, 1, 1, 0], [1480, 1, 1, 1, 1, 0], [1480, 1, 1, 1, 0, 1], [200, 0, -1, 0, 0, 2],
    [DEC10, 1, 0, 1, 0, 3], [DEC10, 1, 0, 1, 0, 4], [DEC10 + 5, 1, 0, 1, 0, 5]]};

test('10 Dec feed enrollments are binned on the timeline, which runs to the report cut with the window close marked', () => {
  const ui = cohortUi(data);
  // Peak 3 is the 10 Dec 00:00 hour; the 7–9 Dec hours hold at most 2.
  assert.ok(ui.texts.includes('SIGHTINGS PER HOUR · PEAK 3'), ui.texts.join(' | '));
  for (const mark of ['FIRST 48 H DUE', 'LAUNCH WINDOW CLOSES', 'REPORT CUT 10 DEC']) assert.ok(ui.texts.includes(mark), mark);
  assert.ok(ui.texts.includes('10 DEC'), 'the axis carries a 10 Dec day label');
  const seen = ui.sweep();
  assert.ok(seen.includes('10 Dec 00:00–01:00 UTC · 0 live, 3 feed · after the launch window closed'), seen.filter(t => /10 Dec/.test(t)).join(' | '));
  assert.ok(seen.includes('9 Dec 19:00–20:00 UTC · 0 live, 0 feed'), 'the last window hour is not flagged');
  assert.ok(seen.includes('10 Dec 13:00–14:00 UTC · after the report cut') === false, 'the axis ends at the report cut hour');
  // Every sighting is on the axis: the bins add up to all seven.
  const total = seen.map(text => text.match(/· (\d+) live, (\d+) feed/)).filter(Boolean).reduce((sum, [, a, b]) => sum + Number(a) + Number(b), 0);
  assert.equal(total, data.s.length);
});

test('48-hour outcome fractions count distinct mints, in the full view and every filter, while flows stay in sightings', () => {
  const ui = cohortUi(data);
  assert.ok(ui.texts.includes('Same tier'));
  assert.ok(ui.texts.includes('No confirmed match'));
  // Seven sightings, six mints (mint 0 seen live and enrolled from the feed), one measured.
  assert.match(ui.readout.textContent, /^All sightings: 7 · .* · 48-hour outcomes measured for 1 of 6 mints by the report cut \(10 Dec\)/);
  let seen = ui.sweep();
  assert.ok(seen.includes('48 h outcome measured · 1 of 6 mints (2 sightings)'), seen.join(' | '));
  assert.ok(seen.includes('48 h outcome not measured · 5 of 6 mints (5 sightings)'));
  assert.ok(seen.some(text => /^Live sightings · 2 of 7 sightings$/.test(text)));
  ui.press('links');
  // Three sightings that list the coin's links: mint 0 twice and mint 1.
  assert.match(ui.readout.textContent, /^Sightings that list the coin’s own links: 3 · .* · 48-hour outcomes measured for 1 of 2 mints/);
  seen = ui.sweep();
  assert.ok(seen.includes('48 h outcome measured · 1 of 2 mints (2 sightings)'), seen.join(' | '));
  assert.ok(seen.includes('48 h outcome not measured · 1 of 2 mints (1 sightings)'));
  ui.press('feed');
  assert.match(ui.readout.textContent, /^Feed rows: 5 · .* · 48-hour outcomes measured for 1 of 5 mints/);
  ui.press('live');
  assert.match(ui.readout.textContent, /^Live sightings: 2 · .* · 48-hour outcomes measured for 1 of 2 mints/);
});
