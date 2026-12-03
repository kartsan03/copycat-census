"""Read /info token info for copies whose stored token info predates it, then the coins' own links.

Writes only the store; the day's snapshot is rebuilt afterwards from the day's cache and the store.
"""

import argparse
import json
from pathlib import Path

from .fetch import Client, DailyCapReached, FetchError, coin_links, fetch_token_info
from .store import Store


def backfill(client, snapshot, store, limit, stop_at=None):
    as_of = client.now()
    result = {'fetched': 0, 'skipped': 0, 'failed': 0, 'coins': 0, 'stopped': 'done'}

    def late():
        return stop_at is not None and client.now() >= stop_at

    try:
        for coin in sorted({coin for anchor in snapshot['anchors'] for coin in anchor.get('coin_ids', []) if coin}):
            if late():
                result['stopped'] = 'time'
                return result
            if coin_links(client, store, coin, as_of) is not None:
                result['coins'] += 1
        rows = {}
        for anchor in snapshot['anchors']:
            for row in anchor.get('candidates', []):
                if row.get('classification') != 'copy':
                    continue
                rank = 0 if row.get('tier') == 'lookalike' else 1
                prior = rows.get(row['mint'])
                if prior is None or rank < prior[0]:
                    rows[row['mint']] = (rank, row.get('launch_time') or '')
        order = sorted(rows, key=lambda mint: (rows[mint][0], _desc(rows[mint][1]), mint))
        for mint in order:
            name = 'mints/' + mint + '.json'
            if (store.read(name).get('token_info') or {}).get('source') == 'info':
                result['skipped'] += 1
                continue
            if result['fetched'] + result['failed'] >= limit:
                result['stopped'] = 'limit'
                break
            if late():
                result['stopped'] = 'time'
                break
            try:
                info = fetch_token_info(client, mint)
            except DailyCapReached:
                raise
            except FetchError:
                info = None
            if info is None:
                result['failed'] += 1
                continue
            saved = store.read(name)
            saved['token_info'] = info
            store.write(name, saved)
            result['fetched'] += 1
    except DailyCapReached:
        result['stopped'] = 'daily_cap'
    return result


def _desc(text):
    """Sort key that puts later ISO times first and empty times last."""
    return tuple(-ord(char) for char in text) if text else (1,)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--snapshot', type=Path, required=True)
    parser.add_argument('--limit', type=int, required=True)
    parser.add_argument('--daily-cap', type=int, required=True)
    parser.add_argument('--stop-at', help='HH:MM UTC today')
    parser.add_argument('--store', type=Path, default=Path('data/store'))
    parser.add_argument('--cache', type=Path, default=Path('data/cache'))
    args = parser.parse_args(argv)
    client = Client(args.cache, args.daily_cap)
    stop_at = None
    if args.stop_at:
        hour, minute = (int(part) for part in args.stop_at.split(':'))
        stop_at = client.now().replace(hour=hour, minute=minute, second=0, microsecond=0)
    snapshot = json.loads((args.snapshot / 'snapshot.json').read_text(encoding='utf-8'))
    result = backfill(client, snapshot, Store(args.store), args.limit, stop_at)
    result['calls'] = client.calls['cg']
    print(json.dumps(result, sort_keys=True))


if __name__ == '__main__':
    main()
