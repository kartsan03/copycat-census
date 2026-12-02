"""Tiny invented CoinGecko/RPC-shaped responses. No captured API data."""

from datetime import datetime

from census.common import UTC

NOW = datetime(2026, 12, 2, 12, tzinfo=UTC)
LAUNCH = '2026-11-29T12:00:00Z'


def pools(*tokens):
    """Tokens are (mint, symbol, pool, launch, CoinGecko ID)."""
    return {'data': [{'id': 'solana_' + pool, 'type': 'pool',
                      'attributes': {'address': pool, 'pool_created_at': launch},
                      'relationships': {'base_token': {'data': {'id': 'solana_' + mint, 'type': 'token'}}}}
                     for mint, symbol, pool, launch, coin in tokens],
            'included': [{'id': 'solana_' + mint, 'type': 'token',
                          'attributes': {'address': mint, 'symbol': symbol, 'name': symbol,
                                         'coingecko_coin_id': coin}}
                         for mint, symbol, pool, launch, coin in tokens]}


def trending(*symbols):
    return {'coins': [{'item': {'id': symbol.lower(), 'symbol': symbol, 'name': symbol}}
                      for symbol in symbols]}


def trade(number, wallet='Buyer', kind='buy', usd='10', timestamp='2026-11-29T13:00:00Z', **extra):
    return {'id': 'synthetic-' + str(number), 'type': 'trade', 'attributes': {
        'tx_from_address': wallet, 'kind': kind, 'volume_in_usd': usd,
        'block_timestamp': timestamp, **extra}}
