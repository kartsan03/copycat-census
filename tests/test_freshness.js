'use strict';
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const F = require('../census/freshness.js');

const COPY = 'Copy1111111111111111111111111111111111pump', OFFICIAL = 'Official11111111111111111111111111111111111';
const index = {snapshot_date: '2026-12-06', hand_labels: [], names: [{symbol: 'QRL', name: 'Quantum Resistant Ledger',
  official_mints: [], coin_ids: ['quantum-resistant-ledger'], trending_mints: [], links: {homes: ['theqrl.org'], x: ['qrledger'], telegram: []}}]};
const pool = (mint, created, symbol) => ({attributes: {pool_created_at: created}, relationships: {base_token: {data: {id: `solana_${mint}`}}, dex: {data: {id: 'pump-fun'}}}});
const token = (mint, symbol, name) => ({id: `solana_${mint}`, type: 'token', attributes: {address: mint, symbol, name}});
const page = {data: [pool(COPY, '2026-12-07T01:00:00Z'), pool(COPY, '2026-12-07T00:59:00Z'), pool(OFFICIAL, '2026-12-07T00:58:00Z'), pool('Other', '2026-12-07T00:57:00Z')],
  included: [token(COPY, 'QRL', 'Quantum Resistant Ledger'), token(OFFICIAL, '$qrl', 'QRL'), token('Other', 'QRLX', 'Near')]};

test('candidates keep exact-symbol base tokens once, with their oldest pool; near symbols are not read', () => {
  const found = F.candidates([page], index);
  assert.deepEqual(found.map(item => item.mint), [COPY, OFFICIAL]);
  assert.equal(found[0].created, Date.parse('2026-12-07T00:59:00Z'));
});

test('sample times the browser read and classifies it with the census rules; grade joins a later feed', async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'fresh-'));
  const names = path.join(dir, 'check_names.json'); fs.writeFileSync(names, JSON.stringify(index));
  const calls = [];
  const fetcher = async url => {
    calls.push(url);
    if (url.includes('new_pools?page=1')) return {ok: true, status: 200, json: async () => page};
    if (url.includes('new_pools')) return {ok: true, status: 200, json: async () => ({data: []})};
    if (url.includes(COPY)) return {ok: true, status: 200, json: async () => ({data: {attributes: {address: COPY, symbol: 'QRL',
      name: 'Quantum Resistant Ledger', websites: ['https://www.theqrl.org/'], gt_score: 21.5}}})};
    return {ok: false, status: 404};
  };
  let clock = Date.parse('2026-12-07T01:05:00Z');
  const result = await F.sample({names, pages: 2, max: 5, gap: 0, fetcher, now: () => (clock += 1000)});
  assert.equal(result.pools_scanned, 4); assert.equal(result.pages_read, 2); assert.equal(result.candidates, 2);
  assert.equal(calls.filter(url => url.includes('/info')).length, 2);
  const copy = result.rows.find(row => row.mint === COPY);
  assert.equal(copy.status, 'listed'); assert.equal(copy.classification, 'copy'); assert.equal(copy.tier, 'lookalike');
  assert.deepEqual(copy.lists_coin_links, ['website']); assert.equal(copy.age_s, 362);
  assert.equal(result.rows.find(row => row.mint === OFFICIAL).status, 'not_listed');
  // No token info: the pool list's token fields still classify it, and its links stay unknown.
  const unread = result.rows.find(row => row.mint === OFFICIAL);
  assert.equal(unread.classified_from, 'pool list'); assert.equal(unread.classification, 'copy'); assert.equal(unread.lists_coin_links, null);
  assert.equal(copy.classified_from, 'token info');
  assert.deepEqual(result.summary.status, {listed: 1, not_listed: 1});
  assert.equal(result.summary.copies_with_coin_links, 1);
  assert.match(result.rules_sha256, /^[0-9a-f]{64}$/);
  const graded = F.grade([result], [{mint: COPY, anchor: 'QRL', tier: 'lookalike', first_seen_at: '2026-12-08T00:40:01Z'}]);
  assert.equal(graded.live_copies, 2); assert.equal(graded.in_feed, 1); assert.equal(graded.same_name, 1); assert.equal(graded.same_tier, 1);
  assert.equal(graded.rows.find(row => row.mint === COPY).lead_h, 23.6);
  assert.equal(F.grade([result], []).in_feed, 0);
});

test('a busy token-info read is retried after a pause before it counts as busy', async () => {
  let calls = 0;
  const busyTwice = async () => (++calls <= 2 ? {ok: false, status: 429}
    : {ok: true, status: 200, json: async () => ({data: {attributes: {address: 'Mint1', symbol: 'QRL', name: 'QRL'}}})});
  const info = await F.readInfo('Mint1', busyTwice, 0);
  assert.equal(info.status, 'listed'); assert.equal(calls, 3);
  let failures = 0;
  const failOnce = async () => (++failures === 1 ? {ok: false, status: 502}
    : {ok: true, status: 200, json: async () => ({data: {attributes: {address: 'Mint1', symbol: 'QRL', name: 'QRL'}}})});
  assert.equal((await F.readInfo('Mint1', failOnce, 0)).status, 'listed'); assert.equal(failures, 2);
  calls = -10;
  assert.equal((await F.readInfo('Mint1', busyTwice, 0, 3)).status, 'busy');
});
