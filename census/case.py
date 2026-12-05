"""Recheck a documented case from the Solana chain alone (public RPC, no API key):

    python3 -m census.case docs/cases/warren_kEDx.json

Each check lists transaction signatures and what they should show. Every transaction is read with getTransaction;
the numbers come from its own balances: SOL (wrapped) into or out of the pool's accounts, the copy's tokens out of
the pool, who received or gave up the copy, and the block time. Exit code 0 when every check passes."""
import argparse
import json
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


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('case')
    parser.add_argument('--cache', help='RPC response cache (default: a fresh temporary folder)')
    args = parser.parse_args(argv)
    case = json.load(open(args.case, encoding='utf-8'))
    client = Client(args.cache or tempfile.mkdtemp(prefix='case-'), 0)
    print(case['case'])
    ok = True
    for check in case['checks']:
        print(f'\n{check["name"]} ({len(check["txs"])} transactions)')
        for label, value, passed in run_check(client, case, check):
            ok &= passed
            print(f'  {"PASS" if passed else "FAIL"}  {label}: {value}')
    print(f'\nRPC calls: {client.calls["rpc"]} · ' + ('all checks pass' if ok else 'a check failed'))
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
