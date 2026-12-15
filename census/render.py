"""Render derived snapshot fields into a local, buildless census site."""

import argparse
import base64
import csv
import html
import json
import shutil
import sys
from collections import Counter, defaultdict
from datetime import timedelta
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote

from . import editorial, tracking, unread_sample
from .cards import CARD_SIZE, missing, png_size, rasteriser
from .classify import SKIP_SYMBOLS, check_index, load_official, normalize
from .common import parse_time
from .derived import UNOBSERVED
from .labels import evaluate, read_pairs

STATIC = Path(__file__).with_name('static')
CSS = (STATIC / 'style.css').read_text(encoding='utf-8')
TIERS = {'lookalike': 'Lookalike', 'ticker_share': 'Ticker share'}
CG_URL = 'https://www.coingecko.com/en/api'
GT_URL = 'https://www.geckoterminal.com'


def esc(value):
    return html.escape(str(value), quote=True)


DASH = '–'
MONTHS = ('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec')


def format_time(value, style='table'):
    """The display format for UTC timestamps, dates and derived index launch times."""
    stamp = parse_time(value)
    if stamp is None and isinstance(value, str) and len(value) == 10:
        stamp = parse_time(value + 'T00:00:00Z')
    if stamp is None:
        return DASH
    if style == 'header':
        return f'{stamp.day} {MONTHS[stamp.month - 1]} {stamp.year}, {stamp:%H:%M} UTC'
    return stamp.strftime('%Y-%m-%d' if style == 'date' else '%Y-%m-%d %H:%M')


def text(value):
    return DASH if value in (None, '', 'unknown', 'unavailable', 'not_fetched') else esc(value)


def quiet(value):
    return '<span class="muted">–</span>' if value == DASH else value


def usd(value):
    return DASH if value is None else '${:,.2f}'.format(value)


def whole_usd(value):
    return DASH if value is None else '${:,.0f}'.format(value)


def money_cell(value):
    return quiet(DASH) if value is None else '<span class="num">' + esc(usd(value)) + '</span>'


def number(value):
    return DASH if value is None else '{:,}'.format(value)


def percent(value):
    return DASH if value is None else '{:.1%}'.format(value)


def slug(anchor):
    return normalize(anchor['symbol']) or 'unnamed'


def short(value):
    return value[:6] + '…' + value[-4:] if value and len(value) > 14 else value or DASH


def external(url, text, code=False):
    return f'<a href="{esc(url)}" rel="noopener noreferrer"' + (' class="code"' if code else '') + f'>{esc(text)}</a>'


def explorer(kind, address, text=None):
    if not address or address == 'unknown':
        return DASH
    return external('https://solscan.io/' + kind + '/' + quote(address, safe=''), text or address,
                    kind in ('token', 'account'))


def creator_of(row):
    return row.get('metrics', {}).get('creator') or 'unknown'


def creator_link(wallet, prefix=''):
    if not wallet or wallet == 'unknown':
        return DASH
    return f'<a class="code" href="{prefix}creators.html#{quote(wallet, safe="")}">{esc(short(wallet))}</a>'


def copies(anchor):
    return [row for row in anchor.get('candidates', []) if row.get('classification') == 'copy']


def all_copies(snapshot):
    return [(anchor, row) for anchor in snapshot.get('anchors', []) for row in copies(anchor)]


UNSEARCHED = {'not_started', 'daily_cap', 'search_unavailable'}


def unsearched(anchor):
    return anchor.get('search_status') in UNSEARCHED and not anchor.get('search_pages')


def buyers_known(observed):
    return (bool(observed.get('window_complete'))
            or (observed.get('coverage', '') not in UNOBSERVED
                and observed.get('buys', 0) + observed.get('sells', 0) > 0))


def tier_summary(anchor, tier='lookalike'):
    return {} if unsearched(anchor) else anchor.get('summary', {}).get('tiers', {}).get(tier, {})


def total(anchors, key, tier='lookalike'):
    searched = [anchor for anchor in anchors if not unsearched(anchor)]
    if anchors and not searched:
        return None
    values = [tier_summary(anchor, tier).get(key) for anchor in searched]
    return sum(values) if all(value is not None for value in values) else None


def measured_usd(anchors, tier='lookalike'):
    values = [tier_summary(anchor, tier).get('stuck_buyer_usd') for anchor in anchors]
    return sum(value for value in values if value is not None) if any(value is not None for value in values) else None


def table(headers, rows, caption, ident='', page_size=None):
    result, dashes = [], False
    for row in rows:
        attrs, cells = row if isinstance(row, tuple) else ('', row)
        dashes = dashes or any(cell == DASH for cell in cells)
        result.append('<tr' + attrs + '>' + ''.join('<td>' + quiet(cell) + '</td>' for cell in cells) + '</tr>')
    note = ' · – not measured yet' if dashes else ''
    paged = f' data-page-size="{int(page_size)}"' if page_size and len(result) > page_size else ''
    return '<div class="table-scroll"' + (f' id="{esc(ident)}"' if ident else '') + paged + '><table><caption>' + esc(caption) + note + '</caption><thead><tr>' + ''.join(
        '<th scope="col">' + esc(title) + '</th>' for title in headers) + '</tr></thead><tbody>' + (
        ''.join(result) or f'<tr><td colspan="{len(headers)}">No observations available.</td></tr>') + '</tbody></table></div>'


def attribution(prefix=''):
    return (f'<div class="attribution"><a class="logo" href="{CG_URL}"><img src="{prefix}assets/logos/CG-Lockup.svg" alt="CoinGecko"></a>'
            '<span>Data provided by CoinGecko</span></div>'
            f'<div class="attribution"><a class="logo" href="{GT_URL}"><img src="{prefix}assets/logos/GT-Lockup-1.svg" alt="GeckoTerminal"></a>'
            '<span>On-chain data provided by GeckoTerminal</span></div>')


SITE_URL = 'https://copycat.cryptobebra.xyz'  # the project's production address once published
DESCRIPTION = 'Observed lookalike tokens on Solana, creator counts and first-48-hour buyer exposure.'


def page_title(title):
    return 'Copycat Census' if title == 'Copycat Census' else f'{title} · Copycat Census'


def preview_tags(title, path, image=None):
    """Link-preview tags with absolute URLs; a name page shows its own 1200x630 card."""
    tags = (f'<meta property="og:type" content="website"><meta property="og:title" content="{esc(page_title(title))}">'
            f'<meta property="og:description" content="{DESCRIPTION}"><meta property="og:url" content="{SITE_URL}/{esc(path)}">')
    if not image:
        return tags + '<meta name="twitter:card" content="summary">'
    return tags + (f'<meta property="og:image" content="{SITE_URL}/{esc(image)}"><meta property="og:image:width" content="1200">'
                   f'<meta property="og:image:height" content="630"><meta name="twitter:card" content="summary_large_image">'
                   f'<meta name="twitter:image" content="{SITE_URL}/{esc(image)}">')


# The footer's signature: an ASCII eye in a lens on a coin, turned in 3D by visuals.js (shown only once it draws).
SEAL = ('<div class="seal-row"><button class="seal" type="button" data-seal hidden aria-label="Census seal, an eye in a lens on a coin. Press to scatter it.">'
        '<pre aria-hidden="true"></pre><span class="seal-cap">Eye · lens · coin<span>press to scatter</span></span></button></div>')


def page(title, body, snapshot, prefix='', script=None, path='', image=None, header=None, lede='', current='', lookup=False,
         visuals=False, pages=(), receipt=False):
    notices = '<div class="wrap"><div class="notice">Synthetic demo · invented observations</div></div>' if snapshot.get('demo') else ''
    # Limits are said once, in the footer, never above the numbers; the full warning sentences are its tooltip.
    limits = f' title="{esc(" ".join(snapshot["warnings"]))}"' if snapshot.get('warnings') else ''
    scripts = f'<script src="{prefix}assets/site.js" defer></script>'
    if visuals:
        # Canvas visuals (check lens, cohort flow); other pages fetch it from site.js only for the footer seal.
        scripts += f'<script src="{prefix}assets/visuals.js" defer></script>'
    if receipt and not (lookup or script):
        # The home page's memo-chain window re-checks the day's receipt in the browser (no live lookup there).
        scripts += f'<script src="{prefix}assets/receipt.js" defer></script>'
    if lookup or script:
        # The live mint lookup: GeckoTerminal token info classified in the browser, the feed row proved by its receipt.
        scripts += ''.join(f'<script src="{prefix}assets/{name}" defer></script>' for name in ('mintcheck.js', 'receipt.js', 'lookup.js'))
    if script:
        scripts += f'<script src="{prefix}assets/solana.js" defer></script><script src="{prefix}assets/{script}" defer></script>'
    top = header if header is not None else editorial.band(prefix, title, lede, current, pages)
    as_of = f'<time class="meta" datetime="{esc(snapshot.get("as_of", ""))}">Snapshot as of {esc(format_time(snapshot.get("as_of"), "header"))}</time>'
    return f'''<!doctype html>
<html lang="en" data-prefix="{prefix}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="description" content="{DESCRIPTION}">{preview_tags(title, path, image)}
<title>{esc(page_title(title))}</title><link rel="icon" type="image/svg+xml" href="{prefix}assets/favicon.svg"><link rel="stylesheet" href="{prefix}assets/style.css">{scripts}</head>
<body>{top}<main class="page">{notices}<div class="wrap">{body}</div></main><footer><div class="wrap">{SEAL}<div class="footer-data">{attribution(prefix)}</div><span class="footer-note">{as_of}<a class="meta" href="{prefix}method.html"{limits}>Observed candidates · method &amp; limits</a><a class="meta" href="https://github.com/kartsan03/copycat-census" rel="noopener noreferrer">Source on GitHub</a><a class="meta" href="https://youtu.be/KYPdUagkI2M" rel="noopener noreferrer">Watch the 81-second film</a></span><p class="art-credit">{editorial.ART_CREDIT}</p></div></footer></body></html>'''


def metric(value, label, href, source=''):
    title = f' title="{esc(source)}"' if source else ''
    return f'<a class="metric" href="{href}"{title}><span class="sec">{quiet(esc(value))}</span><span class="meta">{esc(label)}</span></a>'


def other_chain(anchors):
    """Names CoinGecko lists with no Solana address (every coin id found in /coins/list), as in claim H1."""
    return [anchor for anchor in anchors if anchor.get('coin_ids') and 'official_mints' in anchor
            and not anchor.get('unlisted_coin_ids') and not anchor['official_mints']]


def coin_links_listed(anchors):
    rows = [row for anchor in anchors for row in copies(anchor) if row.get('tier') == 'lookalike']
    known = [row for row in rows if row.get('coin_link_match') is not None]
    return sum(bool(row['coin_link_match']) for row in known), len(known)


LINK_KINDS = {'website': 'website', 'x': 'X account', 'telegram': 'Telegram'}


def kpi(anchors, snapshot, name=None, prefix='', outcome=None, link_list=False, lead=True):
    count = total(anchors, 'copies')
    measured = total(anchors, 'measured_copies')
    unknown_scope = bool(anchors) and all(unsearched(anchor) for anchor in anchors)
    scope = f'lookalikes of {len(anchors)} names' if name is None else f'lookalikes of ${name}'
    listed, read = coin_links_listed(anchors)
    links = (metric(number(listed), f'lookalikes list the coin’s own links · of {number(read)} read',
                    prefix + 'method.html#coin-links', 'CoinGecko /onchain/networks/solana/tokens/{mint}/info and /coins/{id}') if read else '')
    usd_metric = metric(whole_usd(measured_usd(anchors)), f'bought, no sale in trade rows · {number(measured)} of {number(count)} lookalikes measured, first 48 h',
                        prefix + 'method.html#windows', 'CoinGecko /onchain/networks/solana/tokens/{mint}/trades/range')
    if name is None and outcome and outcome.get('quiet_usd') is not None and outcome.get('usd_kept'):
        # Claim H10 from the derived summary: the same value as CLAIMS.md and the h10 image.
        usd_metric = metric(whole_usd(outcome['quiet_usd']),
                            f"of {whole_usd(outcome['usd_kept'])} bought, no sale in trade rows · lookalikes with no trade in 24 h",
                            prefix + 'method.html#windows',
                            'CoinGecko /onchain/networks/solana/tokens/{mint}/trades/range · /tokens/multi')
    flagship = other_chain(anchors) if name is None and lead else []  # lead=False: plain totals (the hero already leads)
    # As in claim H1, a coin counts once it has a lookalike; a name with none found is not "copied".
    copied = len([anchor for anchor in flagship if tier_summary(anchor, 'lookalike').get('copies')])
    if flagship and total(flagship, 'copies') and listed:
        # The home page leads with copies that list the real coin's own links (claim H9), then the coins with no Solana
        # token (claim H1); the list behind the first number is a download.
        fetch = (' · <a href="data/coin_links.csv" download>list · CSV</a> · <a href="data/coin_links.json" download>JSON</a>'
                 if link_list else '')
        return ('<section class="kpi" aria-label="Observed counts"><div><div class="pri">' + quiet(esc(number(listed)))
                + '</div><div class="scope">' + esc(f'Solana lookalikes list the real coin’s own website, X account or Telegram, of {number(read)} checked')
                + '</div><div class="meta definition">A lookalike has a coin’s name or ticker at an address CoinGecko does not list for that coin: a registry mismatch, not a verdict on who made it or why.'
                + '</div><div class="meta source">CoinGecko /onchain/networks/solana/tokens/{mint}/info · /coins/{id}' + fetch
                + '</div></div><div class="secondaries">'
                + metric(number(total(flagship, 'copies')), f'lookalikes of {copied} coins CoinGecko lists with no Solana token',
                         '#names', 'CoinGecko /coins/list · /onchain/search/pools')
                + metric(number(count), f'lookalikes of all {len(anchors)} names', '#names', 'CoinGecko /onchain/search/pools')
                + metric(DASH if unknown_scope else number(len(snapshot.get('repeat_creators', []))), 'repeat creators', prefix + 'creators.html',
                         'Solana RPC: pump.fun curve account or first fee payer')
                + usd_metric + '</div></section>')
    if flagship and total(flagship, 'copies'):
        # Before coin links are read, the home page leads with the one finding only CoinGecko's listing can show (claim H1).
        return ('<section class="kpi" aria-label="Observed counts"><div><div class="pri">' + quiet(esc(number(total(flagship, 'copies'))))
                + '</div><div class="scope">' + esc(f'Solana lookalikes of {copied} coins CoinGecko lists with no Solana token')
                + '</div><div class="meta definition">A lookalike has a coin’s name or ticker at an address CoinGecko does not list for that coin: a registry mismatch, not a verdict on who made it or why.'
                + '</div><div class="meta source">CoinGecko /coins/list · /onchain/search/pools</div></div><div class="secondaries">'
                + metric(number(count), f'lookalikes of all {len(anchors)} names', '#names', 'CoinGecko /onchain/search/pools')
                + metric(number(total(anchors, 'copies', 'ticker_share')), 'ticker-share copies', '#names') + links
                + metric(DASH if unknown_scope else number(len(snapshot.get('repeat_creators', []))), 'repeat creators', prefix + 'creators.html',
                         'Solana RPC: pump.fun curve account or first fee payer')
                + usd_metric + '</div></section>')
    repeats = [row for row in snapshot.get('repeat_creators', []) if name is None or name in row['anchors']]
    launchers = [row for row in snapshot.get('high_volume_launchers', []) if name is None or name in row['anchors']]
    return '<section class="kpi" aria-label="Observed counts"><div><div class="pri">' + quiet(esc(number(count))) + '</div><div class="scope">' + esc(scope) + '</div></div><div class="secondaries">' + (
        metric(number(total(anchors, 'copies', 'ticker_share')), 'ticker-share copies', '#copies' if name else '#names') +
        metric(DASH if unknown_scope else number(len(repeats)), 'repeat creators', prefix + 'creators.html') +
        metric(DASH if unknown_scope or 'high_volume_launchers' not in snapshot else number(len(launchers)), 'high-volume launchers', prefix + 'creators.html#launchers') +
        links + usd_metric) + '</div></section>'


def launch_days(anchor, snapshot, days=28):
    """Lookalike launches per day over the 28 days before the snapshot, repeat creators' launches stacked on top."""
    end = parse_time(snapshot.get('as_of'))
    if not end:
        return '<p class="meta">Launch dates not measured yet.</p>'
    start = end.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days - 1)  # UTC days, snapshot day last
    repeat = {row['creator'] for row in snapshot.get('repeat_creators', [])}
    bins = [[0, 0] for _ in range(days)]
    missing = earlier = 0
    for row in (row for row in copies(anchor) if row.get('tier') != 'ticker_share'):
        launched = parse_time(row.get('launch_time'))
        if not launched:
            missing += 1
        elif launched < start:
            earlier += 1
        elif launched <= end:
            bins[(launched - start).days][creator_of(row) in repeat] += 1
    peak = max([sum(item) for item in bins] + [1])
    width, base, height = 900, 150, 130
    step = width / days
    bars = []
    for index, (other, repeated) in enumerate(bins):
        day = format_time(start + timedelta(days=index), 'date')
        for value, below, cls in ((other, 0, ''), (repeated, other, 'repeat')):
            if value:
                h = max(1.5, value / peak * height)
                y = base - below / peak * height - h
                label = f'{value} lookalike launch{"es" if value != 1 else ""}{" by repeat creators" if cls else ""} · {day}'
                bars.append(f'<rect class="{cls} rise" x="{index * step + 3:.1f}" y="{y:.1f}" width="{step - 6:.1f}" height="{h:.1f}" '
                            f'style="--d:{index * 30}ms"><title>{esc(label)}</title></rect>')
    ticks = ''.join(f'<text x="{index * step + 3:.1f}" y="{base + 20}">{format_time(start + timedelta(days=index), "date")}</text>'
                    for index in range(0, days, 7))
    seen = sum(map(sum, bins))
    notes = [f'{seen} in {days} days', 'repeat creators stacked in gold']
    notes += [f'{earlier} earlier'] if earlier else []
    notes += [f'{missing} dates not measured'] if missing else []
    return (f'<figure class="panel weeks-panel" data-play><div class="section-head"><h2>Lookalike launches per day</h2>'
            f'<span class="meta">{" · ".join(notes)}</span></div>'
            f'<svg class="weeks" viewBox="0 0 {width} 178" role="img" aria-label="${esc(anchor["symbol"])} lookalike launches per day, {days} days">'
            f'<line class="axis-line" x1="0" x2="{width}" y1="{base}" y2="{base}"/>{"".join(bars)}{ticks}</svg></figure>')


def example_pair(anchors):
    """One copy to show from the home page: a lookalike that lists the coin's own links and whose creator the check
    page can read live (a pump.fun mint: its curve account keeps the creator), XLM first, then the most money put in."""
    linked = [(anchor, row) for anchor in anchors for row in copies(anchor)
              if row.get('coin_link_match') and row.get('tier') == 'lookalike']
    if not linked:
        return None
    return min(linked, key=lambda pair: (not pair[1]['mint'].endswith('pump'), pair[0]['symbol'] != 'XLM',
                                         -(pair[1].get('metrics', {}).get('stuck_buyer_usd') or 0), pair[1]['mint']))


def example_copy(anchors, prefix):
    """One copy to inspect from the home page: a lookalike that lists the coin's own links and whose creator the check
    page can read live (a pump.fun mint: its curve account keeps the creator), XLM first, then the most money put in;
    its name-page row opens its evidence."""
    pair = example_pair(anchors)
    if not pair:
        return ''
    anchor, row = pair
    return (f'<a class="inspect" href="{prefix}{slug(anchor)}.html#mint-{esc(row["mint"])}">Inspect one copy · '
            f'${esc(anchor["symbol"])} lookalike {esc(short(row["mint"]))}</a>')


def drawer(ident, title, body):
    return f'<dialog class="drawer" id="{esc(ident)}" aria-labelledby="{esc(ident)}-title"><button type="button" data-close-drawer>Close</button><h2 id="{esc(ident)}-title">{esc(title)}</h2>{body}</dialog>'


def ranking(snapshot, outcome=None, link_list=False, totals=''):
    anchors = sorted(snapshot.get('anchors', []), key=lambda a: (unsearched(a), -(tier_summary(a).get('copies') or 0), slug(a)))
    rows = []
    for anchor in anchors:
        summary = anchor.get('summary', {})
        look = tier_summary(anchor)
        trend = anchor.get('trend', {})
        before, after = trend.get('before_per_day'), trend.get('after_per_day')
        rates = DASH if before is None and after is None else ' / '.join(
            quiet(DASH) if value is None else f'{value:,.2f}' for value in (before, after))
        measured, count = look.get('measured_copies'), look.get('copies')
        rows.append((f' data-drawer="name-detail" data-anchor="{esc(anchor["symbol"])}" tabindex="0" aria-label="Inspect ${esc(anchor["symbol"])}"', [
            f'<a href="names/{slug(anchor)}.html" data-anchor="{esc(anchor["symbol"])}" data-name="{esc(anchor.get("name") or anchor["symbol"])}">${esc(anchor["symbol"])}</a>', number(count),
            number(tier_summary(anchor, 'ticker_share').get('copies')), number(None if unsearched(anchor) else summary.get('copies_7d')),
            rates, money_cell(look.get('stuck_buyer_usd')), number(measured) if measured else DASH]))
    search = '<section class="search"><label for="search">Search names or mints</label><input id="search" type="search" placeholder="Name or mint" autocomplete="off"><div id="search-results" class="result" aria-live="polite"></div><noscript>Search requires JavaScript. All names are listed below.</noscript></section>'
    names = table(['Name', 'Lookalikes', 'Ticker shares', 'Copies 7 d', 'Trend before / after per day', 'Measured USD · lookalikes', 'Lookalikes measured'], rows,
                  'All copy tiers in 7 d and trend · USD: buys with no sale in trade rows, first 48 h · open trend windows provisional', 'names')
    for column, title in enumerate(['Name', 'Lookalikes', 'Ticker shares', 'Copies 7 d', None, 'Measured USD · lookalikes']):
        if title:
            names = names.replace('<th scope="col">' + title + '</th>', f'<th scope="col" aria-sort="' + ('descending' if column == 1 else 'none') + f'"><button type="button" class="sort" data-sort="{column}">{title}</button></th>')
    downloads = (' · <a href="data/coin_links.csv" download>coin-link list · CSV</a> · <a href="data/coin_links.json" download>JSON</a>'
                 if link_list else '')
    head = (f'<div class="section-head" id="all-names"><div><h2>Every name, <em>every copy</em></h2><p>Lookalikes and ticker shares for all '
            f'{len(anchors)} names; select a row for its copies, or open the name.</p></div>'
            f'<p class="meta">{example_copy(anchors, "names/")}{downloads}</p></div>')
    return (head + f'<details class="fold" id="names-fold"><summary><span>Open the census table</span><span class="meta">{len(anchors)} names · '
            'sortable · searchable</span></summary>' + totals + search + names + '</details>'
            + drawer('name-detail', 'Name observations', '<div data-name-evidence></div>'))


def headline(anchors):
    """The hero's one finding: copies that list the coin's own links (claim H9), else coins with no Solana token (H1).
    -> (lead, accent, lede); the accent is set in the editorial serif."""
    listed, read = coin_links_listed(anchors)
    if listed:
        return (f'{number(listed)} Solana copycats carry', 'the real coin’s own links',
                f'Of {number(read)} lookalikes I read, {number(listed)} show the real coin’s website, X account or Telegram, '
                'at an address CoinGecko does not list for that coin.')
    flagship = other_chain(anchors)
    if flagship and total(flagship, 'copies'):
        copied = len([anchor for anchor in flagship if tier_summary(anchor, 'lookalike').get('copies')])
        return (f'{number(total(flagship, "copies"))} Solana copycats of {copied} coins', 'with no Solana token',
                'CoinGecko lists these coins on other chains only. Check any mint against the listing.')
    return (f'{number(total(anchors, "copies"))} copycats of {len(anchors)} names', 'on Solana',
            'Tokens with a coin’s name or ticker at an address CoinGecko does not list for that coin.')


def proof_of(pair):
    """The first window's one lookalike: the links it shares with the coin, read from its token info."""
    if not pair:
        return None
    anchor, row = pair
    info = row.get('token_info') or {}
    values = {'website': next((site.split('//', 1)[-1].split('/', 1)[0].removeprefix('www.') for site in info.get('websites') or []), None),
              'x': '@' + info['twitter_handle'] if info.get('twitter_handle') else None,
              'telegram': info.get('telegram_handle')}
    kinds = list(row.get('coin_link_match') or ())
    return {'symbol': anchor['symbol'], 'name': anchor.get('name') or anchor['symbol'], 'mint': row['mint'], 'links': kinds,
            'matched': [(kind, values.get(kind) or 'listed') for kind in kinds][:2], 'gt_score': info.get('gt_score'),
            'other_chain': bool(other_chain([anchor]))}


def trail(snapshot, report=None, stories=None):
    """The second window's rows: the live cohort, then the creators who come back. (label, value, share, note, page)"""
    rows = []
    if report:
        live, feed = report['live'], report['feed']
        as_of, start, end = parse_time(report['as_of']), parse_time(report['window']['from']), parse_time(report['window']['to'])
        elapsed = max(0, round((min(as_of, end) - start).total_seconds() / 60))
        share = live['minutes_covered'] / elapsed if elapsed else None
        rows += [('Seen live', number(live['copies_recorded']), None, 'Lookalikes and ticker shares read live, minutes after launch', 'cohort.html#flow'),
                 ('Feed rows agreed', f"{feed['live_agrees']} of {feed['enrolled']}", feed['live_agrees'] / feed['enrolled'] if feed['enrolled'] else None,
                  'Entries in a separate feed sample where the keyless live check gave the same verdict', 'cohort.html#feed'),
                 ('Minutes watched', percent(share), share, 'Share of launch minutes up to the report cut the live sampler saw', 'cohort.html#missing')]
    repeats = sorted(snapshot.get('repeat_creators', []), key=lambda row: (-row['names'], -row['copies'], row['creator']))
    if repeats:
        top = repeats[0]
        rows += [('Repeat creators', number(len(repeats)), None, 'Wallets that launched copies of two or more names', 'creators.html'),
                 (short(top['creator']), f"{top['copies']} copies, {top['names']} names", None,
                  'The creator with the most names, read from the pump.fun curve account', 'creators.html#' + quote(top['creator'], safe=''))]
    funded = ((stories or {}).get('creator_9xkt') or {}).get('funding', {}).get('creator_funded_window')
    if funded:
        rows.append((short(stories['creator_9xkt']['creator']), f"{funded['wallets']} funded in {funded['seconds']} s", None,
                     'Buyers whose first SOL came from the creator itself', '#creator'))
    return rows


def walkthrough_mint(anchors):
    # Pin the walkthrough mint only while the matching evidence is in this snapshot.
    return next((row['mint'] for a in anchors if a['symbol'] == 'QRL' for row in copies(a)
                if row['mint'] == 'C6YL8zED8Wf6vZyJ39sdpkPRerKQ56jBpwZdXrepump'
                and row.get('tier') == 'lookalike' and 'website' in (row.get('coin_link_match') or [])), None)


def follow_up(snapshot, derived):
    """The hero's full denominator: the unread-link audit (census.unread_sample), only for the snapshot it was drawn from.
    -> (lookalikes, unread, comparable, no_id, point, lower, upper) or None."""
    path = Path(derived or 'data/derived')
    if snapshot.get('demo') or snapshot.get('date') != unread_sample.DATE or not (path / unread_sample.SAMPLE.name).is_file():
        return None
    try:
        _, counts, observed, comparable, no_id = unread_sample.audit(path / unread_sample.SAMPLE.name)
    except (OSError, ValueError, KeyError):
        return None
    listed, read = coin_links_listed(snapshot.get('anchors', []))
    lookalikes = sum(1 for a in snapshot.get('anchors', []) for row in copies(a) if row.get('tier') == 'lookalike')
    return (lookalikes, lookalikes - read, comparable, no_id, *[(observed + c) / comparable for c in counts])


def home(snapshot, outcome=None, link_list=False, stories=None, feed=None, report=None, pages=(), split=None, graphic=None,
         audit=None):
    """-> (header, body) of the home page: one finding and one action over the painting, three evidence windows, case
    files, and the census table folded."""
    anchors = snapshot.get('anchors', [])
    lead, accent, lede = headline(anchors)
    if audit:
        lookalikes, unread, comparable, no_id, point, lower, upper = audit
        lede += (f' Of all {number(lookalikes)}, a 400-token audit of the {number(unread)} unread puts it at {point:.1%} '
                 f'({lower * 100:.1f}–{upper:.1%}) of the {number(comparable)} comparable; {number(no_id)} have no CoinGecko ID to compare.')
    if snapshot.get('status') == 'partial':
        day = format_time(snapshot['date'], 'date')
        lede += f' Partial snapshot ({day}).' + ('' if audit else ' Unchecked tokens remain unknown.')
    pair = example_pair(anchors)
    example = (pair[1]['mint'], pair[0]['symbol']) if pair else None
    qrl = walkthrough_mint(anchors)
    header = editorial.hero('', f'{esc(lead)} <em>{esc(accent)}</em>', esc(lede), pages, qrl)
    sheet = trail(snapshot, report if 'cohort.html' in pages else None, stories)
    body = (editorial.stories(stories or {}, example, '', proof_of(pair), sheet or None, feed or {}, pages)
            + editorial.dossier(stories or {}, split, snapshot.get('date'), graphic))
    totals = kpi(anchors, snapshot, outcome=outcome, lead=False)
    return header, body + '<section class="names-section">' + ranking(snapshot, outcome, link_list, totals) + '</section>'


def name_page(anchor, snapshot):
    rows = []
    # Measured copies first, largest USD first; then the rest, newest launch first.
    ordered = sorted(copies(anchor), key=lambda row: (row.get('launch_time') or '', row['mint']), reverse=True)
    ordered.sort(key=lambda row: (row.get('metrics', {}).get('stuck_buyer_usd') is None,
                                  -(row.get('metrics', {}).get('stuck_buyer_usd') or 0)))
    for row in ordered:
        observed = row.get('metrics', {})
        known = buyers_known(observed)
        flag = observed.get('no_sells_seen_48h')
        facts = row.get('mint_facts') or {}
        links = ' and '.join(LINK_KINDS[kind] for kind in row.get('coin_link_match') or ())
        flags = (['no sells seen in the first 48 h'] if flag else []) + ([f'lists the coin’s own {links}'] if links else []) + (
            [f"transfer fee {facts['transfer_fee_bps'] / 100:g}%"] if facts.get('transfer_fee_bps') else []) + (
            ['permanent delegate'] if facts.get('permanent_delegate') else [])
        flag_text = (' '.join(f'<span class="flag">{item}</span>' for item in flags) if flags
                     else 'none' if flag is False else DASH)
        evidence = ' '.join(f'data-{key}="{esc(value or "")}"' for key, value in [
            ('mint', row['mint']), ('tier', row.get('tier')), ('method', row.get('creator_method')),
            ('coverage', observed.get('coverage')), ('signature', row.get('creation_signature'))])
        rows.append((f' id="mint-{esc(row["mint"])}" data-drawer="copy-detail" {evidence} tabindex="0" aria-label="Inspect {esc(short(row["mint"]))}"', [
            explorer('token', row['mint'], short(row['mint'])), '<span class="token-name">' + (esc(row['name']) if row.get('name') is not None else quiet(DASH)) + '</span>',
            text(TIERS.get(row.get('tier'))), format_time(row.get('launch_time')), text(row.get('launchpad')),
            creator_link(creator_of(row), '../'), creator_link(row.get('launched_via'), '../'),
            number(observed.get('buyers')) if known else DASH, money_cell(observed.get('stuck_buyer_usd')), flag_text]))
    return (kpi([anchor], snapshot, anchor['symbol'], '../') +
            launch_days(anchor, snapshot) + '<h2 class="table-title">Every copy</h2>' + table(
                ['Mint', 'Token name', 'Tier', 'Launched · UTC', 'Launchpad', 'Creator', 'Launched via', 'Buyers', 'Bought, no sale in rows', 'Flags'], rows,
                'Earliest pool observed · first 48 h · resolved creator and launch service excluded · select row for evidence', 'copies') +
            drawer('copy-detail', 'Copy evidence', '<div data-copy-evidence></div>') +
            f'<div class="downloads"><a href="../cards/{slug(anchor)}.svg" download>Share card · SVG</a><a href="../badges/{slug(anchor)}.svg" download>Name badge · SVG</a></div>')


def creators_page(snapshot):
    pairs = all_copies(snapshot)
    # Group once. A wallet can have both roles on the same mint.
    by_wallet = defaultdict(list)
    for anchor, row in pairs:
        for wallet in {creator_of(row), row.get('launched_via')} - {None, 'unknown'}:
            by_wallet[wallet].append((anchor, row))
    repeats = sorted(snapshot.get('repeat_creators', []), key=lambda row: (-row['names'], -row['copies'], row['creator']))
    rows = []
    for row in repeats:
        launched = sorted(copy['launch_time'] for _, copy in by_wallet[row['creator']] if creator_of(copy) == row['creator'] and copy.get('launch_time'))
        links = ', '.join(f'<a href="names/{normalize(name) or "unnamed"}.html">${esc(name)}</a>' for name in row['anchors'])
        rows.append((f' id="{esc(row["creator"])}"', [f'<span class="code">{esc(row["creator"])}</span>', links,
                     number(row['copies']), format_time(launched[0] if launched else None), format_time(launched[-1] if launched else None), explorer('account', row['creator'], 'Solscan')]))
    body = '<section class="kpi"><div><div class="pri">' + number(len(repeats)) + '</div><div class="scope">wallets · copies of several names</div></div></section>' + table(
        ['Wallet', 'Names', 'Copies', 'First launch · UTC', 'Last launch · UTC', 'Explorer'], rows, 'Resolved creators · at least two names · high-volume launchers separate', page_size=25)
    if repeats:
        top = repeats[0]
        dossier = []
        for anchor, row in sorted(pairs, key=lambda pair: (pair[1].get('launch_time') or '9999', pair[1]['mint'])):
            if creator_of(row) != top['creator']:
                continue
            m = row.get('metrics', {})
            known = buyers_known(m)
            dossier.append([f'<a href="names/{slug(anchor)}.html#mint-{quote(row["mint"], safe="")}">${esc(anchor["symbol"])}</a>',
                            explorer('token', row['mint'], short(row['mint'])), format_time(row.get('launch_time')),
                            explorer('tx', row.get('creation_signature'), 'Creation transaction'),
                            number(m.get('buyers')) if known else DASH, money_cell(m.get('stuck_buyer_usd'))])
        body += '<h2>Creator dossier</h2><div class="table-scroll"><p class="code">' + esc(top['creator']) + '</p></div>' + table(
            ['Name', 'Mint', 'Launched · UTC', 'Transaction', 'Buyers', 'Bought, no sale in rows'], dossier,
            f'{top["names"]} names · {top["copies"]} copies · first-48-hour observations', page_size=25)
    launchers = snapshot.get('high_volume_launchers', [])
    if 'high_volume_launchers' not in snapshot:
        body += '<p>High-volume launcher observations unknown.</p>'
    body += '<h2 id="launchers">High-volume launchers (likely services)</h2>' + table(
        ['Wallet', 'Names', 'Copies', 'Transactions / day', 'Explorer'], [
            (f' id="{esc(row["wallet"])}"', [f'<span class="code">{esc(row["wallet"])}</span>', ', '.join(esc(name) for name in row['anchors']), number(row['copies']),
            DASH if row.get('rate', {}).get('tx_per_day') is None else f'{row["rate"]["tx_per_day"]:,.2f}', explorer('account', row['wallet'], 'Solscan')]) for row in launchers],
        'Observed transaction rate · role: creator or launch service', page_size=25)
    # Other resolved wallets retain addressable rows for links from name pages.
    listed = {row['creator'] for row in repeats} | {row['wallet'] for row in launchers}
    others = sorted(by_wallet.keys() - listed)
    if others:
        body += '<h2>Other resolved wallets</h2>' + table(['Wallet', 'Copies', 'Role', 'Explorer'], [
            (f' id="{esc(wallet)}"', [f'<span class="code">{esc(wallet)}</span>', number(len({row['mint'] for _, row in by_wallet[wallet]})),
             role(wallet, by_wallet[wallet]), explorer('account', wallet, 'Solscan')]) for wallet in others], 'Full addresses · observed roles', page_size=25)
    return body


def role(wallet, pairs):
    roles = [name for name, found in (('creator', any(creator_of(row) == wallet for _, row in pairs)),
                                       ('launch service', any(row.get('launched_via') == wallet for _, row in pairs))) if found]
    return ' and '.join(roles)


def coverage_table(snapshot):
    rows = [row for _, row in all_copies(snapshot)]
    metrics = [row.get('metrics', {}) for row in rows]
    return table(['Step', 'Result'], [
        ['Search pages fetched', number(sum(a.get('search_pages', 0) for a in snapshot.get('anchors', [])))],
        ['Names with search page cap', number(sum(a.get('search_status') == 'search_page_cap' for a in snapshot.get('anchors', [])))],
        ['Names with search exhausted', number(sum(a.get('search_status') == 'exhausted' for a in snapshot.get('anchors', [])))],
        ['Copies seen earlier, not returned by today’s search', number(sum(row.get('returned_today') is False for row in rows))],
        ['Copy windows complete', number(sum(bool(m.get('window_complete')) for m in metrics))],
        ['No trades seen', number(sum(m.get('coverage') == 'no_trades_seen' for m in metrics))],
        ['Trade page cap', number(sum(m.get('coverage') == 'trade_page_cap' for m in metrics))],
        ['Other incomplete / unknown windows', number(sum(not m.get('window_complete') and m.get('coverage') not in ('no_trades_seen', 'trade_page_cap') for m in metrics))],
        ['Creators resolved by curve', number(sum(row.get('creator_method') == 'bonding_curve' for row in rows))],
        ['Creators resolved by fee payer', number(sum(row.get('creator_method') == 'fee_payer' for row in rows))],
        ['Creator method unknown', number(sum(row.get('creator_method') not in ('bonding_curve', 'fee_payer') for row in rows))],
        ['Creator address unknown', number(sum(creator_of(row) == 'unknown' for row in rows))],
        ['Buys missing a valid USD amount', number(sum(m.get('missing_buy_usd', 0) for m in metrics))],
        ['Copies with unknown tier', number(sum(row.get('tier') not in TIERS for row in rows))],
    ], 'Coverage per observed copy mint', 'windows')


DOWNLOADS = ('copies.csv', 'anchors.csv', 'summary.json')
# The coin-link list is written by the same derived run; offered when present.
LINK_LISTS = ('coin_links.csv', 'coin_links.json')


def copy_downloads(snapshot, derived, out):
    """Publish the derived tables behind every number, only when they were built from this snapshot."""
    copied = []
    if derived and all((Path(derived) / name).exists() for name in DOWNLOADS):
        with (Path(derived) / 'copies.csv').open(encoding='utf-8', newline='') as handle:
            first = next(csv.DictReader(handle), None)
        if first and first.get('snapshot_date') == snapshot.get('date'):
            copied = list(DOWNLOADS) + [name for name in LINK_LISTS if (Path(derived) / name).exists()]
            for name in copied:
                shutil.copyfile(Path(derived) / name, out / 'data' / name)
    for name in set(DOWNLOADS + LINK_LISTS) - set(copied):
        (out / 'data' / name).unlink(missing_ok=True)
    return copied


def open_data(downloads):
    if not downloads:
        return ''
    links = ' · '.join(f'<a href="data/{name}" download>{name}</a>' for name in downloads)
    return ('<h2>Open data</h2><p>' + links + '</p><p>One derived row per copy and per name, and every headline with the '
            'function that computes it. No prices and no trade rows. <span class="code">python3 -m census.recheck</span> '
            'recomputes every headline from these files.</p><p id="coin-link-list">coin_links.csv and coin_links.json list every '
            'copy whose token info lists the coin’s own website, X account or Telegram: its mint, the coin it copies, the '
            'matched host or handle, and whether its GT Score reached 75. A wallet or indexer can load it as it is.</p>')


def false_copies(snapshot):
    """The labelled lookalikes that were not copies, as the method page states it."""
    look = (snapshot.get('validation_tiers') or {}).get('lookalike') or {}
    if not look.get('tp', 0) + look.get('fp', 0):
        return 'some candidates may not be copies. '
    return f'in the labelled sample {look["fp"]} of {look["tp"] + look["fp"]} lookalikes were not copies. '


def method_page(snapshot, downloads=(), registry=None, cohort=False):
    validation = snapshot.get('validation', {})
    audit = '<p>Labelled set in progress · precision and recall not measured.</p>'
    if validation.get('labelled', 0):
        audit = table(['Measure', 'Result'], [[label, esc(value)] for label, value in [
            ('Precision', percent(validation.get('precision'))), ('Recall on labelled retrieved pairs', percent(validation.get('recall'))),
            ('Scored pairs', number(validation.get('labelled'))), ('True / false positives', f'{validation.get("tp", 0)} / {validation.get("fp", 0)}'),
            ('False negatives / true negatives', f'{validation.get("fn", 0)} / {validation.get("tn", 0)}'),
            ('Unsure / not retrieved', f'{validation.get("unsure", 0)} / {validation.get("unobserved", 0)}')]], 'Labelled, retrieved pairs only')
        tiers = snapshot.get('validation_tiers', {})
        rows = [[esc(name), esc(f'{result["tp"]} of {result["tp"] + result["fp"]}'), esc(percent(result.get('precision')))]
                for name, result in (('Lookalike', tiers.get('lookalike')), ('Ticker share', tiers.get('ticker_share')))
                if result and result.get('tp', 0) + result.get('fp', 0)]
        if rows:
            audit += table(['Tier', 'Labelled copies of the rule\'s copies', 'Precision'], rows, 'Precision per tier')
        if validation.get('derivative'):
            audit += (f'<p>{validation["derivative"]} labelled pairs refer to the coin under another ticker; '
                      'they are outside the census by definition and not scored.</p>')
    limits = snapshot.get('coverage', {})
    return ('<div class="method"><h2>Tier definitions</h2><p>A copy is an unlisted exact normalized ticker match. '
    'Normalization lowercases and removes everything except ASCII letters and digits. Official listed Solana mints, the anchor’s own CoinGecko identity, listed overrides in labels/known_official.csv and tokens with the reason “bridge or wrapped name” are excluded. Listed mints are every Solana address CoinGecko lists for any coin, so a same-ticker token that CoinGecko lists as a coin in its own right is never a copy. A shared name alone never makes a token a copy: identity comes from CoinGecko’s /coins/list platform addresses, not from which tokens one wallet happens to hold. '
    'Near ticker matches are excluded from copy counts.</p><p><strong>Lookalike:</strong> the normalized token name matches the anchor name or ticker. '
    'Name normalization joins ASCII words and removes a final “token”, “coin” or “official” when there is more than one word. '
    '<strong>Ticker share:</strong> the ticker matches but the name differs. Missing tiers remain unknown; older snapshots are not reclassified here.</p>'
    '<h2 id="coin-links">Coin links</h2><p>Each copy’s CoinGecko token info is read once, and the website, X account and Telegram it lists are compared with the ones CoinGecko lists for the coin. '
    'A copy lists the coin’s own website when one of its websites has the same host as one of the coin’s homepages; hosts many projects share, such as medium.com, github.com or pump.fun, never count. '
    'It lists the coin’s own X account or Telegram when the handle is the same, ignoring case and a leading @. Copies whose token info was not read yet are unknown, not “no”. '
    'This describes what the token info lists on the day it was read; it says nothing about who set it or why.</p>'
    '<p>The same token info carries GeckoTerminal’s GT Score. CoinGecko’s pool filter (megafilter, check good_gt_score) keeps '
    'tokens scoring 75 or more; a copy’s score is the one read with its token info. How many copies that list the coin’s links '
    'reach 75 is part of claim H9, next to how many of the real Solana tokens of the same names do (each read once a week).</p>'
    '<p>Each copy’s 24-hour volume is read at the daily run from /tokens/multi, 30 copies a call. “No trade in 24 h” means that volume was zero: nobody traded the copy that day. It does not mean its pool is closed or that a sale is impossible.</p>' + (
        '<h2>Selection and coverage</h2><p>Names combine fixed anchors, previously discovered names and new trending-search or trending-pool selections. '
        'Majors and stablecoins are excluded: <code>' + esc(', '.join(sorted(SKIP_SYMBOLS))) + '</code>. '
        'Search uses included base-token metadata and deduplicates pools by mint. Pool search does not return the same pools every day, so once a search returns a copy it is followed by its address and stays in the census; copies.csv records when it was first seen and whether today’s search still returned it. '
        'Counts are observed candidates, not a floor: a copy that dropped out of search before its name was first searched is missed, and ' + false_copies(snapshot) + 'The selected universe can change.</p>'
        '<p>Snapshot: ' + esc(format_time(snapshot.get('as_of'), 'header')) + ' · status: ' + esc(snapshot.get('status', 'unknown')) +
        '. Page limits — search: ' + number(limits.get('search_page_limit')) + '; trades per mint: ' + number(limits.get('trade_page_limit')) +
        '; signatures per mint: ' + number(limits.get('signature_page_limit')) + '.</p>' + coverage_table(snapshot) +
        '<h2>What is measured and what is assumed</h2><p>“Launched” is the earliest pool creation found, which may follow mint creation. '
        'The strip covers the 90 days before the snapshot; undated and older copies still contribute to observed totals. The seven-day count uses that same proxy time.</p>'
        '<p>Buyer counts use trade wallet addresses in the first 48 hours after the launch proxy. The resolved creator and a distinct launch service are excluded. '
        'Any sell, even a partial sell, removes a wallet from the no-sell set. “Bought, no sale in trade rows” sums reported buy volumes for buyers with no sell in CoinGecko’s trade rows for that window; a sale the rows do not show is not seen. '
        'It is buy-side exposure, not economic loss or a current balance. Transfers, later sells, bots, linked wallets and other venues can change the interpretation.</p>'
        '<p>A sample checked on 4 December 2026: of 100 random buyers who put $100 or more into a lookalike after the launch second and sold nothing in 48 hours, 96 held none of it that day. '
        'For 27 of 30 of them the copy’s later trades show no sale by that wallet, and CoinGecko’s wallet transfers show the tokens leaving by transfer for 9 of 10 checked.</p>'
        '<p>Only mature, fully paginated windows with valid timestamps, wallets and directions contribute to measured USD. '
        'Only buys paid in SOL, USDC, USDT or USD1 carry a USD amount; a buy paid in another token counts as a buy with no amount, so a thinly traded quote token cannot inflate the sum. '
        'The part that is 48-hour buy volume by wallets whose first buy came in the launch second, the same second as the first pool, is also reported apart in copies.csv and the claims; it counts all their buys in the 48 hours, not only that second. '
        'Missing buy amounts are omitted, so USD can be a lower bound on observed buy volume. Empty trade pages, page caps, young windows and errors are unknown, not zero. '
        'The highlighted “no sells seen in the first 48 h” flag requires a complete window, a known creator, at least five non-creator buys and zero sells. It does not test whether selling is possible.</p>'
        '<p>pump.fun creator resolution reads bytes 49–81 of the bonding-curve account. Otherwise the oldest available successful transaction’s fee payer is a proxy. '
        'A fee payer can be shared infrastructure or a sponsor; it does not establish common ownership. Creation signatures reflect the oldest available transaction, not verified initialization. '
        'A signature page cap leaves the signature unknown. A pump suffix without a curve does not confirm a launchpad.</p>'
        '<p>Repeat creators have copies of at least two distinct names. Wallets with at least 500 observed transactions per day are listed separately as high-volume launchers, likely services. '
        'The rate is a transaction rate, not a count of token launches.</p>'
        '<p>Trend compares launches per day before the first locally recorded trending hour with up to 72 hours after, counting only copies a search saw within 26 hours of launch, so that copies launched before and after had the same time to drop out of search. '
        'The before window is at most seven days and starts 26 hours before the name’s first search; the trend claim counts a name only with at least 24 hours watched before and 24 hours observed after. '
        'An open after-window is provisional; its denominator is the hours observed so far. Trend is unknown for names already trending at the record start, names not observed trending and unavailable searches.</p>'
        '<h2 id="solana">How Solana is used</h2><p>Each daily feed’s SHA-256 is written to Solana in one Memo transaction, '
        '<code>copycat-census feed/v1 &lt;date&gt; sha256:&lt;hash&gt; prev:&lt;previous hash&gt;</code>, so each day names the one before; '
        '<code>data/feed/v1/commitments.jsonl</code> lists every memo and <code>python3 -m census.commit verify</code> rereads them from a public node. '
        'The day’s receipt hashes each shard of rows, so the check page can prove one row against that hash. A memo shows when a hash existed, not who checked the rows.</p>'
        '<p>Browser checks use the published derived copy index and Solana RPC. Creator verification reads the current curve account; older transactions may be absent from public nodes. '
        'Each copy mint is read once in the daily run for its token program, the Token-2022 transfer fee in effect and whether a permanent delegate is set; a fee or a delegate shows as a flag. '
        'The wallet check uses a keyless same-origin function to read current token accounts under both token programs; a custom RPC URL is called directly from the browser. '
        'Index launch times are UTC to the minute. Wallet connections request a public key only; this site makes no signing or transfer calls. '
        'The optional reclaim Action (<code>/api/actions/clean-copy</code>) builds an unsigned transaction that closes a wallet’s empty token accounts for copy mints, '
        'returning their rent to that wallet; accounts holding tokens are never included, and only the reader’s own wallet, in a Blink client, can sign it.</p>'
        '<h2 id="audit">Labelled-set audit</h2>' + audit + '<p>Precision is TP / (TP + FP); recall is TP / (TP + FN). Copy is positive; official and namesake are negative. '
        'Unsure labels and pairs not retrieved are counted separately. This audit measures classification on retrieved labelled pairs, not discovery recall over Solana, and is not claimed to be held out from official-token overrides.</p>'
        + registry_note(registry)
        + ('<h2 id="cohort">Launches of 7–9 December, followed live</h2><p>A pre-registered cohort: lookalikes and ticker shares sampled within minutes of launch '
           'and from the daily feed, with a limited 48-hour follow-up. <a href="cohort.html">Cohort status</a>.</p>' if cohort else '')
        + open_data(downloads) + '</div>'))


def check_examples(snapshot):
    """Three real mints for one-click examples on the check page: the hero's lookalike that lists the coin's own links,
    one coin's own listed Solana token, and a ticker share."""
    anchors = snapshot.get('anchors', [])
    rows = [(anchor, row) for anchor in anchors for row in copies(anchor)]
    order = lambda pair: (not pair[1]['mint'].endswith('pump'), -(pair[1].get('metrics', {}).get('stuck_buyer_usd') or 0), pair[1]['mint'])
    first = example_pair(anchors)
    taken = {first[0]['symbol']} if first else set()
    tickers = sorted((pair for pair in rows if pair[1].get('tier') == 'ticker_share' and pair[0]['symbol'] not in taken), key=order)
    taken |= {tickers[0][0]['symbol']} if tickers else set()
    examples = [(first[1]['mint'], f"${first[0]['symbol']} copycat with its links", 'moon')] if first else []
    listed = sorted((anchor for anchor in anchors if anchor.get('official_mints') and anchor['symbol'] not in taken),
                    key=lambda anchor: (-len(copies(anchor)), anchor['symbol']))
    if listed:
        examples.append((listed[0]['official_mints'][0], f"${listed[0]['symbol']} real token", 'green'))
    if tickers:
        examples.append((tickers[0][1]['mint'], f"${tickers[0][0]['symbol']} ticker share", 'dusk'))
    return examples


def check_page(snapshot, count=None, index=()):
    """The checker first: one bar, three real examples and one verdict card whose evidence stays folded; the signal lens
    beside it; the wallet window below."""
    if count is None:
        count = len({row['mint'] for _, row in all_copies(snapshot)})
    choices = check_examples(snapshot)
    # Keep every matching row for the few guided examples, including explicit empty results.
    samples = {mint: [] for mint, _, _ in choices}
    walkthrough = walkthrough_mint(snapshot.get('anchors', []))
    if walkthrough:
        samples[walkthrough] = []
    for row in index:
        if row['mint'] in samples:
            samples[row['mint']].append(row)
    samples_json = esc(json.dumps(samples, separators=(',', ':')))
    pills = ''.join(f'<button type="button" class="pill" data-example="{esc(mint)}" data-tone="{tone}" aria-pressed="false"><i></i>'
                    f'{esc(label)}</button>' for mint, label, tone in choices)
    examples = f'<div class="examples" id="examples"><span class="label">Try one</span>{pills}</div>' if pills else ''
    key = ''.join(f'<li style="--k:var(--{color})">{text}</li>' for color, text in (
        ('moon', 'Lookalike'), ('dusk', 'Ticker share or near match'), ('green', 'Listed or no match'), ('ink-3', 'Set aside'), ('blue', 'Reading')))
    return f'''<section class="console" aria-labelledby="check-title"><div class="console-zone">
<p class="eyebrow"><i class="pixel" aria-hidden="true"></i>Live GeckoTerminal · CoinGecko snapshot registry, no key</p><h2 id="check-title">Is this token <em>the real coin?</em></h2>
<p class="console-lede">Paste a Solana mint. GeckoTerminal is read live and the answer is checked against the coins CoinGecko lists, in this browser.</p>
<form id="mint-form" class="console-form" data-samples="{samples_json}"><label class="sr" for="mint">Token mint</label><input id="mint" class="code" required autocomplete="off" spellcheck="false" placeholder="Paste a Solana token mint"><button class="btn" type="submit"><span class="btn-text">Check</span>{editorial.ARROW}</button></form>{examples}
<article class="verdict" id="verdict" data-state="idle" data-tone="ink" aria-labelledby="verdict-state"><div class="verdict-top"><p class="verdict-kicker"><i></i><span id="verdict-state">Waiting for a mint</span></p>{editorial.credits('')}</div>
<p class="verdict-empty">One plain answer appears here: the registry match, any link the token borrows, and its creator. The evidence stays folded under it.</p>
<div id="live-result" class="result" aria-live="polite"></div>
<details class="evidence" id="evidence"><summary>Technical evidence</summary><div id="receipt-result" class="result" aria-live="polite"></div><div id="mint-result" class="result" aria-live="polite"></div><div id="verify-result" class="result" aria-live="polite"></div></details></article></div>
<div class="framed lens-frame"><aside class="window console-window lens-window" aria-label="Signal lens"><div class="window-bar"><span>Signal lens</span></div>
<canvas class="lens" id="lens" role="img" aria-label="Signal lens, idle: waiting for a mint"></canvas>
<div class="lens-readout"><span class="lens-chip" id="lens-state" data-tone="ink">Idle</span><span class="meta" id="lens-note">Sweeping, waiting for a mint</span></div>
<ul class="lens-key">{key}</ul><div class="lens-foot"><div class="pri">{number(count)}</div><div class="scope">copy mints in the daily feed · all tiers</div></div></aside></div></section>
<section class="window console-window wallet-window" data-as-of="{esc(format_time(snapshot.get('as_of'), 'header'))}" id="wallet-section"><div class="window-bar"><span>Wallet · copies held</span></div>
<div class="window-body wallet-body"><div><h2>Copies in my wallet</h2><p class="muted">Current non-zero balances only; sold or closed positions are not seen; public key only.</p><p class="muted">Sold a copy? Its empty account still holds its rent, up to about 0.002 SOL. <em>Find rent to reclaim</em> builds a close for your wallet to sign; accounts holding tokens are never touched.</p></div>
<div><form id="wallet-form" class="console-form"><label class="sr" for="wallet">Wallet address</label><input id="wallet" class="code" required autocomplete="off" spellcheck="false" placeholder="Paste a wallet address"><button class="btn plain" id="scan" type="submit">Check balances</button></form>
<div class="connects"><button type="button" data-connect="phantom">Connect Phantom</button><button type="button" data-connect="solflare">Connect Solflare</button></div></div>
<div id="wallet-result" class="result" aria-live="polite"></div></div></section>
<details class="advanced console-advanced"><summary>Advanced · Solana RPC</summary><label for="rpc">Solana RPC URL</label><input id="rpc" type="url" value="https://solana-rpc.publicnode.com" spellcheck="false" autocomplete="off"><p class="meta" id="rpc-status" role="status" aria-live="polite"></p><div class="muted">The default reads balances through this site and the creator through a public node; any RPC URL works, and a blank field uses the default.</div></details><noscript>Browser checks require JavaScript.</noscript>'''


TIER_WORDS = {'lookalike': 'lookalike', 'ticker_share': 'ticker share'}
# Hours after the 48-hour due time within which a cohort outcome read still counts (census/cohort.js MAX_LATE_HOURS).
MAX_LATE_HOURS = 6


def cohort_page(report, prefix=''):
    """The 7-9 Dec cohort (docs/audit/cohort_prereg.md): three numbers up top, the flow of every sighting (visuals.js
    draws it from #cohort-data), the outcome split once it is due, then what is missing, the feed rows, every sighting
    and the hashes folded away."""
    live, feed, outcomes = report['live'], report['feed'], report['outcomes']
    as_of = parse_time(report['as_of'])
    start, end = parse_time(report['window']['from']), parse_time(report['window']['to'])
    elapsed = max(0, round((min(as_of, end) - start).total_seconds() / 60))
    share = live['minutes_covered'] / elapsed if elapsed else None
    status = feed.get('live_status') or {}
    unanswered = sum(count for state, count in status.items() if state in ('busy', 'error'))
    latency = report.get('lookup_latency_ms') or {}
    sightings = report.get('sightings') or []
    unmeasured = sum(row.get('lists_coin_links') is None for row in sightings)
    total = sum(outcomes.get(key, 0) for key in ('graded', 'late_excluded', 'missed', 'pending'))
    cell = lambda kicker, value, label, href: (f'<div class="kpi-cell"><p class="eyebrow">{kicker}</p><div class="pri">{value}</div>'
                                               f'<p>{esc(label)}</p><a class="meta" href="{href}">How this is counted</a></div>')
    head = ('<section class="kpis" aria-label="Cohort in three numbers">'
            + cell('Seen live', quiet(esc(number(live['copies_recorded']))), 'lookalikes and ticker shares seen live, minutes after launch', '#flow')
            + cell('Feed agreement', esc(f"{feed['live_agrees']} of {feed['enrolled']}"), 'entries in a separate feed sample where the keyless live check gave the same verdict', '#feed')
            + cell('Watched', quiet(esc(percent(share))), 'of launch minutes up to the report cut the live sampler saw', '#missing') + '</section>')
    data = cohort_data(report)
    fed, agreed = (sum(row[k] for row in data['s']) for k in (1, 3))
    # One 48-hour outcome per mint, however many times it was sighted: outcome fractions count mints, not sightings.
    mints, measured = len({row[5] for row in data['s']}), len({row[5] for row in data['s'] if row[4]})
    filters = ''.join(f'<button type="button" data-filter="{key}" aria-pressed="{str(key == "all").lower()}">{label}</button>'
                      for key, label in (('all', 'All'), ('live', 'Live'), ('feed', 'Feed'), ('links', 'Coin links')))
    flow = ('<div class="framed flow-frame" style="--frame:var(--frame-3)"><section class="window console-window flow-window" id="flow" aria-label="Cohort flow"><div class="window-bar">Cohort flow · launches 7–9 Dec</div>'
            f'<div class="flow-tools"><div class="flow-filters" role="group" aria-label="Show sightings">{filters}</div>'
            '<span class="meta">Bands count sightings. A mint can appear twice.</span></div>'
            '<canvas class="flow-canvas" id="flow-canvas" role="img" aria-label="Sightings flowing from live and feed reads to agreement '
            'and the 48-hour outcome read, over an hourly timeline from the window opening to the report cut"></canvas>'
            f'<p class="flow-readout" id="flow-readout" aria-live="polite">{number(len(data["s"]) - fed)} live sightings and '
            f'{number(fed)} feed rows · {number(agreed)} sightings with the same tier in both sources · '
            f'48-hour outcomes measured for {number(measured)} of {number(mints)} mints by the report cut</p></section></div>'
            # Counts only, no mints: the page's tables below carry the rows.
            '<script type="application/json" id="cohort-data">' + json.dumps(data, separators=(',', ':')).replace('<', '\\u003c') + '</script>')
    groups = outcomes.get('lists_coin_links') or {}
    # Due is each token's launch plus 48 hours against the report cut, never "nothing graded, so nothing due". Only a
    # read within max_late_hours of that is a 48-hour outcome; later reads and tokens past the limit unread are said apart.
    dues, cut, late = cohort_due(report), esc(format_time(report['as_of'], 'header')), number(report.get('max_late_hours', MAX_LATE_HOURS))
    status = (f'<p>Report cut {cut}. 48-hour outcomes: {number(outcomes["graded"])} measured within {late} hours of the due time, '
              f'{number(outcomes.get("late_excluded", 0))} read later and left out, {number(dues["missed"])} missed (not read within {late} hours), '
              f'{number(dues["due_open"])} due and still inside the {late}-hour read window, {number(dues["not_due"])} not due yet'
              + (f', {number(dues["unknown"])} with no launch time' if dues['unknown'] else '') + '.')
    if dues['last'] and dues['last'] > as_of:
        status += (f' The rest fall due by {esc(format_time(dues["last"], "header"))}; outcomes that fall due after the cut are not in this report.'
                   if dues['first'] <= as_of else
                   f' None was due at the cut: they fall due from {esc(format_time(dues["first"], "header"))} to {esc(format_time(dues["last"], "header"))}, '
                   'after it, so this report has none of their outcomes.')
    status += (f'</p><p class="meta">GeckoTerminal’s 24-hour figures are rolling, so a read made more than {late} hours after the due '
               f'time measures another stretch of the token’s life and is left out of the table. The {late}-hour limit is not in the '
               'pre-registration; it was set on 10 Dec 2026, after the first reads.</p><p class="meta" id="due-now" hidden></p>')
    if outcomes['graded']:
        result = status + table(['Lists the coin’s own links', 'Tokens', 'Traded in the last 24 h', 'Median top pool reserve', 'Median trades in 24 h'],
                       [[label, number(g['n']), number(g['traded_h24']), whole_usd(g['median_top_reserve_usd']), number(g['median_trades_h24'])]
                        for label, g in (('yes', groups.get('yes')), ('no', groups.get('no')), ('not measured', groups.get('not_measured'))) if g],
                       f'48 hours after launch, read within {late} hours of the due time · GeckoTerminal, keyless')
    else:
        result = status + '<p>Once read, outcomes are split by whether the copy listed the coin’s own links, as fixed in the pre-registration.</p>'
    missing = table(['Measure', 'Value'], [
        ['Launch minutes the live sampler saw', f"{number(live['minutes_covered'])} of {number(elapsed)} by the report cut"],
        ['Feed rows the live read did not answer (busy or error)', f'{number(unanswered)} of {number(feed["enrolled"])}'],
        ['Sightings with coin links not measured', f'{number(unmeasured)} of {number(len(sightings))}'],
        ['Live sightings left out: the feed had the token before the window', number(live.get('launched_before_window', 0))],
        [f'Outcomes read more than {late} hours after the due time, left out', f"{number(outcomes.get('late_excluded', 0))} of {number(total)}"],
        ['Outcomes not read at the report cut', f"{number(outcomes.get('missed', 0) + outcomes['pending'])} of {number(total)}"],
        ['Of those, due by the report cut', number(dues['due_unread'])],
        [f'Of those, missed: not read within {late} hours of the due time', number(dues['missed'])],
        ['Keyless lookup time', f"median {number(latency.get('p50'))} ms · 90th percentile {number(latency.get('p90'))} ms"]],
        'What the cohort does not see')
    enrolls = table(['Feed of', 'Eligible', 'Enrolled', 'Read live'], [
        [esc(row['feed_date']), number(row['eligible']), number(row['enrolled']), esc(row['enrolled_at'][11:16]) + ' UTC']
        for row in feed.get('enrolls', [])], 'Feed rows enrolled, first 100 a day by hash order')
    rows = [[format_time(row['sighted_at']), format_time(row.get('launch_time')), esc('$' + str(row['anchor'])),
             esc(TIER_WORDS.get(row['tier'], row['tier'])),
             'not measured' if row.get('lists_coin_links') is None else esc(', '.join(row['lists_coin_links']) or 'none'),
             esc('live' if row['source'] == 'live' else 'feed'),
             f'<a class="code" href="{prefix}check.html?mint={quote(row["mint"])}">{esc(short(row["mint"]))}</a>']
            for row in sorted(sightings, key=lambda row: row['sighted_at'], reverse=True)]
    every = table(['Seen · UTC', 'Launched · UTC', 'Name', 'Tier', 'Coin links', 'Source', 'Mint'], rows, 'Every sighting, newest first', page_size=25)
    hashes = table(['Item', 'SHA-256'], [['Pre-registration', f'<span class="code">{esc(report.get("prereg_sha256") or DASH)}</span>'],
                                         ['Rules (mintcheck.js)', '<br>'.join(f'<span class="code">{esc(h)}</span>' for h in report.get('rules_sha256', []))],
                                         ['Names list', '<br>'.join(f'<span class="code">{esc(h)}</span>' for h in report.get('names_sha256', []))]],
                   'Fixed before the window opened')
    result = f'<p>{esc(cohort_measured(report))}</p>' + result
    return (head + flow + f'<div class="method cohort"><h2 id="outcomes">48 hours later</h2>{result}<div class="drawers">'
            + f'<details class="advanced" id="missing"><summary>What is missing</summary>{missing}</details>'
            + f'<details class="advanced" id="feed"><summary>Feed rows</summary>{enrolls}</details>'
            + f'<details class="advanced"><summary>Every sighting ({number(len(sightings))})</summary>{every}</details>'
            + f'<details class="advanced"><summary>Rules and hashes</summary>{hashes}<p class="muted">Window: launches from '
            + f'{esc(format_time(report["window"]["from"], "header"))} to {esc(format_time(report["window"]["to"], "header"))}; '
            + 'method in docs/audit/cohort_prereg.md.</p></details></div></div>')


def cohort_data(report):
    """The flow chart's input, one row per sighting and no mints: [minutes from window start to the sighting,
    0 live / 1 feed, lists the coin's links 1 / 0 / -1 not measured, live read and feed agree 1 / 0, outcome read 1 / 0,
    mint number]. The mint number (0, 1, ... in order of first sighting) lets the browser count each mint's one outcome
    once when a mint was sighted live and through the feed."""
    start = parse_time(report['window']['from'])
    sightings = report.get('sightings') or []
    feed_tier = {row['mint']: row['tier'] for row in sightings if row['source'] == 'feed'}
    graded = {row.get('mint') for row in report.get('graded') or [] if isinstance(row, dict)}
    rows, ids = [], {}
    for row in sorted(sightings, key=lambda row: row['sighted_at']):
        links = row.get('lists_coin_links')
        agree = ((row.get('live') or {}).get('agrees') is True if row['source'] == 'feed'
                 else feed_tier.get(row['mint']) == row['tier'])
        rows.append([max(0, round((parse_time(row['sighted_at']) - start).total_seconds() / 60)), int(row['source'] == 'feed'),
                     -1 if links is None else int(bool(links)), int(agree), int(row['mint'] in graded),
                     ids.setdefault(row['mint'], len(ids))])
    return {'from': report['window']['from'], 'to': report['window']['to'], 'as_of': report['as_of'],
            'due_hours': report.get('due_hours', 48), 's': rows, 'due': cohort_due(report)['minutes']}


def cohort_due(report):
    """Each sighted token's 48-hour outcome at the report cut: read (report['graded'] within the read window,
    report['late'] after it), due but not read (missed once max_late_hours have passed, else still inside the read
    window), not due yet, or launch time unknown. A token falls due 48 hours after its earliest known launch, the one
    census/cohort.js resolves from the sightings and the feed (each sighting's earliest_launch; a report without it falls
    back to the sightings' own launch times). 'minutes' (from the window start) lets the browser redo the due count at
    its own clock."""
    as_of, start = parse_time(report['as_of']), parse_time(report['window']['from'])
    graded = {row.get('mint') for row in (report.get('graded') or []) + (report.get('late') or []) if isinstance(row, dict)}
    launch = {}
    for row in report.get('sightings') or []:
        launch.setdefault(row['mint'], None)
        stamp = parse_time(row.get('earliest_launch') or row.get('launch_time'))
        if stamp and (launch[row['mint']] is None or stamp < launch[row['mint']]):
            launch[row['mint']] = stamp
    hours, late = timedelta(hours=report.get('due_hours', 48)), timedelta(hours=report.get('max_late_hours', MAX_LATE_HOURS))
    open_ = [stamp + hours if stamp else None for mint, stamp in launch.items() if mint not in graded]
    known = sorted(stamp for stamp in open_ if stamp)
    missed = sum(stamp + late < as_of for stamp in known)
    return {'due_unread': sum(stamp <= as_of for stamp in known), 'not_due': sum(stamp > as_of for stamp in known),
            'missed': missed, 'due_open': sum(stamp <= as_of for stamp in known) - missed,
            'unknown': sum(stamp is None for stamp in open_), 'first': known[0] if known else None, 'last': known[-1] if known else None,
            'minutes': [round((stamp - start).total_seconds() / 60) for stamp in known]}


def cohort_measured(report):
    """The cohort lede's account of the 48-hour follow-up so far: measured mints of all cohort mints (one outcome per
    mint, however often it was sighted) and the sources that enrolled them, with the feed days."""
    sources, days = {}, {}
    for row in report.get('sightings') or []:
        sources.setdefault(row['mint'], set()).add(row['source'])
        if row['source'] == 'feed' and row.get('feed_date'):
            days.setdefault(row['mint'], row['feed_date'])
    graded = {row.get('mint') for row in report.get('graded') or [] if isinstance(row, dict)} & sources.keys()
    if not graded:
        return f'No 48-hour outcome is measured yet for any of the {number(len(sources))} mints.'
    live, fed = (sorted(mint for mint in graded if source in sources[mint]) for source in ('live', 'feed'))
    by_day = Counter(days[mint] for mint in fed if mint in days)
    feed_days = ', '.join(f'{number(n)} from the {int(day[8:10])} {MONTHS[int(day[5:7]) - 1]} feed' for day, n in sorted(by_day.items()))
    head = f'48-hour outcomes measured so far: {number(len(graded))} of {number(len(sources))} mints'
    if not live:
        return head + f', all enrolled from the daily feed ({feed_days}), none yet from a live sighting.'
    if not fed:
        return head + ', all seen live, none yet from a daily-feed enrollment.'
    return head + f': {number(len(live))} seen live, {number(len(fed))} enrolled from the daily feed ({feed_days}).'


def registry_note(registry):
    """One paragraph on the automated registry check of the 85 seeded cases (docs/AUDIT.md)."""
    if not registry:
        return ''
    own, controls = registry['own_token'], registry['controls']
    return ('<h2 id="registry">Registry check of 85 seeded cases</h2><p>An automated check, not a person: each seeded case is labelled from '
            'CoinGecko’s per-coin record and Jupiter’s token registry, read live, and compared with my label. '
            f"It agrees on {registry['agreed']} of {registry['scored']} cases it can score and on {own['agreed']} of {own['checked']} "
            f"own-token calls; CoinGecko still lists all {controls['listed_by_coingecko']} of {controls['n']} coins’ own tokens used as negatives, "
            f"and the registries call {controls['n'] - controls['not_called_copy']} of them a copy. Disagreements and unsure cases are listed in docs/AUDIT.md.</p>")


@lru_cache(maxsize=None)
def data_uri(path):
    path = STATIC / path
    mime = 'image/svg+xml' if path.suffix == '.svg' else 'font/ttf'
    return 'data:' + mime + ';base64,' + base64.b64encode(path.read_bytes()).decode('ascii')


def svg_style():
    return '<style>@font-face{font-family:Space;src:url(' + data_uri('fonts/Geist[wght].ttf') + ');font-weight:400 500}text{font-family:Space,sans-serif;font-weight:400;font-variant-numeric:tabular-nums}.primary{font-weight:500;letter-spacing:-.02em}</style>'


def svg_attribution(y, small=False):
    size, logo_w, logo_h, text_x, gap = (12, 72, 16, 104, 26) if small else (24, 142, 28, 206, 44)
    x = 20 if small else 40
    return (f'<path d="M{x} {y - 14}H{600 if small else 1160}" stroke="#171717" stroke-opacity=".2"/>' + ''.join(
        f'<a href="{url}"><image x="{x}" y="{y + index * gap}" width="{logo_w}" height="{logo_h}" href="{data_uri(path)}"/>'
        f'<text x="{text_x}" y="{y + logo_h - 3 + index * gap}" fill="#5c5c5c" font-size="{size}">{text}</text></a>'
        for index, (url, path, text) in enumerate([(CG_URL, 'logos/CG-Lockup-ink.svg', 'Data provided by CoinGecko'),
                                                 (GT_URL, 'logos/GT-Lockup-ink.svg', 'On-chain data provided by GeckoTerminal')])))


def home_card(snapshot, feed_count=None):
    anchors = snapshot.get('anchors', [])
    matched, known = coin_links_listed(anchors)
    copies_total = feed_count if feed_count is not None else len({row['mint'] for _, row in all_copies(snapshot)})
    demo = 'Synthetic demo · ' if snapshot.get('demo') else ''
    time_label = format_time(snapshot.get('as_of'), 'header')
    headline = f'{number(matched)} of {number(known)}' if known else number(copies_total)
    sub = ('lookalikes with readable token info list the real coin’s own links' if known
           else f'observed copy mints across {number(len(anchors))} tracked names')
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="630" viewBox="0 0 1200 630" role="img" aria-labelledby="title desc">
<title id="title">{esc(demo)}Copycat Census · Same name, different mint</title><desc id="desc">{esc(headline)} {esc(sub)}. {number(copies_total)} copy mints across {number(len(anchors))} names on Solana.</desc>
{svg_style()}<rect width="1200" height="630" fill="#f7f7f4"/>
<text x="40" y="46" fill="#5c5c5c" font-size="24">{esc(demo)}Copycat Census · {esc(format_time(snapshot.get('date'), 'date'))}</text><text x="1160" y="46" text-anchor="end" fill="#5c5c5c" font-size="24">As of {esc(time_label)}</text><path d="M40 68H1160" stroke="#171717" stroke-opacity=".2"/>
<text class="primary" x="40" y="207" fill="#94591c" font-size="120">{esc(headline)}</text>
<text x="40" y="264" fill="#171717" font-size="30">{esc(sub)}</text>
<text x="40" y="351" fill="#171717" font-size="44">{esc(number(copies_total))}</text><text x="460" y="351" fill="#171717" font-size="44">{esc(number(len(anchors)))}</text>
<text x="40" y="393" fill="#5c5c5c" font-size="30">rows in the daily feed</text><text x="460" y="393" fill="#5c5c5c" font-size="30">tracked CoinGecko names</text>
<text x="40" y="451" fill="#5c5c5c" font-size="24">Paste any Solana mint at copycat.cryptobebra.xyz/check · daily feed anchored on Solana</text>
{svg_attribution(502)}</svg>'''


def not_found_page():
    return ('<section class="case" style="padding:48px 0"><div><div class="kicker">404 · Page not found</div>'
            '<h2>This page is not in the census</h2>'
            '<p>Check a Solana token mint against CoinGecko’s registry, or return to the main report.</p>'
            '<p style="margin-top:24px;display:flex;gap:16px;flex-wrap:wrap">'
            f'<a class="btn" href="check.html"><span class="btn-text">Check a token</span>{editorial.ARROW}</a>'
            '<a class="ghost" href="index.html">Back to home</a></p></div></section>')


def share_card(anchor, snapshot):
    look = tier_summary(anchor)
    # One cohort (every lookalike seen so far) for count, dollars and coverage in the image.
    count, measured, recent = look.get('copies'), look.get('measured_copies'), look.get('copies_7d')
    demo = 'Synthetic demo · ' if snapshot.get('demo') else ''
    time_label = format_time(snapshot.get('as_of'), 'header')
    scope = '$' + anchor['symbol'] + ' lookalikes on Solana' + (' · CoinGecko lists no Solana token' if other_chain([anchor]) else '')
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="630" viewBox="0 0 1200 630" role="img" aria-labelledby="title desc">
<title id="title">{esc(demo + scope)}</title><desc id="desc">{esc(number(count))} lookalikes; {esc(usd(look.get('stuck_buyer_usd')))} bought by buyers with no sale in trade rows; {number(measured)} lookalikes measured. Observed candidates.</desc>
{svg_style()}<rect width="1200" height="630" fill="#f7f7f4"/>
<text x="40" y="46" fill="#5c5c5c" font-size="24">{esc(demo)}Copycat Census · {esc(format_time(snapshot.get('date'), 'date'))}</text><text x="1160" y="46" text-anchor="end" fill="#5c5c5c" font-size="24">As of {esc(time_label)}</text><path d="M40 68H1160" stroke="#171717" stroke-opacity=".2"/>
<text class="primary" x="40" y="207" fill="{'#94591c' if count else '#171717'}" font-size="120">{esc(number(count))}</text>
<text x="40" y="264" fill="#5c5c5c" font-size="30">{esc(scope)}</text>
<text x="40" y="351" fill="#171717" font-size="44">{esc(number(recent))}</text><text x="540" y="351" fill="#171717" font-size="44">{esc(usd(look.get('stuck_buyer_usd')))}</text>
<text x="40" y="393" fill="#5c5c5c" font-size="30">launched in the last 7 days</text><text x="540" y="393" fill="#5c5c5c" font-size="30">bought, no sale in trade rows</text>
<text x="40" y="451" fill="#5c5c5c" font-size="24">{number(measured)} lookalikes measured · first 48 h after launch</text>
{svg_attribution(502)}</svg>'''


def badge(anchor, snapshot):
    look = tier_summary(anchor)
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="620" height="164" viewBox="0 0 620 164" role="img" aria-labelledby="title"><title id="title">{esc(anchor['symbol'])} copy census</title><style>text{{font-family:'Space Grotesk',system-ui,sans-serif;font-weight:400;font-variant-numeric:tabular-nums}}</style><rect width="620" height="164" fill="#f7f7f4"/>
<text x="20" y="28" fill="#171717" font-size="14">{esc(anchor['symbol'])} · {number(look.get('copies'))} lookalikes · {number(tier_summary(anchor, 'ticker_share').get('copies'))} ticker shares</text>
<text x="20" y="52" fill="#5c5c5c" font-size="12">{'Synthetic demo · ' if snapshot.get('demo') else ''}As of {esc(format_time(snapshot.get('as_of'), 'header'))} · observed candidates</text>{svg_attribution(84, True)}</svg>'''


def derived_index(snapshot):
    return [dict(mint=row['mint'], anchor=anchor['symbol'], tier=row.get('tier') or 'unknown',
                 creator=creator_of(row), launched_via=row.get('launched_via') or 'unknown',
                 creation_signature=row.get('creation_signature'),
                 launch_time=format_time(row.get('launch_time')) if parse_time(row.get('launch_time')) else None,
                 traded_24h=traded_24h(row.get('volume_24h_usd')))
            for anchor, row in all_copies(snapshot)]


def traded_24h(volume):
    """True/False from the copy's 24 h volume at the run; None when it was not read."""
    try:
        return float(volume) > 0 if volume not in (None, '') else None
    except (TypeError, ValueError):
        return None


def publish_feed(snapshot, out):
    from . import feed
    from .derived import anchor_rows, copy_rows, link_list_rows
    anchors = anchor_rows(snapshot)
    copies, links = copy_rows(snapshot), link_list_rows(snapshot)
    corrections = feed.LABELS / 'corrections.csv'
    current, _, _ = feed.correct(feed.rows(copies, anchors, links), corrections)
    target, saved = out / 'data/feed/v1', Path('data/feed/v1')
    if snapshot.get('demo'):
        shutil.rmtree(target, ignore_errors=True)
    # Older committed rows seed the chain; same-day rows must match before reuse. The committed feed of this very day
    # (its receipt is the root the day's Memo carries) also replaces an earlier render's copy, so a rerender serves
    # the anchored receipt, never one rebuilt under rules edited since.
    elif (saved / 'full.json').is_file() and (saved / 'latest.json').is_file():
        latest = json.loads((saved / 'latest.json').read_text())
        if (latest.get('snapshot_date', '') < snapshot['date'] and not (target / 'latest.json').exists()) or (
                latest.get('snapshot_date') == snapshot['date'] and (saved / 'full.json').read_bytes() == feed.encoded(current)):
            shutil.copytree(saved, target, dirs_exist_ok=True)
    current, latest = feed.publish(copies, anchors, links, snapshot['date'], snapshot.get('as_of'), target, corrections)
    # The browser's anchor check reads the Memo records next to the receipt.
    if not snapshot.get('demo') and (saved / 'commitments.jsonl').is_file():
        shutil.copyfile(saved / 'commitments.jsonl', target / 'commitments.jsonl')
    names = {a['symbol']: a.get('name') for a in snapshot['anchors']}
    compact = {'snapshot_date': latest['snapshot_date'], 'mints': {
        r['mint']: [r['anchor'], r['tier'], r['lists_coin_links'], r['launch_time'], r['first_seen_at'],
                    r['creator'], next(iter(r['coingecko_ids']), None), names.get(r['anchor'])]
        for r in current},
        # Mints CoinGecko lists for the tracked names: the reclaim Action refuses them even though the feed never holds them.
        'official': sorted({m for a in snapshot['anchors'] for m in a.get('official_mints') or []} - {r['mint'] for r in current})}
    (out / 'api/_feed_index.json').write_bytes(feed.encoded(compact))
    return current


def read_stories(derived, snapshot):
    """The home page's story numbers, only when stories.json was built from this snapshot."""
    path = Path(derived or 'data/derived') / 'stories.json'
    if snapshot.get('demo') or not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding='utf-8'))
    return data if data.get('snapshot_date') == snapshot.get('date') else {}


def feed_receipt(out, shown=3):
    """The published feed's day and receipt, and its last Solana Memos, each marked linked when it names the hash of
    the memo before it (the browser re-checks the same links)."""
    base = Path(out) / 'data/feed/v1'
    if not (base / 'latest.json').is_file():
        return {}
    latest = json.loads((base / 'latest.json').read_text(encoding='utf-8'))
    records = []
    if (base / 'commitments.jsonl').is_file():
        records = [json.loads(line) for line in (base / 'commitments.jsonl').read_text(encoding='utf-8').splitlines() if line.strip()]
    records = [row for row in records if row.get('sha256') and row.get('signature') and row.get('snapshot_date')]
    memos = [{'date': row['snapshot_date'], 'sha256': row['sha256'], 'previous': row.get('previous'), 'signature': row['signature'],
              'linked': index == 0 or row.get('previous') == records[index - 1]['sha256'],
              # sha256: is the full feed; root: (newer memos only) is the per-row receipt root.
              'root': ' root:' in str(row.get('memo') or '')}
             for index, row in enumerate(records)][-shown:]
    return {'snapshot_date': latest.get('snapshot_date'), 'date': latest.get('snapshot_date'), 'sha256': latest.get('sha256'),
            'root': (latest.get('receipt') or {}).get('root'), 'memos': memos,
            'total_memos': len(records), 'first_date': records[0]['snapshot_date'] if records else None}


def render(snapshot, out, derived=None, audit_cases=Path('labels/audit_1205/cases.csv'),
           official=Path('labels/known_official.csv'), cohort=Path('docs/audit/cohort/report.json'), registry_dir=Path('docs/audit'),
           raster=None):
    """raster: census.cards.rasteriser() or None. A name page advertises cards/<slug>.png only when this build wrote
    it (1200x630); without a rasteriser the pages carry no preview image rather than a link to a missing file."""
    out = Path(out)
    real = not snapshot.get('demo')
    report = json.loads(Path(cohort).read_text(encoding='utf-8')) if real and cohort and Path(cohort).is_file() else None
    found = sorted(Path(registry_dir).glob('registry_*.json')) if real and registry_dir else []
    registry = json.loads(found[-1].read_text(encoding='utf-8')) if found else None
    for folder in ('names', 'cards', 'badges', 'data'):
        (out / folder).mkdir(parents=True, exist_ok=True)
    for folder, suffix in (('names', '.html'), ('cards', '.svg'), ('cards', '.png'), ('badges', '.svg')):
        expected = {slug(anchor) + suffix for anchor in snapshot.get('anchors', [])}
        if folder == 'cards':
            expected.add('home' + suffix)
        for path in (out / folder).glob('*' + suffix):
            if path.name not in expected:
                path.unlink()
    shutil.copytree(STATIC, out / 'assets', dirs_exist_ok=True, ignore=shutil.ignore_patterns('api', 'actions.json', 'vercel.json', 'robots.txt'))
    shutil.copytree(STATIC / 'api', out / 'api', dirs_exist_ok=True)
    # robots.txt keeps crawlers on the pages and off the bulk data dumps (copies.json/csv, full feed, shards).
    for filename in ('actions.json', 'vercel.json', 'robots.txt'):
        shutil.copyfile(STATIC / filename, out / filename)
        (out / 'assets' / filename).unlink(missing_ok=True)
    shutil.copyfile(STATIC / 'favicon.svg', out / 'favicon.svg')
    feed_rows = {row['mint']: row for row in publish_feed(snapshot, out)}
    from .audit import read_cases, review_page
    if not snapshot.get('demo') and audit_cases and Path(audit_cases).is_file():
        cases = read_cases(audit_cases)
        (out / 'data/audit_cases.json').write_text(json.dumps(cases, ensure_ascii=True) + '\n', encoding='utf-8')
        (out / 'audit.html').write_text(review_page(cases, pages={'cohort.html'} if report else set()), encoding='utf-8')
    else:
        (out / 'audit.html').unlink(missing_ok=True)
        (out / 'data/audit_cases.json').unlink(missing_ok=True)
    downloads = copy_downloads(snapshot, derived, out)
    from .findings import tracking_card, write_finding_cards
    summary = (json.loads((out / 'data' / 'summary.json').read_text(encoding='utf-8'))
               if 'summary.json' in downloads else None)
    write_finding_cards(summary, snapshot, out)
    split = graphic = None
    if real and 'coin_links.csv' in downloads:
        split = tracking.from_tables(out / 'data')
        observed = tracking.summarize(snapshot['anchors'], (dict(row, anchor=a['symbol']) for a, row in all_copies(snapshot)))
        if split != observed:
            raise ValueError('Tracking tables disagree with the snapshot')
        chart = tracking_card(snapshot, split)
        if chart:
            path = out / 'findings' / 'tracking.svg'
            path.write_text(chart, encoding='utf-8')
            png = path.with_suffix('.png')
            if raster:
                raster([(path, png, (1200, 675))])
            graphic = 'png' if png_size(png) == (1200, 675) else 'svg'
    # The browser index carries the corrected feed's membership and its two extra facts, so the check page reads the
    # feed without downloading it whole.
    index = [dict(row, first_seen_at=feed_rows[row['mint']]['first_seen_at'], lists_coin_links=feed_rows[row['mint']]['lists_coin_links'],
                  tier=feed_rows[row['mint']]['tier'] or row['tier'])
             for row in derived_index(snapshot) if row['mint'] in feed_rows]
    (out / 'data/copies.json').write_text(json.dumps(index, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    # The live mint check classifies a pasted mint in the browser with the same rules (assets/mintcheck.js).
    names = dict(check_index(snapshot.get('anchors', []), load_official(official)), snapshot_date=snapshot.get('date'),
                 attribution='Data: CoinGecko API (names, coin links); GeckoTerminal (token info, read live)')
    (out / 'data/check_names.json').write_text(json.dumps(names, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    # Remove obsolete generated entry points and the eager index script on rerender.
    for filename in ('rank-stuck.html', 'rank-creators.html', 'assets/copies.js'):
        (out / filename).unlink(missing_ok=True)
    # Share cards first: an earlier build's PNG shows older numbers, so it goes, and each page names its card PNG
    # only once this build has drawn it.
    jobs = []
    home_svg = out / 'cards' / 'home.svg'
    home_svg.write_text(home_card(snapshot, len(feed_rows)), encoding='utf-8')
    home_svg.with_suffix('.png').unlink(missing_ok=True)
    jobs.append((home_svg, home_svg.with_suffix('.png'), CARD_SIZE))
    for anchor in snapshot.get('anchors', []):
        card = out / 'cards' / (slug(anchor) + '.svg')
        card.write_text(share_card(anchor, snapshot), encoding='utf-8')
        card.with_suffix('.png').unlink(missing_ok=True)
        jobs.append((card, card.with_suffix('.png'), CARD_SIZE))
        (out / 'badges' / (slug(anchor) + '.svg')).write_text(badge(anchor, snapshot), encoding='utf-8')
    if raster and jobs:
        raster(jobs)
    home_image = 'cards/home.png' if png_size(out / 'cards/home.png') == CARD_SIZE else None
    outcome = ((summary or {}).get('claims', {}).get('H10') or {}).get('value', {}).get('lookalike')
    pages = {'cohort.html'} if report else set()
    header, body = home(snapshot, outcome, 'coin_links.csv' in downloads, read_stories(derived, snapshot), feed_receipt(out), report, pages, split, graphic,
                        follow_up(snapshot, derived))
    (out / 'index.html').write_text(page('Copycat Census', body, snapshot, header=header, image=home_image, receipt=True, pages=pages), encoding='utf-8')
    for title, filename, content, lede in [
            ('Repeat creators', 'creators.html', creators_page(snapshot), 'Wallets that launched copies of at least two names, across both tiers.'),
            ('Method', 'method.html', method_page(snapshot, downloads, registry, bool(report)), 'Tiers, windows, coverage and the checks behind every number.'),
            ('Check a token or wallet', 'check.html', check_page(snapshot, len(feed_rows), index),
             'Paste a mint for a live read and the feed receipt, or a wallet for the copies it holds.')]:
        (out / filename).write_text(page(title, content, snapshot, script='check.js' if filename == 'check.html' else None,
                                         path=filename, image=home_image if filename == 'check.html' else None,
                                         lede=esc(lede), current={'creators.html': 'Creators', 'method.html': 'Method'}.get(filename, 'Check'),
                                         visuals=filename == 'check.html', pages=pages), encoding='utf-8')
    (out / '404.html').write_text(page('Not found', not_found_page(), snapshot, path='404.html',
                                       lede='That address or page is not in this site.', pages=pages), encoding='utf-8')
    if report:
        live = report['live']
        lead = live.get('feed_lead_h') or {}
        lede = 'Lookalikes and ticker shares tracked through live sightings and daily feeds.'
        if lead.get('n') and lead.get('p50') is not None:
            lede = (f'Of {number(live["copies_recorded"])} live sightings, {number(lead["n"])} appeared in a later daily feed. '
                    f'For those {number(lead["n"])}, the sampler saw the token a median of {number(lead["p50"])} hours before '
                    'its first feed timestamp.')
        (out / 'cohort.html').write_text(page('Cohort, 7–9 December', cohort_page(report), snapshot, path='cohort.html',
                                              lede=esc(lede), current='Live Cohort', visuals=True, pages=pages), encoding='utf-8')
    else:
        (out / 'cohort.html').unlink(missing_ok=True)
    for anchor in snapshot.get('anchors', []):
        lede = esc(f'{anchor.get("name") or anchor["symbol"]} · lookalikes and ticker shares on Solana, with the evidence for each copy.')
        image = f'cards/{slug(anchor)}.png'
        (out / 'names' / (slug(anchor) + '.html')).write_text(page('$' + anchor['symbol'], name_page(anchor, snapshot), snapshot, '../',
                                                                   path=f'names/{slug(anchor)}.html',
                                                                   image=image if png_size(out / image) == CARD_SIZE else None,
                                                                   lede=lede, current='Names', pages=pages), encoding='utf-8')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--snapshot', type=Path, required=True)
    parser.add_argument('--out', type=Path, default=Path('site'))
    parser.add_argument('--pairs', type=Path, default=Path('labels/pairs.csv'))
    parser.add_argument('--derived', type=Path, default=Path('data/derived'),
                        help='Derived tables to offer as downloads when built from this snapshot.')
    args = parser.parse_args(argv)
    snapshot = json.loads((args.snapshot / 'snapshot.json').read_text(encoding='utf-8'))
    if args.pairs.exists():
        pairs = read_pairs(args.pairs)
        snapshot['validation'] = evaluate(snapshot['anchors'], pairs)
        snapshot['validation_tiers'] = {tier: evaluate(snapshot['anchors'], pairs, tier=tier)
                                        for tier in ('lookalike', 'ticker_share')}
    raster = rasteriser()
    render(snapshot, args.out, args.derived, raster=raster)
    gaps = missing(args.out, SITE_URL)
    print('Static HTML, derived index, SVG and ' + ('1200x630 share-card PNGs' if raster else
          'no share-card PNGs (no headless Chromium found; name pages carry no preview image)') + ' written.')
    if gaps:
        print(f'{len(gaps)} advertised preview images missing, first {gaps[0][1]}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
