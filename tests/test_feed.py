import csv
import hashlib
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from census import feed
from census.derived import write_csv


class FeedTests(unittest.TestCase):
    def setUp(self):
        Path('/tmp/ptS').mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir='/tmp/ptS')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.derived = self.root / 'derived'
        self.out = self.root / 'feed'
        self.rows = [dict(snapshot_date='2026-12-05', mint=mint, anchor='XLM', token_name='Stellar',
                          tier='lookalike', coin_link_match=links, good_gt_score='false',
                          creator='', creation_signature='sig' if mint == 'A' else '')
                     for mint, links in [('C', ''), ('B', 'none'), ('A', 'website;x')]]

    def build(self, corrections=None):
        write_csv(self.derived / 'copies.csv', list(self.rows[0]), self.rows)
        write_csv(self.derived / 'anchors.csv', ['symbol', 'name', 'search_status'],
                  [dict(symbol='XLM', name='Stellar', search_status='search_page_cap')])
        write_csv(self.derived / 'coin_links.csv', ['mint', 'anchor', 'coingecko_ids', 'matched'],
                  [dict(mint='A', anchor='XLM', coingecko_ids='stellar', matched='website;x')])
        (self.derived / 'summary.json').write_text(json.dumps({'as_of': '2026-12-05T00:40:01Z'}))
        return feed.build(self.derived, self.out, corrections=corrections)

    def test_deterministic_bytes_and_link_unknown(self):
        self.build()
        first = (self.out / 'full.json').read_bytes()
        self.rows.reverse()
        self.build()
        self.assertEqual(first, (self.out / 'full.json').read_bytes())
        rows = json.loads(first)
        self.assertEqual([r['mint'] for r in rows], ['A', 'B', 'C'])
        self.assertEqual([r['lists_coin_links'] for r in rows], [['website', 'x'], [], None])
        self.assertEqual(rows[1]['coingecko_ids'], ['stellar'])
        self.assertIn('https://solscan.io/tx/sig', rows[0]['evidence'])
        for row in self.rows:
            row['snapshot_date'] = '2026-12-06'
        self.build()
        self.assertEqual(first, (self.out / 'full.json').read_bytes())

    def test_delta_and_previous_hash(self):
        self.build()
        old = json.loads((self.out / 'latest.json').read_text())
        self.rows = self.rows[1:] + [dict(self.rows[0], mint='D')]
        for row in self.rows:
            row['snapshot_date'] = '2026-12-06'
        self.rows[0]['tier'] = 'ticker_share'
        self.build()
        latest = json.loads((self.out / 'latest.json').read_text())
        delta = json.loads((self.out / 'deltas/2026-12-06.json').read_text())
        self.assertEqual(latest['previous'], {'snapshot_date': '2026-12-05', 'sha256': old['sha256']})
        self.assertEqual(latest['sha256'], hashlib.sha256((self.out / 'full.json').read_bytes()).hexdigest())
        self.assertEqual(delta['added'], ['D'])
        self.assertEqual(delta['removed'], ['C'])
        self.assertEqual(delta['changed'], [dict(mint='B', field='tier', **{'from': 'lookalike', 'to': 'ticker_share'})])
        before = (self.out / 'latest.json').read_bytes(), (self.out / 'deltas/2026-12-06.json').read_bytes()
        self.build()
        self.assertEqual(before, ((self.out / 'latest.json').read_bytes(), (self.out / 'deltas/2026-12-06.json').read_bytes()))

    def test_receipt_root_binds_rows_rules_and_previous_day(self):
        from census import receipt
        self.build()
        latest = json.loads((self.out / 'latest.json').read_text())
        body_bytes = (self.out / 'receipt.json').read_bytes()
        self.assertEqual(latest['receipt']['root'], hashlib.sha256(body_bytes).hexdigest())
        self.assertIsNone(latest['receipt']['previous_root'])
        body = json.loads(body_bytes)
        self.assertEqual(body['full_sha256'], latest['sha256'])
        self.assertEqual(body['rules_sha256'], receipt.rules_sha256())
        self.assertIn('lists_coin_links', body['fields'])
        rows = json.loads((self.out / 'full.json').read_bytes())
        # Every row is in exactly the shard its mint names, as its canonical line; shard hashes match.
        lines = []
        for key, meta in body['shards'].items():
            data = (self.out / 'shards' / f'{key}.jsonl').read_bytes()
            self.assertEqual(hashlib.sha256(data).hexdigest(), meta['sha256'])
            for line in data.splitlines(keepends=True):
                self.assertEqual(receipt.shard_of(json.loads(line)['mint']), key)
                lines.append(line)
        self.assertEqual(sorted(lines), sorted(feed.encoded(row) for row in rows))
        state, row = receipt.check(self.out, 'A')
        self.assertEqual((state, row), ('valid', rows[0]))
        self.assertEqual(receipt.check(self.out, 'Z')[0], 'absent')
        first_root = latest['receipt']['root']
        # A same-day rerun keeps the chain; the next day chains to today's root.
        self.build()
        self.assertEqual(json.loads((self.out / 'latest.json').read_text())['receipt'],
                         {'root': first_root, 'previous_root': None, 'file': 'receipt.json'})
        for row in self.rows:
            row['snapshot_date'] = '2026-12-06'
        self.rows[0]['tier'] = 'ticker_share'
        self.build()
        nxt = json.loads((self.out / 'latest.json').read_text())['receipt']
        self.assertEqual(nxt['previous_root'], first_root)
        self.assertNotEqual(nxt['root'], first_root)
        # One changed byte in a shard, or a changed receipt, is caught.
        key = receipt.shard_of('A')
        path = self.out / 'shards' / f'{key}.jsonl'
        path.write_bytes(path.read_bytes().replace(b'"lookalike"', b'"ticker_share"', 1))
        self.assertEqual(receipt.check(self.out, 'A')[0], 'altered')
        self.build()
        self.assertEqual(receipt.check(self.out, 'A')[0], 'valid')
        (self.out / 'receipt.json').write_bytes((self.out / 'receipt.json').read_bytes().replace(b'"rows":', b'"rows": ', 1))
        self.assertEqual(receipt.check(self.out, 'A')[0], 'altered')

    def test_same_feed_rerun_keeps_its_published_receipt_after_a_rules_edit(self):
        from census import receipt
        self.build()
        first = json.loads((self.out / 'latest.json').read_text())['receipt']
        body = (self.out / 'receipt.json').read_bytes()
        # A rules file edited after the day's feed was published and its root written to a memo (census/derived.py on 10 Dec).
        with patch.object(receipt, 'rules_sha256', return_value='e' * 64):
            self.build()
            self.assertEqual((self.out / 'receipt.json').read_bytes(), body)
            self.assertEqual(json.loads((self.out / 'latest.json').read_text())['receipt'], first)
            self.assertEqual(receipt.check(self.out, 'A')[0], 'valid')
            # The next day's feed is decided under the edited rules, names them, and chains to the published root.
            for row in self.rows:
                row['snapshot_date'] = '2026-12-06'
            self.build()
            self.assertEqual(json.loads((self.out / 'receipt.json').read_bytes())['rules_sha256'], 'e' * 64)
            self.assertEqual(json.loads((self.out / 'latest.json').read_text())['receipt']['previous_root'], first['root'])

    def test_rerender_serves_the_days_committed_receipt_whose_root_the_memo_carries(self):
        from census import receipt
        from census.demo import demo_snapshot
        from census.render import feed_receipt, publish_feed
        snapshot = demo_snapshot(); snapshot.pop('demo', None)
        cwd = os.getcwd(); os.chdir(self.root); self.addCleanup(os.chdir, cwd)
        site, committed = Path('site/data/feed/v1'), Path('data/feed/v1')
        Path('site/api').mkdir(parents=True)  # render() copies the api folder before it publishes the feed
        mint = publish_feed(snapshot, Path('site'))[0]['mint']
        # The daily run commits the day's feed and receipt; the day's memo carries that receipt's root.
        committed.mkdir(parents=True)
        for name in ('full.json', 'latest.json', 'receipt.json'):
            shutil.copyfile(site / name, committed / name)
        anchored = json.loads((committed / 'latest.json').read_text())['receipt']['root']
        (committed / 'commitments.jsonl').write_text(json.dumps({
            'memo': f'copycat-census feed/v1 {snapshot["date"]} sha256:{"0" * 64} root:{anchored} prev:{"1" * 64}', 'signature': 'SIG',
            'sha256': '0' * 64, 'snapshot_date': snapshot['date']}) + '\n')
        with patch.object(receipt, 'rules_sha256', return_value='e' * 64):
            # A render after a rules edit, under the code before this fix, rebuilt the receipt: a root no memo carries.
            receipt.write(site, json.loads((site / 'full.json').read_bytes()), snapshot['date'],
                          json.loads((site / 'latest.json').read_text())['sha256'], None)
            stale = json.loads((site / 'latest.json').read_text())
            stale['receipt']['root'] = receipt.sha256((site / 'receipt.json').read_bytes())
            (site / 'latest.json').write_bytes(feed.encoded(stale))
            self.assertNotEqual(stale['receipt']['root'], anchored)
            # The next render serves the committed receipt again, so the browser finds the day's memo for it.
            publish_feed(snapshot, Path('site'))
        self.assertEqual((site / 'receipt.json').read_bytes(), (committed / 'receipt.json').read_bytes())
        self.assertEqual(json.loads((site / 'latest.json').read_text())['receipt']['root'], anchored)
        self.assertEqual((site / 'commitments.jsonl').read_bytes(), (committed / 'commitments.jsonl').read_bytes())
        self.assertEqual(receipt.check(site, mint)[0], 'valid')
        self.assertEqual(feed_receipt('site')['root'], anchored)

    def test_rules_hash_follows_each_rules_file(self):
        from census import receipt
        with tempfile.TemporaryDirectory(dir='/tmp/ptS') as directory:
            for name in receipt.RULES_FILES:
                (Path(directory) / name).parent.mkdir(parents=True, exist_ok=True)
                (Path(directory) / name).write_text(name)
            first = receipt.rules_sha256(directory)
            (Path(directory) / receipt.RULES_FILES[-1]).write_text('changed')
            self.assertNotEqual(receipt.rules_sha256(directory), first)

    def test_not_a_copy_correction_removes_with_reason_even_on_first_build(self):
        corrections = self.root / 'corrections.csv'
        write_csv(corrections, ['mint', 'field', 'old', 'new', 'reason', 'source', 'date'],
                  [dict(mint='A', field='tier', old='lookalike', new='not_a_copy', reason='Listed mint', source='review', date='2026-12-05')])
        self.build(corrections)
        self.assertNotIn('A', [r['mint'] for r in json.loads((self.out / 'full.json').read_text())])
        delta = json.loads((self.out / 'deltas/2026-12-05.json').read_text())
        self.assertEqual(delta['removed'], ['A'])
        self.assertEqual(delta['removal_reasons']['A'], ['Listed mint'])
        self.assertEqual(json.loads((self.out / 'latest.json').read_text())['corrections'], 1)
        with corrections.open(newline='') as stream:
            changes = list(csv.DictReader(stream))
        changes.append(dict(changes[0], old='not_a_copy', new='lookalike', reason='Review revised'))
        write_csv(corrections, list(changes[0]), changes)
        self.build(corrections)
        restored = json.loads((self.out / 'full.json').read_text())
        self.assertIn('A', [r['mint'] for r in restored])
        self.assertEqual(len(restored[0]['corrected']), 2)
        self.assertEqual(json.loads((self.out / 'deltas/2026-12-05.json').read_text())['removed'], [])

    def test_corrected_fields_and_integrity_checks(self):
        self.build()
        corrections = self.root / 'corrections.csv'
        write_csv(corrections, ['mint', 'field', 'old', 'new', 'reason', 'source', 'date'],
                  [dict(mint='B', field='creator', old='', new='Wallet', reason='reviewed', source='review', date='2026-12-06')])
        for row in self.rows:
            row['snapshot_date'] = '2026-12-06'
        self.rows[1]['good_gt_score'] = 'true'
        self.rows[1]['coin_link_match'] = 'telegram'
        self.build(corrections)
        delta = json.loads((self.out / 'deltas/2026-12-06.json').read_text())
        self.assertEqual({r['field'] for r in delta['changed']}, {'creator', 'corrected', 'good_gt_score', 'lists_coin_links'})
        full = json.loads((self.out / 'full.json').read_text())
        self.assertEqual(full[1]['creator'], 'Wallet')
        self.assertEqual(full[1]['corrected'][0]['reason'], 'reviewed')
        (self.out / 'full.json').write_text('[]')
        with self.assertRaisesRegex(ValueError, 'hash'):
            self.build(corrections)

    def test_missing_previous_full_adds_all_and_keeps_known_previous_hash(self):
        self.build()
        old = json.loads((self.out / 'latest.json').read_text())
        (self.out / 'full.json').unlink()
        for row in self.rows:
            row['snapshot_date'] = '2026-12-06'
        self.build()
        delta = json.loads((self.out / 'deltas/2026-12-06.json').read_text())
        self.assertIsNone(delta['previous_date'])
        self.assertEqual(delta['added'], ['A', 'B', 'C'])
        latest = json.loads((self.out / 'latest.json').read_text())
        self.assertEqual(latest['previous']['sha256'], old['sha256'])

    def test_render_builds_feed_from_snapshot_and_action_uses_corrected_rows(self):
        from census.demo import demo_snapshot
        from census.render import render
        snapshot = demo_snapshot()
        source = snapshot['anchors'][0]['candidates'][0]
        corrections = self.root / 'corrections.csv'
        write_csv(corrections, ['mint', 'field', 'old', 'new', 'reason', 'source', 'date'],
                  [dict(mint=source['mint'], field='tier', old=source['tier'], new='not_a_copy', reason='reviewed', source='review', date=snapshot['date'])])
        # A stale derived table cannot supply rows for a different snapshot.
        self.build()
        with patch.object(feed, 'LABELS', self.root):
            render(snapshot, self.root / 'site', self.derived)
        site = self.root / 'site'
        full = json.loads((site / 'data/feed/v1/full.json').read_text())
        index = json.loads((site / 'api/_feed_index.json').read_text())
        self.assertNotIn(source['mint'], index['mints'])
        self.assertEqual(set(index['mints']), {r['mint'] for r in full})
        self.assertEqual(index['snapshot_date'], snapshot['date'])
        # The reclaim Action's refusal list: CoinGecko-listed mints of tracked names, never a feed row.
        self.assertIsInstance(index['official'], list)
        self.assertFalse(set(index['official']) & set(index['mints']))
        self.assertEqual(index['official'], sorted({m for a in snapshot['anchors'] for m in a.get('official_mints') or []} - set(index['mints'])))
        self.assertFalse((site / 'data/copies.csv').exists())
        self.assertTrue((site / 'actions.json').is_file())
        self.assertFalse((site / 'assets/actions.json').exists())
        config = json.loads((site / 'vercel.json').read_text())
        self.assertEqual(set(config), {'trailingSlash', 'headers', 'rewrites'})
        # /check/?mint=… redirects to /check?mint=…, so relative assets/ and data/ paths resolve from the site root.
        self.assertIs(config['trailingSlash'], False)
        self.assertEqual(config['headers'][0]['source'], '/actions.json')
        self.assertEqual(config['rewrites'], [{'source': f'/{name}', 'destination': f'/{name}.html'}
                                              for name in ('check', 'cohort', 'method', 'audit', 'creators')])
        index_rows = json.loads((site / 'data/copies.json').read_text())
        self.assertEqual({r['mint'] for r in index_rows}, {r['mint'] for r in full})
        self.assertTrue(all('first_seen_at' in r and 'lists_coin_links' in r for r in index_rows))
        self.assertIn(f'class="pri">{len(full)}</div>', (site / 'check.html').read_text())


if __name__ == '__main__':
    unittest.main()
