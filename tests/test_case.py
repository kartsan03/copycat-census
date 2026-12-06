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

    def test_case_page_links_every_transaction_and_marks_each_check(self):
        from census.case import report
        case = {'case': 'A case', 'anchor': 'X', 'mint': MINT, 'creator': 'Creator', 'pool': POOL,
                'launch_time': '2026-12-03T00:00:00Z', 'source': 'Signatures from trades.', 'path': 'docs/cases/x.json',
                'checks': [{'name': 'sell second', 'txs': ['s1', 's2'], 'second': '2026-12-03T00:07:00Z'}]}
        page = report(case, [[('wallets that gave up the copy', '2', True), ('SOL out of the pool', '1.00', False)]])
        self.assertIn('(https://solscan.io/tx/s1)', page)
        self.assertIn('(https://solscan.io/tx/s2)', page)
        self.assertIn('| wallets that gave up the copy | 2 | PASS |', page)
        self.assertIn('| SOL out of the pool | 1.00 | FAIL |', page)
        self.assertIn('python3 -m census.case docs/cases/x.json --report', page)

    def test_a_token_account_opened_by_someone_else_fails_the_check(self):
        results = self.check(payer_of_second='Other')
        self.assertEqual(results['token Buye…uyer'], ('1 of 2', False))

    def test_flows_list_each_transaction_in_slot_order_with_each_sellers_tokens(self):
        from census.case import flows
        late, early = sell_tx('A', 5, 40), sell_tx('B', 3, 30)
        late['slot'], early['slot'] = 9, 8
        failed = sell_tx('C', 1, 1)
        failed['meta']['err'] = {'InstructionError': [0, 'x']}
        client = FakeClient({'s1': late, 's2': early, 's3': failed}, None)
        rows = flows(client, {'pool': POOL, 'mint': MINT}, {'txs': ['s1', 's2', 's3']})
        self.assertEqual([(row['signature'], row['read']) for row in rows], [('s3', False), ('s2', True), ('s1', True)])
        self.assertEqual((rows[1]['pool_sol'], rows[1]['pool_tokens'], rows[1]['sellers']),
                         (-30.0, 3.0, [{'wallet': 'B', 'tokens': 3.0}]))
        self.assertEqual(rows[2]['slot'], 9)

    def test_results_json_keeps_every_check_and_fails_when_one_fails(self):
        from census.case import result_json
        case = {'case': 'c', 'mint': MINT, 'checks': [{'name': 'buy', 'second': 's1', 'txs': ['a']},
                                                      {'name': 'sell', 'second': 's2', 'txs': ['b', 'c']}]}
        outcomes = [[('SOL into the pool', '5,047.07', True)], [('wallets that gave up the copy', '199', False)]]
        out = result_json(case, outcomes, 7, now='2026-12-06T00:00:00Z')
        self.assertFalse(out['all_pass'])
        self.assertEqual([c['transactions'] for c in out['checks']], [1, 2])
        self.assertEqual(out['checks'][1]['results'], [{'check': 'wallets that gave up the copy', 'value': '199', 'pass': False}])
        self.assertTrue(result_json(case, [outcomes[0], []], 0)['all_pass'])


if __name__ == '__main__':
    unittest.main()
