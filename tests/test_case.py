import unittest

from census.case import run_check

POOL, MINT, WSOL, BUYER = 'Pool', 'CopyMint', 'So11111111111111111111111111111111111111112', 'Buyer'


def balance(index, owner, mint, amount):
    return {'accountIndex': index, 'owner': owner, 'mint': mint, 'uiTokenAmount': {'uiAmountString': str(amount)}}


def sell_tx(seller, held, sol_out, time=1796256420):
    keys = [{'pubkey': seller, 'signer': True}, {'pubkey': 'PoolSol'}, {'pubkey': 'PoolTok'}, {'pubkey': seller + 'Acct'}]
    return {'blockTime': time, 'transaction': {'message': {'accountKeys': keys}}, 'meta': {'err': None,
            'preTokenBalances': [balance(1, POOL, WSOL, 1000), balance(2, POOL, MINT, 10), balance(3, seller, MINT, held)],
            'postTokenBalances': [balance(1, POOL, WSOL, 1000 - sol_out), balance(2, POOL, MINT, 10 + held), balance(3, seller, MINT, 0)]}}


def opening_tx(payer):
    return {'blockTime': 1, 'transaction': {'message': {'accountKeys': [{'pubkey': payer, 'signer': True}]}}, 'meta': {'err': None}}


class FakeClient:
    def __init__(self, txs, payers):
        self.txs, self.payers, self.calls = txs, payers, {'rpc': 0}

    def rpc(self, method, params):
        if method == 'getTransaction':
            return self.txs[params[0]]
        account = params[0]
        return [{'signature': 'open-' + account, 'err': None}]


class CaseTests(unittest.TestCase):
    def check(self, payer_of_second='Buyer'):
        txs = {'s1': sell_tx('A', 5, 40), 's2': sell_tx('B', 5, 30)}
        txs.update({'open-AAcct': opening_tx(BUYER), 'open-BAcct': opening_tx(payer_of_second)})
        case = {'pool': POOL, 'mint': MINT}
        check = {'txs': ['s1', 's2'], 'second': '2026-12-03T00:07:00Z', 'tokens_paid_by': BUYER,
                 'expect': {'sellers': 2, 'pool_sol_out_min': 60, 'each_sold_all': True}}
        return {label.split(' ')[0] + ' ' + label.split(' ')[-1]: (value, ok) for label, value, ok in run_check(FakeClient(txs, None), case, check)}

    def test_sell_second_is_read_from_the_chain_balances(self):
        results = self.check()
        self.assertEqual(results['SOL pool'], ('70.00', True))
        self.assertEqual(results['wallets copy'], ('2', True))
        self.assertEqual(results['sold held'], ('2 of 2', True))
        self.assertEqual(results['token Buye…uyer'], ('2 of 2', True))
        self.assertTrue(all(ok for _, ok in results.values()))

    def test_a_token_account_opened_by_someone_else_fails_the_check(self):
        results = self.check(payer_of_second='Other')
        self.assertEqual(results['token Buye…uyer'], ('1 of 2', False))


if __name__ == '__main__':
    unittest.main()
