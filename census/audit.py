"""Draw blind review cases and score an independent review, without network access."""

import argparse
import json
import random
from collections import Counter
from datetime import timedelta
from pathlib import Path

from .common import parse_time
from .editorial import nav
from .derived import number, read_csv, write_csv
from .feed import LABELS, ids, read

CASE_FIELDS = ['case_id', 'mint', 'symbol', 'coin_name', 'coingecko_id', 'token_name', 'launch_date',
               'token_website', 'token_x', 'token_telegram', 'coin_website', 'coin_x', 'coin_telegram']
DEFINITIONS = {
    'official': "The coin's own token on Solana, including a known bridge or wrapper.",
    'copy': "Not official; uses the coin's ticker and a name that refers to the coin.",
    'namesake': "Not official; shares the ticker but the name refers to another project or predates the coin.",
    'derivative': 'Refers to the coin under a different ticker; reported, never scored.',
    'unsure': 'The evidence does not settle it; reported, never scored.'}
STRATA = [('lookalike', 20), ('ticker_share', 20), ('coin_links', 15), ('older_30d', 10), ('largest_usd', 10), ('official', 10)]


def draw(derived, seed, out, official=LABELS / 'official_mints.csv', pairs=LABELS / 'pairs.csv'):
    derived, out = Path(derived), Path(out)
    copies = read_csv(derived / 'copies.csv', ('mint', 'anchor', 'tier', 'snapshot_date'))
    anchors = read_csv(derived / 'anchors.csv', ('symbol', 'name'))
    links = read(derived / 'coin_links.csv', ('mint', 'anchor', 'matched'))
    negatives = read_csv(official, ('anchor', 'mint', 'coingecko_ids'))
    pair_labels = {(r['anchor'], r['mint']): r['label'] for r in read(pairs, ('anchor', 'mint', 'label'))}
    dates = {row['snapshot_date'] for row in copies}
    if len(dates) != 1:
        raise ValueError('Audit needs one dated snapshot.')
    day = dates.pop()
    cutoff = parse_time(day + 'T00:00:00Z') - timedelta(days=30)
    metadata = {row['symbol']: row for row in anchors}
    coin_ids = ids(anchors, [*links, *negatives])
    token_links = {row['mint']: row for row in links}
    coin_links = {}
    for row in links:
        known = coin_links.setdefault(row['anchor'], {})
        for kind in ('website', 'x', 'telegram'):
            if row.get(kind):
                known.setdefault(kind, set()).add(row[kind])
    rng, selected, used, counts = random.Random(seed), [], set(), {}
    for stratum, count in STRATA:
        if stratum == 'official':
            eligible = negatives[:]
        else:
            eligible = [r for r in copies if (
                r['tier'] == stratum if stratum in ('lookalike', 'ticker_share') else
                bool(r.get('coin_link_match') and r['coin_link_match'] != 'none') if stratum == 'coin_links' else
                bool(parse_time(r.get('launch_time')) and parse_time(r['launch_time']) < cutoff) if stratum == 'older_30d' else
                number(r.get('stuck_buyer_usd')) is not None)]
        eligible.sort(key=lambda r: (r['mint'], r['anchor']))
        if stratum == 'largest_usd':
            eligible.sort(key=lambda r: -(number(r.get('stuck_buyer_usd')) or 0))
            chosen = eligible[:count]
        else:
            chosen = rng.sample(eligible, min(count, len(eligible)))
        counts[stratum] = 0
        for row in chosen:
            if row['mint'] in used:
                continue
            selected.append((row, stratum))
            used.add(row['mint'])
            counts[stratum] += 1
    rng.shuffle(selected)
    cases, key = [], []
    for index, (row, stratum) in enumerate(selected, 1):
        case_id = f'C{index:03}'
        symbol = row['anchor']
        info = metadata.get(symbol, {})
        known = token_links.get(row['mint'], {})
        case = dict.fromkeys(CASE_FIELDS, '')
        case.update(case_id=case_id, mint=row['mint'], symbol=symbol, coin_name=info.get('name') or symbol,
                    coingecko_id=next(iter(coin_ids.get(symbol, [])), ''),
                    token_name=row['anchor'] if stratum == 'official' else row.get('token_name') or '',
                    launch_date=(row.get('launch_time') or '')[:10])
        for kind in ('website', 'x', 'telegram'):
            case['token_' + kind] = known.get(kind) or ''
            case['coin_' + kind] = ';'.join(sorted(coin_links.get(symbol, {}).get(kind, [])))
        label = 'official' if stratum == 'official' else 'copy' if row['tier'] == 'lookalike' else (
            'copy' if pair_labels.get((symbol, row['mint'])) == 'copy' else
            'namesake' if (symbol, row['mint']) in pair_labels else 'ticker_share')
        cases.append(case)
        key.append(dict(case_id=case_id, our_label=label, stratum=stratum))
    write_csv(out / 'cases.csv', CASE_FIELDS, cases)
    write_csv(out / 'key.csv', ['case_id', 'our_label', 'stratum'], key)
    manifest = {'seed': seed, 'snapshot_date': day, 'n': len(cases), 'strata': counts,
                'requested': dict(STRATA), 'link_evidence': 'Only matched hosts and handles are retained in derived tables; blanks are unknown.'}
    (out / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    return manifest


def read_cases(path):
    # Never ship extra columns from the private key or later local annotations.
    return [{field: row[field] for field in CASE_FIELDS} for row in read_csv(path, CASE_FIELDS)]


SITE_SCRIPT = '<script src="assets/site.js" defer></script>'


def review_page(cases, site=True, pages=()):
    buttons = ''.join(f'<label class="audit-choice"><button type="button" data-label="{label}" aria-pressed="false">{label.capitalize()}</button>'
                      f'<span>{definition}</span></label>' for label, definition in DEFINITIONS.items())
    icon = ('<link rel="icon" type="image/svg+xml" href="assets/favicon.svg">' if site else
            '<link rel="icon" type="image/svg+xml" href="data:image/svg+xml,%3Csvg xmlns=%27http://www.w3.org/2000/svg%27 viewBox=%270 0 32 32%27 fill=%27none%27%3E%3Crect x=%271%27 y=%271%27 width=%2730%27 height=%2730%27 rx=%278%27 fill=%27%230e0e0c%27/%3E%3Ccircle cx=%2712.5%27 cy=%2716%27 r=%277%27 stroke=%27%23f7f6f2%27 stroke-width=%272.2%27/%3E%3Ccircle cx=%2719.5%27 cy=%2716%27 r=%277%27 fill=%27%23f7f6f2%27 fill-opacity=%270.92%27/%3E%3C/svg%3E">')
    return f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow"><title>Independent review · Copycat Census</title>
{icon}<link rel="stylesheet" href="assets/style.css"><script src="assets/audit.js" defer></script>{SITE_SCRIPT if site else ''}</head>
<body class="audit">{nav('', 'Audit', pages).replace('class="nav"', 'class="nav solid"', 1) if site else ''}<header class="audit-head"><span>Copycat Census · independent review</span><span id="progress" aria-live="polite">0 of {len(cases)}</span></header>
<main><p class="notice">Use the evidence to choose one label. I publish counts as observed candidates; names and links do not establish intent.</p>
<p class="meta">The tables retain matching hosts and handles only. Other listed links were not retained; a blank means unknown. A launch date is the earliest pool found.</p>
<section id="audit-case" aria-live="polite"><h1 id="case-title">Loading cases</h1><p id="case-id" class="meta"></p><dl id="case-facts"></dl>
<div class="table-scroll"><table><caption>Listed links · matching values only</caption><thead><tr><th>Link</th><th>Token lists</th><th>Coin's own</th></tr></thead><tbody id="case-links"></tbody></table></div></section>
<fieldset class="audit-labels"><legend>Your label</legend>{buttons}</fieldset>
<label for="audit-note">Note and evidence URL</label><textarea id="audit-note" rows="2"></textarea>
<p id="audit-status" class="meta" role="status">Answers stay in this browser.</p>
<div class="audit-controls"><button id="audit-prev" type="button">Previous</button><button id="audit-next" type="button">Next</button><button id="audit-download" type="button">Download CSV</button></div>
<noscript>JavaScript is required to save answers and download the review.</noscript></main>
<footer>Data provided by <a href="https://www.coingecko.com/en/api">CoinGecko</a> · On-chain data provided by <a href="https://www.geckoterminal.com">GeckoTerminal</a>; derived counts only. Counts are observed candidates. · <a href="https://github.com/kartsan03/copycat-census" rel="noopener noreferrer">Source on GitHub</a> · <a href="https://youtu.be/KYPdUagkI2M" rel="noopener noreferrer">Watch the 81-second film</a></footer></body></html>'''


def agrees(row):
    """A ticker share only claims "same ticker, not the coin's own token", so copy or namesake both confirm it."""
    return row['label'] == row['our_label'] or (row['our_label'] == 'ticker_share' and row['label'] in ('copy', 'namesake'))


def score(key, review):
    keys = read_csv(key, ('case_id', 'our_label', 'stratum'))
    reviews = read_csv(review, ('case_id', 'label', 'note'))
    known = {row['case_id']: row for row in keys}
    if len(known) != len(keys):
        raise ValueError('Duplicate case in key.')
    answers, seen = [], set()
    for row in reviews:
        if row['case_id'] not in known or row['case_id'] in seen:
            raise ValueError('Unknown or duplicate reviewed case.')
        seen.add(row['case_id'])
        if not row['label']:
            continue
        if row['label'] not in DEFINITIONS:
            raise ValueError('Unknown review label.')
        answers.append({**row, 'our_label': known[row['case_id']]['our_label']})
    unscored = [r for r in answers if r['label'] in ('unsure', 'derivative')]
    scored = [r for r in answers if r['label'] not in ('unsure', 'derivative')]
    n = len(scored)
    ours = Counter(r['our_label'] for r in scored)
    agreed = sum(agrees(r) for r in scored)
    # Kappa on the one question every case answers: is this the coin's own token?
    side = lambda label: 'official' if label == 'official' else 'not official'
    sides_ours, sides_theirs = Counter(side(r['our_label']) for r in scored), Counter(side(r['label']) for r in scored)
    observed = sum(side(r['our_label']) == side(r['label']) for r in scored) / n if n else None
    expected = sum(count * sides_theirs[label] for label, count in sides_ours.items()) / (n * n) if n else None
    result = {'n_cases': len(keys), 'n_reviewed': len(answers), 'n_scored': n,
              'percent_agreement': 100 * agreed / n if n else None,
              'identity_agreement': 100 * observed if n else None,
              'identity_kappa': (observed - expected) / (1 - expected) if n and expected < 1 else None,
              'per_class_precision': {label: {'n': ours[label],
                                            'agreed': sum(agrees(r) for r in scored if r['our_label'] == label),
                                            'precision': sum(agrees(r) for r in scored if r['our_label'] == label) / ours[label]
                                            if ours[label] else None} for label in sorted({r['our_label'] for r in keys})},
              'official_as_copy': sum(r['our_label'] == 'official' and r['label'] == 'copy' for r in scored),
              'our_copy_as_official': sum(r['our_label'] == 'copy' and r['label'] == 'official' for r in scored),
              'excluded': {label: sum(r['label'] == label for r in unscored) for label in ('unsure', 'derivative')},
              'unscored': unscored, 'disagreements': [r for r in scored if not agrees(r)]}
    manifest = Path(key).with_name('manifest.json')
    result['sample'] = json.loads(manifest.read_text()) if manifest.exists() else {}
    return result


def markdown(result=None, sample=None):
    result, sample = result or {}, sample or (result or {}).get('sample', {})
    def show(value):
        return 'pending' if value is None else str(value)
    def cell(value):
        return str(value).replace('|', '\\|').replace('\r', ' ').replace('\n', ' ').replace('<', '&lt;').replace('>', '&gt;')
    strata = sample.get('strata', dict(STRATA))
    lines = ['# Audit of 85 seeded cases', '', '<!-- registry:start -->', '<!-- registry:end -->', '',
             '## Blind human review', '',
             'Not done: no person outside the build has reviewed these cases. The tools below stay ready for one.', '',
             f"I drew {sample.get('n', 'up to 85')} cases from the {sample.get('snapshot_date', 'dated')} derived tables with seed {sample.get('seed', 1205)}.",
             'I draw each stratum, keep each mint once under its first stratum, and shuffle the cases with the same seed.',
             'Strata can overlap, so the final counts can be smaller than the requested draws. This is a fixed sample, not a population estimate.', '',
             '| Stratum | Cases |', '| --- | --- |']
    lines += [f'| {name} | {count} |' for name, count in strata.items()]
    lines += ['', 'The reviewer sees cases.csv through audit.html. I keep key.csv and manifest.json off the site; key.csv is in the',
              'repository for the registry check above, so a blind review needs a fresh draw with another seed.',
              'Only matched hosts and handles survive in the derived tables. Blanks are unknown, including other token links and dates not retained for listed mints.',
              'Discovery coverage is separate from agreement within this retrieved sample. Counts are observed candidates.', '',
              '## Rubric', '', 'The full evidence order is in [RUBRIC.md](../labels/RUBRIC.md).', '']
    lines += [f'- **{label}**: {definition}' for label, definition in DEFINITIONS.items()]
    lines += ['', 'An unlabelled ticker share stays a separate class in my key. It is not assumed to be a copy: it claims only',
              "that the token shares the ticker and is not the coin's own, so a reviewer's copy or namesake confirms it.", '',
              '## Results', '', '| Measure | Result |', '| --- | --- |',
              f"| Reviewed | {show(result.get('n_reviewed'))} |", f"| Scored | {show(result.get('n_scored'))} |",
              f"| Agreement (%) | {show(result.get('percent_agreement'))} |",
              f"| Own token or not: agreement (%) | {show(result.get('identity_agreement'))} |",
              f"| Own token or not: Cohen's kappa | {show(result.get('identity_kappa'))} |",
              f"| Known official cases labelled copy by reviewer | {show(result.get('official_as_copy'))} |",
              f"| My copy labels reviewed as official | {show(result.get('our_copy_as_official'))} |", '',
              '| My class | Scored n | Agreed | Precision |', '| --- | --- | --- | --- |']
    lines += [f"| {label} | {row['n']} | {row['agreed']} | {show(row['precision'])} |"
              for label, row in result.get('per_class_precision', {}).items()]
    lines += ['', 'Precision uses my class as the denominator and the reviewer as the comparison. Unsure and derivative answers are reported, never scored.',
              'Kappa is undefined when there are no scored cases or expected agreement is one.', '', '## Disagreements', '',
              '| Case | My label | Review | Note |', '| --- | --- | --- | --- |']
    lines += ['| ' + ' | '.join(cell(r[k]) for k in ('case_id', 'our_label', 'label', 'note')) + ' |'
              for r in result.get('disagreements', [])]
    lines += ['', '## Unscored answers', '', '| Case | Review | Note |', '| --- | --- | --- |']
    lines += ['| ' + ' | '.join(cell(r[k]) for k in ('case_id', 'label', 'note')) + ' |' for r in result.get('unscored', [])]
    lines += ['', '## Corrections', '', 'I put each confirmed error in labels/corrections.csv with the old value, new value, reason, source and date.',
              'The next feed applies it and publishes it in its delta. A confirmed non-copy is removed with a reason.',
              'A disagreement alone does not change a label; I record the evidence that settles it.', '',
              'Run `python3 -m census.audit score --key labels/audit_1205/key.csv --review review.csv --out labels/audit_1205/result.json` to fill these tables.', '']
    return '\n'.join(lines)


def standalone(cases):
    """The review page as one file (styles, script and cases inline) that a reviewer opens from disk, no site access."""
    from .render import CSS
    script = (Path(__file__).with_name('static') / 'audit.js').read_text(encoding='utf-8')
    data = json.dumps(cases, ensure_ascii=True).replace('</', '<\\/')
    html = review_page(cases, site=False).replace('<link rel="stylesheet" href="assets/style.css"><script src="assets/audit.js" defer></script>',
                                      f'<style>{CSS}</style>')
    return html.replace('</body></html>', f'<script type="application/json" id="audit-data">{data}</script><script>{script}</script></body></html>')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    draw_parser = sub.add_parser('draw')
    draw_parser.add_argument('--derived', type=Path, default=Path('data/derived'))
    draw_parser.add_argument('--seed', type=int, default=1205)
    draw_parser.add_argument('--out', type=Path, default=LABELS / 'audit_1205')
    draw_parser.add_argument('--official', type=Path, default=LABELS / 'official_mints.csv')
    draw_parser.add_argument('--pairs', type=Path, default=LABELS / 'pairs.csv')
    page_parser = sub.add_parser('page')
    page_parser.add_argument('--cases', type=Path, default=LABELS / 'audit_1205/cases.csv')
    page_parser.add_argument('--out', type=Path, required=True)
    score_parser = sub.add_parser('score')
    score_parser.add_argument('--key', type=Path, required=True)
    score_parser.add_argument('--review', type=Path, required=True)
    score_parser.add_argument('--out', type=Path, required=True)
    score_parser.add_argument('--markdown', type=Path, default=LABELS.parent / 'docs/AUDIT.md')
    args = parser.parse_args(argv)
    try:
        if args.command == 'page':
            args.out.write_text(standalone(read_cases(args.cases)), encoding='utf-8')
            print(f'Wrote {args.out}: one file, {len(read_cases(args.cases))} cases, no labels of mine.')
        elif args.command == 'draw':
            manifest = draw(args.derived, args.seed, args.out, args.official, args.pairs)
            print(f"Drew {manifest['n']} blind cases with seed {args.seed}.")
        else:
            result = score(args.key, args.review)
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(json.dumps(result, indent=2) + '\n')
            args.markdown.parent.mkdir(parents=True, exist_ok=True)
            text = markdown(result)
            if args.markdown.exists() and '<!-- registry:start -->' in (old := args.markdown.read_text()):
                # Keep the automated registry section when the human review is scored.
                block = old.split('<!-- registry:start -->', 1)[1].split('<!-- registry:end -->', 1)[0]
                text = text.replace('<!-- registry:start -->\n<!-- registry:end -->', '<!-- registry:start -->' + block + '<!-- registry:end -->')
            args.markdown.write_text(text)
            print(f"Scored {result['n_scored']} of {result['n_reviewed']} reviewed cases.")
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f'Unable to {args.command} audit: {error}')
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
