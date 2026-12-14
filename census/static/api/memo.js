'use strict';

const DEFAULT_UPSTREAM = 'https://api.mainnet-beta.solana.com';
const B58 = '123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz';

function validSignature(signature) {
  if (typeof signature !== 'string' || signature.length < 64 || signature.length > 96) return false;
  let value = 0n;
  for (const char of signature) {
    const digit = B58.indexOf(char);
    if (digit < 0) return false;
    value = value * 58n + BigInt(digit);
  }
  let bytes = signature.match(/^1*/)[0].length;
  while (value) { bytes++; value >>= 8n; }
  return bytes === 64;
}

function createHandler({ fetchImpl = (...args) => fetch(...args), upstream = process.env.SOLANA_RPC_URL?.trim() || DEFAULT_UPSTREAM } = {}) {
  return async (req, res) => {
    function send(status, message) {
      res.setHeader('Cache-Control', 'no-store');
      res.statusCode = status;
      res.setHeader('Content-Type', 'text/plain; charset=utf-8');
      res.end(message);
    }
    if (req.method !== 'GET') {
      res.setHeader('Allow', 'GET');
      return send(405, 'Use GET.');
    }
    const query = req.query || Object.fromEntries(new URL(req.url, 'http://localhost').searchParams);
    const sig = query.sig;
    if (!validSignature(sig)) return send(400, 'Signature must be a base58 transaction signature decoding to 64 bytes.');
    try {
      const response = await fetchImpl(upstream, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        redirect: 'error',
        signal: AbortSignal.timeout(10000),
        body: JSON.stringify({
          jsonrpc: '2.0',
          id: 1,
          method: 'getTransaction',
          params: [sig, { encoding: 'json', maxSupportedTransactionVersion: 0, commitment: 'finalized' }],
        }),
      });
      if (!response.ok) throw new Error('Upstream unavailable.');
      const payload = await response.json();
      if (payload.error) throw new Error('Invalid upstream response.');
      const tx = payload.result;
      if (!tx) return send(404, 'Finalized transaction not found on RPC.');
      const keys = tx.transaction?.message?.accountKeys || [];
      const first = keys[0];
      const signer = typeof first === 'string' ? first : first?.pubkey || null;
      const logs = Array.isArray(tx.meta?.logMessages) ? tx.meta.logMessages : [];
      const memoLogs = logs.filter(line => typeof line === 'string' && line.startsWith('Program log: Memo '));
      res.statusCode = 200;
      res.setHeader('Cache-Control', 'public, s-maxage=31536000, immutable');
      res.setHeader('Content-Type', 'application/json; charset=utf-8');
      res.end(JSON.stringify({
        signature: sig,
        slot: tx.slot ?? null,
        blockTime: tx.blockTime ?? null,
        err: tx.meta?.err ?? null,
        signer,
        memoLogs,
      }));
    } catch (_) {
      send(502, 'Memo transaction unavailable. Open the Solscan link or try again.');
    }
  };
}

const handler = createHandler();
handler.createHandler = createHandler;
handler.validSignature = validSignature;
module.exports = handler;
