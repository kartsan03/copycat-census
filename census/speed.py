"""How fast the money "put in, not sold" goes in, and how much of it came after the census first listed the copy.

`build` reads the trade pages a daily run cached (data/cache keeps today's and yesterday's responses), so it covers
the copies whose 48-hour window was read in those two runs. For each copy it redoes the census's own sum (buyers who
bought and sold nothing in the window, the creator left out as in the census, buys paid in SOL or a dollar
stablecoin), checks it against the stored value, and splits it by when each wallet first bought: in the launch
second, the first minute, the first hour, or later; and before or after the copy's first listing (first_seen_at).
It writes derived rows only. `check` recomputes the totals from the committed table, with no key and no network.
"""

import argparse
import csv
import json
import os
import sys
from datetime import timedelta
from pathlib import Path

from .common import parse_time
from .metrics import PRICED_QUOTES

TABLE = 'docs/audit/speed_1206.csv'
BUCKETS = (('launch_second', 1), ('first_minute', 60), ('first_hour', 3600), ('later', 48 * 3600 + 1))
FIELDS = ['mint', 'anchor', 'tier', 'launch_time', 'first_seen_at', 'listed_before_window_closed', 'stuck_buyer_usd',
          'stored_stuck_buyer_usd'] + [f'usd_first_buy_{name}' for name, _ in BUCKETS] + ['usd_first_buy_after_listing',
          'wallets_first_buy_after_listing']


def cached_trades(cache, mints):
    """Trade rows in the cached trades/range pages, by copy mint."""
    trades = {}
    for entry in os.scandir(cache):
        if not entry.name.endswith('.json') or entry.name.startswith('cg-calls'):
            continue
        with open(entry.path, 'rb') as f:
            if b'"trade"' not in f.read(2000):
                continue
        for trade in (json.load(open(entry.path, encoding='utf-8')).get('response') or {}).get('data') or []:
            if trade.get('type') != 'trade':
                continue
            attr = trade['attributes']
            for mint in {attr.get('to_token_address'), attr.get('from_token_address')} & mints:
                trades.setdefault(mint, {})[trade['id']] = attr
    return trades


def split(row, trades, excluded):
    launch, seen = parse_time(row['launch_time']), parse_time(row['first_seen_at'])
    end, mint, wallets = launch + timedelta(hours=48), row['mint'], {}
    for attr in sorted(trades.values(), key=lambda a: a['block_timestamp']):
        when = parse_time(attr.get('block_timestamp'))
        if attr.get('is_anomalous') or not when or not (launch <= when < end) or not attr.get('tx_from_address'):
            continue
        buy = attr.get('to_token_address') == mint and attr.get('from_token_address') != mint
        sell = attr.get('from_token_address') == mint and attr.get('to_token_address') != mint
        if not (buy or sell):
            continue
        state = wallets.setdefault(attr['tx_from_address'], {'buys': 0, 'sells': 0, 'usd': 0.0, 'first': None})
        if sell:
            state['sells'] += 1
            continue
        state['buys'] += 1
        state['first'] = state['first'] or when
        if attr.get('from_token_address') in PRICED_QUOTES:
            state['usd'] += float(attr.get('volume_in_usd') or 0)
    stuck = [s for wallet, s in wallets.items() if s['buys'] and not s['sells'] and wallet not in excluded]
    out = {'mint': mint, 'anchor': row['anchor'], 'tier': row['tier'], 'launch_time': row['launch_time'],
           'first_seen_at': row['first_seen_at'], 'listed_before_window_closed': seen < end,
           'stuck_buyer_usd': round(sum(s['usd'] for s in stuck), 2), 'stored_stuck_buyer_usd': float(row['stuck_buyer_usd'])}
    for name, _ in BUCKETS:
        out[f'usd_first_buy_{name}'] = 0.0
    for s in stuck:
        lag = (s['first'] - launch).total_seconds()
        name = next(name for name, limit in BUCKETS if lag < limit)
        out[f'usd_first_buy_{name}'] = round(out[f'usd_first_buy_{name}'] + s['usd'], 2)
    after = [s for s in stuck if s['first'] >= seen]
    out['usd_first_buy_after_listing'] = round(sum(s['usd'] for s in after), 2)
    out['wallets_first_buy_after_listing'] = len(after)
    return out


def build(derived='data/derived/copies.csv', store='data/store/mints', cache='data/cache', out=TABLE):
    rows = {r['mint']: r for r in csv.DictReader(open(derived, encoding='utf-8'))
            if r['coverage'] == 'complete' and r['stuck_buyer_usd'] and r['first_seen_at'] and r['launch_time']}
    table = []
    for mint, trades in sorted(cached_trades(cache, set(rows)).items()):
        metrics = json.load(open(Path(store) / f'{mint}.json', encoding='utf-8')).get('metrics') or {}
        excluded = {metrics.get('creator')} if metrics.get('creator_excluded') else set()
        table.append(split(rows[mint], trades, excluded))
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    with open(out, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, FIELDS)
        writer.writeheader()
        writer.writerows(table)
    return summary(out)


def summary(path=TABLE):
    rows = list(csv.DictReader(open(path, encoding='utf-8')))
    # Copies whose recomputed sum matches the stored one (within a dollar or 0.5%) are the ones counted.
    agree = [r for r in rows if abs(float(r['stuck_buyer_usd']) - float(r['stored_stuck_buyer_usd']))
             <= max(1.0, 0.005 * float(r['stored_stuck_buyer_usd']))]
    result = {'copies': len(rows), 'agree_with_stored': len(agree)}
    for tier in ('lookalike', 'ticker_share'):
        part = [r for r in agree if r['tier'] == tier]
        listed = [r for r in part if r['listed_before_window_closed'] == 'True']
        total = sum(float(r['stuck_buyer_usd']) for r in part)
        result[tier] = {
            'copies': len(part), 'stuck_buyer_usd': round(total, 2),
            **{name: round(sum(float(r[f'usd_first_buy_{name}']) for r in part), 2) for name, _ in BUCKETS},
            'within_first_hour_share': round(sum(float(r[f'usd_first_buy_{n}']) for r in part
                                                 for n in ('launch_second', 'first_minute', 'first_hour')) / total, 4) if total else None,
            'listed_before_window_closed': len(listed),
            'stuck_buyer_usd_in_those': round(sum(float(r['stuck_buyer_usd']) for r in listed), 2),
            'after_listing_usd': round(sum(float(r['usd_first_buy_after_listing']) for r in listed), 2),
            'after_listing_wallets': sum(int(r['wallets_first_buy_after_listing']) for r in listed),
            'median_hours_to_listing': median_hours(part),
        }
    return result


def median_hours(rows):
    lags = sorted((parse_time(r['first_seen_at']) - parse_time(r['launch_time'])).total_seconds() / 3600 for r in rows)
    return round(lags[len(lags) // 2], 1) if lags else None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('command', choices=('build', 'check'))
    parser.add_argument('--table', default=TABLE)
    args = parser.parse_args(argv)
    result = build(out=args.table) if args.command == 'build' else summary(args.table)
    print(json.dumps(result, indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())
