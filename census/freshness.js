#!/usr/bin/env node
/* Fresh-mint lookup, measured: how fast and how often the site's live check (census/static/mintcheck.js, the same
   code the browser runs) answers for tokens minutes old, before any daily feed can list them.

   sample: read GeckoTerminal's newest Solana pools (keyless), keep base tokens whose symbol equals a tracked name's
           (the census copy rule), read each one's token info the way the browser does, time it and classify it.
   grade:  join sample files with a later feed (data/feed/v1/full.json): was the mint in the feed, under the same
           name and tier, and how many hours after the live read did the feed first list it.

     node census/freshness.js sample --names <site>/data/check_names.json --out docs/audit/fresh/<stamp>.json
     node census/freshness.js grade --feed data/feed/v1/full.json --out docs/audit/fresh_lookup.json <sample.json ...>

   No key is used or read. Calls are spaced (keyless GeckoTerminal allows about 30 a minute). */
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const M = require('./static/mintcheck.js');

const NEW_POOLS = 'https://api.geckoterminal.com/api/v2/networks/solana/new_pools';
const RULES = path.join(__dirname, 'static', 'mintcheck.js');
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
const sha256 = bytes => crypto.createHash('sha256').update(bytes).digest('hex');
const iso = ms => new Date(ms).toISOString().replace(/\.\d{3}Z$/, 'Z');

function quantile(values, q) {
  const sorted = values.filter(Number.isFinite).sort((a, b) => a - b);
  if (!sorted.length) return null;
  return sorted[Math.min(sorted.length - 1, Math.floor(q * sorted.length))];
}
const spread = values => ({n: values.filter(Number.isFinite).length, p50: quantile(values, 0.5), p90: quantile(values, 0.9),
  max: quantile(values, 1)});
function count(rows, key) {
  const out = {};
  for (const row of rows) out[row[key] ?? 'none'] = (out[row[key] ?? 'none'] || 0) + 1;
  return out;
}

async function getJSON(url, fetcher, gap) {
  for (let attempt = 0; attempt < 2; attempt++) {
    let response;
    try { response = await fetcher(url, {headers: {Accept: 'application/json'}}); } catch (_) { return null; }
    if (response.status === 429 && attempt === 0) { await sleep(gap * 15); continue; }
    if (!response.ok) return null;
    try { return await response.json(); } catch (_) { return null; }
  }
  return null;
}

// Base tokens of the newest pools whose symbol equals a tracked name's symbol, oldest pool per mint.
function candidates(pages, index) {
  const symbols = new Set(index.names.map(anchor => M.normalize(anchor.symbol)).filter(Boolean));
  const found = new Map();
  for (const page of pages) {
    const tokens = new Map((page.included || []).filter(item => item.type === 'token').map(item => [item.id, item.attributes || {}]));
    for (const pool of page.data || []) {
      const token = tokens.get(pool.relationships?.base_token?.data?.id);
      if (!token || !token.address || !symbols.has(M.normalize(token.symbol))) continue;
      const created = Date.parse(pool.attributes?.pool_created_at);
      const known = found.get(token.address);
      if (known && known.created <= created) continue;
      found.set(token.address, {mint: token.address, created, dex: pool.relationships?.dex?.data?.id || null, token});
    }
  }
  return [...found.values()].sort((a, b) => b.created - a.created);
}

// The keyless API answers "busy" (429) after a few quick calls, and now and then a server error: wait and try again.
async function readInfo(mint, fetcher, gap, tries = 3) {
  let info = {status: 'busy'}, waited = 0;
  for (let attempt = 0; attempt < tries; attempt++) {
    info = await M.readInfo(mint, fetcher);
    if (info.status !== 'busy' && info.status !== 'error') break;
    await sleep(gap * 5); waited += gap * 5;
  }
  return {...info, waited_ms: waited};
}

async function sample({names, pages = 4, max = 12, gap = 4000, fetcher = globalThis.fetch, now = Date.now} = {}) {
  const namesBytes = fs.readFileSync(names);
  const index = JSON.parse(namesBytes);
  const started = now();
  const bodies = [];
  let pools = 0;
  for (let page = 1; page <= pages; page++) {
    const body = await getJSON(`${NEW_POOLS}?page=${page}&include=base_token`, fetcher, gap);
    if (!body) break;
    bodies.push(body); pools += (body.data || []).length;
    await sleep(gap);
  }
  const created = bodies.flatMap(body => (body.data || []).map(pool => Date.parse(pool.attributes?.pool_created_at)))
    .filter(Number.isFinite);
  const picked = candidates(bodies, index);
  const rows = [];
  for (const item of picked.slice(0, max)) {
    const readAt = now();
    const clock = process.hrtime.bigint();
    const info = await readInfo(item.mint, fetcher, gap);
    const ms = Number((process.hrtime.bigint() - clock) / 1_000_000n) - info.waited_ms;
    // Without a token-info read, the pool list's own token fields (name, ticker, CoinGecko id) still classify the token;
    // only its links stay unknown.
    const fallback = info.status !== 'listed' && item.token ? {...item.token, address: item.mint, websites: []} : null;
    const result = info.status === 'listed' ? M.check(item.mint, info.attributes, index) : fallback ? M.check(item.mint, fallback, index) : null;
    const found = result && result.matches[0];
    const match = found && fallback ? {...found, lists_coin_links: null} : found;
    rows.push({mint: item.mint, dex: item.dex, pool_created_at: Number.isFinite(item.created) ? iso(item.created) : null,
      read_at: iso(readAt), age_s: Number.isFinite(item.created) ? Math.round((readAt - item.created) / 1000) : null,
      latency_ms: ms, retried_ms: info.waited_ms, status: info.status, classified_from: result ? (fallback ? 'pool list' : 'token info') : null, anchor: match ? match.anchor : null, classification: match ? match.classification : null,
      tier: match ? match.tier : null, lists_coin_links: match ? match.lists_coin_links : null,
      gt_score: result ? result.gt_score : null});
    await sleep(gap);
  }
  const copies = rows.filter(row => row.classification === 'copy');
  return {schema: 'fresh_lookup_sample/v1', taken_at: iso(started), names_snapshot: index.snapshot_date || null,
    rules_sha256: sha256(fs.readFileSync(RULES)), names_sha256: sha256(namesBytes), pages_read: bodies.length,
    pools_scanned: pools, oldest_pool: created.length ? iso(Math.min(...created)) : null,
    newest_pool: created.length ? iso(Math.max(...created)) : null, candidates: picked.length, read: rows.length,
    summary: {status: count(rows, 'status'), classification: count(rows, 'classification'),
      latency_ms: spread(rows.map(row => row.latency_ms)), age_s: spread(rows.map(row => row.age_s)),
      copies: copies.length, copies_with_coin_links: copies.filter(row => (row.lists_coin_links || []).length).length},
    rows};
}

// Live verdicts against a later feed. A copy read live should appear in the feed under the same name and tier.
function grade(samples, feedRows) {
  const feed = new Map(feedRows.map(row => [row.mint, row]));
  const graded = [];
  for (const file of samples) {
    for (const row of file.rows) {
      if (row.classification !== 'copy') continue;
      const hit = feed.get(row.mint);
      graded.push({mint: row.mint, read_at: row.read_at, age_s: row.age_s, anchor: row.anchor, tier: row.tier,
        in_feed: Boolean(hit), feed_anchor: hit ? hit.anchor : null, feed_tier: hit ? hit.tier : null,
        same_name: hit ? hit.anchor === row.anchor : null, same_tier: hit ? hit.tier === row.tier : null,
        feed_first_seen_at: hit ? hit.first_seen_at : null,
        lead_h: hit && hit.first_seen_at ? Math.round((Date.parse(hit.first_seen_at) - Date.parse(row.read_at)) / 36e5 * 10) / 10 : null});
    }
  }
  const reads = samples.flatMap(file => file.rows);
  const inFeed = graded.filter(row => row.in_feed);
  return {schema: 'fresh_lookup/v1', samples: samples.map(file => ({taken_at: file.taken_at, pools_scanned: file.pools_scanned,
      candidates: file.candidates, read: file.read, rules_sha256: file.rules_sha256, names_snapshot: file.names_snapshot})),
    reads: reads.length, status: count(reads, 'status'), latency_ms: spread(reads.map(row => row.latency_ms)),
    age_s: spread(reads.map(row => row.age_s)), live_copies: graded.length, in_feed: inFeed.length,
    same_name: inFeed.filter(row => row.same_name).length, same_tier: inFeed.filter(row => row.same_tier).length,
    lead_h: spread(inFeed.map(row => row.lead_h)), rows: graded};
}

function args(argv) {
  const out = {_: []};
  for (let i = 0; i < argv.length; i++) {
    if (argv[i].startsWith('--')) out[argv[i].slice(2)] = argv[++i];
    else out._.push(argv[i]);
  }
  return out;
}

async function main(argv) {
  const [command, ...rest] = argv;
  const options = args(rest);
  let result;
  if (command === 'sample') {
    result = await sample({names: options.names, pages: Number(options.pages || 10), max: Number(options.max || 40),
      gap: Number(options.gap || 2200)});
  } else if (command === 'grade') {
    const feed = JSON.parse(fs.readFileSync(options.feed));
    result = grade(options._.map(file => JSON.parse(fs.readFileSync(file))), Array.isArray(feed) ? feed : feed.rows);
  } else {
    process.stderr.write('usage: freshness.js sample --names FILE --out FILE | grade --feed FILE --out FILE SAMPLE...\n');
    return 2;
  }
  fs.mkdirSync(path.dirname(options.out), {recursive: true});
  fs.writeFileSync(options.out, JSON.stringify(result, null, 1) + '\n');
  const {rows, ...head} = result;
  process.stdout.write(JSON.stringify(head.summary || head) + '\n');
  return 0;
}

if (require.main === module) main(process.argv.slice(2)).then(code => process.exit(code));
module.exports = {candidates, readInfo, sample, grade, quantile, spread, count, args, sha256, iso, sleep, RULES};
