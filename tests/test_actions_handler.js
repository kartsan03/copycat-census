'use strict';
const {test} = require('node:test');
const assert = require('node:assert/strict');
const Module = require('node:module');
const original = Module._load;
const mint = 'BQyriWk1HkngYZxY3ybW1gMMTru45Lb5pSkSJ3R9pump';
const other = '11111111111111111111111111111111';
let handler;
try {
  Module._load = function(path, ...args) {
    if (path === '../_feed_index.json') return {snapshot_date: '2026-12-05', mints: {
      [mint]: ['XLM', 'lookalike', ['website', 'x'], '2026-01-01T00:00:00Z', '2026-12-01T00:00:00Z', mint, 'stellar', 'Stellar'],
      [other]: ['XLM', 'ticker_share', null, null, null, null, 'stellar', 'Stellar']
    }};
    return original.call(this, path, ...args);
  };
  handler = require('../census/static/api/actions/is-copy.js');
} finally { Module._load = original; }
function noTransaction(value) {
  if (value && typeof value === 'object') for (const [key, child] of Object.entries(value)) {
    assert.notEqual(key, 'transaction'); noTransaction(child);
  }
}
async function call(method, value) {
  const res = {headers: {}, setHeader(name, value) { this.headers[name] = value; }, end(body) { this.body = JSON.parse(body); }};
  await handler({method, headers: {host: 'preview.example'}, url: '/api/actions/is-copy' + (value === undefined ? '' : `?mint=${value}`), body: {account: mint}}, res);
  noTransaction(res.body);
  assert.equal(res.headers['Access-Control-Allow-Origin'], '*');
  assert.equal(res.headers['Access-Control-Allow-Methods'], 'GET,POST,PUT,OPTIONS');
  assert.equal(res.headers['Access-Control-Allow-Headers'], 'Content-Type, Authorization, Content-Encoding, Accept-Encoding');
  assert.equal(res.headers['X-Action-Version'], '2.4');
  assert.equal(res.headers['X-Blockchain-Ids'], 'solana:5eykt4UsFv8P8NJdTREpY1vzqKqZKvdpKuc147dw2N9d');
  assert.match(res.headers['Content-Type'], /application\/json/);
  return res;
}
test('Action GET advertises one mint input and an absolute icon', async () => {
  const res = await call('GET');
  assert.equal(res.statusCode, 200);
  assert.equal(res.body.type, 'action');
  assert.equal(res.body.title, 'Copycat Census');
  assert.match(res.body.icon, /^https:\/\/preview.example\//);
  assert.deepEqual(res.body.links.actions, [{type: 'post', label: 'Check mint', href: '/api/actions/is-copy?mint={mint}',
    parameters: [{name: 'mint', label: 'Token mint address', required: true}]}]);
});
test('Action POST returns census facts and no request to sign', async () => {
  const res = await call('POST', mint);
  assert.equal(res.statusCode, 200);
  assert.equal(res.body.type, 'post');
  assert.equal(res.body.links.next.type, 'inline');
  const action = res.body.links.next.action;
  assert.equal(action.type, 'completed');
  for (const text of ['Lookalike of $XLM (Stellar)', 'website', 'X', '2026-01-01', '2026-12-01', '2026-12-05', `/names/xlm.html#mint-${mint}`]) assert.ok(action.description.includes(text), text);
  assert.match((await call('POST', other)).body.links.next.action.description, /Same ticker as \$XLM, different name/);
});
test('Action distinguishes absence from invalid addresses', async () => {
  const absent = await call('POST', '9tjYbMnhs912PrXH3QxpCsi37QyGitE9mdgpzPoQMjWf');
  assert.match(absent.body.links.next.action.description, /Not in this census \(2026-12-05\). Absence is not a clearance\./);
  const found = (await call('POST', mint)).body.links.next.action;
  for (const body of [found, absent.body.links.next.action]) assert.match(body.description, /Data: CoinGecko API, GeckoTerminal\./);
  for (const value of [undefined, 'bad', '1'.repeat(31), '1'.repeat(33), 'z'.repeat(44), mint + '1']) {
    const res = await call('POST', value); assert.equal(res.statusCode, 400); assert.ok(res.body.message);
  }
});
test('Action OPTIONS and rejected methods have the same headers', async () => {
  assert.equal((await call('OPTIONS')).statusCode, 200);
  assert.equal((await call('PUT')).statusCode, 405);
});

// actions.json path matching: `*` is one path segment, `**` any number; the query string is not part of the path.
function actionFor(rules, url) {
  const path = new URL(url, 'https://census.example').pathname;
  for (const rule of rules) {
    const pattern = rule.pathPattern.split('/').map(part => part === '**' ? '.*' : part === '*' ? '[^/]+'
      : part.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('/');
    if (new RegExp(`^${pattern}$`).test(path)) return rule.apiPath.includes('*') ? path : rule.apiPath;
  }
  return null;
}

test('Action manifest maps the clean /check URL as well as /check.html', () => {
  const {rules} = JSON.parse(require('node:fs').readFileSync(require.resolve('../census/static/actions.json'), 'utf8'));
  assert.equal(actionFor(rules, `/check?mint=${mint}`), '/api/actions/is-copy');
  assert.equal(actionFor(rules, '/check'), '/api/actions/is-copy');
  assert.equal(actionFor(rules, `/check.html?mint=${mint}`), '/api/actions/is-copy');
  assert.equal(actionFor(rules, '/api/actions/is-copy'), '/api/actions/is-copy');
  assert.equal(actionFor(rules, '/cohort'), null);
});
