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
  const answer = (result, row = null, status = 'listed', state = row ? 'valid' : 'absent') => ({live: {status, result}, feed: {state, row}});
  assert.equal(L.verdict(answer({matches: [{anchor: 'QRL', classification: 'official', official_reason: 'CoinGecko listing', exact_anchor_mint: true}]})).text,
    'Listed coin: CoinGecko lists this address for $QRL.');
  // Set aside by the rules but not shown to be the coin's listed address: never the listed coin's wording.
  assert.doesNotMatch(L.verdict(answer({matches: [{anchor: 'QRL', classification: 'official', official_reason: 'CoinGecko listing'}]})).text, /^Listed coin/);
  assert.equal(L.verdict(answer(copy())).text, 'Lookalike of $QRL: CoinGecko does not list this address for that coin, yet it carries the coin’s own website and X account.');
  assert.equal(L.verdict(answer(copy({matches: [{anchor: 'QRL', classification: 'copy', lists_coin_links: []}]}))).text, 'Lookalike of $QRL: CoinGecko does not list this address for that coin.');
  assert.match(L.verdict(answer({matches: [{anchor: 'QRL', classification: 'near'}]})).text, /^Near match to \$QRL/);
  assert.equal(L.verdict(answer(null, {anchor: 'XLM', tier: 'ticker_share'}, 'error')).text, 'In the feed as a ticker share of $XLM.');
  assert.match(L.verdict(answer({matches: [], coin_id: 'stellar'})).text, /its own coin \(stellar\)/);
  assert.match(L.verdict(answer({matches: [], symbol: 'ZZZ'})).text, /No tracked name matches “ZZZ”. Absence from the census is not a safety check./);
  assert.equal(L.verdict(answer(null, null, 'not_listed')).text, 'GeckoTerminal has no token at this address yet, and it is not in the feed.');
  assert.match(L.verdict(answer(null, null, 'busy')).text, /rate-limiting/);
  assert.match(L.verdict(answer(null, null, 'error')).text, /could not be read/);
  // Only a valid receipt's row is a verdict; only a verified absence says "not in the feed".
  for (const state of ['altered', 'unavailable']) {
    const line = L.verdict(answer(null, {anchor: 'XLM', tier: 'ticker_share'}, 'error', state)).text;
    assert.doesNotMatch(line, /In the feed as|not in the feed/, state);
  }
});

test('a failed or altered receipt read never yields feed absence or a feed-backed verdict; the live read stands on its own', async () => {
  const R = require('../census/static/receipt.js');
  const base = `${__dirname}/data/receipt_feed/`, LOOK = '4rE5nBF2gH65JR2AMwXbjFSab3afMZhpg5CuPLZyRwwW';
  // The site's feed files, served from the receipt fixture through the real receipt.js; latest.json can answer 503.
  const served = ({down = false} = {}) => async url => {
    const name = url.replace('../data/feed/v1/', '');
    if (down && name === 'latest.json') return {ok: false, status: 503};
    if (!fs.existsSync(base + name)) return {ok: false, status: 404};
    const bytes = fs.readFileSync(base + name);
    return {ok: true, status: 200, arrayBuffer: async () => bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength)};
  };
  const real = fetcher => (mint, options) => R.verify(mint, {...options, fetcher});
  // (a) latest.json 503 and GeckoTerminal unavailable: no feed absence, no verdict.
  const a = load({info: {status: 'error'}, verify: real(served({down: true}))}).L;
  const offline = await a.lookup(LOOK);
  assert.equal(offline.feed.state, 'unavailable'); assert.match(offline.feed.reasons.join(), /503/);
  const offlineText = a.summary(offline).textContent;
  assert.equal(a.verdict(offline).text, 'GeckoTerminal could not be read just now, and the feed receipt could not be read, so whether it is in the feed is unknown.');
  assert.doesNotMatch(a.verdict(offline).text + offlineText, /not in the (feed|daily list)/i);
  assert.match(offlineText, /Receipt unavailable/); assert.equal(a.headline(offline).title, 'No live answer yet');
  // (b) latest.json 503 and GeckoTerminal available: the live classification stands, the feed is unknown, not "missing".
  const b = load({check: copy(), verify: real(served({down: true}))}).L;
  const live = await b.lookup(LOOK), liveText = b.summary(live).textContent;
  assert.equal(b.headline(live).title, 'Lookalike of $QRL'); assert.equal(b.verdict(live).tone, 'copy');
  assert.doesNotMatch(liveText, /not in the (feed|daily list)/i);
  assert.match(liveText, /Receipt unavailable/); assert.match(liveText, /daily list unknown: receipt unavailable, classified live/);
  // (c) an altered receipt (the page's tier differs from the receipt row) and GeckoTerminal unavailable.
  const c = load({info: {status: 'error'}, verify: real(served())}).L;
  const disputed = await c.lookup(LOOK, {shown: {tier: 'ticker_share'}});
  assert.equal(disputed.feed.state, 'altered'); assert.equal(disputed.feed.row.tier, 'lookalike');  // the receipt row is read...
  const head = c.headline(disputed), line = c.verdict(disputed), card = c.summary(disputed, {full: true});
  assert.equal(head.title, 'No live answer yet'); assert.equal(line.tone, 'none');  // ...and never promoted
  assert.equal(line.text, 'GeckoTerminal could not be read just now, and its feed receipt does not verify (row altered), so the feed row is disputed and not used.');
  assert.doesNotMatch(head.title + line.text + card.textContent, /Lookalike|Ticker share|In the feed as|not in the feed/i);
  assert.match(card.textContent, /Row altered/);
  assert.ok(!all(card).some(node => node.tagName === 'a' && /names\/|creators\.html/.test(node.href)));
  // The same altered receipt beside a live copy verdict: the live tier is used, the feed is called disputed.
  const d = load({check: copy({matches: [{anchor: 'QRL', classification: 'copy', tier: 'ticker_share', lists_coin_links: []}]}), verify: real(served())}).L;
  const both = await d.lookup(LOOK, {shown: {tier: 'ticker_share'}});
  assert.equal(d.headline(both).title, 'Ticker share of $QRL');
  assert.match(d.summary(both).textContent, /daily list disputed: receipt altered, classified live/);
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
  assert.match(fresh.textContent, /GT Score \(live\) 43 \(75 or more passes\)/);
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

test('the live check says why a token is set aside; "The real $X" and "Lists this address" only for its own listed address', async () => {
  const M = require('../census/static/mintcheck.js');
  const fixture = JSON.parse(fs.readFileSync(`${__dirname}/data/mintcheck_cases.json`, 'utf8'));
  const read = async title => {
    const item = fixture.cases.find(row => row.title === title);
    const document = {documentElement: {dataset: {}}, getElementById: () => null, createElement: tag => new Element(tag), createTextNode: text => text};
    const window = {CensusMintCheck: {...M, readInfo: async () => ({status: 'listed', attributes: item.attributes})},
      CensusReceipt: {verify: async () => ({state: 'absent', reasons: [], anchor: {state: 'pending'}, row: null})}};
    vm.runInNewContext(fs.readFileSync(`${__dirname}/../census/static/lookup.js`, 'utf8'),
      {window, document, fetch: async () => ({ok: true, json: async () => fixture.index}), performance: {now: () => 0}});
    const L = window.CensusLookup, answer = await L.lookup(item.mint);
    return {match: answer.live.result.matches[0], head: L.headline(answer), line: L.verdict(answer), text: L.summary(answer).textContent};
  };
  const expected = {
    'CoinGecko lists it (GeckoTerminal coin id)': ['other_coin', 'Another listed coin', ['Lists it as hype-other', ''], 'listed',
      /^CoinGecko lists this address as another coin, hype-other, not as \$HYPE/],
    "the name's own CoinGecko coin (listed first)": ['anchor_coin_id', 'Linked to $HYPE’s CoinGecko coin', ['Coin linked, address not listed', ''], 'aside',
      /^GeckoTerminal links this address to CoinGecko’s hyperliquid, but that coin’s entry does not list it/],
    'trending token (unlisted)': ['trending', 'Trending $HYPE, not listed', ['Not this address', 'no'], 'aside',
      /^This address trended on GeckoTerminal as \$HYPE.*CoinGecko does not list it\.$/],
    'bridge name': ['wrapper', 'Bridged or wrapped $AAVE', ['Not this address', 'no'], 'aside', /bridged or wrapped/],
    'hand label': ['hand_label', 'Hand-labelled, not a copy of $TRUMP', ['Not this address', 'no'], 'aside', /^A hand label/],
  };
  for (const [title, [evidence, heading, registry, tone, sentence]] of Object.entries(expected)) {
    const {match, head, line, text} = await read(title);
    assert.equal(match.classification, 'official', title);   // the pre-registered rules still keep it out of the count
    assert.equal(match.exact_anchor_mint, false, title); assert.equal(match.evidence, evidence, title);
    assert.equal(head.title, heading); assert.deepEqual([...head.registry], registry); assert.equal(line.tone, tone, title);
    assert.match(line.text, sentence, title);
    assert.doesNotMatch(text, /The real \$/, title); assert.doesNotMatch(text, /Lists this address/, title);
  }
  const own = await read('official mint for the name');
  assert.equal(own.match.exact_anchor_mint, true); assert.equal(own.match.evidence, 'anchor_mint');
  assert.equal(own.head.title, 'The real $AAVE'); assert.deepEqual([...own.head.registry], ['Lists this address', 'yes']);
  assert.equal(own.line.tone, 'official'); assert.equal(own.line.text, 'Listed coin: CoinGecko lists this address for $AAVE.');
  assert.match(own.text, /^The real \$AAVECoinGecko lists this address for \$AAVE\./); assert.match(own.text, /Lists this address/);
  // A copy is never marked as the exact listed address.
  const copied = await read('lookalike with site and X');
  assert.equal(copied.match.exact_anchor_mint, false); assert.equal(copied.match.evidence, null);
});

test('an unread memo log is its own state on the card and in the receipt, never "Anchor pending"; a recorded memo links to Solscan', () => {
  const {L} = load();
  const unread = {...FEED, anchor: {state: 'unread', reason: 'data/feed/v1/commitments.jsonl unavailable (503)'}};
  const card = L.summary({mint: MINT, ms: 30, live: {status: 'listed', result: copy()}, feed: unread}, {full: true});
  assert.match(card.textContent, /Receipt valid/); assert.match(card.textContent, /Memo log unread/);
  assert.doesNotMatch(card.textContent, /Anchor pending/);
  const chip = all(card).find(node => node.className === 'state unread');
  assert.ok(chip, 'the chip carries its own state class');
  const box = L.receipt({mint: MINT, ms: 30, feed: unread});
  assert.match(box.textContent, /Memo log unread · the memo log \(commitments\.jsonl\) could not be read just now, so whether a memo carries this root is unknown/);
  assert.doesNotMatch(box.textContent, /not written to Solana yet/);
  // The live QRL example with its day's memo recorded (RPC pruned) vs server-anchored.
  const recorded = {...FEED, anchor: {state: 'recorded', signature: 'z7Yt', slot: 479658621, cluster: 'mainnet'}};
  assert.match(L.summary({mint: MINT, ms: 30, live: {status: 'listed', result: copy()}, feed: recorded}, {full: true}).textContent, /Memo sent · this RPC no longer serves it · open it on Solscan/);
  const proof = L.receipt({mint: MINT, ms: 30, feed: recorded});
  assert.match(proof.textContent, /Solana anchorMemo sent · this RPC no longer serves it · open it on Solscan · memo transaction/);
  assert.equal(all(proof).find(node => node.tagName === 'a').href, 'https://solscan.io/tx/z7Yt?cluster=mainnet');
  const srv = {...FEED, anchor: {state: 'anchored_server', signature: 'z7Yt', slot: 479658621, cluster: 'mainnet'}};
  assert.match(L.summary({mint: MINT, ms: 30, live: {status: 'listed', result: copy()}, feed: srv}, {full: true}).textContent, /Anchored on Solana · read by this site’s server/);
});
