'use strict';
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const S = require('../census/static/solana.js');
const samples = JSON.parse(fs.readFileSync(`${__dirname}/data/pump_curve_samples.json`, 'utf8'));
const owner = samples.match_166.oldest_tx_fee_payer;
const mint = samples.match_166.mint;

test('base58 preserves leading zeros, real keys and rejects invalid input', () => {
  for (const value of ['1'.repeat(32), S.PUMP, mint, owner]) assert.equal(S.base58Encode(S.publicKey(value)), value);
  assert.deepEqual(S.base58Decode('112'), Uint8Array.from([0, 0, 1]));
  for (const value of ['0', 'O', 'I', 'l', '', '111', 'z'.repeat(200)]) assert.throws(() => S.publicKey(value));
});
test('ed25519 check: identity, basepoint, off-curve PDA and noncanonical y', () => {
  const identity = new Uint8Array(32); identity[0] = 1;
  assert.equal(S.onCurve(identity), true);
  const base = Uint8Array.from([0x58, ...new Array(31).fill(0x66)]);
  assert.equal(S.onCurve(base), true);
  assert.equal(S.onCurve(S.publicKey(samples.match_166.curve_pda)), false);
  assert.equal(S.onCurve(new Uint8Array(32).fill(255)), false);
  assert.equal(S.onCurve(new Uint8Array(31)), false);
});
for (const [name, sample] of Object.entries(samples)) {
  test(`real curve PDA and bump: ${name}`, async () => {
    assert.deepEqual(await S.bondingCurve(sample.mint), {address: sample.curve_pda, bump: sample.bump});
  });
}
test('real 166/206 byte creator fields, mismatch, absent and empty accounts', () => {
  assert.equal(S.curveCreator(samples.match_166.getAccountInfo_result_value), samples.match_166.oldest_tx_fee_payer);
  assert.equal(S.curveCreator(samples.match_206.getAccountInfo_result_value), samples.match_206.oldest_tx_fee_payer);
  assert.equal(S.curveCreator(samples.differs_166.getAccountInfo_result_value), 'BtYF4KAnfLLg6LMNCpmeGHwFiB7WeDvfEQKvydT8hEuf');
  assert.equal(S.curveCreator(samples.differs_206.getAccountInfo_result_value), 'FxeJqyPFWq4jEVSRoffybKLC1bDC5W6LaBUXCfKGNadw');
  assert.equal(S.curveCreator(samples.no_curve.getAccountInfo_result_value), null);
  assert.equal(S.curveCreator(samples.zero_166.getAccountInfo_result_value), null);
  assert.equal(S.curveCreator({...samples.match_166.getAccountInfo_result_value, owner}), null);
  assert.equal(S.curveCreator({owner: S.PUMP, data: ['AAAA', 'base64']}), null);
  assert.equal(S.curveCreator({owner: S.PUMP, data: ['!', 'base64']}), null);
});
function account(program, amount, decimals = 6, address = mint) {
  return {account: {owner: program, data: {parsed: {info: {mint: address, tokenAmount: {amount, decimals}}}}}};
}
test('owner account parsing filters zero balances and preserves exact integer amounts', () => {
  const program = S.TOKEN_PROGRAMS[0];
  const rows = S.parseTokenAccounts({value: [account(program, '0'), account(program, '1'), account(program, '18446744073709551615')]}, program);
  assert.deepEqual(rows.map(row => row.amount), ['1', '18446744073709551615']);
  assert.ok(rows.every(row => row.mint === mint && row.decimals === 6 && row.program === program));
  assert.throws(() => S.parseTokenAccounts({value: null}, program), /Incomplete/);
  assert.throws(() => S.parseTokenAccounts({value: [account(S.PUMP, '1')]}, program), /program/);
  assert.throws(() => S.parseTokenAccounts({value: [account(program, '-1')]}, program), /Invalid/);
});
test('default RPC wallet reads use only the relative same-origin function', async () => {
  const calls = [];
  const accounts = [{mint, amount: '12', decimals: 6, program: S.TOKEN_PROGRAMS[1]}];
  const result = await S.walletAccounts(owner, S.DEFAULT_RPC, async (url, options) => {
    calls.push({url, options}); return {ok: true, json: async () => ({owner, accounts})};
  });
  assert.deepEqual(result, accounts); assert.equal(calls.length, 1);
  assert.equal(calls[0].url, `api/holdings?owner=${owner}`);
  assert.equal(calls[0].options.method, 'GET'); assert.equal(calls[0].options.cache, 'no-store');
  assert.equal(calls[0].options.credentials, 'omit');
});
test('custom RPC wallet reads make only the two owner lookups at that URL', async () => {
  const calls = [];
  const result = await S.walletAccounts(owner, 'https://custom.test/rpc', async (url, options) => {
    const request = JSON.parse(options.body); calls.push({url, request});
    const program = request.params[1].programId;
    return {ok: true, json: async () => ({result: {value: [account(program, '0'), account(program, '7')]}})};
  });
  assert.equal(calls.length, 2); assert.equal(result.length, 2);
  assert.deepEqual(calls.map(call => call.request.params[1].programId), S.TOKEN_PROGRAMS);
  for (const {url, request} of calls) {
    assert.equal(url, 'https://custom.test/rpc'); assert.equal(request.method, 'getTokenAccountsByOwner');
    assert.deepEqual(request.params, [owner, {programId: request.params[1].programId}, {encoding: 'jsonParsed', commitment: 'confirmed'}]);
  }
});
test('missing local function returns the deployment guidance for both 404 and 501', async () => {
  for (const status of [404, 501]) {
    await assert.rejects(S.walletAccounts(owner, S.DEFAULT_RPC, async () => ({ok: false, status})),
      {message: 'Wallet scan needs the deployed site or your own RPC URL.'});
  }
});
test('wallet read failures do not become an empty balance result', async () => {
  await assert.rejects(S.walletAccounts('bad', S.DEFAULT_RPC, async () => assert.fail('Invalid owner fetched')), /32 bytes/);
  await assert.rejects(S.walletAccounts(owner, S.DEFAULT_RPC, async () => ({ok: false, status: 502})), /unavailable/);
  await assert.rejects(S.walletAccounts(owner, S.DEFAULT_RPC, async () => ({ok: true, json: async () => ({owner: mint, accounts: []})})), /Invalid/);
  await assert.rejects(S.walletAccounts(owner, 'https://custom.test', async () => ({ok: true, json: async () => ({error: {}})})), /rejected/);
});
test('a network failure on the holdings function reads plainly, not as a raw error', async () => {
  await assert.rejects(S.walletAccounts(owner, S.DEFAULT_RPC, async () => { throw new TypeError('Failed to fetch'); }),
    {message: 'Wallet holdings unavailable. Try again or use your own RPC URL.'});
});
test('RPC serializes read parameters, preserves archival nulls and hides server echoes', async () => {
  const rpc = S.rpcClient('https://example.test', async (url, options) => {
    assert.equal(url, 'https://example.test');
    const request = JSON.parse(options.body); assert.equal(request.method, 'getTransaction');
    assert.equal(request.params[1].maxSupportedTransactionVersion, 1);
    assert.equal(options.credentials, 'omit');
    return {ok: true, json: async () => ({result: null})};
  });
  assert.equal(await rpc('getTransaction', ['sig', {maxSupportedTransactionVersion: 1}]), null);
  await assert.rejects(S.rpcClient('https://example.test', async () => ({ok: true, json: async () => ({error: {message: 'secret'}})}))('getSlot', []), /rejected/);
  assert.throws(() => S.rpcClient('file:///etc/passwd'), /HTTP/);
  assert.throws(() => S.rpcClient('not a url'), {message: 'That RPC URL is not a valid URL.'});
});
test('a blank or whitespace RPC URL reads the default node', async () => {
  for (const blank of ['', '   ', undefined]) {
    const read = S.rpcClient(blank, async url => { assert.equal(url, S.DEFAULT_RPC); return {ok: true, json: async () => ({result: 7})}; });
    assert.equal(await read('getSlot', []), 7);
  }
  const owner = '11111111111111111111111111111111';
  const result = await S.walletAccounts(owner, '  ', async url => {
    assert.equal(url, `api/holdings?owner=${owner}`); return {ok: true, json: async () => ({owner, accounts: []})};
  });
  assert.deepEqual(result, []);
});
