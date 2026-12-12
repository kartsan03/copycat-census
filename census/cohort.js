#!/usr/bin/env node
/* Dec 7-9 prospective cohort: fresh lookalike launches recorded when first seen, graded 48 h after launch.
   The window, the sample rule and the outcome fields are fixed in docs/audit/cohort_prereg.md before any outcome read.

   poll     every 5 min:  GeckoTerminal's newest Solana pools (keyless); exact-ticker base tokens are read and classified
            with the browser's rules (census/freshness.js). Copies launched inside the window -> sightings.jsonl, "live".
   enroll   after each daily run: lookalikes first listed in that day's feed, launched inside the window, of a name the
            pinned name list tracks; the first PER_DAY by sha256(mint). Each is read live once (latency, and whether the
            browser's verdict agrees with the feed's tier) -> sightings.jsonl, "feed". The feed itself is memo-anchored.
   outcome  hourly: every sighted mint 48 h past its earliest known launch, its pools on GeckoTerminal (keyless): pool
            count, top reserve, 24 h volume, trades and traders. Read once per mint, with its due time, read time and hours
            late -> outcomes.jsonl. Mints whose read window is still open take the read budget first, soonest to close
            first; reads past the window only fill spare capacity.
   report   joins the files into one JSON. A sighting counts only if no feed record shows the token before the window
            (the live sampler dates a token by the pool it saw, which can be newer than the token). The 48-hour table
            takes only reads made within MAX_LATE_HOURS of the due time, to the millisecond: GeckoTerminal's 24 h figures
            are rolling, so a later read measures another stretch of the token's life. Later reads and unread tokens past
            that limit are counted apart (late_excluded, missed). The limit is not in the pre-registration; it was set on 10 Dec.
   One launch time per mint, the earliest known from its sightings and (given --feed) the feed's own record, decides
   eligibility, the outcome schedule and the report's deadlines alike.

     node census/cohort.js poll    --names FILE --dir DIR
     node census/cohort.js enroll  --names FILE --feed data/feed/v1 --dir DIR
     node census/cohort.js outcome --dir DIR [--feed data/feed/v1]
     node census/cohort.js report  --dir DIR --feed data/feed/v1 --prereg docs/audit/cohort_prereg.md --out FILE

   No key is used or read. */
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const M = require('./static/mintcheck.js');
const F = require('./freshness.js');

const WINDOW = {from: '2026-12-07T00:00:00Z', to: '2026-12-09T20:00:00Z'};
const PER_DAY = 100;
const DUE_H = 48;
const MAX_LATE_HOURS = 6;
const MAX_LATE_MS = MAX_LATE_HOURS * 36e5;
const GT_POOLS = 'https://api.geckoterminal.com/api/v2/networks/solana/tokens/';

const inWindow = time => { const t = Date.parse(time); return t >= Date.parse(WINDOW.from) && t <= Date.parse(WINDOW.to); };
// The inclusive cutoff on the exact times: a read counts from its due time to MAX_LATE_HOURS after it, to the
// millisecond. late_h is rounded for display only and never decides.
const inReadWindow = (readMs, dueMs) => Number.isFinite(readMs) && Number.isFinite(dueMs) && readMs >= dueMs && readMs - dueMs <= MAX_LATE_MS;
const lateHours = (readMs, dueMs) => Math.round((readMs - dueMs) / 36e5 * 10) / 10;
const readJsonl = file => fs.existsSync(file)
  ? fs.readFileSync(file, 'utf8').split('\n').filter(line => line.trim()).map(line => JSON.parse(line)) : [];
const append = (file, rows) => { if (rows.length) fs.appendFileSync(file, rows.map(row => JSON.stringify(row)).join('\n') + '\n'); };
const files = dir => ({sightings: path.join(dir, 'sightings.jsonl'), outcomes: path.join(dir, 'outcomes.jsonl'),
  polls: path.join(dir, 'polls.jsonl'), enrolls: path.join(dir, 'enrolls.jsonl')});
const hashes = names => ({rules_sha256: F.sha256(fs.readFileSync(F.RULES)), names_sha256: F.sha256(fs.readFileSync(names))});

async function poll({names, dir, fetcher = globalThis.fetch, now = Date.now, gap = 4000}) {
  const at = now();
  if (at < Date.parse(WINDOW.from) || at > Date.parse(WINDOW.to) + 15 * 60e3) return {skipped: 'outside the window'};
  const out = files(dir);
  const result = await F.sample({names, pages: 4, max: 12, gap, fetcher, now});
  const seen = new Set(readJsonl(out.sightings).filter(row => row.source === 'live').map(row => row.mint));
  const rows = result.rows.filter(row => row.classification === 'copy' && inWindow(row.pool_created_at) && !seen.has(row.mint))
    .map(row => ({mint: row.mint, source: 'live', sighted_at: row.read_at, launch_time: row.pool_created_at,
      anchor: row.anchor, tier: row.tier, lists_coin_links: row.lists_coin_links, rules_sha256: result.rules_sha256,
      names_sha256: result.names_sha256, live: {status: row.status, latency_ms: row.latency_ms, age_s: row.age_s,
        classified_from: row.classified_from}}));
  append(out.sightings, rows);
  const {rows: _, summary, ...head} = result;
  append(out.polls, [{...head, status: summary.status, latency_ms: result.rows.filter(row => ['listed', 'not_listed'].includes(row.status)).map(row => row.latency_ms),
    copies: summary.copies, recorded: rows.length}]);
  return {pools: result.pools_scanned, copies: summary.copies, recorded: rows.length};
}

async function enroll({names, feed, dir, perDay = PER_DAY, fetcher = globalThis.fetch, gap = 6000}) {
  const out = files(dir);
  const latest = JSON.parse(fs.readFileSync(path.join(feed, 'latest.json')));
  const day = latest.snapshot_date;
  if (readJsonl(out.enrolls).some(row => row.feed_date === day)) return {skipped: `feed ${day} already enrolled`};
  const index = JSON.parse(fs.readFileSync(names));
  const tracked = new Set(index.names.map(anchor => anchor.symbol));
  const fullBytes = fs.readFileSync(path.join(feed, 'full.json'));
  // A daily run that is still copying the feed leaves full.json and latest.json out of step: try again next hour.
  if (F.sha256(fullBytes) !== latest.sha256) return {skipped: 'full.json does not hash to latest.json yet'};
  const full = JSON.parse(fullBytes);
  const eligible = full.filter(row => row.tier === 'lookalike' && (row.first_seen_at || '').slice(0, 10) === day
    && inWindow(row.launch_time) && tracked.has(row.anchor));
  const picked = eligible.map(row => [F.sha256(row.mint), row]).sort((a, b) => (a[0] < b[0] ? -1 : 1)).slice(0, perDay)
    .map(([, row]) => row);
  const {rules_sha256, names_sha256} = hashes(names);
  const rows = [];
  for (const row of picked) {
    const clock = process.hrtime.bigint();
    const info = await F.readInfo(row.mint, fetcher, gap);
    const latency = Number((process.hrtime.bigint() - clock) / 1_000_000n) - info.waited_ms;
    const result = info.status === 'listed' ? M.check(row.mint, info.attributes, index) : null;
    const match = result && (result.matches.find(item => item.anchor === row.anchor) || null);
    rows.push({mint: row.mint, source: 'feed', sighted_at: row.first_seen_at, launch_time: row.launch_time, anchor: row.anchor,
      tier: row.tier, lists_coin_links: row.lists_coin_links, feed_date: day, feed_sha256: latest.sha256, rules_sha256,
      names_sha256, live: {status: info.status, latency_ms: latency, classification: match ? match.classification : null,
        tier: match ? match.tier : null, agrees: match ? match.classification === 'copy' && match.tier === row.tier : null}});
    await F.sleep(gap);
  }
  append(out.sightings, rows);
  append(out.enrolls, [{feed_date: day, feed_sha256: latest.sha256, enrolled_at: F.iso(Date.now()), eligible: eligible.length,
    enrolled: rows.length, rules_sha256, names_sha256}]);
  return {feed_date: day, eligible: eligible.length, enrolled: rows.length};
}

// The token's pools 48 h after launch; one read per mint.
function poolState(body) {
  const pools = (body && Array.isArray(body.data) ? body.data : []).map(pool => pool.attributes || {});
  const num = value => (Number.isFinite(Number(value)) ? Number(value) : 0);
  return {pools: pools.length, top_reserve_usd: Math.max(0, ...pools.map(pool => num(pool.reserve_in_usd))),
    volume_h24_usd: pools.reduce((sum, pool) => sum + num(pool.volume_usd?.h24), 0),
    trades_h24: pools.reduce((sum, pool) => sum + num(pool.transactions?.h24?.buys) + num(pool.transactions?.h24?.sells), 0),
    traders_h24_max: Math.max(0, ...pools.map(pool => num(pool.transactions?.h24?.unique_traders)))};
}

// The read order for one run: due mints whose read window is still open first, soonest to close first, so a backlog of
// expired reads never spends the budget an open window needs; expired mints only fill what is left, oldest first.
function readQueue(due, at, limit) {
  const sorted = [...due].sort((a, b) => a.due - b.due), open = item => at - item.due <= MAX_LATE_MS;
  return [...sorted.filter(open), ...sorted.filter(item => !open(item))].slice(0, limit);
}

async function outcome({dir, feed = null, fetcher = globalThis.fetch, now = Date.now, gap = 6000, limit = 60}) {
  const out = files(dir), at = now(), from = Date.parse(WINDOW.from);
  const done = new Set(readJsonl(out.outcomes).map(row => row.mint));
  // Due 48 h after the earliest known launch; a token the feed had before the window is not in the cohort, so not read.
  const {rows: feedRows, known} = feedRecord(feed);
  const launch = earliestLaunch(readJsonl(out.sightings), feedRows), existed = firstKnown(launch, known);
  const due = readQueue([...launch].filter(([mint]) => !done.has(mint) && existed(mint) >= from)
    .map(([mint, t]) => ({mint, due: t + DUE_H * 36e5})).filter(item => item.due <= at), at, limit);
  const rows = [];
  for (const item of due) {
    let response;
    try { response = await fetcher(GT_POOLS + encodeURIComponent(item.mint) + '/pools?page=1', {headers: {Accept: 'application/json'}}); }
    catch (_) { break; }
    if (response.status === 429) break;
    const readAt = now();
    const base = {mint: item.mint, due_at: F.iso(item.due), read_at: F.iso(readAt), late_h: lateHours(readAt, item.due)};
    if (response.status === 404) rows.push({...base, status: 'not_listed', pools: 0, top_reserve_usd: 0, volume_h24_usd: 0, trades_h24: 0, traders_h24_max: 0});
    else if (response.ok) rows.push({...base, status: 'read', ...poolState(await response.json())});
    else break;
    await F.sleep(gap);
  }
  append(out.outcomes, rows);
  return {due: due.length, read: rows.length};
}

// The earliest time each feed mint is known to exist: its launch time and first listing in full.json and, for a mint
// since dropped from the feed, the end of the day whose daily delta first added it (deltas/<date>.json). -> {rows, known}
function feedRecord(feed) {
  const rows = new Map(), known = new Map();
  if (!feed) return {rows, known};
  const note = (mint, time) => { const t = Date.parse(time); if (Number.isFinite(t) && (!known.has(mint) || t < known.get(mint))) known.set(mint, t); };
  const deltas = path.join(feed, 'deltas');
  for (const name of fs.existsSync(deltas) ? fs.readdirSync(deltas).filter(file => file.endsWith('.json')) : []) {
    const delta = JSON.parse(fs.readFileSync(path.join(deltas, name)));
    for (const item of delta.added || []) note(typeof item === 'string' ? item : item.mint, `${delta.snapshot_date}T23:59:59Z`);
  }
  for (const row of JSON.parse(fs.readFileSync(path.join(feed, 'full.json')))) {
    rows.set(row.mint, row); note(row.mint, row.launch_time); note(row.mint, row.first_seen_at);
  }
  return {rows, known};
}

// Each sighted mint's earliest known launch: the launch times its sightings recorded and the feed row's launch_time
// (its earliest pool), resolved once. Launch times only: a first listing carries the daily run's start time, which can
// precede a token launched during that run. The outcome schedule and the report's deadlines both count from it.
function earliestLaunch(sightings, feedRows = new Map()) {
  const earliest = new Map();
  for (const row of sightings) {
    for (const t of [Date.parse(row.launch_time), Date.parse(feedRows.get(row.mint)?.launch_time)]) {
      if (Number.isFinite(t) && (!earliest.has(row.mint) || t < earliest.get(row.mint))) earliest.set(row.mint, t);
    }
  }
  return earliest;
}
// Eligibility: the earliest sign the token existed, its launch or any feed record of it (first listing, the delta that
// first added it). A token that existed before the window is not in the cohort.
const firstKnown = (launch, known) => mint => Math.min(launch.get(mint) ?? Infinity, known.get(mint) ?? Infinity);

const median = values => F.quantile(values, 0.5);
// Interval union of the poll windows, as minutes of launches the live sampler could have seen.
function covered(polls) {
  const spans = polls.filter(row => row.oldest_pool && row.newest_pool)
    .map(row => [Math.max(Date.parse(row.oldest_pool), Date.parse(WINDOW.from)), Math.min(Date.parse(row.newest_pool), Date.parse(WINDOW.to))])
    .filter(([a, b]) => b > a).sort((x, y) => x[0] - y[0]);
  let total = 0, end = -Infinity;
  for (const [a, b] of spans) { if (b > end) { total += b - Math.max(a, end); end = b; } }
  return Math.round(total / 60e3);
}

function outcomeGroup(rows) {
  return {n: rows.length, traded_h24: rows.filter(row => row.trades_h24 > 0).length,
    median_top_reserve_usd: median(rows.map(row => row.top_reserve_usd)), median_trades_h24: median(rows.map(row => row.trades_h24))};
}

function report({dir, feed, prereg, now = Date.now}) {
  const out = files(dir), cut = now(), from = Date.parse(WINDOW.from);
  const recorded = readJsonl(out.sightings), outcomes = new Map(readJsonl(out.outcomes).map(row => [row.mint, row]));
  const polls = readJsonl(out.polls), enrolls = readJsonl(out.enrolls);
  const {rows: feedRows, known} = feedRecord(feed);
  // Eligibility: the earliest launch known from the sightings and the feed. A token the feed had before the window
  // (a live sighting of a newer pool) is left out of the cohort and listed apart.
  const earliest = earliestLaunch(recorded, feedRows), existed = firstKnown(earliest, known);
  const before = row => existed(row.mint) < from;
  // Each sighting carries its mint's earliest known launch, the time its 48-hour deadline counts from.
  const sightings = recorded.filter(row => !before(row)).map(row => ({...row, earliest_launch: F.iso(earliest.get(row.mint))}));
  const excluded = recorded.filter(before).map(row => ({mint: row.mint, source: row.source, sighted_at: row.sighted_at,
    launch_time: row.launch_time, earliest_known: F.iso(existed(row.mint)), reason: 'in the feed before the window'}));
  const live = sightings.filter(row => row.source === 'live'), fed = sightings.filter(row => row.source === 'feed');
  // Later in the feed only when the feed's first listing follows the live sighting.
  const lead = row => Date.parse(feedRows.get(row.mint).first_seen_at) - Date.parse(row.sighted_at);
  const listed = live.filter(row => feedRows.has(row.mint)), liveInFeed = listed.filter(row => lead(row) > 0);
  const reads = [...polls.flatMap(row => row.latency_ms || []), ...fed.filter(row => row.live.status !== 'busy').map(row => row.live.latency_ms)];
  // Due 48 h after the earliest known launch, as outcome() schedules it. Every read keeps its read time; its due time
  // and lateness are restated from that launch (scheduled_due_at keeps a differing time the read was made against),
  // and it is graded on the exact times, never on the rounded late_h.
  const due = new Map([...earliest].map(([mint, t]) => [mint, t + DUE_H * 36e5]));
  const mints = [...new Set(sightings.map(row => row.mint))];
  const read = mints.filter(mint => outcomes.has(mint)).map(mint => {
    const sighting = sightings.find(row => row.mint === mint && row.source === 'feed') || sightings.find(row => row.mint === mint);
    const record = outcomes.get(mint), dueMs = due.get(mint), readMs = Date.parse(record.read_at);
    const timed = Number.isFinite(dueMs) && Number.isFinite(readMs) ? {due_at: F.iso(dueMs), late_h: lateHours(readMs, dueMs)} : {};
    return {...record, ...timed, ...(timed.due_at && record.due_at && timed.due_at !== record.due_at ? {scheduled_due_at: record.due_at} : {}),
      in_window: inReadWindow(readMs, dueMs),
      links: sighting.lists_coin_links === null ? 'not measured' : sighting.lists_coin_links.length ? 'yes' : 'no'};
  });
  const graded = read.filter(row => row.in_window), late = read.filter(row => !row.in_window);
  const unread = mints.filter(mint => !outcomes.has(mint));
  const missed = unread.filter(mint => due.has(mint) && cut > due.get(mint) + MAX_LATE_HOURS * 36e5).length;
  const by = key => outcomeGroup(graded.filter(row => row.links === key));
  return {schema: 'cohort/v1', as_of: F.iso(cut), window: WINDOW, per_day: PER_DAY, due_hours: DUE_H, max_late_hours: MAX_LATE_HOURS,
    prereg_sha256: prereg ? F.sha256(fs.readFileSync(prereg)) : null,
    rules_sha256: [...new Set(recorded.map(row => row.rules_sha256))], names_sha256: [...new Set(recorded.map(row => row.names_sha256))],
    live: {polls: polls.length, pools_scanned: polls.reduce((sum, row) => sum + row.pools_scanned, 0), minutes_covered: covered(polls),
      window_minutes: Math.round((Date.parse(WINDOW.to) - Date.parse(WINDOW.from)) / 60e3), copies_recorded: live.length,
      launched_before_window: excluded.filter(row => row.source === 'live').length,
      age_s: F.spread(live.map(row => row.live.age_s)), later_in_feed: liveInFeed.length, in_feed_before_sighting: listed.length - liveInFeed.length,
      same_tier_in_feed: liveInFeed.filter(row => feedRows.get(row.mint).tier === row.tier).length,
      feed_lead_h: F.spread(liveInFeed.map(row => Math.round(lead(row) / 36e5 * 10) / 10))},
    feed: {enrolls, enrolled: fed.length, live_status: F.count(fed.map(row => row.live), 'status'),
      live_agrees: fed.filter(row => row.live.agrees === true).length, live_disagrees: fed.filter(row => row.live.agrees === false).length},
    lookup_latency_ms: F.spread(reads),
    // Outcomes are per mint (one read each), not per sighting: mints is their denominator.
    outcomes: {max_late_hours: MAX_LATE_HOURS, mints: mints.length, graded: graded.length, late_excluded: late.length, missed, pending: unread.length - missed,
      not_listed: graded.filter(row => row.status === 'not_listed').length, all: outcomeGroup(graded),
      lists_coin_links: {yes: by('yes'), no: by('no'), not_measured: by('not measured')}},
    sightings, graded, late, excluded};
}

async function main(argv) {
  const [command, ...rest] = argv;
  const options = F.args(rest);
  if (options.dir) fs.mkdirSync(options.dir, {recursive: true});
  let result;
  if (command === 'poll') result = await poll({names: options.names, dir: options.dir});
  else if (command === 'enroll') result = await enroll({names: options.names, feed: options.feed, dir: options.dir});
  else if (command === 'outcome') result = await outcome({dir: options.dir, feed: options.feed});
  else if (command === 'report') {
    result = report({dir: options.dir, feed: options.feed, prereg: options.prereg});
    fs.mkdirSync(path.dirname(options.out), {recursive: true});
    fs.writeFileSync(options.out, JSON.stringify(result, null, 1) + '\n');
    const {sightings, graded, late, excluded, ...head} = result;
    result = head;
  } else {
    process.stderr.write('usage: cohort.js poll|enroll|outcome|report (see the header)\n');
    return 2;
  }
  process.stdout.write(`${new Date().toISOString().slice(0, 19)}Z ${command} ${JSON.stringify(result)}\n`);
  return 0;
}

if (require.main === module) main(process.argv.slice(2)).then(code => process.exit(code));
module.exports = {WINDOW, PER_DAY, DUE_H, MAX_LATE_HOURS, inWindow, inReadWindow, poll, enroll, outcome, readQueue, poolState, covered,
  feedRecord, earliestLaunch, report};
