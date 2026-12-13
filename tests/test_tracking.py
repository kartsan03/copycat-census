import unittest
from census.tracking import summarize


class TrackingTests(unittest.TestCase):
    def test_only_readable_matching_lookalikes_are_counted(self):
        def row(mint, returned, match='website', tier='lookalike'):
            return dict(mint=mint, anchor='A', tier=tier, returned_today=returned, coin_link_match=match)

        result = summarize([dict(symbol='A', search_status='search_page_cap')], [
            row('A', 'true'), row('B', False, ['website']), row('C', None),
            row('D', False, None), row('E', 'false', 'none'), row('F', True, []),
            row('G', False, tier='ticker_share')])
        self.assertEqual(dict(result), dict(found=1, retained=1, capped=1, unknown=1, unread=1, readable=5, matches=3))
        with self.assertRaises(ValueError):
            summarize([], [row('A', True), row('A', False)])

    def test_share_chart_keeps_denominators_and_scope_separate(self):
        from census.findings import tracking_card
        from census.editorial import tracking_case
        rows = [dict(tier='lookalike', mint=str(i), anchor='ABC', coin_link_match=link, returned_today=seen)
                for i, (link, seen) in enumerate([('x;website', True), ('telegram', False), ('none', True), ('', False)])]
        result = summarize([], rows)
        chart = tracking_card({'date': '2026-12-12', 'status': 'partial'}, result)
        for label in ('2 of 3', '50.0%', 'Partial snapshot', '1 unread', 'CoinGecko', 'GeckoTerminal'):
            self.assertIn(label, chart)
        self.assertIn('download="copycat-2026-12-12.png"', tracking_case(result, '2026-12-12', 'png'))
        self.assertNotIn('download=', tracking_case(result, '2026-12-12'))
        rows[0]['returned_today'] = None
        self.assertIsNone(tracking_card({}, summarize([], rows)))
        self.assertIsNone(tracking_card({}, summarize([], [])))
