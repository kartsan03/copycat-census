import unittest
from datetime import timedelta

from census.common import iso
from census.metrics import anchor_metrics, high_volume_launchers, repeat_creators, trade_metrics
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

    def test_kept_usd_unknown_when_no_buyer_who_kept_tokens_has_an_amount(self):
        rows = [trade(i, f'Buyer{i}', usd=None) for i in range(5)]
        self.assertIsNone(trade_metrics(rows, LAUNCH, 'Creator', now=NOW)['stuck_buyer_usd'])
        # One amount known among them: the sum is a floor, not unknown.
        self.assertEqual(trade_metrics(rows + [trade(9, 'Known', usd='3')], LAUNCH, 'Creator', now=NOW)['stuck_buyer_usd'], 3)
        # Everyone sold: a true zero.
        sold = rows + [trade(10 + i, f'Buyer{i}', 'sell', usd=None) for i in range(5)]
        self.assertEqual(trade_metrics(sold, LAUNCH, 'Creator', now=NOW)['stuck_buyer_usd'], 0)

    def test_creation_signatures_come_from_copy_rows_only(self):
        anchors = [{'symbol': 'ALFA', 'candidates': [
                        {'mint': 'M1', 'classification': 'copy', 'creation_signature': 'Sig1', 'metrics': {'creator': 'W'}}]},
                   {'symbol': 'BETA', 'candidates': [
                        {'mint': 'M2', 'classification': 'copy', 'creation_signature': 'Sig2', 'metrics': {'creator': 'W'}}]},
                   {'symbol': 'ALFAB', 'candidates': [{'mint': 'M1', 'classification': 'near', 'match': 'near'}]}]
        result = repeat_creators(anchors)
        self.assertEqual(result[0]['creation_signatures'], {'M1': 'Sig1', 'M2': 'Sig2'})

    def test_no_sells_threshold_and_creator_excluded(self):
        rows = [trade(i, f'Buyer{i}') for i in range(5)]
        self.assertTrue(trade_metrics(rows, LAUNCH, 'Creator', now=NOW)['no_sells_seen_48h'])
        self.assertFalse(trade_metrics(rows[:4], LAUNCH, 'Creator', now=NOW)['no_sells_seen_48h'])
        self.assertFalse(trade_metrics(rows + [trade(9, 'Seller', 'sell')], LAUNCH, 'Creator', now=NOW)['no_sells_seen_48h'])
        self.assertFalse(trade_metrics([trade(i, 'Creator') for i in range(6)], LAUNCH, 'Creator', now=NOW)['no_sells_seen_48h'])
        self.assertIsNone(trade_metrics(rows, LAUNCH, now=NOW)['no_sells_seen_48h'])

    def test_incomplete_windows_are_not_zero_or_no_sells(self):
        result = trade_metrics([trade(i) for i in range(5)], LAUNCH, 'Creator', now=NOW,
                               complete=False, reason='trade_page_cap')
        self.assertIsNone(result['stuck_buyer_usd'])
        self.assertIsNone(result['no_sells_seen_48h'])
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

    def test_buy_usd_trusted_only_when_paid_in_sol_or_a_dollar_stablecoin(self):
        sol, meme = 'So11111111111111111111111111111111111111112', 'ThinQuote111111111111111111111111111111pump'
        rows = [trade(1, 'A', usd='5', from_token_address=sol, to_token_address='Copy'),
                trade(2, 'B', usd='9000000', from_token_address=meme, to_token_address='Copy')]
        result = trade_metrics(rows, LAUNCH, 'Creator', now=NOW, mint='Copy')
        self.assertEqual((result['buyers'], result['stuck_buyers']), (2, 2))
        self.assertEqual(result['missing_buy_usd'], 1)
        self.assertEqual(result['stuck_buyer_usd'], 5)

    def test_no_sell_buyers_whose_first_buy_came_in_the_launch_second_are_split_out(self):
        launch_second = LAUNCH
        rows = [trade(1, 'Bundle', usd='90', timestamp=launch_second), trade(2, 'Bundle', usd='5'),
                trade(3, 'Later', usd='10'), trade(4, 'Seller', usd='1', timestamp=launch_second),
                trade(5, 'Seller', 'sell', '1')]
        result = trade_metrics(rows, LAUNCH, 'Creator', now=NOW)
        self.assertEqual((result['stuck_buyer_usd'], result['stuck_launch_second_buyers'],
                          result['stuck_launch_second_usd']), (105, 1, 95))
        # Windows stored before the split existed carry no per-wallet launch-second count: unknown, not zero.
        stored = {'wallets': {'Old': {'buys': 1, 'sells': 0, 'buy_usd': '7', 'missing_usd': 0, 'invalid_trades': 0}},
                  'invalid_trades': 0, 'anomalous_trades': 0, 'rows_seen': 1}
        old = trade_metrics([], LAUNCH, 'Creator', now=NOW, observations=stored)
        self.assertEqual(old['stuck_buyer_usd'], 7)
        self.assertIsNone(old['stuck_launch_second_usd'])

    def test_invalid_wallet_or_time_invalidates_coverage(self):
        result = trade_metrics([trade(1), trade(2, timestamp='not-a-date'), trade(3, wallet='')], LAUNCH, 'Creator', now=NOW)
        self.assertIsNone(result['stuck_buyer_usd'])
        self.assertEqual(result['invalid_trades'], 2)

    def test_creator_exclusion_preserves_invalid_direction_handling(self):
        rows = [trade(1), trade(2, 'Creator', 'unavailable')]
        known = trade_metrics(rows, LAUNCH, 'Creator', now=NOW)
        self.assertEqual((known['coverage'], known['invalid_trades'], known['wallets']), ('complete', 0, 1))
        self.assertEqual(trade_metrics(rows, LAUNCH, now=NOW)['coverage'], 'invalid_trades')

    def test_empty_fully_observed_window_is_unknown(self):
        result = trade_metrics([], LAUNCH, 'Creator', now=NOW)
        self.assertIsNone(result['stuck_buyer_usd'])
        self.assertEqual(result['coverage'], 'no_trades_seen')
        self.assertIsNone(result['no_sells_seen_48h'])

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
                                                   'mints': ['A', 'E'], 'names': 2, 'copies': 2, 'rate': None,
                                                   'creation_signatures': {'A': None, 'E': None}}])

    def test_anomalous_rows_excluded_from_usd_counts_and_deduplicated(self):
        rows = [trade(1, 'Buyer'), trade(2, 'Buyer', 'sell', is_anomalous=True),
                trade(3, 'Other', usd='9000', is_anomalous=True),
                trade(4, 'Creator', is_anomalous=True)]
        result = trade_metrics(rows + rows[1:2], LAUNCH, 'Creator', now=NOW)
        self.assertEqual(result['anomalous_trades'], 3)
        self.assertEqual((result['buys'], result['sells'], result['buyers'], result['wallets']), (1, 0, 1, 1))
        self.assertEqual(result['stuck_buyer_usd'], 10)

    def test_tier_totals_empty_coverage_launchpads_and_no_sells(self):
        rows = [{'mint': str(i), 'classification': 'copy', 'match': 'exact', 'tier': tier,
                 'launch_time': LAUNCH, 'launchpad': launchpad, 'metrics': metric}
                for i, (tier, launchpad, metric) in enumerate([
                    ('lookalike', 'pump.fun', trade_metrics([trade(i) for i in range(5)], LAUNCH, 'Creator', now=NOW)),
                    ('ticker_share', 'pump suffix, no curve', trade_metrics([], LAUNCH, 'Creator', now=NOW)),
                    ('ticker_share', 'bonk suffix', trade_metrics([trade(1)], LAUNCH, 'Creator', now=NOW))])]
        result = anchor_metrics(rows, NOW)
        self.assertEqual((result['copies'], result['measured_copies'], result['no_trades_seen']), (3, 2, 1))
        self.assertEqual(result['stuck_buyer_usd'], 60)
        self.assertEqual(result['no_sells_seen_48h'], 1)
        self.assertEqual(result['launchpads'], {'pump.fun': 1, 'pump suffix, no curve': 1, 'bonk suffix': 1})
        for tier, copies, measured, usd, empty, flag in [('lookalike', 1, 1, 50, 0, 1), ('ticker_share', 2, 1, 10, 1, 0)]:
            summary = result['tiers'][tier]
            self.assertEqual((summary['copies'], summary['copies_7d'], summary['measured_copies'],
                              summary['stuck_buyer_usd'], summary['no_trades_seen'], summary['no_sells_seen_48h']),
                             (copies, copies, measured, usd, empty, flag))
            self.assertEqual(summary['copies_by_day'], {'2026-11-29': copies})

    def test_resolved_creators_and_high_volume_launchers_separated(self):
        anchors = [{'symbol': name, 'candidates': [
            {'mint': name + str(i), 'classification': 'copy', 'metrics': {'creator': creator},
             'creation_signature': name + str(i) + 'Sig', 'launched_via': via}
            for i, (creator, via) in enumerate([('Creator', 'Service'), ('Service', None)])]}
                   for name in ('MUSE', 'LUMA')]
        rates = {'Creator': {'high_volume': False, 'tx_per_day': 9},
                 'Service': {'high_volume': True, 'tx_per_day': 629}}
        repeat = repeat_creators(anchors, rates)
        self.assertEqual([row['creator'] for row in repeat], ['Creator'])
        self.assertEqual(repeat[0]['creation_signatures'], {'MUSE0': 'MUSE0Sig', 'LUMA0': 'LUMA0Sig'})
        launchers = high_volume_launchers(anchors, rates)
        self.assertEqual(len(launchers), 1)
        self.assertEqual((launchers[0]['wallet'], launchers[0]['names'], launchers[0]['copies']), ('Service', 2, 4))
        self.assertEqual(launchers[0]['rate']['tx_per_day'], 629)

    def test_filtered_only_trades_are_no_trades_seen_and_out_of_window_blank_wallet_ignored(self):
        boundary_end = '2026-12-01T12:00:00Z'
        cases = [
            ('at_end_boundary', [trade(1, 'Buyer', timestamp=boundary_end)], None),
            ('unrelated_mint', [trade(2, 'Buyer', from_token_address='Other', to_token_address='Quote')], 'Target'),
            ('anomalous_only', [trade(3, 'Buyer', is_anomalous=True)], None),
        ]
        for label, rows, mint in cases:
            with self.subTest(label=label):
                result = trade_metrics(rows, LAUNCH, 'Creator', now=NOW, mint=mint)
                self.assertEqual(result['coverage'], 'no_trades_seen')
                self.assertFalse(result['window_complete'])
                self.assertIsNone(result['stuck_buyer_usd'])
                self.assertIsNone(result['no_sells_seen_48h'])
        valid = trade_metrics([trade(1, 'Buyer'), trade(2, '', timestamp=boundary_end)], LAUNCH, 'Creator', now=NOW)
        self.assertEqual((valid['coverage'], valid['invalid_trades'], valid['stuck_buyer_usd']), ('complete', 0, 10))
        young = iso(NOW - timedelta(hours=2))
        self.assertEqual(trade_metrics([], young, 'Creator', now=NOW, complete=True, reason='no_trades_seen')['coverage'], 'immature')
        capped = trade_metrics([trade(1, 'Buyer')], LAUNCH, 'Creator', now=NOW, reason='trade_page_cap')
        self.assertEqual((capped['coverage'], capped['window_complete'], capped['stuck_buyer_usd'], capped['no_sells_seen_48h']),
                         ('trade_page_cap', False, None, None))
