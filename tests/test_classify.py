import json
import tempfile
import unittest
from pathlib import Path

from census.classify import check_index, classify_candidates, classify_token, coin_link_match, coin_link_values, listed_mints, load_official, normalize, select_anchors
from fixtures import LAUNCH, pools, trending


class ClassificationTests(unittest.TestCase):
    def setUp(self):
        self.anchor = {'symbol': 'MUSE', 'official_mints': ['AnchorOwnMint']}
        self.response = pools(('CopyMint', '$Mu-se!', 'CopyPool', LAUNCH, None),
                              ('ListedMint', 'MUSE', 'ListedPool', LAUNCH, 'muse'),
                              ('NearMint', 'MUSE2', 'NearPool', LAUNCH, None),
                              ('OtherMint', 'OTHER', 'OtherPool', LAUNCH, None),
                              ('AnchorOwnMint', 'MUSE', 'OwnPool', LAUNCH, 'muse'))

    def test_normalization(self):
        self.assertEqual(normalize(' $Mu-Se_2! '), 'muse2')
        self.assertEqual(normalize('★'), '')

    def test_exact_near_and_official(self):
        rows = {row['mint']: row for row in classify_candidates(self.anchor, [self.response], {'ListedMint'})}
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows['CopyMint']['classification'], 'copy')
        self.assertEqual(rows['NearMint']['classification'], 'near')
        self.assertEqual(rows['ListedMint']['classification'], 'official')
        self.assertEqual(rows['AnchorOwnMint']['classification'], 'official')

    def test_exception_and_case_sensitive_mints(self):
        rows = classify_candidates(self.anchor, [self.response], {'copymint'}, {('muse', 'CopyMint')})
        row = next(row for row in rows if row['mint'] == 'CopyMint')
        self.assertEqual(row['official_reason'], 'hand label')
        rows = classify_candidates(self.anchor, [self.response], {'copymint'}, {('*', 'CopyMint')})
        self.assertEqual(next(row for row in rows if row['mint'] == 'CopyMint')['classification'], 'official')

    def test_anchor_identity_is_official_even_if_platform_listing_is_missing(self):
        anchor = {'symbol': 'MUSE', 'coin_ids': ['muse'], 'official_mints': []}
        response = pools(('OwnMint', 'MUSE', 'Pool', LAUNCH, 'muse'))
        row = classify_candidates(anchor, [response], set())[0]
        self.assertEqual(row['classification'], 'official')
        self.assertEqual(row['official_reason'], 'anchor CoinGecko identity')

    def test_deduplicate_mints_keep_earliest_pool(self):
        earlier = pools(('CopyMint', 'MUSE', 'EarlierPool', '2026-11-28T00:00:00Z', None))
        rows = classify_candidates(self.anchor, [self.response, earlier, earlier], set())
        copy = next(row for row in rows if row['mint'] == 'CopyMint')
        self.assertEqual(copy['pool'], 'EarlierPool')
        self.assertEqual(copy['pools'], ['CopyPool', 'EarlierPool'])

    def test_missing_metadata_and_wrong_network_are_not_guessed(self):
        response = pools(('Mint', 'MUSE', 'Pool', LAUNCH, None))
        response['included'] = []
        self.assertEqual(classify_candidates(self.anchor, [response], set()), [])
        response = pools(('Mint', 'MUSE', 'Pool', LAUNCH, None))
        response['data'][0]['id'] = 'ethereum_Pool'
        self.assertEqual(classify_candidates(self.anchor, [response], set()), [])

    def test_sol_only_coin_listing(self):
        self.assertEqual(listed_mints([{'platforms': {'solana': 'SolMint', 'ethereum': 'EthMint'}},
                                       {'platforms': {}}, {'platforms': {'solana': ''}}]), {'SolMint'})

    def test_anchor_merge_skip_and_listing(self):
        response = pools(('OwnMint', '$MUSE', 'Pool', LAUNCH, 'muse'),
                         ('Unlisted', 'LUMA', 'SecondPool', LAUNCH, None))
        coins = [{'id': 'muse', 'platforms': {'solana': 'OwnMint'}}]
        anchors = select_anchors(trending('SOL', 'USDC', 'MUSE'), response, coins, 10)
        self.assertEqual([anchor['id'] for anchor in anchors], ['muse', 'luma'])
        self.assertEqual(anchors[0]['official_mints'], ['OwnMint'])
        self.assertEqual(anchors[1]['official_mints'], [])
        self.assertEqual(len(anchors[0]['sources']), 2)
        self.assertEqual(len(select_anchors(trending('MUSE', 'LUMA'), response, coins, 1)), 1)

    def test_official_csv(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'official.csv'
            self.assertEqual(load_official(path), set())
            path.write_text('anchor,mint,note\n$MUSE,BridgeMint,verified elsewhere\n*,GlobalMint,\n')
            self.assertEqual(load_official(path), {('muse', 'BridgeMint'), ('*', 'GlobalMint')})

    def test_name_tiers_table(self):
        for symbol, anchor_name, name, tier in [
                ('NEAR', 'NEAR Protocol', 'NEAR Protocol', 'lookalike'),
                ('NEAR', 'NEAR Protocol', 'near protocol', 'lookalike'),
                ('NEAR', 'NEAR Protocol', 'NEAR-Protocol Token', 'lookalike'),
                ('WLFI', 'World Liberty Financial', 'WLFI', 'lookalike'),
                ('WLFI', 'World Liberty Financial', 'WLFI Coin', 'lookalike'),
                ('WLFI', 'World Liberty Financial', 'World Liberty Financial Official', 'lookalike'),
                ('WLFI', 'World Liberty Financial', 'WURLD LIBERTY', 'ticker_share'),
                ('WLFI', 'World Liberty Financial', 'WLFI FILES', 'ticker_share'),
                ('WLFI', 'World Liberty Financial', 'WLFI Token Coin', 'ticker_share'),
                ('TOKEN', 'Token', 'Token', 'lookalike')]:
            with self.subTest(name=name):
                response = pools(('Mint', symbol, 'Pool', LAUNCH, None))
                response['included'][0]['attributes']['name'] = name
                row = classify_candidates({'symbol': symbol, 'name': anchor_name}, [response], set())[0]
                self.assertEqual(row['tier'], tier)

    def test_unlisted_trending_token_is_the_reference_not_a_copy(self):
        trending_pools = pools(('TrendMint', 'BUFF', 'TrendPool', LAUNCH, None))
        anchor = select_anchors({'coins': []}, trending_pools, [], 5)[0]
        self.assertEqual((anchor['trending_mints'], anchor['official_mints']), (['TrendMint'], []))
        search = pools(('TrendMint', 'BUFF', 'TrendPool', LAUNCH, None), ('LaterMint', 'BUFF', 'Later', LAUNCH, None))
        rows = {row['mint']: row for row in classify_candidates(anchor, [search], set())}
        self.assertEqual((rows['TrendMint']['classification'], rows['TrendMint']['official_reason']),
                         ('official', 'trending token (unlisted)'))
        self.assertEqual(rows['LaterMint']['classification'], 'copy')

    def test_bridge_or_wrapped_names_are_not_copies(self):
        for name, classification in [('NEAR (Allbridge from Near)', 'official'), ('Wrapped NEAR', 'official'),
                                     ('NEAR (Wormhole)', 'official'), ('NEAR Protocol', 'copy'),
                                     ('Nearly wrappedish', 'copy')]:
            with self.subTest(name=name):
                response = pools(('Mint', 'NEAR', 'Pool', LAUNCH, None))
                response['included'][0]['attributes']['name'] = name
                row = classify_candidates({'symbol': 'NEAR', 'name': 'NEAR Protocol'}, [response], set())[0]
                self.assertEqual(row['classification'], classification)
                if classification == 'official':
                    self.assertEqual(row['official_reason'], 'bridge or wrapped name')
                    self.assertNotIn('tier', row)

    def test_selection_alternates_and_caps_each_source(self):
        searches = trending('SOL', 'USDC', 'OLD', *(f'S{i}' for i in range(15)))
        response = pools(*(('Mint' + str(i), 'P' + str(i), 'Pool' + str(i), LAUNCH, None) for i in range(15)))
        rows = select_anchors(searches, response, [], 30, existing={'old'})
        self.assertEqual([row['symbol'] for row in rows], [value for i in range(10) for value in (f'S{i}', f'P{i}')])
        self.assertEqual(select_anchors(searches, response, [], 1, existing={'old'})[0]['symbol'], 'S0')

    def test_selection_alternates_sources(self):
        response = pools(('Mint0', 'P0', 'Pool0', LAUNCH, None), ('Mint1', 'P1', 'Pool1', LAUNCH, None))
        rows = select_anchors(trending('S0', 'S1'), response, [], 4)
        self.assertEqual([row['symbol'] for row in rows], ['S0', 'P0', 'S1', 'P1'])


class CoinLinkMatchTests(unittest.TestCase):
    COIN = {'homepage': ['https://www.stellar.org/', 'https://medium.com/stellar-community'],
            'twitter': 'stellarorg', 'telegram': 'StellarChat'}

    def info(self, **fields):
        return {'status': 'available', 'coin_id': None, 'source': 'info', 'websites': [],
                'twitter_handle': None, 'telegram_handle': None, **fields}

    def test_website_host_and_handles_match_after_normalising(self):
        info = self.info(websites=['https://stellar.org/learn'], twitter_handle='https://x.com/StellarOrg?s=20',
                         telegram_handle='t.me/stellarchat')
        self.assertEqual(coin_link_match(info, [self.COIN]), ['telegram', 'website', 'x'])
        self.assertEqual(coin_link_match(self.info(twitter_handle='@StellarOrg'), [self.COIN]), ['x'])
        self.assertEqual(coin_link_match(self.info(twitter_handle='StellarOrg/status/1'), [self.COIN]), ['x'])
        # The matched host and handles, as the downloadable list gives them.
        self.assertEqual(coin_link_values(info, [self.COIN]), {'website': 'stellar.org', 'x': 'stellarorg',
                                                               'telegram': 'stellarchat'})
        self.assertEqual(coin_link_values(self.info(), [self.COIN]), {})
        self.assertIsNone(coin_link_values(None, [self.COIN]))

    def test_shared_hosts_other_hosts_and_empty_values_never_match(self):
        info = self.info(websites=['https://medium.com/stellar-community', 'https://stellar-coin.xyz',
                                   'https://foo.medium.com/x', ''],
                         twitter_handle='https://example.com/stellarorg', telegram_handle='')
        self.assertEqual(coin_link_match(info, [self.COIN]), [])
        empty = {'homepage': [], 'twitter': '', 'telegram': None}
        self.assertEqual(coin_link_match(self.info(twitter_handle='', websites=['']), [empty]), [])

    def test_unknown_without_info_or_coin_links(self):
        self.assertIsNone(coin_link_match({'status': 'available', 'coin_id': None}, [self.COIN]))
        self.assertIsNone(coin_link_match(None, [self.COIN]))
        self.assertIsNone(coin_link_match(self.info(), [None]))
        self.assertIsNone(coin_link_match(self.info(), []))

    def test_any_of_the_names_coin_ids_counts(self):
        other = {'homepage': ['https://lumens.example'], 'twitter': None, 'telegram': None}
        self.assertEqual(coin_link_match(self.info(websites=['http://lumens.example']), [self.COIN, other]),
                         ['website'])


class CheckIndexTests(unittest.TestCase):
    """tests/data/mintcheck_cases.json pins census/static/mintcheck.js (tests/test_mintcheck.js) to these rules."""
    fixture = json.loads((Path(__file__).parent / 'data/mintcheck_cases.json').read_text(encoding='utf-8'))

    def test_index_is_what_the_browser_reads(self):
        built = check_index(self.fixture['anchors'], [tuple(pair) for pair in self.fixture['hand_labels']])
        self.assertEqual(json.loads(json.dumps(built)), self.fixture['index'])
        hype = next(row for row in built['names'] if row['symbol'] == 'HYPE')
        self.assertEqual(hype['links'], {'homes': ['hyperfoundation.org'], 'x': ['hyperliquidx'],
                                         'telegram': ['hyperliquid_announcements']})
        self.assertIsNone(next(row for row in built['names'] if row['symbol'] == 'AAVE')['links'])

    def test_fixture_expectations_still_follow_classify(self):
        labels = {tuple(pair) for pair in self.fixture['hand_labels']}
        for case in self.fixture['cases']:
            attrs, got = case['attributes'], []
            for anchor in self.fixture['anchors']:
                token = {'mint': case['mint'], 'symbol': attrs['symbol'], 'name': attrs['name'],
                         'coin_id': attrs['coingecko_coin_id']}
                listed = set(anchor['official_mints']) | ({case['mint']} if attrs['coingecko_coin_id'] else set())
                if not classify_token(anchor, token, listed, labels):
                    continue
                info = {'source': 'info', 'websites': attrs['websites'], 'twitter_handle': attrs['twitter_handle'],
                        'telegram_handle': attrs['telegram_handle']}
                got.append({'anchor': anchor['symbol'], 'match': token['match'], 'classification': token['classification'],
                            'official_reason': token['official_reason'], 'tier': token.get('tier'),
                            'lists_coin_links': coin_link_match(info, list((anchor.get('coin_links') or {}).values()))})
            got.sort(key=lambda m: (m['match'] != 'exact', m['anchor']))
            self.assertEqual(got, case['expected'], case['title'])
