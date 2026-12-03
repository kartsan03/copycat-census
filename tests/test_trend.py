import json
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

from census.common import iso, write_json
from census.trend import read_trends, trend_metrics
from fixtures import LAUNCH, NOW, pools, trending


class TrendTests(unittest.TestCase):
    def setUp(self):
        Path('/tmp/ptA').mkdir(exist_ok=True)
        folder = tempfile.TemporaryDirectory(dir='/tmp/ptA')
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)
        self.t0 = NOW - timedelta(days=3)

    def record(self, time, symbols=(), pool_symbols=()):
        folder = self.path / time.date().isoformat()
        stamp = time.strftime('%H%M')
        write_json(folder / (stamp + '_search_trending.json'),
                   {'recorded_at': iso(time), 'source': '/search/trending', 'response': trending(*symbols)})
        write_json(folder / (stamp + '_solana_trending_pools.json'),
                   {'recorded_at': iso(time), 'source': '/onchain/networks/solana/trending_pools',
                    'response': pools(*(('Mint' + symbol, symbol, 'Pool' + symbol, LAUNCH, None) for symbol in pool_symbols))})

    def anchor(self):
        offsets = [(-168, 'lookalike'), (-1, 'ticker_share'), (-169, 'lookalike'),
                   (0, 'lookalike'), (24, 'ticker_share'), (72, 'lookalike'), (73, 'ticker_share')]
        return {'symbol': '$MUSE', 'first_searched_at': iso(self.t0 - timedelta(days=8)), 'candidates': [
            {'classification': 'copy', 'tier': tier, 'launch_time': iso(self.t0 + timedelta(hours=hours)),
             'first_seen_at': iso(self.t0 + timedelta(hours=hours + 1))}
            for hours, tier in offsets]}

    def test_final_rates_boundaries_and_tiers(self):
        self.record(self.t0 - timedelta(hours=2))
        self.record(self.t0 + timedelta(minutes=17), ('$Mu-se',))
        self.record(self.t0 + timedelta(hours=1), ('MUSE',))
        result = trend_metrics(self.anchor(), NOW, read_trends(self.path, NOW))
        self.assertEqual((result['trend_status'], result['t0']), ('final', iso(self.t0)))
        self.assertEqual(result['before_per_day'], 2 / 7)
        self.assertEqual(result['after_per_day'], 2 / 3)
        self.assertEqual(result['after_hours_observed'], 72)
        self.assertEqual(result['tiers']['lookalike']['before_per_day'], 1 / 7)
        self.assertEqual(result['tiers']['ticker_share']['after_per_day'], 1 / 3)
        self.assertEqual(result['before_hours_watched'], 168)

    def test_rates_count_only_copies_a_search_saw_soon_after_launch(self):
        # Pool search drops pools from day to day: a copy first seen 32 h after launch may stand for others that
        # were never seen, so it is left out, and the before window starts 26 h before the first search.
        self.record(self.t0 - timedelta(hours=2))
        self.record(self.t0, ('MUSE',))
        seen = [(-1, 2), (-30, 2), (5, 30), (10, 40)]
        anchor = {'symbol': 'MUSE', 'first_searched_at': iso(self.t0 + timedelta(hours=2)), 'candidates': [
            {'classification': 'copy', 'tier': 'lookalike', 'launch_time': iso(self.t0 + timedelta(hours=launch)),
             'first_seen_at': iso(self.t0 + timedelta(hours=first))} for launch, first in seen]}
        result = trend_metrics(anchor, NOW, read_trends(self.path, NOW))
        self.assertEqual(result['before_hours_watched'], 24)
        self.assertEqual(result['before_per_day'], 1)
        self.assertEqual(result['after_per_day'], 1 / 3)
        anchor.pop('first_searched_at')
        result = trend_metrics(anchor, NOW, read_trends(self.path, NOW))
        self.assertIsNone(result['before_per_day'])
        self.assertIsNone(result['after_per_day'])

    def test_open_rates_observed_hours_and_future_records_ignored(self):
        self.record(self.t0 - timedelta(hours=1))
        self.record(self.t0, pool_symbols=('MUSE',))
        self.record(self.t0 + timedelta(days=5), ('FUTURE',))
        as_of = self.t0 + timedelta(hours=24)
        record = read_trends(self.path, as_of)
        result = trend_metrics(self.anchor(), as_of, record)
        self.assertEqual(result['trend_status'], 'open')
        self.assertEqual(result['after_hours_observed'], 24)
        self.assertEqual(result['after_per_day'], 2)
        self.assertEqual(trend_metrics({'symbol': 'FUTURE'}, as_of, record)['trend_status'], 'not_trending')

    def test_first_record_hour_suppresses_rates_for_both_sources(self):
        self.record(self.t0 + timedelta(minutes=1), ('MUSE',))
        self.record(self.t0 + timedelta(minutes=50), pool_symbols=('LUMA',))
        for symbol in ('MUSE', 'LUMA'):
            with self.subTest(symbol=symbol):
                result = trend_metrics({'symbol': symbol}, NOW, read_trends(self.path, NOW))
                self.assertEqual(result['trend_status'], 'trending_at_record_start')
                self.assertIsNone(result['before_per_day'])
                self.assertIsNone(result['after_per_day'])
                self.assertIsNone(result['tiers']['lookalike']['after_per_day'])

    def test_missing_corrupt_record_and_unseen_symbol(self):
        record = read_trends(self.path, NOW)
        self.assertEqual(trend_metrics(self.anchor(), NOW, record)['trend_status'], 'not_trending')
        self.record(self.t0, ('OTHER',))
        (self.path / self.t0.date().isoformat() / 'corrupt.json').write_text('{broken')
        result = trend_metrics(self.anchor(), NOW, read_trends(self.path, NOW))
        self.assertEqual(result['trend_status'], 'not_trending')
        self.assertIsNone(result['t0'])
        self.assertIsNone(result['after_per_day'])

    def test_pools_use_included_base_symbol_only(self):
        self.record(self.t0 - timedelta(hours=1))
        self.record(self.t0, pool_symbols=('OTHER',))
        path = self.path / self.t0.date().isoformat() / (self.t0.strftime('%H%M') + '_solana_trending_pools.json')
        record = json.loads(path.read_text())
        record['response']['data'][0]['attributes']['name'] = 'MUSE / SOL'
        write_json(path, record)
        result = trend_metrics(self.anchor(), NOW, read_trends(self.path, NOW))
        self.assertEqual(result['trend_status'], 'not_trending')

    def test_unavailable_copy_search_is_not_a_zero_rate(self):
        self.record(self.t0 - timedelta(hours=1))
        self.record(self.t0, ('MUSE',))
        anchor = {**self.anchor(), 'search_status': 'daily_cap', 'candidates': []}
        result = trend_metrics(anchor, NOW, read_trends(self.path, NOW))
        self.assertEqual(result['trend_status'], 'final')
        self.assertIsNone(result['before_per_day'])
        self.assertIsNone(result['after_per_day'])
