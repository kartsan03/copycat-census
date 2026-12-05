import unittest
from decimal import Decimal

from census.audit_money import balances, classify
from census.solana import ata

WSOL = 'So11111111111111111111111111111111111111112'


def tx(owner, copy_before, copy_after, lamports_before, lamports_after, wsol=(0, 0)):
    keys = [{'pubkey': owner}, {'pubkey': 'Other'}]
    rows = lambda i: [{'accountIndex': 1, 'owner': owner, 'mint': 'Copy', 'uiTokenAmount': {'uiAmountString': str((copy_before, copy_after)[i])}},
                      {'accountIndex': 1, 'owner': owner, 'mint': WSOL, 'uiTokenAmount': {'uiAmountString': str(wsol[i])}}]
    return {'transaction': {'message': {'accountKeys': keys}},
            'meta': {'preBalances': [lamports_before, 0], 'postBalances': [lamports_after, 0],
                     'preTokenBalances': rows(0), 'postTokenBalances': rows(1)}}


class MoneyAuditTests(unittest.TestCase):
    def test_buy_sale_transfer_and_account_rent_are_told_apart(self):
        self.assertEqual(classify(*balances(tx('W', 0, 100, 5 * 10 ** 9, 4 * 10 ** 9), 'W', 'Copy')), 'buy')
        self.assertEqual(classify(*balances(tx('W', 100, 0, 1 * 10 ** 9, 3 * 10 ** 9), 'W', 'Copy')), 'sale')
        # Closing the emptied account returns ~0.002 SOL of rent: a transfer or burn, not a sale.
        self.assertEqual(classify(*balances(tx('W', 100, 0, 10 ** 9, 10 ** 9 + 2_039_280), 'W', 'Copy')), 'sent or burned')
        self.assertEqual(classify(*balances(tx('W', 0, 100, 10 ** 9, 10 ** 9 - 5000), 'W', 'Copy')), 'received')

    def test_wrapped_sol_counts_as_sol(self):
        copy, value = balances(tx('W', 0, 100, 10 ** 9, 10 ** 9, wsol=(2, 0)), 'W', 'Copy')
        self.assertEqual((copy, value), (Decimal(100), Decimal(-2)))
        self.assertEqual(classify(copy, value), 'buy')

    def test_associated_token_account_matches_a_known_token_2022_account(self):
        # A Token-2022 account read from mainnet for the Warren case (docs/cases/warren_kEDx.json).
        self.assertEqual(ata('9nPHAGfH4DRaDutgAxnBDiYRicUiG8fGLSom2hNW4mzs', 'kEDxUFqsj8sfk7NYBG3iQQPycupjLyRvw8jRzGzpump',
                             'TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb'), KNOWN_ATA)


KNOWN_ATA = 'Djf7Rxk4m8qyNynCfhd2MNbhrxakEku9xJC8B1PurYaF'


if __name__ == '__main__':
    unittest.main()
