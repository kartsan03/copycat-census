/* Offline interaction checks. This small DOM stub does not measure browser layout. */
'use strict';
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const real = require('../census/static/solana.js');
const vectors = JSON.parse(fs.readFileSync(`${__dirname}/data/pump_curve_samples.json`));
const M = require('../census/static/mintcheck.js');
const fixture = JSON.parse(fs.readFileSync(`${__dirname}/data/mintcheck_cases.json`, 'utf8'));
class Element {
  constructor(tag = 'div') { this.tagName = tag; this.children = []; this.events = {}; this.value = ''; this.dataset = {}; this.disabled = false; this.ownText = ''; }
  set textContent(value) { this.ownText = value; this.children = []; }
  get textContent() { return this.ownText + this.children.map(node => typeof node === 'string' ? node : node.textContent).join(''); }
  append(...nodes) { for (const node of nodes) { if (typeof node !== 'string') { node.remove(); node.parent = this; } this.children.push(node); } }
  remove() { if (this.parent) this.parent.children = this.parent.children.filter(node => node !== this); this.parent = null; }
  get childNodes() { return this.ownText ? [this.ownText, ...this.children] : this.children; }
  getAttribute(name) { return this.attributes?.[name] || null; }
  setAttribute(name, value) { this.attributes ||= {}; this.attributes[name] = value; }
  querySelectorAll(selector) { return selector === 'a.code' ? descendants(this).filter(node => node.tagName === 'a' && node.className === 'code') : []; }
  replaceChildren(...nodes) { this.ownText = ''; this.children = nodes; }
  addEventListener(name, fn) { this.events[name] = fn; }
  async fire(name, event = {}) { return this.events[name]({preventDefault() {}, target: this, ...event}); }
  closest() { return null; }
  cloneNode() { const clone = new Element(this.tagName); clone.ownText = this.ownText; clone.href = this.href; clone.className = this.className; for (const child of this.children) clone.append(typeof child === 'string' ? child : child.cloneNode(true)); return clone; }
}
function descendants(element) { return element.children.filter(c => typeof c !== 'string').flatMap(c => [c, ...descendants(c)]); }
const source = fs.readFileSync(`${__dirname}/../census/static/check.js`, 'utf8');
function setup({row = {}, rpc = async () => ({value: null}), walletAccounts = async () => [], provider, search, ids: more = [], extra = {},
  realRpc = false, rpcUrl = 'https://solana-rpc.publicnode.com'} = {}) {
  const ids = ['rpc', 'mint', 'mint-form', 'mint-result', 'verify-result', 'wallet', 'wallet-form', 'wallet-result', 'scan', ...more];
  const elements = Object.fromEntries(ids.map(id => [id, new Element()]));
  elements.rpc.value = rpcUrl;
  const connections = ['phantom', 'solflare'].map(kind => { const b = new Element('button'); b.dataset.connect = kind; return b; });
  const document = {documentElement: {dataset: {}}, getElementById: id => elements[id], createElement: tag => new Element(tag),
    createTextNode: text => text, querySelectorAll: () => connections};
  const copy = {mint: vectors.match_166.mint, anchor: 'MUSE', tier: 'lookalike', creator: vectors.match_166.oldest_tx_fee_payer,
    launched_via: 'unknown', creation_signature: 'creationSig', launch_time: '2026-11-29 12:00', ...row};
  const window = {CensusData: {loadCopies: async () => [copy]}, phantom: {solana: provider}, location: {search: search || ''}, ...extra,
    CensusSolana: realRpc ? {...real, walletAccounts} : {...real, rpcClient: () => rpc, walletAccounts}};
  vm.runInNewContext(source, {window, document, URLSearchParams});
  return {elements, copy, connections, window, document};
}
// The real live check (lookup.js with the pre-registered rules in mintcheck.js) on one GeckoTerminal answer.
function withLookup(window, document, attributes) {
  window.CensusMintCheck = {...M, readInfo: async () => ({status: 'listed', attributes})};
  window.CensusReceipt = {verify: async () => ({state: 'absent', reasons: [], anchor: {state: 'pending'}, row: null})};
  vm.runInNewContext(fs.readFileSync(`${__dirname}/../census/static/lookup.js`, 'utf8'),
    {window, document, fetch: async () => ({ok: true, json: async () => fixture.index}), performance: {now: () => 0}});
}
// A stand-in lookup.js whose answers the test releases one by one, in any order.
function fakeLookup({auto = null} = {}) {
  const pending = {}, calls = [];
  const node = (tag, text = '', className = '') => { const item = new Element(tag); item.textContent = text; item.className = className; return item; };
  const answer = (mint, tone) => ({mint, tone, live: {status: 'listed', result: {matches: []}}, feed: {row: null}});
  const L = {node,
    lookup: (mint, options) => { calls.push([mint, options]); return auto ? Promise.resolve(answer(mint, auto)) : new Promise(resolve => { pending[mint] = resolve; }); },
    summary: item => node('div', `summary ${item.mint}`), receipt: item => node('div', `receipt ${item.mint}`),
    verdict: item => ({tone: item.tone, text: item.mint, lens: `lens ${item.mint}`})};
  return {L, pending, calls, answer};
}
async function until(ready) { for (let i = 0; i < 200 && !ready(); i++) await new Promise(resolve => setImmediate(resolve)); assert.ok(ready()); }
test('mint lookup exposes the creation link and curve comparison survives archival null', async () => {
  const calls = [];
  const {elements: e, copy} = setup({rpc: async (method, params) => {
    calls.push({method, params}); return method === 'getAccountInfo' ? {value: vectors.match_166.getAccountInfo_result_value} : null;
  }});
  e.mint.value = copy.mint; await e['mint-form'].fire('submit');
  assert.ok(descendants(e['mint-result']).some(node => node.href === 'https://solscan.io/tx/creationSig'));
  const button = descendants(e['mint-result']).find(node => node.tagName === 'button');
  await button.fire('click');
  assert.match(e['verify-result'].textContent, /Match · current curve and snapshot/);
  assert.match(e['verify-result'].textContent, /public node does not keep transactions that old/);
  assert.equal(calls[0].method, 'getAccountInfo');
  assert.equal(calls[1].method, 'getTransaction');
  assert.equal(calls[1].params[1].maxSupportedTransactionVersion, 1);
  assert.equal(button.disabled, false);
});
test('a copy linked from its name page is looked up and read on Solana as the check page opens', async () => {
  const calls = [];
  const {elements: e, window} = setup({search: `?mint=${vectors.match_166.mint}`, rpc: async method => {
    calls.push(method); return method === 'getAccountInfo' ? {value: vectors.match_166.getAccountInfo_result_value} : null;
  }});
  await window.CensusCheckReady;
  assert.equal(e.mint.value, vectors.match_166.mint);
  assert.ok(descendants(e['mint-result']).some(node => node.href === 'https://solscan.io/tx/creationSig'));
  assert.match(e['verify-result'].textContent, /Match · current curve and snapshot/);
  assert.deepEqual(calls, ['getAccountInfo', 'getTransaction']);
});
test('a copy that is not a pump.fun mint is checked against its creation transaction fee payer', async () => {
  const creator = 'AB91u8YNjx1yPikuP9Fj5ReT1q1qqiat2SxH3mxvPwCD', mint = 'D7sTkwxFkUKe2xB2AHeguWEesTgLFxvEiVMCPHQGBoMk';
  for (const [payer, verdict] of [[creator, /Match · creation transaction fee payer and snapshot creator/],
    ['9nPHAGfH4DRaDutgAxnBDiYRicUiG8fGLSom2hNW4mzs', /Differs · creation transaction fee payer/]]) {
    const {elements: e, window} = setup({search: `?mint=${mint}`, row: {mint, creator},
      rpc: async method => method === 'getTransaction' ? {meta: {err: null}, transaction: {message: {accountKeys: [{pubkey: payer}]}}} : null});
    await window.CensusCheckReady;
    assert.match(e['verify-result'].textContent, verdict);
    assert.doesNotMatch(e['mint-result'].textContent, /not measured yet/);
  }
});
test('a plain check page visit reads nothing until a mint is submitted', async () => {
  const {window} = setup({rpc: async () => assert.fail('Unexpected read')});
  assert.equal(window.CensusCheckReady, undefined);
});
test('curve differences are explicit and a failed supplementary transaction does not hide them', async () => {
  const {elements: e, copy} = setup({row: {creator: 'DifferentSnapshotWallet'}, rpc: async method => {
    if (method === 'getTransaction') throw new Error('RPC rejected this read.');
    return {value: vectors.match_166.getAccountInfo_result_value};
  }});
  e.mint.value = copy.mint; await e['mint-form'].fire('submit');
  await descendants(e['mint-result']).find(node => node.tagName === 'button').fire('click');
  assert.match(e['verify-result'].textContent, /Differs/);
  assert.match(e['verify-result'].textContent, /Extra transaction read unavailable/);
});
test('unknown signatures remain unknown and absent mints are not treated as certified', async () => {
  const {elements: e, copy} = setup({row: {creation_signature: null}});
  e.mint.value = copy.mint; await e['mint-form'].fire('submit');
  assert.match(e['mint-result'].textContent, /Creation transaction · –/);
  e.mint.value = real.PUMP; await e['mint-form'].fire('submit');
  assert.match(e['mint-result'].textContent, /Absence from the index does not establish/);
  e.mint.value = 'bad'; await e['mint-form'].fire('submit');
  assert.match(e['mint-result'].textContent, /32 bytes/);
});
test('wallet connection calls only connect/publicKey and reads current balances without signatures', async () => {
  let connected = 0, scanned = '';
  const provider = new Proxy({connect: async () => { connected++; return {publicKey: {toString: () => real.PUMP}}; }}, {
    get(target, property) { if (property in target) return target[property]; throw new Error(`Unexpected wallet access: ${property}`); }
  });
  const {elements: e, connections} = setup({provider, walletAccounts: async owner => { scanned = owner; return []; }});
  await connections[0].fire('click');
  assert.equal(connected, 1); assert.equal(scanned, real.PUMP); assert.equal(e.wallet.value, real.PUMP);
  assert.match(e['wallet-result'].textContent, /current non-zero balances/);
  assert.equal(e.scan.disabled, false);
});
test('reclaim: a Blink link only on a public HTTPS origin, and the wallet is never asked to sign on this page', async () => {
  const {window} = setup();
  assert.equal(window.CensusReclaim.blinkHref({protocol: 'http:', origin: 'http://localhost:8000'}), null);
  assert.equal(window.CensusReclaim.blinkHref({protocol: 'https:', origin: 'https://copycat.example'}),
    `https://dial.to/?action=${encodeURIComponent('solana-action:https://copycat.example/api/actions/clean-copy')}`);
  const posts = [], output = new Element(), button = new Element('button');
  const fetch = async (url, options) => { posts.push([url, JSON.parse(options.body)]);
    return {ok: false, json: async () => ({message: 'No empty token accounts for copy mints from the 2026-12-12 census in this wallet. Nothing to sign.'})}; };
  const ctx = {window: {CensusSolana: real, location: {search: '', protocol: 'https:', origin: 'https://copycat.example'}}, document: {
    documentElement: {dataset: {}}, getElementById: () => new Element(), createElement: tag => new Element(tag), createTextNode: t => t,
    querySelectorAll: () => []}, URLSearchParams, fetch, AbortSignal, JSON};
  vm.runInNewContext(source, ctx);
  await ctx.window.CensusReclaim.reclaim(real.PUMP, output, button);
  assert.deepEqual(posts, [['api/actions/clean-copy', {account: real.PUMP}]]);
  assert.match(output.textContent, /Nothing to sign\./);
  assert.ok(!output.textContent.includes('dial.to'), 'no Blink link without a built transaction');
  assert.equal(button.disabled, false);
});
test('the dark editorial page has no theme switch; home search uses only the local derived index', async () => {
  const root = new Element(), search = new Element('input'), output = new Element();
  const docEvents = {}, store = new Map();
  const name = new Element('a'); name.textContent = '$MUSE'; name.dataset = {anchor: 'MUSE', name: 'Muse Protocol'};
  const emptyName = new Element('a'); emptyName.textContent = '$EMPTY'; emptyName.dataset = {anchor: 'EMPTY', name: 'Quiet Token'};
  const document = {documentElement: root, getElementById: id => id === 'search' ? search : output,
    createElement: tag => new Element(tag), addEventListener: (name, fn) => { docEvents[name] = fn; },
    querySelectorAll: selector => selector === '#names tbody a[data-anchor]' ? [name, emptyName] : []};
  vm.runInNewContext(fs.readFileSync(`${__dirname}/../census/static/site.js`, 'utf8'), {
    document, window: {},
    fetch: async url => { assert.equal(url, 'data/copies.json'); return {ok: true, json: async () => [{anchor: 'MUSE', mint: 'theMint', tier: 'lookalike'}]}; },
    localStorage: {getItem: key => store.get(key), setItem: (key, value) => store.set(key, value)}
  });
  assert.equal(docEvents.keydown, undefined); assert.equal(root.dataset.theme, undefined);
  search.value = 'mint'; await search.fire('input');
  assert.match(output.textContent, /MUSE · theMint/);
  assert.equal(descendants(output).find(node => node.tagName === 'a').href, 'names/muse.html#mint-theMint');
  search.value = 'Protocol'; await search.fire('input'); assert.match(output.textContent, /MUSE · theMint/);
  search.value = 'Quiet'; await search.fire('input'); assert.match(output.textContent, /matching names · no copies/);
  assert.match(output.textContent, /EMPTY/);
  search.value = 'absent'; await search.fire('input'); assert.match(output.textContent, /No match in this snapshot/);
});
test('Solflare publicKey fallback and rejected wallet connection need no signatures', async () => {
  let connections = 0;
  const {elements: e, connections: buttons, window} = setup();
  window.solflare = {connect: async () => { connections++; }, publicKey: {toString: () => real.PUMP}};
  await buttons[1].fire('click');
  assert.equal(connections, 1); assert.equal(e.wallet.value, real.PUMP);
  window.solflare = {connect: async () => { throw new Error('Rejected'); }};
  await buttons[1].fire('click');
  assert.match(e['wallet-result'].textContent, /unavailable or declined/);
});

function siteSetup({selectors = {}, elements = {}, fetch = async () => ({ok: true, json: async () => []}), window: win = {}, document: doc = {}, context = {}} = {}) {
  const root = new Element(), events = {}, window = {...win};
  const document = {documentElement: root, baseURI: 'https://census.test/names/muse.html',
    getElementById: id => elements[id] || null, createElement: tag => new Element(tag),
    addEventListener: (name, fn) => { events[name] = fn; },
    querySelectorAll: selector => selectors[selector] || [], querySelector: selector => selectors[selector] || null, ...doc};
  vm.runInNewContext(fs.readFileSync(`${__dirname}/../census/static/site.js`, 'utf8'), {
    document, window, fetch, URL, localStorage: {getItem() {}, setItem() {}}, ...context
  });
  return {window, root, document, events};
}
test('index fetch is lazy, shared across calls, and retries after a failed read', async () => {
  let calls = 0;
  const {window, root} = siteSetup({fetch: async url => {
    calls++; assert.equal(url, '../data/copies.json');
    return {ok: calls > 1, json: async () => [{mint: 'one'}]};
  }});
  root.dataset.prefix = '../';
  assert.equal(calls, 0);
  await assert.rejects(window.CensusData.loadCopies(), /Serve this site over HTTP/);
  const [a, b] = await Promise.all([window.CensusData.loadCopies(), window.CensusData.loadCopies()]);
  assert.equal(calls, 2); assert.equal(a, b); assert.equal(a[0].mint, 'one');
});
test('the check page reads one index file, which carries the feed facts', async () => {
  const calls = [];
  const {window} = siteSetup({fetch: async url => { calls.push(url);
    return {ok: true, json: async () => [{mint: 'kept', tier: 'lookalike', first_seen_at: '2026-12-05T00:40:01Z', lists_coin_links: ['x']}]}; }});
  const rows = await window.CensusData.loadCopies();
  assert.deepEqual(calls, ['data/copies.json']);
  assert.deepEqual(rows[0].lists_coin_links, ['x']);
});
test('home table sorts numbers with separators and keeps unmeasured values last', async () => {
  const buttons = [0, 1, 5].map(column => {
    const button = new Element('button'), th = new Element('th');
    button.dataset.sort = String(column); th.setAttribute('aria-sort', column === 1 ? 'descending' : 'none');
    button.closest = () => th; return button;
  });
  const body = new Element('tbody'); Object.defineProperty(body, 'rows', {get: () => body.children});
  for (const [name, count, dollars] of [['B', '1,200', '$1,000.00'], ['A', '20', '–'], ['C', '–', '$20.00']]) {
    const row = new Element('tr'); row.cells = [name, count, '', '', '', dollars].map(text => new Element());
    [name, count, '', '', '', dollars].forEach((value, i) => { row.cells[i].textContent = value; }); body.append(row);
  }
  siteSetup({selectors: {'#names [data-sort]': buttons, '#names th[aria-sort]': buttons.map(b => b.closest()), '#names tbody': body}});
  await buttons[1].fire('click'); assert.deepEqual(body.rows.map(row => row.cells[1].textContent), ['20', '1,200', '–']);
  await buttons[1].fire('click'); assert.deepEqual(body.rows.map(row => row.cells[1].textContent), ['1,200', '20', '–']);
  await buttons[2].fire('click'); assert.deepEqual(body.rows.map(row => row.cells[5].textContent), ['$1,000.00', '$20.00', '–']);
  await buttons[0].fire('click'); assert.deepEqual(body.rows.map(row => row.cells[0].textContent), ['A', 'B', 'C']);
});
test('home drawer opens immediately and loads only its anchor rows on demand', async () => {
  let reads = 0;
  const row = new Element('tr'), dialog = new Element('dialog'), title = new Element('h2'), evidence = new Element();
  const link = new Element('a'); link.href = 'names/muse.html';
  row.dataset = {drawer: 'name-detail', anchor: 'MUSE'}; row.querySelector = () => link;
  dialog.querySelector = selector => selector === 'h2' ? title : evidence;
  dialog.showModal = () => { dialog.open = true; };
  siteSetup({elements: {'name-detail': dialog}, selectors: {'[data-drawer]': [row]}, fetch: async () => {
    reads++; assert.equal(dialog.open, true);
    return {ok: true, json: async () => [{mint: 'MintOne', anchor: 'MUSE', tier: 'lookalike', launch_time: '2026-12-01 15:04', creator: 'unknown'},
      {mint: 'OtherMint', anchor: 'LUMA', tier: 'lookalike'}]};
  }});
  assert.equal(reads, 0); await row.fire('click');
  assert.equal(reads, 1); assert.equal(title.textContent, '$MUSE');
  assert.match(evidence.textContent, /MintOne/); assert.doesNotMatch(evidence.textContent, /OtherMint|unknown/);
  assert.match(evidence.textContent, /2026-12-01 15:04/);
  await row.fire('keydown', {key: 'Enter'}); assert.equal(reads, 1);
});
test('one name-page drawer retains full identifiers, source rule and creation link without fetching', async () => {
  const row = new Element('tr'), dialog = new Element('dialog'), evidence = new Element();
  const headers = ['Mint', 'Tier', 'Creator'].map(title => { const th = new Element('th'); th.textContent = title; return th; });
  row.dataset = {drawer: 'copy-detail', mint: 'FullMint', tier: 'lookalike', method: 'bonding_curve', coverage: 'complete', signature: 'creationSig'};
  row.cells = headers.map(() => new Element('td'));
  const mint = new Element('a'); mint.className = 'code'; mint.href = 'https://solscan.io/token/FullMint'; mint.textContent = 'Full…Mint'; row.cells[0].append(mint);
  row.cells[1].textContent = 'Lookalike';
  const creator = new Element('a'); creator.className = 'code'; creator.href = '../creators.html#FullWallet'; creator.textContent = 'Full…Wallet'; row.cells[2].append(creator);
  row.closest = selector => selector === 'table' ? {querySelectorAll: () => headers} : null;
  dialog.querySelector = () => evidence; dialog.showModal = () => { dialog.open = true; };
  siteSetup({elements: {'copy-detail': dialog}, selectors: {'[data-drawer]': [row]}, fetch: async () => assert.fail('Unexpected fetch')});
  await row.fire('click');
  assert.equal(dialog.open, true); assert.match(evidence.textContent, /FullMint/); assert.match(evidence.textContent, /FullWallet/);
  assert.match(evidence.textContent, /token name = anchor name or ticker/); assert.match(evidence.textContent, /bonding curve/);
  assert.ok(descendants(evidence).some(node => node.href === 'https://solscan.io/tx/creationSig'));
  const check = descendants(evidence).find(node => node.tagName === 'a' && node.textContent === 'Verify on Solana');
  assert.equal(check.href, '../check.html?mint=FullMint');
});

test('a name page opened at #mint-<address> shows that copy\'s evidence at once', async () => {
  const row = new Element('tr'), dialog = new Element('dialog'), evidence = new Element(), other = new Element('tr');
  const headers = [new Element('th')]; headers[0].textContent = 'Mint';
  for (const [r, id] of [[row, 'mint-Wanted'], [other, 'mint-Other']]) {
    r.id = id; r.dataset = {drawer: 'copy-detail', mint: id.slice(5), tier: 'lookalike'}; r.cells = [new Element('td')];
    r.closest = selector => selector === 'table' ? {querySelectorAll: () => headers} : null;
  }
  let opened = 0; dialog.querySelector = () => evidence; dialog.showModal = () => { opened++; };
  const root = new Element(), document = {documentElement: root, baseURI: 'https://census.test/names/xlm.html',
    getElementById: id => id === 'copy-detail' ? dialog : null, createElement: tag => new Element(tag), addEventListener() {},
    querySelectorAll: selector => selector === '[data-drawer]' ? [row, other] : [], querySelector: () => null};
  vm.runInNewContext(fs.readFileSync(`${__dirname}/../census/static/site.js`, 'utf8'), {
    document, window: {location: {hash: '#mint-Wanted'}}, fetch: async () => assert.fail('Unexpected fetch'), URL,
    localStorage: {getItem() {}, setItem() {}}});
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(opened, 1); assert.match(evidence.textContent, /Verify on Solana/);
  assert.equal(descendants(evidence).find(node => node.tagName === 'a' && node.textContent === 'Verify on Solana').href, '../check.html?mint=Wanted');
});
test('deferred index reads keep submitted mint results and wallet addresses separate', async () => {
  let release, scanned;
  const pending = new Promise(resolve => { release = resolve; });
  const {elements: e, copy, window} = setup({walletAccounts: async owner => { scanned = owner; return []; }});
  window.CensusData.loadCopies = () => pending;
  e.mint.value = copy.mint; const oldLookup = e['mint-form'].fire('submit');
  e.mint.value = real.PUMP; const newLookup = e['mint-form'].fire('submit');
  e.wallet.value = vectors.match_166.oldest_tx_fee_payer; const walletRead = e['wallet-form'].fire('submit');
  e.wallet.value = real.PUMP;
  release([copy, {...copy, mint: real.PUMP, anchor: 'LUMA'}]);
  await Promise.all([oldLookup, newLookup, walletRead]);
  assert.match(e['mint-result'].textContent, /LUMA/); assert.doesNotMatch(e['mint-result'].textContent, /MUSE/);
  assert.equal(scanned, vectors.match_166.oldest_tx_fee_payer);
});

test('wallet UI intersects balances with the index and counts distinct copy mints', async () => {
  const {elements: e, copy, window} = setup({walletAccounts: async () => [
    {mint: vectors.match_166.mint, amount: '1', decimals: 6, program: real.TOKEN_PROGRAMS[0]},
    {mint: vectors.match_166.mint, amount: '2', decimals: 6, program: real.TOKEN_PROGRAMS[0]},
    {mint: real.PUMP, amount: '3', decimals: 6, program: real.TOKEN_PROGRAMS[1]}
  ]});
  window.CensusData.loadCopies = async () => [copy, {...copy, mint: vectors.match_206.mint, anchor: 'UNHELD'}];
  e.wallet.value = real.PUMP; await e['wallet-form'].fire('submit');
  assert.match(e['wallet-result'].textContent, /1 copy mints held/);
  assert.match(e['wallet-result'].textContent, /MUSE · lookalike/);
  assert.doesNotMatch(e['wallet-result'].textContent, /UNHELD/);
  assert.match(e['wallet-result'].textContent, /2026-11-29 12:00/);
  assert.ok(descendants(e['wallet-result']).some(node => node.href === `creators.html#${copy.creator}`));
});
test('wallet share card counts copy mints once, lists names and the no-trade count, and escapes text', () => {
  const {window} = setup();
  const held = [{mint: 'A', anchor: 'XLM', traded_24h: false}, {mint: 'A', anchor: 'XLM', traded_24h: false},
    {mint: 'B', anchor: 'XMR', traded_24h: true}, {mint: 'C', anchor: '<b>', traded_24h: null}];
  const sum = window.CensusShare.walletSummary(held);
  assert.deepEqual({...sum, names: [...sum.names]}, {copies: 3, names: ['<b>', 'XLM', 'XMR'], quiet: 1, known: 2});
  const svg = window.CensusShare.shareSvg({wallet: 'BZWLabcdefghywwS', held, asOf: '3 Dec 2026, 00:40 UTC'});
  assert.match(svg, />3</);
  assert.match(svg, /copies of 3 names in wallet BZWL…ywwS/);
  assert.match(svg, /&lt;b&gt; · XLM · XMR/);
  assert.match(svg, /1 of 2 had no trade in the 24 h before the snapshot/);
  assert.match(svg, /Data provided by CoinGecko/);
  assert.match(svg, /On-chain data provided by GeckoTerminal/);
  assert.deepEqual([...new Set([...svg.matchAll(/font-size="(\d+)"/g)].map(m => m[1]))].sort(), ['120', '24', '30', '44']);
  const many = Array.from({length: 12}, (_, i) => ({mint: `M${i}`, anchor: `NAME${i}`, traded_24h: null}));
  const long = window.CensusShare.shareSvg({wallet: 'W', held: many, asOf: ''});
  assert.match(long, / \+\d+</);
  assert.doesNotMatch(long, /had no trade/);
});
test('a wallet holding copies gets a share button and the no-trade count in its status line', async () => {
  const {elements: e, copy, window} = setup({walletAccounts: async () => [{mint: vectors.match_166.mint}]});
  window.CensusData.loadCopies = async () => [{...copy, traded_24h: false}];
  e.wallet.value = 'Owner1111'; await e['wallet-form'].fire('submit');
  assert.match(e['wallet-result'].textContent, /1 copy mints held · 1 with no trade in the 24 h before the snapshot/);
  assert.match(e['wallet-result'].textContent, /Traded in the 24 h before the snapshot · no/);
  assert.ok(descendants(e['wallet-result']).some(node => node.tagName === 'button' && node.textContent === 'Share card · PNG'));
});

test('check page: only the tracked coin’s own listed address reads as the real coin, in the verdict and in the lens', async () => {
  // Fixture mints: 4444… HYPE listed by CoinGecko as hype-other; 5555… linked to the hyperliquid coin with no listed
  // address; 9999… trending HYPE, unlisted; 8888… "Aave (Wormhole)"; 7777… AAVE's own listed address.
  const cases = {
    'CoinGecko lists it (GeckoTerminal coin id)': ['clean', 'Listed by CoinGecko as hype-other, not $HYPE', 'Another listed coin'],
    "the name's own CoinGecko coin (listed first)": ['set_aside', 'Linked to hyperliquid; CoinGecko does not list this address for $HYPE', 'Linked to $HYPE’s CoinGecko coin'],
    'trending token (unlisted)': ['set_aside', 'Trended as $HYPE; CoinGecko does not list this address', 'Trending $HYPE, not listed'],
    'bridge name': ['set_aside', 'Bridged or wrapped name; CoinGecko does not list this address for $AAVE', 'Bridged or wrapped $AAVE'],
    'official mint for the name': ['clean', 'Listed by CoinGecko as the coin’s own token', 'The real $AAVE'],
  };
  for (const [title, [state, note, heading]] of Object.entries(cases)) {
    const item = fixture.cases.find(row => row.title === title), lensLog = [];
    const {elements: e, window, document} = setup({row: {mint: item.mint, anchor: item.expected[0].anchor}, ids: ['live-result', 'receipt-result'],
      extra: {CensusLens: {set: (...args) => lensLog.push(args)}}});
    withLookup(window, document, item.attributes);
    e.mint.value = item.mint; await e['mint-form'].fire('submit');
    assert.deepEqual(lensLog.at(-1), [state, note], title);
    const text = e['live-result'].textContent, own = title === 'official mint for the name';
    assert.ok(text.startsWith(heading), `${title}: ${text}`);
    assert.equal(/The real \$/.test(text), own, title);
    assert.equal(/Lists this address/.test(text), own, title);
  }
});

test('an older, slower mint lookup never overwrites a newer one: verdict, receipt, lens and creator check', async () => {
  let release, asked;
  const reading = new Promise(resolve => { asked = resolve; }), rpcCalls = [], lensLog = [];
  const {L, pending, answer} = fakeLookup();
  // check.html?mint=<copy> starts a lookup and the automatic creator check, which waits on Solana.
  const {elements: e, copy, window} = setup({search: `?mint=${vectors.match_166.mint}`, ids: ['live-result', 'receipt-result'],
    extra: {CensusLookup: L, CensusLens: {set: (...args) => lensLog.push(args)}},
    rpc: method => { rpcCalls.push(method); asked(); return new Promise(resolve => { release = resolve; }); }});
  await reading;
  e.mint.value = real.PUMP; const newer = e['mint-form'].fire('submit');
  await until(() => pending[real.PUMP]);
  pending[real.PUMP](answer(real.PUMP, 'official'));
  await newer;
  // The first lookup resolves last.
  release({value: vectors.match_166.getAccountInfo_result_value});
  pending[copy.mint](answer(copy.mint, 'aside'));
  await window.CensusCheckReady;
  assert.equal(e['live-result'].textContent, `summary ${real.PUMP}`);
  assert.equal(e['receipt-result'].textContent, `receipt ${real.PUMP}`);
  assert.deepEqual(lensLog.at(-1), ['clean', `lens ${real.PUMP}`]);
  assert.ok(!lensLog.some(([, text]) => text === `lens ${copy.mint}`));
  assert.deepEqual(rpcCalls, ['getAccountInfo']);
  assert.doesNotMatch(e['verify-result'].textContent, /curve/);
  assert.doesNotMatch(e['mint-result'].textContent, /MUSE/);
});

test('a blank RPC field reads the default node; an invalid one is said beside the field and the check still finishes', async () => {
  const blank = fakeLookup({auto: 'listed'});
  const one = setup({realRpc: true, rpcUrl: '   ', ids: ['rpc-status', 'live-result', 'receipt-result'], extra: {CensusLookup: blank.L}});
  one.elements.mint.value = real.PUMP; await one.elements['mint-form'].fire('submit');
  assert.equal(typeof blank.calls[0][1].rpc, 'function');
  assert.equal(one.elements['rpc-status'].textContent, '');
  assert.equal(one.elements['live-result'].textContent, `summary ${real.PUMP}`);
  assert.equal(real.rpcClient('  ').constructor.name, 'AsyncFunction');
  // An invalid custom URL on a copy opened from its name page: the registry read and receipt check finish without Solana.
  const bad = fakeLookup({auto: 'aside'}), lensLog = [];
  const two = setup({realRpc: true, rpcUrl: 'not a url', search: `?mint=${vectors.match_166.mint}`, ids: ['rpc-status', 'live-result', 'receipt-result'],
    extra: {CensusLookup: bad.L, CensusLens: {set: (...args) => lensLog.push(args)}}});
  await two.window.CensusCheckReady;
  assert.match(two.elements['rpc-status'].textContent, /^That RPC URL is not a valid URL\. .*leave the field blank for the default node\.$/);
  assert.equal(bad.calls[0][1].rpc, null);
  assert.equal(two.elements['live-result'].textContent, `summary ${vectors.match_166.mint}`);
  assert.equal(two.elements['receipt-result'].textContent, `receipt ${vectors.match_166.mint}`);
  assert.match(two.elements['verify-result'].textContent, /Solana RPC unavailable: the RPC URL under Advanced is not valid/);
  assert.deepEqual(lensLog.at(-1), ['set_aside', `lens ${vectors.match_166.mint}`]);
  assert.throws(() => real.rpcClient('ftp://example.test'), /HTTP or HTTPS/);
});

function copySetup({clipboard, execCommand}) {
  const label = new Element('span'), code = new Element('code'), placed = [];
  label.textContent = 'Copy';
  const button = new Element('button');
  button.dataset.copy = 'python3 -m census.recheck';
  const bar = {after: node => placed.push(node), querySelector: selector => (selector === '.cmd' ? code : null)};
  button.querySelector = selector => (selector === 'span' ? label : null);
  button.closest = selector => (selector === '.cmd-bar' ? bar : null);
  let selected = null;
  const textarea = () => Object.assign(new Element('textarea'), {style: {}, select() {}});
  siteSetup({selectors: {'[data-copy]': [button]},
    window: {setTimeout: () => 1, clearTimeout() {}, getSelection: () => ({removeAllRanges() {}, addRange(range) { selected = range.node; }})},
    document: {body: new Element('body'), execCommand, createRange: () => ({selectNodeContents(node) { this.node = node; }}),
      createElement: tag => (tag === 'textarea' ? textarea() : new Element(tag))},
    context: {navigator: {clipboard}}});
  return {button, label, code, placed, selected: () => selected};
}

test('Copy says so when the clipboard is denied, and selects the command for a manual copy', async () => {
  const denied = copySetup({clipboard: {writeText: async () => { throw new Error('denied'); }}, execCommand: () => false});
  await denied.button.fire('click');
  const status = denied.placed[0];
  assert.equal(status.textContent, "Couldn't copy — select the command to copy it manually.");
  assert.equal(status.getAttribute('role'), 'status'); assert.equal(status.getAttribute('aria-live'), 'polite');
  assert.equal(denied.button.dataset.copyFailed, 'true'); assert.equal(denied.label.textContent, 'Copy');
  assert.equal(denied.selected(), denied.code);
  const fine = copySetup({clipboard: {writeText: async () => {}}, execCommand: () => assert.fail('fallback not needed')});
  await fine.button.fire('click');
  assert.equal(fine.label.textContent, 'Copied'); assert.equal(fine.placed[0].textContent, '');
  assert.equal(fine.button.dataset.copyFailed, undefined);
});

function chainSetup(receipt) {
  const status = new Element('span'), note = new Element('p');
  const blocks = [{dataset: {sha: 'a'.repeat(64), prev: ''}},
    {dataset: {sha: 'b'.repeat(64), prev: 'a'.repeat(64)}, querySelector: selector => (selector === 'a[href]' ? {href: 'https://solscan.io/tx/S2'} : null)}];
  const reverify = new Element('button'), tamper = new Element('button');
  const parts = {'[data-status]': status, '[data-note]': note, '[data-today]': blocks[1], '[data-reverify]': reverify, '[data-tamper]': tamper};
  const box = {dataset: {mint: 'MINT', symbol: 'HYPE'}, querySelector: selector => parts[selector] || null,
    querySelectorAll: selector => (selector === '.block' ? blocks : selector === 'button' ? [tamper, reverify] : [])};
  siteSetup({selectors: {'[data-chain]': [box]},
    window: {matchMedia: () => ({matches: true}), ...(receipt ? {CensusReceipt: {verify: receipt}} : {})}});
  return {box, status, note, reverify};
}

test('home proof: memo links, receipt validity and Solana are reported apart; an unread receipt is never "intact"', async () => {
  const valid = {state: 'valid', reasons: [], shard: '7', full_sha256: 'b'.repeat(64), anchor: {state: 'pending'}};
  const states = [
    [async () => { throw new Error('offline'); }, 'warn', /^Receipt unavailable · not verified$/, /could not be read/],
    [async () => ({state: 'unavailable', reasons: ['feed/v1/latest.json HTTP 503']}), 'warn', /^Receipt unavailable · not verified$/,
      /\(feed\/v1\/latest\.json HTTP 503\)\. Memo links intact · 2 re-checked from this page; the receipt is not\./],
    [async () => ({state: 'absent', reasons: []}), 'warn', /^Receipt read · \$HYPE not in this feed$/, /cannot be checked/],
    // The positive path says literally what ran here (shard and receipt hashes, the feed hash latest.json names against
    // the printed memo) and what did not (full.json bytes, Solana), and links the memo for the on-chain check.
    [async () => valid, 'ok', /^Receipt valid · matches the memo printed here$/,
      /^In this browser, shard 7 hashes to its entry in the day’s receipt and holds the \$HYPE row, receipt\.json hashes to the root latest\.json names, and the full feed’s SHA-256 that latest\.json names equals today’s memo as printed on this page; the 2 printed memos each name the day before\. Not done here: hashing full\.json or reading Solana\. No memo carries this receipt’s root yet; the memos commit the full feed’s SHA-256\. Confirm it on chain: today’s memo on Solscan, or run python3 -m census\.commit verify\.$/],
    [async () => ({...valid, anchor: {state: 'recorded'}}), 'ok', /^Receipt valid/, /A memo record also carries this receipt’s root\./],
    [async () => ({...valid, full_sha256: 'c'.repeat(64)}), 'broken', /not the one in the memo/,
      /^Today’s memo, as printed on this page, names bbbb…bbbb; latest\.json names cccc…cccc for the feed served here\.$/],
    [null, 'warn', /^Memo links intact · 2 re-checked from this page · receipt not checked$/, /Solana is not read here/],
  ];
  for (const [receipt, state, statusText, noteText] of states) {
    const {box, status, note, reverify} = chainSetup(receipt);
    await reverify.fire('click');
    assert.equal(box.dataset.state, state, status.textContent);
    assert.match(status.textContent, statusText); assert.match(note.textContent, noteText);
    assert.doesNotMatch(status.textContent, /Chain intact/);
    // Never a claim that this browser hashed the full feed or read Solana.
    assert.doesNotMatch(status.textContent + note.textContent, /Anchored|verified on Solana|full\.json hashes|feed hashes to|memo links intact · \d+ memos/i);
    const memoLink = descendants(note).find(node => node.tagName === 'a');
    if (state === 'ok') { assert.equal(memoLink.href, 'https://solscan.io/tx/S2'); assert.equal(memoLink.rel, 'noopener noreferrer'); }
    else assert.equal(memoLink, undefined);
  }
});

// The real visuals.js lens on a stub canvas (never drawn: no animation frame runs), set to one state.
function lensUi(state, note) {
  const ids = Object.fromEntries(['lens', 'verdict', 'lens-state', 'lens-note', 'verdict-state'].map(id => [id, new Element(id === 'lens' ? 'canvas' : 'div')]));
  const ctx = new Proxy({}, {get: () => () => ({addColorStop() {}})});
  ids.lens.getContext = () => ctx; ids.lens.getBoundingClientRect = () => ({width: 300, height: 300});
  const document = {documentElement: {}, getElementById: id => ids[id] || null, addEventListener() {}, querySelectorAll: () => [], hidden: false};
  const window = {matchMedia: () => ({matches: true}), addEventListener() {}, location: {hash: ''}, devicePixelRatio: 1, CensusLensState: {state, note}};
  vm.runInNewContext(fs.readFileSync(`${__dirname}/../census/static/visuals.js`, 'utf8'),
    {window, document, getComputedStyle: () => ({getPropertyValue: () => '#888888'}), requestAnimationFrame: () => 1});
  return ids;
}

test('a near match (Hype.ai) is labelled Near match in the verdict card, the lens chip and its accessible name, never Ticker share', async () => {
  const item = fixture.cases.find(row => row.title === 'near match is not a copy'), lensLog = [];
  assert.equal(item.attributes.name, 'Hype.ai');
  const {elements: e, window, document} = setup({ids: ['live-result', 'receipt-result'], extra: {CensusLens: {set: (...args) => lensLog.push(args)}}});
  withLookup(window, document, item.attributes);
  e.mint.value = item.mint; await e['mint-form'].fire('submit');
  assert.deepEqual(lensLog.at(-1), ['near', 'Close to $HYPE, not the same ticker']);
  const card = e['live-result'].textContent;
  assert.ok(card.startsWith('Near match to $HYPE'), card); assert.doesNotMatch(card, /ticker share/i);
  const ui = lensUi(...lensLog.at(-1));
  assert.equal(ui['lens-state'].textContent, 'Near match'); assert.equal(ui['verdict-state'].textContent, 'Near match');
  assert.equal(ui.verdict.dataset.state, 'near'); assert.equal(ui['lens-note'].textContent, 'Close to $HYPE, not the same ticker');
  assert.equal(ui.lens.getAttribute('aria-label'), 'Signal lens, near match: Close to $HYPE, not the same ticker');
  for (const text of [ui['lens-state'].textContent, ui['verdict-state'].textContent, ui.lens.getAttribute('aria-label')]) assert.doesNotMatch(text, /ticker share/i);
  // A real ticker share keeps its own label.
  assert.equal(lensUi('ticker_share', 'Same ticker as $HYPE, another name')['lens-state'].textContent, 'Ticker share');
});

test('a failed data/copies.json read leaves the live classification and the per-mint receipt read running', async () => {
  // The real site.js index loader, with the index download failing.
  const index = siteSetup({fetch: async url => { assert.equal(url, 'data/copies.json'); throw new Error('offline'); }}).window.CensusData;
  await assert.rejects(index.loadCopies(), /Index unavailable/);
  const item = fixture.cases.find(row => row.title === 'lookalike with site and X'), lensLog = [], receipts = [];
  const {elements: e, window, document} = setup({ids: ['live-result', 'receipt-result'],
    extra: {CensusData: index, CensusLens: {set: (...args) => lensLog.push(args)}}});
  window.CensusMintCheck = {...M, readInfo: async mint => ({status: 'listed', attributes: {...item.attributes, address: mint}})};
  window.CensusReceipt = {verify: async (mint, options) => { receipts.push([mint, options.base]); return {state: 'absent', reasons: [], anchor: {state: 'pending'}, row: null}; }};
  vm.runInNewContext(fs.readFileSync(`${__dirname}/../census/static/lookup.js`, 'utf8'),
    {window, document, fetch: async () => ({ok: true, json: async () => fixture.index}), performance: {now: () => 0}});
  // A real 32-byte mint, so the address check passes; GeckoTerminal answers with the fixture's lookalike.
  const mint = vectors.match_166.mint;
  e.mint.value = mint; await e['mint-form'].fire('submit');
  assert.deepEqual(receipts, [[mint, 'data/feed/v1/']]);
  assert.deepEqual(lensLog.at(-1), ['lookalike', 'Matches $XLM at an address CoinGecko does not list']);
  assert.ok(e['live-result'].textContent.startsWith('Lookalike of $XLM'), e['live-result'].textContent);
  assert.match(e['receipt-result'].textContent, /Feed receipt & tamper test/); assert.match(e['receipt-result'].textContent, /Not in the feed/);
  assert.match(e['mint-result'].textContent, /Snapshot index details are unavailable; the live read and the feed receipt still run\./);
  assert.doesNotMatch(e['mint-result'].textContent, /Not in this snapshot’s index/);
  assert.ok(!lensLog.some(([state, note]) => state === 'idle' && note === 'Index unavailable'));
});

test('check page: an altered receipt with no live answer never sets a tier on the lens or the verdict', async () => {
  const lensLog = [];
  const {elements: e, window, document, copy} = setup({ids: ['live-result', 'receipt-result'], extra: {CensusLens: {set: (...args) => lensLog.push(args)}}});
  window.CensusMintCheck = {...M, readInfo: async () => ({status: 'error'})};
  window.CensusReceipt = {verify: async () => ({state: 'altered', reasons: ['tier on this page differs from the receipt row'], anchor: {state: 'pending'},
    row: {anchor: 'MUSE', tier: 'lookalike', creator: copy.creator}})};
  vm.runInNewContext(fs.readFileSync(`${__dirname}/../census/static/lookup.js`, 'utf8'),
    {window, document, fetch: async () => ({ok: true, json: async () => fixture.index}), performance: {now: () => 0}});
  e.mint.value = copy.mint; await e['mint-form'].fire('submit');
  assert.deepEqual(lensLog.at(-1), ['idle', 'No live answer; try again in a minute']);
  const card = e['live-result'].textContent;
  assert.ok(card.startsWith('No live answer yet'), card);
  assert.doesNotMatch(card, /Lookalike|Ticker share|In the feed as|not in the feed/i);
  assert.match(card, /Row altered/); assert.match(card, /feed row is disputed and not used/);
});

test('example rows bypass the full index, other addresses still read it', async () => {
  const {elements: e, window, copy} = setup();
  let downloads = 0;
  window.CensusData.loadCopies = async () => { downloads++; return []; };
  e['mint-form'].dataset.samples = JSON.stringify({[copy.mint]: [copy], [real.PUMP]: []});
  e.mint.value = copy.mint;
  await e['mint-form'].fire('submit');
  assert.match(e['mint-result'].textContent, /MUSE/);
  e.mint.value = real.PUMP;
  await e['mint-form'].fire('submit');
  assert.match(e['mint-result'].textContent, /Not in this snapshot/);
  assert.equal(downloads, 0);
  e.mint.value = vectors.match_206.mint;
  await e['mint-form'].fire('submit');
  assert.equal(downloads, 1);
});

test('a verified historical link is labelled as a snapshot while the live read is down', () => {
  const {window, document, copy} = setup();
  withLookup(window, document, {});
  const feed = {state: 'valid', snapshot_date: '2026-12-12', row: {...copy, lists_coin_links: ['website']}};
  const answer = {mint: copy.mint, live: {result: null, status: 'busy'}, feed};
  const read = () => window.CensusLookup.summary(answer).textContent;
  assert.match(read(), /2026-12-12/);
  assert.match(read(), /website/);
  assert.match(read(), /live read unavailable/i);
  feed.state = 'altered';
  assert.doesNotMatch(read(), /website|2026-12-12/);
});
