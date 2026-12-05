import csv
import hashlib
import json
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
        self.assertFalse((site / 'data/copies.csv').exists())
        self.assertTrue((site / 'actions.json').is_file())
        self.assertFalse((site / 'assets/actions.json').exists())
        config = json.loads((site / 'vercel.json').read_text())
        self.assertEqual(set(config), {'headers'})
        self.assertEqual(config['headers'][0]['source'], '/actions.json')
        index_rows = json.loads((site / 'data/copies.json').read_text())
        self.assertEqual({r['mint'] for r in index_rows}, {r['mint'] for r in full})
        self.assertTrue(all('first_seen_at' in r and 'lists_coin_links' in r for r in index_rows))
        self.assertIn(f'class="pri">{len(full)}</div>', (site / 'check.html').read_text())


if __name__ == '__main__':
    unittest.main()
