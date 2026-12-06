'use strict';
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const M = require('../census/static/mintcheck.js');
const fixture = JSON.parse(fs.readFileSync(`${__dirname}/data/mintcheck_cases.json`, 'utf8'));

test('every fixture case gets the matches census/classify.py gives it', () => {
  for (const item of fixture.cases) {
    const result = M.check(item.mint, item.attributes, fixture.index);
    const got = result.matches.map(({coin_link_values: _, ...match}) => match);
    assert.deepEqual(got, item.expected, item.title);
  }
});
test('token fields: GT Score bar at 75, coin id, links; another mint gives no result', () => {
  const item = fixture.cases.find(row => row.title === 'lookalike with site and X');
  const result = M.check(item.mint, item.attributes, fixture.index);
  assert.equal(result.gt_score, 12.5); assert.equal(result.good_gt_score, false); assert.equal(result.coin_id, null);
  assert.deepEqual(result.matches[0].coin_link_values, {website: 'stellar.org', x: 'stellarorg'});
  assert.equal(M.check(item.mint, {...item.attributes, gt_score: 75}, fixture.index).good_gt_score, true);
  assert.equal(M.check(item.mint, {...item.attributes, gt_score: null}, fixture.index).good_gt_score, null);
  assert.equal(M.check('Z'.repeat(44), item.attributes, fixture.index), null);
  assert.deepEqual(M.check(item.mint, {...item.attributes, symbol: 'ZZZ'}, fixture.index).matches, []);
});
test('helpers follow the Python ones on the awkward inputs', () => {
  assert.equal(M.normalize('$X.L-M'), 'xlm');
  assert.equal(M.normalizeName('Stellar Token'), 'stellar'); assert.equal(M.normalizeName('Token'), 'token');
  assert.equal(M.urlHost('WWW.Stellar.org:443/x'), 'stellar.org'); assert.equal(M.urlHost(''), ''); assert.equal(M.urlHost('http://['), '');
  assert.equal(M.handle('@@Foo', new Set(['x.com'])), 'foo');
  assert.equal(M.handle('www.x.com/Foo/status/1', new Set(['x.com'])), 'foo');
  assert.equal(M.handle('https://evil.com/Foo', new Set(['x.com'])), '');
  assert.equal(M.handle('Foo?ref=1', new Set(['x.com'])), 'foo');
  assert.equal(M.sharedHost('blog.medium.com'), true); assert.equal(M.sharedHost('notmedium.com'), false);
});
test('readInfo: listed, not listed, busy, errors and a reply about another mint', async () => {
  const mint = fixture.cases[0].mint;
  const reply = (status, body) => async (url, options) => {
    assert.equal(url, `${M.GT}${mint}/info`); assert.equal(options.credentials, 'omit');
    if (status === 'throw') throw new Error('offline');
    return {status, ok: status >= 200 && status < 300, json: async () => body};
  };
  assert.deepEqual(await M.readInfo(mint, reply(200, {data: {attributes: {address: mint, symbol: 'XLM'}}})),
    {status: 'listed', attributes: {address: mint, symbol: 'XLM'}});
  assert.deepEqual(await M.readInfo(mint, reply(404, {})), {status: 'not_listed'});
  assert.deepEqual(await M.readInfo(mint, reply(429, {})), {status: 'busy'});
  assert.deepEqual(await M.readInfo(mint, reply(500, {})), {status: 'error'});
  assert.deepEqual(await M.readInfo(mint, reply('throw')), {status: 'error'});
  assert.deepEqual(await M.readInfo(mint, reply(200, {data: {attributes: {address: 'other'}}})), {status: 'error'});
  assert.deepEqual(await M.readInfo(mint, async () => ({status: 200, ok: true, json: async () => { throw new SyntaxError('x'); }})), {status: 'error'});
});
