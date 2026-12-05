/* Offline interaction checks. This small DOM stub does not measure browser layout. */
'use strict';
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const real = require('../census/static/solana.js');
const vectors = JSON.parse(fs.readFileSync(`${__dirname}/data/pump_curve_samples.json`));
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
function setup({row = {}, rpc = async () => ({value: null}), walletAccounts = async () => [], provider, search} = {}) {
  const ids = ['rpc', 'mint', 'mint-form', 'mint-result', 'verify-result', 'wallet', 'wallet-form', 'wallet-result', 'scan'];
  const elements = Object.fromEntries(ids.map(id => [id, new Element()]));
  elements.rpc.value = 'https://solana-rpc.publicnode.com';
  const connections = ['phantom', 'solflare'].map(kind => { const b = new Element('button'); b.dataset.connect = kind; return b; });
  const document = {getElementById: id => elements[id], createElement: tag => new Element(tag), querySelectorAll: () => connections};
  const copy = {mint: vectors.match_166.mint, anchor: 'MUSE', tier: 'lookalike', creator: vectors.match_166.oldest_tx_fee_payer,
    launched_via: 'unknown', creation_signature: 'creationSig', launch_time: '2026-11-29 12:00', ...row};
  const window = {CensusData: {loadCopies: async () => [copy]}, CensusSolana: {...real, rpcClient: () => rpc, walletAccounts}, phantom: {solana: provider},
    location: {search: search || ''}};
  vm.runInNewContext(source, {window, document, URLSearchParams});
  return {elements, copy, connections, window};
}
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
test('theme key ignores text entry; home search uses only the local derived index', async () => {
  const root = new Element(), search = new Element('input'), output = new Element();
  const theme = new Element('button'), docEvents = {}, store = new Map();
  const name = new Element('a'); name.textContent = '$MUSE'; name.dataset = {anchor: 'MUSE', name: 'Muse Protocol'};
  const emptyName = new Element('a'); emptyName.textContent = '$EMPTY'; emptyName.dataset = {anchor: 'EMPTY', name: 'Quiet Token'};
  const document = {documentElement: root, getElementById: id => id === 'search' ? search : output,
    createElement: tag => new Element(tag), addEventListener: (name, fn) => { docEvents[name] = fn; },
    querySelectorAll: selector => selector === '[data-theme-toggle]' ? [theme] : selector === '.strip-name' ? [name, emptyName] : []};
  vm.runInNewContext(fs.readFileSync(`${__dirname}/../census/static/site.js`, 'utf8'), {
    document, window: {},
    fetch: async url => { assert.equal(url, 'data/copies.json'); return {ok: true, json: async () => [{anchor: 'MUSE', mint: 'theMint', tier: 'lookalike'}]}; },
    localStorage: {getItem: key => store.get(key), setItem: (key, value) => store.set(key, value)}
  });
  docEvents.keydown({key: 't', target: {closest: () => true}}); assert.equal(root.dataset.theme, undefined);
  docEvents.keydown({key: 't', target: {closest: () => false}}); assert.equal(root.dataset.theme, 'light');
  await theme.fire('click'); assert.equal(root.dataset.theme, 'dark');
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

function siteSetup({selectors = {}, elements = {}, fetch = async () => ({ok: true, json: async () => []})} = {}) {
  const root = new Element(), events = {}, window = {};
  const document = {documentElement: root, baseURI: 'https://census.test/names/muse.html',
    getElementById: id => elements[id] || null, createElement: tag => new Element(tag),
    addEventListener: (name, fn) => { events[name] = fn; },
    querySelectorAll: selector => selectors[selector] || [], querySelector: selector => selectors[selector] || null};
  vm.runInNewContext(fs.readFileSync(`${__dirname}/../census/static/site.js`, 'utf8'), {
    document, window, fetch, URL, localStorage: {getItem() {}, setItem() {}}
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
  assert.match(svg, /Data powered by CoinGecko/);
  assert.match(svg, /On-chain data powered by GeckoTerminal/);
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
