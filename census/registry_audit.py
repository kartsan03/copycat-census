"""Automated cross-registry check of the seeded audit cases.

For each case it reads two registries live: CoinGecko's per-coin record (/coins/{id}: the coin's Solana addresses
and its own links) and Jupiter's token registry (the token's name, symbol, links and verified tag, read from the
chain). It labels each case from those reads alone, with fixed rules, and compares that label with mine. No person
reviewed these cases; the rules are below and in docs/AUDIT.md.
"""

import argparse
import csv
import json
import time
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path

from . import fetch as F
from .classify import BRIDGE_NAME, coin_link_values, copy_tier, normalize
from .common import iso, utcnow, write_json

ROOT = Path(__file__).resolve().parent.parent
JUPITER = 'https://lite-api.jup.ag/tokens/v2/search?query='
VERIFIED_TAGS = frozenset({'verified', 'strict'})
START, END = '<!-- registry:start -->', '<!-- registry:end -->'
COLUMNS = ['case_id', 'mint', 'symbol', 'coingecko_id', 'our_label', 'stratum', 'coingecko_lists_address',
           'jupiter_found', 'jupiter_verified', 'jupiter_symbol', 'jupiter_name', 'symbol_match', 'name_match',
           'coin_links_listed', 'auto_label', 'agrees', 'note']


def get_json(url, timeout=30):
    request = urllib.request.Request(url, headers={'Accept': 'application/json', 'User-Agent': 'Copycat-Census/0.1'})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read())


def jupiter(mints, get=get_json, batch=20, gap=1.0, sleep=time.sleep):
    """{mint: token} from Jupiter's token search, keyless, 20 mints per call. A mint missing from the answer has no
    Jupiter record; a batch that fails three times is returned in `unread`."""
    found, unread = {}, []
    for start in range(0, len(mints), batch):
        chunk = mints[start:start + batch]
        rows = None
        for attempt in range(3):
            try:
                rows = get(JUPITER + ','.join(chunk))
                break
            except (OSError, ValueError):
                sleep(gap * 5)
        if not isinstance(rows, list):
            unread += chunk
            continue
        for row in rows:
            if isinstance(row, dict) and row.get('id') in chunk:
                found[row['id']] = row
        sleep(gap)
    return found, unread


def coin_record(client, coin_id):
    """The coin's Solana addresses and own links from CoinGecko's /coins/{id}; None when the read fails."""
    try:
        response = client.cg('/coins/' + urllib.parse.quote(coin_id, safe=''), localization='false', tickers='false',
                             market_data='false', community_data='false', developer_data='false', sparkline='false')
    except F.FetchError:
        return None
    if not isinstance(response, dict) or response.get('id') != coin_id:
        return None
    addresses = {(response.get('platforms') or {}).get('solana'),
                 ((response.get('detail_platforms') or {}).get('solana') or {}).get('contract_address')}
    links = response.get('links') if isinstance(response.get('links'), dict) else {}
    return {'solana': sorted(a for a in addresses if isinstance(a, str) and a),
            'links': {'homepage': [u for u in links.get('homepage') or [] if isinstance(u, str) and u],
                      'twitter': links.get('twitter_screen_name') or None,
                      'telegram': links.get('telegram_channel_identifier') or None}}


def judge(case, coin, token):
    """The registry label of one case: official, copy, ticker_share or unsure (with the reason)."""
    anchor = {'symbol': case['symbol'], 'name': case.get('coin_name') or case['symbol']}
    listed = None if coin is None else case['mint'] in coin['solana']
    row = {'coingecko_lists_address': listed, 'jupiter_found': token is not None, 'jupiter_verified': None,
           'jupiter_symbol': '', 'jupiter_name': '', 'symbol_match': None, 'name_match': None, 'coin_links_listed': ''}
    links = None
    if token is not None:
        tags = set(token.get('tags') or [])
        row.update(jupiter_verified=bool(token.get('isVerified')) or bool(tags & VERIFIED_TAGS),
                   jupiter_symbol=str(token.get('symbol') or ''), jupiter_name=str(token.get('name') or ''))
        row['symbol_match'] = normalize(row['jupiter_symbol']) == normalize(case['symbol'])
        row['name_match'] = bool(row['jupiter_name']) and copy_tier(anchor, row['jupiter_name']) == 'lookalike'
        info = {'source': 'info', 'websites': [token['website']] if token.get('website') else [],
                'twitter_handle': token.get('twitter'), 'telegram_handle': token.get('telegram')}
        links = coin_link_values(info, [coin['links']] if coin else [])
        row['coin_links_listed'] = ';'.join(sorted(links)) if links else ''
    if listed:
        label, note = 'official', "CoinGecko lists this address for the coin"
    elif token is None:
        label, note = 'unsure', 'no Jupiter record'
    elif not row['jupiter_symbol'] and not row['jupiter_name']:
        label, note = 'unsure', 'Jupiter record has no name or symbol'
    elif row['jupiter_verified']:
        label, note = 'unsure', "Jupiter marks it verified, but it is not the coin's address on CoinGecko"
    elif BRIDGE_NAME.search(row['jupiter_name']):
        label, note = 'unsure', 'bridge or wrapper name: possibly derivative'
    elif row['name_match'] or links:
        label, note = 'copy', 'name refers to the coin' if row['name_match'] else 'lists the coin\'s own links'
    elif row['symbol_match']:
        label, note = 'ticker_share', 'same ticker, other name'
    else:
        label, note = 'unsure', 'name and ticker no longer match the coin'
    if listed is None and label != 'unsure':
        note += '; no CoinGecko record to check the address' if not case.get('coingecko_id') else '; CoinGecko read failed'
    return {**row, 'auto_label': label, 'note': note}


def agrees(ours, auto):
    """A ticker share claims only "same ticker, not the coin's own token", so a registry copy confirms it too."""
    return ours == auto or (ours == 'ticker_share' and auto == 'copy')


def kappa(pairs):
    n = len(pairs)
    if not n:
        return None
    observed = sum(a == b for a, b in pairs) / n
    left, right = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    expected = sum(left[k] * right[k] for k in set(left) | set(right)) / (n * n)
    return None if expected == 1 else round((observed - expected) / (1 - expected), 3)


def audit(cases, key, client, get=get_json, now=utcnow, sleep=time.sleep, hand=None):
    """hand: {mint: label} from labels/pairs.csv, to say which of my labels are hand labels when they disagree."""
    labels, hand = {row['case_id']: row for row in key}, hand or {}
    if set(labels) != {case['case_id'] for case in cases}:
        raise ValueError('Key and cases name different case IDs.')
    tokens, unread = jupiter([case['mint'] for case in cases], get=get, sleep=sleep)
    coins = {coin_id: coin_record(client, coin_id) for coin_id in sorted({c['coingecko_id'] for c in cases if c['coingecko_id']})}
    rows = []
    for case in cases:
        ours = labels[case['case_id']]
        coin = coins.get(case['coingecko_id']) if case['coingecko_id'] else None
        token = None if case['mint'] in unread else tokens.get(case['mint'])
        result = judge(case, coin, token)
        if case['mint'] in unread:
            result.update(auto_label='unsure', note='Jupiter read failed')
        scored = result['auto_label'] != 'unsure'
        agreed = agrees(ours['our_label'], result['auto_label']) if scored else None
        if agreed is False and hand.get(case['mint']) == ours['our_label']:
            result['note'] += '; my label is a hand label in labels/pairs.csv'
        rows.append({'case_id': case['case_id'], 'mint': case['mint'], 'symbol': case['symbol'],
                     'coingecko_id': case['coingecko_id'], 'our_label': ours['our_label'], 'stratum': ours['stratum'],
                     **result, 'agrees': agreed})
    return rows, summary(rows, now(), [c for c, record in coins.items() if record is None], unread)


def summary(rows, as_of, coin_failures=(), unread=()):
    scored = [r for r in rows if r['agrees'] is not None]
    checked = [r for r in rows if r['coingecko_lists_address'] is not None]
    sides = [(r['our_label'] == 'official', bool(r['coingecko_lists_address'])) for r in checked]
    controls = [r for r in rows if r['our_label'] == 'official']
    ours = [r for r in rows if r['our_label'] != 'official']
    by_class = {}
    for label in sorted({r['our_label'] for r in rows}):
        mine = [r for r in scored if r['our_label'] == label]
        by_class[label] = {'scored': len(mine), 'agreed': sum(r['agrees'] for r in mine),
                           'unscored': sum(r['our_label'] == label and r['agrees'] is None for r in rows)}
    return {
        'as_of': iso(as_of), 'cases': len(rows), 'scored': len(scored), 'agreed': sum(r['agrees'] for r in scored),
        'by_class': by_class,
        'own_token': {'checked': len(checked), 'agreed': sum(a == b for a, b in sides), 'kappa': kappa(sides),
                      'no_coingecko_record': sum(not r['coingecko_id'] for r in rows)},
        'controls': {'n': len(controls), 'listed_by_coingecko': sum(bool(r['coingecko_lists_address']) for r in controls),
                     'jupiter_verified': sum(bool(r['jupiter_verified']) for r in controls),
                     'not_called_copy': sum(r['auto_label'] != 'copy' for r in controls)},
        'mine_listed_by_coingecko': [r['case_id'] for r in ours if r['coingecko_lists_address']],
        'mine_verified_on_jupiter': [r['case_id'] for r in ours if r['jupiter_verified']],
        'unsure': Counter(r['note'].split(';')[0] for r in rows if r['auto_label'] == 'unsure'),
        'coingecko_read_failed': sorted(coin_failures), 'jupiter_read_failed': len(unread),
    }


def pct(part, whole):
    return f'{100 * part / whole:.1f}%' if whole else 'n/a'


def markdown(result, rows, artifact):
    s = result
    lines = [START, '## Automated registry check', '',
             f"Run {s['as_of'][:16].replace('T', ' ')} UTC over all {s['cases']} cases. No person reviewed them: each case is labelled "
             "from two registries read live, with fixed rules, and the label is compared with mine.", '',
             "- **CoinGecko** `/coins/{id}`: the coin's Solana addresses and its own website, X and Telegram.",
             "- **Jupiter** token registry (keyless): the token's name, symbol, links and verified tag, as read from the chain.", '',
             "Rules, in order: CoinGecko lists the address for the coin → official; no Jupiter record, Jupiter marks it "
             "verified, or a bridge or wrapper name → unsure; the name refers to the coin or the token lists the coin's own "
             "website, X or Telegram → copy; same ticker only → ticker share; neither → unsure. Unsure cases are reported, never scored.", '',
             '| Measure | Result |', '| --- | --- |',
             f"| Scored (registry label not unsure) | {s['scored']} of {s['cases']} |",
             f"| Agreement with my labels | {s['agreed']} of {s['scored']} ({pct(s['agreed'], s['scored'])}) |",
             f"| Own token or not, CoinGecko address check | {s['own_token']['agreed']} of {s['own_token']['checked']} "
             f"({pct(s['own_token']['agreed'], s['own_token']['checked'])}), Cohen's kappa {s['own_token']['kappa']} |",
             f"| Negative controls (coins' own tokens) CoinGecko still lists | {s['controls']['listed_by_coingecko']} of {s['controls']['n']} |",
             f"| Negative controls the registries call a copy | {s['controls']['n'] - s['controls']['not_called_copy']} of {s['controls']['n']} "
             f"(specificity {pct(s['controls']['not_called_copy'], s['controls']['n'])}) |",
             f"| My copies and ticker shares CoinGecko lists as the coin's own | {len(s['mine_listed_by_coingecko'])} |",
             f"| My copies and ticker shares Jupiter marks verified | {len(s['mine_verified_on_jupiter'])} |",
             f"| Cases with no CoinGecko record (pool memes; address not checkable there) | {s['own_token']['no_coingecko_record']} |", '',
             '| My class | Scored | Agreed | Unsure |', '| --- | --- | --- | --- |']
    lines += [f"| {label} | {v['scored']} | {v['agreed']} | {v['unscored']} |" for label, v in s['by_class'].items()]
    lines += ['', 'A ticker share claims only "same ticker, not the coin\'s own token", so a registry copy confirms it.', '']
    off = [r for r in rows if r['agrees'] is False]
    lines += ['### Disagreements', '']
    if off:
        lines += ['| Case | Mine | Registries | Why |', '| --- | --- | --- | --- |']
        lines += [f"| {r['case_id']} | {r['our_label']} | {r['auto_label']} | {r['note']} |" for r in off]
    else:
        lines += ['None.']
    edge = [r for r in rows if r['auto_label'] == 'unsure']
    lines += ['', '### Unsure (edge cases, not scored)', '']
    if edge:
        lines += ['| Case | Mine | Why |', '| --- | --- | --- |']
        lines += [f"| {r['case_id']} | {r['our_label']} | {r['note']} |" for r in edge]
    else:
        lines += ['None.']
    fixes = s['mine_listed_by_coingecko']
    lines += ['', '### Feed corrections', '',
              (f"{len(fixes)} case(s) CoinGecko now lists as the coin's own address went into labels/corrections.csv "
               f"as not a copy: {', '.join(fixes)}." if fixes else
               "None: CoinGecko lists none of my copies or ticker shares as the coin's own address."),
              '', f'Per-case rows: [{artifact}.csv]({artifact}.csv); summary: [{artifact}.json]({artifact}.json). '
              'Rerun: `python3 -m census.registry_audit` (reads the CoinGecko key from the environment).', END]
    return '\n'.join(lines) + '\n'


def splice(path, section):
    """Put the generated section between the registry markers, or right after the first heading."""
    text = path.read_text(encoding='utf-8') if path.exists() else '# Audit of 85 seeded cases\n'
    if START in text and END in text:
        head, rest = text.split(START, 1)
        return head + section.rstrip('\n') + rest.split(END, 1)[1]
    first, _, rest = text.partition('\n')
    return first + '\n\n' + section + ('\n' + rest.lstrip('\n') if rest.strip() else '')


def correct(path, rows, date):
    """Append a not-a-copy correction for each of my copies CoinGecko lists as the coin's own; skip ones already there."""
    existing = []
    if path.exists():
        with path.open(encoding='utf-8') as stream:
            existing = list(csv.DictReader(stream))
    seen = {(r['mint'], r['field']) for r in existing}
    added = [{'mint': r['mint'], 'field': 'tier', 'old': r['our_label'], 'new': 'not_a_copy',
              'reason': "CoinGecko lists this address as the coin's own", 'source': f"coingecko /coins/{r['coingecko_id']}",
              'date': date} for r in rows
             if r['our_label'] != 'official' and r['coingecko_lists_address'] and (r['mint'], 'tier') not in seen]
    if added:
        with path.open('w', encoding='utf-8', newline='') as stream:
            writer = csv.DictWriter(stream, ['mint', 'field', 'old', 'new', 'reason', 'source', 'date'])
            writer.writeheader()
            writer.writerows(existing + added)
    return added


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cases', type=Path, default=ROOT / 'labels/audit_1205/cases.csv')
    parser.add_argument('--key', type=Path, default=ROOT / 'labels/audit_1205/key.csv')
    parser.add_argument('--out', type=Path, default=None, help='artifact path without extension')
    parser.add_argument('--markdown', type=Path, default=ROOT / 'docs/AUDIT.md')
    parser.add_argument('--pairs', type=Path, default=ROOT / 'labels/pairs.csv')
    parser.add_argument('--corrections', type=Path, default=ROOT / 'labels/corrections.csv')
    parser.add_argument('--cache', type=Path, default=ROOT / 'data/cache')
    args = parser.parse_args(argv)
    try:
        with args.cases.open(encoding='utf-8') as stream:
            cases = list(csv.DictReader(stream))
        with args.key.open(encoding='utf-8') as stream:
            key = list(csv.DictReader(stream))
        with args.pairs.open(encoding='utf-8') as stream:
            hand = {row['mint']: row['label'] for row in csv.DictReader(stream)}
        rows, result = audit(cases, key, F.Client(cache=args.cache), hand=hand)
    except (OSError, ValueError, KeyError, F.FetchError) as error:
        print(f'Unable to run the registry check: {error}')
        return 1
    out = args.out or ROOT / f"docs/audit/registry_{result['as_of'][:10].replace('-', '')[4:]}"
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.with_suffix('.csv').open('w', encoding='utf-8', newline='') as stream:
        writer = csv.DictWriter(stream, COLUMNS)
        writer.writeheader()
        writer.writerows({k: ('' if r[k] is None else r[k]) for k in COLUMNS} for r in rows)
    write_json(out.with_suffix('.json'), result)
    added = correct(args.corrections, rows, result['as_of'][:10])
    args.markdown.write_text(splice(args.markdown, markdown(result, rows, 'audit/' + out.name)), encoding='utf-8')
    print(f"Registry check: {result['agreed']} of {result['scored']} scored cases agree; own token {result['own_token']['agreed']} of "
          f"{result['own_token']['checked']}; controls listed {result['controls']['listed_by_coingecko']} of {result['controls']['n']}; "
          f"corrections added {len(added)}.")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
