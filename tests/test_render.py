import contextlib
import copy
import html
import io
import json
import re
import struct
import tempfile
import unittest
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from unittest.mock import patch
from urllib.parse import unquote, urlparse

from census import cards
from census.classify import check_index
from census.demo import demo_snapshot
from census.fetch import main as fetch_main
from census.labels import main as labels_main
from census.render import (CSS, SITE_URL, badge, cohort_data, derived_index, format_time, home, kpi, launch_days, main as render_main, page,
                           ranking, render)


def fake_png(width, height):
    """The head of a PNG of that size: what census.cards.png_size reads."""
    return b'\x89PNG\r\n\x1a\n' + struct.pack('>I', 13) + b'IHDR' + struct.pack('>II', width, height) + b'\x08\x06\x00\x00\x00'


def fake_raster(jobs):
    """A stand-in for census.cards.rasteriser(): writes each job's PNG at its size."""
    for _, png, (width, height) in jobs:
        Path(png).write_bytes(fake_png(width, height))
    return [png for _, png, _ in jobs]


def cohort_report(sightings, graded=(), as_of='2026-12-10T12:12:16Z'):
    """A minimal cohort/v1 report around the given sightings and graded mints."""
    return {'schema': 'cohort/v1', 'as_of': as_of, 'due_hours': 48, 'max_late_hours': 6,
            'window': {'from': '2026-12-07T00:00:00Z', 'to': '2026-12-09T20:00:00Z'},
            'prereg_sha256': 'p' * 64, 'rules_sha256': ['r' * 64], 'names_sha256': ['n' * 64],
            'live': {'polls': 10, 'minutes_covered': 60, 'copies_recorded': sum(row['source'] == 'live' for row in sightings)},
            'feed': {'enrolls': [], 'enrolled': sum(row['source'] == 'feed' for row in sightings), 'live_status': {}, 'live_agrees': 0},
            'lookup_latency_ms': {}, 'outcomes': {'graded': len(graded), 'pending': 0, 'lists_coin_links': {}},
            'sightings': sightings, 'graded': [{'mint': mint} for mint in graded], 'late': []}


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.tags = []
        self.scripts = []

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        if tag == 'script':
            self.scripts.append(dict(attrs))
        for name, value in attrs:
            if name in ('href', 'src'):
                self.links.append(value)


class RenderTests(unittest.TestCase):
    def test_partial_snapshot_is_visible_beside_the_finding(self):
        snapshot = dict(demo_snapshot(), status='partial', date='2026-12-12')
        self.assertIn('Partial snapshot (2026-12-12)', home(snapshot)[0])
        self.assertNotIn('Partial snapshot', home(dict(snapshot, status='complete'))[0])

    def test_full_denominator_joins_the_hero_only_with_its_own_audit(self):
        from census.render import follow_up
        snapshot = dict(demo_snapshot(), status='partial', date='2026-12-12')
        self.assertIsNone(follow_up(demo_snapshot(), Path('data/derived')))
        self.assertIsNone(follow_up(dict(snapshot, date='2026-12-11'), Path('data/derived')))
        lede = home(snapshot, audit=(18406, 10171, 11328, 7078, 0.28834, 0.27216, 0.30451))[0]
        self.assertIn('Of all 18,406, a 400-token audit of the 10,171 unread puts it at 28.8% (27.2–30.5%) of the 11,328 comparable; '
                      '7,078 have no CoinGecko ID to compare. Partial snapshot (2026-12-12).', lede)
        self.assertNotIn('Unchecked tokens remain unknown', lede)
        self.assertIn('Unchecked tokens remain unknown', home(snapshot)[0])


    def setUp(self):
        Path('/tmp/ptB').mkdir(exist_ok=True)

    def test_home_money_figure_is_claim_h10_in_whole_dollars_only_on_home(self):
        outcome = {'quiet_usd': 712257.39, 'usd_kept': 882678.56}
        home = kpi([], {}, outcome=outcome)
        self.assertIn('$712,257', home)
        self.assertIn('of $882,679 bought, no sale in trade rows · lookalikes with no trade in 24 h', home)
        self.assertNotIn('no trade in 24 h', kpi([], {}, name='XLM', outcome=outcome))
        self.assertNotIn('no trade in 24 h', kpi([], {}, outcome={'quiet_usd': None, 'usd_kept': 10.0}))

    def test_home_leads_with_copies_that_list_the_coins_links_and_offers_the_list(self):
        rows = [{'mint': 'A', 'classification': 'copy', 'tier': 'lookalike', 'coin_link_match': ['website']},
                {'mint': 'B', 'classification': 'copy', 'tier': 'lookalike', 'coin_link_match': []},
                {'mint': 'C', 'classification': 'copy', 'tier': 'lookalike', 'coin_link_match': None}]
        tiers = {'lookalike': {'copies': 3, 'measured_copies': 0, 'stuck_buyer_usd': None}, 'ticker_share': {'copies': 0}}
        none = {'lookalike': {'copies': 0, 'measured_copies': 0, 'stuck_buyer_usd': None}, 'ticker_share': {'copies': 0}}
        snapshot = {'anchors': [{'symbol': 'XLM', 'coin_ids': ['stellar'], 'official_mints': [], 'unlisted_coin_ids': [],
                                 'search_status': 'complete', 'search_pages': 1, 'summary': {'tiers': tiers},
                                 'candidates': rows},
                                # A coin with no Solana address and no lookalike found is not counted (as in claim H1).
                                {'symbol': 'ALGO', 'coin_ids': ['algorand'], 'official_mints': [], 'unlisted_coin_ids': [],
                                 'search_status': 'complete', 'search_pages': 1, 'summary': {'tiers': none},
                                 'candidates': []}], 'repeat_creators': []}
        home = kpi(snapshot['anchors'], snapshot, link_list=True)
        primary = home.split('class="pri">')[1].split('</div>')[0]
        self.assertEqual(primary, '1')
        self.assertIn('Solana lookalikes list the real coin’s own website, X account or Telegram, of 2 checked', home)
        self.assertIn('href="data/coin_links.csv" download', home)
        self.assertIn('lookalikes of 1 coins CoinGecko lists with no Solana token', home)
        self.assertNotIn('coin_links.csv', kpi(snapshot['anchors'], snapshot))
        # Before any token info is read, the home page still leads with claim H1.
        for row in rows:
            row['coin_link_match'] = None
        self.assertIn('Solana lookalikes of 1 coins CoinGecko lists with no Solana token</div>', kpi(snapshot['anchors'], snapshot))

    def test_limits_are_said_once_in_the_footer_not_above_the_numbers(self):
        from census.render import page
        html_text = page('Home', '<section class="kpi">1</section>', {'warnings': ['Pool search is bounded.']})
        self.assertNotIn('observed candidates', html_text.split('<footer>')[0].lower())
        footer = html_text.split('<footer>')[1]
        self.assertIn('title="Pool search is bounded."', footer)
        self.assertIn('Observed candidates · method &amp; limits', footer)

    def test_no_sells_field_and_text(self):
        snapshot = demo_snapshot()
        self.assertTrue(snapshot['anchors'][0]['candidates'][0]['metrics']['no_sells_seen_48h'])
        with tempfile.TemporaryDirectory(dir='/tmp/ptB') as directory:
            render(snapshot, directory)
            text = (Path(directory) / 'names/muse.html').read_text()
            self.assertIn('no sells seen in the first 48 h', text)
            self.assertNotIn('honeypot', text.lower())

    def test_name_page_lists_measured_copies_first_then_newest(self):
        snapshot = demo_snapshot()
        anchor = snapshot['anchors'][0]
        base = next(row for row in anchor['candidates'] if row['classification'] == 'copy')
        rows = []
        for mint, launch, usd in (('OldOpen', '2024-01-01T00:00:00Z', None), ('NewOpen', '2026-12-01T00:00:00Z', None),
                                  ('SmallUsd', '2025-06-01T00:00:00Z', 5), ('BigUsd', '2025-01-01T00:00:00Z', 50)):
            row = copy.deepcopy(base)
            row.update(mint=mint, launch_time=launch)
            row['metrics'] = dict(row.get('metrics', {}), stuck_buyer_usd=usd)
            rows.append(row)
        anchor['candidates'] = rows
        with tempfile.TemporaryDirectory(dir='/tmp/ptB') as directory:
            render(snapshot, directory)
            text = (Path(directory) / f"names/{anchor['symbol'].lower()}.html").read_text()
        order = [mint for mint in re.findall(r'id="mint-([A-Za-z]+)"', text)]
        self.assertEqual(order, ['BigUsd', 'SmallUsd', 'NewOpen', 'OldOpen'])

    def test_open_data_only_from_the_same_snapshot(self):
        snapshot = demo_snapshot()
        with tempfile.TemporaryDirectory(dir='/tmp/ptB') as directory:
            derived, out = Path(directory) / 'derived', Path(directory) / 'site'
            derived.mkdir()
            (derived / 'anchors.csv').write_text('symbol\nMUSE\n')
            (derived / 'summary.json').write_text('{}\n')
            (derived / 'copies.csv').write_text('snapshot_date,mint\n' + snapshot['date'] + ',M1\n')
            render(snapshot, out, derived)
            self.assertEqual((out / 'data/copies.csv').read_text(), (derived / 'copies.csv').read_text())
            self.assertIn('href="data/copies.csv" download', (out / 'method.html').read_text())
            self.assertFalse((out / 'data/coin_links.csv').exists())
            (derived / 'coin_links.csv').write_text('snapshot_date,mint\n')
            (derived / 'coin_links.json').write_text('{}\n')
            render(snapshot, out, derived)
            self.assertIn('href="data/coin_links.csv" download', (out / 'method.html').read_text())
            (derived / 'copies.csv').write_text('snapshot_date,mint\n1999-01-01,M1\n')
            render(snapshot, out, derived)
            self.assertFalse((out / 'data/copies.csv').exists())
            self.assertFalse((out / 'data/coin_links.csv').exists())
            self.assertNotIn('Open data', (out / 'method.html').read_text())

    def test_mint_facts_reach_the_copy_table_and_name_flags(self):
        from census.derived import copy_rows
        snapshot = demo_snapshot()
        copies = [row for anchor in snapshot['anchors'] for row in anchor['candidates'] if row['classification'] == 'copy']
        self.assertIn(copies[0], snapshot['anchors'][0]['candidates'])
        copies[0]['mint_facts'] = {'token_program': 'token-2022', 'transfer_fee_bps': 500, 'permanent_delegate': True}
        rows = {row['mint']: row for row in copy_rows(snapshot)}
        self.assertEqual([rows[copies[0]['mint']][key] for key in ('token_program', 'transfer_fee_bps', 'permanent_delegate')],
                         ['token-2022', 500, True])
        self.assertEqual([rows[copies[1]['mint']][key] for key in ('token_program', 'transfer_fee_bps', 'permanent_delegate')],
                         [None, None, None])
        with tempfile.TemporaryDirectory(dir='/tmp/ptB') as directory:
            render(snapshot, directory)
            text = (Path(directory) / 'names/muse.html').read_text()
            self.assertIn('<span class="flag">transfer fee 5%</span> <span class="flag">permanent delegate</span>', text)

    def test_link_previews_use_absolute_urls_and_the_name_card(self):
        with tempfile.TemporaryDirectory(dir='/tmp/ptB') as directory:
            render(demo_snapshot(), directory, raster=fake_raster)
            name = (Path(directory) / 'names/muse.html').read_text()
            self.assertIn('<meta property="og:image" content="https://copycat.cryptobebra.xyz/cards/muse.png">', name)
            self.assertIn('<meta property="og:url" content="https://copycat.cryptobebra.xyz/names/muse.html">', name)
            self.assertIn('<meta name="twitter:card" content="summary_large_image">', name)
            method = (Path(directory) / 'method.html').read_text()
            self.assertIn('<meta property="og:url" content="https://copycat.cryptobebra.xyz/method.html">', method)
            self.assertIn('<meta name="twitter:card" content="summary">', method)
            self.assertNotIn('og:image', method)

    def test_render_smoke_all_links_and_attribution(self):
        with tempfile.TemporaryDirectory(dir='/tmp/ptB') as directory:
            out = Path(directory) / 'site'
            render(demo_snapshot(), out)
            pages = list(out.rglob('*.html'))
            self.assertEqual(len(pages), 7)
            for path in pages:
                content = path.read_text()
                self.assertIn('Data provided by CoinGecko', content)
                self.assertIn('On-chain data provided by GeckoTerminal', content)
                self.assertIn('https://github.com/kartsan03/copycat-census', content)
                self.assertIn('https://youtu.be/KYPdUagkI2M', content)
                self.assertIn('https://www.coingecko.com/en/api', content)
                self.assertIn('https://www.geckoterminal.com', content)
                self.assertIn('assets/logos/CG-Lockup.svg', content)
                self.assertIn('assets/logos/GT-Lockup-1.svg', content)
                self.assertIn('Synthetic demo', content)
                parser = Links()
                parser.feed(content)
                self.assertIn('main', parser.tags)
                for link in parser.links:
                    if not urlparse(link).scheme and not link.startswith('#'):
                        self.assertTrue((path.parent / unquote(urlparse(link).path)).is_file(), link)
            for path in list((out / 'cards').glob('*.svg')) + list((out / 'badges').glob('*.svg')):
                ET.fromstring(path.read_text())
                self.assertIn('Data provided by CoinGecko', path.read_text())
                self.assertIn('On-chain data provided by GeckoTerminal', path.read_text())
                self.assertIn('https://www.geckoterminal.com', path.read_text())
                self.assertIn('Synthetic demo', path.read_text())
            self.assertIn('SharedCreator', (out / 'creators.html').read_text())
            self.assertIn('not measured', (out / 'method.html').read_text())

    def test_robots_txt_keeps_pages_open_and_bulk_data_closed(self):
        # Every build writes robots.txt at the site root: pages stay crawlable, the bulk data dumps do not.
        with tempfile.TemporaryDirectory(dir='/tmp/ptB') as directory:
            out = Path(directory) / 'site'
            render(demo_snapshot(), out)
            self.assertEqual((out / 'robots.txt').read_text(encoding='utf-8'),
                             'User-agent: *\n'
                             'Allow: /\n'
                             'Disallow: /data/copies.json\n'
                             'Disallow: /data/copies.csv\n'
                             'Disallow: /data/feed/v1/full.json\n'
                             'Disallow: /data/feed/v1/shards/\n')
            self.assertFalse((out / 'assets' / 'robots.txt').exists())
            rules = [line.split(':', 1)[1].strip() for line in (out / 'robots.txt').read_text().splitlines()
                     if line.startswith('Disallow:')]
            for page_path in ('/', '/index.html', '/check.html', '/creators.html', '/cohort.html', '/method.html',
                              '/methodology.html', '/cases/', '/names/', '/actions.json', '/api/'):
                self.assertFalse(any(page_path.startswith(rule) for rule in rules), page_path)

    def test_html_svg_escaping_and_safe_filenames(self):
        snapshot = demo_snapshot()
        snapshot['anchors'][0]['symbol'] = '<script>alert("x")</script>'
        with tempfile.TemporaryDirectory(dir='/tmp/ptB') as directory:
            out = Path(directory)
            render(snapshot, out)
            content = (out / 'names' / 'scriptalertxscript.html').read_text()
            parser = Links()
            parser.feed(content)
            self.assertEqual(len(parser.scripts), 1)
            self.assertEqual(parser.scripts[0]['src'], '../assets/site.js')
            self.assertNotIn('<script>alert', content)
            self.assertIn('&lt;script&gt;', content)
            for path in list((out / 'cards').glob('*.svg')) + list((out / 'badges').glob('*.svg')):
                ET.fromstring(path.read_text())

    def test_share_card_uses_every_lookalike_seen_so_far(self):
        snapshot = demo_snapshot()
        anchor = snapshot['anchors'][0]
        anchor['summary']['tiers']['lookalike'].update(copies=50, copies_7d=3, stuck_buyer_usd=999,
                                 stuck_buyer_usd_7d=12, measured_copies=4, measured_copies_7d=1)
        with tempfile.TemporaryDirectory(dir='/tmp/ptB') as directory:
            render(snapshot, directory)
            card = (Path(directory) / 'cards/muse.svg').read_text()
            self.assertIn('>50</text>', card)
            self.assertIn('>3</text>', card)
            self.assertIn('$999.00 bought by buyers with no sale in trade rows', card)
            self.assertIn('4 lookalikes measured', card)
            self.assertNotIn('$12.00', card)

    def test_offline_cli_fetch_label_render_and_rerender_audit(self):
        with tempfile.TemporaryDirectory(dir='/tmp/ptB') as directory, patch('urllib.request.urlopen', side_effect=AssertionError('Network forbidden')):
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
        with tempfile.TemporaryDirectory(dir='/tmp/ptB') as directory:
            render(snapshot, directory)
            text = (Path(directory) / 'names/muse.html').read_text()
            self.assertIn('<span class="muted">–</span>', text)
            self.assertIn('– not measured yet</caption>', text)
            self.assertNotIn('>unknown<', text)
            self.assertNotIn('>unavailable<', text)

    def test_token_name_is_verbatim_escaped_data(self):
        snapshot = demo_snapshot()
        original = 'World Liberty Fraud Institution <script>alert("x")</script> & "Coin"'
        snapshot['anchors'][0]['candidates'][0]['name'] = original
        with tempfile.TemporaryDirectory(dir='/tmp/ptB') as directory:
            out = Path(directory); render(snapshot, out)
            content = (out / 'names/muse.html').read_text()
            self.assertIn(html.escape(original, quote=True), content)
            self.assertNotIn('[omitted]', content)
            self.assertNotIn('<script>alert', content)
            self.assertEqual(snapshot['anchors'][0]['candidates'][0]['name'], original)

    def test_style_contract_and_local_assets(self):
        # Warm paper look: local fonts and art only, no lemon accent, no dot plot, motion off on request.
        for banned in ('@import', 'https://', '#f2ff66', 'launch-dot', '.strip', 'url(http'):
            self.assertNotIn(banned, CSS)
        for token in ("font-family:'Geist'", "'Geist Mono'", "font-family:'Lora'", '--bg:#f7f7f4', '@media(prefers-reduced-motion:reduce)'):
            self.assertIn(token, CSS)
        self.assertIn('animation:none!important', CSS.split('@media(prefers-reduced-motion:reduce){', 1)[1].split('\n', 1)[0])
        # Every animated end state is also the static state, so nothing stays half-drawn with motion off.
        self.assertIn('.play .wallets i{background:var(--blue);', CSS)
        with tempfile.TemporaryDirectory(dir='/tmp/ptB') as directory:
            out = Path(directory)
            render(demo_snapshot(), out)
            for path in ('fonts/SpaceGrotesk[wght].ttf', 'fonts/SpaceMono-Regular.ttf',
                         'fonts/SpaceGrotesk-OFL.txt', 'fonts/SpaceMono-OFL.txt',
                         'fonts/Geist[wght].ttf', 'fonts/GeistMono[wght].ttf', 'fonts/Geist-OFL.txt',
                         'fonts/Lora[wght].woff2', 'fonts/Lora-Italic[wght].woff2', 'fonts/Lora-OFL.txt',
                         'logos/CG-Lockup-ink.svg', 'logos/GT-Lockup-ink.svg',
                         'art/moon-wide.jpg', 'art/moon-tall.jpg', 'art/moon-band.jpg',
                         'logos/CG-Lockup.svg', 'logos/GT-Lockup-1.svg', 'site.js', 'check.js', 'solana.js',
                         'lookup.js', 'receipt.js', 'mintcheck.js'):
                self.assertTrue((out / 'assets' / path).is_file())
            for path in list((out / 'cards').glob('*.svg')) + list((out / 'badges').glob('*.svg')):
                tree = ET.fromstring(path.read_text())
                ns = {'s': 'http://www.w3.org/2000/svg'}
                expected = {'24', '30', '44', '120'} if path.parent.name == 'cards' else {'12', '14'}
                self.assertEqual({e.attrib['font-size'] for e in tree.findall('.//s:text', ns)}, expected)
                self.assertEqual(len(tree.findall('.//s:image', ns)), 2)
                self.assertTrue(all(e.attrib['href'].startswith('data:image/svg+xml;base64,') for e in tree.findall('.//s:image', ns)))

    def test_public_allowlist_no_private_fields_and_escaped_script_index(self):
        snapshot = demo_snapshot()
        candidate = snapshot['anchors'][0]['candidates'][0]
        candidate.update(price_usd='PRIVATE_PRICE', attributes={'PRIVATE_RAW': 'secret'},
                         trades=[{'volume_in_usd': 'PRIVATE_TRADE'}])
        snapshot['anchors'][0]['symbol'] = '</script><img src=x onerror=alert(1)>'
        index = derived_index(snapshot)
        expected = {'mint', 'anchor', 'tier', 'creator', 'launched_via', 'creation_signature', 'launch_time', 'traded_24h'}
        self.assertTrue(all(set(row) == expected for row in index))
        with tempfile.TemporaryDirectory(dir='/tmp/ptB') as directory:
            out = Path(directory)
            render(snapshot, out)
            for path in list(out.rglob('*.html')) + list((out / 'data').glob('*.json')):
                content = path.read_text()
                for banned in ('price_usd', 'volume_in_usd', 'token_info', 'PRIVATE_PRICE', 'PRIVATE_RAW', 'PRIVATE_TRADE',
                               'pool_created_at', 'tx_from_address', 'data/cache', 'COINGECKO_API_KEY'):
                    self.assertNotIn(banned, content)
            self.assertFalse((out / 'assets/copies.js').exists())
            self.assertNotIn('CENSUS_COPIES', (out / 'index.html').read_text())
            written = json.loads((out / 'data/copies.json').read_text())
            # The browser index adds the feed's two public facts and nothing else.
            self.assertTrue(all(set(row) == expected | {'first_seen_at', 'lists_coin_links'} for row in written))
            self.assertEqual([{k: v for k, v in row.items() if k in expected} for row in written], index)
            # The live mint check reads the tracked names and the coin's own links, nothing per copy.
            names = json.loads((out / 'data/check_names.json').read_text())
            self.assertEqual({k: names.pop(k) for k in ('snapshot_date', 'attribution')}['snapshot_date'], snapshot['date'])
            self.assertEqual(names, json.loads(json.dumps(check_index(snapshot['anchors']))))
            self.assertEqual(len(names['names']), len(snapshot['anchors']))
            self.assertTrue((out / 'assets/mintcheck.js').is_file())

    def test_missing_new_fields_are_unknown_not_reclassified(self):
        snapshot = demo_snapshot()
        snapshot.pop('high_volume_launchers')
        for anchor in snapshot['anchors']:
            anchor['summary'].pop('tiers')
            anchor.pop('trend')
            for row in anchor['candidates']:
                for key in ('tier', 'creator_method', 'launched_via', 'creation_signature', 'launchpad'):
                    row.pop(key)
        with tempfile.TemporaryDirectory(dir='/tmp/ptB') as directory:
            out = Path(directory); render(snapshot, out)
            self.assertIn('<div class="pri"><span class="muted">–</span></div>', (out / 'index.html').read_text())
            self.assertTrue(all(row['tier'] == 'unknown' for row in json.loads((out / 'data/copies.json').read_text())))
            self.assertIn('<span class="muted">–</span>', (out / 'names/muse.html').read_text())

    def test_counts_sorting_creator_dossier_and_repeat_strip(self):
        snapshot = demo_snapshot()
        a, b = snapshot['anchors']
        for anchor in (a, b):
            anchor['candidates'][0]['tier'] = 'lookalike'  # the strip draws lookalikes only
        a['summary']['tiers']['lookalike'].update(copies=7, measured_copies=1, stuck_buyer_usd=12)
        b['summary']['tiers']['lookalike'].update(copies=2, measured_copies=0)
        a['candidates'][0]['creation_signature'] = 'testSignature'
        snapshot['high_volume_launchers'] = [{'wallet': 'SERVICE', 'anchors': ['MUSE'], 'copies': 1,
                                               'names': 1, 'rate': {'tx_per_day': 600}}]
        with tempfile.TemporaryDirectory(dir='/tmp/ptB') as directory:
            out = Path(directory); render(snapshot, out)
            home = (out / 'index.html').read_text()
            self.assertIn('<div class="pri">9</div>', home)
            self.assertIn('1 of 9 lookalikes measured, first 48 h', home)
            self.assertIn('$12.00', home)
            self.assertLess(home.index('data-anchor="MUSE" tabindex="0"'), home.index('data-anchor="LUMA" tabindex="0"'))
            self.assertLess(home.index('id="all-names"'), home.index('<div class="pri">9</div>'))  # totals sit below the fold
            self.assertNotIn('launch-dot', home)
            creator = (out / 'creators.html').read_text()
            self.assertIn('Creator dossier', creator)
            self.assertIn('https://solscan.io/tx/testSignature', creator)
            self.assertIn('600.00', creator)
            self.assertIn('High-volume launchers (likely services)', creator)
            self.assertIn('data-drawer="copy-detail"', (out / 'names/muse.html').read_text())
            self.assertIn('Labelled set in progress', (out / 'method.html').read_text())


    def test_date_helper_all_display_locations_and_utc_conversion(self):
        self.assertEqual(format_time('2026-12-02T10:59:22Z', 'header'), '2 Dec 2026, 10:59 UTC')
        self.assertEqual(format_time('2026-12-01T15:04:59Z'), '2026-12-01 15:04')
        self.assertEqual(format_time('2026-12-02T00:04:59+02:00'), '2026-12-01 22:04')
        self.assertEqual(format_time('2026-12-02', 'date'), '2026-12-02')
        self.assertEqual(format_time('2026-12-02T10:59:22Z', 'date'), '2026-12-02')
        self.assertEqual(format_time(None), '–')
        self.assertEqual(format_time('invalid'), '–')
        snapshot = demo_snapshot()
        snapshot['as_of'] = '2026-12-02T10:59:22Z'
        with tempfile.TemporaryDirectory(dir='/tmp/ptB') as directory:
            out = Path(directory); render(snapshot, out)
            for path in out.rglob('*.html'):
                content = path.read_text()
                self.assertIn('as of 2 Dec 2026, 10:59 UTC', content)
                content = re.sub(r'<time[^>]+>', '<time>', content)
                self.assertNotRegex(content, r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}')
            name = (out / 'names/muse.html').read_text()
            self.assertIn('2026-11-29 12:00', name)
            self.assertIn('>2026-11-05</text>', name)  # first day of the 28-day launch chart
            self.assertIn('2026-11-29 12:00', (out / 'creators.html').read_text())
            self.assertEqual(json.loads((out / 'data/copies.json').read_text())[0]['launch_time'], '2026-11-29 12:00')
            self.assertIn('2 Dec 2026, 10:59 UTC', (out / 'cards/muse.svg').read_text())
            self.assertIn('2 Dec 2026, 10:59 UTC', (out / 'badges/muse.svg').read_text())

    def test_quiet_cells_and_unmeasured_kpi_keep_real_zero_counts(self):
        snapshot = demo_snapshot()
        anchor = snapshot['anchors'][0]
        anchor['summary']['tiers']['lookalike'].update(copies=1639, measured_copies=0)
        row = anchor['candidates'][0]
        row.pop('launch_time'); row.pop('launchpad'); row.pop('tier')
        row['metrics'].update(creator='unknown', coverage='not_fetched', window_complete=False,
                              buys=0, sells=0, buyers=0, stuck_buyer_usd=None, no_sells_seen_48h=None)
        with tempfile.TemporaryDirectory(dir='/tmp/ptB') as directory:
            out = Path(directory); render(snapshot, out)
            content = (out / 'names/muse.html').read_text()
            self.assertIn('bought, no sale in trade rows · 0 of 1,639 lookalikes measured, first 48 h', content)
            self.assertIn('<span class="sec"><span class="muted">–</span></span>', content)
            self.assertEqual(content.count('– not measured yet</caption>'), 1)
            self.assertNotIn('>unknown<', content)
            self.assertNotIn('>unavailable<', content)
            self.assertGreaterEqual(content.count('<td><span class="muted">–</span></td>'), 7)

    def test_launch_days_counts_lookalikes_in_28_days_and_stacks_repeat_creators(self):
        def row(mint, day, creator='one', tier='lookalike'):
            return {'mint': mint, 'classification': 'copy', 'tier': tier, 'launch_time': day, 'metrics': {'creator': creator}}
        rows = [row('A', '2026-12-04T10:00:00Z'), row('B', '2026-12-04T11:00:00Z', 'REPEAT'),
                row('C', '2026-12-04T12:00:00Z', tier='ticker_share'), row('D', '2026-10-01T00:00:00Z'),
                row('E', None), row('F', '2026-11-10T00:00:00Z')]
        snapshot = {'as_of': '2026-12-06T00:40:00Z', 'repeat_creators': [{'creator': 'REPEAT'}]}
        content = launch_days({'symbol': 'XLM', 'candidates': rows}, snapshot)
        self.assertIn('Lookalike launches per day', content)
        self.assertIn('3 in 28 days', content)
        self.assertIn('1 earlier', content)
        self.assertIn('1 dates not measured', content)
        self.assertEqual(content.count('<rect class="repeat rise"'), 1)
        self.assertEqual(content.count('<rect class=" rise"'), 2)
        self.assertIn('1 lookalike launch · 2026-12-04', content)
        self.assertIn('1 lookalike launch by repeat creators · 2026-12-04', content)
        self.assertIn('1 lookalike launch · 2026-11-10', content)  # bars are UTC calendar days
        self.assertNotIn('<circle', content)
        self.assertNotIn('launch-dot', content)
        self.assertIn('Launch dates not measured yet', launch_days({'symbol': 'XLM', 'candidates': rows}, {}))

    def test_cohort_page_and_registry_note_come_from_their_artifacts(self):
        report = {'schema': 'cohort/v1', 'as_of': '2026-12-07T10:00:00Z', 'due_hours': 48,
                  'window': {'from': '2026-12-07T00:00:00Z', 'to': '2026-12-09T20:00:00Z'},
                  'prereg_sha256': 'p' * 64, 'rules_sha256': ['r' * 64], 'names_sha256': ['n' * 64],
                  'live': {'polls': 100, 'minutes_covered': 300, 'copies_recorded': 208},
                  'feed': {'enrolls': [{'feed_date': '2026-12-07', 'eligible': 15, 'enrolled': 15, 'enrolled_at': '2026-12-07T04:18:07Z'}],
                           'enrolled': 15, 'live_status': {'listed': 13, 'error': 2}, 'live_agrees': 13},
                  'lookup_latency_ms': {'n': 9, 'p50': 298, 'p90': 651, 'max': 900},
                  'outcomes': {'graded': 0, 'pending': 223, 'lists_coin_links': {}},
                  'sightings': [{'mint': 'Mint1' + 'x' * 39, 'source': 'live', 'sighted_at': '2026-12-07T02:23:06Z',
                                 'launch_time': '2026-12-07T02:18:12Z', 'anchor': 'Jesus', 'tier': 'ticker_share', 'lists_coin_links': None},
                                {'mint': 'Mint2' + 'x' * 39, 'source': 'feed', 'sighted_at': '2026-12-07T04:18:07Z',
                                 'launch_time': '2026-12-07T01:00:00Z', 'anchor': 'QRL', 'tier': 'lookalike', 'lists_coin_links': ['website']}]}
        registry = {'agreed': 82, 'scored': 84, 'own_token': {'agreed': 75, 'checked': 75},
                    'controls': {'n': 10, 'listed_by_coingecko': 10, 'not_called_copy': 10}}
        snapshot = demo_snapshot(); snapshot.pop('demo', None)
        with tempfile.TemporaryDirectory(dir='/tmp/ptB') as directory:
            root = Path(directory); (root / 'audit').mkdir()
            (root / 'report.json').write_text(json.dumps(report)); (root / 'audit/registry_1207.json').write_text(json.dumps(registry))
            render(snapshot, root / 'site', cohort=root / 'report.json', registry_dir=root / 'audit')
            text = (root / 'site/cohort.html').read_text()
            self.assertIn('<div class="pri">208</div>', text)
            self.assertIn('13 of 15', text)
            self.assertIn('50.0%', text)  # 300 of the 600 minutes from window start to as_of
            self.assertIn('300 of 600 by the report cut', text)
            # Due is each token's launch + 48 h against the report cut, and the cut is stated, never called "now".
            self.assertIn('<p>Report cut 7 Dec 2026, 10:00 UTC. 48-hour outcomes: 0 measured within 6 hours of the due time, '
                          '0 read later and left out, 0 missed (not read within 6 hours), 0 due and still inside the 6-hour read window, '
                          '2 not due yet. None was due at the cut: they fall due from 9 Dec 2026, 01:00 UTC to 9 Dec 2026, 02:18 UTC, after it, '
                          'so this report has none of their outcomes.</p>', text)
            # The read window is stated, with its origin after the pre-registration.
            self.assertIn('so a read made more than 6 hours after the due time measures another stretch of the token’s life and is left '
                          'out of the table. The 6-hour limit is not in the pre-registration; it was set on 10 Dec 2026, after the first '
                          'reads.</p><p class="meta" id="due-now" hidden></p>', text)
            self.assertIn('"due":[2940,3018]', text)  # minutes from the window start, for the browser's own due count
            self.assertIn('Of those, due by the report cut</td><td>0</td>', text)
            self.assertNotIn('Nothing is due yet', text)
            self.assertIn('2 of 15', text)  # two feed rows the live read did not answer
            self.assertIn('1 of 2', text)  # one sighting with coin links not measured
            # The raw table and the hashes start folded (owner rule #7).
            self.assertIn('<details class="advanced"><summary>Every sighting (2)</summary>', text)
            self.assertIn('<details class="advanced"><summary>Rules and hashes</summary>', text)
            self.assertLess(text.index('Every sighting'), text.index('Mint2'))
            self.assertIn('href="check.html?mint=Mint2', text)
            method = (root / 'site/method.html').read_text()
            self.assertIn('It agrees on 82 of 84 cases it can score and on 75 of 75', method)
            self.assertIn('An automated check, not a person', method)
            self.assertIn('href="cohort.html"', method)
            for banned in ('scam', 'rug', 'fraud', 'honeypot', 'dump'):
                self.assertNotIn(banned, text.lower())
            # Once outcomes are read, they are split by whether the copy listed the coin's own links.
            report['outcomes'] = {'graded': 2, 'pending': 221, 'lists_coin_links': {
                'yes': {'n': 1, 'traded_h24': 1, 'median_top_reserve_usd': 5000.4, 'median_trades_h24': 12},
                'no': {'n': 1, 'traded_h24': 0, 'median_top_reserve_usd': 10.0, 'median_trades_h24': 0},
                'not_measured': {'n': 0, 'traded_h24': 0, 'median_top_reserve_usd': None, 'median_trades_h24': None}}}
            # A later cut: Mint1 measured, Mint2 (launched 7 Dec 01:00) due on 9 Dec 01:00 but not read, inside the read window.
            report['as_of'], report['graded'] = '2026-12-09T02:00:00Z', [{'mint': 'Mint1' + 'x' * 39}]
            (root / 'report.json').write_text(json.dumps(report))
            render(snapshot, root / 'site', cohort=root / 'report.json', registry_dir=root / 'audit')
            text = (root / 'site/cohort.html').read_text()
            self.assertNotIn('Nothing is due yet', text)
            self.assertIn('<p>Report cut 9 Dec 2026, 02:00 UTC. 48-hour outcomes: 2 measured within 6 hours of the due time, 0 read later '
                          'and left out, 0 missed (not read within 6 hours), 1 due and still inside the 6-hour read window, 0 not due yet.</p>', text)
            self.assertIn('Of those, due by the report cut</td><td>1</td>', text)
            self.assertIn('"due":[2940]', text)
            self.assertIn('48 hours after launch, read within 6 hours of the due time · GeckoTerminal, keyless', text)
            # Later still: Mint3 read 30.2 hours late and Mint2 never read are counted apart, out of the 48-hour table.
            report['sightings'].append({'mint': 'Mint3' + 'x' * 39, 'source': 'live', 'sighted_at': '2026-12-07T03:00:00Z',
                                        'launch_time': '2026-12-07T02:18:12Z', 'anchor': 'QRL', 'tier': 'lookalike', 'lists_coin_links': []})
            report['as_of'], report['max_late_hours'] = '2026-12-10T08:31:00Z', 6
            report['late'] = [{'mint': 'Mint3' + 'x' * 39, 'read_at': '2026-12-10T08:30:00Z', 'late_h': 30.2, 'in_window': False}]
            report['live']['launched_before_window'] = 1
            report['outcomes'].update(graded=1, late_excluded=1, missed=1, pending=0, max_late_hours=6)
            (root / 'report.json').write_text(json.dumps(report))
            render(snapshot, root / 'site', cohort=root / 'report.json', registry_dir=root / 'audit')
            text = (root / 'site/cohort.html').read_text()
            self.assertIn('<p>Report cut 10 Dec 2026, 08:31 UTC. 48-hour outcomes: 1 measured within 6 hours of the due time, 1 read later '
                          'and left out, 1 missed (not read within 6 hours), 0 due and still inside the 6-hour read window, 0 not due yet.</p>', text)
            self.assertIn('Outcomes read more than 6 hours after the due time, left out</td><td>1 of 3</td>', text)
            self.assertIn('Outcomes not read at the report cut</td><td>1 of 3</td>', text)
            self.assertIn('Of those, missed: not read within 6 hours of the due time</td><td>1</td>', text)
            self.assertIn('Live sightings left out: the feed had the token before the window</td><td>1</td>', text)
            self.assertIn('"due":[2940]', text)  # the late read is read, so only Mint2 is left for the browser's due count
            self.assertIn('48-hour outcomes measured for 1 of 3 mints by the report cut', text)
            # The chart marks the report cut, not "now".
            visuals = (Path(__file__).resolve().parents[1] / 'census/static/visuals.js').read_text()
            self.assertIn('`REPORT CUT ${day(asOf).toUpperCase()}`', visuals); self.assertNotIn("'NOW'", visuals)
            self.assertIn('$5,000', text)
            # No artifact, no page and no link.
            render(snapshot, root / 'site', cohort=None, registry_dir=None)
            self.assertFalse((root / 'site/cohort.html').exists())
            self.assertNotIn('cohort.html', (root / 'site/method.html').read_text())

    def test_cohort_lede_states_measured_coverage_and_outcome_fractions_count_mints_not_sightings(self):
        both, live_only, feed_only = ('Both' + 'x' * 40), ('Live' + 'x' * 40), ('Feed' + 'x' * 40)

        def seen(mint, source, at, **extra):
            return {'mint': mint, 'source': source, 'sighted_at': at, 'launch_time': '2026-12-07T00:30:00Z', 'anchor': 'QRL',
                    'tier': 'lookalike', 'lists_coin_links': ['website'], 'live': {'agrees': True}, **extra}
        # Four sightings of three mints: Both was seen live and enrolled from the 8 Dec feed.
        sightings = [seen(both, 'live', '2026-12-07T00:35:00Z'), seen(live_only, 'live', '2026-12-07T01:00:00Z'),
                     seen(feed_only, 'feed', '2026-12-07T00:40:01Z', feed_date='2026-12-07'),
                     seen(both, 'feed', '2026-12-08T00:40:01Z', feed_date='2026-12-08')]
        snapshot = demo_snapshot(); snapshot.pop('demo', None)
        with tempfile.TemporaryDirectory(dir='/tmp/ptB') as directory:
            root = Path(directory)

            def built(graded):
                (root / 'report.json').write_text(json.dumps(cohort_report(sightings, graded)))
                render(snapshot, root / 'site', cohort=root / 'report.json', registry_dir=None)
                text = (root / 'site/cohort.html').read_text()
                return html.unescape(re.search(r'<header class="band".*?<p>(.*?)</p>', text, re.S).group(1)), text
            # All measured outcomes from feed enrollments: said so, with the feed days, and never "read again" of the live cohort.
            lede, text = built([feed_only])
            self.assertIn('Lookalikes and ticker shares', lede)
            self.assertIn('48-hour outcomes measured so far: 1 of 3 mints, all enrolled from the daily feed (1 from the 7 Dec feed), '
                          'none yet from a live sighting.', text)
            self.assertNotIn('read again 48 hours later', text)
            # The flow keeps its sightings (4); the outcome fraction is of mints (3), each mint's one outcome counted once.
            self.assertIn('2 live sightings and 2 feed rows', text)
            self.assertIn('48-hour outcomes measured for 1 of 3 mints by the report cut', text)
            self.assertNotIn('of 4 48-hour outcomes', text)
            lede, text = built([both, feed_only])
            self.assertIn('48-hour outcomes measured so far: 2 of 3 mints: 1 seen live, 2 enrolled from the daily feed '
                          '(1 from the 7 Dec feed, 1 from the 8 Dec feed).', text)
            self.assertIn('48-hour outcomes measured for 2 of 3 mints by the report cut', text)
            _, text = built([live_only])
            self.assertIn('48-hour outcomes measured so far: 1 of 3 mints, all seen live, none yet from a daily-feed enrollment.', text)
            _, text = built([])
            self.assertIn('No 48-hour outcome is measured yet for any of the 3 mints.', text)
        # The browser's rows carry a mint number, the same for both sightings of Both, so its filtered views count mints too.
        rows = cohort_data(cohort_report(sightings, [both]))['s']
        self.assertEqual([row[5] for row in rows], [0, 1, 2, 0])
        self.assertEqual([row[4] for row in rows], [1, 0, 0, 1])

    def test_cohort_deadlines_count_from_the_earliest_known_launch(self):
        # As shipped for BtZP…hi5: the live sighting dated it by a 20:03:05 pool, the feed by its 19:43:21 launch.
        row = {'mint': 'BtZP' + 'x' * 40, 'source': 'live', 'sighted_at': '2026-12-07T20:05:00Z', 'launch_time': '2026-12-07T20:03:05Z',
               'earliest_launch': '2026-12-07T19:43:21Z', 'anchor': 'QRL', 'tier': 'lookalike', 'lists_coin_links': None, 'live': {}}
        report = cohort_report([row], as_of='2026-12-09T12:00:00Z')
        self.assertEqual(cohort_data(report)['due'], [2 * 1440 + 19 * 60 + 43])  # 9 Dec 19:43, in minutes from the window start
        snapshot = demo_snapshot(); snapshot.pop('demo', None)
        with tempfile.TemporaryDirectory(dir='/tmp/ptB') as directory:
            root = Path(directory); (root / 'report.json').write_text(json.dumps(report))
            render(snapshot, root / 'site', cohort=root / 'report.json', registry_dir=None)
            self.assertIn('fall due from 9 Dec 2026, 19:43 UTC', (root / 'site/cohort.html').read_text())
        # A report from before earliest_launch existed still falls back to the sightings' own launch times.
        del row['earliest_launch']
        self.assertEqual(cohort_data(cohort_report([row], as_of='2026-12-09T12:00:00Z'))['due'], [2 * 1440 + 20 * 60 + 3])

    def test_name_pages_advertise_only_card_pngs_this_build_wrote(self):
        snapshot = demo_snapshot()
        with tempfile.TemporaryDirectory(dir='/tmp/ptB') as directory:
            site = Path(directory)
            # Without a rasteriser no preview image is advertised, and an earlier build's PNG (older numbers) is not kept.
            (site / 'cards').mkdir(parents=True); (site / 'cards/muse.png').write_bytes(fake_png(1200, 630))
            render(snapshot, site)
            name = (site / 'names/muse.html').read_text()
            self.assertNotIn('og:image', name); self.assertNotIn('twitter:image', name)
            self.assertIn('<meta name="twitter:card" content="summary">', name)
            self.assertEqual(list(site.glob('cards/*.png')), [])
            self.assertEqual(cards.missing(site, SITE_URL), [])
            # With one, every name page names its own 1200x630 card PNG, and each is in the build.
            render(snapshot, site, raster=fake_raster)
            slugs = sorted(path.stem for path in site.glob('cards/*.svg'))
            self.assertEqual(sorted(path.stem for path in site.glob('cards/*.png')), slugs)
            self.assertIn('home', slugs)
            for page_name in ('index.html', 'check.html'):
                text = (site / page_name).read_text()
                self.assertIn(f'<meta property="og:image" content="{SITE_URL}/cards/home.png">', text)
                self.assertIn(f'<meta name="twitter:image" content="{SITE_URL}/cards/home.png">', text)
            name_slugs = [s for s in slugs if s != 'home']
            for name in name_slugs:
                text = (site / f'names/{name}.html').read_text()
                self.assertIn(f'<meta property="og:image" content="{SITE_URL}/cards/{name}.png">', text)
                self.assertIn(f'<meta name="twitter:image" content="{SITE_URL}/cards/{name}.png">', text)
            self.assertEqual(cards.missing(site, SITE_URL), [])
            # A card the rasteriser could not draw is not advertised; a PNG removed after the build is caught.
            render(snapshot, site, raster=lambda jobs: fake_raster([job for job in jobs if job[0].stem != 'muse']))
            self.assertNotIn('og:image', (site / 'names/muse.html').read_text())
            self.assertEqual(cards.missing(site, SITE_URL), [])
            other = next(name for name in name_slugs if name != 'muse')
            (site / f'cards/{other}.png').unlink()
            self.assertEqual(cards.missing(site, SITE_URL), [(f'names/{other}.html', f'cards/{other}.png')])
            (site / f'cards/{other}.png').write_bytes(fake_png(1200, 600))  # the wrong size is not the advertised card
            self.assertEqual(cards.missing(site, SITE_URL), [(f'names/{other}.html', f'cards/{other}.png')])

    @unittest.skipUnless(cards.browser(), 'no headless Chromium to rasterise with')
    def test_built_in_rasteriser_draws_every_name_card_at_1200x630(self):
        with tempfile.TemporaryDirectory(dir='/tmp/ptB') as directory:
            site = Path(directory)
            render(demo_snapshot(), site, raster=cards.rasteriser())
            svgs = sorted(site.glob('cards/*.svg'))
            self.assertTrue(svgs)
            self.assertEqual([cards.png_size(svg.with_suffix('.png')) for svg in svgs], [cards.CARD_SIZE] * len(svgs))
            self.assertIn(f'content="{SITE_URL}/cards/muse.png"', (site / 'names/muse.html').read_text())
            self.assertEqual(cards.missing(site, SITE_URL), [])

    def test_editorial_home_leads_with_one_finding_and_one_action_then_three_evidence_windows(self):
        stories = json.loads((Path(__file__).resolve().parents[1] / 'data/derived/stories.json').read_text())
        snapshot = demo_snapshot()
        snapshot['anchors'][0]['candidates'][0].update(tier='lookalike', coin_link_match=['website'])  # the first window's example
        memos = [{'date': '2026-12-05', 'sha256': 'a' * 64, 'previous': None, 'signature': 'S1', 'linked': True, 'root': False},
                 {'date': '2026-12-06', 'sha256': 'b' * 64, 'previous': 'a' * 64, 'signature': 'S2', 'linked': True, 'root': False}]
        header, body = home(snapshot, stories=stories, feed={'snapshot_date': '2026-12-06', 'root': '77fb2035' + '0' * 56, 'memos': memos})
        self.assertEqual(header.count('<h1'), 1)
        # One primary action to the checker and one quiet secondary link; no input on the hero.
        self.assertEqual(header.count('class="btn"'), 1)
        self.assertIn('<a class="btn" href="check.html"><span class="btn-text">Check a Solana token</span>', header)
        self.assertNotIn('<input', header)
        self.assertIn('See the evidence', header)  # no cohort page in this build, so no link to it
        self.assertIn('View live cohort', home(snapshot, stories=stories, pages={'cohort.html'})[0])
        # Owner rule #8: no feed date or receipt hash on the hero.
        self.assertNotIn('77fb2035', header); self.assertNotIn('6 Dec 2026', header)
        # One real lookalike in the first window opens /check and reads it live at once.
        mint = snapshot['anchors'][0]['candidates'][0]['mint']
        self.assertIn(f'href="check.html?mint={mint}">Check it live</a>', body)
        self.assertEqual(body.count('<article class="story reveal"'), 3)
        for label in ('Official-link hijacking', 'Live cohort &amp; creator trail', 'Daily feeds chained on Solana'):
            self.assertIn(f'<h3>{label}</h3>', body)
        # Before the browser re-checks, only the memo links are claimed; the memos commit full feeds, not receipt roots.
        self.assertIn('<span data-status>Memo links intact · 2 daily memos</span>', body)
        self.assertNotIn('Chain intact', body)
        self.assertIn('Each memo carries the full feed’s SHA-256 and names the day before; each row hashes into that feed’s receipt.', body)
        # The caption says what the browser checks (one row's shard and the receipt against the printed memo) and leaves
        # the on-chain confirmation to the memo link.
        self.assertIn('Each day’s full feed is hashed into a Solana Memo that names the day before. Your browser re-hashes one row’s '
                      'receipt shard and matches the feed hash to the memo printed here; the memo link confirms it on Solana. '
                      'Change one row and the proof breaks.', body)
        memos[1]['root'] = True
        rooted = home(snapshot, stories=stories, feed={'snapshot_date': '2026-12-06', 'memos': memos})[1]
        self.assertIn('from 6 Dec 2026 it also carries the day’s receipt root.', rooted)
        receipt_only = home(snapshot, stories=stories, feed={'snapshot_date': '2026-12-06'})[1]
        self.assertIn('<h3>Feed receipt, checked in your browser</h3>', receipt_only)
        self.assertNotIn('chained on Solana</h3>', receipt_only)
        self.assertIn('Three proofs you can rerun', body)
        self.assertIn(f"{stories['official_links']['list_the_coins_own_links']:,}", body)
        self.assertIn('<details class="more"><summary>Evidence breakdown</summary>', body)  # the breakdown is one tap away
        self.assertIn('data-tamper', body)  # the reader can change one row and watch the proof break
        self.assertIn('Case files', body)
        warren = stories['warren']
        self.assertGreaterEqual(body.count('href="https://solscan.io/tx/'), len(warren['flow']['sell']))  # every sell links to its transaction
        for banned in ('launch-dot', 'class="strip', 'scam', 'rug', 'fraud', 'honeypot', 'dump'):
            self.assertNotIn(banned, (header + body).lower())
        # Without the day's stories (a demo or another snapshot), nothing claims three proofs or case files.
        header, body = home(snapshot)
        self.assertLess(body.count('<article class="story reveal"'), 3)
        self.assertNotIn('Three proofs', body)
        self.assertNotIn('Case files', body)
        with tempfile.TemporaryDirectory(dir='/tmp/ptB') as directory:
            out = Path(directory); render(snapshot, out)
            index = (out / 'index.html').read_text()
            # The home page re-checks the memo chain in the browser; the live lookup runs on /check only.
            for script in ('assets/receipt.js', 'assets/site.js'):
                self.assertIn(f'src="{script}"', index)
            self.assertNotIn('assets/lookup.js', index)
            self.assertNotIn('assets/lookup.js', (out / 'creators.html').read_text())
            check = (out / 'check.html').read_text()
            self.assertIn('assets/lookup.js', check)
            # An invalid custom RPC URL is said beside the field; a blank one uses the default.
            self.assertIn('<p class="meta" id="rpc-status" role="status" aria-live="polite"></p>', check)
            self.assertIn('a blank field uses the default', check)
            self.assertIn('Wallets that launched copies of at least two names, across both tiers.', (out / 'creators.html').read_text())
            # The checker: one bar, three examples, one verdict card with its evidence folded.
            self.assertEqual(check.count('<article class="verdict"'), 1)
            self.assertIn('<details class="evidence" id="evidence"><summary>Technical evidence</summary>', check)

    def test_narrow_layouts_never_widen_past_the_screen_and_menu_replaces_the_button(self):
        wide = CSS.split('@media(max-width:1100px){', 1)[1].split('\n', 1)[0]
        for rule in ('.stories{grid-template-columns:minmax(0,1fr)', '.case{grid-template-columns:minmax(0,1fr)',
                     '.split{grid-template-columns:minmax(0,1fr)'):
            self.assertIn(rule, wide)
        mobile = CSS.split('@media(max-width:700px){', 1)[1].split('\n}', 1)[0]
        for rule in ('.nav .btn{display:none}', '.nav-menu{display:flex}', '.nav[data-open] .nav-links{display:flex'):
            self.assertIn(rule, mobile)
        self.assertIn('overflow-x:clip', CSS)
        # Scrolled pages get a solid scrim under the fixed nav, so text never shows through it.
        self.assertIn('.nav[data-scrolled]::before{background:var(--bg);', CSS)

    def test_home_weight_at_120_names_and_obsolete_outputs_removed(self):
        snapshot = demo_snapshot()
        template = snapshot['anchors'][0]
        snapshot['anchors'] = []
        # 12,000 copies: twice the current copies/name ratio, with full-length mints.
        for index in range(120):
            anchor = copy.deepcopy(template)
            anchor['symbol'] = f'NAME{index}'
            anchor['candidates'] = [dict(template['candidates'][0], mint=f'{index:04d}{n:040d}') for n in range(100)]
            snapshot['anchors'].append(anchor)
        content = page('Names', ranking(snapshot), snapshot)
        self.assertLess(len(content.encode('utf-8')), 250_000)
        self.assertNotIn('assets/copies.js', content)
        self.assertEqual(content.count('<dialog'), 1)
        self.assertNotIn('0000000000000000000000000000000000000000', content)
        with tempfile.TemporaryDirectory(dir='/tmp/ptB') as directory:
            out = Path(directory); (out / 'assets').mkdir()
            for folder, filename in (('names', 'stale.html'), ('cards', 'stale.svg'), ('badges', 'stale.svg')):
                (out / folder).mkdir(); (out / folder / filename).write_text('obsolete')
            for filename in ('rank-stuck.html', 'rank-creators.html', 'assets/copies.js'):
                (out / filename).write_text('obsolete')
            render(demo_snapshot(), out)
            for filename in ('rank-stuck.html', 'rank-creators.html', 'assets/copies.js'):
                self.assertFalse((out / filename).exists())
            self.assertFalse((out / 'names/stale.html').exists())
            self.assertFalse((out / 'cards/stale.svg').exists())
            self.assertFalse((out / 'badges/stale.svg').exists())
            self.assertIn('data-sort="1"', (out / 'index.html').read_text())
            self.assertNotIn('data:font', (out / 'badges/muse.svg').read_text())
            self.assertNotIn('@font-face', (out / 'badges/muse.svg').read_text())
            self.assertIn("'Space Grotesk',system-ui,sans-serif", (out / 'badges/muse.svg').read_text())
            self.assertIn('data:font/ttf;base64,', (out / 'cards/muse.svg').read_text())

    def test_bridge_or_wrapped_exclusion_is_documented_and_not_indexed(self):
        snapshot = demo_snapshot()
        row = copy.deepcopy(snapshot['anchors'][0]['candidates'][0])
        row.update(mint='BridgeMint', name='NEAR (Allbridge from Near)', classification='official',
                   official_reason='bridge or wrapped name')
        snapshot['anchors'][0]['candidates'].append(row)
        self.assertNotIn('BridgeMint', [row['mint'] for row in derived_index(snapshot)])
        with tempfile.TemporaryDirectory(dir='/tmp/ptB') as directory:
            out = Path(directory); render(snapshot, out)
            self.assertIn('bridge or wrapped name', (out / 'method.html').read_text())
            self.assertNotIn('BridgeMint', (out / 'names/muse.html').read_text())


    def test_keyless_holdings_function_is_copied_and_wallet_method_documented(self):
        with tempfile.TemporaryDirectory(dir='/tmp/ptB') as directory:
            out = Path(directory); render(demo_snapshot(), out)
            source = Path(__file__).resolve().parents[1] / 'census/static/api/holdings.js'
            self.assertEqual((out / 'api/holdings.js').read_bytes(), source.read_bytes())
            self.assertFalse((out / 'assets/api/holdings.js').exists())
            check = (out / 'check.html').read_text()
            self.assertIn('Current non-zero balances only; sold or closed positions are not seen; public key only.', check)
            self.assertNotIn('Check open accounts', check)
            method = (out / 'method.html').read_text()
            self.assertIn('How Solana is used', method)
            self.assertIn('keyless same-origin function', method)
            self.assertNotIn('derive associated accounts', method)

    def test_trades_unavailable_partial_buyers_stay_unknown_like_derived(self):
        snapshot = demo_snapshot()
        row = snapshot['anchors'][0]['candidates'][0]
        row['metrics'].update(coverage='trades_unavailable', window_complete=False,
                              buyers=5, buys=5, sells=0, stuck_buyer_usd=None, no_sells_seen_48h=None)
        with tempfile.TemporaryDirectory(dir='/tmp/ptB') as directory:
            out = Path(directory)
            render(snapshot, out)
            name_html = (out / 'names/muse.html').read_text()
            creators_html = (out / 'creators.html').read_text()
            self.assertNotIn('<td>5</td>', name_html)
            self.assertNotIn('<td>5</td>', creators_html)

    def test_unsearched_anchor_renders_unknown_not_zero_across_outputs(self):
        from census.common import parse_time
        from census.metrics import anchor_metrics

        snapshot = demo_snapshot()
        snapshot['anchors'][0]['summary']['tiers']['lookalike'].update(copies=1, copies_7d=1, measured_copies=1, measured_copies_7d=1)
        unsearched_anchor = {'id': 'new', 'symbol': 'NEW', 'name': 'New Coin', 'coin_ids': [], 'official_mints': [],
                             'sources': ['trending searches'], 'candidates': [], 'search_status': 'not_started',
                             'search_pages': 0, 'summary': anchor_metrics([], parse_time(snapshot['as_of'])),
                             'trend': {'t0': None, 'trend_status': 'not_trending'}}
        snapshot['anchors'].append(unsearched_anchor)
        with tempfile.TemporaryDirectory(dir='/tmp/ptB') as directory:
            out = Path(directory)
            render(snapshot, out)
            home = (out / 'index.html').read_text()
            self.assertIn('<div class="pri">1</div>', home)
            new_row = re.search(r'<tr data-drawer="name-detail" data-anchor="NEW".*?</tr>', home).group(0)
            self.assertNotIn('<td>0</td>', new_row)
            self.assertNotIn('0 / 0', new_row)
            name_html = (out / 'names/new.html').read_text()
            self.assertIn('<div class="pri"><span class="muted">–</span></div>', name_html)
            self.assertIn('– lookalikes measured, first 48 h', name_html)
            self.assertNotIn('<span class="sec">0</span>', name_html)
            card = (out / 'cards/new.svg').read_text()
            self.assertIn('– lookalikes', card)
            self.assertIn('– lookalikes measured · first 48 h after launch', card)
            badge_svg = (out / 'badges/new.svg').read_text()
            self.assertIn('NEW · – lookalikes · – ticker shares', badge_svg)


class MethodAuditTests(unittest.TestCase):
    def test_precision_per_tier_and_quiet_caption(self):
        from census.demo import demo_snapshot
        from census.render import method_page, table
        snapshot = demo_snapshot()
        snapshot['validation'] = {'labelled': 3, 'precision': .5, 'recall': 1.0, 'tp': 1, 'fp': 1, 'fn': 0, 'tn': 1,
                                  'unsure': 0, 'unobserved': 0, 'derivative': 2}
        snapshot['validation_tiers'] = {'lookalike': {'tp': 9, 'fp': 1, 'precision': .9},
                                        'ticker_share': {'tp': 0, 'fp': 0, 'precision': None}}
        page = method_page(snapshot)
        self.assertIn('Precision per tier', page)
        self.assertIn('9 of 10', page)
        self.assertNotIn('Ticker share</td>', page)
        self.assertIn('2 labelled pairs refer to the coin under another ticker', page)
        self.assertNotIn('not measured yet', table(['A'], [['1']], 'Caption'))
        self.assertIn('not measured yet', table(['A'], [['–']], 'Caption'))


class CreatorRoleTests(unittest.TestCase):
    def test_wallet_in_both_roles_shows_both(self):
        from census.render import role
        pairs = [({}, {'mint': 'A', 'metrics': {'creator': 'W'}, 'launched_via': None}),
                 ({}, {'mint': 'B', 'metrics': {'creator': 'X'}, 'launched_via': 'W'}),
                 ({}, {'mint': 'C', 'metrics': {'creator': 'Y'}, 'launched_via': 'V'})]
        self.assertEqual(role('W', pairs), 'creator and launch service')
        self.assertEqual(role('V', pairs), 'launch service')
        self.assertEqual(role('X', pairs), 'creator')

    def test_input_placeholders_meet_text_contrast_on_white(self):
        # The mint and wallet prompts are placeholders on white with hidden labels: WCAG 2.2 asks 4.5:1 for that text.
        css = (Path(__file__).resolve().parents[1] / 'census/static/style.css').read_text()
        tokens = dict(re.findall(r'--([\w-]+):(#[0-9a-f]{6})', re.search(r':root\{([^}]*)\}', css).group(1)))

        def luminance(hex_):
            channels = [int(hex_[i:i + 2], 16) / 255 for i in (1, 3, 5)]
            r, g, b = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
            return 0.2126 * r + 0.7152 * g + 0.0722 * b

        rules = re.findall(r'([^{}]*::placeholder)\{color:var\(--([\w-]+)\)', css)
        self.assertGreaterEqual(len(rules), 2)  # every input, and the console's mint and wallet fields
        for selector, token in rules:
            ratio = 1.05 / (luminance(tokens[token]) + 0.05)
            self.assertGreaterEqual(ratio, 4.5, f'{selector.strip()} uses --{token} {tokens[token]}: {ratio:.2f}:1')
