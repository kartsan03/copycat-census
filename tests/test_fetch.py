import contextlib
import io
import json
import os
import secrets
import tempfile
import unittest
import urllib.error
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from census.common import iso, parse_time
from census.fetch import Client, DailyCapReached, FetchError, build_snapshot, fetch_creator, fetch_trades
from census.solana import TOKEN_2022
from fixtures import LAUNCH, NOW, pools, trade, trending


class Clock:
    def __init__(self):
        self.elapsed = 0
        self.sleeps = []
        self.date = NOW

    def now(self):
        return self.date

    def monotonic(self):
        return self.elapsed

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.elapsed += seconds


class Response(io.BytesIO):
    def __init__(self, value):
        super().__init__(json.dumps(value).encode())


class Opener:
    def __init__(self, values):
        self.values = list(values) if not callable(values) else values
        self.requests = []

    def __call__(self, request, timeout):
        self.requests.append(request)
        value = self.values(request) if callable(self.values) else self.values.pop(0)
        if isinstance(value, Exception):
            raise value
        return Response(value)


class FetchTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name)
        self.clock = Clock()
        self.secret = secrets.token_urlsafe(32)
        env = patch.dict(os.environ, {'COINGECKO_API_KEY': self.secret, 'SOLANA_RPC_URL': 'https://rpc.invalid/'}, clear=True)
        env.start()
        self.addCleanup(env.stop)

    def client(self, opener, **kwargs):
        return Client(self.path / 'cache', opener=opener, now=self.clock.now,
                      sleep=self.clock.sleep, monotonic=self.clock.monotonic, **kwargs)

    def snapshot(self, client, **kwargs):
        return build_snapshot(client, fixed_path=self.path / 'fixed.csv',
                              store_path=self.path / 'store', trending_path=self.path / 'trending', **kwargs)

    def test_key_is_read_at_request_time(self):
        opener = Opener([{}, {}])
        client = self.client(opener)
        client.cg('/one')
        next_secret = secrets.token_urlsafe(32)
        os.environ['COINGECKO_API_KEY'] = next_secret
        client.cg('/two')
        headers = [dict((key.lower(), value) for key, value in request.header_items()) for request in opener.requests]
        self.assertTrue(headers[0]['x-cg-pro-api-key'] == self.secret)
        self.assertTrue(headers[1]['x-cg-pro-api-key'] == next_secret)
        self.assertNotIn('COINGECKO_API_KEY', opener.requests[0].full_url)

    def test_cache_hash_and_once_daily_list(self):
        opener = Opener([[{'id': 'invented', 'platforms': {}}], []])
        client = self.client(opener)
        first = client.cg('/coins/list', include_platform='true')
        self.assertEqual(self.client(opener).cg('/coins/list', include_platform='true'), first)
        self.assertEqual(len(opener.requests), 1)
        cache_files = [path for path in (self.path / 'cache').glob('*.json') if not path.name.startswith('cg-calls-')]
        self.assertEqual(len(cache_files[0].stem), 64)
        self.clock.date += timedelta(days=1)
        client.cg('/coins/list', include_platform='true')
        self.assertEqual(len(opener.requests), 2)

    def test_default_daily_cap(self):
        self.assertEqual(self.client(Opener([])).daily_cap, 6000)

    def test_daily_cap_persists_and_cache_does_not_spend_cap(self):
        opener = Opener([{}, {}])
        client = self.client(opener, daily_cap=1)
        client.cg('/one')
        self.assertEqual(client.cg('/one'), {})
        with self.assertRaises(DailyCapReached):
            self.client(opener, daily_cap=1).cg('/two')
        self.assertEqual(len(opener.requests), 1)
        self.clock.date += timedelta(days=1)
        self.client(opener, daily_cap=1).cg('/two')
        self.assertEqual(len(opener.requests), 2)

    def test_retries_are_counted_against_daily_cap(self):
        error = urllib.error.HTTPError('https://invalid/', 429, 'rate limited', {}, io.BytesIO())
        opener = Opener([error, {}])
        with self.assertRaises(DailyCapReached):
            self.client(opener, daily_cap=1).cg('/one')
        self.assertEqual(len(opener.requests), 1)
        self.assertTrue(self.clock.sleeps)

    def test_429_and_server_errors_back_off(self):
        opener = Opener([urllib.error.HTTPError('https://invalid/', 429, 'retry', {'Retry-After': '3'}, io.BytesIO()),
                         urllib.error.HTTPError('https://invalid/', 503, 'retry', {}, io.BytesIO()), {'data': []}])
        client = self.client(opener)
        self.assertEqual(client.cg('/one'), {'data': []})
        self.assertEqual(client.calls['cg'], 3)
        self.assertGreaterEqual(sum(self.clock.sleeps), 5)

    def test_non_retryable_error_is_safe(self):
        opener = Opener([urllib.error.HTTPError('https://invalid/?key=' + self.secret, 401, self.secret, {}, io.BytesIO())])
        with self.assertRaises(FetchError) as caught:
            self.client(opener).cg('/one')
        self.assertNotIn(self.secret, str(caught.exception))
        self.assertEqual(len(opener.requests), 1)

    def test_pacing_both_services(self):
        opener = Opener([{}, {}, {'result': []}, {'result': []}])
        client = self.client(opener)
        client.cg('/one')
        client.cg('/two')
        client.rpc('a', [])
        client.rpc('b', [])
        self.assertIn(.25, self.clock.sleeps)
        self.assertIn(.5, self.clock.sleeps)

    def test_trade_cursor_and_future_end_clamped(self):
        opener = Opener([{'data': [trade(1)], 'meta': {'next_cursor': 'synthetic-cursor'}},
                         {'data': [trade(2)], 'meta': {'next_cursor': None}}])
        result = fetch_trades(self.client(opener), 'Mint', NOW - timedelta(hours=2), NOW + timedelta(hours=2))
        self.assertTrue(result['complete'])
        self.assertEqual(len(result['data']), 2)
        for request in opener.requests:
            query = parse_qs(urlparse(request.full_url).query)
            self.assertLessEqual(int(query['to'][0]), int(NOW.timestamp()))
        query = parse_qs(urlparse(opener.requests[1].full_url).query)
        self.assertEqual(query['cursor'], ['synthetic-cursor'])
        self.assertEqual(query['per_page'], ['300'])

    def test_trade_window_sent_as_unix_seconds(self):
        # Regression 2026-12-02: ISO seconds with "Z" got 400 "Invalid from" on every copy.
        opener = Opener([{'data': [], 'meta': {'next_cursor': None}}])
        start, end = NOW - timedelta(hours=48), NOW - timedelta(hours=1)
        fetch_trades(self.client(opener), 'Mint', start, end)
        query = parse_qs(urlparse(opener.requests[0].full_url).query)
        self.assertEqual(query['from'], [str(int(start.timestamp()))])
        self.assertEqual(query['to'], [str(int(end.timestamp()))])

    def test_trade_window_limit_and_not_yet_started(self):
        opener = Opener([])
        with self.assertRaises(ValueError):
            fetch_trades(self.client(opener), 'Mint', NOW - timedelta(days=31), NOW)
        self.assertFalse(fetch_trades(self.client(opener), 'Mint', NOW, NOW + timedelta(hours=1))['complete'])
        self.assertEqual(opener.requests, [])

    def test_historical_first_48_hours_not_rejected_as_old(self):
        opener = Opener([{'data': [], 'meta': {}}])
        result = fetch_trades(self.client(opener), 'Mint', NOW - timedelta(days=60), NOW - timedelta(days=58))
        self.assertTrue(result['complete'])

    def test_empty_first_trade_page_is_no_trades_seen(self):
        opener = Opener([{'data': [], 'meta': {'next_cursor': None}}])
        result = fetch_trades(self.client(opener), 'Mint', NOW - timedelta(days=3), NOW - timedelta(days=1))
        self.assertEqual(result['reason'], 'no_trades_seen')
        self.assertEqual(len(opener.requests), 1)

    def test_trade_page_cap_and_repeated_cursor(self):
        opener = Opener([{'data': [trade(1)], 'meta': {'next_cursor': 'same'}}])
        result = fetch_trades(self.client(opener), 'Mint', NOW - timedelta(days=1), NOW, max_pages=1)
        self.assertEqual(result['reason'], 'trade_page_cap')
        opener = Opener([{'data': [], 'meta': {'next_cursor': 'same'}}, {'data': [], 'meta': {'next_cursor': 'same'}}])
        result = fetch_trades(self.client(opener), 'Other', NOW - timedelta(days=1), NOW)
        self.assertEqual(result['reason'], 'repeated_cursor')

    def test_trade_error_keeps_partial_data_and_marks_incomplete(self):
        opener = Opener([{'data': [trade(1)], 'meta': {'next_cursor': 'next'}},
                         urllib.error.HTTPError('https://invalid/', 403, 'no', {}, io.BytesIO())])
        result = fetch_trades(self.client(opener), 'Mint', NOW - timedelta(days=1), NOW)
        self.assertEqual(len(result['data']), 1)
        self.assertFalse(result['complete'])

    def test_creator_pages_to_oldest_and_supports_parsed_keys(self):
        opener = Opener([{'result': [{'signature': 'Newest', 'err': None}, {'signature': 'Middle', 'err': None}]},
                         {'result': [{'signature': 'Oldest', 'err': None}]},
                         {'result': {'meta': {'err': None}, 'transaction': {'message': {'accountKeys': [{'pubkey': 'Creator'}]}}}}])
        creator = fetch_creator(self.client(opener), 'Mint', max_pages=3, page_size=2)
        self.assertEqual(creator['wallet'], 'Creator')
        self.assertEqual(creator['creation_signature'], 'Oldest')
        self.assertEqual(creator['fee_payer'], 'Creator')
        self.assertEqual(creator['creator_method'], 'fee_payer')
        second = json.loads(opener.requests[1].data)
        self.assertEqual(second['params'][1]['before'], 'Middle')
        transaction = json.loads(opener.requests[-1].data)
        self.assertEqual(transaction['params'][0], 'Oldest')
        self.assertEqual(transaction['params'][1]['maxSupportedTransactionVersion'], 1)

    def test_creator_cap_is_unknown_without_transaction_request(self):
        opener = Opener([{'result': [{'signature': 'Recent', 'err': None}]}])
        creator = fetch_creator(self.client(opener), 'Mint', max_pages=1, page_size=1)
        self.assertEqual(creator['wallet'], 'unknown')
        self.assertEqual(creator['status'], 'signature_page_cap')
        self.assertIsNone(creator['creation_signature'])
        self.assertEqual(len(opener.requests), 1)

    def test_creator_unsupported_version_retries_and_becomes_unknown(self):
        opener = Opener([{'result': [{'signature': 'Old', 'err': None}]}] +
                        [{'error': {'code': -32015, 'message': 'unsupported'}}] * 4)
        creator = fetch_creator(self.client(opener), 'Mint')
        self.assertEqual(creator['wallet'], 'unknown')
        self.assertEqual(len(opener.requests), 5)

    def test_rpc_null_is_retried_and_empty_history_unknown(self):
        opener = Opener([{'result': None}, {'result': []}])
        creator = fetch_creator(self.client(opener), 'Mint')
        self.assertEqual(creator['wallet'], 'unknown')
        self.assertEqual(creator['status'], 'no_signatures')
        self.assertEqual(len(opener.requests), 2)

    def test_key_echo_never_persisted_or_logged(self):
        opener = Opener([{'data': [], 'echo': self.secret, self.secret: [self.secret]}])
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            response = self.client(opener).cg('/echo')
        corpus = output.getvalue() + json.dumps(response)
        for path in self.path.rglob('*'):
            corpus += path.name
            if path.is_file():
                corpus += path.read_text()
        self.assertNotIn(self.secret, corpus)
        self.assertIn('[redacted]', corpus)

    def test_required_listing_failure_never_labels_everything_copy(self):
        opener = Opener([urllib.error.HTTPError('https://invalid/', 403, 'no list', {}, io.BytesIO())])
        snapshot = self.snapshot(self.client(opener))
        self.assertEqual(snapshot['status'], 'partial')
        self.assertEqual(snapshot['anchors'], [])

    def test_pipeline_cap_stops_cleanly_with_discovered_candidates(self):
        opener = Opener([[], trending('MUSE'), pools(), pools(('Copy', 'MUSE', 'Pool', LAUNCH, None)),
                         {'result': {'epoch': 900}}, {'result': {'value': [{'owner': TOKEN_2022, 'data': {'parsed': {'info': {
                             'extensions': [{'extension': 'transferFeeConfig', 'state': {
                                 'newerTransferFee': {'epoch': 800, 'transferFeeBasisPoints': 500},
                                 'olderTransferFee': {'epoch': 0, 'transferFeeBasisPoints': 0}}}]}}}}]}}])
        snapshot = self.snapshot(self.client(opener, daily_cap=4), anchors=1)
        self.assertEqual(snapshot['status'], 'partial')
        self.assertEqual(snapshot['anchors'][0]['summary']['copies'], 1)
        # Mint facts come from Solana RPC, so the CoinGecko cap does not stop them.
        self.assertEqual(snapshot['anchors'][0]['candidates'][0]['mint_facts'],
                         {'token_program': 'token-2022', 'transfer_fee_bps': 500, 'permanent_delegate': False})
        self.assertIsNone(snapshot['anchors'][0]['candidates'][0]['metrics']['stuck_buyer_usd'])

    def test_cap_during_trades_preserves_resolved_creator(self):
        opener = Opener([[], trending('MUSE'), pools(), pools(('Copy', 'MUSE', 'Pool', LAUNCH, None)),
                         pools(), {'id': 'muse', 'links': {}}, {'data': []}, {'data': {'attributes': {'address': 'Copy'}}},
                         {'result': [{'signature': 'Old', 'err': None}]},
                         {'result': {'meta': {'err': None}, 'transaction': {'message': {'accountKeys': ['Creator']}}}},
                         {'result': {'epoch': 900}}, {'result': {'value': [None]}},
                         {'result': [{'blockTime': int(NOW.timestamp())}]}])
        snapshot = self.snapshot(self.client(opener, daily_cap=8), anchors=1)
        row = snapshot['anchors'][0]['candidates'][0]
        self.assertEqual(snapshot['status'], 'partial')
        self.assertEqual(row['metrics']['creator'], 'Creator')
        self.assertIsNone(row['metrics']['stuck_buyer_usd'])

    def test_token_info_keeps_the_gt_score_as_read(self):
        from census.fetch import parse_token_info
        def info(score):
            return {'data': {'attributes': {'address': 'MintA', 'coingecko_coin_id': None, 'gt_score': score}}}
        self.assertEqual(parse_token_info(info(40.3), 'MintA')['gt_score'], 40.3)
        self.assertEqual(parse_token_info(info(75), 'MintA')['gt_score'], 75.0)
        for odd in (None, '80', True):
            self.assertIsNone(parse_token_info(info(odd), 'MintA')['gt_score'])

    def test_real_token_gt_score_is_read_once_a_week(self):
        from census.fetch import real_token_scores
        from census.store import Store
        class Info:
            calls = 0
            def cg(self, path):
                self.calls += 1
                mint = path.split('/tokens/')[1].split('/')[0]
                return {'data': {'attributes': {'address': mint, 'gt_score': 89.6 if mint == 'J1' else 'x'}}}
        with tempfile.TemporaryDirectory() as folder:
            store, client, anchor = Store(Path(folder)), Info(), {'official_mints': ['J1', 'J2']}
            self.assertEqual(real_token_scores(client, store, anchor, NOW), {'J1': 89.6, 'J2': None})
            self.assertEqual(real_token_scores(client, store, anchor, NOW + timedelta(days=6)), {'J1': 89.6, 'J2': None})
            self.assertEqual(client.calls, 2)
            self.assertEqual(real_token_scores(client, store, anchor, NOW + timedelta(days=8), refresh=False),
                             {'J1': 89.6, 'J2': None})
            self.assertEqual(client.calls, 2)
            real_token_scores(client, store, anchor, NOW + timedelta(days=8))
            self.assertEqual(client.calls, 4)
            self.assertEqual(real_token_scores(Info(), store, {}, NOW), {})

    def test_token_info_anchor_identity_removes_false_copy(self):
        opener = Opener([[], trending('MUSE'), pools(), pools(('OwnMint', 'MUSE', 'Pool', LAUNCH, None)), pools(),
                         {'id': 'muse', 'links': {}}, {'data': []},
                         {'data': {'attributes': {'address': 'OwnMint', 'coingecko_coin_id': 'muse'}}}])
        snapshot = self.snapshot(self.client(opener), anchors=1)
        self.assertEqual(snapshot['anchors'][0]['summary']['copies'], 0)
        self.assertEqual(snapshot['anchors'][0]['candidates'][0]['classification'], 'official')
        self.assertEqual(snapshot['calls_this_run']['rpc'], 0)

    def test_full_fake_pipeline_is_derived_and_finds_repeat_creator(self):
        def route(request):
            if request.data:
                body = json.loads(request.data)
                if body['method'] == 'getSignaturesForAddress':
                    return {'result': [{'signature': body['params'][0] + 'Old', 'err': None}]}
                return {'result': {'meta': {'err': None}, 'transaction': {'message': {'accountKeys': ['SharedCreator']}}}}
            url = urlparse(request.full_url)
            path, query = url.path, parse_qs(url.query)
            if path.endswith('/coins/list'):
                return [{'id': 'muse', 'platforms': {'solana': 'OfficialMint'}}]
            if path.endswith('/search/trending'):
                return trending('MUSE', 'LUMA')
            if path.endswith('/trending_pools'):
                return pools()
            if path.endswith('/search/pools'):
                if query['page'] != ['1']:
                    return pools()
                symbol = query['query'][0]
                return pools((symbol + 'Copy', symbol, symbol + 'Pool', LAUNCH, None),
                             ('OfficialMint', 'MUSE', 'OfficialPool', LAUNCH, 'muse'))
            if path.endswith('/trades/range'):
                return {'data': [trade(i, f'Buyer{i}') for i in range(5)], 'meta': {'next_cursor': None}, 'raw_marker': 'omit me'}
            return {'data': {'attributes': {'address': path.rsplit('/', 1)[-1], 'coingecko_coin_id': None,
                                            'raw_field': 'must not enter snapshots'}}}
        snapshot = self.snapshot(self.client(Opener(route)), anchors=2)
        self.assertEqual(snapshot['status'], 'complete')
        self.assertEqual([anchor['summary']['copies'] for anchor in snapshot['anchors']], [1, 1])
        self.assertEqual(snapshot['repeat_creators'][0]['names'], 2)
        self.assertEqual(snapshot['anchors'][0]['summary']['stuck_buyer_usd'], 50)
        self.assertNotIn('raw_marker', json.dumps(snapshot))
        self.assertNotIn('raw_field', json.dumps(snapshot))
        self.assertNotIn(self.secret, json.dumps(snapshot))
