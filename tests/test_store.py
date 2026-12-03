import json
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from census.common import iso, parse_time
from census.fetch import DailyCapReached, FetchError, build_snapshot, wallet_rate
from census.solana import TOKEN_CLASSIC
from census.store import Store
from fixtures import LAUNCH, NOW, pools, trade, trending
from test_solana import VECTORS


class FixtureClient:
    """No transport: record every requested API/RPC operation across daily runs."""
    def __init__(self, now=NOW):
        self.date = now
        self.calls = {'cg': 0, 'rpc': 0}
        self.requests = []
        self.coins = []
        self.search_trending = trending('MUSE')
        self.pool_trending = pools()
        self.tokens = [('Final', 'MUSE', 'FinalPool', LAUNCH, None),
                       ('Empty', 'MUSE', 'EmptyPool', LAUNCH, None),
                       ('Open', 'MUSE', 'OpenPool', iso(NOW - timedelta(hours=1)), None)]
        self.creators = {}
        self.curves = {}
        self.mint_accounts = {}
        self.signature_error = False
        self.trade_error = False
        self.info_error = False
        self.info = {}
        self.volumes = {}
        self.cap = None

    def now(self):
        return self.date

    def clean(self, value):
        return value

    def cg(self, path, **params):
        if self.cap is not None and self.calls['cg'] >= self.cap:
            raise DailyCapReached('Fixture cap')
        self.calls['cg'] += 1
        self.requests.append(('cg', path, params))
        if path == '/coins/list':
            return self.coins
        if path == '/search/trending':
            return self.search_trending
        if path.endswith('/trending_pools'):
            return self.pool_trending
        if path.endswith('/search/pools'):
            return pools(*(row for row in self.tokens if row[1] == params['query'])) if params['page'] == 1 else pools()
        if path.endswith('/trades/range'):
            if self.trade_error:
                raise FetchError('Fixture error')
            mint = path.split('/')[-3]
            launch = parse_time(next(row[3] for row in self.tokens if row[0] == mint))
            rows = [] if mint == 'Empty' else [
                trade(1, 'SharedCreator', timestamp=iso(launch + timedelta(minutes=10))),
                trade(2, 'Buyer', timestamp=iso(launch + timedelta(minutes=20)))]
            return {'data': rows, 'meta': {'next_cursor': None}}
        if self.info_error:
            raise FetchError('Fixture error')
        if '/tokens/multi/' in path:
            return {'data': [{'attributes': {'address': mint, 'volume_usd': {'h24': self.volumes.get(mint, '0')}}}
                             for mint in path.rsplit('/', 1)[-1].split(',')]}
        if path.startswith('/coins/'):
            return {'id': path.split('/')[-1], 'links': {'homepage': ['https://muse.example/'],
                                                         'twitter_screen_name': 'muse', 'telegram_channel_identifier': ''}}
        mint = path.split('/')[-2]
        return {'data': {'attributes': {'address': mint, 'coingecko_coin_id': None, 'websites': [],
                                        **self.info.get(mint, {})}}}

    def rpc(self, method, params):
        self.calls['rpc'] += 1
        self.requests.append(('rpc', method, params))
        if self.signature_error:
            raise FetchError('Fixture error')
        if method == 'getEpochInfo':
            return {'epoch': 900}
        if method == 'getMultipleAccounts':
            return {'value': [self.mint_accounts.get(mint, {'owner': TOKEN_CLASSIC}) for mint in params[0]]}
        if method == 'getAccountInfo':
            return {'value': self.curves.get(params[0])}
        if method == 'getSignaturesForAddress':
            return [{'signature': params[0] + 'Creation', 'err': None, 'blockTime': int(self.date.timestamp())}]
        return {'meta': {'err': None}, 'transaction': {'message': {
            'accountKeys': [self.creators.get(params[0].removesuffix('Creation'), 'SharedCreator')]}}}


class StoreTests(unittest.TestCase):
    def setUp(self):
        Path('/tmp/ptA').mkdir(exist_ok=True)
        folder = tempfile.TemporaryDirectory(dir='/tmp/ptA')
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)
        self.store = Store(self.path / 'store')

    def snapshot(self, client, **kwargs):
        options = dict(anchors=1, fixed_path=self.path / 'missing.csv', store_path=self.store.path,
                       trending_path=self.path / 'trending')
        options.update(kwargs)
        return build_snapshot(client, **options)

    def test_final_parts_reused_across_days_open_window_retried(self):
        first = self.snapshot(FixtureClient())
        self.assertEqual(first['anchors'][0]['summary']['no_trades_seen'], 1)
        second_client = FixtureClient(NOW + timedelta(days=1))
        second = self.snapshot(second_client)
        requests = [(path, params) for service, path, params in second_client.requests if service == 'cg']
        # The open window (launched 1 h before the first run) is not fetched until it has closed.
        self.assertEqual([path for path, _ in requests if path.endswith('/trades/range')], [])
        rows = {row['mint']: row for row in second['anchors'][0]['candidates']}
        self.assertEqual(rows['Open']['metrics']['coverage'], 'window_open')
        self.assertFalse(any(path.endswith(('/Final/info', '/Empty/info', '/Open/info')) for path, _ in requests))
        self.assertEqual(second_client.calls['rpc'], 0)
        self.assertEqual(second['anchors'][0]['summary']['stuck_buyer_usd'], 10)
        self.assertEqual(self.store.read('mints/Final.json')['metrics']['stuck_buyer_usd'], 10)
        self.assertNotIn('trades', self.store.read('mints/Open.json'))
        third_client = FixtureClient(NOW + timedelta(days=3))
        self.snapshot(third_client)
        self.assertIn('trades', self.store.read('mints/Open.json'))

    def test_creator_recovery_reuses_final_trades_and_reexcludes_creator(self):
        client = FixtureClient()
        client.tokens = client.tokens[:1]
        client.signature_error = True
        first = self.snapshot(client)
        self.assertEqual(first['anchors'][0]['candidates'][0]['metrics']['stuck_buyer_usd'], 20)
        retry = FixtureClient(NOW + timedelta(days=1))
        retry.tokens = retry.tokens[:1]
        second = self.snapshot(retry)
        self.assertEqual(second['anchors'][0]['candidates'][0]['metrics']['stuck_buyer_usd'], 10)
        self.assertFalse(any(path.endswith('/trades/range') for service, path, _ in retry.requests if service == 'cg'))
        self.assertTrue(any(method == 'getTransaction' for service, method, _ in retry.requests if service == 'rpc'))

    def test_incomplete_parts_retried_next_day(self):
        first = FixtureClient()
        first.tokens = first.tokens[:1]
        first.trade_error = first.info_error = True
        self.snapshot(first)
        self.assertNotIn('trades', self.store.read('mints/Final.json'))
        second = FixtureClient(NOW + timedelta(days=1))
        second.tokens = second.tokens[:1]
        self.snapshot(second)
        paths = [path for service, path, _ in second.requests if service == 'cg']
        self.assertIn('/onchain/networks/solana/tokens/Final/info', paths)
        self.assertIn('/onchain/networks/solana/tokens/Final/trades/range', paths)
        self.assertEqual(second.calls['rpc'], 0)

    def test_budget_exhaustion_preserves_later_stored_final_copies(self):
        first = FixtureClient()
        first.tokens = first.tokens[:1]
        self.snapshot(first)
        second = FixtureClient(NOW + timedelta(days=1))
        second.tokens = first.tokens + [('New', 'MUSE', 'NewPool', iso(NOW), None)]
        second.cap = 5
        result = self.snapshot(second)
        rows = {row['mint']: row for row in result['anchors'][0]['candidates']}
        self.assertEqual(result['status'], 'partial')
        self.assertEqual(rows['Final']['metrics']['stuck_buyer_usd'], 10)
        self.assertIsNone(rows['New']['metrics']['stuck_buyer_usd'])
        self.assertEqual(result['anchors'][0]['summary']['measured_copies'], 1)
        # Stored parts cost no RPC; the only reads are the new copy's mint facts.
        self.assertEqual([(method, params[0] if method == 'getMultipleAccounts' else None)
                          for service, method, params in second.requests if service == 'rpc'],
                         [('getEpochInfo', None), ('getMultipleAccounts', ['New'])])
        self.assertEqual(rows['New']['mint_facts']['token_program'], 'token')

    def test_copies_seen_earlier_stay_in_the_census_by_address(self):
        first = self.snapshot(FixtureClient())
        second = FixtureClient(NOW + timedelta(days=1))
        # Search no longer returns Empty or Open; Empty has meanwhile become a listed mint.
        second.tokens = second.tokens[:1]
        second.coins = [{'id': 'other', 'symbol': 'oth', 'name': 'Other', 'platforms': {'solana': 'Empty'}}]
        result = self.snapshot(second)
        anchor = result['anchors'][0]
        rows = {row['mint']: row for row in anchor['candidates']}
        self.assertEqual(sorted(rows), ['Final', 'Open'])
        self.assertEqual((rows['Final']['returned_today'], rows['Open']['returned_today']), (True, False))
        self.assertEqual({row['first_seen_at'] for row in rows.values()}, {first['as_of']})
        self.assertEqual(anchor['first_searched_at'], first['as_of'])
        self.assertEqual(rows['Open']['metrics']['coverage'], 'window_open')
        capped = FixtureClient(NOW + timedelta(days=2))
        capped.cap = 3
        result = self.snapshot(capped)
        rows = {row['mint']: row for row in result['anchors'][0]['candidates']}
        # The cap stopped the search, so whether today's search returns them is unknown.
        self.assertEqual(sorted(rows), ['Empty', 'Final', 'Open'])
        self.assertEqual({row['returned_today'] for row in rows.values()}, {None})
        self.assertEqual(rows['Final']['metrics']['stuck_buyer_usd'], 10)

    def test_copy_listing_the_coins_own_links_is_matched_also_when_carried(self):
        client = FixtureClient()
        client.info = {'Final': {'websites': ['https://www.muse.example/about'], 'twitter_handle': '@Muse'},
                       'Empty': {'websites': ['https://pump.fun/coin/Empty'], 'twitter_handle': 'someone'}}
        first = self.snapshot(client)
        rows = {row['mint']: row for row in first['anchors'][0]['candidates']}
        self.assertEqual(rows['Final']['coin_link_match'], ['website', 'x'])
        self.assertEqual(rows['Empty']['coin_link_match'], [])
        self.assertEqual([path for _, path, _ in client.requests if path == '/coins/muse'], ['/coins/muse'])
        second = FixtureClient(NOW + timedelta(days=1))
        second.tokens = second.tokens[1:2]
        rows = {row['mint']: row for row in self.snapshot(second)['anchors'][0]['candidates']}
        self.assertFalse(rows['Final']['returned_today'])
        self.assertEqual(rows['Final']['coin_link_match'], ['website', 'x'])
        self.assertFalse(any(path == '/coins/muse' or path.endswith('/Final/info') for _, path, _ in second.requests))

    def test_each_copy_carries_its_24h_volume_from_one_batched_read(self):
        client = FixtureClient()
        client.volumes = {'Final': '12.5'}
        rows = {row['mint']: row for row in self.snapshot(client)['anchors'][0]['candidates']}
        self.assertEqual((rows['Final']['volume_24h_usd'], rows['Empty']['volume_24h_usd']), ('12.5', '0'))
        reads = [path for _, path, _ in client.requests if '/tokens/multi/' in path]
        self.assertEqual(reads, ['/onchain/networks/solana/tokens/multi/Empty,Final,Open'])
        second = FixtureClient(NOW + timedelta(days=1))
        second.tokens = second.tokens[:1]
        second.volumes = {'Open': '3'}
        rows = {row['mint']: row for row in self.snapshot(second)['anchors'][0]['candidates']}
        self.assertFalse(rows['Open']['returned_today'])
        self.assertEqual(rows['Open']['volume_24h_usd'], '3')

    def test_token_info_stored_before_links_stays_unknown_without_a_call(self):
        self.store.write('mints/Final.json', {'token_info': {'status': 'available', 'coin_id': None}})
        client = FixtureClient()
        client.tokens = client.tokens[:1]
        row = self.snapshot(client)['anchors'][0]['candidates'][0]
        self.assertIsNone(row['coin_link_match'])
        self.assertNotIn('/onchain/networks/solana/tokens/Final/info', [path for _, path, _ in client.requests])

    def test_corrupt_mint_store_is_refetched(self):
        self.store.write('mints/Final.json', {})
        path = self.store.path / 'mints/Final.json'
        path.write_text('{broken')
        client = FixtureClient()
        client.tokens = client.tokens[:1]
        result = self.snapshot(client)
        self.assertEqual(result['status'], 'complete')
        self.assertEqual(self.store.read('mints/Final.json')['token_info']['status'], 'available')
        path.write_text(json.dumps({'token_info': {'status': 'available'}, 'creator': {'final': True},
                                    'trades': {'launch_time': LAUNCH, 'observations': {}}}))
        result = self.snapshot(FixtureClient(NOW + timedelta(days=1)))
        self.assertEqual(result['anchors'][0]['candidates'][1]['metrics']['coverage'], 'complete')

    def test_atomic_write_preserves_old_file_on_failed_rename(self):
        self.store.write('mints/Mint.json', {'value': 1})
        with patch('census.store.os.replace', side_effect=OSError('Fixture failure')):
            with self.assertRaises(OSError):
                self.store.write('mints/Mint.json', {'value': 2})
        self.assertEqual(self.store.read('mints/Mint.json'), {'value': 1})
        self.assertEqual([path.name for path in (self.store.path / 'mints').iterdir()], ['Mint.json'])

    def test_wallet_rates_threshold_floor_and_seven_day_refresh(self):
        class RatesClient:
            calls = 0
            def rpc(self, method, params):
                self.calls += 1
                self.asserted = (method, params)
                return [{'blockTime': 100000}, {'blockTime': 100000 - 864}]
        client = RatesClient()
        rate = wallet_rate(client, 'Wallet', self.store, NOW)
        self.assertEqual(rate['tx_per_day'], 48)
        self.assertFalse(rate['high_volume'])
        self.assertEqual(client.asserted, ('getSignaturesForAddress', ['Wallet', {'limit': 1000, 'commitment': 'finalized'}]))
        self.assertEqual(wallet_rate(client, 'Wallet', self.store, NOW + timedelta(days=6)), rate)
        self.assertEqual(client.calls, 1)
        wallet_rate(client, 'Wallet', self.store, NOW + timedelta(days=7, seconds=1))
        self.assertEqual(client.calls, 2)
        for n, span, expected in [(1000, .02, 24000), (629, 1, 629), (87, 3, 29), (500, 1, 500)]:
            with self.subTest(n=n, span=span):
                rows = [{'blockTime': 100000 - (span * 86400 * i / (n - 1))} for i in range(n)]
                with patch.object(client, 'rpc', return_value=rows):
                    result = wallet_rate(client, str(n), self.store, NOW)
                self.assertAlmostEqual(result['tx_per_day'], expected)
                self.assertEqual(result['high_volume'], expected >= 500)

    def test_missing_wallet_times_and_rpc_errors_remain_unknown(self):
        client = FixtureClient()
        with patch.object(client, 'rpc', return_value=[{'blockTime': None}]):
            self.assertIsNone(wallet_rate(client, 'Wallet', self.store, NOW)['high_volume'])
        with patch.object(client, 'rpc', side_effect=FetchError('Fixture failure')):
            self.assertIsNone(wallet_rate(client, 'Wallet', self.store, NOW)['tx_per_day'])
        self.assertEqual(self.store.read('wallets/Wallet.json'), {})

    def test_curve_creator_and_launcher_final_parts_reused_across_days(self):
        vector = VECTORS['differs_206']
        mint = vector['mint']
        client = FixtureClient()
        client.tokens = [(mint, 'MUSE', 'Pool', LAUNCH, None)]
        client.creators = {mint: vector['oldest_tx_fee_payer']}
        client.curves = {vector['curve_pda']: vector['getAccountInfo_result_value']}
        first = self.snapshot(client)
        row = first['anchors'][0]['candidates'][0]
        self.assertEqual(row['creator_method'], 'bonding_curve')
        self.assertEqual(row['launched_via'], vector['oldest_tx_fee_payer'])
        self.assertEqual(row['launchpad'], 'pump.fun')
        self.assertEqual(len(list((self.store.path / 'wallets').glob('*.json'))), 2)
        retry = FixtureClient(NOW + timedelta(days=1))
        retry.tokens = client.tokens
        second = self.snapshot(retry)
        self.assertEqual(second['anchors'][0]['candidates'][0]['metrics'], row['metrics'])
        # 5 as before, plus the daily 24 h activity read (one call per 30 copies).
        self.assertEqual(retry.calls, {'cg': 6, 'rpc': 0})

    def test_launch_service_buys_are_not_counted_as_buyers(self):
        vector = VECTORS['differs_206']
        mint = vector['mint']
        client = FixtureClient()
        # The fee payer of the creation (a launch service) also makes the first buy.
        client.tokens = [(mint, 'MUSE', 'Pool', LAUNCH, None)]
        client.creators = {mint: 'SharedCreator'}
        client.curves = {vector['curve_pda']: vector['getAccountInfo_result_value']}
        row = self.snapshot(client)['anchors'][0]['candidates'][0]
        self.assertEqual(row['launched_via'], 'SharedCreator')
        self.assertEqual((row['metrics']['buyers'], row['metrics']['stuck_buyer_usd']), (1, 10))
        self.assertTrue(row['metrics']['launched_via_excluded'])

    def test_page_capped_trade_window_kept_until_a_run_allows_more_pages(self):
        client = FixtureClient()
        client.tokens = [('Busy', 'MUSE', 'BusyPool', LAUNCH, None)]

        def run(day, pages):
            day_client = FixtureClient(NOW + timedelta(days=day))
            day_client.tokens = client.tokens
            base_day = day_client.cg

            def paged_day(path, **params):
                response = base_day(path, **params)
                if path.endswith('/trades/range'):
                    response['meta'] = {'next_cursor': 'more-' + str(len(day_client.requests))}
                return response
            day_client.cg = paged_day
            row = self.snapshot(day_client, trade_pages=pages)['anchors'][0]['candidates'][0]
            trades = [p for service, p, _ in day_client.requests if service == 'cg' and p.endswith('/trades/range')]
            return row, trades

        row, trades = run(0, 1)
        self.assertEqual((row['metrics']['coverage'], row['metrics']['stuck_buyer_usd'], len(trades)),
                         ('trade_page_cap', None, 1))
        self.assertEqual(self.store.read('mints/Busy.json')['trades']['pages'], 1)
        row, trades = run(1, 1)
        self.assertEqual((row['metrics']['coverage'], row['metrics']['stuck_buyer_usd'], len(trades)),
                         ('trade_page_cap', None, 0))
        row, trades = run(2, 2)
        self.assertEqual(len(trades), 2)

    def test_capped_history_kept_until_a_run_allows_more_pages(self):
        vector = VECTORS['no_curve']
        client = FixtureClient()
        client.tokens = [(vector['mint'], 'MUSE', 'Pool', LAUNCH, None)]
        rpc = client.rpc

        def capped(method, params):
            if method == 'getSignaturesForAddress':
                client.calls['rpc'] += 1
                return [{'signature': 'Recent', 'err': None}] * 1000
            return rpc(method, params)

        with patch.object(client, 'rpc', side_effect=capped):
            first = self.snapshot(client, rpc_pages=1)
        self.assertEqual(first['anchors'][0]['candidates'][0]['launchpad'], 'pump suffix, no curve')
        kept = self.store.read('mints/' + vector['mint'] + '.json')['creator']
        self.assertEqual((kept['status'], kept['rpc_pages']), ('signature_page_cap', 1))
        same = FixtureClient(NOW + timedelta(days=1))
        same.tokens = client.tokens
        self.snapshot(same, rpc_pages=1)
        self.assertFalse(any(method == 'getSignaturesForAddress' and params[0] == vector['mint']
                             for service, method, params in same.requests if service == 'rpc'))
        retry = FixtureClient(NOW + timedelta(days=1))
        retry.tokens = client.tokens
        second = self.snapshot(retry)
        self.assertEqual(second['anchors'][0]['candidates'][0]['creator_method'], 'fee_payer')
        self.assertFalse(any(method == 'getAccountInfo' for service, method, _ in retry.requests if service == 'rpc'))
        self.assertFalse(any(path.endswith('/trades/range') for service, path, _ in retry.requests if service == 'cg'))

    def test_exact_48h_boundary_saved_and_not_refetched_next_day(self):
        boundary = iso(NOW - timedelta(hours=48))
        client = FixtureClient()
        client.tokens = [('Exact48h', 'MUSE', 'ExactPool', boundary, None)]
        first = self.snapshot(client)
        self.assertEqual(first['anchors'][0]['candidates'][0]['metrics']['coverage'], 'complete')
        self.assertIn('trades', self.store.read('mints/Exact48h.json'))
        second = FixtureClient(NOW + timedelta(days=1))
        second.tokens = client.tokens
        self.snapshot(second)
        self.assertEqual([path for service, path, _ in second.requests
                          if service == 'cg' and path.endswith('/trades/range')], [])

    def test_empty_signature_history_final_only_for_mints_older_than_an_hour(self):
        client = FixtureClient()
        client.tokens = [('Young', 'MUSE', 'YoungPool', iso(NOW - timedelta(minutes=10)), None),
                         ('Old', 'MUSE', 'OldPool', LAUNCH, None)]
        rpc = client.rpc

        def empty(method, params):
            if method == 'getSignaturesForAddress' and params[0] in ('Young', 'Old'):
                client.calls['rpc'] += 1
                return []
            return rpc(method, params)
        client.rpc = empty
        self.snapshot(client)
        self.assertNotIn('creator', self.store.read('mints/Young.json'))
        self.assertEqual(self.store.read('mints/Old.json')['creator']['status'], 'no_signatures')

    def test_open_window_after_daily_cap_stays_window_open(self):
        client = FixtureClient()
        client.tokens = [('Young', 'MUSE', 'YoungPool', iso(NOW - timedelta(hours=1)), None)]
        client.cap = 5
        result = self.snapshot(client)
        row = result['anchors'][0]['candidates'][0]
        self.assertEqual(result['status'], 'partial')
        self.assertEqual(row['metrics']['coverage'], 'window_open')

    def test_curve_creator_capped_signature_walk_retried_when_rpc_pages_increase(self):
        vector = VECTORS['differs_206']
        client = FixtureClient()
        client.tokens = [(vector['mint'], 'MUSE', 'Pool', LAUNCH, None)]
        client.creators = {vector['mint']: vector['oldest_tx_fee_payer']}
        client.curves = {vector['curve_pda']: vector['getAccountInfo_result_value']}
        rpc = client.rpc

        def capped(method, params):
            if method == 'getSignaturesForAddress' and params[0] == vector['mint']:
                client.calls['rpc'] += 1
                return [{'signature': 'Recent', 'err': None}] * 1000
            return rpc(method, params)

        with patch.object(client, 'rpc', side_effect=capped):
            first = self.snapshot(client, rpc_pages=1)
        row = first['anchors'][0]['candidates'][0]
        self.assertEqual(row['creator_method'], 'bonding_curve')
        self.assertIsNone(row['launched_via'])
        same = FixtureClient(NOW + timedelta(days=1))
        same.tokens = client.tokens
        self.snapshot(same, rpc_pages=1)
        self.assertEqual(same.calls['rpc'], 0)
        retry = FixtureClient(NOW + timedelta(days=1))
        retry.tokens = client.tokens
        retry.creators = client.creators
        retry.curves = client.curves
        second = self.snapshot(retry, rpc_pages=5)
        recovered = second['anchors'][0]['candidates'][0]
        self.assertEqual(recovered['launched_via'], vector['oldest_tx_fee_payer'])
        self.assertIsNotNone(recovered['creation_signature'])
        self.assertFalse(any(method == 'getAccountInfo' for service, method, _ in retry.requests if service == 'rpc'))
