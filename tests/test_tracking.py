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
        self.assertEqual(dict(result), dict(found=1, retained=1, capped=1, unknown=1, unread=1, matches=3))
        with self.assertRaises(ValueError):
            summarize([], [row('A', True), row('A', False)])
