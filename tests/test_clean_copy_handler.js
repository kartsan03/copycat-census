'use strict';
const {test} = require('node:test');
const assert = require('node:assert/strict');
const S = require('../census/static/solana.js');
const {createHandler, buildTransaction} = require('../census/static/api/actions/clean-copy.js');

const TOKEN = 'TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA';
const TOKEN_2022 = 'TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb';
const MEMO = 'MemoSq4gqABAXKb96qnH8TysNcWxMyWCqXgDLGmfcHr';
const owner = '9tjYbMnhs912PrXH3QxpCsi37QyGitE9mdgpzPoQMjWf';
const key = seed => S.base58Encode(Uint8Array.from({length: 32}, (_, i) => (seed * 31 + i * 7 + 1) & 255));
const copyA = key(1), copyB = key(2), copyC = key(3), plain = key(4), listed = key(5);
const blockhash = key(99);
const feed = {snapshot_date: '2026-12-12', official: [listed], mints: {
  [copyA]: ['XLM', 'lookalike', ['website'], null, null, null, 'stellar', 'Stellar'],
  [copyB]: ['HBAR', 'lookalike', [], null, null, null, 'hedera', 'Hedera'],
  [copyC]: ['QRL', 'ticker_share', null, null, null, null, null, 'QRL'],
  [listed]: ['XMR', 'lookalike', [], null, null, null, 'monero', 'Monero']
}};
const RENT = 2039280;

function account(address, mint, program, overrides = {}, lamports = RENT) {
  const info = {mint, owner, state: 'initialized', isNative: false, tokenAmount: {amount: '0', decimals: 6}, ...overrides};
  return {pubkey: address, account: {owner: program, lamports, data: {parsed: {info}}}};
}
const empty = {
  [TOKEN]: [account(key(10), copyA, TOKEN), account(key(11), copyB, TOKEN), account(key(12), plain, TOKEN)],
  [TOKEN_2022]: [account(key(13), copyC, TOKEN_2022, {extensions: [{extension: 'immutableOwner'},
    {extension: 'transferFeeAmount', state: {withheldAmount: 0}}]}, 2074080)]
};
const refused = {
  [TOKEN]: [account(key(20), copyA, TOKEN, {tokenAmount: {amount: '5', decimals: 6}}),
    account(key(21), copyB, TOKEN, {state: 'frozen'}),
    account(key(22), copyA, TOKEN, {closeAuthority: key(77)}),
    account(key(23), listed, TOKEN),
    account(key(24), plain, TOKEN, {tokenAmount: {amount: '9', decimals: 6}})],
  [TOKEN_2022]: [account(key(25), copyC, TOKEN_2022, {extensions: [{extension: 'transferFeeAmount', state: {withheldAmount: 3}}]}),
    account(key(26), copyC, TOKEN_2022, {extensions: [{extension: 'confidentialTransferAccount'}]})]
};

function rpcMock({lists = empty, before = 1000000, gain, simErr = null, fail} = {}) {
  const calls = [];
  const rent = Object.values(lists).flat().filter(row => feed.mints[row.account.data.parsed.info.mint] &&
    !feed.official.includes(row.account.data.parsed.info.mint) && row.account.data.parsed.info.tokenAmount.amount === '0')
    .reduce((sum, row) => sum + row.account.lamports, 0);
  const fetchImpl = async (url, options) => {
    const body = JSON.parse(options.body); calls.push({url, body});
    if (fail === body.method) return {ok: false, json: async () => ({})};
    const result = {
      getTokenAccountsByOwner: () => ({value: lists[body.params[1].programId] || []}),
      getLatestBlockhash: () => ({value: {blockhash, lastValidBlockHeight: 1}}),
      getBalance: () => ({value: before}),
      simulateTransaction: () => ({value: {err: simErr, logs: [], accounts: [{lamports: before + (gain ?? rent - 5000)}]}})
    }[body.method]();
    return {ok: true, json: async () => ({jsonrpc: '2.0', id: 1, result})};
  };
  return {calls, fetchImpl};
}
async function call(handler, method, body) {
  const res = {headers: {}, setHeader(name, value) { this.headers[name] = value; }, end(text) { this.body = JSON.parse(text); }};
  await handler({method, headers: {host: 'preview.example'}, url: '/api/actions/clean-copy', body}, res);
  assert.equal(res.headers['Access-Control-Allow-Origin'], '*');
  assert.equal(res.headers['X-Action-Version'], '2.4');
  assert.equal(res.headers['X-Blockchain-Ids'], 'solana:5eykt4UsFv8P8NJdTREpY1vzqKqZKvdpKuc147dw2N9d');
  assert.equal(res.headers['Cache-Control'], 'no-store');
  return res;
}
function shortvec(bytes, at) {
  let value = 0, shift = 0, byte;
  do { byte = bytes[at.i++]; value |= (byte & 0x7f) << shift; shift += 7; } while (byte & 0x80);
  return value;
}
function decodeTx(base64) {
  const bytes = Buffer.from(base64, 'base64'), at = {i: 0};
  const signatures = shortvec(bytes, at); const sigs = bytes.subarray(at.i, at.i += 64 * signatures);
  const header = [...bytes.subarray(at.i, at.i += 3)];
  const keys = Array.from({length: shortvec(bytes, at)}, () => S.base58Encode(bytes.subarray(at.i, at.i += 32)));
  const hash = S.base58Encode(bytes.subarray(at.i, at.i += 32));
  const instructions = Array.from({length: shortvec(bytes, at)}, () => {
    const program = keys[bytes[at.i++]];
    const accounts = Array.from({length: shortvec(bytes, at)}, () => keys[bytes[at.i++]]);
    const size = shortvec(bytes, at), data = [...bytes.subarray(at.i, at.i += size)];
    return {program, accounts, data};
  });
  assert.equal(at.i, bytes.length, 'no trailing bytes');
  return {length: bytes.length, signatures, sigs, header, keys, hash, instructions};
}

test('GET advertises one transaction action with an absolute icon', async () => {
  const res = await call(createHandler({feed, fetchImpl: () => assert.fail('no RPC on GET')}), 'GET');
  assert.equal(res.statusCode, 200);
  assert.equal(res.body.type, 'action');
  assert.match(res.body.icon, /^https:\/\/preview\.example\//);
  assert.match(res.body.description, /2026-12-12 census/);
  assert.match(res.body.description, /never touched/);
  assert.deepEqual(res.body.links.actions, [{type: 'transaction', label: 'Close empty copy accounts', href: '/api/actions/clean-copy'}]);
  assert.equal((await call(createHandler({feed}), 'OPTIONS')).statusCode, 200);
  assert.equal((await call(createHandler({feed}), 'PUT')).statusCode, 405);
});

test('POST rejects a bad account before any RPC call', async () => {
  for (const body of [undefined, {}, {account: 'bad'}, {account: '1'.repeat(31)}, {account: owner + '1'}, '{not json']) {
    const res = await call(createHandler({feed, fetchImpl: () => assert.fail('no RPC')}), 'POST', body);
    assert.equal(res.statusCode, 400); assert.equal(res.body.transaction, undefined);
  }
});

test('POST closes only empty copy accounts, back to the same wallet, after a matching simulation', async () => {
  const mock = rpcMock({lists: {[TOKEN]: [...empty[TOKEN], ...refused[TOKEN]], [TOKEN_2022]: [...empty[TOKEN_2022], ...refused[TOKEN_2022]]},
    gain: RENT * 2 + 2074080 - 5000});
  const res = await call(createHandler({feed, fetchImpl: mock.fetchImpl, upstream: 'https://rpc.example'}), 'POST', JSON.stringify({account: owner}));
  assert.equal(res.statusCode, 200);
  assert.equal(res.body.type, 'transaction');
  const tx = decodeTx(res.body.transaction);
  assert.equal(tx.signatures, 1); assert.ok(tx.sigs.every(byte => byte === 0), 'unsigned');
  assert.deepEqual(tx.header, [1, 0, 3]);
  assert.equal(tx.keys[0], owner, 'the wallet pays and signs');
  assert.equal(tx.hash, blockhash);
  const closes = tx.instructions.slice(0, -1);
  assert.deepEqual(closes.map(ix => ix.accounts[0]).sort(), [key(10), key(11), key(13)].sort());
  for (const ix of closes) {
    assert.deepEqual(ix.data, [9], 'CloseAccount only');
    assert.deepEqual(ix.accounts.slice(1), [owner, owner], 'rent returns to the signing wallet');
  }
  assert.equal(closes.find(ix => ix.accounts[0] === key(13)).program, TOKEN_2022);
  assert.equal(closes.find(ix => ix.accounts[0] === key(10)).program, TOKEN);
  const memo = tx.instructions.at(-1);
  assert.equal(memo.program, MEMO); assert.deepEqual(memo.accounts, []);
  assert.equal(Buffer.from(memo.data).toString(), 'Copycat Census: closed 3 empty copy accounts (feed 2026-12-12)');
  for (const never of [key(12), key(20), key(21), key(22), key(23), key(24), key(25), key(26), plain, listed]) assert.ok(!tx.keys.includes(never), never);
  assert.ok(tx.length <= 1232);
  const sim = mock.calls.find(c => c.body.method === 'simulateTransaction');
  assert.equal(sim.url, 'https://rpc.example');
  assert.equal(sim.body.params[0], res.body.transaction);
  assert.deepEqual(sim.body.params[1], {encoding: 'base64', sigVerify: false, replaceRecentBlockhash: true, commitment: 'confirmed',
    accounts: {encoding: 'base64', addresses: [owner]}});
  for (const text of ['Closes 3 empty token accounts', '$XLM', '$HBAR', '$QRL', '0.006152640 SOL of rent', 'Simulated on mainnet: +0.006147640 SOL',
    '1 copy account still holds tokens and was left alone', 'never burns or moves tokens', 'account frozen', 'another close authority',
    'listed by CoinGecko', 'extension transferFeeAmount', 'extension confidentialTransferAccount']) assert.ok(res.body.message.includes(text), text);
  assert.ok(!res.body.message.includes(plain), 'non-copy accounts are not mentioned');
});

test('nothing to close: 422, no blockhash, no transaction', async () => {
  const mock = rpcMock({lists: refused});
  const res = await call(createHandler({feed, fetchImpl: mock.fetchImpl}), 'POST', {account: owner});
  assert.equal(res.statusCode, 422); assert.equal(res.body.transaction, undefined);
  assert.match(res.body.message, /^No empty token accounts for copy mints from the 2026-12-12 census in this wallet\. Nothing to sign\./);
  assert.match(res.body.message, /still holds tokens/);
  assert.deepEqual(mock.calls.map(c => c.body.method), ['getTokenAccountsByOwner', 'getTokenAccountsByOwner']);
});

test('a failed or mismatched simulation returns nothing to sign', async () => {
  for (const options of [{simErr: {InstructionError: [0, {Custom: 11}]}}, {gain: 1}, {gain: -5000}]) {
    const res = await call(createHandler({feed, fetchImpl: rpcMock(options).fetchImpl}), 'POST', {account: owner});
    assert.equal(res.statusCode, 422); assert.equal(res.body.transaction, undefined);
    assert.match(res.body.message, /Nothing to sign\./);
  }
  const charged = await call(createHandler({feed, fetchImpl: rpcMock({gain: RENT * 2 + 2074080}).fetchImpl}), 'POST', {account: owner});
  assert.equal(charged.statusCode, 200, 'a node that leaves the fee out of the simulated balance still matches');
});

test('RPC failure is a 502 with nothing built', async () => {
  for (const fail of ['getTokenAccountsByOwner', 'getLatestBlockhash', 'simulateTransaction']) {
    const res = await call(createHandler({feed, fetchImpl: rpcMock({fail}).fetchImpl}), 'POST', {account: owner});
    assert.equal(res.statusCode, 502); assert.equal(res.body.transaction, undefined);
  }
});

test('at most 20 closes per transaction; the rest wait for the next run', async () => {
  const many = Array.from({length: 23}, (_, i) => account(key(100 + i), i % 2 ? copyA : copyB, TOKEN));
  const res = await call(createHandler({feed, fetchImpl: rpcMock({lists: {[TOKEN]: many}, gain: RENT * 20 - 5000}).fetchImpl}), 'POST', {account: owner});
  assert.equal(res.statusCode, 200);
  const tx = decodeTx(res.body.transaction);
  assert.equal(tx.instructions.length, 21); assert.ok(tx.length <= 1232, `${tx.length} bytes`);
  assert.match(res.body.message, /3 more after this one confirms: run it again\./);
});

test('buildTransaction refuses duplicate keys and oversize messages', () => {
  assert.throws(() => buildTransaction(owner, [{address: owner, program: TOKEN}], blockhash, 'x'), /Duplicate/);
  const closes = Array.from({length: 40}, (_, i) => ({address: key(200 + i), program: TOKEN}));
  assert.throws(() => buildTransaction(owner, closes, blockhash, 'x'), /too large/);
});
