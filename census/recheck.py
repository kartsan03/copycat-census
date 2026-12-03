"""Recompute published claims offline, with optional seeded live spot checks."""

import argparse
import json
import os
import random
import tempfile
from datetime import timedelta
from pathlib import Path

from .common import parse_time
from .derived import (ANCHOR_FIELDS, COPY_FIELDS, HEADLINES, boolean, metric_cells, number,
                      read_csv, summarize)
from .fetch import Client, FetchError, RPC_DEFAULT, fetch_trades
from .labels import read_pairs
from .metrics import trade_metrics
from .solana import bonding_curve, curve_creator


class LiveClient(Client):
    """Use fresh responses and public RPC; the inherited transport reads keys per request."""

    def _request(self, url, service, body=None, fresh=False):
        return super()._request(url, service, body, fresh=True)

    def rpc(self, method, params):
        return self._request(RPC_DEFAULT, 'rpc', {
            'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params})['result']


def check_claims(copies, anchors, pairs, expected):
    actual = summarize(copies, anchors, pairs)['claims']
    claims = expected.get('claims', {})
    if not isinstance(claims, dict):
        raise ValueError('Summary claims must be an object.')
    failed = False
    for claim_id, _, _ in HEADLINES:
        entry = claims.get(claim_id)
        wanted = entry.get('value') if isinstance(entry, dict) else None
        got = actual[claim_id]['value']
        if wanted == got:
            print(f'PASS {claim_id} ' + json.dumps(got, sort_keys=True, allow_nan=False))
        else:
            failed = True
            print(f'FAIL {claim_id} expected ' + json.dumps(wanted, sort_keys=True)
                  + ' got ' + json.dumps(got, sort_keys=True, allow_nan=False))
    for claim_id in sorted(set(claims) - set(actual)):
        failed = True
        print(f'FAIL {claim_id} expected supported claim got unknown claim')
    return 1 if failed else 0


def live_recheck(copies, count, seed, client, trade_pages=20):
    now = client.now()
    eligible = {}
    for row in sorted(copies, key=lambda row: (row['anchor'], row['mint'])):
        launch = parse_time(row.get('launch_time'))
        # Only windows the table actually measured can be compared; unknown rows have nothing to match.
        if launch and launch + timedelta(hours=48) <= now and row.get('coverage') in ('complete', 'no_trades_seen'):
            eligible.setdefault(row['mint'], row)
    sample = random.Random(seed).sample(list(eligible.values()), min(count, len(eligible)))
    print(f'LIVE seed={seed} requested={count} eligible={len(eligible)} sampled={len(sample)} distinct mints')
    failed = False
    for row in sample:
        differences = []
        creator = row.get('creator') or 'unknown'
        if row['mint'].endswith('pump'):
            try:
                address, _ = bonding_curve(row['mint'])
                account = client.rpc('getAccountInfo', [address, {'encoding': 'base64'}])['value']
                wallet = curve_creator(account)
                if wallet:
                    if wallet != creator:
                        differences.append(f'curve creator expected={creator} got={wallet}')
                    creator = wallet
                else:
                    differences.append('curve creator expected=resolved got=unavailable')
            except (FetchError, ValueError, KeyError, TypeError):
                differences.append('curve creator check unavailable')
        launch = parse_time(row['launch_time'])
        try:
            result = fetch_trades(client, row['mint'], launch, launch + timedelta(hours=48), trade_pages)
            metric = trade_metrics(result['data'], row['launch_time'], creator, now=now,
                                   complete=result['complete'], reason=result['reason'], mint=row['mint'],
                                   exclude={row['launched_via']} if row.get('launched_via') else ())
            actual = metric_cells(metric)
            for field in ('coverage', 'buyers', 'buys', 'sells', 'stuck_buyers',
                          'stuck_buyer_usd', 'stuck_launch_second_usd', 'no_sells_seen_48h'):
                convert = boolean if field == 'no_sells_seen_48h' else str if field == 'coverage' else number
                wanted, got = convert(row.get(field)), convert(actual[field])
                if wanted != got:
                    differences.append(f'{field} expected={wanted if wanted is not None else "unknown"} '
                                       f'got={got if got is not None else "unknown"}')
            if not result['complete']:
                differences.append('trade window check incomplete')
        except (FetchError, ValueError, KeyError, TypeError):
            differences.append('trade window check unavailable')
        if differences:
            failed = True
            print(f"LIVE differs {row['anchor']} {row['mint']}: " + '; '.join(differences))
        else:
            print(f"LIVE match {row['anchor']} {row['mint']}")
    return 1 if failed else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--derived', type=Path, default=Path('data/derived'))
    parser.add_argument('--pairs', type=Path, default=Path('labels/pairs.csv'))
    parser.add_argument('--live', type=int, default=0, metavar='N')
    parser.add_argument('--seed', type=int, default=0)
    parser.add_argument('--trade-pages', type=int, default=20)
    args = parser.parse_args(argv)
    if args.live < 0 or args.trade_pages < 1:
        parser.error('Live count must be nonnegative and trade pages positive.')
    if args.live and not os.environ.get('COINGECKO_API_KEY'):
        print('--live needs COINGECKO_API_KEY set in the environment; no requests made.')
        return 2
    try:
        if not args.pairs.is_file():
            raise ValueError('Labelled pairs CSV is required.')
        copies = read_csv(args.derived / 'copies.csv', COPY_FIELDS)
        anchors = read_csv(args.derived / 'anchors.csv', ANCHOR_FIELDS)
        expected = json.loads((args.derived / 'summary.json').read_text(encoding='utf-8'))
        if not isinstance(expected, dict):
            raise ValueError('Summary must be an object.')
        status = check_claims(copies, anchors, read_pairs(args.pairs), expected)
    except (OSError, ValueError, KeyError, TypeError):
        print('FAIL input expected derived CSVs, labelled pairs CSV and summary got missing or invalid input')
        return 1
    if status or not args.live:
        return status
    # Raw live responses exist only in this private temporary cache and are removed on exit.
    with tempfile.TemporaryDirectory(prefix='copycat-recheck-') as folder:
        client = LiveClient(cache=folder)
        return live_recheck(copies, args.live, args.seed, client, args.trade_pages)


if __name__ == '__main__':
    raise SystemExit(main())
