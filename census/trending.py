"""Hourly trending record: raw responses kept privately under data/trending/ (gitignored).

Trending lists cannot be fetched for past hours, so this record is what the "before vs after a name
trends" metric is built on. Two calls per run; they count against the same daily cap as the census.
"""

import argparse
from pathlib import Path

from .common import iso, write_json
from .fetch import Client, FetchError

SOURCES = {
    'search_trending': ('/search/trending', {'show_max': 'coins'}),
    'solana_trending_pools': ('/onchain/networks/solana/trending_pools', {'include': 'base_token'}),
}


def record(client, out):
    """Write one file per source for this hour; return the names that failed."""
    now = client.now()
    folder = Path(out) / now.date().isoformat()
    failed = []
    for name, (path, params) in SOURCES.items():
        try:
            response = client.cg(path, fresh=True, **params)
        except FetchError:
            failed.append(name)
            continue
        write_json(folder / (now.strftime('%H%M') + '_' + name + '.json'),
                   {'recorded_at': iso(now), 'source': path, 'response': response})
    return failed


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=Path('data/trending'))
    parser.add_argument('--cache', type=Path, default=Path('data/cache'))
    parser.add_argument('--daily-cap', type=int, default=6000)
    args = parser.parse_args(argv)
    failed = record(Client(args.cache, args.daily_cap), args.out)
    print('trending recorded' + ('; failed: ' + ', '.join(failed) if failed else ''))
    return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())
