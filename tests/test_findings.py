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
        self.assertIn('$283,886 launch-second buyers', text['h5'])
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
            self.assertIn('Data provided by CoinGecko', svg)
            self.assertIn('On-chain data provided by GeckoTerminal', svg)
            self.assertLessEqual(set(re.findall(r'font-size="(\d+)"', svg)), SIZES)
            self.assertEqual(set(re.findall(r'#[0-9a-fA-F]{6}', svg)) - {'#f7f7f4', '#171717', '#5c5c5c', '#94591c'}, set())
            self.assertNotIn('gradient', svg.lower())
            self.assertNotIn(' rx=', svg)
            self.assertIsNone(WORDS.search(re.sub(r'data:[^)"]+', '', svg)))
            # Text stays inside the card: about half an em per character at its size.
            for size, content in re.findall(r'<text x="40"[^>]*font-size="(\d+)"[^>]*>([^<]*)</text>', svg):
                self.assertLessEqual(len(content) * 0.5 * int(size), 1120, content)

    def test_a_long_name_list_on_the_creator_card_stays_inside_and_counts_the_rest(self):
        names = ['ANSEM', 'CASHCAT', 'CLAUDIA', 'FIGHT', 'INFINITE', 'Jellykit', 'Jordglob', 'MONTRA', 'PQC', 'QRL',
                 'QTC', 'SI', 'TROLL', 'Warren', 'BUFFETT', 'QI', 'mihao']
        summary = {'claims': dict(SUMMARY['claims'], H2={'value': {'wallets': 236, 'top_wallet': {
            'creator': 'AGpW9UdK4S7BaU5j5G9pTUCjbWtW9uuYDDdvN7Z9ZorH', 'anchors': names}}})}
        out, _ = self.write(summary)
        svg = (out / 'findings' / 'h2.svg').read_text()
        self.assertIn('one wallet, copies of 17 names', svg)
        line = re.search(r'<text x="40" y="446"[^>]*>([^<]*)</text>', svg).group(1)
        shown = line.split(' +')[0].split(' · ')
        self.assertEqual(shown, names[:len(shown)])
        self.assertTrue(line.endswith(f' +{17 - len(shown)}'), line)
        self.assertLessEqual(len(line) * 0.5 * 30, 1060, line)

    def test_stale_cards_are_removed_when_a_finding_is_no_longer_measured(self):
        out, _ = self.write()
        summary = {'claims': dict(SUMMARY['claims'], H5={'value': {'lookalike': {'usd_kept': None, 'measured': 0}}})}
        self.assertNotIn('h5', write_finding_cards(summary, SNAPSHOT, out))
        self.assertFalse((out / 'findings' / 'h5.svg').exists())

    def test_images_of_cut_findings_are_removed_with_their_pngs(self):
        out, _ = self.write()
        for leftover in ('h4.svg', 'h4.png'):
            (out / 'findings' / leftover).write_text('old')
        write_finding_cards(SUMMARY, SNAPSHOT, out)
        self.assertEqual(sorted(path.name for path in (out / 'findings').glob('h4.*')), [])
        self.assertTrue((out / 'findings' / 'h1.svg').exists())

    def test_h9_image_gives_the_gt_score_bar_count(self):
        claims = dict(SUMMARY['claims'], H9={'value': {'lookalike': {
            'known': 3082, 'matched': 759, 'names': 50, 'gt_known': 759, 'gt_good': 1,
            'top_anchors': [{'anchor': 'FIGHT', 'matched': 135}],
            'top_fixed': [{'anchor': 'XLM', 'matched': 71}, {'anchor': 'HBAR', 'matched': 63}]}}})
        out, written = self.write({'claims': claims})
        self.assertIn('h9', written)
        svg = (out / 'findings' / 'h9.svg').read_text()
        self.assertIn('>759<', svg)
        self.assertIn('GT Score 75 or more: 1 of 759 copies', svg)
        self.assertIn('lookalikes list the real coin’s website, X or Telegram, of 3,082 checked', svg)
        self.assertIn('+ 625 more across 48 other names', svg)  # 759 - 71 - 63 over the two bars shown
        claims['H9']['value']['real_tokens'] = {'names': 34, 'known': 22, 'good': 9}
        out, _ = self.write({'claims': claims})
        self.assertIn('1 of 759 copies · 9 of 22 real tokens', (out / 'findings' / 'h9.svg').read_text())
        self.assertIn('>XLM<', svg)
