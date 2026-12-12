"""Small invented derived rows and responses; no captured API data."""

import base64
import contextlib
import csv
import io
import json
import os
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from census import derived, recheck
from census.common import iso, write_json
from census.fetch import FetchError, RPC_DEFAULT
from census.metrics import trade_metrics
from census.solana import PUMP, b58encode
from fixtures import LAUNCH, NOW, trade


def copy_row(anchor='ALFA', mint='MintA', tier='lookalike', **values):
    row = dict.fromkeys(derived.COPY_FIELDS)
    row.update(snapshot_date='2026-12-02', anchor=anchor, mint=mint, tier=tier,
               anchor_listed_on_coingecko=True, anchor_has_listed_solana_mint=False, token_name='Alfa', launch_time=LAUNCH,
               creator='Creator', creator_method='fee_payer', coverage='not_fetched')
    row.update(values)
    return row


def anchor_row(symbol='ALFA', **values):
    row = dict.fromkeys(derived.ANCHOR_FIELDS)
    row.update(symbol=symbol, name='Alfa', listed_on_coingecko=True, has_listed_solana_mint=False,
               sources='fixed', search_status='exhausted', search_pages=2)
    row.update(values)
    return row


def pair(mint, label, anchor='ALFA'):
    return {'anchor': anchor, 'mint': mint, 'label': label, 'note': ''}


class TemporaryTests(unittest.TestCase):
    def setUp(self):
        Path('/tmp/ptC').mkdir(exist_ok=True)
        folder = tempfile.TemporaryDirectory(dir='/tmp/ptC')
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)

    def call(self, function, args):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            status = function(args)
        return status, output.getvalue()


class DerivedTests(TemporaryTests):
    def snapshot(self):
        metric = trade_metrics([trade(1)], LAUNCH, 'Creator', now=NOW)
        candidates = [{'mint': 'MintA', 'name': 'Alfa', 'tier': 'lookalike',
                       'classification': 'copy', 'launch_time': LAUNCH, 'metrics': metric,
                       'creator_method': 'fee_payer', 'creation_signature': 'Signature',
                       'launched_via': 'Service', 'pool': 'PrivatePool', 'price': 'PrivatePrice'},
                      {'mint': 'MintB', 'name': 'Another Alfa', 'tier': 'ticker_share',
                       'classification': 'copy', 'metrics': trade_metrics([], LAUNCH, now=NOW,
                                                                       complete=False, reason='not_fetched')},
                      {'mint': 'Wrapped', 'name': 'Wrapped Alfa', 'classification': 'official',
                       'official_reason': 'bridge or wrapped name'},
                      {'mint': 'Near', 'classification': 'near'}]
        return {'date': '2026-12-02', 'anchors': [{'symbol': 'ALFA', 'name': 'Alfa', 'official_mints': [],
                'sources': ['fixed', 'trending searches'], 'first_selected': '2026-12-01',
                'search_status': 'exhausted', 'search_pages': 2, 'candidates': candidates,
                'trend': {'t0': LAUNCH, 'trend_status': 'open', 'tiers': {
                    'lookalike': {'before_per_day': 1, 'after_per_day': 2, 'after_hours_observed': 24}}}}],
                'repeat_creators': [{'creator': 'Creator', 'rate': {'high_volume': False}}],
                'high_volume_launchers': [{'wallet': 'Service'}]}

    def test_export_whitelist_unknowns_booleans_and_deduplication(self):
        snapshot = self.snapshot()
        snapshot['anchors'][0]['candidates'].append(snapshot['anchors'][0]['candidates'][0])
        rows = derived.copy_rows(snapshot)
        self.assertEqual(len(rows), 2)
        self.assertEqual(set(rows[0]), set(derived.COPY_FIELDS))
        self.assertFalse(rows[0]['creator_high_volume'])
        self.assertTrue(rows[0]['launched_via_high_volume'])
        self.assertEqual(rows[0]['stuck_buyer_usd'], 10)
        self.assertIsNone(rows[1]['creator'])
        for field in ('buyers', 'buys', 'sells', 'stuck_buyers', 'stuck_buyer_usd', 'no_sells_seen_48h'):
            self.assertIsNone(rows[1][field])
        path = self.path / 'copies.csv'
        derived.write_csv(path, derived.COPY_FIELDS, rows)
        saved = derived.read_csv(path, derived.COPY_FIELDS)
        self.assertEqual(saved[0]['creator_high_volume'], 'false')
        self.assertEqual(saved[0]['launched_via_high_volume'], 'true')
        self.assertEqual(saved[1]['stuck_buyer_usd'], '')
        self.assertNotIn('PrivatePool', path.read_text())
        self.assertNotIn('PrivatePrice', path.read_text())

    def test_unmeasured_usd_and_flags_stay_blank_even_with_partial_counts(self):
        for status in ('trade_page_cap', 'immature', 'window_open', 'not_fetched', 'no_trades_seen'):
            cells = derived.metric_cells({'coverage': status, 'window_complete': False,
                                          'buyers': 3, 'stuck_buyer_usd': 20, 'no_sells_seen_48h': True})
            self.assertIsNone(cells['stuck_buyer_usd'])
            self.assertIsNone(cells['no_sells_seen_48h'])
        self.assertEqual(derived.metric_cells({'coverage': 'trade_page_cap', 'buyers': 3})['buyers'], 3)

    def test_empty_and_failed_windows_never_export_zero_buyer_counts(self):
        for status in ('no_trades_seen', 'invalid_trades', 'repeated_cursor', 'incomplete', 'immature', 'trade_page_cap'):
            with self.subTest(status=status):
                cells = derived.metric_cells({'coverage': status, 'window_complete': False,
                                              'buyers': 0, 'buys': 0, 'sells': 0, 'stuck_buyers': 0})
                for field in ('buyers', 'buys', 'sells', 'stuck_buyers'):
                    self.assertIsNone(cells[field])
        creator_only = derived.metric_cells(trade_metrics([trade(1, 'Creator')], LAUNCH, 'Creator', now=NOW))
        self.assertEqual((creator_only['buyers'], creator_only['buys'], creator_only['stuck_buyer_usd']), (0, 0, 0.0))

    def test_single_anchor_low_volume_wallet_rates_survive_snapshot_to_claims(self):
        from census.fetch import build_snapshot
        from test_store import FixtureClient
        from test_solana import VECTORS

        vector = VECTORS['differs_206']
        client = FixtureClient()
        client.tokens = [(vector['mint'], 'MUSE', 'PoolA', LAUNCH, None),
                         ('Second', 'MUSE', 'PoolB', LAUNCH, None)]
        client.creators = {vector['mint']: 'LowVolService', 'Second': 'UnknownRateCreator'}
        client.curves = {vector['curve_pda']: vector['getAccountInfo_result_value']}
        base_rpc = client.rpc

        def rpc(method, params):
            if method == 'getSignaturesForAddress' and params[0] == 'UnknownRateCreator':
                raise FetchError('Fixture RPC error')
            return base_rpc(method, params)

        client.rpc = rpc
        snapshot = build_snapshot(client, anchors=1, fixed_path=self.path / 'missing.csv',
                                  store_path=self.path / 'store', trending_path=self.path / 'trending')
        rows = derived.copy_rows(snapshot)
        by_mint = {row['mint']: row for row in rows}
        self.assertFalse(by_mint[vector['mint']]['creator_high_volume'])
        self.assertFalse(by_mint[vector['mint']]['launched_via_high_volume'])
        self.assertIsNone(by_mint['Second']['creator_high_volume'])
        h2 = derived.repeat_creators(rows)
        self.assertEqual((h2['eligible_creators'], h2['rate_unknown_creators']), (2, 1))
        h3 = derived.high_volume_launchers(rows)
        self.assertEqual(h3['volume_unknown_copies'], 1)

    def test_anchor_export_includes_names_without_copies(self):
        snapshot = self.snapshot()
        snapshot['anchors'].append({'symbol': 'BETA', 'name': 'Beta', 'official_mints': ['Listed'],
                                    'candidates': [], 'search_status': 'not_started'})
        rows = derived.anchor_rows(snapshot)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]['sources'], 'fixed; trending searches')
        self.assertEqual(rows[0]['lookalike_after_hours_observed'], 24)
        self.assertIsNone(rows[0]['ticker_share_before_per_day'])
        self.assertTrue(rows[1]['has_listed_solana_mint'])
        self.assertIsNone(rows[1]['search_pages'])

    def test_h1_filters_tier_and_reports_unknown_listing(self):
        rows = [copy_row(), copy_row(mint='MintB'), copy_row('BETA', 'MintC'),
                copy_row('GAMMA', 'MintD', anchor_has_listed_solana_mint='true'),
                copy_row('DELTA', 'MintE', anchor_has_listed_solana_mint=''),
                copy_row('EPSILON', 'MintF', tier='ticker_share')]
        value = derived.other_chain_lookalikes(rows)
        self.assertEqual((value['copies'], value['anchors'], value['listing_unknown']), (3, 2, 1))
        self.assertEqual(value['top_anchors'], [{'anchor': 'ALFA', 'copies': 2}, {'anchor': 'BETA', 'copies': 1}])

    def test_h2_distinct_anchors_mints_signatures_and_high_volume_exclusion(self):
        rows = [copy_row(creator='Repeat', creation_signature='Sig'),
                copy_row('BETA', creator='Repeat'), copy_row('GAMMA', mint='MintB', creator='Repeat'),
                copy_row(creator='Service', creator_high_volume='true'),
                copy_row('BETA', creator='Service'), copy_row('BETA', creator='unknown'),
                copy_row(creator=None)]
        value = derived.repeat_creators(rows)
        self.assertEqual(value['wallets'], 1)
        self.assertEqual(value['top_wallet'], {'creator': 'Repeat', 'anchors': ['ALFA', 'BETA', 'GAMMA'],
                                              'copies': 2, 'creation_signatures': 1})
        self.assertEqual(value['rate_unknown_creators'], 1)

    def test_h3_launcher_role_and_global_wallet_flags(self):
        rows = [copy_row(launched_via='Service', launched_via_high_volume='true'),
                copy_row(mint='MintB', creator='Service', creator_high_volume=''),
                copy_row(mint='MintC', creator_high_volume='false'),
                copy_row(mint='MintD', creator=None)]
        value = derived.high_volume_launchers(rows)
        self.assertEqual((value['wallets'], value['copies'], value['share']), (1, 2, .5))
        self.assertEqual(value['volume_unknown_copies'], 1)

    def test_h4_open_final_and_unknown_rates(self):
        anchors = [anchor_row(trend_status='open', lookalike_before_per_day='1', lookalike_before_hours_watched='168',
                              lookalike_after_per_day='3', lookalike_after_hours_observed='12'),
                   anchor_row('BETA', trend_status='final', lookalike_before_per_day='2',
                              lookalike_before_hours_watched='168',
                              lookalike_after_per_day='1', lookalike_after_hours_observed='72'),
                   anchor_row('GAMMA', trend_status='open', lookalike_before_per_day=''),
                   anchor_row('DELTA', trend_status='trending_at_record_start'),
                   anchor_row('EPSILON', trend_status='open', lookalike_before_per_day='1',
                              lookalike_before_hours_watched='48',
                              lookalike_after_per_day='3', lookalike_after_hours_observed='30'),
                   anchor_row('ZETA', trend_status='open', lookalike_before_per_day='0',
                              lookalike_before_hours_watched='6',
                              lookalike_after_per_day='3', lookalike_after_hours_observed='30')]
        value = derived.trend_bursts([], anchors)
        # ALFA has 12 h after t0 and ZETA 6 h watched before: too few hours for a daily rate, so not measured.
        self.assertEqual((value['bursts'], value['measured_anchors'], value['eligible_anchors']), (1, 2, 5))
        self.assertEqual([row['anchor'] for row in value['anchors'] if row['burst']], ['EPSILON'])
        # Trend bursts stay in anchors.csv and the method page; they are not a headline claim (3 of 11 is no pattern).
        self.assertNotIn('H4', [claim for claim, _, _ in derived.HEADLINES])
        self.assertEqual(value['anchors'][0]['before_hours'], 168)
        self.assertIsNone(next(row for row in value['anchors'] if row['anchor'] == 'GAMMA')['before_per_day'])

    def test_h5_exact_decimal_sum_zero_unknown_and_empty_windows(self):
        rows = [copy_row(coverage='complete', stuck_buyer_usd='0.10'),
                copy_row(mint='MintB', coverage='complete', stuck_buyer_usd='0.20'),
                copy_row(mint='MintC', coverage='no_trades_seen'),
                copy_row(mint='MintD', coverage='trade_page_cap', stuck_buyer_usd='100'),
                copy_row(mint='MintE', tier='ticker_share', coverage='complete', stuck_buyer_usd='0')]
        value = derived.usd_kept_lookalike(rows)
        self.assertEqual(value['lookalike'], {'usd_kept': .3, 'measured': 2, 'total': 4, 'no_trades_seen': 1,
                                              'launch_second_usd': None, 'split_known': 0, 'after_launch_usd': None,
                                              'top_creators': [{'creator': 'Creator', 'copies': 2, 'usd': .3}]})
        self.assertEqual(value['ticker_share']['usd_kept'], 0)
        self.assertIsNone(derived.usd_kept_lookalike([copy_row()])['lookalike']['usd_kept'])

    def test_h5_names_the_creator_whose_copies_hold_the_most(self):
        rows = [copy_row(coverage='complete', stuck_buyer_usd='100', creator='Big'),
                copy_row(mint='MintB', coverage='complete', stuck_buyer_usd='60', creator='Big'),
                copy_row(mint='MintC', coverage='complete', stuck_buyer_usd='150', creator='Other'),
                copy_row(mint='MintD', coverage='complete', stuck_buyer_usd='500', creator='unknown'),
                copy_row(mint='MintE', coverage='window_open', stuck_buyer_usd='900', creator='Other')]
        value = derived.usd_kept_lookalike(rows)
        self.assertEqual(value['lookalike']['top_creators'], [{'creator': 'Big', 'copies': 2, 'usd': 160},
                                                             {'creator': 'Other', 'copies': 1, 'usd': 150}])
        self.assertIn("the most by one creator's copies: USD 160.00 in 2 copies of Big, USD 150.00 in 1 copies of Other",
                      derived.claim_text('H5', value)[0])
        self.assertEqual(derived.usd_kept_lookalike([copy_row(coverage='complete', stuck_buyer_usd='5', creator='unknown')])
                         ['lookalike']['top_creators'], [])

    def test_h5_launch_second_part_is_reported_with_its_count(self):
        rows = [copy_row(coverage='complete', stuck_buyer_usd='100', stuck_launch_second_usd='90'),
                copy_row(mint='MintB', coverage='complete', stuck_buyer_usd='10', stuck_launch_second_usd='0'),
                copy_row(mint='MintC', coverage='complete', stuck_buyer_usd='5', stuck_launch_second_usd='')]
        value = derived.usd_kept_lookalike(rows)
        self.assertEqual((value['lookalike']['usd_kept'], value['lookalike']['launch_second_usd'],
                          value['lookalike']['split_known']), (115, 90, 2))
        text, count = derived.claim_text('H5', value)
        self.assertIn('USD 115.00, of which USD 90.00 is 48-hour buy volume by wallets whose first buy came in the launch second', text)
        self.assertIn('3 of 3 lookalike copies measured; launch-second split known for 2 of them', count)
        # Later buyers are given apart only when every measured copy has the split.
        self.assertIsNone(value['lookalike']['after_launch_usd'])
        value = derived.usd_kept_lookalike(rows[:2])
        self.assertEqual(value['lookalike']['after_launch_usd'], 20)
        text, _ = derived.claim_text('H5', value)
        self.assertIn('USD 110.00, of which USD 90.00 is 48-hour buy volume by wallets whose first buy came in the launch second and USD 20.00 '
                      'by wallets that first bought later', text)

    def test_h6_known_false_is_in_denominator_blank_is_not(self):
        rows = [copy_row(no_sells_seen_48h='true'), copy_row(mint='MintB', no_sells_seen_48h='false'),
                copy_row(mint='MintC', no_sells_seen_48h=''),
                copy_row(mint='MintD', tier='ticker_share', no_sells_seen_48h=False)]
        self.assertEqual(derived.no_sells_seen(rows), {'lookalike': {'true': 1, 'known': 2, 'total': 3},
                                                     'ticker_share': {'true': 0, 'known': 1, 'total': 1}})

    def test_h7_labels_evaluator_with_missing_pairs_and_unscored_labels(self):
        rows = [copy_row(mint='A'), copy_row(mint='B'), copy_row(mint='C', tier='ticker_share'),
                copy_row(mint='D', tier='ticker_share'), copy_row(mint='E'), copy_row(mint='F')]
        pairs = [pair('A', 'copy', '$Al-fa'), pair('B', 'namesake'), pair('C', 'copy'),
                 pair('D', 'official'), pair('E', 'derivative'), pair('F', ''),
                 pair('MissingPositive', 'copy'), pair('MissingNegative', 'official'), pair('Uncertain', 'unsure')]
        value = derived.tier_precision_recall(rows, pairs=pairs)
        self.assertEqual(value['precision']['lookalike'], {'value': .5, 'copy': 1, 'negative': 1, 'scored': 2})
        self.assertEqual(value['precision']['ticker_share']['value'], .5)
        self.assertEqual((value['recall'], value['found'], value['labelled_copies']), (2 / 3, 2, 3))
        self.assertEqual((value['unsure'], value['derivative'], value['blank'], value['absent_pairs']), (1, 1, 1, 3))
        self.assertEqual(value['labelled'], 6)

    def test_h8_exhaustive_coverage_and_searches(self):
        statuses = ['complete', 'no_trades_seen', 'trade_page_cap', 'window_open', 'immature',
                    'not_fetched', 'trades_unavailable', 'missing_launch', 'repeated_cursor']
        rows = [copy_row(mint=str(index), coverage=status,
                         creator_method='bonding_curve' if index == 0 else 'fee_payer' if index == 1 else 'unknown',
                         returned_today='true' if index < 5 else 'false' if index < 8 else '',
                         first_seen_at='2026-12-01T00:40:01Z' if index in (4, 5, 6, 7) else '2026-12-02T00:40:01Z')
                for index, status in enumerate(statuses)]
        anchors = [anchor_row(), anchor_row('BETA', search_status='search_page_cap'),
                   anchor_row('GAMMA', search_status='daily_cap')]
        value = derived.coverage(rows, anchors)
        self.assertEqual(value['copies'], 9)
        self.assertEqual(value['creators'], {'curve': 1, 'fee_payer': 1, 'unknown': 7})
        self.assertEqual(value['windows'], {'complete': 1, 'no_trades_seen': 1, 'page_cap': 1,
                                            'open': 2, 'unavailable': 4})
        self.assertEqual(value['names'], {'total': 3, 'fully_searched': 1, 'page_capped': 1, 'other': 1})
        self.assertEqual(value['search'], {'returned': 5, 'not_returned': 3, 'unknown': 1, 'seen_earlier': 4})
        self.assertIn("today's search returned 5, seen earlier but not returned 3 of 4 first seen on an earlier day, "
                      "unknown 1",
                      derived.claim_text('H8', value)[0])

    def test_coin_link_column_and_claim_h9(self):
        self.assertEqual([derived.link_cell(value) for value in (['website', 'x'], [], None)], ['website;x', 'none', None])
        rows = [{'anchor': 'XLM', 'tier': 'lookalike', 'coin_link_match': 'website;x', 'good_gt_score': 'true'},
                {'anchor': 'XLM', 'tier': 'lookalike', 'coin_link_match': 'x', 'good_gt_score': 'false'},
                {'anchor': 'HBAR', 'tier': 'lookalike', 'coin_link_match': 'website'},
                {'anchor': 'HBAR', 'tier': 'lookalike', 'coin_link_match': 'none'},
                {'anchor': 'XMR', 'tier': 'lookalike', 'coin_link_match': ''},
                {'anchor': 'XMR', 'tier': 'ticker_share', 'coin_link_match': 'none'}]
        value = derived.coin_link_copies(rows)
        self.assertEqual(value['lookalike'], {'known': 4, 'total': 5, 'matched': 3, 'names': 2, 'gt_known': 2, 'gt_good': 1,
                                              'website': 2, 'x': 2, 'telegram': 0,
                                              'top_anchors': [{'anchor': 'XLM', 'matched': 2},
                                                              {'anchor': 'HBAR', 'matched': 1}], 'top_fixed': []})
        self.assertEqual(value['ticker_share']['known'], 1)
        statement, count = derived.claim_text('H9', value)
        self.assertIn("lookalike: 3 of 4 copies whose token info was read list the coin's own website, X account or "
                      "Telegram (website 2, X 2, Telegram 0); 1 of 2 of them with a GT Score read had 75 or more, the "
                      "bar of megafilter's good_gt_score check; top: XLM (2), HBAR (1)", statement)
        self.assertEqual(count, 'lookalike: 4 of 5 token info read; ticker_share: 1 of 1 token info read')

    def test_link_list_names_the_matched_links_and_the_gt_score_bar(self):
        info = {'status': 'available', 'coin_id': None, 'source': 'info', 'websites': ['https://www.stellar.org/x'],
                'twitter_handle': '@StellarOrg', 'telegram_handle': None, 'gt_score': 75.0}
        snapshot = {'date': '2026-12-04', 'anchors': [
            {'symbol': 'XLM', 'coin_ids': ['stellar'],
             'coin_links': {'stellar': {'homepage': ['https://www.stellar.org/'], 'twitter': 'stellarorg', 'telegram': None}},
             'candidates': [{'mint': 'MintA', 'name': 'Stellar', 'classification': 'copy', 'tier': 'lookalike',
                             'launch_time': '2026-12-01T00:00:00Z', 'token_info': info},
                            {'mint': 'MintB', 'name': 'Stellar', 'classification': 'copy', 'tier': 'lookalike',
                             'token_info': {**info, 'websites': [], 'twitter_handle': 'other', 'gt_score': 10.0}},
                            {'mint': 'MintC', 'name': 'Stellar', 'classification': 'official', 'token_info': info}]}]}
        rows = derived.link_list_rows(snapshot)
        self.assertEqual(rows, [{'snapshot_date': '2026-12-04', 'anchor': 'XLM', 'coingecko_ids': 'stellar', 'mint': 'MintA',
                                 'token_name': 'Stellar', 'tier': 'lookalike', 'launch_time': '2026-12-01T00:00:00Z',
                                 'matched': 'website;x', 'website': 'stellar.org', 'x': 'stellarorg', 'telegram': None,
                                 'good_gt_score': True}])
        self.assertEqual([derived.good_score(value) for value in ({'gt_score': 74.9}, {'gt_score': None}, None)],
                         [False, None, None])

    def test_usd_in_copies_with_no_trade_in_24h_claim_h10(self):
        def row(usd, volume, tier='lookalike', coverage='complete'):
            return {'tier': tier, 'coverage': coverage, 'stuck_buyer_usd': usd, 'volume_24h_usd': volume}
        rows = [row('100.50', '0'), row('50', '7.25'), row('20', ''), row('', '0', coverage='window_open'),
                row('9', '0', 'ticker_share')]
        value = derived.usd_in_quiet_copies(rows)
        self.assertEqual(value['lookalike'], {'usd_kept': 170.5, 'measured': 3, 'quiet_usd': 100.5, 'quiet': 1,
                                              'unread': 1, 'unread_usd': 20.0, 'volume_known': 3, 'no_trade_24h': 2,
                                              'total': 4})
        statement, count = derived.claim_text('H10', value)
        self.assertIn('lookalike: USD 100.50 of the USD 170.50 bought by buyers with no sale in the trade rows is in 1 of 3 measured '
                      'copies with no trade in the 24 hours before the snapshot; 2 of 3 copies with a known 24 h volume '
                      'had no trade', statement)
        self.assertIn('lookalike: 24 h volume read for 3 of 4 copies; 1 measured copies unread', count)
        unread = derived.usd_in_quiet_copies([row('10', '')])['lookalike']
        self.assertIsNone(unread['quiet_usd'])
        self.assertEqual(derived.claim_text('H10', derived.usd_in_quiet_copies([row('10', '')]))[0],
                         'lookalike: 24 h volume of measured copies not read yet; ticker_share: 24 h volume of measured copies not read yet.')

    def test_empty_claims_have_unknown_rates_and_usd(self):
        summary = derived.summarize([], [], [])
        self.assertEqual(len(summary['claims']), 9)
        self.assertIsNone(summary['claims']['H3']['value']['share'])
        self.assertIsNone(summary['claims']['H5']['value']['lookalike']['usd_kept'])
        self.assertIsNone(summary['claims']['H7']['value']['recall'])
        self.assertIn('0 of 0 lookalike copies measured', summary['claims']['H5']['count'])

    def test_cli_exports_then_claims_can_be_regenerated_without_snapshot(self):
        source = self.path / 'snapshot'
        out = self.path / 'derived'
        labels = self.path / 'pairs.csv'
        claims = self.path / 'CLAIMS.md'
        write_json(source / 'snapshot.json', self.snapshot())
        derived.write_csv(labels, ['anchor', 'mint', 'label', 'note'], [pair('MintA', 'copy')])
        args = ['--out', str(out), '--pairs', str(labels), '--claims', str(claims)]
        self.assertEqual(self.call(derived.main, ['--snapshot', str(source)] + args)[0], 0)
        summary = json.loads((out / 'summary.json').read_text())
        self.assertEqual(summary['claims']['H5']['value']['lookalike']['usd_kept'], 10)
        self.assertEqual(summary['claims']['H5']['value']['ticker_share']['usd_kept'], None)
        for claim_id, function, _ in derived.HEADLINES:
            self.assertIn('| ' + claim_id + ' |', claims.read_text())
            self.assertEqual(summary['claims'][claim_id]['function'], function.__name__)
            self.assertTrue(summary['claims'][claim_id]['definition'])
            self.assertTrue(summary['claims'][claim_id]['count'])
        before = claims.read_text()
        (source / 'snapshot.json').unlink()
        self.assertEqual(self.call(derived.main, args)[0], 0)
        self.assertEqual(claims.read_text(), before)
        self.assertEqual(self.call(recheck.main, ['--derived', str(out), '--pairs', str(labels)])[0], 0)

    def test_csv_errors_and_missing_labels_do_not_produce_claims(self):
        path = self.path / 'bad.csv'
        for text in ('wrong,headers\n', 'a,b\n1\n', 'a,b\n1,2,3\n'):
            path.write_text(text)
            with self.assertRaises(ValueError):
                derived.read_csv(path, ['a', 'b'])
        self.assertEqual(self.call(derived.main, ['--pairs', str(self.path / 'missing')])[0], 1)


class FakeClient:
    def __init__(self, result=None, account=None):
        self.result = result or {'data': [trade(1)], 'complete': True, 'reason': None}
        self.account = account
        self.requests = []

    def now(self):
        return NOW

    def cg(self, path, **params):
        self.requests.append((path, params))
        if isinstance(self.result, Exception):
            raise self.result
        return {'data': self.result['data'], 'meta': {}}

    def rpc(self, method, params):
        self.requests.append((method, params))
        if isinstance(self.account, Exception):
            raise self.account
        return {'value': self.account}


class RecheckTests(TemporaryTests):
    def files(self):
        copies = [copy_row()]
        anchors = [anchor_row()]
        pairs = [pair('MintA', 'copy')]
        derived.write_csv(self.path / 'copies.csv', derived.COPY_FIELDS, copies)
        derived.write_csv(self.path / 'anchors.csv', derived.ANCHOR_FIELDS, anchors)
        derived.write_csv(self.path / 'pairs.csv', ['anchor', 'mint', 'label', 'note'], pairs)
        write_json(self.path / 'summary.json', derived.summarize(copies, anchors, pairs))
        return ['--derived', str(self.path), '--pairs', str(self.path / 'pairs.csv')]

    def test_pass_prints_every_claim(self):
        status, output = self.call(recheck.main, self.files())
        self.assertEqual(status, 0)
        self.assertEqual(len(output.splitlines()), 9)
        for claim_id, _, _ in derived.HEADLINES:
            self.assertIn('PASS ' + claim_id + ' ', output)

    def test_fail_for_changed_csv_value(self):
        args = self.files()
        derived.write_csv(self.path / 'copies.csv', derived.COPY_FIELDS, [copy_row(tier='ticker_share')])
        status, output = self.call(recheck.main, args)
        self.assertEqual(status, 1)
        self.assertIn('FAIL H1 expected ', output)
        self.assertIn(' got ', output)
        self.assertIn('PASS H8 ', output)

    def test_fail_for_changed_or_missing_summary_claim(self):
        args = self.files()
        path = self.path / 'summary.json'
        summary = json.loads(path.read_text())
        summary['claims']['H8']['value']['copies'] = 999
        del summary['claims']['H3']
        write_json(path, summary)
        status, output = self.call(recheck.main, args)
        self.assertEqual(status, 1)
        self.assertIn('FAIL H8 expected ', output)
        self.assertIn('FAIL H3 expected ', output)

    def test_missing_or_malformed_input_fails(self):
        args = self.files()
        (self.path / 'anchors.csv').unlink()
        self.assertEqual(self.call(recheck.main, args)[0], 1)
        self.assertEqual(self.call(recheck.main, ['--pairs', str(self.path / 'missing')])[0], 1)
        (self.path / 'summary.json').write_text('[]')
        derived.write_csv(self.path / 'anchors.csv', derived.ANCHOR_FIELDS, [])
        self.assertEqual(self.call(recheck.main, args)[0], 1)

    def test_live_without_key_exits_two_before_any_network(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(recheck, 'LiveClient') as client:
            status, output = self.call(recheck.main, ['--live', '2'])
        self.assertEqual(status, 2)
        self.assertIn('needs COINGECKO_API_KEY', output)
        client.assert_not_called()

    def test_live_seed_closed_windows_and_distinct_mints(self):
        rows = [copy_row(mint='Mint' + str(index), **derived.metric_cells(
                    trade_metrics([trade(1)], LAUNCH, 'Creator', now=NOW))) for index in range(5)]
        rows += [copy_row('BETA', mint='Mint0'), copy_row(mint='Young', launch_time=iso(NOW - timedelta(hours=47))),
                 copy_row(mint='Missing', launch_time='')]
        outputs = []
        for _ in range(2):
            client = FakeClient()
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                status = recheck.live_recheck(rows, 3, 42, client)
            self.assertEqual(status, 0)
            self.assertEqual(len(client.requests), 3)
            for _, params in client.requests:
                self.assertEqual(params['to'] - params['from'], 48 * 3600)
            outputs.append(output.getvalue())
        self.assertEqual(outputs[0], outputs[1])
        self.assertIn('seed=42 requested=3 eligible=5 sampled=3', outputs[0])
        self.assertEqual(outputs[0].count('LIVE match'), 3)

    def test_other_chain_lookalikes_leave_out_unlisted_names(self):
        rows = [copy_row('ALFA', mint='A'), copy_row('MEMEPOOL', mint='B', anchor_listed_on_coingecko=False),
                copy_row('SOLCOIN', mint='C', anchor_has_listed_solana_mint=True)]
        value = derived.other_chain_lookalikes(rows)
        self.assertEqual((value['copies'], value['anchors']), (1, 1))
        self.assertEqual(value['top_anchors'], [{'anchor': 'ALFA', 'copies': 1}])

    def test_other_chain_lookalikes_name_the_most_copied_fixed_big_coins(self):
        rows = ([copy_row('MEME', mint=f'M{i}') for i in range(3)] + [copy_row('XLM', mint=f'X{i}') for i in range(2)]
                + [copy_row('HBAR', mint='H0')])
        anchors = [{'symbol': 'MEME', 'sources': 'trending searches'}, {'symbol': 'XLM', 'sources': 'fixed; trending searches'},
                   {'symbol': 'HBAR', 'sources': 'fixed'}]
        value = derived.other_chain_lookalikes(rows, anchors)
        self.assertEqual(value['top_anchors'][0], {'anchor': 'MEME', 'copies': 3})
        self.assertEqual(value['top_fixed'], [{'anchor': 'XLM', 'copies': 2}, {'anchor': 'HBAR', 'copies': 1}])
        self.assertIn('; big coins from other chains: XLM (2), HBAR (1).', derived.claim_text('H1', value)[0])
        self.assertEqual(derived.other_chain_lookalikes(rows)['top_fixed'], [])

    def test_coin_link_copies_name_the_fixed_big_coins_most_often_matched(self):
        rows = [dict(copy_row('MEME', mint='M1'), coin_link_match='x'), dict(copy_row('MEME', mint='M2'), coin_link_match='x'),
                dict(copy_row('XLM', mint='X1'), coin_link_match='website;x'), dict(copy_row('XLM', mint='X2'), coin_link_match='none')]
        anchors = [{'symbol': 'MEME', 'sources': 'trending pools'}, {'symbol': 'XLM', 'sources': 'fixed'}]
        value = derived.coin_link_copies(rows, anchors)['lookalike']
        self.assertEqual(value['top_anchors'][0], {'anchor': 'MEME', 'matched': 2})
        self.assertEqual(value['top_fixed'], [{'anchor': 'XLM', 'matched': 1}])
        self.assertIn('; big coins from other chains: XLM (1)', derived.claim_text('H9', derived.coin_link_copies(rows, anchors))[0])

    def test_h9_holds_the_real_tokens_to_the_same_gt_score_bar(self):
        rows = [dict(copy_row('XLM', mint='X1'), coin_link_match='x', good_gt_score='false')]
        snapshot_anchors = [{'symbol': 'JUP', 'coin_ids': ['jupiter'], 'official_mints': ['J1', 'J2'],
                             'real_gt_scores': {'J1': 89.6, 'J2': None}},
                            {'symbol': 'BONK', 'coin_ids': ['bonk'], 'official_mints': ['B1'], 'real_gt_scores': {'B1': 59.6}},
                            {'symbol': 'XLM', 'coin_ids': ['stellar'], 'official_mints': []},
                            {'symbol': 'NEW', 'coin_ids': ['new'], 'official_mints': ['N1'], 'real_gt_scores': {'N1': None}}]
        anchors = derived.anchor_rows({'anchors': snapshot_anchors})
        self.assertEqual({row['symbol']: row['real_token_gt_score'] for row in anchors},
                         {'BONK': 59.6, 'JUP': 89.6, 'NEW': None, 'XLM': None})
        # As written to anchors.csv and read back: strings, blanks for unread.
        with tempfile.TemporaryDirectory() as folder:
            derived.write_csv(Path(folder) / 'anchors.csv', derived.ANCHOR_FIELDS, anchors)
            with (Path(folder) / 'anchors.csv').open(newline='', encoding='utf-8') as stream:
                as_read = list(csv.DictReader(stream))
        value = derived.coin_link_copies(rows, as_read)
        self.assertEqual(value['real_tokens'], {'names': 3, 'known': 2, 'good': 1})
        statement, count = derived.claim_text('H9', value)
        self.assertIn('real tokens: 1 of 2 Solana tokens CoinGecko lists for these names with a GT Score read had 75 or more',
                      statement)
        self.assertIn('; real tokens: 2 of 3 GT Scores read', count)

    def test_live_samples_only_measured_windows(self):
        client = FakeClient()
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            status = recheck.live_recheck([copy_row(mint='Unmeasured')], 1, 0, client)
        self.assertEqual(status, 0)
        self.assertEqual(client.requests, [])
        self.assertIn('eligible=0 sampled=0', output.getvalue())

    def test_live_lists_metric_differences_including_unknown_to_measured(self):
        row = copy_row(**derived.metric_cells(trade_metrics([trade(1)], LAUNCH, 'Creator', now=NOW)))
        row['buyers'] = '8'
        row['stuck_buyer_usd'] = ''
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            status = recheck.live_recheck([row], 1, 0, FakeClient())
        self.assertEqual(status, 1)
        self.assertIn('LIVE differs ALFA MintA', output.getvalue())
        self.assertIn('buyers expected=8.0 got=1.0', output.getvalue())
        self.assertIn('stuck_buyer_usd expected=unknown got=10.0', output.getvalue())

    def test_live_pump_curve_creator_and_role_exclusion(self):
        # A generated base58 address with the pump suffix, not a captured mint.
        mint = '1' * 29 + 'pump'
        wallet = b58encode(bytes([7]) * 32)
        account = {'owner': PUMP, 'data': [base64.b64encode(b'\0' * 49 + bytes([7]) * 32).decode(), 'base64']}
        trades = [trade(1, wallet=wallet), trade(2, wallet='Service'), trade(3)]
        metric = trade_metrics(trades, LAUNCH, wallet, now=NOW, exclude={'Service'})
        row = copy_row(mint=mint, creator=wallet, creator_method='bonding_curve', launched_via='Service',
                       **derived.metric_cells(metric))
        client = FakeClient({'data': trades}, account)
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            status = recheck.live_recheck([row], 1, 0, client)
        self.assertEqual(status, 0)
        self.assertEqual(client.requests[0][0], 'getAccountInfo')
        self.assertIn('LIVE match', output.getvalue())
        row['creator'] = 'OldCreator'
        with contextlib.redirect_stdout(output):
            status = recheck.live_recheck([row], 1, 0, FakeClient({'data': trades}, account))
        self.assertEqual(status, 1)
        self.assertIn('curve creator expected=OldCreator got=' + wallet, output.getvalue())

    def test_live_unavailable_checks_are_never_matches_or_error_echoes(self):
        client = FakeClient(FetchError('private-response-marker'), FetchError('private-response-marker'))
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            status = recheck.live_recheck([copy_row(mint='1' * 29 + 'pump', coverage='complete')], 1, 0, client)
        self.assertEqual(status, 1)
        self.assertIn('curve creator check unavailable', output.getvalue())
        self.assertIn('trade window check incomplete', output.getvalue())
        self.assertNotIn('private-response-marker', output.getvalue())
        self.assertNotIn('LIVE match', output.getvalue())

    def test_live_transport_is_fresh_public_and_reads_key_per_request(self):
        requests = []

        def opener(request, timeout):
            requests.append(request)
            return io.BytesIO(json.dumps({'result': {}} if request.data else {}).encode())

        client = recheck.LiveClient(cache=self.path / 'cache', opener=opener, now=lambda: NOW,
                                    sleep=lambda delay: None, monotonic=lambda: 0, retries=0)
        with patch.dict(os.environ, {'COINGECKO_API_KEY': 'invented-key-one',
                                    'SOLANA_RPC_URL': 'https://private.invalid/invented-secret'}, clear=True):
            client.cg('/same')
            os.environ['COINGECKO_API_KEY'] = 'invented-key-two'
            client.cg('/same')
            client.rpc('getAccountInfo', ['Invented', {'encoding': 'base64'}])
        self.assertEqual(len(requests), 3)
        headers = [{key.lower(): value for key, value in request.header_items()} for request in requests[:2]]
        self.assertEqual(headers[0]['x-cg-pro-api-key'], 'invented-key-one')
        self.assertEqual(headers[1]['x-cg-pro-api-key'], 'invented-key-two')
        self.assertEqual(requests[2].full_url, RPC_DEFAULT)
        for path in (self.path / 'cache').glob('*'):
            self.assertNotIn('invented-key', path.read_text())
            self.assertNotIn('invented-secret', path.read_text())

    def test_live_cli_dispatch_and_temporary_cache_cleanup(self):
        args = self.files()
        with patch.dict(os.environ, {'COINGECKO_API_KEY': 'invented-key'}), \
                patch.object(recheck, 'LiveClient') as client, \
                patch.object(recheck, 'live_recheck', return_value=0) as live:
            status, _ = self.call(recheck.main, args + ['--live', '3', '--seed', '19'])
        self.assertEqual(status, 0)
        self.assertEqual(live.call_args.args[1:3], (3, 19))
        self.assertFalse(Path(client.call_args.kwargs['cache']).exists())
