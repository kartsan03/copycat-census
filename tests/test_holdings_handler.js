'use strict';
const {test} = require('node:test');
const assert = require('node:assert/strict');
const handler = require('../census/static/api/holdings.js');
const S = require('../census/static/solana.js');
const owner = '9tjYbMnhs912PrXH3QxpCsi37QyGitE9mdgpzPoQMjWf';
const mint = 'BQyriWk1HkngYZxY3ybW1gMMTru45Lb5pSkSJ3R9pump';
function account(program, amount, decimals = 6) {
  return {pubkey: 'unused', account: {owner: program, lamports: 100, data: {parsed: {info: {
    mint, owner, tokenAmount: {amount, decimals, uiAmount: null}, ignored: 'not public'
  }}}}};
}
function response() {
  return {headers: {}, setHeader(name, value) { this.headers[name] = value; }, end(body) { this.body = body; }};
}
async function call(req = {method: 'GET', query: {owner}}) {
  const res = response(); await handler(req, res); return res;
}
test('handler makes exactly the two fixed calls without Origin or query passthrough', async t => {
  const calls = [], deadlines = [];
  t.mock.method(AbortSignal, 'timeout', ms => { deadlines.push(ms); return new AbortController().signal; });
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    const body = JSON.parse(options.body); calls.push({url, options, body});
    const program = body.params[1].programId;
    return {ok: true, json: async () => ({result: {value: [account(program, '18446744073709551615')]}})};
  });
  const res = await call({method: 'GET', query: {owner, method: 'getBalance', rpc: 'https://other.invalid', secret: 'never-forward'}});
  assert.equal(res.statusCode, 200); assert.equal(res.headers['Cache-Control'], 'no-store');
  assert.equal(res.headers['Content-Type'], 'application/json; charset=utf-8');
  assert.equal(calls.length, 2); assert.deepEqual(deadlines, [10000, 10000]);
  assert.deepEqual(calls.map(c => c.body.params[1].programId), S.TOKEN_PROGRAMS);
  for (const {url, options, body} of calls) {
    assert.equal(url, 'https://api.mainnet-beta.solana.com');
    assert.equal(options.method, 'POST'); assert.equal(options.redirect, 'error');
    assert.deepEqual(options.headers, {'Content-Type': 'application/json'});
    assert.equal(body.method, 'getTokenAccountsByOwner');
    assert.deepEqual(body.params, [owner, {programId: body.params[1].programId}, {encoding: 'jsonParsed', commitment: 'confirmed'}]);
    assert.doesNotMatch(options.body, /never-forward|other.invalid|getBalance/);
  }
  assert.deepEqual(JSON.parse(res.body), {owner, accounts: S.TOKEN_PROGRAMS.map(program => ({mint, amount: '18446744073709551615', decimals: 6, program}))});
});
test('holdings uses the configured RPC for both token programs and falls back only for the failed request', async t => {
  const previous = process.env.SOLANA_RPC_URL;
  const primary = 'https://rpc.example/?api-key=SECRET';
  const fallback = 'https://api.mainnet-beta.solana.com';
  process.env.SOLANA_RPC_URL = primary;
  t.after(() => {
    if (previous === undefined) delete process.env.SOLANA_RPC_URL;
    else process.env.SOLANA_RPC_URL = previous;
  });
  const fetcher = t.mock.method(globalThis, 'fetch', async (url, options) => {
    const body = JSON.parse(options.body);
    if (url === primary && body.id === 1) return new Response(null, {status: 429});
    return Response.json({result: {value: [account(body.params[1].programId, '1')]}});
  });
  const res = await call();
  assert.equal(res.statusCode, 200);
  assert.equal(JSON.parse(res.body).accounts.length, 2);
  assert.deepEqual(fetcher.mock.calls.map(call => call.arguments[0]), [primary, primary, fallback]);
  assert.equal(fetcher.mock.calls[0].arguments[1].body, fetcher.mock.calls[2].arguments[1].body);
});
test('invalid owners return a plain 400 before any fetch', async t => {
  t.mock.method(globalThis, 'fetch', async () => assert.fail('Unexpected upstream call'));
  for (const invalid of [undefined, '', 0, {}, [owner], '0'.repeat(32), '1'.repeat(31), '1'.repeat(33), 'z'.repeat(44), owner + '1', ' ' + owner]) {
    const res = await call({method: 'GET', query: {owner: invalid}});
    assert.equal(res.statusCode, 400); assert.equal(res.headers['Cache-Control'], 'no-store');
    assert.equal(res.headers['Content-Type'], 'text/plain; charset=utf-8');
    assert.match(res.body, /base58.*32 bytes/);
  }
});
test('a leading-zero address and URL query fallback are valid; zero balances are filtered', async t => {
  t.mock.method(globalThis, 'fetch', async (_url, options) => {
    const program = JSON.parse(options.body).params[1].programId;
    return {ok: true, json: async () => ({result: {value: [account(program, '0'), account(program, '000'), account(program, '1', 0)]}})};
  });
  const zeroOwner = '1'.repeat(32);
  const res = await call({method: 'GET', url: `/api/holdings?owner=${zeroOwner}`});
  assert.equal(res.statusCode, 200);
  const json = JSON.parse(res.body); assert.equal(json.owner, zeroOwner);
  assert.equal(json.accounts.length, 2); assert.ok(json.accounts.every(row => row.amount === '1' && row.decimals === 0));
});
test('only GET is accepted', async t => {
  t.mock.method(globalThis, 'fetch', async () => assert.fail('Unexpected upstream call'));
  for (const method of ['POST', 'PUT', 'DELETE', 'OPTIONS', 'HEAD', 'PATCH']) {
    const res = await call({method, query: {owner}});
    assert.equal(res.statusCode, 405); assert.equal(res.headers.Allow, 'GET');
    assert.equal(res.headers['Cache-Control'], 'no-store'); assert.equal(res.body, 'Use GET.');
  }
});
for (const [label, upstream] of [
  ['HTTP failure', async () => ({ok: false, status: 429})],
  ['RPC failure', async () => ({ok: true, json: async () => ({error: {message: 'private upstream echo'}})})],
  ['transport timeout', async () => { throw new Error('timeout private upstream echo'); }],
  ['invalid JSON', async () => ({ok: true, json: async () => { throw new Error('bad JSON'); }})],
  ['missing account list', async () => ({ok: true, json: async () => ({result: {value: null}})})],
  ['malformed token account', async () => ({ok: true, json: async () => ({result: {value: [{}]}})})]
]) {
  test(`upstream ${label} returns a plain 502 with no owner or server echo`, async t => {
    const stub = t.mock.method(globalThis, 'fetch', upstream);
    const res = await call();
    assert.equal(stub.mock.callCount(), 2);
    assert.equal(res.statusCode, 502); assert.equal(res.headers['Cache-Control'], 'no-store');
    assert.equal(res.headers['Content-Type'], 'text/plain; charset=utf-8');
    assert.match(res.body, /Wallet holdings unavailable/);
    assert.ok(!res.body.includes(owner)); assert.doesNotMatch(res.body, /private upstream echo/);
  });
}
test('the handler does not log wallet addresses', async t => {
  const logs = ['log', 'info', 'warn', 'error', 'debug'].map(name => t.mock.method(console, name, () => {}));
  t.mock.method(globalThis, 'fetch', async () => ({ok: true, json: async () => ({result: {value: []}})}));
  assert.equal((await call()).statusCode, 200);
  for (const log of logs) assert.equal(log.mock.callCount(), 0);
});
