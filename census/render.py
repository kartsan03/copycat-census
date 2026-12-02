"""Render a derived snapshot into buildless, accessible HTML and shareable SVG."""

import argparse
import html
import json
from pathlib import Path
from urllib.parse import quote

from .classify import SKIP_SYMBOLS, normalize
from .labels import evaluate, read_pairs

CSS = '''
:root { color-scheme: light; --paper:#f8f6f0; --ink:#24231f; --muted:#625e56; --rule:#c9c4b8; --warn:#923c35; }
* { box-sizing:border-box; } body { margin:0; background:var(--paper); color:var(--ink); font:1rem/1.6 Arial,sans-serif; }
main,header,footer { max-width:76rem; margin:auto; padding:2rem clamp(1.2rem,4vw,4rem); }
header { display:flex; flex-wrap:wrap; justify-content:space-between; gap:1rem; border-bottom:1px solid var(--rule); }
nav { display:flex; flex-wrap:wrap; gap:1.5rem; } a { color:inherit; text-underline-offset:.2em; } a:hover { color:var(--warn); }
a:focus-visible { outline:2px solid var(--warn); outline-offset:4px; }
h1,h2,h3,.brand { font-family:Georgia,'Times New Roman',serif; font-weight:normal; line-height:1.12; }
h1 { font-size:clamp(2.4rem,5vw,4.7rem); max-width:20ch; margin:.4em 0; letter-spacing:-.03em; }
h2 { font-size:2rem; margin:2em 0 .7em; } h3 { font-size:1.5rem; } .brand { font-size:1.6rem; text-decoration:none; }
p { max-width:75ch; } .dek { font-size:1.2rem; max-width:65ch; } .kicker { text-transform:uppercase; letter-spacing:.12em; font-size:.875rem; }
.muted { color:var(--muted); } .warning,.flag { color:var(--warn); } .notice { border-left:3px solid var(--warn); padding:.4rem 1rem; }
.table-scroll { overflow-x:auto; margin:1.5rem 0 2rem; } table { width:100%; border-collapse:collapse; text-align:left; font-variant-numeric:tabular-nums; }
caption { text-align:left; padding-bottom:.7rem; color:var(--muted); } th,td { border-bottom:1px solid var(--rule); padding:1rem .75rem; vertical-align:top; }
th { font-size:.875rem; font-weight:normal; color:var(--muted); } td:first-child,th:first-child { padding-left:0; } .num { text-align:right; }
code { font-size:.875rem; overflow-wrap:anywhere; } .small { font-size:.875rem; } .nowrap { white-space:nowrap; }
.lead { border-top:1px solid var(--ink); border-bottom:1px solid var(--rule); padding:1rem 0; margin:2rem 0; font-size:1.25rem; }
ul { padding-left:1.4rem; } li { margin:.5rem 0; } footer { border-top:1px solid var(--rule); margin-top:3rem; color:var(--muted); font-size:.875rem; }
.logo-slot { display:inline-block; border:1px solid var(--rule); padding:.25rem .6rem; margin-bottom:.75rem; } .rank-nav { margin:1.5rem 0; }
.method { max-width:78ch; } .share { width:100%; max-width:45rem; height:auto; border:1px solid var(--rule); }
@media(max-width:40rem) { header,main,footer { padding:1.2rem; } th,td { padding:.75rem .5rem; } nav { gap:1rem; } }
'''


def esc(value):
    return html.escape(str(value), quote=True)


def usd(value):
    return 'unavailable' if value is None else '${:,.2f}'.format(value)


def percent(value):
    return 'not measured' if value is None else '{:.1%}'.format(value)


def slug(anchor):
    return normalize(anchor['symbol']) or 'unnamed'


def external(url, text):
    return f'<a href="{esc(url)}" rel="noopener noreferrer">{esc(text)}</a>'


def explorer(kind, address, text=None):
    if not address or address == 'unknown':
        return 'unknown'
    return external('https://solscan.io/' + kind + '/' + quote(address, safe=''), text or address)


def creator_link(wallet):
    return explorer('account', wallet, wallet[:8] + '…' if wallet and wallet != 'unknown' else 'unknown')


def table(headers, rows, caption):
    return '<div class="table-scroll"><table><caption>' + esc(caption) + '</caption><thead><tr>' + ''.join(
        '<th scope="col">' + esc(title) + '</th>' for title in headers) + '</tr></thead><tbody>' + (
        ''.join('<tr>' + ''.join('<td>' + cell + '</td>' for cell in row) + '</tr>' for row in rows)
        or '<tr><td colspan="' + str(len(headers)) + '">No observations available.</td></tr>') + '</tbody></table></div>'


def page(title, body, snapshot, prefix=''):
    warnings = ''.join('<p class="notice warning">' + esc(warning) + '</p>' for warning in snapshot.get('warnings', []))
    demo = '<p class="notice warning"><strong>SYNTHETIC DEMO</strong> — invented data; no live findings.</p>' if snapshot.get('demo') else ''
    return f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="description" content="A daily census of same-symbol Solana tokens and repeat creator wallets.">
<title>{esc(title)} · Copycat Census</title><link rel="stylesheet" href="{prefix}style.css"></head>
<body><header><a class="brand" href="{prefix}index.html">Copycat Census</a>
<nav aria-label="Main"><a href="{prefix}index.html">Names</a><a href="{prefix}creators.html">Creators</a><a href="{prefix}method.html">Method</a></nav></header>
<main><p class="kicker">Solana / Daily census / {esc(snapshot['date'])}</p>{demo}{warnings}{body}</main>
<footer><a class="logo-slot" href="https://www.coingecko.com/en/api" aria-label="CoinGecko API — brand logo slot">CoinGecko · logo slot</a>
<div>Data provided by CoinGecko</div><div>On-chain data provided by GeckoTerminal</div>
<p>Data as of {esc(snapshot['as_of'])}. Same-symbol observations do not establish intent. <a href="{prefix}method.html">Read the method and limits.</a></p></footer></body></html>'''


def ranking(snapshot, order):
    anchors = snapshot['anchors']
    repeat = snapshot.get('repeat_creators', [])
    creator_counts = {anchor['symbol']: sum(anchor['symbol'] in row['anchors'] for row in repeat) for anchor in anchors}
    if order == 'stuck':
        ranked = sorted(anchors, key=lambda a: (-(a['summary']['stuck_buyer_usd'] or 0), slug(a)))
    elif order == 'creators':
        ranked = sorted(anchors, key=lambda a: (-creator_counts[a['symbol']], slug(a)))
    else:
        ranked = sorted(anchors, key=lambda a: (-a['summary']['copies'], slug(a)))
    rows = []
    for anchor in ranked:
        summary = anchor['summary']
        rows.append([f'<a href="names/{slug(anchor)}.html">${esc(anchor["symbol"])}</a>', str(summary['copies']),
                     str(summary['copies_7d']), esc(usd(summary['stuck_buyer_usd'])),
                     str(creator_counts[anchor['symbol']]),
                     f'{summary["measured_copies"]}/{summary["copies"]} complete', esc(anchor['search_status'])])
    if repeat:
        top = repeat[0]
        lead = (f'{creator_link(top["creator"])} is the resolved creator for '
                f'<strong>{top["copies"]} observed copies across {top["names"]} names</strong>. '
                '<a href="creators.html">Inspect the overlap.</a>')
    else:
        lead = 'No repeat creator observed in the available creator data. Unknown creators remain unresolved.'
    return '<h1>One name.<br>How many tokens?</h1><p class="dek">I count same-symbol Solana tokens outside CoinGecko’s main list, then trace the wallets behind them.</p>' + (
        '<p class="lead">' + lead + '</p><h2>The names in circulation</h2>'
        '<nav class="rank-nav" aria-label="Rank names"><a href="index.html">By copies</a>'
        '<a href="rank-stuck.html">By stuck USD</a><a href="rank-creators.html">By repeat creators</a></nav>') + table(
        ['Name', 'Copies observed', 'Launched in 7 days', 'Stuck USD / first 48 h', 'Repeat creators', 'Trade coverage', 'Search'], rows,
        'Exact symbol matches only. USD totals include complete, mature windows; unknown totals are unavailable.') + (
        '<p class="muted">Counts are bounded by pool-search coverage. Near matches and official tokens are excluded. '
        'Stuck USD is buy-side exposure for no-sell wallets within the window, not established economic loss.</p>')


def name_page(anchor, snapshot):
    summary = anchor['summary']
    rows = []
    for candidate in anchor['candidates']:
        if candidate['classification'] != 'copy':
            continue
        metric = candidate.get('metrics', {})
        wallet = metric.get('creator', 'unknown')
        known = metric.get('window_complete') or metric.get('buys', 0) + metric.get('sells', 0) > 0
        flag = metric.get('no_sells_seen_48h')
        flag_text = '<span class="flag">no sells seen in the first 48 h</span>' if flag else 'No signal' if flag is False else 'unknown'
        pool = external('https://www.geckoterminal.com/solana/pools/' + quote(candidate['pool'], safe=''), 'Pool')
        rows.append([explorer('token', candidate['mint'], candidate['mint'][:10] + '…') + '<br>' + pool,
                     esc(candidate.get('launch_time') or 'unknown'), str(metric.get('buyers', 0)) if known else 'unknown',
                     esc(usd(metric.get('stuck_buyer_usd'))), flag_text, creator_link(wallet),
                     esc(metric.get('coverage', 'not_fetched')) + '<br><span class="small">' +
                     esc(candidate.get('creator_status', 'creator not fetched')) + '</span>'])
    daily = [[esc(day), str(count)] for day, count in summary['copies_by_day'].items()]
    others = [row for row in anchor['candidates'] if row['classification'] != 'copy']
    other_rows = [[esc(row['symbol']), explorer('token', row['mint']), esc(row['match']), esc(row['classification']),
                   esc(row.get('official_reason') or 'symbol contains anchor')] for row in others]
    card = '../cards/' + slug(anchor) + '.svg'
    return (f'<h1>${esc(anchor["symbol"])}</h1><p class="dek">{summary["copies"]} exact-symbol copies observed; '
            f'{summary["copies_7d"]} launched in the last 7 days. {esc(usd(summary["stuck_buyer_usd"]))} stuck USD '
            f'across {summary["measured_copies"]} complete first-48-hour windows.</p>'
            f'<p class="muted">Search: {esc(anchor["search_status"])} / {anchor["search_pages"]} pages. '
            'Launch means earliest pool observed, not verified mint creation. Buyers and buy-only flags exclude the resolved creator.</p>' +
            table(['Copy / links', 'Observed launch UTC', 'Buyers', 'Stuck USD', 'No sells seen in the first 48 h¹', 'Creator', 'Coverage'], rows,
                  'Each mint appears once, even when several pools are returned.') +
            '<p class="small">¹ At least 5 buys and zero sells by non-creator wallets in a complete 48-hour window. '
            'A buy-only observation does not prove that selling is impossible. Unknown creator or incomplete window: unknown flag.</p>' +
            '<h2>Launches by day</h2>' + table(['UTC day', 'Observed copies'], daily, 'Earliest pool dates in this search snapshot.') +
            '<h2>Separate from headline counts</h2>' + table(['Symbol', 'Mint', 'Match', 'Classification', 'Reason'], other_rows,
                  'Official and near matches are retained for inspection.') +
            f'<h2>Share this name</h2><p><a href="{card}" download>Download the SVG card</a></p>'
            f'<img class="share" src="{card}" alt="${esc(anchor["symbol"])}: {summary["copies_7d"]} observed copies in 7 days; '
            f'{esc(usd(summary["stuck_buyer_usd_7d"]))} stuck USD. See coverage in the card.">')


def creators_page(snapshot):
    rows = []
    for row in snapshot.get('repeat_creators', []):
        links = ', '.join(f'<a href="names/{normalize(name)}.html">${esc(name)}</a>' for name in row['anchors'])
        mint_links = '<br>'.join(explorer('token', mint, mint[:10] + '…') for mint in row['mints'])
        rows.append([explorer('account', row['creator']), str(row['names']), str(row['copies']), links, mint_links])
    return ('<h1>The wallets behind several names</h1><p class="dek">The lead finding is overlap: one creator behind '
            'same-symbol copies of multiple trending names.</p>' +
            table(['Creator', 'Distinct names', 'Distinct mints', 'Names', 'Copies'], rows,
                  'Only resolved creators attached to copies of at least two distinct names.') +
            '<p class="muted">A fee payer can be a launch service, shared infrastructure or sponsor. This is a relationship to inspect, '
            'not proof of common ownership or intent. Capped, unavailable or unsupported transaction history is unknown.</p>')


def method_page(snapshot):
    validation = snapshot.get('validation', {})
    rows = [[label, esc(value)] for label, value in [
        ('Precision', percent(validation.get('precision'))), ('Recall on labelled retrieved pairs', percent(validation.get('recall'))),
        ('Scored pairs', validation.get('labelled', 0)), ('True positives / false positives', f'{validation.get("tp", 0)} / {validation.get("fp", 0)}'),
        ('False negatives / true negatives', f'{validation.get("fn", 0)} / {validation.get("tn", 0)}'),
        ('Unsure / labelled but not retrieved', f'{validation.get("unsure", 0)} / {validation.get("unobserved", 0)}')]]
    coverage = snapshot.get('coverage', {})
    return ('<div class="method"><h1>How I count a copy</h1>'
            '<p class="dek">A reproducible symbol census with visible gaps. A “copy” here means an unlisted exact-symbol match; '
            'it does not establish affiliation, intent or wrongdoing.</p>'
            '<h2>Selection and official tokens</h2><ol>'
            '<li>I combine CoinGecko trending searches with the included base tokens of Solana trending pools, in that order. '
            'I merge normalized symbols, keep CoinGecko identities, then select the requested number of names.</li>'
            '<li>I lowercase symbols and remove everything outside ASCII a–z and 0–9. I skip this fixed list of majors and stablecoins: '
            '<code>' + esc(', '.join(sorted(SKIP_SYMBOLS))) + '</code>.</li>'
            '<li>I search Solana pools for each symbol, using included base-token metadata. An exact normalized symbol match is a candidate. '
            'A symbol containing the anchor is a near match, kept separately. Other symbols are excluded. Pools are deduplicated by mint.</li>'
            '<li>A mint on the daily CoinGecko coins list under the solana platform, or an anchor coin’s own identified Solana address, '
            'is official. Hand-reviewed <code>labels/known_official.csv</code> entries override the rule. '
            'An unlisted trending pool alone does not certify its token. Token-info CoinGecko IDs are retained for review.</li></ol>'
            '<h2>Time, buyers and stuck USD</h2><p>Launch is the earliest pool creation time found for a mint in this bounded search. '
            'It can follow the true mint creation. I fetch token trades from this proxy through 48 hours later, clamping the end to the snapshot time, '
            'then follow cursor pages. I exclude anomalous rows, deduplicate trade IDs and use token addresses to determine buy/sell direction, falling back to kind when absent.</p>'
            '<p>Wallets are trade <code>tx_from_address</code> values. I exclude the resolved creator, count buy/sell trades, and identify '
            'wallets that bought and never sold within the window. Any sell removes that wallet from the stuck set, even a partial sell. '
            'Stuck USD sums those wallets’ reported buy volumes; unknown buy volumes are omitted and make the amount a lower bound.</p>'
            '<p>This is a lower-bound loss <em>proxy</em> within the observed window, not a guaranteed lower bound on economic losses. '
            'Holdings can retain value, move by transfer, sell later or trade outside API coverage. I report exposure rather than proven loss. '
            'The no-sell wallet count is an upper bound on “victims”: creator-run wallets and bots can look like independent buyers. '
            'Creator exclusion only removes the resolved creator, not linked wallets. Raw buyer in/out churn is not a loss metric.</p>'
            '<p>Only mature, fully paginated windows with valid trade timestamps, wallets and directions contribute to headline USD totals. '
            'For empty first pages, young tokens, page caps, errors or missing launch dates, totals are unavailable; provisional row counts may be shown. '
            'Missing USD counts are shown below. An unavailable creator cannot be excluded. No-sell status and the no-sells flag require '
            'complete trade observations; a no-sells flag additionally requires a known creator, at least 5 non-creator buys and zero sells. '
            'It is an observation, not a test of sellability.</p>'
            '<h2>Creator evidence</h2><p>I page <code>getSignaturesForAddress</code> to the oldest available successful transaction, '
            'then call <code>getTransaction</code> with <code>maxSupportedTransactionVersion: 1</code>. Its first account is the fee payer. For pump.fun mints, the bonding-curve creator takes precedence. '
            'The creation signature is unknown at the signature-page cap; RPC errors, null results and unsupported versions are retried and then unknown. '
            'A short history page can still reflect a provider’s archival limit. It does not prove the transaction initialized the mint.</p>'
            '<p>Repeat creators are resolved creators behind copy mints of two or more distinct anchor symbols. Counts deduplicate mints '
            'and names. Wallets with at least 500 transactions/day are reported separately as high-volume launchers, likely services.</p>'
            '<h2>Hand-label audit</h2>' + table(['Measure', 'Result'], rows, 'Blank labels and unsure labels are not scored.') +
            '<p>Precision = TP / (TP + FP); recall = TP / (TP + FN). I treat copy as positive, official and namesake as negative. '
            'A hand-labelled copy classified near is a false negative. Pairs absent from the retrieved candidate set are counted separately. '
            'This measures the auto rule on labelled, retrieved pairs, not discovery recall over Solana. The audit is not claimed to be held out '
            'from official-token overrides. With no labels, precision and recall are “not measured”.</p>'
            '<h2>Coverage and reproducibility</h2><p>Data date: ' + esc(snapshot['as_of']) + '. Run status: ' + esc(snapshot['status']) +
            '. Requested anchors: ' + esc(coverage.get('requested_anchors', 'unknown')) +
            '; search pages/name: ' + esc(coverage.get('search_page_limit', 'unknown')) +
            '; trade pages/mint: ' + esc(coverage.get('trade_page_limit', 'unknown')) +
            '; signature pages/mint: ' + esc(coverage.get('signature_page_limit', 'unknown')) + ' (1,000 signatures/page).</p>'
            '<p>Search results and trending selection change daily. Counts are observed minima for this snapshot, not the total number of tokens '
            'or daily changes in a fixed universe. “7 days” uses earliest observed pool dates in the seven days before the snapshot; all-time '
            'counts mean all dates retrieved by the search. Cards use the same seven-day cohort for copies and USD; recent incomplete windows '
            'are omitted from USD and coverage is printed. Dollar ranks use all observed copies with complete windows.</p>'
            '<p>CoinGecko requests are paced at up to 4/s and RPC at up to 2/s within one fetch process; run one daily job. '
            '429/5xx and transport errors use bounded retries. The default 6,000-call CoinGecko daily ledger counts all attempts across runs '
            'sharing the cache. Responses are cached by URL/body hash for the UTC day; the coins list is fetched once per day on a successful run. '
            'Snapshots contain only derived fields; cache responses stay private and gitignored. API historical availability and transaction '
            'archives depend on the plan and provider. Trades may miss venues, wallets may be routers, and reported USD can be anomalous.</p>' +
            coverage_table(snapshot) + '<p>CLI: <code>python3 -m census.labels --snapshot data/snapshots/YYYY-MM-DD</code>; '
            'fill in <code>labels/pairs.csv</code>, then render again. Publish the CSV with the findings for inspection.</p></div>')


def coverage_table(snapshot):
    copies = [row for anchor in snapshot['anchors'] for row in anchor['candidates'] if row['classification'] == 'copy']
    unknown = sum(row.get('metrics', {}).get('creator', 'unknown') == 'unknown' for row in copies)
    missing = sum(row.get('metrics', {}).get('missing_buy_usd', 0) for row in copies)
    unfinished = sum(not row.get('metrics', {}).get('window_complete', False) for row in copies)
    return table(['Coverage measure', 'Count'], [['Copy mints observed', str(len(copies))],
                 ['Incomplete trade windows', str(unfinished)], ['Unknown creators', str(unknown)],
                 ['Buys missing a valid USD amount', str(missing)]], 'Missing observations are distinct from zero activity.')


def share_card(anchor, snapshot):
    summary = anchor['summary']
    title = '$' + anchor['symbol'][:24]
    demo = 'SYNTHETIC DEMO / ' if snapshot.get('demo') else ''
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="630" viewBox="0 0 1200 630" role="img" aria-labelledby="title desc">
<title id="title">{esc(demo + title)}: {summary['copies_7d']} copies in 7 days, {esc(usd(summary['stuck_buyer_usd_7d']))} stuck</title>
<desc id="desc">Observed minima. Complete first-48-hour windows only. Exposure, not proven losses. Data as of {esc(snapshot['as_of'])}.</desc>
<rect width="1200" height="630" fill="#f8f6f0"/>
<g fill="#24231f"><text x="64" y="65" font-family="Arial,sans-serif" font-size="22">{esc(demo)}COPYCAT CENSUS / SOLANA / {esc(snapshot['date'])}</text>
<path d="M64 92H1136" stroke="#c9c4b8"/>
<text x="64" y="185" font-family="Georgia,serif" font-size="64">{esc(title)}</text>
<text x="64" y="285" font-family="Georgia,serif" font-size="68">{summary['copies_7d']} copies in 7 days</text>
<text x="64" y="365" font-family="Georgia,serif" font-size="58">{esc(usd(summary['stuck_buyer_usd_7d']))} stuck</text>
<text x="64" y="425" font-family="Arial,sans-serif" font-size="22">USD: {summary['measured_copies_7d']}/{summary['copies_7d']} complete first-48-hour windows.</text>
<text x="64" y="462" font-family="Arial,sans-serif" font-size="22">Observed minima. Exposure, not proven losses. Creator = fee-payer proxy.</text>
<path d="M64 495H1136" stroke="#c9c4b8"/>
<a href="https://www.coingecko.com/en/api"><text x="64" y="540" font-family="Arial,sans-serif" font-size="20">CoinGecko · logo slot / Data provided by CoinGecko</text></a>
<text x="64" y="578" font-family="Arial,sans-serif" font-size="20">On-chain data provided by GeckoTerminal</text></g></svg>'''


def render(snapshot, out):
    out = Path(out)
    (out / 'names').mkdir(parents=True, exist_ok=True)
    (out / 'cards').mkdir(exist_ok=True)
    (out / 'style.css').write_text(CSS, encoding='utf-8')
    for order, filename in [('copies', 'index.html'), ('stuck', 'rank-stuck.html'), ('creators', 'rank-creators.html')]:
        (out / filename).write_text(page('Names', ranking(snapshot, order), snapshot), encoding='utf-8')
    (out / 'creators.html').write_text(page('Repeat creators', creators_page(snapshot), snapshot), encoding='utf-8')
    (out / 'method.html').write_text(page('Method', method_page(snapshot), snapshot), encoding='utf-8')
    for anchor in snapshot['anchors']:
        (out / 'names' / (slug(anchor) + '.html')).write_text(page('$' + anchor['symbol'], name_page(anchor, snapshot), snapshot, '../'), encoding='utf-8')
        (out / 'cards' / (slug(anchor) + '.svg')).write_text(share_card(anchor, snapshot), encoding='utf-8')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--snapshot', type=Path, required=True)
    parser.add_argument('--out', type=Path, default=Path('site'))
    parser.add_argument('--pairs', type=Path, default=Path('labels/pairs.csv'))
    args = parser.parse_args(argv)
    snapshot = json.loads((args.snapshot / 'snapshot.json').read_text(encoding='utf-8'))
    # Re-render after hand labelling without another network request.
    if args.pairs.exists():
        snapshot['validation'] = evaluate(snapshot['anchors'], read_pairs(args.pairs))
    render(snapshot, args.out)
    print('Static HTML and SVG written.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
