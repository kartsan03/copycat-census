import unittest
from decimal import Decimal

from census.audit_money import flows, kind_of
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


if __name__ == '__main__':
    unittest.main()
