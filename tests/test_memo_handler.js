'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const handler = require('../census/static/api/memo.js');

const VALID_SIG = '5G21WSVvN1RVH6Hcvz2WTopSadUniptxFarawFGsFUPsZdqA4yfVMRVX5yhnNk1Pf1XC8uVYLSiFPQqnkYVBXzgV';
const ISSUER = '95C75vzaDUPzhX6fuKeVcKA2feSqgaiWq8Jyv2DVTJP4';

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
