'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const handler = require('../census/static/api/memo.js');

const VALID_SIG = '5G21WSVvN1RVH6Hcvz2WTopSadUniptxFarawFGsFUPsZdqA4yfVMRVX5yhnNk1Pf1XC8uVYLSiFPQqnkYVBXzgV';
const ISSUER = '95C75vzaDUPzhX6fuKeVcKA2feSqgaiWq8Jyv2DVTJP4';
const PUBLIC_RPC = 'https://api.mainnet-beta.solana.com';
const PRIMARY_RPC = 'https://rpc.example/?api-key=SECRET';
const memoRequest = { method: 'GET', url: `/api/memo?sig=${VALID_SIG}` };

function setRpcUrl(t, url) {
  const previous = process.env.SOLANA_RPC_URL;
  if (url === undefined) delete process.env.SOLANA_RPC_URL;
  else process.env.SOLANA_RPC_URL = url;
  t.after(() => {
    if (previous === undefined) delete process.env.SOLANA_RPC_URL;
    else process.env.SOLANA_RPC_URL = previous;
  });
}

function run(fn, req) {
  return new Promise((resolve, reject) => {
    const headers = {};
    const res = {
      statusCode: 200,
      setHeader(k, v) { headers[k.toLowerCase()] = v; },
      end(body = '') { resolve({ status: this.statusCode, headers, body: String(body) }); },
    };
    Promise.resolve(fn(req, res)).catch(reject);
  });
}

test('api/memo validates method and signature', async () => {
  const fn = handler.createHandler({ fetchImpl: async () => { throw new Error('should not fetch'); } });
  const post = await run(fn, { method: 'POST', url: `/api/memo?sig=${VALID_SIG}` });
  assert.equal(post.status, 405);
  assert.equal(post.headers.allow, 'GET');

  for (const bad of ['', 'short', '0'.repeat(88), 'not-a-signature']) {
    const r = await run(fn, { method: 'GET', url: `/api/memo?sig=${encodeURIComponent(bad)}` });
    assert.equal(r.status, 400, bad);
    assert.equal(r.headers['cache-control'], 'no-store');
  }
});

test('api/memo returns immutable JSON with signer and Memo logs on finalized hit, 404 on null, 502 on upstream failure', async () => {
  const memoLine = 'Program log: Memo (len 10): "copycat-v1"';
  const okFn = handler.createHandler({
    fetchImpl: async (url, init) => {
      assert.equal(url, 'https://api.mainnet-beta.solana.com');
      const body = JSON.parse(init.body);
      assert.equal(body.method, 'getTransaction');
      assert.equal(body.params[0], VALID_SIG);
      return {
        ok: true,
        json: async () => ({
          jsonrpc: '2.0',
          id: 1,
          result: {
            slot: 480581678,
            blockTime: 1797070000,
            meta: { err: null, logMessages: ['Program MemoSq4gqABAXKb96qnH8TysNcWxMyWCqXgDLGmfcHr invoke [1]', memoLine] },
            transaction: { message: { accountKeys: [ISSUER] } },
          },
        }),
      };
    },
  });
  const ok = await run(okFn, { method: 'GET', url: `/api/memo?sig=${VALID_SIG}` });
  assert.equal(ok.status, 200);
  assert.match(ok.headers['cache-control'], /s-maxage=31536000.*immutable/);
  assert.deepEqual(JSON.parse(ok.body), {
    signature: VALID_SIG,
    slot: 480581678,
    blockTime: 1797070000,
    err: null,
    signer: ISSUER,
    memoLogs: [memoLine],
  });

  const missingFn = handler.createHandler({
    fetchImpl: async () => ({ ok: true, json: async () => ({ jsonrpc: '2.0', id: 1, result: null }) }),
  });
  const missing = await run(missingFn, { method: 'GET', url: `/api/memo?sig=${VALID_SIG}` });
  assert.equal(missing.status, 404);
  assert.equal(missing.headers['cache-control'], 'no-store');

  const downFn = handler.createHandler({
    fetchImpl: async () => ({ ok: false, status: 503 }),
  });
  const down = await run(downFn, { method: 'GET', url: `/api/memo?sig=${VALID_SIG}` });
  assert.equal(down.status, 502);
  assert.equal(down.headers['cache-control'], 'no-store');
});

test('api/memo uses one RPC at the configured or public timeout', async t => {
  setRpcUrl(t, undefined);
  const timeout = t.mock.method(AbortSignal, 'timeout', () => new AbortController().signal);
  const fetchImpl = t.mock.fn(async () => Response.json({ result: { slot: 42 } }));
  const fn = handler.createHandler({ fetchImpl });
  assert.equal((await run(fn, memoRequest)).status, 200);
  process.env.SOLANA_RPC_URL = `  ${PRIMARY_RPC}  `;
  assert.equal((await run(fn, memoRequest)).status, 200);
  assert.deepEqual(fetchImpl.mock.calls.map(call => call.arguments[0]), [PUBLIC_RPC, PRIMARY_RPC]);
  assert.deepEqual(timeout.mock.calls.map(call => call.arguments[0]), [10000, 6000]);
});

test('api/memo falls back on transport, HTTP, JSON, RPC and null transaction failures', async t => {
  setRpcUrl(t, PRIMARY_RPC);
  const timeout = t.mock.method(AbortSignal, 'timeout', () => new AbortController().signal);
  for (const fail of [
    () => { throw new Error(PRIMARY_RPC); },
    () => new Response(null, { status: 429 }),
    () => new Response('invalid JSON'),
    () => Response.json({ error: { message: PRIMARY_RPC } }),
    () => Response.json({ result: null }),
  ]) {
    const fetchImpl = t.mock.fn(async url => url === PRIMARY_RPC ? fail() : Response.json({ result: { slot: 42 } }));
    const response = await run(handler.createHandler({ fetchImpl }), memoRequest);
    assert.equal(response.status, 200);
    assert.equal(JSON.parse(response.body).slot, 42);
    assert.deepEqual(fetchImpl.mock.calls.map(call => call.arguments[0]), [PRIMARY_RPC, PUBLIC_RPC]);
    assert.equal(fetchImpl.mock.calls[0].arguments[1].body, fetchImpl.mock.calls[1].arguments[1].body);
  }
  assert.deepEqual(timeout.mock.calls.map(call => call.arguments[0]), [6000, 10000, 6000, 10000, 6000, 10000, 6000, 10000, 6000, 10000]);
});

test('api/memo strips RPC credentials from reflected results and keeps the existing 502', async t => {
  setRpcUrl(t, PRIMARY_RPC);
  const fetchImpl = t.mock.fn(async () => Response.json({ result: {
    slot: 42, meta: { logMessages: [`Program log: Memo ${PRIMARY_RPC} SECRET`] },
  } }));
  const success = await run(handler.createHandler({ fetchImpl }), memoRequest);
  assert.equal(success.status, 200);
  assert.deepEqual(JSON.parse(success.body).memoLogs, ['Program log: Memo [redacted] [redacted]']);
  const fail = t.mock.fn(async () => { throw new Error(PRIMARY_RPC); });
  const response = await run(handler.createHandler({ fetchImpl: fail, upstream: PRIMARY_RPC }), memoRequest);
  assert.equal(response.status, 502);
  assert.equal(response.body, 'Memo transaction unavailable. Open the Solscan link or try again.');
  assert.deepEqual(fail.mock.calls.map(call => call.arguments[0]), [PRIMARY_RPC]);
});
