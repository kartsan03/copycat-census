'use strict';
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const {report} = require('../census/cohort.js');

test('published cohort reproduces from its pinned sample and the Dec 12 feed', () => {
  const dir = path.join(__dirname, '../docs/audit/cohort');
  const read = name => fs.readFileSync(path.join(dir, name), 'utf8');
  const saved = JSON.parse(read('report.json'));
  const feeds = ['2026-12-07', '2026-12-08', '2026-12-09', '2026-12-10'];
  assert.deepEqual(saved.feed.enrolls.map(row => row.feed_date), feeds);
  for (const row of saved.sightings.filter(s => s.source === 'feed')) assert.ok(feeds.includes(row.feed_date));
  const result = report({dir, feed: path.join(__dirname, '../data/feed/v1'),
    prereg: path.join(dir, '../cohort_prereg.md'), now: () => Date.parse(saved.as_of)});
  assert.deepEqual(result, saved);
  const {mints, graded, late_excluded, missed, pending} = result.outcomes;
  assert.equal(graded + late_excluded + missed + pending, mints);
  assert.equal(pending, 0);
  const sightings = Buffer.from(read('sightings.jsonl'));
  for (const line of read('commitments.jsonl').trim().split('\n')) {
    const pin = JSON.parse(line);
    const prefix = sightings.subarray(0, pin.bytes);
    assert.equal(prefix.length, pin.bytes);
    assert.equal(crypto.createHash('sha256').update(prefix).digest('hex'), pin.sha256);
    assert.equal(prefix.toString().trimEnd().split('\n').length, pin.lines);
  }
});
