import json
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest import mock

from census import audit_money
from census.audit_money import draw_by_value, flows, kind_of, outcome, paid_out_by_receiver
from census.solana import ata

WSOL, USDC = 'So11111111111111111111111111111111111111112', 'EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v'
TOKEN = 'TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA'


def ix(kind, **info):
    return {'programId': TOKEN, 'parsed': {'type': kind, 'info': info}}


def tx(instructions, lamports=(0, 0), quotes=()):
    """`quotes`: (mint, before, after) balances the wallet holds in a quote token."""
    balances = lambda i: [{'accountIndex': 1, 'owner': 'W', 'mint': mint, 'uiTokenAmount': {'uiAmountString': str(v[i])}}
                          for mint, *v in quotes]
    return {'transaction': {'message': {'accountKeys': [{'pubkey': 'W'}, {'pubkey': 'Q'}], 'instructions': instructions}},
            'meta': {'preBalances': [lamports[0], 0], 'postBalances': [lamports[1], 0], 'innerInstructions': [],
                     'preTokenBalances': balances(0), 'postTokenBalances': balances(1)}}


class MoneyAuditTests(unittest.TestCase):
    def kind(self, t):
        return kind_of(*flows(t, {'Acct'}, 'W'))

    def test_buy_sale_transfer_and_account_rent_are_told_apart(self):
        self.assertEqual(self.kind(tx([ix('transferChecked', source='Pool', destination='Acct', tokenAmount={'amount': '100'})], (5 * 10 ** 9, 4 * 10 ** 9))), 'buy')
        self.assertEqual(self.kind(tx([ix('transfer', source='Acct', destination='Pool', amount='100')], (10 ** 9, 3 * 10 ** 9))), 'sale')
        # Closing the emptied account returns ~0.002 SOL of rent: a transfer, not a sale.
        self.assertEqual(self.kind(tx([ix('transfer', source='Acct', destination='Other', amount='100')], (10 ** 9, 10 ** 9 + 2_039_280))), 'sent')
        self.assertEqual(self.kind(tx([ix('transfer', source='Other', destination='Acct', amount='5')], (10 ** 9, 10 ** 9 - 5000))), 'received')

    def test_a_buy_and_burn_in_one_transaction_is_seen_although_the_balance_does_not_move(self):
        t = tx([ix('transferChecked', source='Pool', destination='Acct', tokenAmount={'amount': '100'}),
                ix('burnChecked', account='Acct', tokenAmount={'amount': '100'})], (2 * 10 ** 9, 10 ** 9))
        self.assertEqual(self.kind(t), 'bought and burned in one transaction')

    def test_wrapped_sol_counts_as_sol_and_stablecoins_stay_apart(self):
        copy_in, _, _, sol, stable = flows(tx([ix('transfer', source='Pool', destination='Acct', amount='7')],
                                                quotes=[(WSOL, 2, 0), (USDC, 50, 10)]), {'Acct'}, 'W')
        self.assertEqual((copy_in, sol, stable), (7, Decimal(-2), Decimal(-40)))

    def test_associated_token_account_matches_a_known_token_2022_account(self):
        # A Token-2022 account read from mainnet for the Warren case (docs/cases/warren_kEDx.json).
        self.assertEqual(ata('9nPHAGfH4DRaDutgAxnBDiYRicUiG8fGLSom2hNW4mzs', 'kEDxUFqsj8sfk7NYBG3iQQPycupjLyRvw8jRzGzpump',
                             'TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb'), 'Djf7Rxk4m8qyNynCfhd2MNbhrxakEku9xJC8B1PurYaF')

    def test_a_sale_paid_to_another_account_is_told_from_a_transfer(self):
        # Copy tokens go from the wallet's account to a pool's account; the pool pays wrapped SOL out to someone else.
        def swap(pool_pays):
            return {'transaction': {'message': {'accountKeys': [{'pubkey': k} for k in ('W', 'Acct', 'PoolCopy', 'PoolSol', 'X')],
                                                'instructions': [ix('transfer', source='Acct', destination='PoolCopy', amount='100')]}},
                    'meta': {'preBalances': [10 ** 9, 0, 0, 0, 0], 'postBalances': [10 ** 9, 0, 0, 0, 0], 'innerInstructions': [],
                             'preTokenBalances': [{'accountIndex': 2, 'owner': 'Pool', 'mint': 'M', 'uiTokenAmount': {'uiAmountString': '0'}},
                                                  {'accountIndex': 3, 'owner': 'Pool', 'mint': WSOL, 'uiTokenAmount': {'uiAmountString': '5'}}],
                             'postTokenBalances': [{'accountIndex': 2, 'owner': 'Pool', 'mint': 'M', 'uiTokenAmount': {'uiAmountString': '100'}},
                                                   {'accountIndex': 3, 'owner': 'Pool', 'mint': WSOL, 'uiTokenAmount': {'uiAmountString': str(5 - pool_pays)}}]}}
        self.assertTrue(paid_out_by_receiver(swap(2), {'Acct'}, 'W', 'M'))
        self.assertFalse(paid_out_by_receiver(swap(0), {'Acct'}, 'W', 'M'))

    def test_one_outcome_per_pair_with_a_sale_first(self):
        base = {'source': 'associated token account', 'no_sale_on_chain': True, 'held_at_window_end': False}
        self.assertEqual(outcome({**base, 'no_sale_on_chain': False, 'events': {'sent': 3, 'sale': 1}}), 'sold on chain')
        self.assertEqual(outcome({**base, 'events': {'buy': 1, 'sent': 668}}), 'sent out of its account')
        self.assertEqual(outcome({**base, 'events': {'bought and burned in one transaction': 15}}), 'burned')
        self.assertEqual(outcome({**base, 'events': {'buy': 1}, 'held_at_window_end': True}), 'held at the end of the window')
        self.assertEqual(outcome({**base, 'source': 'not read: the wallet has over 1,000 later transactions', 'events': {}}), 'not read')

    def test_draw_by_value_takes_the_largest_then_a_seeded_weighted_draw(self):
        pairs = [{'mint': f'M{i}', 'wallet': 'W', 'buy_usd': f'{v:.2f}'} for i, v in enumerate([5000, 10, 0, 900, 1, 300, 20])]
        first = draw_by_value(pairs, 7, top=2, drawn=3)
        self.assertEqual([p['buy_usd'] for p in first[:2]], ['5000.00', '900.00'])
        self.assertEqual(first, draw_by_value(pairs, 7, top=2, drawn=3))
        self.assertNotIn('0.00', [p['buy_usd'] for p in first])

    def test_another_sample_writes_next_to_its_own_pair_list_not_over_the_5_december_result(self):
        with tempfile.TemporaryDirectory() as directory:
            sample = Path(directory) / 'pairs.csv'
            seen = {}
            def fake_check(sample_path, out, cache):
                seen['out'] = out
                Path(out).write_text(json.dumps({'summary': {}, 'pairs': []}))
                return {}
            with mock.patch.object(audit_money, 'check', fake_check), mock.patch.object(audit_money, 'report', lambda result: ''), \
                    mock.patch('builtins.print'):
                audit_money.main(['check', '--sample', str(sample)])
            self.assertEqual(seen['out'], str(Path(directory) / 'result.json'))


if __name__ == '__main__':
    unittest.main()
