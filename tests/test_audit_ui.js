'use strict';
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
class Element {
  constructor() { this.children = []; this.events = {}; this.dataset = {}; this.value = ''; this.textContent = ''; this.attrs = {}; }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children = nodes; }
  setAttribute(name, value) { this.attrs[name] = value; }
  addEventListener(name, fn) { this.events[name] = fn; }
  click() { this.events.click?.(); }
}
const cases = [
  {case_id: 'C001', mint: 'Mint1', symbol: 'XLM', coin_name: 'Stellar', coingecko_id: 'stellar', token_name: '<img onerror=alert(1)>', launch_date: '2026-01-01', token_x: 'stellarorg', coin_x: 'stellarorg'},
  {case_id: 'C002', mint: 'Mint2', symbol: 'XLM', coin_name: 'Stellar', coingecko_id: 'stellar', token_name: 'XLM'}
];
async function setup({store = new Map(), rows = cases, failed = false, blocked = false} = {}) {
  const ids = ['progress', 'case-title', 'case-id', 'case-facts', 'case-links', 'audit-note', 'audit-status', 'audit-prev', 'audit-next', 'audit-download'];
  const elements = Object.fromEntries(ids.map(id => [id, new Element()]));
  const buttons = ['official', 'copy', 'namesake', 'derivative', 'unsure'].map(label => {
    const button = new Element(); button.dataset.label = label; return button;
  });
  const window = {}, blobs = [];
  vm.runInNewContext(fs.readFileSync(`${__dirname}/../census/static/audit.js`, 'utf8'), {
    window, document: {getElementById: id => elements[id], createElement: () => new Element(), querySelectorAll: () => buttons},
    fetch: async url => { assert.equal(url, 'data/audit_cases.json'); return {ok: !failed, json: async () => rows}; },
    localStorage: {getItem: key => store.get(key), setItem: (key, value) => { if (blocked) throw Error('blocked'); store.set(key, value); }},
    Blob, URL: {createObjectURL: blob => { blobs.push(blob); return 'blob:review'; }, revokeObjectURL() {}}, setTimeout() {}
  });
  await window.CensusAuditReady;
  return {elements, buttons, window, store, blobs};
}
test('blind review saves labels and notes, restores position, and exports quoted CSV', async () => {
  const first = await setup();
  first.buttons[1].click();
  first.elements['audit-note'].value = 'a, "quote"\nand a URL';
  first.elements['audit-note'].events.input();
  first.elements['audit-next'].click();
  first.buttons[0].click();
  assert.match(first.elements.progress.textContent, /^2 of 2 · 2 labelled/);
  first.elements['audit-download'].click();
  const csv = await first.blobs[0].text();
  assert.equal(csv, 'case_id,label,note\r\n"C001","copy","a, ""quote""\nand a URL"\r\n"C002","official",""\r\n');
  assert.doesNotMatch(csv, /our_label|stratum|Mint1/);
  const restored = await setup({store: first.store});
  assert.equal(restored.buttons[0].attrs['aria-pressed'], 'true');
  restored.elements['audit-prev'].click();
  assert.equal(restored.buttons[1].attrs['aria-pressed'], 'true');
  assert.equal(restored.elements['audit-note'].value, 'a, "quote"\nand a URL');
  assert.equal(restored.elements['case-facts'].children[3].textContent, '<img onerror=alert(1)>');
});
test('a different sample does not inherit answers with the same case IDs', async () => {
  const first = await setup(); first.buttons[1].click();
  const next = await setup({store: first.store, rows: [{...cases[0], mint: 'ChangedMint'}]});
  assert.match(next.elements.progress.textContent, /0 labelled/);
  assert.ok(next.buttons.every(button => button.attrs['aria-pressed'] === 'false'));
});
test('review reports unavailable cases and storage without discarding in-memory answers', async () => {
  const failed = await setup({failed: true});
  assert.match(failed.elements['case-title'].textContent, /Cases unavailable/);
  const blocked = await setup({blocked: true}); blocked.buttons[1].click();
  assert.match(blocked.elements['audit-status'].textContent, /storage unavailable/);
  blocked.elements['audit-download'].click();
  assert.match(await blocked.blobs[0].text(), /"C001","copy"/);
});
