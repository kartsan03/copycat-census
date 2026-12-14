'use strict';
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const R = require('../census/static/receipt.js');
const base = `${__dirname}/data/receipt_feed/`;
const files = (overrides = {}) => async url => {
  const name = url.slice(base.length);
  if (name in overrides) return overrides[name] === null ? {ok: false, status: 404} :
    {ok: true, status: 200, arrayBuffer: async () => Buffer.from(overrides[name])};
  if (!fs.existsSync(url)) return {ok: false, status: 404};
  const bytes = fs.readFileSync(url);
  return {ok: true, status: 200, arrayBuffer: async () => bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength)};
};
const LOOK = '4rE5nBF2gH65JR2AMwXbjFSab3afMZhpg5CuPLZyRwwW', ACCENT = '2aTLqn7j4wtBfoErgkimNnNLo7CvziRN1zB5PKmeDbcv';
const shown = {anchor: 'XLM', tier: 'lookalike', lists_coin_links: ['website', 'x'], first_seen_at: '2026-12-06T00:40:00Z', creator: 'C1'};

test('shard id is the first byte of sha256(mint), as census/receipt.py has it', async () => {
  for (const mint of [LOOK, ACCENT]) assert.ok(fs.existsSync(`${base}shards/${await R.shardOf(mint)}.jsonl`));
});
test('valid row: every hash reaches the root and the shown row matches; memo recorded but not read on chain', async () => {
  const result = await R.verify(LOOK, {base, fetcher: files(), shown});
  assert.equal(result.state, 'valid', result.reasons.join('; '));
  assert.equal(result.root, JSON.parse(fs.readFileSync(base + 'latest.json')).receipt.root);
  assert.equal(result.row.tier, 'lookalike'); assert.equal(result.previous_root, 'ab'.repeat(32));
  assert.equal(result.anchor.state, 'recorded'); assert.equal(result.anchor.signature, 'SIG');
  // Non-ASCII names are hashed as the bytes Python wrote, unknown creator 'unknown' equals null.
  const accent = await R.verify(ACCENT, {base, fetcher: files(), shown: {tier: 'ticker_share', creator: 'unknown'}});
  assert.equal(accent.state, 'valid', accent.reasons.join('; '));
});
test('altered: a changed field on the page, an edited shard line, or a receipt that is not the root', async () => {
  const page = await R.verify(LOOK, {base, fetcher: files(), shown: {...shown, tier: 'ticker_share'}});
  assert.equal(page.state, 'altered'); assert.match(page.reasons.join(), /tier on this page/);
  const edited = await R.verify(LOOK, {base, fetcher: files(), alter: row => ({...row, tier: 'ticker_share'})});
  assert.equal(edited.state, 'altered'); assert.match(edited.reasons.join(), /does not hash to its receipt entry/);
  const receipt = fs.readFileSync(base + 'receipt.json', 'utf8').replace('"rows":3', '"rows":4');
  const forged = await R.verify(LOOK, {base, fetcher: files({'receipt.json': receipt})});
  assert.equal(forged.state, 'altered'); assert.match(forged.reasons.join(), /does not hash to the root/);
});
test('pending anchor without a memo for this root; anchored only when the chain log carries the memo', async () => {
  // The memo log was read and no record carries this root (an older memo without root: does not count).
  const older = JSON.stringify({memo: 'copycat-census feed/v1 2026-12-05 sha256:aa prev:bb', signature: 'OLD', cluster: 'mainnet'}) + '\n';
  const pending = await R.verify(LOOK, {base, fetcher: files({'commitments.jsonl': older})});
  assert.equal(pending.state, 'valid'); assert.equal(pending.anchor.state, 'pending');
  const memo = JSON.parse(fs.readFileSync(base + 'commitments.jsonl', 'utf8')).memo;
  const chain = logs => async (method, params) => {
    assert.equal(method, 'getTransaction'); assert.equal(params[0], 'SIG');
    return {meta: {err: null, logMessages: logs}, transaction: {message: {accountKeys: ['95C75vzaDUPzhX6fuKeVcKA2feSqgaiWq8Jyv2DVTJP4']}}};
  };
  assert.equal((await R.verify(LOOK, {base, fetcher: files(), rpc: chain([`Program log: Memo (len ${memo.length}): "${memo}"`])})).anchor.state, 'anchored');
  assert.equal((await R.verify(LOOK, {base, fetcher: files(), rpc: chain(['Program log: other'])})).anchor.state, 'mismatch');
});
test('absent and unavailable', async () => {
  assert.equal((await R.verify('1'.repeat(44), {base, fetcher: files()})).state, 'absent');
  assert.equal((await R.verify(LOOK, {base, fetcher: files({'latest.json': null})})).state, 'unavailable');
  const old = JSON.stringify({snapshot_date: '2026-12-05', sha256: 'x'});
  assert.equal((await R.verify(LOOK, {base, fetcher: files({'latest.json': old})})).state, 'unavailable');
});

test('a recorded memo for the served root resolves to recorded with its signature, as on the hosted check page', async () => {
  const latest = JSON.parse(fs.readFileSync(base + 'latest.json')), root = latest.receipt.root;
  // The shipped log: older memos without root:, then the day's memo naming this root between other fields.
  const log = [{memo: 'copycat-census feed/v1 2026-12-05 sha256:aa prev:bb', signature: 'OLD', slot: 1, cluster: 'mainnet'},
    {memo: `copycat-census feed/v1 ${latest.snapshot_date} sha256:${latest.sha256} root:${root} prev:none`, signature: 'DAY', slot: 2, cluster: 'mainnet'}];
  const result = await R.verify(LOOK, {base, fetcher: files({'commitments.jsonl': log.map(row => JSON.stringify(row)).join('\n') + '\n'})});
  assert.equal(result.state, 'valid');
  assert.deepEqual(result.anchor, {state: 'recorded', signature: 'DAY', slot: 2, cluster: 'mainnet'});
  // A Solana reader that cannot answer leaves it recorded, never pending.
  const down = await R.verify(LOOK, {base, fetcher: files({'commitments.jsonl': JSON.stringify(log[1]) + '\n'}), rpc: async () => { throw new Error('rpc down'); }});
  assert.equal(down.anchor.state, 'recorded'); assert.equal(down.anchor.signature, 'DAY');
});
test('a memo log that cannot be read is unread, never "Anchor pending", and the receipt itself stays valid', async () => {
  const failures = {missing: files({'commitments.jsonl': null}), garbled: files({'commitments.jsonl': '<!doctype html><title>Login</title>\n'}),
    offline: async url => (url.endsWith('commitments.jsonl') ? Promise.reject(new TypeError('Failed to fetch')) : files()(url))};
  for (const [label, fetcher] of Object.entries(failures)) {
    const result = await R.verify(LOOK, {base, fetcher, shown});
    assert.equal(result.state, 'valid', label); assert.equal(result.row.tier, 'lookalike', label);
    assert.equal(result.anchor.state, 'unread', label); assert.ok(result.anchor.reason, label);
    assert.equal(result.anchor.signature, undefined, label);
  }
  assert.match((await R.verify(LOOK, {base, fetcher: failures.missing})).anchor.reason, /commitments\.jsonl unavailable \(404\)/);
});
test('a late RPC is distinct from a contradictory signer, failed transaction or incorrect memo', async () => {
  const record = JSON.parse(fs.readFileSync(base + 'commitments.jsonl'));
  const check = async (tx, memo = record.memo) => (await R.verify(LOOK, {base,
    fetcher: files({'commitments.jsonl': JSON.stringify({...record, memo})}), rpc: async () => tx})).anchor.state;
  const line = `Program log: Memo (len ${record.memo.length}): "${record.memo}"`;
  const tx = {meta: {err: null, logMessages: [line]}, transaction: {message: {accountKeys: ['wrong']}}};
  assert.equal(await check(tx), 'mismatch');
  assert.equal(await check(null), 'recorded');
  assert.equal(await check(null, record.memo.replace('prev:none', 'prev:wrong')), 'mismatch');
  tx.transaction.message.accountKeys[0] = '95C75vzaDUPzhX6fuKeVcKA2feSqgaiWq8Jyv2DVTJP4';
  tx.meta.err = 'failed';
  assert.equal(await check(tx), 'mismatch');
  // When browser RPC returns null (pruned), server fallback confirms as anchored_server (or mismatch if tampered).
  const serverOk = await R.verify(LOOK, {
    base,
    fetcher: files({'commitments.jsonl': JSON.stringify(record)}),
    rpc: async () => null,
    memoFallback: async () => ({err: null, signer: '95C75vzaDUPzhX6fuKeVcKA2feSqgaiWq8Jyv2DVTJP4', memoLogs: [line]}),
  });
  assert.equal(serverOk.anchor.state, 'anchored_server');
  const serverBad = await R.verify(LOOK, {
    base,
    fetcher: files({'commitments.jsonl': JSON.stringify(record)}),
    rpc: async () => null,
    memoFallback: async () => ({err: null, signer: 'wrong', memoLogs: [line]}),
  });
  assert.equal(serverBad.anchor.state, 'mismatch');
});
test('date and previous root must agree with the receipt', async () => {
  for (const change of [j => j.snapshot_date = '2026-01-01', j => j.receipt.previous_root = 'bad']) {
    const latest = JSON.parse(fs.readFileSync(base + 'latest.json'));
    change(latest);
    const r = await R.verify(LOOK, {base, fetcher: files({'latest.json': JSON.stringify(latest)})});
    assert.equal(r.state, 'altered');
    assert.equal(r.anchor.state, 'unread');
  }
});
