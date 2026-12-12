/* Dependency-free Solana address derivation and account decoding. Also used by node --test. */
'use strict';
((scope) => {
  const B58 = '123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz';
  const PUMP = '6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P';
  const DEFAULT_RPC = 'https://solana-rpc.publicnode.com';
  const TOKEN_PROGRAMS = ['TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA', 'TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb'];
  const P = 2n ** 255n - 19n;
  const mod = value => ((value % P) + P) % P;
  function pow(base, exponent) {
    let result = 1n; base = mod(base);
    while (exponent > 0n) {
      if (exponent & 1n) result = mod(result * base);
      base = mod(base * base); exponent >>= 1n;
    }
    return result;
  }
  const D = mod(-121665n * pow(121666n, P - 2n));
  function base58Decode(value) {
    if (typeof value !== 'string' || value.length > 128) throw new Error('Invalid base58 address.');
    let number = 0n;
    for (const char of value) {
      const digit = B58.indexOf(char);
      if (digit < 0) throw new Error('Invalid base58 character.');
      number = number * 58n + BigInt(digit);
    }
    const bytes = [];
    while (number) { bytes.unshift(Number(number & 255n)); number >>= 8n; }
    const zeros = value.match(/^1*/)[0].length;
    return Uint8Array.from([...new Array(zeros).fill(0), ...bytes]);
  }
  function base58Encode(bytes) {
    let number = 0n, text = '', zeros = 0;
    for (const byte of bytes) number = (number << 8n) + BigInt(byte);
    while (number) { text = B58[Number(number % 58n)] + text; number /= 58n; }
    while (zeros < bytes.length && bytes[zeros] === 0) zeros++;
    return '1'.repeat(zeros) + text;
  }
  function publicKey(value) {
    const bytes = base58Decode(value);
    if (bytes.length !== 32) throw new Error('Address must decode to 32 bytes.');
    return bytes;
  }
  function onCurve(bytes) {
    if (bytes.length !== 32) return false;
    let y = 0n;
    for (let i = 31; i >= 0; i--) y = (y << 8n) + BigInt(bytes[i]);
    y &= (1n << 255n) - 1n;
    if (y >= P) return false;
    const denominator = mod(D * y * y + 1n);
    if (denominator === 0n) return false;
    const x2 = mod((y * y - 1n) * pow(denominator, P - 2n));
    return x2 === 0n || pow(x2, (P - 1n) / 2n) === 1n;
  }
  async function findPDA(seeds, program) {
    if (seeds.length > 15 || seeds.some(seed => seed.length > 32)) throw new Error('Invalid PDA seeds.');
    const programBytes = publicKey(program);
    const marker = new TextEncoder().encode('ProgramDerivedAddress');
    for (let bump = 255; bump >= 0; bump--) {
      const input = Uint8Array.from([...seeds.flatMap(seed => Array.from(seed)), bump, ...programBytes, ...marker]);
      const digest = new Uint8Array(await scope.crypto.subtle.digest('SHA-256', input));
      if (!onCurve(digest)) return {address: base58Encode(digest), bump};
    }
    throw new Error('No off-curve address found.');
  }
  async function bondingCurve(mint) {
    return findPDA([new TextEncoder().encode('bonding-curve'), publicKey(mint)], PUMP);
  }
  function accountBytes(account) {
    if (!account || !Array.isArray(account.data) || account.data[1] !== 'base64') return null;
    try { return Uint8Array.from(atob(account.data[0]), char => char.charCodeAt(0)); } catch (_) { return null; }
  }
  function curveCreator(account) {
    if (!account || account.owner !== PUMP || account.executable) return null;
    const bytes = accountBytes(account);
    if (!bytes || bytes.length < 81 || !bytes.slice(49, 81).some(byte => byte !== 0)) return null;
    return base58Encode(bytes.slice(49, 81));
  }
  // A blank URL is the default public node; anything else must parse as an HTTP(S) URL, said in words when it does not.
  function rpcClient(url, transport = scope.fetch.bind(scope)) {
    url = String(url ?? '').trim() || DEFAULT_RPC;
    let parsed;
    try { parsed = new URL(url); } catch (_) { throw new Error('That RPC URL is not a valid URL.'); }
    if (!['https:', 'http:'].includes(parsed.protocol)) throw new Error('Use an HTTP or HTTPS RPC URL.');
    let id = 0;
    return async (method, params) => {
      let response;
      try {
        response = await transport(url, {method: 'POST', headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({jsonrpc: '2.0', id: ++id, method, params}), signal: AbortSignal.timeout(30000), credentials: 'omit', referrerPolicy: 'no-referrer'});
      } catch (_) { throw new Error('RPC unavailable or blocked by CORS. Try another RPC URL.'); }
      if (!response.ok) throw new Error(`RPC HTTP ${response.status}. Try another RPC URL.`);
      const payload = await response.json();
      if (payload.error || !Object.hasOwn(payload, 'result')) throw new Error('RPC rejected this read. Try another RPC URL.');
      return payload.result;
    };
  }
  function holding(mint, amount, decimals, program) {
    publicKey(mint);
    if (!TOKEN_PROGRAMS.includes(program) || typeof amount !== 'string' || !/^\d+$/.test(amount) ||
        !Number.isInteger(decimals) || decimals < 0 || decimals > 255) throw new Error('Invalid token account response.');
    return BigInt(amount) > 0n ? [{mint, amount, decimals, program}] : [];
  }
  function parseTokenAccounts(result, program) {
    if (!result || !Array.isArray(result.value)) throw new Error('Incomplete token account response.');
    return result.value.flatMap(row => {
      const info = row.account?.data?.parsed?.info;
      if (row.account?.owner !== program) throw new Error('Unexpected token account program.');
      return holding(info?.mint, info?.tokenAmount?.amount, info?.tokenAmount?.decimals, program);
    });
  }
  async function walletAccounts(owner, url, transport = scope.fetch.bind(scope)) {
    publicKey(owner);
    url = String(url ?? '').trim() || DEFAULT_RPC;
    if (url === DEFAULT_RPC) {
      let response;
      try {
        response = await transport(`api/holdings?owner=${encodeURIComponent(owner)}`, {
          method: 'GET', cache: 'no-store', credentials: 'omit', referrerPolicy: 'no-referrer',
          signal: AbortSignal.timeout(25000)
        });
      } catch (_) { throw new Error('Wallet holdings unavailable. Try again or use your own RPC URL.'); }
      if (response.status === 404 || response.status === 501) throw new Error('Wallet scan needs the deployed site or your own RPC URL.');
      if (!response.ok) throw new Error('Wallet holdings unavailable. Try again or use your own RPC URL.');
      const result = await response.json();
      if (result.owner !== owner || !Array.isArray(result.accounts)) throw new Error('Invalid wallet holdings response.');
      return result.accounts.flatMap(row => holding(row.mint, row.amount, row.decimals, row.program));
    }
    const read = rpcClient(url, transport);
    const lists = await Promise.all(TOKEN_PROGRAMS.map(async program => parseTokenAccounts(
      await read('getTokenAccountsByOwner', [owner, {programId: program}, {encoding: 'jsonParsed', commitment: 'confirmed'}]), program)));
    return lists.flat();
  }
  const api = {PUMP, DEFAULT_RPC, TOKEN_PROGRAMS, base58Decode, base58Encode, publicKey, onCurve, findPDA, bondingCurve,
    curveCreator, rpcClient, parseTokenAccounts, walletAccounts};
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else scope.CensusSolana = api;
})(globalThis);
