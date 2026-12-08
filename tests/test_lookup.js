'use strict';
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

class Element {
  constructor(tag = 'div') { this.tagName = tag; this.children = []; this.events = {}; this.value = ''; this.ownText = ''; this.className = ''; }
  set textContent(value) { this.ownText = value; this.children = []; }
  get textContent() { return this.ownText + this.children.map(node => typeof node === 'string' ? node : node.textContent).join(''); }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.ownText = ''; this.children = nodes; }
  addEventListener(name, fn) { this.events[name] = fn; }
  querySelector() { return null; }
}
const all = element => element.children.filter(c => typeof c !== 'string').flatMap(c => [c, ...all(c)]);
const MINT = 'C6YL8zED8Wf6vZyJ39sdpkPRerKQ56jBpwZdXrepump';
const FEED = {state: 'valid', reasons: [], snapshot_date: '2026-12-06', root: 'r'.repeat(64), previous_root: null, shard: '92',
  shard_sha256: 's'.repeat(64), rules_sha256: 'h'.repeat(64), anchor: {state: 'pending'},
  row: {anchor: 'QRL', tier: 'lookalike', first_seen_at: '2026-12-04T00:40:00Z'}};

function load({info = {status: 'listed', attributes: {}}, check = null, names = true, verify = async () => FEED} = {}) {
  const calls = {verify: [], fetch: []};
  const document = {documentElement: {dataset: {prefix: '../'}}, getElementById: () => null,
    createElement: tag => new Element(tag), createTextNode: text => text};
  const window = {
    CensusMintCheck: {GOOD_GT_SCORE: 75, readInfo: async () => info, check: (...args) => check},
    CensusReceipt: {verify: async (mint, options) => { calls.verify.push([mint, options]); return verify(mint, options); }}};
  const fetch = async url => { calls.fetch.push(url); return names ? {ok: true, json: async () => ({})} : {ok: false}; };
  vm.runInNewContext(fs.readFileSync(`${__dirname}/../census/static/lookup.js`, 'utf8'),
    {window, document, fetch, performance: {now: () => 0}, encodeURIComponent});
  return {L: window.CensusLookup, calls};
}
const copy = (extra = {}) => ({symbol: 'QRL', name: 'Quantum Resistant Ledger', gt_score: 43, good_gt_score: false, coin_id: null,
  matches: [{anchor: 'QRL', classification: 'copy', lists_coin_links: ['website', 'x']}], ...extra});

test('verdict: live classification first, then the feed row, then what GeckoTerminal said', () => {
  const {L} = load();
  const answer = (result, row = null, status = 'listed') => ({live: {status, result}, feed: {row}});
  assert.match(L.verdict(answer({matches: [{anchor: 'QRL', classification: 'official', official_reason: 'listed address'}]})).text, /^Listed coin: .*\$QRL \(listed address\)/);
  assert.equal(L.verdict(answer(copy())).text, 'Lookalike of $QRL: CoinGecko does not list this address for that coin, yet it carries the coin’s own website and X account.');
  assert.equal(L.verdict(answer(copy({matches: [{anchor: 'QRL', classification: 'copy', lists_coin_links: []}]}))).text, 'Lookalike of $QRL: CoinGecko does not list this address for that coin.');
  assert.match(L.verdict(answer({matches: [{anchor: 'QRL', classification: 'near'}]})).text, /^Near match to \$QRL/);
  assert.equal(L.verdict(answer(null, {anchor: 'XLM', tier: 'ticker_share'}, 'error')).text, 'In the feed as a ticker share of $XLM.');
  assert.match(L.verdict(answer({matches: [], coin_id: 'stellar'})).text, /its own coin \(stellar\)/);
  assert.match(L.verdict(answer({matches: [], symbol: 'ZZZ'})).text, /No tracked name matches “ZZZ”. Absence from the census is not a safety check./);
  assert.match(L.verdict(answer(null, null, 'not_listed')).text, /no token at this address yet/);
  assert.match(L.verdict(answer(null, null, 'busy')).text, /rate-limiting/);
  assert.match(L.verdict(answer(null, null, 'error')).text, /could not be read/);
});

test('lookup reads GeckoTerminal, the name list and the feed receipt together; no name list means no live verdict', async () => {
  const {L, calls} = load({check: copy()});
  const answer = await L.lookup(MINT, {shown: {tier: 'lookalike'}});
  assert.equal(answer.live.status, 'listed'); assert.equal(answer.live.result.symbol, 'QRL'); assert.equal(answer.feed, FEED);
  assert.deepEqual(calls.fetch, ['../data/check_names.json']);
  assert.equal(calls.verify[0][1].base, '../data/feed/v1/'); assert.deepEqual(calls.verify[0][1].shown, {tier: 'lookalike'});
  const offline = await load({check: copy(), names: false}).L.lookup(MINT);
  assert.equal(offline.live.status, 'error'); assert.equal(offline.live.result, null);
});

test('summary marks a fresh mint as classified live and shows the receipt and anchor states', () => {
  const {L} = load();
  const fresh = L.summary({mint: MINT, ms: 412, live: {status: 'listed', result: copy()},
    feed: {state: 'absent', snapshot_date: '2026-12-06', anchor: {state: 'pending'}, row: null}});
  assert.match(fresh.textContent, /GT Score 43 \(75 or more passes\)/);
  assert.match(fresh.textContent, /not in the daily list yet, classified live/);
  // Owner rule #8: no read timing or dates on the first answer; they sit in the receipt's details.
  assert.ok(!/read live in|2026-12-06/.test(fresh.textContent));
  assert.match(fresh.textContent, /Not in the feed/); assert.match(fresh.textContent, /Anchor pending/);
  const links = all(fresh).filter(node => node.tagName === 'a').map(node => node.href);
  assert.deepEqual(links, [`../check.html?mint=${MINT}`, '../names/qrl.html', `https://solscan.io/token/${MINT}`]);
  const known = L.summary({mint: MINT, ms: 30, live: {status: 'listed', result: copy()}, feed: FEED}, {full: true});
  assert.ok(!known.textContent.includes('first seen'));
  assert.match(known.textContent, /Receipt valid/);
  assert.ok(!known.textContent.includes('Open the full check'));
});

test('receipt: pending anchor is said in words, and changing one field in the browser shows the row as altered', async () => {
  const verify = async (mint, options) => (options.alter
    ? {state: 'altered', reasons: [`shard line ${options.alter(FEED.row).tier}`]} : FEED);
  const {L, calls} = load({verify});
  const box = L.receipt({mint: MINT, ms: 30, feed: FEED});
  assert.match(box.textContent, /Feed receipt & tamper test/);
  // The hashes and read details fold into one <details>; the tamper button stays outside it, one click away.
  const fold = all(box).find(node => node.tagName === 'details');
  assert.match(fold.textContent, /Day root/); assert.match(fold.textContent, /92\.jsonl · sha256 s{64}/);
  assert.match(fold.textContent, /First seen2026-12-04/); assert.match(fold.textContent, /Live read30 ms, GeckoTerminal, no key/);
  assert.ok(!all(fold).some(node => node.tagName === 'button'));
  assert.match(box.textContent, /Anchor pending · the day root is not written to Solana yet/);
  const button = all(box).find(node => node.tagName === 'button');
  await button.events.click();
  assert.equal(calls.verify.at(-1)[1].base, '../data/feed/v1/');
  assert.match(box.textContent, /Row altered/); assert.match(box.textContent, /Tier set to ticker share in this browser only: shard line ticker_share/);
  const recorded = L.receipt({mint: MINT, feed: {...FEED, row: null, anchor: {state: 'anchored', signature: 'SIG', cluster: 'devnet'}}});
  assert.equal(all(recorded).find(node => node.tagName === 'a').href, 'https://solscan.io/tx/SIG?cluster=devnet');
  assert.equal(all(recorded).find(node => node.tagName === 'button'), undefined);
});

test('wire rejects a malformed mint and never leaves the waiting shimmer after a failed read', async () => {
  const {L} = load({verify: async () => { throw new Error('offline'); }});
  const form = new Element('form'), input = new Element('input'), output = new Element();
  const run = L.wire(form, input, output);
  input.value = 'not a mint'; assert.equal(await run(), null); assert.match(output.textContent, /32 to 44 letters/);
  input.value = MINT; assert.equal(await run(), null);
  assert.match(output.textContent, /could not finish just now/);
  assert.ok(!all(output).some(node => node.className === 'shimmer'));
});
