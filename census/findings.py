"""One share image per finding, 1200x675, drawn from the derived summary and tracking tables."""

from .render import data_uri, esc, format_time, number, svg_attribution, svg_style

W, H = 1200, 675
INK, INK2, LINE, ACCENT = '#171717', '#5c5c5c', 'rgba(23,23,23,.32)', '#94591c'
META, BASE, SECONDARY, PRIMARY = 24, 30, 44, 120
LEFT, RIGHT = 40, 1160


def dollars(value):
    return '$' + f'{round(value):,}'


def short_wallet(wallet):
    return wallet[:4] + '…' + wallet[-4:] if wallet and len(wallet) > 9 else wallet or '–'


def label(x, y, value, size=BASE, fill=INK2, anchor='start', cls=''):
    extra = f' class="{cls}"' if cls else ''
    return (f'<text x="{x}" y="{y}" fill="{fill}" font-size="{size}" text-anchor="{anchor}"{extra}>'
            f'{esc(value)}</text>')


def card(snapshot, primary, scope, item, title, accent=True):
    style = svg_style().replace('</style>', '@font-face{font-family:Mono;src:url(' + data_uri('fonts/GeistMono[wght].ttf')
                                + ')}.code{font-family:Mono,monospace}</style>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" '
            f'aria-labelledby="title"><title id="title">{esc(title)}</title>{style}'
            f'<rect width="{W}" height="{H}" fill="#f7f7f4"/>'
            + label(LEFT, 46, 'Copycat Census · ' + format_time(snapshot.get('date'), 'date'), META)
            + label(RIGHT, 46, 'As of ' + format_time(snapshot.get('as_of'), 'header'), META, anchor='end')
            + f'<path d="M{LEFT} 68H{RIGHT}" stroke="#171717" stroke-opacity=".2"/>'
            + f'<text class="primary" x="{LEFT}" y="196" fill="{ACCENT if accent else INK}" font-size="{PRIMARY}">'
            f'{esc(primary)}</text>' + label(LEFT, 246, scope) + item + svg_attribution(560) + '</svg>')


def bars(rows, top=310, step=56):
    """Rows of (name, count) as accent bars scaled to the largest."""
    largest = max((count for _, count in rows), default=0) or 1
    out = ''
    for index, (name, count) in enumerate(rows):
        y = top + index * step
        width = max(2, round(720 * count / largest))
        out += (label(LEFT, y + 22, name, BASE, INK) + f'<rect x="300" y="{y}" width="{width}" height="28" fill="{ACCENT}"/>'
                + label(300 + width + 16, y + 24, number(count), BASE, INK))
    return out


def split_bar(left_value, right_value, left_text, right_text, y=320):
    """One bar: the left part as a hairline outline, the right part (the problem) in accent."""
    whole = (left_value + right_value) or 1
    split = LEFT + round((RIGHT - LEFT) * left_value / whole)
    return (f'<rect x="{LEFT + .5}" y="{y + .5}" width="{max(split - LEFT - 1, 1)}" height="40" fill="none" stroke="{LINE}"/>'
            f'<rect x="{split}" y="{y}" width="{max(RIGHT - split, 1)}" height="41" fill="{ACCENT}"/>'
            + label(LEFT, y + 86, left_text, BASE, INK) + label(RIGHT, y + 86, right_text, BASE, INK, 'end'))


def h1(snapshot, value):
    # Lead with big coins a reader knows when the fixed names are among them; else the overall top three.
    fixed = value.get('top_fixed') or []
    rows = [(row['anchor'], row['copies']) for row in (fixed or value['top_anchors'])]
    caption = label(LEFT, 300, 'most copied big coins from other chains' if fixed else 'most copied', META)
    return card(snapshot, number(value['copies']),
                f"Solana lookalikes of {number(value['anchors'])} coins CoinGecko lists with no Solana token",
                caption + bars(rows, top=322), 'Lookalikes of coins with no Solana token')


def h2(snapshot, value):
    top = value.get('top_wallet') or {}
    names = top.get('anchors') or []
    # The names line keeps inside the card (about 70 characters at this size); names that do not fit become a count.
    line, shown = '', 0
    for name in names:
        joined = f'{line} · {name}' if line else name
        if len(joined) > 64:
            break
        line, shown = joined, shown + 1
    if shown < len(names):
        line += f' +{number(len(names) - shown)}'
    item = ''
    if top:
        item = (f'<text class="code" x="{LEFT}" y="338" fill="{INK}" font-size="{SECONDARY}">'
                f'{esc(short_wallet(top["creator"]))}</text>'
                + label(LEFT, 382, f'one wallet, copies of {number(len(names))} names', META)
                + label(LEFT, 446, line, BASE, INK))
    return card(snapshot, number(value['wallets']), 'wallets that launched copies of 2 or more names', item,
                'Repeat creator wallets')


def h5(snapshot, value):
    row = value['lookalike']
    total, early = row.get('usd_kept'), row.get('launch_second_usd')
    if total is None:
        return None
    early = early or 0
    later = round(total) - round(early)
    item = split_bar(early, later, f'{dollars(early)} launch-second buyers', f'{dollars(later)} later buyers')
    return card(snapshot, dollars(total),
                f"put in by first buyers who sold nothing in 48 h · {number(row['measured'])} lookalikes measured",
                item, 'USD put in by first buyers who sold nothing')


def h10(snapshot, value):
    row = value['lookalike']
    quiet, total = row.get('quiet_usd'), row.get('usd_kept')
    if quiet is None or not total:
        return None
    rest = 'traded in the last 24 h' if not row.get('unread') else 'traded, or not read'
    # Labels add up to the headline total after rounding.
    other = round(total) - round(quiet)
    item = split_bar(other, round(quiet), f'{dollars(other)} {rest}', f'{dollars(quiet)} no trade in 24 h')
    return card(snapshot, dollars(quiet), f'of {dollars(total)} bought, no sale in trade rows · no trade in 24 h',
                item, 'USD bought with no sale in trade rows, in lookalikes nobody traded in the last 24 hours')


def h8(snapshot, value):
    search = value['search']
    seen, gone = search.get('seen_earlier', 0), search.get('not_returned', 0)
    if not seen:
        return None
    item = split_bar(seen - gone, gone, f'{number(seen - gone)} returned again', f'{number(gone)} not returned, kept by address')
    return card(snapshot, number(gone), f'of {number(seen)} copies seen on an earlier day, missing from the next search',
                item, 'Copies search stopped returning')


def h9(snapshot, value):
    row = value['lookalike']
    if not row.get('known'):
        return None
    fixed = row.get('top_fixed') or []
    rows = [(item['anchor'], item['matched']) for item in (fixed or row['top_anchors'])]
    caption = label(LEFT, 296, 'big coins from other chains' if fixed else 'most often', META)
    # The bars show three names; the line under them accounts for the rest of the headline count.
    rest, names = row['matched'] - sum(count for _, count in rows), row.get('names')
    more = (label(LEFT, 478, f"+ {number(rest)} more across {number(names - len(rows))} other names")
            if rest > 0 and names and names > len(rows) else '')
    real = value.get('real_tokens') or {}
    # Kept to one line inside the right margin: GT Score 75 is the bar of CoinGecko's good_gt_score filter.
    versus = f" · {number(real['good'])} of {number(real['known'])} real tokens" if real.get('known') else ''
    score = (label(LEFT, 526, f"GT Score 75 or more: {number(row['gt_good'])} of {number(row['gt_known'])} copies{versus}",
                   BASE, INK) if row.get('gt_known') else '')
    return card(snapshot, number(row['matched']),
                f"lookalikes list the real coin’s website, X or Telegram, of {number(row['known'])} checked",
                caption + bars(rows, top=312, step=48) + more + score, 'Lookalikes that list the coin’s own links')


def tracking_card(snapshot, counts):
    """Split only when every link match has a known search status."""
    if not counts['retained'] or counts['unknown']:
        return None
    primary = f"{number(counts['matches'])} of {number(counts['readable'])}"
    scope = "Solana lookalikes with readable data listed an official link."
    retained = counts['retained'] / counts['matches']
    note = 'Partial snapshot' if snapshot.get('status') == 'partial' else 'Snapshot'
    item = (split_bar(counts['found'], counts['retained'],
                      f"{number(counts['found'])} in the day’s search",
                      f"{number(counts['retained'])} from earlier tracking", y=282)
            + label(LEFT, 437, f"Our search missed {retained:.1%} of these link matches.", SECONDARY, INK)
            + label(LEFT, 487, f"{note} · {number(counts['unread'])} unread lookalikes excluded · {number(counts['capped'])} missed matches hit the search cap.", META)
            + label(LEFT, 523, "Check the mint address before trusting a project link.", META, INK)
            + label(RIGHT, 523, "copycat.cryptobebra.xyz/#tracking", META, INK, 'end'))
    return card(snapshot, primary, scope, item, f"{primary} {scope}")


CARDS = (('h1', 'H1', h1), ('h2', 'H2', h2), ('h5', 'H5', h5), ('h10', 'H10', h10), ('h8', 'H8', h8), ('h9', 'H9', h9))


def write_finding_cards(summary, snapshot, out):
    """Write <out>/findings/<id>.svg for every finding that has a measured value; remove stale ones."""
    folder = out / 'findings'
    folder.mkdir(parents=True, exist_ok=True)
    written = []
    for name, claim, draw in CARDS:
        entry = (summary or {}).get('claims', {}).get(claim)
        svg = draw(snapshot, entry['value']) if entry else None
        path = folder / (name + '.svg')
        if svg:
            path.write_text(svg, encoding='utf-8')
            written.append(name)
        else:
            path.unlink(missing_ok=True)
    # Images of findings no longer drawn (H4 was cut on 2026-12-04) are removed with their PNGs.
    for path in [*folder.glob('*.svg'), *folder.glob('*.png')]:
        if path.stem not in written:
            path.unlink()
    return written
