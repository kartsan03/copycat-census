'use strict';
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const C = require('../census/cohort.js');

const index = {snapshot_date: '2026-12-06', hand_labels: [], names: [{symbol: 'QRL', name: 'Quantum Resistant Ledger',
  official_mints: [], coin_ids: [], trending_mints: [], links: {homes: ['theqrl.org'], x: [], telegram: []}}]};
const info = (mint, symbol, name, websites = []) => ({ok: true, status: 200, json: async () => ({data: {attributes: {address: mint, symbol, name, websites}}})});
const at = iso => Date.parse(iso);

function setup() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'cohort-'));
  const names = path.join(dir, 'names.json'); fs.writeFileSync(names, JSON.stringify(index));
  return {dir, names};
}

test('poll records copies launched inside the window once, with the rules hash, and logs the pool time span', async () => {
  const {dir, names} = setup();
  const LIVE = 'Live11111111111111111111111111111111111pump', OLD = 'Old111111111111111111111111111111111111pump';
  const page = {data: [{attributes: {pool_created_at: '2026-12-07T10:00:00Z'}, relationships: {base_token: {data: {id: 'solana_' + LIVE}}}},
    {attributes: {pool_created_at: '2026-12-06T23:50:00Z'}, relationships: {base_token: {data: {id: 'solana_' + OLD}}}}],
    included: [{id: 'solana_' + LIVE, type: 'token', attributes: {address: LIVE, symbol: 'QRL'}},
      {id: 'solana_' + OLD, type: 'token', attributes: {address: OLD, symbol: 'QRL'}}]};
  const fetcher = async url => url.includes('new_pools?page=1') ? {ok: true, status: 200, json: async () => page}
    : url.includes('new_pools') ? {ok: true, status: 200, json: async () => ({data: []})}
    : info(url.includes(LIVE) ? LIVE : OLD, 'QRL', 'Quantum Resistant Ledger', ['theqrl.org']);
  let clock = at('2026-12-07T10:05:00Z');
  const now = () => (clock += 1000);
  assert.deepEqual(await C.poll({names, dir, fetcher, gap: 0, now: () => at('2026-12-06T12:00:00Z')}), {skipped: 'outside the window'});
  assert.equal((await C.poll({names, dir, fetcher, gap: 0, now})).recorded, 1);
  assert.equal((await C.poll({names, dir, fetcher, gap: 0, now})).recorded, 0);
  const rows = fs.readFileSync(path.join(dir, 'sightings.jsonl'), 'utf8').trim().split('\n').map(JSON.parse);
  assert.equal(rows.length, 1);
  assert.equal(rows[0].mint, LIVE); assert.equal(rows[0].tier, 'lookalike'); assert.deepEqual(rows[0].lists_coin_links, ['website']);
  assert.match(rows[0].rules_sha256, /^[0-9a-f]{64}$/);
  const polls = fs.readFileSync(path.join(dir, 'polls.jsonl'), 'utf8').trim().split('\n').map(JSON.parse);
  assert.equal(polls[0].oldest_pool, '2026-12-06T23:50:00Z'); assert.equal(polls[0].newest_pool, '2026-12-07T10:00:00Z');
  assert.equal(C.covered(polls), 600);
});

test('enroll takes window lookalikes first listed in that feed, of tracked names, in sha256(mint) order, once per feed', async () => {
  const {dir, names} = setup();
  const feed = path.join(dir, 'feed'); fs.mkdirSync(feed);
  const row = (mint, extra = {}) => ({mint, anchor: 'QRL', tier: 'lookalike', first_seen_at: '2026-12-08T00:40:01Z',
    launch_time: '2026-12-07T12:00:00Z', lists_coin_links: [], ...extra});
  const fullText = JSON.stringify([row('A1'), row('A2'), row('A3'), row('Share', {tier: 'ticker_share'}),
    row('Early', {launch_time: '2026-12-06T22:00:00Z'}), row('Seen', {first_seen_at: '2026-12-07T00:40:01Z'}), row('Other', {anchor: 'XYZ'})]);
  const sha = require('node:crypto').createHash('sha256').update(fullText).digest('hex');
  fs.writeFileSync(path.join(feed, 'full.json'), fullText);
  fs.writeFileSync(path.join(feed, 'latest.json'), JSON.stringify({snapshot_date: '2026-12-08', sha256: 'f'.repeat(64)}));
  assert.match(JSON.stringify(await C.enroll({names, feed, dir, perDay: 2, fetcher: null, gap: 0})), /does not hash/);
  assert.equal(fs.existsSync(path.join(dir, 'enrolls.jsonl')), false);
  fs.writeFileSync(path.join(feed, 'latest.json'), JSON.stringify({snapshot_date: '2026-12-08', sha256: sha}));
  const fetcher = async url => url.includes('A1') ? info('A1', 'QRL', 'QRL') : url.includes('A2') ? info('A2', 'QRL', 'Other name')
    : {ok: false, status: 404};
  const result = await C.enroll({names, feed, dir, perDay: 2, fetcher, gap: 0});
  assert.deepEqual(result, {feed_date: '2026-12-08', eligible: 3, enrolled: 2});
  const rows = fs.readFileSync(path.join(dir, 'sightings.jsonl'), 'utf8').trim().split('\n').map(JSON.parse);
  const crypto = require('node:crypto');
  const order = ['A1', 'A2', 'A3'].sort((a, b) => (crypto.createHash('sha256').update(a).digest('hex') < crypto.createHash('sha256').update(b).digest('hex') ? -1 : 1));
  assert.deepEqual(rows.map(item => item.mint), order.slice(0, 2));
  for (const item of rows) {
    assert.equal(item.source, 'feed'); assert.equal(item.feed_sha256, sha);
    if (item.mint === 'A1') assert.equal(item.live.agrees, true);
    if (item.mint === 'A2') { assert.equal(item.live.tier, 'ticker_share'); assert.equal(item.live.agrees, false); }
    if (item.mint === 'A3') { assert.equal(item.live.status, 'not_listed'); assert.equal(item.live.agrees, null); }
  }
  assert.match(JSON.stringify(await C.enroll({names, feed, dir, perDay: 2, fetcher, gap: 0})), /already enrolled/);
});

test('outcome reads each mint once, only 48 h after launch; the report splits outcomes by coin links', async () => {
  const {dir} = setup();
  fs.writeFileSync(path.join(dir, 'sightings.jsonl'), [
    {mint: 'Due', source: 'feed', launch_time: '2026-12-07T01:00:00Z', lists_coin_links: ['website'], rules_sha256: 'r', names_sha256: 'n', live: {latency_ms: 300, status: 'listed', agrees: true}},
    {mint: 'Gone', source: 'feed', launch_time: '2026-12-07T02:00:00Z', lists_coin_links: [], rules_sha256: 'r', names_sha256: 'n', live: {latency_ms: 200, status: 'listed', agrees: true}},
    {mint: 'Later', source: 'live', launch_time: '2026-12-08T09:00:00Z', lists_coin_links: null, rules_sha256: 'r', names_sha256: 'n', live: {latency_ms: 100, status: 'listed', age_s: 60}},
  ].map(JSON.stringify).join('\n') + '\n');
  const pools = {data: [{attributes: {reserve_in_usd: '1200.5', volume_usd: {h24: '300'}, transactions: {h24: {buys: 4, sells: 6, unique_traders: 7}}}},
    {attributes: {reserve_in_usd: '10', volume_usd: {h24: '5'}, transactions: {h24: {buys: 1, sells: 0, unique_traders: 1}}}}]};
  const fetcher = async url => url.includes('Due') ? {ok: true, status: 200, json: async () => pools} : {ok: false, status: 404};
  const result = await C.outcome({dir, fetcher, gap: 0, now: () => at('2026-12-09T03:00:00Z')});
  assert.deepEqual(result, {due: 2, read: 2});
  assert.deepEqual(await C.outcome({dir, fetcher, gap: 0, now: () => at('2026-12-09T04:00:00Z')}), {due: 0, read: 0});
  const rows = fs.readFileSync(path.join(dir, 'outcomes.jsonl'), 'utf8').trim().split('\n').map(JSON.parse);
  const due = rows.find(row => row.mint === 'Due');
  assert.deepEqual([due.pools, due.top_reserve_usd, due.volume_h24_usd, due.trades_h24, due.traders_h24_max, due.late_h], [2, 1200.5, 305, 11, 7, 2]);
  assert.equal(rows.find(row => row.mint === 'Gone').status, 'not_listed');
  const report = C.report({dir});
  assert.equal(report.outcomes.graded, 2); assert.equal(report.outcomes.pending, 1);
  assert.deepEqual(report.outcomes.lists_coin_links.yes, {n: 1, traded_h24: 1, median_top_reserve_usd: 1200.5, median_trades_h24: 11});
  assert.equal(report.outcomes.lists_coin_links.no.traded_h24, 0);
  assert.equal(report.feed.live_agrees, 2); assert.deepEqual(report.rules_sha256, ['r']);
});
