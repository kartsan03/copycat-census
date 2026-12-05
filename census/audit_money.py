"""Audit of "USD put in, not sold" against the Solana chain (public RPC, no API key).

    python3 -m census.audit_money draw --seed 1205      # coordinator: draws the sample from the store (needs data/store)
    python3 -m census.audit_money check                  # anyone: rereads every sampled pair from the chain

A pair is one buyer of one copy that the census counts as having put money in and sold nothing in the copy's first
48 hours (CoinGecko trades). The check reads the buyer's own token account for the copy over the same 48 hours and
sorts each transaction by what moved: copy tokens in with SOL out (a buy), copy tokens out with SOL back (a sale),
copy tokens in or out with no SOL (a transfer, a burn or a mint). It reports, per pair and in total, whether the chain
also shows no sale, how many buys it shows, the SOL they cost, and where the tokens went."""
import argparse
import csv
import json
import random
import sys
import tempfile
from collections import Counter
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from .common import parse_time
from .fetch import Client, FetchError
from .solana import ata

SAMPLE = Path('docs/audit/money_sample_1205.csv')
RESULT = Path('docs/audit/money_1205.json')
PROGRAMS = {'token': 'TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA', 'token-2022': 'TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb'}
QUOTES = {'So11111111111111111111111111111111111111112', 'EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v',
          'Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB', 'USD1ttGY1N17NEEHLmELoaybftRBUSErhqYiQzvEmuB'}
RENT = Decimal('0.0031')  # opening or closing a token account moves ~0.002 SOL: not a trade
FIELDS = ['stratum', 'anchor', 'mint', 'wallet', 'token_program', 'window_start', 'window_end', 'buys', 'buy_usd']


def draw(derived, store, seed, per_stratum=10):
    rows = [r for r in csv.DictReader(open(Path(derived) / 'copies.csv', encoding='utf-8'))
            if r['tier'] == 'lookalike' and r['coverage'] == 'complete' and r['stuck_buyer_usd']]
    pairs = []
    for r in sorted(rows, key=lambda r: r['mint']):
        trades = (json.load(open(Path(store) / 'mints' / f'{r["mint"]}.json', encoding='utf-8')).get('trades') or {})
        start = parse_time(trades.get('launch_time') or r['launch_time'])
        for wallet, w in sorted(((trades.get('observations') or {}).get('wallets') or {}).items()):
            if wallet in {r['creator'], r['launched_via']} or not w['buys'] or w['sells'] or not Decimal(w['buy_usd'] or 0):
                continue
            pairs.append({'anchor': r['anchor'], 'mint': r['mint'], 'wallet': wallet, 'token_program': r['token_program'] or 'token',
                          'window_start': start.strftime('%Y-%m-%dT%H:%M:%SZ'),
                          'window_end': (start + timedelta(hours=48)).strftime('%Y-%m-%dT%H:%M:%SZ'),
                          'buys': w['buys'], 'buy_usd': f'{Decimal(w["buy_usd"]):.2f}', 'launch_second': bool(w.get('launch_second_buys'))})
    rng = random.Random(seed)
    largest = sorted(pairs, key=lambda p: -Decimal(p['buy_usd']))[:per_stratum]
    taken = {(p['mint'], p['wallet']) for p in largest}
    rest = [p for p in pairs if (p['mint'], p['wallet']) not in taken]
    first_second = rng.sample([p for p in rest if p['launch_second']], per_stratum)
    later = rng.sample([p for p in rest if not p['launch_second'] and Decimal(p['buy_usd']) >= 100], per_stratum)
    sample = ([dict(p, stratum='largest') for p in largest] + [dict(p, stratum='launch second') for p in first_second] +
              [dict(p, stratum='later, $100 or more') for p in later])
    return sample, len(pairs)


def balances(tx, owner, mint):
    """Change in the copy and in SOL (native plus wrapped and the listed stablecoins, at face value) for one owner."""
    meta, keys = tx['meta'], [k['pubkey'] for k in tx['transaction']['message']['accountKeys']]
    copy, quote = Decimal(0), Decimal(0)
    for side, sign in (('preTokenBalances', -1), ('postTokenBalances', 1)):
        for b in meta.get(side) or []:
            if b.get('owner') != owner:
                continue
            amount = Decimal(b['uiTokenAmount'].get('uiAmountString') or '0')
            if b['mint'] == mint:
                copy += sign * amount
            elif b['mint'] in QUOTES:
                quote += sign * amount
    sol = Decimal(0)
    if owner in keys:
        i = keys.index(owner)
        sol = Decimal(meta['postBalances'][i] - meta['preBalances'][i]) / Decimal(10 ** 9)
    return copy, sol + quote


def classify(copy, value):
    if copy > 0:
        return 'buy' if value < -RENT else 'received'
    if copy < 0:
        return 'sale' if value > RENT else 'sent or burned'
    return None


def check_pair(client, pair):
    account = ata(pair['wallet'], pair['mint'], PROGRAMS[pair['token_program']])
    start, end = parse_time(pair['window_start']), parse_time(pair['window_end'])
    history = client.rpc('getSignaturesForAddress', [account, {'limit': 1000, 'commitment': 'confirmed'}])
    inside = [s for s in history if not s.get('err') and s.get('blockTime')
              and start.timestamp() <= s['blockTime'] < end.timestamp()]
    events, spent, first_buy = Counter(), Decimal(0), None
    for s in reversed(inside):
        tx = client.rpc('getTransaction', [s['signature'], {'encoding': 'jsonParsed', 'maxSupportedTransactionVersion': 1,
                                                            'commitment': 'confirmed'}])
        if not tx or not tx.get('meta'):
            continue
        copy, value = balances(tx, pair['wallet'], pair['mint'])
        kind = classify(copy, value)
        if kind:
            events[kind] += 1
        if kind == 'buy':
            spent -= value
            first_buy = first_buy or s['signature']
    return {'account': account, 'transactions': len(inside), 'complete': len(history) < 1000, 'events': dict(events),
            'quote_spent': float(round(spent, 6)), 'first_buy_tx': first_buy,
            'no_sale_on_chain': events['sale'] == 0, 'buys_on_chain': events['buy']}


def check(sample_path=SAMPLE, out=RESULT, cache=None):
    client = Client(cache or tempfile.mkdtemp(prefix='audit-'), 0)
    pairs = list(csv.DictReader(open(sample_path, encoding='utf-8')))
    results = []
    for pair in pairs:
        try:
            found = check_pair(client, pair)
        except FetchError:
            found = {'error': 'rpc'}
        results.append({**pair, **found})
    read = [r for r in results if 'error' not in r]
    summary = {
        'pairs': len(results), 'read': len(read),
        'no_sale_on_chain': sum(r['no_sale_on_chain'] for r in read),
        'buys_match': sum(r['buys_on_chain'] == int(r['buys']) for r in read),
        'tokens_sent_or_burned': sum(bool(r['events'].get('sent or burned')) for r in read),
        'by_stratum': {s: sum(1 for r in read if r['stratum'] == s and r['no_sale_on_chain']) for s in sorted({r['stratum'] for r in read})},
        'rpc_calls': client.calls['rpc'],
    }
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    json.dump({'summary': summary, 'pairs': results}, open(out, 'w', encoding='utf-8'), indent=1)
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = parser.add_subparsers(dest='command', required=True)
    d = sub.add_parser('draw')
    d.add_argument('--derived', default='data/derived')
    d.add_argument('--store', default='data/store')
    d.add_argument('--seed', type=int, default=1205)
    c = sub.add_parser('check')
    c.add_argument('--sample', default=str(SAMPLE))
    c.add_argument('--out', default=str(RESULT))
    c.add_argument('--cache')
    args = parser.parse_args(argv)
    if args.command == 'draw':
        sample, population = draw(args.derived, args.store, args.seed)
        SAMPLE.parent.mkdir(parents=True, exist_ok=True)
        with open(SAMPLE, 'w', newline='', encoding='utf-8') as handle:
            writer = csv.DictWriter(handle, FIELDS, extrasaction='ignore')
            writer.writeheader()
            writer.writerows(sample)
        print(f'{len(sample)} pairs drawn from {population} buyers who put money in and sold nothing (seed {args.seed})')
        return 0
    print(json.dumps(check(args.sample, args.out, args.cache), indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())
