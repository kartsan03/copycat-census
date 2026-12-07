import csv
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from census import fetch as F
from census import registry_audit as R

NOW = datetime(2026, 12, 7, 10, 0, tzinfo=timezone.utc)
OFFICIAL, COPY, LINKED, SHARE, VERIFIED, GONE, LISTED, POOL, BLANK = (f'Mint{n}' + 'x' * 30 for n in range(9))


def case(case_id, mint, symbol='QRL', coin='Quantum Resistant Ledger', coin_id='quantum'):
    return {'case_id': case_id, 'mint': mint, 'symbol': symbol, 'coin_name': coin, 'coingecko_id': coin_id}


CASES = [case('C1', OFFICIAL), case('C2', COPY), case('C3', LINKED), case('C4', SHARE), case('C5', VERIFIED),
         case('C6', GONE), case('C7', LISTED), case('C8', POOL, 'Warren', 'Warren Currency', '')]
KEY = [{'case_id': c, 'our_label': label, 'stratum': 'x'} for c, label in
       (('C1', 'official'), ('C2', 'copy'), ('C3', 'ticker_share'), ('C4', 'copy'), ('C5', 'ticker_share'),
        ('C6', 'copy'), ('C7', 'copy'), ('C8', 'copy'))]
TOKENS = [{'id': OFFICIAL, 'name': 'Quantum Resistant Ledger', 'symbol': 'QRL', 'isVerified': True, 'tags': ['verified']},
          {'id': COPY, 'name': 'Quantum Resistant Ledger', 'symbol': 'QRL', 'tags': ['unknown']},
          {'id': LINKED, 'name': 'Quantum Cat', 'symbol': 'QRL', 'website': 'https://www.theqrl.org/', 'tags': []},
          {'id': SHARE, 'name': 'Queen Rat Lord', 'symbol': 'QRL'},
          {'id': VERIFIED, 'name': 'Other Project', 'symbol': 'QRL', 'tags': ['strict']},
          {'id': LISTED, 'name': 'QRL', 'symbol': 'QRL'},
          {'id': POOL, 'name': 'Warren Currency', 'symbol': 'Warren'},
          {'id': 'SomeOtherMint', 'name': 'noise', 'symbol': 'QRL'}]


class Client:
    def __init__(self, fail=False):
        self.calls, self.fail = [], fail

    def cg(self, path, **params):
        self.calls.append(path)
        if self.fail:
            raise F.FetchError('down')
        return {'id': 'quantum', 'platforms': {'solana': OFFICIAL}, 'detail_platforms': {'solana': {'contract_address': LISTED}},
                'links': {'homepage': ['https://www.theqrl.org/'], 'twitter_screen_name': 'QRLedger', 'telegram_channel_identifier': ''}}


class RegistryAuditTests(unittest.TestCase):
    def run_audit(self, client=None, get=None):
        urls = []
        def fake(url):
            urls.append(url)
            return TOKENS
        rows, result = R.audit(CASES, KEY, client or Client(), get=get or fake, now=lambda: NOW, sleep=lambda s: None,
                               hand={SHARE: 'copy'})
        return {r['case_id']: r for r in rows}, result, urls

    def test_labels_each_case_from_the_registries_alone(self):
        rows, result, urls = self.run_audit()
        self.assertEqual(len(urls), 1)
        self.assertTrue(urls[0].startswith(R.JUPITER) and OFFICIAL in urls[0])
        self.assertEqual({c: r['auto_label'] for c, r in rows.items()},
                         {'C1': 'official', 'C2': 'copy', 'C3': 'copy', 'C4': 'ticker_share', 'C5': 'unsure',
                          'C6': 'unsure', 'C7': 'official', 'C8': 'copy'})
        self.assertEqual(rows['C3']['coin_links_listed'], 'website')
        self.assertIn('verified', rows['C5']['note'])
        self.assertEqual(rows['C6']['note'], 'no Jupiter record')
        self.assertIsNone(rows['C8']['coingecko_lists_address'])
        self.assertIn('no CoinGecko record', rows['C8']['note'])
        # C3: my ticker share is confirmed by a registry copy; C4: my copy whose name no longer refers to the coin is not.
        self.assertTrue(rows['C3']['agrees'])
        self.assertFalse(rows['C4']['agrees'])
        self.assertIn('hand label in labels/pairs.csv', rows['C4']['note'])
        self.assertNotIn('hand label', rows['C7']['note'])
        self.assertFalse(rows['C7']['agrees'])
        self.assertIsNone(rows['C5']['agrees'])

    def test_summary_counts_controls_own_token_and_listed_copies(self):
        rows, result, _ = self.run_audit()
        self.assertEqual((result['cases'], result['scored'], result['agreed']), (8, 6, 4))
        self.assertEqual(result['controls'], {'n': 1, 'listed_by_coingecko': 1, 'jupiter_verified': 1, 'not_called_copy': 1})
        self.assertEqual(result['own_token']['checked'], 7)
        self.assertEqual(result['own_token']['agreed'], 6)
        self.assertEqual(result['own_token']['no_coingecko_record'], 1)
        self.assertEqual(result['mine_listed_by_coingecko'], ['C7'])
        self.assertEqual(result['mine_verified_on_jupiter'], ['C5'])
        self.assertEqual(result['by_class']['copy'], {'scored': 4, 'agreed': 2, 'unscored': 1})
        self.assertEqual(R.kappa([(True, True), (False, False)]), 1.0)
        self.assertIsNone(R.kappa([]))

    def test_a_blank_jupiter_record_is_unsure(self):
        row = R.judge(case('C9', BLANK), None, {'id': BLANK, 'name': '', 'symbol': '', 'tags': ['unknown']})
        self.assertEqual((row['auto_label'], row['note']), ('unsure', 'Jupiter record has no name or symbol'))

    def test_failed_reads_are_unsure_or_unchecked_never_guessed(self):
        def broken(url):
            raise OSError('timeout')
        rows, result, _ = self.run_audit(client=Client(fail=True), get=broken)
        self.assertTrue(all(r['auto_label'] == 'unsure' and r['note'] == 'Jupiter read failed' for r in rows.values()))
        self.assertEqual(result['scored'], 0)
        self.assertEqual(result['coingecko_read_failed'], ['quantum'])
        self.assertEqual(result['jupiter_read_failed'], 8)
        with self.assertRaises(ValueError):
            R.audit(CASES[:2], KEY, Client(), get=lambda url: [], now=lambda: NOW, sleep=lambda s: None)

    def test_markdown_splice_and_corrections(self):
        rows, result, _ = self.run_audit()
        section = R.markdown(result, list(rows.values()), 'audit/registry_1207')
        self.assertIn('| Agreement with my labels | 4 of 6 (66.7%) |', section)
        self.assertIn('No person reviewed them', section)
        self.assertIn('| C7 | copy | official |', section)
        with tempfile.TemporaryDirectory() as tmp:
            md = Path(tmp) / 'AUDIT.md'
            md.write_text('# Audit of 85 seeded cases\n\n<!-- registry:start -->\nold\n<!-- registry:end -->\n\n## Blind human review\n')
            md.write_text(R.splice(md, section))
            text = md.read_text()
            self.assertEqual(text.count(R.START), 1)
            self.assertNotIn('\nold\n', text)
            self.assertTrue(text.endswith('## Blind human review\n'))
            plain = Path(tmp) / 'PLAIN.md'
            plain.write_text('# Title\n\nBody\n')
            self.assertTrue(R.splice(plain, section).startswith('# Title\n\n' + R.START))
            fixes = Path(tmp) / 'corrections.csv'
            fixes.write_text('mint,field,old,new,reason,source,date\n')
            added = R.correct(fixes, list(rows.values()), '2026-12-07')
            self.assertEqual([a['mint'] for a in added], [LISTED])
            self.assertEqual(R.correct(fixes, list(rows.values()), '2026-12-07'), [])
            with fixes.open() as stream:
                written = list(csv.DictReader(stream))
            self.assertEqual((written[0]['field'], written[0]['new'], written[0]['source']), ('tier', 'not_a_copy', 'coingecko /coins/quantum'))


if __name__ == '__main__':
    unittest.main()
