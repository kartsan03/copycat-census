import unittest

from census.speed import split

WSOL, OTHER, MINT = 'So11111111111111111111111111111111111111112', 'ThinQuote', 'CopyMint'


def trade(wallet, second, usd, sell=False, quote=WSOL):
    when = f'2026-12-03T00:{second // 60:02d}:{second % 60:02d}Z' if second < 3600 else f'2026-12-03T{second // 3600:02d}:00:00Z'
    pair = (MINT, quote) if sell else (quote, MINT)
    return {'block_timestamp': when, 'tx_from_address': wallet, 'from_token_address': pair[0], 'to_token_address': pair[1],
            'volume_in_usd': str(usd)}


class SpeedTests(unittest.TestCase):
    def test_money_not_sold_is_split_by_first_buy_and_listing(self):
        row = {'mint': MINT, 'anchor': 'X', 'tier': 'lookalike', 'launch_time': '2026-12-03T00:00:00Z',
               'first_seen_at': '2026-12-03T05:00:00Z', 'stuck_buyer_usd': '1111'}
        trades = {i: t for i, t in enumerate([
            trade('Creator', 0, 5000), trade('Bundle', 0, 1000), trade('Fast', 30, 100), trade('Hour', 600, 10),
            trade('Late', 6 * 3600, 1), trade('Seller', 5, 50), trade('Seller', 900, 60, sell=True),
            trade('Thin', 20, 999, quote=OTHER)])}
        out = split(row, trades, excluded={'Creator'})
        self.assertEqual(out['stuck_buyer_usd'], 1111.0)
        self.assertEqual((out['usd_first_buy_launch_second'], out['usd_first_buy_first_minute'], out['usd_first_buy_first_hour'],
                          out['usd_first_buy_later']), (1000.0, 100.0, 10.0, 1.0))
        self.assertEqual((out['usd_first_buy_after_listing'], out['wallets_first_buy_after_listing']), (1.0, 1))
        self.assertTrue(out['listed_before_window_closed'])


if __name__ == '__main__':
    unittest.main()
