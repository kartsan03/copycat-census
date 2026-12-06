"""Recheck a documented case from the Solana chain alone (public RPC, no API key):

    python3 -m census.case docs/cases/warren_kEDx.json

Each check lists transaction signatures and what they should show. Every transaction is read with getTransaction;
the numbers come from its own balances: SOL (wrapped) into or out of the pool's accounts, the copy's tokens out of
the pool, who received or gave up the copy, and the block time. Exit code 0 when every check passes."""
import argparse
import json
from pathlib import Path
import sys
import tempfile
from datetime import datetime, timezone
from decimal import Decimal

from .fetch import Client, FetchError

WSOL = 'So11111111111111111111111111111111111111112'


def read(client, signature):
    return client.rpc('getTransaction', [signature, {'encoding': 'jsonParsed', 'maxSupportedTransactionVersion': 1,
                                                     'commitment': 'confirmed'}])


def balance_changes(tx, owner, mint):
    """Net change of `mint` held by accounts owned by `owner` in one transaction, in whole units."""
    change = Decimal(0)
    for side, sign in (('preTokenBalances', -1), ('postTokenBalances', 1)):
        for row in (tx.get('meta') or {}).get(side) or []:
            if row.get('owner') == owner and row.get('mint') == mint:
                change += sign * Decimal(row['uiTokenAmount'].get('uiAmountString') or '0')
    return change


def holders_changed(tx, mint, skip):
    """Owners (other than `skip`) whose balance of `mint` went up (+1) or down (-1) in the transaction."""
    net = {}
    for side, sign in (('preTokenBalances', -1), ('postTokenBalances', 1)):
        for row in (tx.get('meta') or {}).get(side) or []:
            if row.get('mint') == mint and row.get('owner') and row['owner'] != skip:
                net[row['owner']] = net.get(row['owner'], Decimal(0)) + sign * Decimal(row['uiTokenAmount'].get('uiAmountString') or '0')
    return {owner: (1 if value > 0 else -1) for owner, value in net.items() if value}


def seller_accounts(tx, mint, skip):
    """(token account, owner, held before, held after) for each account of `mint` whose balance fell, except `skip`'s."""
    keys = [key['pubkey'] for key in tx['transaction']['message']['accountKeys']]
    before = {keys[row['accountIndex']]: (row.get('owner'), Decimal(row['uiTokenAmount'].get('uiAmountString') or '0'))
              for row in (tx.get('meta') or {}).get('preTokenBalances') or [] if row.get('mint') == mint}
    after = {keys[row['accountIndex']]: Decimal(row['uiTokenAmount'].get('uiAmountString') or '0')
             for row in (tx.get('meta') or {}).get('postTokenBalances') or [] if row.get('mint') == mint}
    return [(account, owner, held, after.get(account, Decimal(0))) for account, (owner, held) in before.items()
            if owner != skip and after.get(account, Decimal(0)) < held]


def first_fee_payer(client, account):
    """Fee payer of the oldest successful transaction that touched `account` (the one that opened it)."""
    signatures = client.rpc('getSignaturesForAddress', [account, {'limit': 1000, 'commitment': 'confirmed'}])
    oldest = [row for row in signatures if not row.get('err')]
    if not oldest or len(signatures) == 1000:
        return None
    tx = read(client, oldest[-1]['signature'])
    return tx['transaction']['message']['accountKeys'][0]['pubkey'] if tx else None


def second(tx):
    return datetime.fromtimestamp(tx['blockTime'], timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ') if tx.get('blockTime') else None


def run_check(client, case, check):
    pool, mint = case['pool'], case['mint']
    sol, tokens, wrong_second, failed = Decimal(0), Decimal(0), 0, 0
    receivers, sellers, accounts = set(), set(), []
    for signature in check['txs']:
        try:
            tx = read(client, signature)
        except FetchError:
            tx = None
        if not tx or (tx.get('meta') or {}).get('err'):
            failed += 1
            continue
        sol += balance_changes(tx, pool, WSOL)
        tokens += balance_changes(tx, pool, mint)
        wrong_second += second(tx) != check['second']
        for owner, sign in holders_changed(tx, mint, pool).items():
            (receivers if sign > 0 else sellers).add(owner)
        accounts += seller_accounts(tx, mint, pool)
    expect, results = check['expect'], []
    results.append(('transactions read', f'{len(check["txs"]) - failed} of {len(check["txs"])}', failed == 0))
    results.append((f'all in {check["second"]}', f'{len(check["txs"]) - failed - wrong_second} of {len(check["txs"]) - failed}', wrong_second == 0))
    if 'pool_sol_in_min' in expect:
        results.append(('SOL into the pool', f'{sol:,.2f}', sol >= Decimal(str(expect['pool_sol_in_min']))))
    if 'pool_sol_out_min' in expect:
        results.append(('SOL out of the pool', f'{-sol:,.2f}', -sol >= Decimal(str(expect['pool_sol_out_min']))))
    if 'token_out_min' in expect:
        results.append(('copy tokens out of the pool', f'{-tokens:,.0f}', -tokens >= Decimal(str(expect['token_out_min']))))
    if 'wallet' in check:
        results.append((f'received by {check["wallet"][:4]}…{check["wallet"][-4:]}', 'yes' if check['wallet'] in receivers else 'no',
                        check['wallet'] in receivers))
    if 'sellers' in expect:
        results.append(('wallets that gave up the copy', f'{len(sellers)}', len(sellers) == expect['sellers']))
    if expect.get('each_sold_all'):
        emptied = sum(1 for *_, after in accounts if after == 0)
        results.append(('sold everything they held', f'{emptied} of {len(accounts)}', emptied == len(accounts)))
    if 'tokens_paid_by' in check:
        payer = check['tokens_paid_by']
        paid = sum(1 for account, *_ in accounts if first_fee_payer(client, account) == payer)
        results.append((f'token account opened in a transaction paid by {payer[:4]}…{payer[-4:]}', f'{paid} of {len(accounts)}',
                        paid == len(accounts)))
    return results


def report(case, outcomes):
    """A case page: every check with its result, and a Solscan link for every transaction and wallet it reads."""
    short = lambda key: f'{key[:4]}…{key[-4:]}'
    account = lambda key: f'[{short(key)}](https://solscan.io/account/{key})'
    lines = [f"# {case['case']}", '',
             f"Copy: [{case['anchor']} lookalike {short(case['mint'])}](https://solscan.io/token/{case['mint']}) · creator "
             f"{account(case['creator'])} · pool {account(case['pool'])} · launched {case['launch_time']}", '',
             case['source'], '',
             f"Rerun from the chain, public RPC, no key: `python3 -m census.case {case.get('path', 'docs/cases/<case>.json')} --report`", '']
    for check, results in zip(case['checks'], outcomes):
        lines += [f"## {check['name'][:1].upper() + check['name'][1:]} ({len(check['txs'])} transaction{'s' if len(check['txs']) != 1 else ''}, {check['second']})", '',
                  '| Check | Result | |', '| --- | --- | --- |']
        lines += [f"| {label} | {value} | {'PASS' if passed else 'FAIL'} |" for label, value, passed in results]
        lines += ['', 'Transactions: ' + ' · '.join(f'[{sig[:6]}](https://solscan.io/tx/{sig})' for sig in check['txs']), '']
    lines += ['These are facts read from the chain; nothing here says why anyone traded.', '']
    return '\n'.join(lines)


def flows(client, case, check):
    """Per transaction, in slot order: SOL and copy tokens into (+) or out of (-) the pool, and each wallet whose copy
    balance fell, with how much. Data for a flow chart; the checks above stay the verdict."""
    pool, mint, rows = case['pool'], case['mint'], []
    for signature in check['txs']:
        try:
            tx = read(client, signature)
        except FetchError:
            tx = None
        if not tx or (tx.get('meta') or {}).get('err'):
            rows.append({'signature': signature, 'read': False})
            continue
        sellers = {}
        for _, owner, held, after in seller_accounts(tx, mint, pool):
            sellers[owner] = sellers.get(owner, Decimal(0)) + held - after
        rows.append({'signature': signature, 'read': True, 'slot': tx.get('slot'), 'second': second(tx),
                     'pool_sol': float(balance_changes(tx, pool, WSOL)), 'pool_tokens': float(balance_changes(tx, pool, mint)),
                     'sellers': [{'wallet': owner, 'tokens': float(amount)} for owner, amount in sorted(sellers.items())]})
    return sorted(rows, key=lambda row: (row.get('slot') or 0, row['signature']))


def result_json(case, outcomes, rpc_calls, now=None, flow=None):
    """Every check's results as data, for pages and summaries that must not retype the case's numbers."""
    now = now or datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    return {'case': case['case'], 'mint': case['mint'], 'checked_at': now, 'rpc_calls': rpc_calls,
            'all_pass': all(passed for results in outcomes for *_, passed in results),
            'checks': [{'name': check['name'], 'second': check['second'], 'transactions': len(check['txs']),
                        'results': [{'check': label, 'value': value, 'pass': passed} for label, value, passed in results]}
                       for check, results in zip(case['checks'], outcomes)],
            **({'flows': flow} if flow is not None else {})}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('case')
    parser.add_argument('--cache', help='RPC response cache (default: a fresh temporary folder)')
    parser.add_argument('--report', action='store_true', help='also write the case page next to the case file (<case>.md)')
    parser.add_argument('--json', action='store_true', help='also write every result next to the case file (<case>.result.json)')
    args = parser.parse_args(argv)
    case = json.load(open(args.case, encoding='utf-8'))
    client = Client(args.cache or tempfile.mkdtemp(prefix='case-'), 0)
    print(case['case'])
    ok, outcomes = True, []
    for check in case['checks']:
        print(f'\n{check["name"]} ({len(check["txs"])} transactions)')
        outcomes.append(run_check(client, case, check))
        for label, value, passed in outcomes[-1]:
            ok &= passed
            print(f'  {"PASS" if passed else "FAIL"}  {label}: {value}')
    print(f'\nRPC calls: {client.calls["rpc"]} · ' + ('all checks pass' if ok else 'a check failed'))
    if args.report:
        page = Path(args.case).with_suffix('.md')
        page.write_text(report({**case, 'path': args.case}, outcomes), encoding='utf-8')
        print(f'case page: {page}')
    if args.json:
        out = Path(args.case).with_suffix('.result.json')
        flow = {check['name']: flows(client, case, check) for check in case['checks']}
        out.write_text(json.dumps(result_json(case, outcomes, client.calls['rpc'], flow=flow), indent=1, ensure_ascii=False)
                       + '\n', encoding='utf-8')
        print(f'results: {out}')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
