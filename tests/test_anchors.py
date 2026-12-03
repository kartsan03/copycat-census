import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from census.anchors import registry_anchors
from census.common import iso
from census.fetch import FetchError, build_snapshot
from census.store import Store
from fixtures import LAUNCH, NOW, pools, trending
from test_store import FixtureClient


class AnchorRegistryTests(unittest.TestCase):
    def setUp(self):
        Path('/tmp/ptA').mkdir(exist_ok=True)
        folder = tempfile.TemporaryDirectory(dir='/tmp/ptA')
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)
        self.store = Store(self.path / 'store')
        self.fixed = self.path / 'fixed.csv'
        self.fixed.write_text('symbol,coin_id,name,reason\nFIX,fixed,Fixed,control\n')

    def select(self, search, pool, date='2026-12-02', limit=2):
        return registry_anchors(self.store, search, pool, [], date, limit, self.fixed)

    def test_fixed_anchor_contents_and_official_mints_from_listing(self):
        coins = [{'id': 'official-trump', 'platforms': {'solana': 'TrumpMint'}},
                 {'id': 'ethena', 'platforms': {'solana': 'EnaMint'}}]
        selected = registry_anchors(self.store, trending(), pools(), coins, '2026-12-02', 20,
                                    Path(__file__).parent.parent / 'labels/fixed_anchors.csv')
        self.assertEqual([row['symbol'] for row in selected],
                         'HYPE NEAR SUI ZEC MON TRUMP APT SEI TAO ENA XMR PEPE HBAR XLM'.split())
        for index, row in enumerate(selected):
            self.assertEqual(row['reason'], 'big coin, copies seen on Solana' if index < 5 else 'big coin, control')
            self.assertEqual(row['sources'], ['fixed'])
            self.assertEqual(row['official_mints'], ['TrumpMint'] if row['symbol'] == 'TRUMP'
                             else ['EnaMint'] if row['symbol'] == 'ENA' else [])

    def test_registry_accumulates_and_orders_fixed_older_then_new(self):
        selected = self.select(trending('SOL', 'MUSE', 'EXTRA'), pools(('LumaMint', 'LUMA', 'LumaPool', LAUNCH, None)))
        self.assertEqual([row['symbol'] for row in selected], ['FIX', 'MUSE', 'LUMA'])
        later = self.select(trending('MUSE', 'FRESH'), pools(('MuseMint', 'MUSE', 'MusePool', LAUNCH, None),
                            ('NewMint', 'NEW', 'NewPool', LAUNCH, None)), date='2026-12-03')
        self.assertEqual([row['symbol'] for row in later], ['FIX', 'LUMA', 'MUSE', 'FRESH', 'NEW'])
        saved = self.store.read('anchors.json')
        self.assertEqual(saved['muse']['first_selected'], '2026-12-02')
        self.assertEqual(saved['new']['first_selected'], '2026-12-03')
        self.assertEqual(saved['muse']['sources'], ['trending searches', 'trending pools'])

    def test_budget_lists_names_not_refreshed_in_fixed_registry_new_order(self):
        self.select(trending('OLD'), pools(), date='2026-12-01', limit=1)
        client = FixtureClient()
        client.search_trending = trending('NEW')
        client.cap = 4
        snapshot = build_snapshot(client, anchors=1, fixed_path=self.fixed, store_path=self.store.path,
                                  trending_path=self.path / 'trending')
        self.assertEqual(snapshot['status'], 'partial')
        self.assertEqual([anchor['symbol'] for anchor in snapshot['anchors']], ['FIX', 'OLD', 'NEW'])
        self.assertEqual(snapshot['not_refreshed'], ['OLD', 'NEW'])
        self.assertEqual(self.store.read('anchors.json')['new']['first_selected'], '2026-12-02')

    def test_existing_registry_sources_update_beyond_new_selection_slots(self):
        self.select(trending(), pools(('MuseMint', 'MUSE', 'MusePool', LAUNCH, None)), limit=1)
        self.select(trending(*(f'NAME{i}' for i in range(11)), 'MUSE'), pools(), limit=0)
        saved = self.store.read('anchors.json')
        self.assertEqual(saved['muse']['sources'], ['trending pools', 'trending searches'])
        self.assertEqual(saved['muse']['coin_ids'], ['muse'])
        self.assertEqual(len(saved), 2)

    def test_all_searches_before_enrichment_then_newest_copy_first(self):
        client = FixtureClient()
        client.search_trending = trending('MUSE', 'LUMA')
        client.tokens = [('Older', 'MUSE', 'OldPool', LAUNCH, None),
                         ('Newer', 'LUMA', 'NewPool', iso(NOW - timedelta(hours=1)), None)]
        snapshot = build_snapshot(client, anchors=2, fixed_path=self.fixed, store_path=self.store.path,
                                  trending_path=self.path / 'trending')
        searches = [index for index, (service, path, _) in enumerate(client.requests) if path.endswith('/search/pools')]
        info = [(index, path) for index, (service, path, _) in enumerate(client.requests)
                if service == 'cg' and '/tokens/' in path and '/tokens/multi/' not in path and not path.endswith('/trades/range')]
        self.assertLess(max(searches), info[0][0])
        self.assertTrue(info[0][1].endswith('/Newer/info'))
        self.assertTrue(info[1][1].endswith('/Older/info'))
        self.assertEqual(len([1 for service, method, params in client.requests
                              if service == 'rpc' and method == 'getSignaturesForAddress' and params[0] == 'SharedCreator']), 1)
        self.assertEqual(snapshot['anchors'][0]['symbol'], 'FIX')

    def test_trending_failure_still_refreshes_fixed_and_registry_names(self):
        self.select(trending('OLD'), pools(), date='2026-12-01', limit=1)
        client = FixtureClient()
        cg = client.cg

        def unavailable(path, **params):
            if path == '/search/trending' or path.endswith('/trending_pools'):
                raise FetchError('Fixture failure')
            return cg(path, **params)

        with patch.object(client, 'cg', side_effect=unavailable):
            result = build_snapshot(client, fixed_path=self.fixed, store_path=self.store.path,
                                    trending_path=self.path / 'trending')
        self.assertEqual(result['status'], 'partial')
        self.assertEqual([row['symbol'] for row in result['anchors']], ['FIX', 'OLD'])
        self.assertTrue(all(row['search_status'] == 'exhausted' for row in result['anchors']))

    def test_trending_pool_with_coin_id_unlisted_on_solana_not_counted_as_copy(self):
        from census.classify import classify_candidates

        coins = [{'id': 'cash-cat', 'platforms': {}}]
        trending_pools = pools(('CashcatMint', 'CASHCAT', 'MainPool', LAUNCH, 'cash-cat'))
        selected = registry_anchors(self.store, trending(), trending_pools, coins, '2026-12-02', 5,
                                    self.path / 'missing.csv')
        anchor = next(row for row in selected if row['symbol'] == 'CASHCAT')
        self.assertEqual(anchor['official_mints'], [])
        self.assertIn('CashcatMint', anchor.get('trending_mints', []))
        search = pools(('CashcatMint', 'CASHCAT', 'MainPool', LAUNCH, None),
                       ('CopyMint', 'CASHCAT', 'CopyPool', LAUNCH, None))
        rows = {row['mint']: row for row in classify_candidates(anchor, [search], set())}
        self.assertEqual(rows['CashcatMint']['classification'], 'official')
        self.assertEqual(rows['CopyMint']['classification'], 'copy')
        self.assertEqual(anchor['unlisted_coin_ids'], [])

    def test_coin_id_missing_from_coin_list_leaves_solana_listing_unknown(self):
        from census import derived

        # A trending Solana pool names a coin id that /coins/list does not hold: not "no Solana address".
        trending_pools = pools(('JellyMint', 'JELLY', 'MainPool', LAUNCH, 'jellykit'))
        selected = registry_anchors(self.store, trending(), trending_pools, [{'id': 'other', 'platforms': {}}],
                                    '2026-12-02', 5, self.path / 'missing.csv')
        anchor = next(row for row in selected if row['symbol'] == 'JELLY')
        self.assertEqual(anchor['unlisted_coin_ids'], ['jellykit'])
        anchor.update(candidates=[{'mint': 'CopyMint', 'classification': 'copy', 'tier': 'lookalike'}])
        self.assertIsNone(derived.anchor_rows({'anchors': [anchor]})[0]['has_listed_solana_mint'])
        row = derived.copy_rows({'date': '2026-12-02', 'anchors': [anchor]})[0]
        self.assertIsNone(row['anchor_has_listed_solana_mint'])
        self.assertTrue(row['anchor_listed_on_coingecko'])
