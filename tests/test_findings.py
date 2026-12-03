import re
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from census.findings import write_finding_cards

SNAPSHOT = {'date': '2026-12-03', 'as_of': '2026-12-03T00:40:01Z'}
SUMMARY = {'claims': {
    'H1': {'value': {'copies': 1242, 'anchors': 27, 'top_anchors': [{'anchor': 'CASHCAT', 'copies': 203},
                                                                   {'anchor': 'XLM', 'copies': 173}]}},
    'H2': {'value': {'wallets': 70, 'top_wallet': {'creator': 'BZWLSFPHXmMPCcEJJdRtGS6vaUf4omVLf9AKFHBEywwS',
                                                   'anchors': ['EUL', 'EVAA', 'FIGHT', 'HBAR', 'HYPE', 'MEME', 'NEAR', 'RITUAL']}}},
    'H4': {'value': {'bursts': 0, 'measured_anchors': 0, 'anchors': []}},
    'H5': {'value': {'lookalike': {'usd_kept': 620061.84, 'launch_second_usd': 283885.51, 'measured': 411}}},
    'H8': {'value': {'search': {'seen_earlier': 2308, 'not_returned': 992}}},
    'H9': {'value': {'lookalike': {'known': 0, 'matched': 0, 'top_anchors': []}}},
    'H10': {'value': {'lookalike': {'usd_kept': 620061.84, 'quiet_usd': 443750.4, 'unread': 0}}}}}
SIZES = {'24', '30', '44', '120'}
WORDS = re.compile(r'\b(scam|fraud|rug|honeypot|victim|loss|steal|fake)', re.I)


class FindingCardTests(unittest.TestCase):
    def write(self, summary=SUMMARY):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        out = Path(folder.name)
        return out, write_finding_cards(summary, SNAPSHOT, out)

    def test_cards_show_the_summary_numbers_and_skip_unmeasured_findings(self):
        out, written = self.write()
        self.assertEqual(written, ['h1', 'h2', 'h5', 'h10', 'h8'])
        text = {name: (out / 'findings' / (name + '.svg')).read_text() for name in written}
        self.assertIn('>1,242<', text['h1'])
        self.assertIn('BZWL…ywwS', text['h2'])
        self.assertIn('>$620,062<', text['h5'])
        self.assertIn('$283,886 launch second', text['h5'])
        self.assertIn('$336,176 later buyers', text['h5'])
        self.assertIn('>992<', text['h8'])
        self.assertIn('>$443,750<', text['h10'])
        self.assertIn('$176,312 traded in the last 24 h', text['h10'])
        self.assertFalse((out / 'findings' / 'h9.svg').exists())

    def test_cards_follow_the_design_rules(self):
        out, written = self.write()
        for name in written:
            svg = (out / 'findings' / (name + '.svg')).read_text()
            root = ET.fromstring(svg)
            self.assertEqual((root.get('width'), root.get('height')), ('1200', '675'))
            self.assertIn('Data powered by CoinGecko', svg)
            self.assertIn('On-chain data powered by GeckoTerminal', svg)
            self.assertLessEqual(set(re.findall(r'font-size="(\d+)"', svg)), SIZES)
            self.assertEqual(set(re.findall(r'#[0-9a-fA-F]{6}', svg)) - {'#000000', '#ffffff', '#b2b2b2', '#f2ff66'}, set())
            self.assertNotIn('gradient', svg.lower())
            self.assertNotIn(' rx=', svg)
            self.assertIsNone(WORDS.search(re.sub(r'data:[^)"]+', '', svg)))
            # Text stays inside the card: about half an em per character at its size.
            for size, content in re.findall(r'<text x="40"[^>]*font-size="(\d+)"[^>]*>([^<]*)</text>', svg):
                self.assertLessEqual(len(content) * 0.5 * int(size), 1120, content)

    def test_stale_cards_are_removed_when_a_finding_is_no_longer_measured(self):
        out, _ = self.write()
        summary = {'claims': dict(SUMMARY['claims'], H5={'value': {'lookalike': {'usd_kept': None, 'measured': 0}}})}
        self.assertNotIn('h5', write_finding_cards(summary, SNAPSHOT, out))
        self.assertFalse((out / 'findings' / 'h5.svg').exists())
