import json
import tempfile
import unittest
from pathlib import Path

from census import audit
from census.derived import write_csv


class AuditTests(unittest.TestCase):
    def setUp(self):
        Path('/tmp/ptS').mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir='/tmp/ptS')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_score_excludes_unsure_and_derivative_and_uses_our_class_denominators(self):
        key = self.root / 'key.csv'
        review = self.root / 'review.csv'
        labels = ['copy', 'copy', 'namesake', 'official', 'copy', 'ticker_share', 'copy']
        reviews = ['copy', 'namesake', 'namesake', 'copy', 'unsure', 'copy', 'derivative']
        write_csv(key, ['case_id', 'our_label', 'stratum'],
                  [dict(case_id=str(i), our_label=label, stratum='test') for i, label in enumerate(labels)])
        write_csv(review, ['case_id', 'label', 'note'],
                  [dict(case_id=str(i), label=label, note='a note') for i, label in enumerate(reviews)])
        result = audit.score(key, review)
        self.assertEqual(result['n_reviewed'], 7)
        self.assertEqual(result['n_scored'], 5)
        self.assertEqual(result['percent_agreement'], 60)
        self.assertEqual(result['identity_agreement'], 80)
        self.assertAlmostEqual(result['identity_kappa'], 0.0)
        self.assertEqual(result['per_class_precision']['copy'], {'n': 2, 'agreed': 1, 'precision': .5})
        # A ticker share reviewed as a copy (or namesake) confirms what the tier claims.
        self.assertEqual(result['per_class_precision']['ticker_share'], {'n': 1, 'agreed': 1, 'precision': 1.0})
        self.assertEqual(result['official_as_copy'], 1)
        self.assertEqual(result['excluded'], {'unsure': 1, 'derivative': 1})
        self.assertEqual(len(result['disagreements']), 2)
        self.assertEqual(len(result['unscored']), 2)
        self.assertIn('Not done: no person outside the build has reviewed these cases.', audit.markdown(result))
        self.assertNotIn('Reviewer:', audit.markdown(result))
        output, report = self.root / 'result.json', self.root / 'AUDIT.md'
        self.assertEqual(audit.main(['score', '--key', str(key), '--review', str(review), '--out', str(output), '--markdown', str(report)]), 0)
        self.assertEqual(json.loads(output.read_text())['n_scored'], 5)
        self.assertIn('| Agreement (%) | 60.0 |', report.read_text())

    def test_draw_is_seeded_unique_and_page_has_no_key_or_strata(self):
        derived = self.root / 'derived'
        rows = [dict(mint=f'M{i:03}', anchor='XLM', tier='lookalike' if i < 50 else 'ticker_share',
                     snapshot_date='2026-12-05', token_name='Stellar', launch_time='2026-01-01T00:00:00Z',
                     coin_link_match='none', stuck_buyer_usd=str(i)) for i in range(100)]
        write_csv(derived / 'copies.csv', list(rows[0]), rows)
        write_csv(derived / 'anchors.csv', ['symbol', 'name', 'coingecko_ids'],
                  [dict(symbol='XLM', name='Stellar', coingecko_ids='stellar')])
        write_csv(derived / 'coin_links.csv', ['mint', 'anchor', 'matched'], [])
        official = self.root / 'official.csv'
        write_csv(official, ['anchor', 'mint', 'coingecko_ids'],
                  [dict(anchor='XLM', mint=f'O{i}', coingecko_ids='stellar') for i in range(10)])
        pairs = self.root / 'pairs.csv'
        write_csv(pairs, ['anchor', 'mint', 'label'], [dict(anchor='XLM', mint='M099', label='copy')])
        out = self.root / 'sample'
        audit.draw(derived, 1205, out, official=official, pairs=pairs)
        first = (out / 'cases.csv').read_bytes()
        audit.draw(derived, 1205, out, official=official, pairs=pairs)
        self.assertEqual(first, (out / 'cases.csv').read_bytes())
        cases = audit.read_cases(out / 'cases.csv')
        self.assertEqual(len({r['mint'] for r in cases}), len(cases))
        self.assertEqual(sum(r['token_name'] == 'XLM' for r in cases), 10)
        html = audit.review_page(cases)
        data = json.dumps(cases)
        for forbidden in ('our_label', 'stratum', 'key.csv', 'stuck_buyer_usd', 'ticker_share', 'lookalike'):
            self.assertNotIn(forbidden, html + data)
        self.assertIn('noindex', html)
        self.assertIn('audit.js', html)

        # Rendering publishes only the allowlisted case evidence, never key columns.
        from census.demo import demo_snapshot
        from census.render import render
        snapshot = demo_snapshot()
        snapshot['demo'] = False
        site = self.root / 'site'
        render(snapshot, site, audit_cases=out / 'cases.csv')
        public = (site / 'audit.html').read_text() + (site / 'data/audit_cases.json').read_text()
        for forbidden in ('our_label', 'stratum', 'key.csv', 'ticker_share', 'lookalike'):
            self.assertNotIn(forbidden, public)
        self.assertNotIn('audit.html', (site / 'index.html').read_text())
        self.assertFalse((site / 'data/key.csv').exists())
        render(snapshot, site, audit_cases=out / 'missing.csv')
        self.assertFalse((site / 'audit.html').exists())
        self.assertFalse((site / 'data/audit_cases.json').exists())

    def test_single_file_review_page_carries_cases_inline_and_no_labels(self):
        cases = [dict.fromkeys(audit.CASE_FIELDS, '') | {'case_id': 'C001', 'mint': 'M1', 'symbol': 'XLM', 'token_name': '</script>x'}]
        html = audit.standalone(cases)
        self.assertNotIn('assets/', html)
        self.assertIn('<script type="application/json" id="audit-data">', html)
        data = html.split('id="audit-data">', 1)[1].split('</script>', 1)[0]
        self.assertEqual(json.loads(data.replace('<\\/', '</'))[0]['token_name'], '</script>x')
        for forbidden in ('our_label', 'stratum', 'key.csv', 'ticker_share', 'lookalike'):
            self.assertNotIn(forbidden, html)

    def test_empty_and_unanimous_scores_and_invalid_reviews(self):
        key, review = self.root / 'key.csv', self.root / 'review.csv'
        write_csv(key, ['case_id', 'our_label', 'stratum'], [dict(case_id='C1', our_label='copy', stratum='test')])
        write_csv(review, ['case_id', 'label', 'note'], [])
        self.assertIsNone(audit.score(key, review)['identity_kappa'])
        write_csv(review, ['case_id', 'label', 'note'], [dict(case_id='C1', label='copy', note='')])
        result = audit.score(key, review)
        self.assertEqual(result['percent_agreement'], 100)
        self.assertIsNone(result['identity_kappa'])
        write_csv(review, ['case_id', 'label', 'note'], [dict(case_id='unknown', label='copy', note='')])
        with self.assertRaisesRegex(ValueError, 'Unknown'):
            audit.score(key, review)


if __name__ == '__main__':
    unittest.main()
