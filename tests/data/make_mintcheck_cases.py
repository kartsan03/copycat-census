# Rebuild: PYTHONPATH=. python3 tests/data/make_mintcheck_cases.py > tests/data/mintcheck_cases.json
"""Builds tests/data/mintcheck_cases.json: snapshot-like names, GeckoTerminal /info attributes, and what
census.classify says about each (classify_token + coin_link_match)."""
import json, sys
from census.classify import check_index, classify_token, coin_link_match

M = lambda n: (str(n) * 44)[:44]
anchors = [
    {'symbol': 'XLM', 'name': 'Stellar', 'coin_ids': ['stellar'], 'official_mints': [], 'trending_mints': [],
     'coin_links': {'stellar': {'homepage': ['https://www.Stellar.org/'], 'twitter': 'StellarOrg', 'telegram': None}}},
    {'symbol': 'HYPE', 'name': 'Hyperliquid', 'coin_ids': ['hyperliquid'], 'official_mints': [], 'trending_mints': [M(9)],
     'coin_links': {'hyperliquid': {'homepage': ['https://hyperfoundation.org/', 'https://github.com/hyperliquid'],
                                    'twitter': 'https://x.com/HyperliquidX', 'telegram': 't.me/hyperliquid_announcements'}}},
    {'symbol': 'AAVE', 'name': 'Aave', 'coin_ids': ['aave'], 'official_mints': [M(7)], 'trending_mints': [],
     'coin_links': {'aave': None}},
    {'symbol': 'TRUMP', 'name': 'Official Trump', 'coin_ids': ['official-trump'], 'official_mints': [], 'trending_mints': []},
]
labels = [['trump', M(6)]]
info = lambda **kw: dict({'websites': [], 'twitter_handle': None, 'telegram_handle': None, 'gt_score': None, 'coingecko_coin_id': None}, **kw)
cases = [
    ('lookalike with site and X', M(1), info(symbol='XLM', name='Stellar Token', websites=['http://stellar.org/about'], twitter_handle='@stellarorg', gt_score=12.5)),
    ('ticker share, links read, none listed', M(2), info(symbol='$xlm', name='XLM Dog', websites=['https://medium.com/x'], gt_score=80)),
    ('near match is not a copy', M(3), info(symbol='HYPEAI', name='Hype.ai')),
    ('CoinGecko lists it (GeckoTerminal coin id)', M(4), info(symbol='HYPE', name='Hype Other', coingecko_coin_id='hype-other')),
    ("the name's own CoinGecko coin (listed first)", M(5), info(symbol='hype', name='Hyperliquid', coingecko_coin_id='hyperliquid')),
    ('hand label', M(6), info(symbol='TRUMP', name='Trump')),
    ('official mint for the name', M(7), info(symbol='AAVE', name='Aave')),
    ('trending token (unlisted)', M(9), info(symbol='HYPE', name='Hype')),
    ('bridge name', M(8), info(symbol='AAVE', name='Aave (Wormhole)')),
    ('bridge word inside a Unicode word', 'B' * 44, info(symbol='AAVE', name='éwrapped Aave')),
    ('coin links unknown', 'C' * 44, info(symbol='AAVE', name='Aave Coin', websites=['https://aave.com'])),
    ('handles as URLs', 'D' * 44, info(symbol='HYPE', name='HYPE official', twitter_handle='https://twitter.com/HyperliquidX/status/1?s=2',
                                     telegram_handle='https://t.me/hyperliquid_announcements', websites=['https://github.com/hyperliquid'])),
    ('X handle on another host', 'E' * 44, info(symbol='HYPE', name='Hype', twitter_handle='https://example.com/HyperliquidX')),
    ('Official Trump without the word', 'F' * 44, info(symbol='TRUMP', name='Trump Official')),
    ('contains two tickers', 'G' * 44, info(symbol='XLMHYPE', name='x')),
]
index = check_index(anchors, [tuple(pair) for pair in labels])
out = []
for title, mint, attrs in cases:
    expected = []
    for anchor in anchors:
        token = {'mint': mint, 'symbol': attrs['symbol'], 'name': attrs['name'], 'coin_id': attrs['coingecko_coin_id']}
        # Census: listed = in every Solana address CoinGecko lists; the browser reads that from coingecko_coin_id.
        listed = set(anchor['official_mints']) | ({mint} if attrs['coingecko_coin_id'] else set())
        if not classify_token(anchor, token, listed, {tuple(pair) for pair in labels}):
            continue
        token_info = dict(source='info', websites=attrs['websites'], twitter_handle=attrs['twitter_handle'],
                          telegram_handle=attrs['telegram_handle'])
        links = [l for l in (anchor.get('coin_links') or {}).values()]
        expected.append({'anchor': anchor['symbol'], 'match': token['match'], 'classification': token['classification'],
                         'official_reason': token['official_reason'], 'tier': token.get('tier'),
                         'lists_coin_links': coin_link_match(token_info, links)})
    expected.sort(key=lambda m: (m['match'] != 'exact', m['anchor']))
    out.append({'title': title, 'mint': mint, 'attributes': dict(attrs, address=mint), 'expected': expected})
json.dump({'anchors': anchors, 'hand_labels': labels, 'index': index, 'cases': out}, sys.stdout, indent=1, ensure_ascii=False)
print()
