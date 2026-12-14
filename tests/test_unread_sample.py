import csv
import hashlib
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from census.unread_sample import SAMPLE, audit, draw, estimate, frame


class UnreadSampleTests(unittest.TestCase):
    def test_seeded_draw_is_independent_of_table_order(self):
        groups, comparable, total, observed = frame()
        rows = list(draw(groups))
        reverse = {key: items[::-1] for key, items in reversed(groups.items())}
        self.assertEqual(list(draw(reverse)), rows)
        self.assertEqual((total, observed, len(comparable)), (18406, 2843, 3093))
        self.assertEqual(len({mint for _, mint, _ in rows}), 400)
        self.assertEqual(Counter(k for k, _, _ in rows), {
            ('false', 'false'): 183, ('false', 'true'): 26,
            ('true', 'false'): 138, ('true', 'true'): 53})

    def test_published_sample_preserves_uncomparable_records(self):
        self.assertEqual(hashlib.sha256(SAMPLE.read_bytes()).hexdigest(),
                         'ce3c9ca56f00e65e31938a2e2e03cf85abdde8aead709fac03ab5a47666d699f')
        cells, counts, observed, eligible, missing = audit()
        self.assertEqual((eligible, missing), (11328, 7078))
        self.assertEqual([cells[k] for k in sorted(cells)],
                         [[314, 11, 2], [670, 26, 6], [769, 34, 6], [1340, 53, 3]])
        self.assertEqual([round(100 * (observed + c) / eligible, 2) for c in counts], [28.83, 27.22, 30.45])

    def test_finite_population_and_weights(self):
        self.assertEqual(estimate([(4, 4, 2)]), (2, 2, 2))
        point, lower, upper = estimate([(100, 2, 1), (10, 5, 1)])
        self.assertEqual(point, 52)
        self.assertAlmostEqual((upper - lower) / 2, 1.96 * (2450 + 2) ** 0.5)
        with self.assertRaises(ValueError):
            estimate([(5, 1, 0)])

    def test_reject_substitution_missing_row_and_false_negative(self):
        text = SAMPLE.read_text()
        with SAMPLE.open() as stream:
            mint = next(csv.DictReader(stream))['mint']
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'sample.csv'
            for bad in (text.replace(mint, 'other'), text.rsplit('\n', 2)[0],
                        text.replace('no_coin_id', 'none', 1), text.replace(',none\n', ',\n', 1)):
                path.write_text(bad)
                with self.assertRaises(ValueError):
                    audit(path)
