import tempfile
import unittest
from pathlib import Path

from census.demo import demo_snapshot
from census.labels import evaluate, export_pairs, read_pairs


class LabelTests(unittest.TestCase):
    def test_precision_recall_with_false_negative_near_match(self):
        anchors = [{'symbol': 'MUSE', 'candidates': [
            {'mint': mint, 'classification': label} for mint, label in
            [('A', 'copy'), ('B', 'copy'), ('C', 'near'), ('D', 'official'), ('E', 'copy')]]}]
        labels = [{'anchor': '$MUSE', 'mint': mint, 'label': label, 'note': ''}
                  for mint, label in [('A', 'copy'), ('B', 'namesake'), ('C', 'copy'), ('D', 'official'),
                                      ('E', 'unsure'), ('Absent', 'copy')]]
        result = evaluate(anchors, labels)
        self.assertEqual((result['tp'], result['fp'], result['fn'], result['tn']), (1, 1, 1, 1))
        self.assertEqual((result['precision'], result['recall']), (.5, .5))
        self.assertEqual((result['unsure'], result['unobserved'], result['labelled']), (1, 1, 4))

    def test_derivative_reported_not_scored(self):
        anchors = [{'symbol': 'MUSE', 'candidates': [{'mint': 'A', 'classification': 'copy'},
                                                     {'mint': 'B', 'classification': 'near'}]}]
        labels = [{'anchor': 'MUSE', 'mint': 'A', 'label': 'copy', 'note': ''},
                  {'anchor': 'MUSE', 'mint': 'B', 'label': 'derivative', 'note': 'BABYMUSE'}]
        result = evaluate(anchors, labels)
        self.assertEqual((result['tp'], result['fn'], result['derivative'], result['recall']), (1, 0, 1, 1.0))

    def test_no_labels_is_not_measured(self):
        result = evaluate(demo_snapshot()['anchors'], [])
        self.assertIsNone(result['precision'])
        self.assertIsNone(result['recall'])

    def test_evaluate_optional_tier_filter(self):
        anchors = [{'symbol': 'MUSE', 'candidates': [
            {'mint': 'A', 'classification': 'copy', 'tier': 'lookalike'},
            {'mint': 'B', 'classification': 'copy', 'tier': 'ticker_share'},
            {'mint': 'C', 'classification': 'near', 'tier': 'lookalike'}]}]
        labels = [{'anchor': 'MUSE', 'mint': mint, 'label': label}
                  for mint, label in [('A', 'copy'), ('B', 'namesake'), ('C', 'copy')]]
        all_rows = evaluate(anchors, labels)
        self.assertEqual(all_rows['precision'], .5)
        lookalike = evaluate(anchors, labels, tier='lookalike')
        self.assertEqual((lookalike['tp'], lookalike['fp'], lookalike['fn'], lookalike['labelled']), (1, 0, 1, 2))
        self.assertEqual(lookalike['recall'], .5)
        self.assertEqual(evaluate(anchors, labels, tier='ticker_share')['fp'], 1)
        with self.assertRaises(ValueError):
            evaluate(anchors, labels, tier='invalid')

    def test_export_preserves_hand_labels_and_notes(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'pairs.csv'
            snapshot = demo_snapshot()
            rows = export_pairs(snapshot, path)
            self.assertEqual(len(rows), 2)
            text = path.read_text().replace('MUSE,DEMOMUSECopy,,', 'MUSE,DEMOMUSECopy,namesake,Independent name')
            path.write_text(text)
            rows = export_pairs(snapshot, path)
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[0]['label'], 'namesake')
            self.assertEqual(rows[0]['note'], 'Independent name')
            self.assertEqual(read_pairs(path), rows)

    def test_invalid_and_duplicate_labels_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'pairs.csv'
            for text in ['anchor,mint,label,note\nMUSE,A,scam,\n',
                         'anchor,mint,label,note\nMUSE,A,copy,\n$MUSE,A,official,\n',
                         'wrong,headers\n']:
                path.write_text(text)
                with self.assertRaises(ValueError):
                    read_pairs(path)
