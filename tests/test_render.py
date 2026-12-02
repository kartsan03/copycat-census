import contextlib
import io
import json
import tempfile
import unittest
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from unittest.mock import patch
from urllib.parse import unquote, urlparse

from census.demo import demo_snapshot
from census.fetch import main as fetch_main
from census.labels import main as labels_main
from census.render import main as render_main, render


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.tags = []

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        for name, value in attrs:
            if name in ('href', 'src'):
                self.links.append(value)


class RenderTests(unittest.TestCase):
    def test_no_sells_field_and_text(self):
        snapshot = demo_snapshot()
        self.assertTrue(snapshot['anchors'][0]['candidates'][0]['metrics']['no_sells_seen_48h'])
        Path('/tmp/ptA').mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir='/tmp/ptA') as directory:
            render(snapshot, directory)
            text = (Path(directory) / 'names/muse.html').read_text()
            self.assertIn('no sells seen in the first 48 h', text)
            self.assertNotIn('honeypot', text.lower())

    def test_render_smoke_all_links_and_attribution(self):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / 'site'
            render(demo_snapshot(), out)
            pages = list(out.rglob('*.html'))
            self.assertEqual(len(pages), 7)
            for path in pages:
                content = path.read_text()
                self.assertIn('Data provided by CoinGecko', content)
                self.assertIn('On-chain data provided by GeckoTerminal', content)
                self.assertIn('https://www.coingecko.com/en/api', content)
                self.assertIn('SYNTHETIC DEMO', content)
                parser = Links()
                parser.feed(content)
                self.assertIn('main', parser.tags)
                for link in parser.links:
                    if not urlparse(link).scheme and not link.startswith('#'):
                        self.assertTrue((path.parent / unquote(link)).is_file(), link)
            for path in out.rglob('*.svg'):
                ET.fromstring(path.read_text())
                self.assertIn('Data provided by CoinGecko', path.read_text())
                self.assertIn('On-chain data provided by GeckoTerminal', path.read_text())
                self.assertIn('SYNTHETIC DEMO', path.read_text())
            self.assertIn('SharedCreator', (out / 'creators.html').read_text())
            self.assertIn('not measured', (out / 'method.html').read_text())

    def test_html_svg_escaping_and_safe_filenames(self):
        snapshot = demo_snapshot()
        snapshot['anchors'][0]['symbol'] = '<script>alert("x")</script>'
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory)
            render(snapshot, out)
            content = (out / 'names' / 'scriptalertxscript.html').read_text()
            parser = Links()
            parser.feed(content)
            self.assertNotIn('script', parser.tags)
            self.assertIn('&lt;script&gt;', content)
            for path in out.rglob('*.svg'):
                ET.fromstring(path.read_text())

    def test_share_card_seven_day_cohort_and_coverage(self):
        snapshot = demo_snapshot()
        anchor = snapshot['anchors'][0]
        anchor['summary'].update(copies=50, copies_7d=3, stuck_buyer_usd=999,
                                 stuck_buyer_usd_7d=12, measured_copies_7d=1)
        with tempfile.TemporaryDirectory() as directory:
            render(snapshot, directory)
            card = (Path(directory) / 'cards/muse.svg').read_text()
            self.assertIn('3 copies in 7 days', card)
            self.assertIn('$12.00 stuck', card)
            self.assertIn('1/3 complete', card)
            self.assertNotIn('$999', card)

    def test_offline_cli_fetch_label_render_and_rerender_audit(self):
        with tempfile.TemporaryDirectory() as directory, patch('urllib.request.urlopen', side_effect=AssertionError('Network forbidden')):
            root = Path(directory)
            snapshot, out, pairs = root / 'snapshot', root / 'site', root / 'pairs.csv'
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(fetch_main(['--demo', '--out', str(snapshot)]), 0)
                self.assertEqual(labels_main(['--snapshot', str(snapshot), '--out', str(pairs)]), 0)
                self.assertEqual(render_main(['--snapshot', str(snapshot), '--out', str(out), '--pairs', str(pairs)]), 0)
            data = json.loads((snapshot / 'snapshot.json').read_text())
            self.assertTrue(data['demo'])
            self.assertEqual(data['calls_this_run'], {'cg': 0, 'rpc': 0})
            pairs.write_text(pairs.read_text().replace('MUSE,DEMOMUSECopy,,', 'MUSE,DEMOMUSECopy,copy,checked'))
            with contextlib.redirect_stdout(io.StringIO()):
                render_main(['--snapshot', str(snapshot), '--out', str(out), '--pairs', str(pairs)])
            self.assertIn('100.0%', (out / 'method.html').read_text())

    def test_partial_snapshot_and_unknowns_render(self):
        snapshot = demo_snapshot()
        snapshot['status'] = 'partial'
        anchor = snapshot['anchors'][0]
        anchor['candidates'][0]['metrics'].update(coverage='not_fetched', stuck_buyer_usd=None, no_sells_seen_48h=None, creator='unknown')
        anchor['summary']['stuck_buyer_usd'] = None
        with tempfile.TemporaryDirectory() as directory:
            render(snapshot, directory)
            text = (Path(directory) / 'names/muse.html').read_text()
            self.assertIn('unavailable', text)
            self.assertIn('unknown', text)
