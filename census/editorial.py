"""Home page story blocks: the hero with the live lookup bar, three story windows and the case files below them.

Every number comes from data/derived/stories.json (built by census.derived from the snapshot and the case files) or
from the snapshot itself; this module only draws them. Charts are static SVG and HTML so they read without JavaScript;
site.js adds the motion when a block scrolls into view.
"""
from datetime import datetime
from html import escape
from urllib.parse import quote


def esc(value):
    return escape(str(value), quote=True)


def fmt(value, digits=0):
    return f'{value:,.{digits}f}'


ARROW = ('<span class="btn-arrow" aria-hidden="true"><svg viewBox="0 0 12 12"><path d="M2 6h8M6.5 2.5 10 6l-3.5 3.5"/></svg>'
         '<svg viewBox="0 0 12 12"><path d="M2 6h8M6.5 2.5 10 6l-3.5 3.5"/></svg></span>')
MARK = ('<svg class="mark" viewBox="0 0 18 18" aria-hidden="true"><circle cx="7" cy="9" r="6" fill="none" stroke="currentColor" stroke-width="1.5"/>'
        '<circle cx="11" cy="9" r="6" fill="currentColor" fill-opacity=".9"/></svg>')
ART_CREDIT = ('Painting: Caspar David Friedrich, <i>Two Men Contemplating the Moon</i>, ca. 1825–30. '
              '<a href="https://www.metmuseum.org/art/collection/search/438417">The Metropolitan Museum of Art</a>, public domain.')
NAV = (('Names', 'index.html#all-names'), ('Creators', 'creators.html'), ('Check', 'check.html'), ('Method', 'method.html'))


def art(prefix, position='50% 50%'):
    return (f'<div class="hero-art"><picture><source media="(max-width:700px)" srcset="{prefix}assets/art/moon-tall.jpg">'
            f'<img src="{prefix}assets/art/moon-wide.jpg" alt="" fetchpriority="high" style="object-position:{position}"></picture></div>'
            '<div class="hero-scrim"></div><div class="grain"></div>')


def nav(prefix, current=''):
    links = ''.join(f'<a href="{prefix}{href}"' + (' aria-current="page"' if title == current else '') + f'>{title}</a>'
                    for title, href in NAV)
    return (f'<nav class="nav" aria-label="Main"><div class="wrap"><a class="brand" href="{prefix}index.html">{MARK}Copycat Census</a>'
            f'<div class="nav-links" id="nav-links">{links}</div>'
            f'<a class="btn plain" href="{prefix}check.html">Check a mint</a>'
            '<button class="nav-menu" type="button" aria-expanded="false" aria-controls="nav-links" aria-label="Menu" data-menu><i></i><i></i></button></div></nav>')


def band(prefix, heading, lede='', current=''):
    """Inner pages: the painting as a compressed banner with the page title, as in the reference's scrolled state."""
    lede_html = f'<p>{lede}</p>' if lede else ''
    return (f'{nav(prefix, current)}<header class="band">{art(prefix, "50% 42%")}'
            f'<div class="band-copy"><div class="wrap"><h1>{esc(heading)}</h1>{lede_html}</div></div></header>')


def hero(prefix, headline, lede, feed, example=None):
    """The first screen: one finding, one live lookup bar and, beside it, one real lookalike to check in a click."""
    line = 'Live GeckoTerminal read, no key'
    if example:
        mint, symbol = example
        line += (f' · <a class="try" href="{prefix}check.html?mint={quote(mint)}">Check a real ${esc(symbol)} lookalike '
                 '<span aria-hidden="true">→</span></a>')
    return (f'{nav(prefix)}<header class="hero"><div class="hero-frame" data-hero>{art(prefix)}'
            f'<div class="hero-copy"><h1>{headline}</h1><p class="hero-lede">{lede}</p>'
            '<form class="mint-bar" id="hero-check" role="search"><label class="sr" for="hero-mint">Solana token mint</label>'
            '<input id="hero-mint" placeholder="Paste a Solana token mint" autocomplete="off" spellcheck="false" required>'
            f'<button class="btn" type="submit"><span class="btn-text">Check</span>{ARROW}</button></form>'
            f'<div class="live-line"><i class="pulse" aria-hidden="true"></i><span>{line}</span></div>'
            '<div class="hero-result" id="hero-result" aria-live="polite"></div></div></div></header>')


def day(value):
    try:
        moment = datetime.strptime(str(value)[:10], '%Y-%m-%d')
    except ValueError:
        return str(value)
    return f'{moment.day} {moment:%b %Y}'


def clock(value):
    return str(value)[11:19]


def short(value):
    return f'{value[:4]}…{value[-4:]}' if value and len(value) > 9 else value or ''


def window(title, body, label=''):
    return (f'<div class="story-frame"><div class="window" role="group" aria-label="{esc(label or title)}">'
            f'<div class="window-bar">{esc(title)}</div><div class="window-body">{body}</div></div></div>')


def stat(value, text):
    return f'<div class="stat"><span>{text}</span><b>{value}</b></div>'


def bar(label, value, share, kind='', delay=0, total=''):
    width = max(0.0, min(1.0, share)) * 100
    of = f'<span class="muted"> {total}</span>' if total else ''
    return (f'<div class="bar-row"><span class="bar-label">{label}</span><b>{value}{of}</b>'
            f'<div class="bar-track"><div class="bar-fill grow {kind}" style="--w:{width:.2f}%;--d:{delay}ms"></div></div></div>')


def warren_mini(warren):
    """Story window 1: one buy into the pool, then the sells of 200 wallets in two slots of the same second."""
    flow = warren['flow']
    sol_in, sol_out = warren['launch']['sol_into_pool'], warren['sell']['sol_out_of_pool']
    top, base, height = 10, 92, 74
    scale = height / max(sol_in, sol_out)
    slots = sorted({row['slot'] for row in flow['sell']})
    columns = []
    for index, slot in enumerate(slots):
        y, x = base, 214 + index * 30
        for order, row in enumerate(row for row in flow['sell'] if row['slot'] == slot):
            h = -row['pool_sol'] * scale
            y -= h
            columns.append(f'<rect class="tx{" s2" if index else ""} rise" x="{x}" y="{y:.2f}" width="24" height="{max(h, .6):.2f}" '
                           f'style="--d:{700 + index * 260 + order * 6}ms"/>')
    launch_h = sol_in * scale
    svg = (f'<svg class="flow" viewBox="0 0 300 128" role="img" aria-label="{fmt(sol_in)} SOL into the pool in one buy at launch; '
           f'{fmt(sol_out)} SOL out in {warren["sell"]["transactions"]} sells by {warren["sell"]["wallets"]} wallets, '
           f'{len(slots)} slots of the same second">'
           f'<line class="axis-line" x1="0" x2="300" y1="{base}" y2="{base}"/>'
           f'<rect class="launch rise" x="22" y="{base - launch_h:.2f}" width="54" height="{launch_h:.2f}" style="--d:150ms"/>'
           f'<line class="gap" x1="92" x2="200" y1="{base - 30}" y2="{base - 30}"/>'
           f'<text x="146" y="{base - 38}" text-anchor="middle">{minutes(warren)} min later</text>'
           f'{"".join(columns)}'
           f'<text class="moon" x="22" y="{base + 16}">{fmt(sol_in)} SOL in</text>'
           f'<text x="22" y="{base + 30}">1 buy</text>'
           f'<text class="bluet" x="300" y="{base + 16}" text-anchor="end">{fmt(sol_out)} SOL out</text>'
           f'<text x="300" y="{base + 30}" text-anchor="end">{warren["sell"]["transactions"]} sells</text></svg>')
    cells = ''.join(f'<i style="--d:{1100 + (n % 25) * 22 + (n // 25) * 40}ms"></i>' for n in range(warren['sell']['wallets']))
    return (f'<div class="label">Launch, then one second {minutes(warren)} minutes later</div>{svg}'
            f'<div class="label">{warren["sell"]["wallets"]} wallets · each sold every token it held</div>'
            f'<div class="wallets" aria-hidden="true">{cells}</div>'
            + stat(f'{short(warren["launch"]["buyer"])}', 'paid to open all 200 token accounts'))


def minutes(warren):
    start = datetime.strptime(warren['launch']['second'], '%Y-%m-%dT%H:%M:%SZ')
    end = datetime.strptime(warren['sell']['second'], '%Y-%m-%dT%H:%M:%SZ')
    return int((end - start).total_seconds() // 60)


def links_mini(links):
    """Story window 2: copies that list the coin's own links, and how few pass GeckoTerminal's quality score."""
    listed, read = links['list_the_coins_own_links'], links['links_read']
    quality = links['quality_vs_identity']
    fake, real = quality['lookalikes_listing_links'], quality['real_solana_tokens']
    kinds = (('website', 'website'), ('x', 'X account'), ('telegram', 'Telegram'))
    rows = ''.join(bar(f'its {title}', fmt(links['by_link'][key]), links['by_link'][key] / listed, 'bluef' if key == 'x' else '', 300 + i * 120)
                   for i, (key, title) in enumerate(kinds))
    return (f'<div><div class="big reveal">{fmt(listed)}</div><div class="label" style="margin-top:6px">of {fmt(read)} lookalikes read '
            'list the real coin’s own links</div></div>'
            f'<div class="bars">{rows}</div>'
            f'<div class="label">GT Score 75 or more</div><div class="bars">'
            + bar('lookalikes with the coin’s links', fmt(fake['pass']), fake['pass'] / fake['scored'], 'moonf', 800, f'of {fmt(fake["scored"])}')
            + bar('real Solana tokens of these names', fmt(real['pass']), real['pass'] / real['scored'], 'real', 950, f'of {fmt(real["scored"])}')
            + '</div>')


def check_mini(example):
    """Story window 3: the lookup with the receipt states; site.js replays it live on one feed mint."""
    mint, anchor = example
    return (f'<div class="demo-input" data-demo-mint="{esc(mint)}"><span data-type>{esc(mint)}</span><i class="caret"></i></div>'
            f'<div class="demo-result" data-demo-result><p class="verdict-line">Lookalike of ${esc(anchor)}</p>'
            '<p class="meta">The row from the daily feed, hashed in this browser against the day’s receipt.</p>'
            '<div class="states"><span class="state valid"><i></i>Receipt valid</span>'
            '<span class="state pending"><i></i>Anchor pending</span></div>'
            '<p class="meta">Change one field of that row and the hash no longer matches:</p>'
            '<div class="states"><span class="state altered"><i></i>Row altered</span></div></div>')


def stories(data, example, prefix=''):
    """The editorial split and three story windows under the hero."""
    links, warren = data.get('official_links'), data.get('warren')
    cards = []
    if warren:
        cards.append(('Warren · ' + short(warren['mint']), warren_mini(warren), 'Two seconds of one Warren copy',
                      f'At launch one wallet put {fmt(warren["launch"]["sol_into_pool"])} SOL into the pool. {minutes(warren)} minutes later, '
                      f'{warren["sell"]["wallets"]} wallets sold every token they held in the same second.', '#warren', 'Read the case'))
    if links:
        cards.append(('Links vs GT Score', links_mini(links), 'The coin’s links, on another token',
                      'A lookalike can carry the real coin’s website, X account or Telegram. GeckoTerminal’s GT Score '
                      f'passes {links["quality_vs_identity"]["lookalikes_listing_links"]["pass"]} of them.', '#links', 'See the breakdown'))
    if example:
        cards.append(('Check · receipt', check_mini(example), 'Check any mint, prove the row',
                      'Paste a mint: GeckoTerminal answers live, and the feed row is hashed against the day’s receipt in your browser.',
                      f'{prefix}check.html?mint={esc(example[0])}', 'Open the check'))
    if not cards:
        return ''
    html = ''.join(f'<article class="story reveal" style="--d:{i * 140}ms">{window(title, body, label)}'
                   f'<div class="story-caption"><h3>{esc(label)}</h3><p>{caption}</p><a href="{href}">{more} →</a></div></article>'
                   for i, (title, body, label, caption, href, more) in enumerate(cards))
    heading = 'Same name, another address: three cases from the census.' if len(cards) == 3 else 'Same name, another address.'
    return (f'<section class="split" data-play><h2 class="reveal">{heading}</h2>'
            '<p class="reveal" style="--d:120ms">Each token takes a listed coin’s name or ticker, at an address CoinGecko does not '
            'list for that coin. Some carry the coin’s own links; in some, the money moved in ways you can reread on chain.</p></section>'
            f'<section class="stories" data-play>{html}</section>')


def warren_case(warren):
    sells = warren['flow']['sell']
    peak = max(-row['pool_sol'] for row in sells)
    width, base, height = 900, 190, 170
    step = width / len(sells)
    first_slot = min(row['slot'] for row in sells)
    rects = []
    for i, row in enumerate(sells):
        sol = -row['pool_sol']
        h = max(1.5, sol / peak * height)
        cls = 'tx' + (' s2' if row['slot'] != first_slot else '')
        rects.append(f'<a href="https://solscan.io/tx/{esc(row["signature"])}"><rect class="{cls} rise" x="{i * step + 1:.1f}" '
                     f'y="{base - h:.1f}" width="{step - 2:.1f}" height="{h:.1f}" style="--d:{200 + i * 9}ms" '
                     f'data-tip="{fmt(sol, 2)} SOL · {row["wallets"]} wallets · slot {row["slot"]}">'
                     f'<title>{fmt(sol, 2)} SOL out · {row["wallets"]} wallets · slot {row["slot"]}</title></rect></a>')
    split = next(i for i, row in enumerate(sells) if row['slot'] != first_slot)
    svg = (f'<svg class="flow wide" viewBox="0 0 {width} 236" role="img" aria-label="{len(sells)} sell transactions in the same second, SOL out of the pool per transaction">'
           f'<line class="axis-line" x1="0" x2="{width}" y1="{base}" y2="{base}"/>{"".join(rects)}'
           f'<line class="gap" x1="{split * step:.1f}" x2="{split * step:.1f}" y1="8" y2="{base}"/>'
           f'<text x="4" y="{base + 18}">slot {first_slot:,} · {split} sells</text>'
           f'<text x="{split * step + 6:.1f}" y="{base + 18}">slot {first_slot + 1:,} · {len(sells) - split} sells</text>'
           f'<text class="hl" x="{width}" y="{base + 40}" text-anchor="end">{clock(warren["sell"]["second"])} UTC, {day(warren["sell"]["second"])}</text></svg>')
    facts = ''.join(f'<div class="fact"><b>{value}</b><span>{text}</span></div>' for value, text in (
        (f'{fmt(warren["launch"]["sol_into_pool"])} SOL', f'into the pool in one buy at launch, {clock(warren["launch"]["second"])} UTC'),
        (f'{fmt(warren["sell"]["sol_out_of_pool"])} SOL', f'out of the pool in {warren["sell"]["transactions"]} sells, one second'),
        (f'{warren["sell"]["token_accounts_opened_by_buyer"]} of {warren["sell"]["wallets"]}', 'sellers’ token accounts opened in transactions the buyer paid for')))
    return ('<article class="case" id="warren" data-play><div><div class="kicker">Case 1 · from the chain alone</div>'
            '<h2 class="reveal">200 wallets, one second</h2>'
            f'<p>In the launch second of a Warren copy (<a class="code" href="https://solscan.io/token/{esc(warren["mint"])}">{short(warren["mint"])}</a>), '
            f'one wallet, <a class="code" href="https://solscan.io/account/{esc(warren["launch"]["buyer"])}">{short(warren["launch"]["buyer"])}</a>, '
            f'put {fmt(warren["launch"]["sol_into_pool"])} SOL into the pool for almost all of its tokens. '
            f'{minutes(warren)} minutes later, {warren["sell"]["wallets"]} wallets sold every token they held in the same second.</p>'
            f'<p>Each bar is one of the {warren["sell"]["transactions"]} sell transactions; hover for its size, select it for Solscan.</p>'
            f'<code class="cmd">{esc(warren["recheck"])}</code><p class="meta">Rereads all {warren["transactions"]} transactions and the 200 accounts from Solana, '
            f'no key: {warren["checks"]} checks, each PASS or FAIL.</p></div>'
            f'<div class="case-figure">{svg}<div class="facts">{facts}</div></div></article>')


def links_case(links, big):
    rows = ''.join(bar(f'${esc(row["anchor"])}', fmt(row['matched']), row['matched'] / links['top_names'][0]['matched'], '', 200 + i * 120)
                   for i, row in enumerate(links['top_names']))
    coins = ''
    if big:
        top = big['top_big_coins']
        coins = ('<div><div class="label" style="margin:0 0 12px">Coins with no Solana token in CoinGecko · lookalikes on Solana</div><div class="bars">'
                 + ''.join(bar(f'${esc(row["anchor"])}', fmt(row['copies']), row['copies'] / top[0]['copies'], 'bluef', 500 + i * 120)
                           for i, row in enumerate(top)) + '</div></div>')
    return ('<article class="case" id="links" data-play><div><div class="kicker">Case 2 · registry, not words</div>'
            f'<h2 class="reveal">{fmt(links["list_the_coins_own_links"])} copies carry the real links</h2>'
            f'<p>Of {fmt(links["links_read"])} lookalikes whose links I read, {fmt(links["list_the_coins_own_links"])} list the coin’s own website, '
            f'X account or Telegram, across {links["names"]} names. A link on a token page proves nothing about who made it; '
            'only the registry entry does.</p>'
            + (f'<p>CoinGecko lists no Solana address for {big["coins"]} of the names, so in its registry no Solana token with their ticker '
               f'is the coin. Solana had {fmt(big["lookalikes_of_other_chain_coins"])} lookalikes of them.</p>' if big else '')
            + '</div><div class="case-figure"><div class="two">'
            f'<div><div class="label" style="margin:0 0 12px">Lookalikes that list the coin’s own links · most per name</div><div class="bars">{rows}</div></div>'
            f'{coins}</div></div></article>')


COLORS = {'sold on chain': 'var(--blue)', 'sent out of its account': 'var(--amber)', 'held at the end of the window': 'var(--dusk)',
          'burned': 'var(--green)', 'no copy moved in its own accounts': 'var(--line-2)'}


def stack(outcomes, title, key='usd'):
    total = sum(row[key] for row in outcomes) or 1
    spans = ''.join(f'<span class="grow" style="--v:{row[key]:.2f};--c:{COLORS.get(row["outcome"], "var(--ink-3)")};--d:{200 + i * 120}ms" '
                    f'title="{esc(row["outcome"])}: {row["pairs"]} pairs, ${fmt(row["usd"])}"></span>' for i, row in enumerate(outcomes))
    legend = ''.join(f'<span><i style="--c:{COLORS.get(row["outcome"], "var(--ink-3)")}"></i>{esc(row["outcome"])}</span>'
                     f'<b>{row["pairs"]}</b><b>${fmt(row["usd"])}</b>' for row in outcomes)
    return (f'<div><div class="label">{title}</div><div class="stack" role="img" aria-label="{esc(title)}">{spans}</div>'
            f'<div class="legend-list"><span class="label">outcome</span><span class="label">pairs</span><span class="label">buy value</span>{legend}</div></div>')


def money_case(money):
    big, drawn = money['largest_50'], money['drawn_40']
    return ('<article class="case" id="money" data-play><div><div class="kicker">Case 3 · where the buys went</div>'
            f'<h2 class="reveal">${fmt(money["population"]["usd"])} bought, no sale in the trade rows</h2>'
            f'<p>That is buy value in {fmt(money["population"]["pairs"])} buyer-copy pairs over the first 48 hours, not money lost or still held. '
            f'I reread the {big["pairs"]} largest pairs (${fmt(big["usd"])}) and {drawn["pairs"]} others drawn by buy value on Solana, '
            'each from its own token account over the same 48 hours.</p>'
            f'<p class="meta">{esc(money["note"])}</p></div>'
            '<div class="case-figure" style="display:flex;flex-direction:column;gap:32px">'
            + stack(big['outcomes'], f'The {big["pairs"]} largest pairs · ${fmt(big["usd"])}')
            + stack(drawn['outcomes'], f'{drawn["pairs"]} pairs drawn by buy value · ${fmt(drawn["usd"])}')
            + '</div></article>')


def creator_case(creator):
    funding = creator['funding']
    window_ = funding['creator_funded_window']
    outcome = funding['outcome']
    rows = (('got their first SOL from the creator', outcome['creator_linked']['wallets'], 'moonf'),
            ('no link found', outcome['no_link_found']['wallets'], ''),
            ('not read', outcome['unread']['wallets'], 'bluef'))
    bars = ''.join(bar(label, str(value), value / funding['wallets'], kind, 200 + i * 120, f'of {funding["wallets"]}')
                   for i, (label, value, kind) in enumerate(rows))
    return ('<article class="case" id="creator" data-play><div><div class="kicker">Case 4 · one creator</div>'
            f'<h2 class="reveal">{creator["copies"]} copies, {window_["wallets"]} wallets funded in {window_["seconds"]} seconds</h2>'
            f'<p>${fmt(creator["buy_value_no_sale_usd"])} went into {creator["copies"]} copies launched by '
            f'<a class="code" href="https://solscan.io/account/{esc(creator["creator"])}">{short(creator["creator"])}</a> on {esc(creator["pools"])} pools. '
            f'Of {funding["wallets"]} wallets that bought only this creator’s copies, {window_["wallets"]} got their first SOL from it, '
            f'all between {clock(window_["first"])} and {clock(window_["last"])} UTC on {day(window_["first"])}.</p>'
            f'<p>All {creator["drawn_pairs"]["bought_and_burned_in_one_transaction"]} of its buyers in the drawn pairs bought each copy and burned it '
            'in the same transaction.</p></div>'
            f'<div class="case-figure"><div class="label" style="margin-bottom:12px">Buyers of its first copies, traced {day(funding["read"])}</div>'
            f'<div class="bars">{bars}</div></div></article>')


def dossier(data):
    parts = []
    if data.get('warren'):
        parts.append(warren_case(data['warren']))
    if data.get('official_links'):
        parts.append(links_case(data['official_links'], data.get('big_coins')))
    if data.get('money'):
        parts.append(money_case(data['money']))
    if data.get('creator_9xkt'):
        parts.append(creator_case(data['creator_9xkt']))
    if not parts:
        return ''
    return ('<section class="dossier" aria-label="Case files"><div class="dossier-head"><h2>Case files</h2>'
            '<p>Each case names its transactions; each number reruns from the data with one command.</p></div>'
            + ''.join(parts) + '</section>')
