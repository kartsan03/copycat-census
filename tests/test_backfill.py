import json
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

from census.backfill_info import backfill
from census.fetch import DailyCapReached, FetchError
from census.store import Store
from fixtures import NOW


class Client:
    """Each call moves the clock one minute; /info answers for its mint, /coins/{id} with links."""
    def __init__(self, cap=None, failing=()):
        self.requests, self.cap, self.failing = [], cap, set(failing)
        self.calls = {'cg': 0, 'rpc': 0}

    def now(self):
        return NOW + timedelta(minutes=len(self.requests))

    def cg(self, path, **params):
        if self.cap is not None and self.calls['cg'] >= self.cap:
            raise DailyCapReached('Fixture cap')
        self.calls['cg'] += 1
        self.requests.append(path)
        if path.startswith('/coins/'):
            return {'id': path.split('/')[-1], 'links': {'homepage': ['https://muse.example'],
                                                        'twitter_screen_name': 'muse'}}
        mint = path.split('/')[-2]
        if mint in self.failing:
            raise FetchError('Fixture error')
        return {'data': {'attributes': {'address': mint, 'coingecko_coin_id': None,
                                        'websites': ['https://muse.example'], 'twitter_handle': None}}}


def row(mint, tier, launch, classification='copy'):
    return {'mint': mint, 'tier': tier, 'launch_time': launch, 'classification': classification}


SNAPSHOT = {'anchors': [
    {'coin_ids': ['muse'], 'candidates': [row('OldLook', 'lookalike', '2026-11-01T00:00:00Z'),
                                          row('Share', 'ticker_share', '2026-12-01T00:00:00Z'),
                                          row('NewLook', 'lookalike', '2026-12-01T00:00:00Z'),
                                          row('Near', None, '2026-12-01T00:00:00Z', 'near'),
                                          row('NoTime', 'lookalike', None)]},
    {'coin_ids': ['luma'], 'candidates': [row('Share', 'lookalike', '2026-12-01T00:00:00Z')]}]}


class BackfillTests(unittest.TestCase):
    def setUp(self):
        Path('/tmp/ptA').mkdir(exist_ok=True)
        folder = tempfile.TemporaryDirectory(dir='/tmp/ptA')
        self.addCleanup(folder.cleanup)
        self.store = Store(Path(folder.name) / 'store')

    def info_paths(self, client):
        return [path.split('/')[-2] for path in client.requests if path.endswith('/info')]

    def test_coins_first_then_lookalikes_newest_first_and_read_rows_skipped(self):
        self.store.write('mints/NewLook.json', {'token_info': {'status': 'available', 'coin_id': None, 'source': 'info'},
                                                'creator': {'final': True}})
        self.store.write('mints/OldLook.json', {'token_info': {'status': 'available', 'coin_id': None}, 'trades': {}})
        client = Client()
        result = backfill(client, SNAPSHOT, self.store, limit=10)
        self.assertEqual(client.requests[:2], ['/coins/luma', '/coins/muse'])
        # Share is a lookalike under another name, so it ranks with the lookalikes.
        self.assertEqual(self.info_paths(client), ['Share', 'OldLook', 'NoTime'])
        self.assertEqual(result, {'fetched': 3, 'skipped': 1, 'failed': 0, 'coins': 2, 'stopped': 'done'})
        saved = self.store.read('mints/OldLook.json')
        self.assertEqual(saved['token_info']['source'], 'info')
        self.assertEqual(saved['token_info']['websites'], ['https://muse.example'])
        self.assertIn('trades', saved)
        self.assertEqual(self.store.read('coins/muse.json')['links']['twitter'], 'muse')

    def test_limit_cap_time_and_failures_stop_or_count(self):
        result = backfill(Client(), SNAPSHOT, self.store, limit=1)
        self.assertEqual((result['fetched'], result['stopped']), (1, 'limit'))
        other = Store(self.store.path.parent / 'other')
        result = backfill(Client(cap=3), SNAPSHOT, other, limit=10)
        self.assertEqual((result['fetched'], result['stopped']), (1, 'daily_cap'))
        third = Store(self.store.path.parent / 'third')
        result = backfill(Client(), SNAPSHOT, third, limit=10, stop_at=NOW + timedelta(minutes=3))
        self.assertEqual((result['fetched'], result['stopped']), (1, 'time'))
        fourth = Store(self.store.path.parent / 'fourth')
        result = backfill(Client(failing={'Share'}), SNAPSHOT, fourth, limit=10)
        self.assertEqual((result['fetched'], result['failed'], result['stopped']), (3, 1, 'done'))
        self.assertNotIn('token_info', fourth.read('mints/Share.json'))
