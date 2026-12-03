"""Fixed anchors and the accumulating daily selection registry."""

import csv
from pathlib import Path

from .classify import normalize, select_anchors


def registry_anchors(store, trending, pools, coins, date, limit, fixed_path):
    registry = store.read('anchors.json')
    fields = {'id', 'symbol', 'name', 'coin_ids', 'sources', 'first_selected'}
    registry = {key: value for key, value in registry.items()
                if isinstance(value, dict) and fields.issubset(value)
                and value.get('symbol') and value.get('first_selected')
                and isinstance(value['coin_ids'], list) and isinstance(value['sources'], list)}
    fixed = []
    if Path(fixed_path).exists():
        with Path(fixed_path).open(newline='', encoding='utf-8') as stream:
            for row in csv.DictReader(stream):
                key = normalize(row['symbol'])
                anchor = registry.setdefault(key, {'id': key, 'symbol': row['symbol'],
                    'name': row['name'], 'coin_ids': [], 'official_mints': [],
                    'sources': [], 'first_selected': date})
                anchor.update(name=row['name'], reason=row['reason'])
                if row['coin_id'] not in anchor['coin_ids']:
                    anchor['coin_ids'].append(row['coin_id'])
                if 'fixed' not in anchor['sources']:
                    anchor['sources'].append('fixed')
                fixed.append(key)
    older = sorted((key for key in registry if key not in fixed),
                   key=lambda key: (registry[key]['first_selected'], key))
    new = select_anchors(trending, pools, coins, limit, existing=registry)
    for anchor in new:
        anchor['first_selected'] = date
        registry[anchor['id']] = anchor
    # Accumulate sources even when a name was selected on an earlier day.
    for anchor in select_anchors(trending, pools, coins, None):
        if anchor['id'] in registry:
            for field in ('sources', 'coin_ids', 'trending_mints'):
                values = registry[anchor['id']].setdefault(field, [])
                values.extend(value for value in anchor.get(field, []) if value not in values)
    addresses = {coin['id']: coin.get('platforms', {}).get('solana') for coin in coins}
    for anchor in registry.values():
        anchor['official_mints'] = sorted({addresses[coin] for coin in anchor['coin_ids'] if addresses.get(coin)})
        # A coin id missing from /coins/list (e.g. from a trending pool's token) leaves the listing status unknown.
        anchor['unlisted_coin_ids'] = sorted(coin for coin in anchor['coin_ids'] if coin not in addresses)
    store.write('anchors.json', registry)
    return [dict(registry[key]) for key in fixed + older + [anchor['id'] for anchor in new]]
