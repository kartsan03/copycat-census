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
  const report = C.report({dir, now: () => at('2026-12-09T04:00:00Z')});
  assert.equal(report.outcomes.graded, 2); assert.equal(report.outcomes.pending, 1);
  assert.deepEqual(report.outcomes.lists_coin_links.yes, {n: 1, traded_h24: 1, median_top_reserve_usd: 1200.5, median_trades_h24: 11});
  assert.equal(report.outcomes.lists_coin_links.no.traded_h24, 0);
  assert.equal(report.feed.live_agrees, 2); assert.deepEqual(report.rules_sha256, ['r']);
});

test('a read 30.2 hours after the due time keeps its read time but stays out of the 48-hour table; missed reads are counted apart', async () => {
  const {dir} = setup();
  const sighting = (mint, launch) => ({mint, source: 'live', sighted_at: launch, launch_time: launch, lists_coin_links: ['website'],
    rules_sha256: 'r', names_sha256: 'n', live: {latency_ms: 100, status: 'listed', age_s: 60}});
  // Late: the shipped cohort's first live sighting, due 9 Dec 02:18:12. Unread: due 9 Dec 03:00, never read. OnTime: read
  // 35 minutes after its due time by an earlier run. Fresh: launched at the window's end, not due at the cut.
  fs.writeFileSync(path.join(dir, 'sightings.jsonl'), [sighting('Late', '2026-12-07T02:18:12Z'), sighting('Unread', '2026-12-07T03:00:00Z'),
    sighting('OnTime', '2026-12-07T05:00:00Z'), sighting('Fresh', '2026-12-09T19:00:00Z')].map(JSON.stringify).join('\n') + '\n');
  fs.writeFileSync(path.join(dir, 'outcomes.jsonl'), JSON.stringify({mint: 'OnTime', due_at: '2026-12-09T05:00:00Z', read_at: '2026-12-09T05:35:00Z',
    late_h: 0.6, status: 'read', pools: 1, top_reserve_usd: 900, volume_h24_usd: 50, trades_h24: 3, traders_h24_max: 2}) + '\n');
  // The 10 Dec 08:30 run reads Late (four trades in its rolling 24 h), then GeckoTerminal is busy before Unread.
  const pools = {data: [{attributes: {reserve_in_usd: '800', volume_usd: {h24: '40'}, transactions: {h24: {buys: 2, sells: 2, unique_traders: 3}}}}]};
  const fetcher = async url => (url.includes('Late') ? {ok: true, status: 200, json: async () => pools} : {ok: false, status: 429});
  assert.deepEqual(await C.outcome({dir, fetcher, gap: 0, now: () => at('2026-12-10T08:30:00Z')}), {due: 2, read: 1});
  const late = fs.readFileSync(path.join(dir, 'outcomes.jsonl'), 'utf8').trim().split('\n').map(JSON.parse).find(row => row.mint === 'Late');
  assert.deepEqual([late.due_at, late.read_at, late.late_h, late.trades_h24], ['2026-12-09T02:18:12Z', '2026-12-10T08:30:00Z', 30.2, 4]);
  const report = C.report({dir, now: () => at('2026-12-10T08:31:00Z')});
  assert.equal(C.MAX_LATE_HOURS, 6); assert.equal(report.max_late_hours, 6); assert.equal(report.outcomes.max_late_hours, 6);
  // Out of window: recorded with its read time and lateness, excluded from every 48-hour figure.
  assert.deepEqual(report.late.map(row => [row.mint, row.read_at, row.late_h, row.in_window]), [['Late', '2026-12-10T08:30:00Z', 30.2, false]]);
  assert.deepEqual(report.graded.map(row => [row.mint, row.read_at, row.late_h, row.in_window]), [['OnTime', '2026-12-09T05:35:00Z', 0.6, true]]);
  assert.deepEqual(report.outcomes.all, {n: 1, traded_h24: 1, median_top_reserve_usd: 900, median_trades_h24: 3});
  assert.deepEqual(report.outcomes.lists_coin_links.yes, report.outcomes.all);
  assert.deepEqual([report.outcomes.graded, report.outcomes.late_excluded, report.outcomes.missed, report.outcomes.pending], [1, 1, 1, 1]);
});

test('a live sighting of a mint the feed had before the window is left out, never a later_in_feed case with a negative lead', () => {
  const {dir} = setup();
  const OPCAT = 'BJL6UgRceGFc5JVtX7EPrVQdCbertqNtyVdAFWyHETCH';
  const feed = path.join(dir, 'feed'); fs.mkdirSync(path.join(feed, 'deltas'), {recursive: true});
  const live = (mint, sighted, launch, anchor = 'QRL') => ({mint, source: 'live', sighted_at: sighted, launch_time: launch, anchor, tier: 'lookalike',
    lists_coin_links: null, rules_sha256: 'r', names_sha256: 'n', live: {latency_ms: 100, status: 'listed', age_s: 60}});
  // OPCAT as shipped: a 7 Dec 02:57:04 pool seen live at 03:00:18, while the 6 Dec census had its 3 Dec 21:46:48 earliest pool
  // and a 5 Dec first listing. New: listed in the feed 14.6 h after the live read. Already: launched in the window, listed
  // before the live read saw a newer pool.
  fs.writeFileSync(path.join(dir, 'sightings.jsonl'), [live(OPCAT, '2026-12-07T03:00:18Z', '2026-12-07T02:57:04Z', 'OPCAT'),
    live('New', '2026-12-07T10:04:00Z', '2026-12-07T10:00:00Z'), live('Already', '2026-12-08T05:00:00Z', '2026-12-08T04:55:00Z')]
    .map(JSON.stringify).join('\n') + '\n');
  fs.writeFileSync(path.join(dir, 'outcomes.jsonl'), JSON.stringify({mint: OPCAT, due_at: '2026-12-09T02:57:04Z', read_at: '2026-12-09T05:00:00Z',
    late_h: 2, status: 'read', pools: 20, top_reserve_usd: 114812, volume_h24_usd: 587576, trades_h24: 8787, traders_h24_max: 1905}) + '\n');
  const row = (mint, launch, first, anchor = 'QRL') => ({mint, anchor, tier: 'lookalike', launch_time: launch, first_seen_at: first});
  const rows = [row(OPCAT, '2026-12-03T21:46:48Z', '2026-12-05T00:40:01Z', 'OPCAT'), row('New', '2026-12-07T10:00:00Z', '2026-12-08T00:40:01Z'),
    row('Already', '2026-12-07T01:00:00Z', '2026-12-08T00:40:01Z')];
  fs.writeFileSync(path.join(feed, 'full.json'), JSON.stringify(rows));
  const check = (report, earliest) => {
    assert.deepEqual(report.sightings.map(item => item.mint), ['New', 'Already']);
    assert.deepEqual(report.excluded.map(item => [item.mint, item.earliest_known]), [[OPCAT, earliest]]);
    assert.equal(report.live.copies_recorded, 2); assert.equal(report.live.launched_before_window, 1);
    assert.equal(report.live.later_in_feed, 1); assert.equal(report.live.in_feed_before_sighting, 1);
    assert.deepEqual(report.live.feed_lead_h, {n: 1, p50: 14.6, p90: 14.6, max: 14.6});
    // Its outcome read is not a cohort outcome either.
    assert.equal(report.graded.length + report.late.length, 0);
  };
  check(C.report({dir, feed, now: () => at('2026-12-08T06:00:00Z')}), '2026-12-03T21:46:48Z');
  // Dropped from a later feed (as on 10 Dec), the daily delta that first added it still dates it before the window.
  fs.writeFileSync(path.join(feed, 'full.json'), JSON.stringify(rows.slice(1)));
  fs.writeFileSync(path.join(feed, 'deltas', '2026-12-05.json'), JSON.stringify({snapshot_date: '2026-12-05', added: [OPCAT], removed: [], changed: []}));
  const dropped = C.report({dir, feed, now: () => at('2026-12-08T06:00:00Z')});
  check(dropped, '2026-12-05T23:59:59Z');
  assert.ok(dropped.live.feed_lead_h.p50 > 0);
});

test('a backlog of expired reads never takes the read budget from mints whose 6-hour read window is still open', async () => {
  const {dir} = setup();
  const sighting = (mint, launch) => ({mint, source: 'feed', launch_time: launch, lists_coin_links: [], rules_sha256: 'r', names_sha256: 'n',
    live: {latency_ms: 100, status: 'listed', agrees: true}});
  // At 9 Dec 12:00: four mints due 9 Dec 00:00–03:00 (over 6 h overdue, expired) listed first, then three still open,
  // due 07:00, 06:00 (exactly 6 h, the last open minute) and 11:59.
  fs.writeFileSync(path.join(dir, 'sightings.jsonl'), [sighting('Exp0', '2026-12-07T00:00:00Z'), sighting('Exp1', '2026-12-07T01:00:00Z'),
    sighting('Exp2', '2026-12-07T02:00:00Z'), sighting('Exp3', '2026-12-07T03:00:00Z'), sighting('Open7', '2026-12-07T07:00:00Z'),
    sighting('Open6', '2026-12-07T06:00:00Z'), sighting('Open1159', '2026-12-07T11:59:00Z')].map(JSON.stringify).join('\n') + '\n');
  const asked = [], pools = {data: [{attributes: {reserve_in_usd: '50', volume_usd: {h24: '5'}, transactions: {h24: {buys: 1, sells: 1, unique_traders: 2}}}}]};
  const fetcher = async url => { asked.push(decodeURIComponent(url.split('/tokens/')[1].split('/')[0])); return {ok: true, status: 200, json: async () => pools}; };
  // Budget of 3: all three open windows, soonest to close first; no expired read.
  assert.deepEqual(await C.outcome({dir, fetcher, gap: 0, limit: 3, now: () => at('2026-12-09T12:00:00Z')}), {due: 3, read: 3});
  assert.deepEqual(asked, ['Open6', 'Open7', 'Open1159']);
  // Spare capacity goes to the expired backlog, oldest first.
  assert.deepEqual(await C.outcome({dir, fetcher, gap: 0, limit: 2, now: () => at('2026-12-09T12:00:00Z')}), {due: 2, read: 2});
  assert.deepEqual(asked.slice(3), ['Exp0', 'Exp1']);
  const report = C.report({dir, now: () => at('2026-12-09T12:01:00Z')});
  assert.deepEqual(report.graded.map(row => row.mint).sort(), ['Open1159', 'Open6', 'Open7']);
  assert.deepEqual(report.late.map(row => row.mint).sort(), ['Exp0', 'Exp1']);
  // The queue alone: open first even when the expired backlog alone fills the limit.
  const due = [0, 1, 2, 3, 6, 7, 11.98].map(h => ({mint: `h${h}`, due: at('2026-12-09T00:00:00Z') + h * 36e5}));
  assert.deepEqual(C.readQueue(due, at('2026-12-09T12:00:00Z'), 4).map(item => item.mint), ['h6', 'h7', 'h11.98', 'h0']);
});

test('the 6-hour read window is cut on exact times: 06:00:00 after a 00:00:00 deadline is graded, 06:02:00 is late though both round to 6 h', async () => {
  const {dir} = setup();
  const sighting = mint => ({mint, source: 'live', sighted_at: '2026-12-07T00:01:00Z', launch_time: '2026-12-07T00:00:00Z',
    lists_coin_links: ['website'], rules_sha256: 'r', names_sha256: 'n', live: {latency_ms: 100, status: 'listed', age_s: 60}});
  fs.writeFileSync(path.join(dir, 'sightings.jsonl'), [sighting('OnTime'), sighting('Edge')].map(JSON.stringify).join('\n') + '\n');
  const pools = {data: [{attributes: {reserve_in_usd: '70', volume_usd: {h24: '9'}, transactions: {h24: {buys: 2, sells: 1, unique_traders: 2}}}}]};
  const fetcher = async () => ({ok: true, status: 200, json: async () => pools});
  // Both due 9 Dec 00:00:00. One run reads OnTime at 06:00:00, the next reads Edge at 06:02:00.
  assert.deepEqual(await C.outcome({dir, fetcher, gap: 0, limit: 1, now: () => at('2026-12-09T06:00:00Z')}), {due: 1, read: 1});
  assert.deepEqual(await C.outcome({dir, fetcher, gap: 0, limit: 1, now: () => at('2026-12-09T06:02:00Z')}), {due: 1, read: 1});
  const rows = fs.readFileSync(path.join(dir, 'outcomes.jsonl'), 'utf8').trim().split('\n').map(JSON.parse);
  assert.deepEqual(rows.map(row => [row.mint, row.due_at, row.read_at, row.late_h]),
    [['OnTime', '2026-12-09T00:00:00Z', '2026-12-09T06:00:00Z', 6], ['Edge', '2026-12-09T00:00:00Z', '2026-12-09T06:02:00Z', 6]]);
  const report = C.report({dir, now: () => at('2026-12-09T07:00:00Z')});
  // late_h is display only: 6.03 h shows as 6 but the read is outside the window.
  assert.deepEqual(report.graded.map(row => [row.mint, row.late_h, row.in_window]), [['OnTime', 6, true]]);
  assert.deepEqual(report.late.map(row => [row.mint, row.late_h, row.in_window]), [['Edge', 6, false]]);
  assert.deepEqual([report.outcomes.graded, report.outcomes.late_excluded], [1, 1]);
  assert.equal(C.inReadWindow(at('2026-12-09T06:00:00Z'), at('2026-12-09T00:00:00Z')), true);
  assert.equal(C.inReadWindow(at('2026-12-09T06:00:00.001Z'), at('2026-12-09T00:00:00Z')), false);
  assert.equal(C.inReadWindow(at('2026-12-08T23:59:59Z'), at('2026-12-09T00:00:00Z')), false);
});

test('a mint whose feed record has an earlier launch than its sighting falls due 48 h after that earlier launch', async () => {
  const {dir} = setup();
  const feed = path.join(dir, 'feed'); fs.mkdirSync(feed);
  const live = (mint, launch) => ({mint, source: 'live', sighted_at: launch, launch_time: launch, anchor: 'QRL', tier: 'lookalike',
    lists_coin_links: null, rules_sha256: 'r', names_sha256: 'n', live: {latency_ms: 100, status: 'listed', age_s: 60}});
  const fed = (mint, launch) => ({...live(mint, launch), source: 'feed', sighted_at: '2026-12-08T00:45:00Z', lists_coin_links: [],
    live: {latency_ms: 200, status: 'listed', agrees: true}});
  // Older: as shipped for BtZP…, the feed's earliest pool 7 Dec 19:43:21, the live sighting a newer pool at 20:03:05.
  // Twice: seen live and enrolled from the feed, one mint. RunStart: the feed's first listing (the run's 00:40:01 start)
  // precedes its launch, which must not move its deadline. Before: the feed had it before the window; never read.
  fs.writeFileSync(path.join(dir, 'sightings.jsonl'), [live('Older', '2026-12-07T20:03:05Z'), live('Twice', '2026-12-07T21:00:00Z'),
    fed('Twice', '2026-12-07T21:00:00Z'), live('RunStart', '2026-12-08T00:45:00Z'), live('Before', '2026-12-07T05:00:00Z')]
    .map(JSON.stringify).join('\n') + '\n');
  const row = (mint, launch, first) => ({mint, anchor: 'QRL', tier: 'lookalike', launch_time: launch, first_seen_at: first});
  fs.writeFileSync(path.join(feed, 'full.json'), JSON.stringify([row('Older', '2026-12-07T19:43:21Z', '2026-12-08T00:40:01Z'),
    row('Twice', '2026-12-07T21:00:00Z', '2026-12-08T00:40:01Z'), row('RunStart', '2026-12-08T00:45:00Z', '2026-12-08T00:40:01Z'),
    row('Before', '2026-12-06T22:00:00Z', '2026-12-07T00:40:01Z')]));
  const pools = {data: [{attributes: {reserve_in_usd: '30', volume_usd: {h24: '3'}, transactions: {h24: {buys: 1, sells: 0, unique_traders: 1}}}}]};
  const asked = [], fetcher = async url => { asked.push(decodeURIComponent(url.split('/tokens/')[1].split('/')[0])); return {ok: true, status: 200, json: async () => pools}; };
  // 9 Dec 19:50: due from the feed's 19:43:21 launch, 20 minutes before the sighting's own time would make it due.
  assert.deepEqual(await C.outcome({dir, feed, fetcher, gap: 0, now: () => at('2026-12-09T19:50:00Z')}), {due: 1, read: 1});
  assert.deepEqual(asked, ['Older']);
  assert.deepEqual(await C.outcome({dir, feed, fetcher, gap: 0, now: () => at('2026-12-10T00:46:00Z')}), {due: 2, read: 2});
  assert.deepEqual(asked.slice(1), ['Twice', 'RunStart']);
  const rows = fs.readFileSync(path.join(dir, 'outcomes.jsonl'), 'utf8').trim().split('\n').map(JSON.parse);
  assert.deepEqual(rows.map(item => [item.mint, item.due_at]), [['Older', '2026-12-09T19:43:21Z'], ['Twice', '2026-12-09T21:00:00Z'],
    ['RunStart', '2026-12-10T00:45:00Z']]);
  const report = C.report({dir, feed, now: () => at('2026-12-10T01:00:00Z')});
  assert.deepEqual(report.sightings.map(item => [item.mint, item.earliest_launch]), [['Older', '2026-12-07T19:43:21Z'],
    ['Twice', '2026-12-07T21:00:00Z'], ['Twice', '2026-12-07T21:00:00Z'], ['RunStart', '2026-12-08T00:45:00Z']]);
  assert.deepEqual(report.excluded.map(item => item.mint), ['Before']);
  assert.deepEqual(report.graded.map(item => [item.mint, item.due_at, item.late_h]), [['Older', '2026-12-09T19:43:21Z', 0.1],
    ['Twice', '2026-12-09T21:00:00Z', 3.8], ['RunStart', '2026-12-10T00:45:00Z', 0]]);
  // Four sightings, three mints: outcomes count mints.
  assert.equal(report.outcomes.mints, 3); assert.equal(report.outcomes.graded, 3); assert.equal(report.outcomes.pending, 0);
  // A read scheduled from the sighting's newer time (no feed given) is restated against the earlier launch.
  fs.writeFileSync(path.join(dir, 'outcomes.jsonl'), JSON.stringify({mint: 'Older', due_at: '2026-12-09T20:03:05Z', read_at: '2026-12-10T02:00:00Z',
    late_h: 6, status: 'read', pools: 1, top_reserve_usd: 30, volume_h24_usd: 3, trades_h24: 1, traders_h24_max: 1}) + '\n');
  const restated = C.report({dir, feed, now: () => at('2026-12-10T03:00:00Z')});
  assert.deepEqual(restated.late.map(item => [item.mint, item.due_at, item.scheduled_due_at, item.late_h, item.in_window]),
    [['Older', '2026-12-09T19:43:21Z', '2026-12-09T20:03:05Z', 6.3, false]]);
});
