'use strict';
/* Solana Action: close this wallet's EMPTY token accounts for copy mints in the census feed and return their rent
   to the same wallet. The server builds an unsigned transaction for the reader's own wallet to sign. It never
   includes an account that holds tokens (nothing is burned or moved), never a mint CoinGecko lists, and it
   simulates on mainnet before answering. No package: the transaction is serialized by hand (legacy format). */

const DEFAULT_UPSTREAM = 'https://api.mainnet-beta.solana.com';
const B58 = '123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz';
const TOKEN = 'TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA';
const TOKEN_2022 = 'TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb';
const MEMO = 'MemoSq4gqABAXKb96qnH8TysNcWxMyWCqXgDLGmfcHr';
const CLOSE_ACCOUNT = 9;          // SPL Token and Token-2022 instruction index
const MAX_CLOSE = 20;             // keeps the transaction well under 1,232 bytes
const MAX_BYTES = 1232;
const FEE = 5000n;                // one signature, no priority fee
// Token-2022 account extensions that do not stop an empty account from closing. Any other one: left alone.
const CLOSABLE = new Set(['immutableOwner', 'transferFeeAmount', 'nonTransferableAccount', 'transferHookAccount',
  'memoTransfer', 'cpiGuard']);
const HEADERS = {
  'Access-Control-Allow-Origin': '*',
  'Access-Control-Allow-Methods': 'GET,POST,PUT,OPTIONS',
  'Access-Control-Allow-Headers': 'Content-Type, Authorization, Content-Encoding, Accept-Encoding',
  'X-Action-Version': '2.4',
  'X-Blockchain-Ids': 'solana:5eykt4UsFv8P8NJdTREpY1vzqKqZKvdpKuc147dw2N9d',
  'Content-Type': 'application/json; charset=utf-8',
  'Cache-Control': 'no-store'
};

function decode(value) {
  if (typeof value !== 'string' || value.length < 32 || value.length > 44) return null;
  let number = 0n;
  for (const char of value) {
    const digit = B58.indexOf(char);
    if (digit < 0) return null;
    number = number * 58n + BigInt(digit);
  }
  const bytes = [];
  while (number) { bytes.unshift(Number(number & 255n)); number >>= 8n; }
  const out = [...new Array(value.match(/^1*/)[0].length).fill(0), ...bytes];
  return out.length === 32 ? Uint8Array.from(out) : null;
}

const validAddress = value => decode(value) !== null;

function shortvec(length) {
  const out = [];
  do {
    let byte = length & 0x7f;
    length >>= 7;
    if (length) byte |= 0x80;
    out.push(byte);
  } while (length);
  return out;
}

/* One legacy transaction: the wallet pays the fee and signs; each account closes to the same wallet; one Memo
   names the census. Returns the wire bytes with an empty signature slot for the wallet to fill. */
function buildTransaction(owner, closes, blockhash, memo) {
  const programs = [...new Set(closes.map(row => row.program))].sort();
  const keys = [owner, ...closes.map(row => row.address), ...programs, MEMO];
  if (new Set(keys).size !== keys.length) throw new Error('Duplicate account key.');
  const at = new Map(keys.map((key, index) => [key, index]));
  const instructions = closes.map(row => [at.get(row.program), ...shortvec(3), at.get(row.address), 0, 0, ...shortvec(1), CLOSE_ACCOUNT]);
  const text = [...Buffer.from(memo, 'utf8')];
  instructions.push([at.get(MEMO), ...shortvec(0), ...shortvec(text.length), ...text]);
  const header = [1, 0, programs.length + 1];  // one signer (the wallet); programs are read-only
  const message = [...header, ...shortvec(keys.length), ...keys.flatMap(key => [...decode(key)]), ...decode(blockhash),
    ...shortvec(instructions.length), ...instructions.flat()];
  const wire = Buffer.from([...shortvec(1), ...new Array(64).fill(0), ...message]);
  if (wire.length > MAX_BYTES) throw new Error('Transaction too large.');
  return wire;
}

/* -> {address, mint, anchor, tier, lamports, reason}; reason null means the account may close. */
function review(row, program, owner, feed, official) {
  const info = row?.account?.data?.parsed?.info;
  if (row?.account?.owner !== program || !validAddress(row.pubkey) || !validAddress(info?.mint)) return null;
  const listing = feed.mints[info.mint];
  if (!listing) return null;  // not a copy in this census: never touched, never mentioned
  const extensions = Array.isArray(info.extensions) ? info.extensions : [];
  const blocking = extensions.find(ext => !CLOSABLE.has(ext?.extension) || (ext.extension === 'transferFeeAmount' &&
    String(ext.state?.withheldAmount ?? '0') !== '0'));
  const lamports = Number.isSafeInteger(row.account.lamports) ? BigInt(row.account.lamports) : null;
  const reason = official.has(info.mint) ? 'listed by CoinGecko' :
    info.tokenAmount?.amount !== '0' ? 'holds tokens' :
    info.isNative ? 'wrapped SOL' :
    info.state !== 'initialized' ? `account ${info.state || 'state unknown'}` :
    info.owner !== owner ? 'another owner' :
    info.closeAuthority && info.closeAuthority !== owner ? 'another close authority' :
    blocking ? `extension ${blocking.extension || 'unknown'}` :
    lamports === null || lamports <= 0n ? 'rent unknown' : null;
  return {address: row.pubkey, mint: info.mint, anchor: listing[0], tier: listing[1], program, lamports, reason};
}

const sol = lamports => {
  const whole = lamports / 1000000000n, part = (lamports % 1000000000n).toString().padStart(9, '0');
  return `${whole}.${part}`;
};
const plural = (count, word) => `${count} ${word}${count === 1 ? '' : 's'}`;

function createHandler({fetchImpl = (...args) => fetch(...args),
  upstream = process.env.SOLANA_RPC_URL?.trim() || DEFAULT_UPSTREAM, feed} = {}) {
  let official;
  function census() {
    feed = feed || require('../_feed_index.json');
    official = official || new Set(feed.official || []);
    return feed;
  }
  async function rpc(method, params) {
    const response = await fetchImpl(upstream, {
      method: 'POST', headers: {'Content-Type': 'application/json'}, redirect: 'error', signal: AbortSignal.timeout(10000),
      body: JSON.stringify({jsonrpc: '2.0', id: 1, method, params})
    });
    if (!response.ok) throw new Error('Upstream unavailable.');
    const payload = await response.json();
    if (payload.error || payload.result === undefined) throw new Error('Invalid upstream response.');
    return payload.result;
  }
  return async (req, res) => {
    for (const [name, value] of Object.entries(HEADERS)) res.setHeader(name, value);
    function send(status, body) { res.statusCode = status; res.end(JSON.stringify(body)); }
    if (req.method === 'OPTIONS') return send(200, {});
    if (!['GET', 'POST'].includes(req.method)) return send(405, {message: 'Use GET or POST.'});
    const {snapshot_date: day} = census();
    if (req.method === 'GET') {
      const host = req.headers?.host || 'localhost';
      return send(200, {
        type: 'action', icon: `https://${host}/assets/blink.svg`, title: 'Copycat Census · reclaim rent',
        description: `Closes your wallet's empty token accounts for copy mints in the ${day} census and returns their ` +
          'rent (up to about 0.002 SOL each) to the same wallet. Accounts that hold tokens are never touched: nothing is burned ' +
          'or sent anywhere else. Built unsigned, simulated on mainnet; your wallet signs. Data: CoinGecko API, GeckoTerminal.',
        label: 'Reclaim rent',
        links: {actions: [{type: 'transaction', label: 'Close empty copy accounts', href: '/api/actions/clean-copy'}]}
      });
    }
    let body = req.body;
    if (typeof body === 'string' || Buffer.isBuffer(body)) { try { body = JSON.parse(String(body)); } catch (_) { body = null; } }
    const owner = body?.account;
    if (!validAddress(owner)) return send(400, {message: 'Account must be a base58 public key decoding to 32 bytes.'});
    let rows;
    try {
      rows = (await Promise.all([TOKEN, TOKEN_2022].map(async program => {
        const result = await rpc('getTokenAccountsByOwner', [owner, {programId: program}, {encoding: 'jsonParsed', commitment: 'confirmed'}]);
        if (!Array.isArray(result?.value)) throw new Error('Invalid upstream response.');
        return result.value.map(row => review(row, program, owner, feed, official)).filter(Boolean);
      }))).flat();
    } catch (_) { return send(502, {message: 'Solana RPC unavailable. Nothing was built; try again.'}); }
    const ready = rows.filter(row => !row.reason).sort((a, b) => a.address < b.address ? -1 : 1);
    const kept = rows.filter(row => row.reason);
    const holding = kept.filter(row => row.reason === 'holds tokens').length;
    const left = holding ? ` ${plural(holding, 'copy account')} still ${holding === 1 ? 'holds' : 'hold'} tokens and ${holding === 1 ? 'was' : 'were'} left alone: this Action never burns or moves tokens.` : '';
    const other = kept.length - holding ? ` ${kept.length - holding} more left alone (${[...new Set(kept.filter(row => row.reason !== 'holds tokens').map(row => row.reason))].join(', ')}).` : '';
    if (!ready.length) return send(422, {message: `No empty token accounts for copy mints from the ${day} census in this wallet. Nothing to sign.${left}${other}`});
    const closes = ready.slice(0, MAX_CLOSE);
    const rent = closes.reduce((sum, row) => sum + row.lamports, 0n);
    const names = [...new Set(closes.map(row => `$${row.anchor}`))];
    const memo = `Copycat Census: closed ${plural(closes.length, 'empty copy account')} (feed ${day})`;
    let wire, before, after;
    try {
      const latest = await rpc('getLatestBlockhash', [{commitment: 'confirmed'}]);
      if (!validAddress(latest?.value?.blockhash)) throw new Error('Invalid blockhash.');
      wire = buildTransaction(owner, closes, latest.value.blockhash, memo);
      before = (await rpc('getBalance', [owner, {commitment: 'confirmed'}]))?.value;
      const simulated = (await rpc('simulateTransaction', [wire.toString('base64'), {encoding: 'base64', sigVerify: false,
        replaceRecentBlockhash: true, commitment: 'confirmed', accounts: {encoding: 'base64', addresses: [owner]}}]))?.value;
      if (!simulated || simulated.err) {
        return send(422, {message: `Mainnet simulation refused this transaction (${JSON.stringify(simulated?.err ?? 'no result')}). Nothing to sign.`});
      }
      after = simulated.accounts?.[0]?.lamports;
    } catch (_) { return send(502, {message: 'Solana RPC unavailable. Nothing was built; try again.'}); }
    // The wallet must gain exactly the closed accounts' rent (less the fee, if the node's simulation charges it).
    const gain = Number.isSafeInteger(before) && Number.isSafeInteger(after) ? BigInt(after) - BigInt(before) : null;
    if (gain !== rent - FEE && gain !== rent) {
      return send(422, {message: 'Simulated balance change did not match the rent being reclaimed. Nothing to sign.'});
    }
    const more = ready.length - closes.length;
    return send(200, {type: 'transaction', transaction: wire.toString('base64'),
      message: `Closes ${plural(closes.length, 'empty token account')} for copy mints in the ${day} census (${names.slice(0, 6).join(', ')}` +
        `${names.length > 6 ? ` +${names.length - 6} more` : ''}) and returns ${sol(rent)} SOL of rent to this wallet; network fee ` +
        `${sol(FEE)} SOL. Zero balances only. Simulated on mainnet: +${sol(rent - FEE)} SOL net.` +
        (more ? ` ${more} more after this one confirms: run it again.` : '') + left + other});
  };
}

const handler = createHandler();
handler.createHandler = createHandler;
handler.buildTransaction = buildTransaction;
handler.review = review;
module.exports = handler;
