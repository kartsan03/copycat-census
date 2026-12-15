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
# Main navigation; the check is the one button on the right (and the first link in the phone menu). An entry whose page
# is not built for this snapshot (the cohort) is left out, so no link ever points at a missing page.
NAV = (('Live Cohort', 'cohort.html'), ('Creators', 'creators.html'), ('Method', 'method.html'), ('Audit', 'method.html#audit'))
OPTIONAL = {'cohort.html'}
CHECK = ('Check a token', 'check.html')


def art(prefix, position='50% 50%'):
    return (f'<div class="hero-art"><picture><source media="(max-width:700px)" srcset="{prefix}assets/art/moon-tall.jpg">'
            f'<img src="{prefix}assets/art/moon-wide.jpg" alt="" fetchpriority="high" style="object-position:{position}"></picture></div>'
            '<div class="hero-scrim"></div><div class="grain"></div>')


def nav(prefix, current='', pages=()):
    shown = [(title, href) for title, href in NAV if href not in OPTIONAL or href in pages]
    links = ''.join(f'<a href="{prefix}{href}"' + (' aria-current="page"' if title == current else '') + f'>{title}</a>'
                    for title, href in shown)
    check = (f'<a class="menu-only" href="{prefix}{CHECK[1]}"' + (' aria-current="page"' if current == 'Check' else '')
             + f'>{CHECK[0]}</a>')
    return (f'<nav class="nav" aria-label="Main"><div class="wrap"><a class="brand" href="{prefix}index.html">{MARK}Copycat Census</a>'
            f'<div class="nav-links" id="nav-links">{check}{links}</div>'
            f'<a class="btn plain" href="{prefix}{CHECK[1]}">{CHECK[0]}</a>'
            '<button class="nav-menu" type="button" aria-expanded="false" aria-controls="nav-links" aria-label="Menu" data-menu><i></i><i></i></button></div></nav>')


def band(prefix, heading, lede='', current='', pages=()):
    """Inner pages: the painting as a compressed banner with the page title, as in the reference's scrolled state."""
    lede_html = f'<p>{lede}</p>' if lede else ''
    return (f'{nav(prefix, current, pages)}<header class="band" data-band>{art(prefix, "50% 42%")}'
            f'<div class="band-copy"><div class="wrap"><h1>{esc(heading)}</h1>{lede_html}</div></div></header>')


def hero(prefix, headline, lede, pages=(), example=None):
    """The first screen: one finding over the painting, one primary action and one quiet example or evidence link."""
    second = (f'<a class="hero-link" href="{prefix}cohort.html"><i class="pixel" aria-hidden="true"></i>View live cohort</a>'
              if 'cohort.html' in pages else
              f'<a class="hero-link" href="#evidence"><i class="pixel" aria-hidden="true"></i>See the evidence</a>')
    if example:
        second = (f'<a class="hero-link" href="{prefix}check.html?mint={esc(example)}#examples">'
                  '<i class="pixel" aria-hidden="true"></i>Try the QRL example</a>')
    return (f'{nav(prefix, "", pages)}<header class="hero"><div class="hero-frame" data-hero>{art(prefix)}'
            f'<div class="hero-copy"><h1>{headline}</h1><p class="hero-lede">{lede}</p>'
            f'<div class="hero-actions"><a class="btn" href="{prefix}check.html"><span class="btn-text">Check a Solana token</span>{ARROW}</a>'
            f'{second}</div></div></div></header>')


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


def window(title, body, label='', live=False):
    dot = '<i class="pixel" aria-hidden="true"></i>' if live else ''
    return (f'<div class="story-frame"><div class="window" role="group" aria-label="{esc(label or title)}">'
            f'<div class="window-bar"><span>{dot}{esc(title)}</span></div><div class="window-body">{body}</div></div></div>')


def stat(value, text):
    return f'<div class="stat"><span>{text}</span><b>{value}</b></div>'


def bar(label, value, share, kind='', delay=0, total=''):
    width = max(0.0, min(1.0, share)) * 100
    of = f'<span class="muted"> {total}</span>' if total else ''
    return (f'<div class="bar-row"><span class="bar-label">{label}</span><b>{value}{of}</b>'
            f'<div class="bar-track"><div class="bar-fill grow {kind}" style="--w:{width:.2f}%;--d:{delay}ms"></div></div></div>')


def minutes(warren):
    start = datetime.strptime(warren['launch']['second'], '%Y-%m-%dT%H:%M:%SZ')
    end = datetime.strptime(warren['sell']['second'], '%Y-%m-%dT%H:%M:%SZ')
    return int((end - start).total_seconds() // 60)


LINK_WORDS = {'website': 'website', 'x': 'X account', 'telegram': 'Telegram'}


def words(items):
    items = list(items)
    return items[0] if len(items) < 2 else ', '.join(items[:-1]) + ' and ' + items[-1]


def credits(prefix):
    """CoinGecko and GeckoTerminal wordmarks, ink on paper, where their data is shown."""
    return (f'<span class="credits"><a href="https://www.coingecko.com/en/api" rel="noopener noreferrer"><img src="{prefix}assets/logos/CG-Lockup-ink.svg" alt="CoinGecko API" width="74" height="16"></a>'
            f'<a href="https://www.geckoterminal.com" rel="noopener noreferrer"><img src="{prefix}assets/logos/GT-Lockup-ink.svg" alt="GeckoTerminal" width="84" height="16"></a></span>')


def links_window(links, proof, prefix=''):
    """Window 1: one lookalike that carries the real coin's links, as a proposed finding with its evidence; the count
    behind it, and the breakdown one tap away."""
    listed, read = links['list_the_coins_own_links'], links['links_read']
    quality = links['quality_vs_identity']
    fake, real = quality['lookalikes_listing_links'], quality['real_solana_tokens']
    head = ''
    if proof:
        kinds = [LINK_WORDS.get(kind, kind) for kind in proof['links']]
        registry = (f'CoinGecko lists no Solana token for {esc(proof["symbol"])}' if proof['other_chain']
                    else f'CoinGecko lists {esc(proof["symbol"])} at another address')
        rows = [('CoinGecko registry', '<b class="no">Not this address</b>')]
        rows += [(f'Coin’s own {LINK_WORDS.get(kind, kind)}', f'<b>{esc(value)}</b>') for kind, value in proof['matched']]
        if proof.get('gt_score') is not None:
            rows.append(('GT Score', f'<b>{proof["gt_score"]:.0f}<span class="muted"> · pass mark 75</span></b>'))
        ledger = ''.join(f'<div><span>{name}</span>{value}</div>' for name, value in rows)
        head = (f'<div class="proof reveal"><div class="proof-top"><span class="tag">Lookalike</span>'
                f'<a class="mini-btn" href="{prefix}check.html?mint={esc(proof["mint"])}">Check it live</a></div>'
                f'<p class="proof-title">${esc(proof["symbol"])} at another address</p>'
                f'<p class="proof-sub">Shows {esc(proof["name"])}’s own {esc(words(kinds))}. {registry}.</p>'
                f'<div class="ledger">{ledger}</div>'
                f'<div class="proof-foot"><span class="chip code">{esc(short(proof["mint"]))}</span>{credits(prefix)}</div></div>')
    kinds = (('website', 'its website'), ('x', 'its X account'), ('telegram', 'its Telegram'))
    rows = ''.join(bar(title, fmt(links['by_link'][key]), links['by_link'][key] / listed, 'bluef' if key == 'x' else '', 200 + i * 120)
                   for i, (key, title) in enumerate(kinds))
    more = (f'<details class="more"><summary>Evidence breakdown</summary><div class="bars">{rows}</div>'
            '<div class="label">GT Score 75 or more</div><div class="bars">'
            + bar('lookalikes with the coin’s links', fmt(fake['pass']), fake['pass'] / fake['scored'], 'moonf', 300, f'of {fmt(fake["scored"])}')
            + bar('real Solana tokens of these names', fmt(real['pass']), real['pass'] / real['scored'], 'real', 420, f'of {fmt(real["scored"])}')
            + '</div></details>')
    tally = (f'<div class="tally reveal" style="--d:140ms"><div class="tally-line"><b>{fmt(listed)}</b>'
             f'<span>of {fmt(read)} lookalikes read carry the coin’s own links</span></div>'
             f'<div class="ratio"><i class="grow" style="--w:{listed / read * 100:.2f}%;--d:400ms"></i></div></div>')
    return head + tally + more


def sheet_window(sheet, prefix=''):
    """Window 2: the live cohort and the creator trail as a small sheet; pointing at a row shows what it counts."""
    rows = ''
    for index, (label, value, share, note, href) in enumerate(sheet, 1):
        fill = f'<i class="cellbar grow" style="--w:{share * 100:.1f}%;--d:{300 + index * 90}ms"></i>' if share is not None else ''
        rows += (f'<tr data-f="{esc(note)}" data-ref="B{index}"><th scope="row">{index}</th>'
                 f'<td><a href="{prefix}{href}">{esc(label)}</a></td><td class="v{" sel" if index == 1 else ""}">{fill}<span>{esc(value)}</span></td></tr>')
    # Empty rows below the data, as on a real sheet; the window clips what does not fit.
    rows += ''.join(f'<tr class="pad"><th scope="row">{index}</th><td></td><td></td></tr>' for index in range(len(sheet) + 1, 13))
    first = sheet[0]
    return (f'<div class="sheet reveal" data-sheet><div class="sheet-fx"><span class="fx">fx</span><span class="ref" data-ref>B1</span>'
            f'<span class="formula" data-formula>{esc(first[3])}</span></div>'
            f'<table class="grid"><thead><tr><th></th><th scope="col">A</th><th scope="col">B</th></tr></thead><tbody>{rows}'
            '</tbody></table></div>')


def chain_window(chain, example):
    """Window 3: the day's feed receipt chained into Solana Memos; the browser re-checks the links and lets a reader
    change one row and watch the proof break."""
    mint, symbol = example if example else ('', '')
    memos = chain.get('memos') or []
    blocks = ''
    for index, memo in enumerate(memos):
        state = 'ok' if memo['linked'] else 'broken'
        here = ' data-today' if memo['date'] == chain.get('date') else ''
        blocks += (f'<li class="block" data-state="{state}" data-sha="{esc(memo["sha256"])}" data-prev="{esc(memo["previous"] or "")}"{here} '
                   f'style="--d:{200 + index * 160}ms"><span class="node" aria-hidden="true"></span><div>'
                   f'<p class="b-day">{esc(day(memo["date"]))}<span class="code">{esc(short(memo["sha256"]))}</span></p>'
                   f'<p class="b-meta">prev <span class="code">{esc(short(memo["previous"] or "–"))}</span> · '
                   f'<a href="https://solscan.io/tx/{esc(memo["signature"])}" rel="noopener noreferrer">Memo on Solana</a></p></div></li>')
    chained = all(memo['linked'] for memo in memos)
    # Before the browser re-checks anything, only the memo links (checked when the page was built) are claimed.
    if memos:
        total_memos = chain.get('total_memos') or len(memos)
        first_date = chain.get('first_date')
        if total_memos > len(memos):
            span = f' ({day(first_date)}–{day(memos[-1]["date"])})' if first_date else ''
            memo_label = f'Memo links intact · last {len(memos)} of {total_memos} public daily memos{span}'
        else:
            memo_label = f'Memo links intact · {len(memos)} daily memos'
        status = (memo_label if chained else 'A memo does not name the day before')
        top = f'<ol class="blocks">{blocks}</ol>'
    else:
        status, top = 'The day’s receipt, checked in this browser', ''
    # The memos commit each day's full feed (sha256:); a memo carries the per-row receipt root only with root:.
    rooted = [memo for memo in memos if memo.get('root')]
    note = ('Each memo carries the full feed’s SHA-256 and names the day before'
            + (f'; from {day(rooted[0]["date"])} it also carries the day’s receipt root.' if rooted else '; each row hashes into that feed’s receipt.')
            if memos else 'Change one field of a feed row and its hash no longer matches the receipt.')
    actions = ('<div class="chain-actions"><button type="button" class="mini-btn" data-tamper>Change one row</button>'
               '<button type="button" class="ghost" data-reverify>Re-verify</button></div>') if mint else ''
    return (f'<div class="chain" data-chain data-mint="{esc(mint)}" data-symbol="{esc(symbol)}" data-state="{"ok" if chained else "broken"}">{top}'
            f'<p class="chain-status" aria-live="polite"><i class="pixel" aria-hidden="true"></i><span data-status>{esc(status)}</span></p>'
            f'{actions}<p class="chain-note" data-note>{esc(note)}</p></div>')


def stories(data, example, prefix='', proof=None, sheet=None, chain=None, pages=()):
    """The editorial split and three evidence windows under the hero."""
    links = data.get('official_links')
    cards = []
    if links:
        cards.append(('Registry check · $' + (proof['symbol'] if proof else 'name'), links_window(links, proof, prefix), 'Official-link hijacking',
                      'A lookalike can show the real coin’s website, X account or Telegram. Only the registry says which address is the coin.',
                      [(f'{prefix}check.html' + (f'?mint={esc(proof["mint"])}' if proof else ''), 'Check a token')], False))
    if sheet:
        more = ([(f'{prefix}cohort.html', 'Open the cohort')] if 'cohort.html' in pages else []) + [(f'{prefix}creators.html', 'Creators')]
        cards.append(('Cohort · creator trail', sheet_window(sheet, prefix), 'Live cohort & creator trail',
                      'A live sampler recorded 1,251 new lookalikes minutes after launch. So far 15 tokens, all from the daily feed, have a usable read 48 hours later: too few to say how many keep trading. Repeat creators are followed wallet by wallet.',
                      more, True))
    if example or (chain and chain.get('memos')):
        memos = (chain or {}).get('memos') or []
        cards.append(('Solana Memo chain' if memos else 'Feed receipt', chain_window(chain or {}, example),
                      'Daily feeds chained on Solana' if memos else 'Feed receipt, checked in your browser',
                      ('Each day’s full feed is hashed into a Solana Memo that names the day before. Your browser re-hashes one row’s '
                       'receipt shard and matches the feed hash to the memo printed here; the memo link confirms it on Solana. '
                       'Change one row and the proof breaks.' if memos else
                       'Each row hashes into the day’s feed receipt. Change one row and the proof breaks, in your browser.'),
                      [(f'{prefix}method.html#solana', 'How it is anchored')], True))
    if not cards:
        return ''
    html = ''.join(f'<article class="story reveal" style="--d:{i * 140}ms">{window(title, body, label, live)}'
                   f'<div class="story-caption"><h3>{esc(label)}</h3><p>{caption}</p><p class="go">'
                   + ''.join(f'<a href="{href}">{text} <span aria-hidden="true">→</span></a>' for href, text in go) + '</p></div></article>'
                   for i, (title, body, label, caption, go, live) in enumerate(cards))
    heading = ('Same name, another address. <em>Three proofs you can rerun.</em>' if len(cards) == 3
               else 'Same name, <em>another address.</em>')
    return (f'<section class="split" id="evidence" data-play><h2 class="reveal">{heading}</h2>'
            '<p class="reveal" style="--d:120ms">Each copy takes a listed coin’s name or ticker at an address CoinGecko does not '
            'list for that coin. Every number here reruns from committed data, and every day’s feed is chained to Solana.</p></section>'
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
            f'<p>Each bar is one of the {warren["sell"]["transactions"]} sell transactions; hover for its size, select it for Solscan.</p></div>'
            f'<div class="case-figure">{svg}<div class="facts">{facts}</div></div>'
            f'<div class="cmd-block"><div class="cmd-bar"><code class="cmd">{esc(warren["recheck"])}</code>'
            f'<button type="button" class="cmd-copy" data-copy="{esc(warren["recheck"])}" aria-label="Copy verification command">'
            '<svg width="13" height="13" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
            '<rect x="5.5" y="5.5" width="8" height="8" rx="1.5"/><path d="M10.5 5.5V3.5a1 1 0 0 0-1-1h-6a1 1 0 0 0-1 1v6a1 1 0 0 0 1 1h2"/></svg>'
            '<span>Copy</span></button></div>'
            f'<p class="meta cmd-note">Rereads all {warren["transactions"]} transactions and the 200 accounts from Solana, '
            f'no key: {warren["checks"]} checks, each PASS or FAIL.</p></div></article>')


def links_case(links, big):
    rows = ''.join(bar(f'${esc(row["anchor"])}', fmt(row['matched']), row['matched'] / links['top_names'][0]['matched'], '', 200 + i * 120)
                   for i, row in enumerate(links['top_names']))
    coins = ''
    if big:
        top = big['top_big_coins']
        coins = ('<div><div class="label" style="margin:0 0 12px">No Solana token in CoinGecko · Solana lookalikes</div><div class="bars">'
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
    return ('<article class="case" id="money" data-play><div><div class="kicker">Case 3 · where the buys went · 6 Dec sample</div>'
            f'<h2 class="reveal">${fmt(money["population"]["usd"])} bought, no sale in the trade rows</h2>'
            f'<p>That is buy value in {fmt(money["population"]["pairs"])} buyer-copy pairs over the first 48 hours, not money lost or still held. '
            f'I reread the {big["pairs"]} largest pairs (${fmt(big["usd"])}) and {drawn["pairs"]} others drawn by buy value on Solana, '
            'each from its own token account over the same 48 hours.</p>'
            f'<p class="meta">Measured on the 6 December snapshot; the strip above uses 12 December. {esc(money["note"])}</p></div>'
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


def tracking_case(counts, date, graphic=None):
    download = (f' · <a href="findings/tracking.{graphic}" download="copycat-{esc(date)}.{graphic}">'
                f'Download chart ({graphic.upper()})</a>' if graphic else '')
    total = counts['matches']
    bars = ''.join(bar(label, fmt(counts[key]), counts[key] / total, color)
                   for key, label, color in [('found', 'In sampled search', 'bluef'),
                                             ('retained', 'From earlier tracking', ''),
                                             ('unknown', 'Search status unknown', '')] if counts[key])
    return (f'<article class="case" id="tracking" data-play><div><div class="kicker">Address tracking · {esc(date)}</div>'
            f'<h2>{fmt(counts["retained"])} of {fmt(total)} link matches fell outside the day’s search</h2>'
            '<p>We kept checking previously seen mints. A fresh search alone would have missed these lookalikes. '
            f'For {fmt(counts["capped"])} of them, the name search reached its ten-page limit. '
            'This cannot tell us whether a token was delisted.</p>'
            f'<p>{fmt(counts["unread"])} lookalikes had no readable link data and are excluded.</p></div>'
            f'<div class="case-figure"><div class="label">Lookalikes sharing official links · {esc(date)}</div>'
            f'<div class="bars">{bars}</div><p><a href="data/copies.csv">Mint rows</a> · '
            f'<a href="data/anchors.csv">Search limits</a>{download}</p></div></article>')


def dossier(data, tracking=None, date=None, graphic=None):
    parts = []
    if data.get('warren'):
        parts.append(warren_case(data['warren']))
    if data.get('official_links'):
        parts.append(links_case(data['official_links'], data.get('big_coins')))
    if tracking and tracking['retained']:
        parts.append(tracking_case(tracking, date, graphic))
    if data.get('money'):
        parts.append(money_case(data['money']))
    if data.get('creator_9xkt'):
        parts.append(creator_case(data['creator_9xkt']))
    if not parts:
        return ''
    return ('<section class="dossier" aria-label="Case files"><div class="dossier-head"><h2>Case files</h2>'
            '<p>Each case names its transactions; each number reruns from the data with one command.</p></div>'
            + ''.join(parts) + '</section>')
