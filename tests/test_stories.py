import copy
import csv
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from census import stories

REPO = Path(__file__).resolve().parents[1]
CREATOR = '9xktsfVwZqWfCFYusFpWvYZYU9MZJXfPaYqYco3ckZyg'
WARREN = '5MQ8xxsd5V5w4eT1Veu8rVqGeCyG3NEJYrpX8UDNobM2'


class StoriesTests(unittest.TestCase):
    """The committed audit, funding and case files are fixed; summary.json changes daily, so it is a fixture here."""

    def setUp(self):
        Path('/tmp/ptS').mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir='/tmp/ptS')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        for key in ('case', 'reconcile', 'funding'):
            target = self.root / stories.SOURCES[key]
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(REPO / stories.SOURCES[key], target)
        case = json.loads((REPO / stories.SOURCES['case']).read_text())
        launch, sells = case['checks']
        self.result = {'case': case['case'], 'mint': case['mint'], 'checked_at': '2026-12-06T19:00:00Z', 'rpc_calls': 1,
                       'all_pass': True, 'checks': [
                           {'name': launch['name'], 'second': launch['second'], 'transactions': 1, 'results': [
                               {'check': 'transactions read', 'value': '1 of 1', 'pass': True},
                               {'check': 'SOL into the pool', 'value': '5,047.07', 'pass': True},
                               {'check': 'copy tokens out of the pool', 'value': '203,434,009', 'pass': True}]},
                           {'name': sells['name'], 'second': sells['second'], 'transactions': 100, 'results': [
                               {'check': 'SOL out of the pool', 'value': '4,928.94', 'pass': True},
                               {'check': 'wallets that gave up the copy', 'value': '200', 'pass': True},
                               {'check': 'sold everything they held', 'value': '200 of 200', 'pass': True},
                               {'check': 'token account opened in a transaction paid by 9nPH…4mzs', 'value': '200 of 200',
                                'pass': True}]}]}
        self.result['flows'] = {
            launch['name']: [{'signature': launch['txs'][0], 'read': True, 'slot': 1, 'second': launch['second'],
                              'pool_sol': 5047.07, 'pool_tokens': -203434009.0, 'sellers': []}],
            sells['name']: [{'signature': sig, 'read': True, 'slot': 10 + i % 2, 'second': sells['second'],
                             'pool_sol': -49.2894, 'pool_tokens': 996534.0,
                             'sellers': [{'wallet': f'W{i}a', 'tokens': 498267.0}, {'wallet': f'W{i}b', 'tokens': 498267.0}]}
                            for i, sig in enumerate(sells['txs'])]}
        self.write('case_result', self.result)
        top = [{'creator': WARREN, 'copies': 1, 'usd': 355667.7}, {'creator': CREATOR, 'copies': 37, 'usd': 239322.35}]
        self.summary = {'schema_version': 1, 'claims': {
            'H1': {'value': {'copies': 1904, 'anchors': 40, 'top_fixed': [{'anchor': 'XLM', 'copies': 173}],
                             'top_anchors': [{'anchor': 'QRL', 'copies': 286}], 'lookalike_copies': 6925}},
            'H5': {'value': {'lookalike': {'top_creators': top}}},
            'H9': {'value': {'lookalike': {'total': 6925, 'known': 3915, 'matched': 1162, 'gt_known': 1162, 'gt_good': 4,
                                           'names': 41, 'website': 718, 'x': 863, 'telegram': 377,
                                           'top_fixed': [{'anchor': 'XLM', 'matched': 71}],
                                           'top_anchors': [{'anchor': 'QRL', 'matched': 254}]},
                             'real_tokens': {'good': 16, 'known': 36, 'names': 36}}}}}
        self.write('summary', self.summary)
        with (self.root / stories.SOURCES['copies']).open('w', newline='') as handle:
            writer = csv.writer(handle)
            writer.writerows([['snapshot_date', 'mint'], ['2026-12-06', 'A'], ['2026-12-06', 'B']])

    def write(self, key, value):
        path = self.root / stories.SOURCES[key]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value))

    def test_numbers_come_from_the_committed_files_and_reconcile(self):
        built = stories.build(self.root)
        self.assertEqual(built['snapshot_date'], '2026-12-06')
        quality = built['official_links']['quality_vs_identity']
        self.assertEqual((quality['lookalikes_listing_links'], quality['real_solana_tokens']),
                         ({'pass': 4, 'scored': 1162}, {'pass': 16, 'scored': 36}))
        warren = built['warren']
        self.assertEqual((warren['sell']['wallets'], warren['sell']['sold_everything'], warren['transactions']), (200, 200, 101))
        self.assertEqual((warren['launch']['sol_into_pool'], warren['sell']['sol_out_of_pool']), (5047.07, 4928.94))
        self.assertEqual(warren['buy_value_no_sale_usd'], 355667.7)
        self.assertEqual((len(warren['flow']['sell']), warren['flow']['sell_slots'], warren['flow']['tokens_sold']),
                         (100, 2, 99653400.0))
        self.assertEqual(warren['flow']['launch'][0]['pool_sol'], 5047.07)
        creator = built['creator_9xkt']
        self.assertEqual((creator['copies'], creator['buy_value_no_sale_usd']), (37, 239322.35))
        self.assertEqual(creator['funding']['creator_funded_window'],
                         {'first': '2026-12-02T22:04:42Z', 'last': '2026-12-02T22:05:33Z', 'seconds': 51, 'wallets': 40})
        self.assertEqual(creator['drawn_pairs'], {'pairs': 9, 'bought_and_burned_in_one_transaction': 9})
        money = built['money']
        self.assertEqual((money['largest_50']['pairs'], money['largest_50']['usd']), (50, 1391041.83))
        self.assertEqual({row['outcome']: row['pairs'] for row in money['drawn_40']['outcomes']},
                         {'sold on chain': 6, 'sent out of its account': 14, 'burned': 16, 'held at the end of the window': 4})
        self.assertEqual(money['not_read_usd'], 783573.75)
        self.assertEqual(money['population'], {'pairs': 173256, 'usd': 2180974.43})

    def test_a_number_that_does_not_add_up_stops_the_build(self):
        reconcile = json.loads((REPO / stories.SOURCES['reconcile']).read_text())
        broken = copy.deepcopy(reconcile)
        broken['summary']['covered_usd'] += 5
        self.write('reconcile', broken)
        with self.assertRaisesRegex(stories.Mismatch, 'covered dollars'):
            stories.build(self.root)
        self.write('reconcile', reconcile)
        funding = json.loads((REPO / stories.SOURCES['funding']).read_text())
        funding['wallets'] += 1
        self.write('funding', funding)
        with self.assertRaisesRegex(stories.Mismatch, 'funding wallets'):
            stories.build(self.root)

    def test_a_failed_or_foreign_case_run_stops_the_build(self):
        self.write('case_result', {**self.result, 'all_pass': False})
        with self.assertRaisesRegex(stories.Mismatch, 'check failed'):
            stories.build(self.root)
        self.write('case_result', {**self.result, 'mint': 'other'})
        with self.assertRaisesRegex(stories.Mismatch, 'another case'):
            stories.build(self.root)

    def test_flows_that_do_not_match_the_checked_totals_stop_the_build(self):
        sell = self.result['checks'][1]['name']
        for change, message in ((lambda rows: rows[0].update(pool_sol=-1), 'do not add up to SOL out'),
                                (lambda rows: rows[0]['sellers'].pop(), 'every selling wallet'),
                                (lambda rows: rows[0].update(read=False), 'not read')):
            broken = json.loads(json.dumps(self.result))
            change(broken['flows'][sell])
            self.write('case_result', broken)
            with self.assertRaisesRegex(stories.Mismatch, message):
                stories.build(self.root)
        self.write('case_result', {key: value for key, value in self.result.items() if key != 'flows'})
        with self.assertRaisesRegex(stories.Mismatch, 'no per-transaction flows'):
            stories.build(self.root)

    def test_case_values_read_as_numbers(self):
        self.assertEqual([stories.number(v) for v in ('5,047.07', '203,434,009', '200 of 200', 'yes')],
                         [5047.07, 203434009, 200, None])

    def test_the_committed_case_result_passes_and_matches_its_case(self):
        result = json.loads((REPO / stories.SOURCES['case_result']).read_text())
        case = json.loads((REPO / stories.SOURCES['case']).read_text())
        self.assertTrue(result['all_pass'])
        self.assertEqual([item['transactions'] for item in result['checks']], [len(check['txs']) for check in case['checks']])


if __name__ == '__main__':
    unittest.main()
