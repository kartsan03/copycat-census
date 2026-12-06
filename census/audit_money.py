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


STABLES = QUOTES - {'So11111111111111111111111111111111111111112'}
TOKEN_PROGRAMS = set(PROGRAMS.values())


def instructions(tx):
    found = list(tx['transaction']['message'].get('instructions') or [])
    for inner in (tx.get('meta') or {}).get('innerInstructions') or []:
        found += inner.get('instructions') or []
    return found


def raw_amount(info):
    return int((info.get('tokenAmount') or {}).get('amount') or info.get('amount') or 0)


def flows(tx, accounts, wallet):
    """Gross copy tokens into, out of and burned from the wallet's token accounts for the copy, from the token
    instructions (a buy and a burn in one transaction cancel out in the balances), and what the wallet paid or got:
    SOL (native plus wrapped) and dollar stablecoins, kept apart."""
    copy_in = copy_out = burned = 0
    for ix in instructions(tx):
        p = ix.get('parsed') if isinstance(ix.get('parsed'), dict) else None
        if not p or ix.get('programId') not in TOKEN_PROGRAMS:
            continue
        kind, info = p.get('type'), p.get('info') or {}
        if kind in ('transfer', 'transferChecked'):
            copy_in += raw_amount(info) if info.get('destination') in accounts else 0
            copy_out += raw_amount(info) if info.get('source') in accounts else 0
        elif kind in ('mintTo', 'mintToChecked') and info.get('account') in accounts:
            copy_in += raw_amount(info)
        elif kind in ('burn', 'burnChecked') and info.get('account') in accounts:
            burned += raw_amount(info)
    meta, keys = tx['meta'], [k['pubkey'] for k in tx['transaction']['message']['accountKeys']]
    sol = Decimal(meta['postBalances'][keys.index(wallet)] - meta['preBalances'][keys.index(wallet)]) / Decimal(10 ** 9) if wallet in keys else Decimal(0)
    stable = Decimal(0)
    for side, sign in (('preTokenBalances', -1), ('postTokenBalances', 1)):
        for b in meta.get(side) or []:
            if b.get('owner') == wallet and b['mint'] in QUOTES:
                value = sign * Decimal(b['uiTokenAmount'].get('uiAmountString') or '0')
                if b['mint'] in STABLES:
                    stable += value
                else:
                    sol += value
    return copy_in, copy_out, burned, sol, stable


def kind_of(copy_in, copy_out, burned, sol, stable):
    paid, got = sol < -RENT or stable < 0, sol > RENT or stable > 0
    if copy_in and burned:
        return 'bought and burned in one transaction' if paid else 'received and burned'
    if copy_in:
        return 'buy' if paid else 'received'
    if copy_out:
        return 'sale' if got else 'sent'
    return 'burned' if burned else None


def wallet_accounts(tx, wallet, mint):
    keys = [k['pubkey'] for k in tx['transaction']['message']['accountKeys']]
    return {keys[b['accountIndex']] for side in ('preTokenBalances', 'postTokenBalances') for b in (tx.get('meta') or {}).get(side) or []
            if b.get('owner') == wallet and b.get('mint') == mint}


def check_pair(client, pair):
    start, end = parse_time(pair['window_start']).timestamp(), parse_time(pair['window_end']).timestamp()
    read_tx = lambda sig: client.rpc('getTransaction', [sig, {'encoding': 'jsonParsed', 'maxSupportedTransactionVersion': 1,
                                                              'commitment': 'confirmed'}])
    def window(address):
        history = client.rpc('getSignaturesForAddress', [address, {'limit': 1000, 'commitment': 'confirmed'}])
        return [s for s in history if not s.get('err') and s.get('blockTime') and start <= s['blockTime'] < end], len(history) < 1000
    # The associated account under the copy's token program, then the other program, then the wallet's own history.
    programs = [PROGRAMS[pair['token_program']]] + [p for p in PROGRAMS.values() if p != PROGRAMS[pair['token_program']]]
    source, inside, complete, known = None, [], True, set()
    for program in programs:
        account = ata(pair['wallet'], pair['mint'], program)
        inside, complete = window(account)
        if inside:
            # An account opened and closed inside one transaction is in neither balance list: name it directly.
            source, known = 'associated token account', {account}
            break
    if not inside:
        inside, complete = window(pair['wallet'])
        source = ("wallet's own history" if inside else 'nothing in the window' if complete
                  else 'not read: the wallet has over 1,000 later transactions')
    events, sol, stable, first_buy = Counter(), Decimal(0), Decimal(0), None
    for s in reversed(inside):
        tx = read_tx(s['signature'])
        if not tx or not tx.get('meta'):
            continue
        accounts = known | wallet_accounts(tx, pair['wallet'], pair['mint'])
        if not accounts:
            continue
        copy_in, copy_out, burned, paid_sol, paid_stable = flows(tx, accounts, pair['wallet'])
        kind = kind_of(copy_in, copy_out, burned, paid_sol, paid_stable)
        if not kind:
            continue
        events[kind] += 1
        if kind in ('buy', 'bought and burned in one transaction'):
            sol -= paid_sol
            stable -= paid_stable
            first_buy = first_buy or s['signature']
    return {'source': source, 'transactions': len(inside), 'complete': complete, 'events': dict(events),
            'sol_paid': float(round(sol, 6)), 'stablecoins_paid': float(round(stable, 2)), 'first_buy_tx': first_buy,
            'no_sale_on_chain': events['sale'] == 0,
            'buy_transactions': events['buy'] + events['bought and burned in one transaction']}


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
    read = [r for r in results if 'error' not in r and not r['source'].startswith('not read')]
    meta = Path(sample_path).with_suffix('.meta.json')
    summary = {
        'pairs': len(results), 'read': len(read),
        'sample': None if str(sample_path) == str(SAMPLE) else str(sample_path),
        'population': json.loads(meta.read_text()).get('population') if meta.exists() else None,
        # A hand-picked set (not the seeded sample) says what it is in its own meta file.
        'intro': json.loads(meta.read_text()).get('intro') if meta.exists() else None,
        'no_sale_on_chain': sum(r['no_sale_on_chain'] for r in read),
        'sold_on_chain_usd': round(sum(float(r['buy_usd']) for r in read if not r['no_sale_on_chain']), 2),
        'paid_on_chain': sum(r['buy_transactions'] > 0 for r in read),
        'received_without_paying': sum(r['buy_transactions'] == 0 and bool(r['events'].get('received') or r['events'].get('received and burned')) for r in read),
        'bought_and_burned_in_one_transaction': sum(bool(r['events'].get('bought and burned in one transaction')) for r in read),
        'sent_out': sum(bool(r['events'].get('sent')) for r in read),
        'not_read': sum('error' in r or r['source'].startswith('not read') for r in results),
        'no_copy_moved_in_its_accounts': sum(r['source'] == "wallet's own history" and not r['events'] for r in read),
        'by_stratum': {s: sum(1 for r in read if r['stratum'] == s and r['no_sale_on_chain']) for s in sorted({r['stratum'] for r in read})},
        'rpc_calls': client.calls['rpc'],
    }
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    json.dump({'summary': summary, 'pairs': results}, open(out, 'w', encoding='utf-8'), indent=1)
    return summary


def report(result):
    """docs/audit/MONEY.md from the check's JSON: the summary and one row per pair with its first buy on Solscan."""
    s, rows = result['summary'], result['pairs']
    def money(value):
        return f'${float(value):,.2f}'
    intro = s.get('intro') or (f"A fixed sample of {s['pairs']} buyer-copy pairs (seed 1205) from the {s['population']:,} that "
                                 'the census counts as putting money into a lookalike and selling nothing in its first 48 hours '
                                 '(CoinGecko trades).')
    lines = ['# Money audit: "put in, not sold", rechecked on Solana', '', intro,
             "For each pair I read the buyer's own token account for the copy over the same 48 hours on public Solana RPC,",
             'with no key, and sort every transaction by what moved. Rerun: `python3 -m census.audit_money check`'
             + (f" `--sample {s['sample']}`." if s.get('sample') else '.'), '',
             '| Result | Pairs |', '| --- | --- |',
             f"| No sale on chain in the window | {s['no_sale_on_chain']} of {s['read']} |",
             f"| Paid for the copy on chain (SOL or dollar stablecoins) | {s['paid_on_chain']} |",
             f"| Bought and burned the copy in one transaction | {s['bought_and_burned_in_one_transaction']} |",
             f"| Sent the copy out of the account (not a sale) | {s['sent_out']} |",
             f"| Received the copy without paying (CoinGecko shows a buy of about $0) | {s['received_without_paying']} |",
             f"| No copy moved in the wallet's own accounts (the trade row names the fee payer) | {s.get('no_copy_moved_in_its_accounts', 0)} |",
             f"| Not read: the wallet has over 1,000 later transactions | {s.get('not_read', 0)} |", '',
             '| Stratum | Wallet | Copy | CoinGecko USD | On chain | SOL paid | Stablecoins paid | First buy |',
             '| --- | --- | --- | --- | --- | --- | --- | --- |']
    for r in rows:
        events = ', '.join(f'{kind} {count}' for kind, count in sorted(r.get('events', {}).items())) or r.get('source', '')
        first = f"[tx](https://solscan.io/tx/{r['first_buy_tx']})" if r.get('first_buy_tx') else '–'
        lines.append(f"| {r['stratum']} | `{r['wallet'][:4]}…{r['wallet'][-4:]}` | [{r['anchor']}](https://solscan.io/token/{r['mint']}) | "
                     f"{money(r['buy_usd'])} | {events} | {r.get('sol_paid', 0):,.4f} | {r.get('stablecoins_paid', 0):,.2f} | {first} |")
    lines += ['', 'Buy counts differ from CoinGecko\'s because a trade row is one swap leg and a transaction can hold several.',
              'A trade row names the transaction\'s fee payer, so a buy by two signers is filed under one of them. A sale found',
              'here on chain was not among CoinGecko\'s trade rows under this wallet, although the census read every page.',
              'Nothing here says why anyone bought or moved a token.', '']
    return '\n'.join(lines)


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
    summary = check(args.sample, args.out, args.cache)
    Path(args.out).with_name('MONEY.md').write_text(report(json.load(open(args.out, encoding='utf-8'))), encoding='utf-8')
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())
