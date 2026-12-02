'use strict';

const UPSTREAM = 'https://api.mainnet-beta.solana.com';
const PROGRAMS = ['TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA', 'TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb'];
const B58 = '123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz';

function validAddress(address) {
  if (typeof address !== 'string' || address.length < 32 || address.length > 44) return false;
  let value = 0n;
  for (const char of address) {
    const digit = B58.indexOf(char);
    if (digit < 0) return false;
    value = value * 58n + BigInt(digit);
  }
  let bytes = address.match(/^1*/)[0].length;
  while (value) { bytes++; value >>= 8n; }
  return bytes === 32;
}

module.exports = async (req, res) => {
  res.setHeader('Cache-Control', 'no-store');
  function send(status, message) {
    res.statusCode = status;
    res.setHeader('Content-Type', 'text/plain; charset=utf-8');
    res.end(message);
  }
  if (req.method !== 'GET') {
    res.setHeader('Allow', 'GET');
    return send(405, 'Use GET.');
  }
  const query = req.query || Object.fromEntries(new URL(req.url, 'http://localhost').searchParams);
  const owner = query.owner;
  if (!validAddress(owner)) return send(400, 'Owner must be a base58 address decoding to 32 bytes.');
  try {
    const lists = await Promise.all(PROGRAMS.map(async (program, index) => {
      const response = await fetch(UPSTREAM, {
        method: 'POST', headers: {'Content-Type': 'application/json'}, redirect: 'error',
        signal: AbortSignal.timeout(10000),
        body: JSON.stringify({jsonrpc: '2.0', id: index + 1, method: 'getTokenAccountsByOwner',
          params: [owner, {programId: program}, {encoding: 'jsonParsed', commitment: 'confirmed'}]})
      });
      if (!response.ok) throw new Error('Upstream unavailable.');
      const payload = await response.json();
      if (payload.error || !Array.isArray(payload.result?.value)) throw new Error('Invalid upstream response.');
      return payload.result.value.flatMap(row => {
        const info = row.account?.data?.parsed?.info;
        const amount = info?.tokenAmount?.amount, decimals = info?.tokenAmount?.decimals;
        if (row.account?.owner !== program || !validAddress(info?.mint) ||
            typeof amount !== 'string' || !/^\d+$/.test(amount) || !Number.isInteger(decimals) || decimals < 0 || decimals > 255) {
          throw new Error('Invalid token account.');
        }
        return BigInt(amount) > 0n ? [{mint: info.mint, amount, decimals, program}] : [];
      });
    }));
    res.statusCode = 200;
    res.setHeader('Content-Type', 'application/json; charset=utf-8');
    res.end(JSON.stringify({owner, accounts: lists.flat()}));
  } catch (_) {
    send(502, 'Wallet holdings unavailable. Try again or use your own RPC URL.');
  }
};
