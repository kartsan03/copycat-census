import unittest
from datetime import timedelta

from census.common import iso
from census.metrics import anchor_metrics, repeat_creators, trade_metrics
from fixtures import LAUNCH, NOW, trade


class MetricsTests(unittest.TestCase):
    def test_stuck_and_partial_seller_exclusion_creator_and_duplicates(self):
        rows = [trade(1, 'Stuck', usd='10.005'), trade(2, 'Stuck', usd='2'),
                trade(3, 'Seller', usd='20'), trade(4, 'Seller', 'sell', '1'),
                trade(5, 'Creator', usd='9000')]
        result = trade_metrics(rows + rows[:1], LAUNCH, 'Creator', now=NOW)
        self.assertEqual((result['buys'], result['sells'], result['buyers'], result['wallets']), (3, 1, 2, 2))
        self.assertEqual(result['stuck_buyers'], 1)
        self.assertEqual(result['stuck_buyer_usd'], 12.01)
        self.assertTrue(result['creator_excluded'])

    def test_honeypot_threshold_and_creator_excluded(self):
        rows = [trade(i, f'Buyer{i}') for i in range(5)]
        self.assertTrue(trade_metrics(rows, LAUNCH, 'Creator', now=NOW)['honeypot_flag'])
        self.assertFalse(trade_metrics(rows[:4], LAUNCH, 'Creator', now=NOW)['honeypot_flag'])
        self.assertFalse(trade_metrics(rows + [trade(9, 'Seller', 'sell')], LAUNCH, 'Creator', now=NOW)['honeypot_flag'])
        self.assertFalse(trade_metrics([trade(i, 'Creator') for i in range(6)], LAUNCH, 'Creator', now=NOW)['honeypot_flag'])
        self.assertIsNone(trade_metrics(rows, LAUNCH, now=NOW)['honeypot_flag'])

    def test_incomplete_windows_are_not_zero_or_honeypot(self):
        result = trade_metrics([trade(i) for i in range(5)], LAUNCH, 'Creator', now=NOW,
                               complete=False, reason='trade_page_cap')
        self.assertIsNone(result['stuck_buyer_usd'])
        self.assertIsNone(result['honeypot_flag'])
        self.assertEqual(result['observed_stuck_usd'], 50)
        self.assertEqual(result['coverage'], 'trade_page_cap')

    def test_young_and_missing_launch(self):
        young = iso(NOW - timedelta(hours=2))
        result = trade_metrics([], young, 'Creator', now=NOW)
        self.assertEqual(result['coverage'], 'immature')
        self.assertIsNone(result['stuck_buyer_usd'])
        self.assertEqual(trade_metrics([], None, now=NOW)['coverage'], 'missing_launch')

    def test_first_48_hours_only_and_exclusive_end(self):
        rows = [trade(1), trade(2, timestamp='2026-11-28T12:00:00Z'),
                trade(3, timestamp='2026-12-01T12:00:00Z'), trade(4, timestamp='2026-12-02T11:00:00Z')]
        self.assertEqual(trade_metrics(rows, LAUNCH, 'Creator', now=NOW)['buys'], 1)

    def test_direction_is_relative_to_target_mint(self):
        rows = [trade(1, 'Buyer', 'sell', from_token_address='Quote', to_token_address='Target'),
                trade(2, 'Other', 'buy', from_token_address='Unrelated', to_token_address='Quote')]
        result = trade_metrics(rows, LAUNCH, 'Creator', now=NOW, mint='Target')
        self.assertEqual((result['buys'], result['sells']), (1, 0))

    def test_missing_invalid_usd_is_a_visible_lower_bound(self):
        rows = [trade(1, usd='NaN'), trade(2, usd='Infinity'), trade(3, usd='bad'), trade(4, usd='-3'),
                trade(5, usd='1.23')]
        result = trade_metrics(rows, LAUNCH, 'Creator', now=NOW)
        self.assertEqual(result['missing_buy_usd'], 4)
        self.assertEqual(result['stuck_buyer_usd'], 1.23)

    def test_invalid_wallet_or_time_invalidates_coverage(self):
        result = trade_metrics([trade(1), trade(2, timestamp='not-a-date'), trade(3, wallet='')], LAUNCH, 'Creator', now=NOW)
        self.assertIsNone(result['stuck_buyer_usd'])
        self.assertEqual(result['invalid_trades'], 2)

    def test_empty_fully_observed_window_is_zero(self):
        result = trade_metrics([], LAUNCH, 'Creator', now=NOW)
        self.assertEqual(result['stuck_buyer_usd'], 0)
        self.assertFalse(result['honeypot_flag'])

    def test_anchor_counts_days_recent_and_coverage(self):
        rows = [{'mint': str(i), 'classification': label, 'match': 'exact' if label != 'near' else 'near',
                 'launch_time': launch, 'metrics': {'stuck_buyer_usd': amount}}
                for i, (label, launch, amount) in enumerate([
                    ('copy', LAUNCH, 10), ('copy', '2026-11-01T00:00:00Z', 30),
                    ('copy', '2026-12-02T10:00:00Z', None), ('official', LAUNCH, 99), ('near', LAUNCH, 99)])]
        result = anchor_metrics(rows, NOW)
        self.assertEqual((result['copies'], result['copies_7d'], result['measured_copies']), (3, 2, 2))
        self.assertEqual(result['stuck_buyer_usd'], 40)
        self.assertEqual(result['stuck_buyer_usd_7d'], 10)
        self.assertEqual(result['copies_by_day']['2026-11-29'], 1)

    def test_repeat_creator_across_distinct_names_only(self):
        def candidate(mint, creator, label='copy'):
            return {'mint': mint, 'classification': label, 'metrics': {'creator': creator}}
        anchors = [{'symbol': 'MUSE', 'candidates': [candidate('A', 'Shared'), candidate('B', 'Solo'),
                                                   candidate('C', 'Solo'), candidate('D', 'unknown')]},
                   {'symbol': 'LUMA', 'candidates': [candidate('E', 'Shared'), candidate('A', 'Shared'),
                                                   candidate('F', 'Solo', 'official'), candidate('G', 'unknown')]}]
        self.assertEqual(repeat_creators(anchors), [{'creator': 'Shared', 'anchors': ['LUMA', 'MUSE'],
                                                   'mints': ['A', 'E'], 'names': 2, 'copies': 2}])
