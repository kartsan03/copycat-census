"""Write the versioned daily feed from derived observations, without network access."""

import argparse
import hashlib
import json
from datetime import date
from pathlib import Path

from .derived import TIERS, boolean, read_csv

LABELS = Path(__file__).resolve().parents[1] / 'labels'
COMPARE = ('tier', 'lists_coin_links', 'good_gt_score', 'creator', 'corrected')
ATTRIBUTION = 'Data: CoinGecko API, GeckoTerminal; derived counts only'


def encoded(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=True, allow_nan=False, separators=(',', ':')) + '\n').encode('utf-8')


def read(path, fields=()):
    return read_csv(path, fields) if Path(path).exists() else []


def ids(anchors, links):
    found = {}
    for row in [*anchors, *links]:
        symbol = row.get('symbol') or row.get('anchor')
        found.setdefault(symbol, set()).update(filter(None, (row.get('coingecko_ids') or '').split(';')))
    return {symbol: sorted(values) for symbol, values in found.items()}


def rows(copies, anchors, links):
    coin_ids = ids(anchors, links)
    by_mint = {row['mint']: row for row in links}
    result = []
    for copy in copies:
        matched = by_mint.get(copy['mint'], {}).get('matched') or copy.get('coin_link_match')
        kinds = sorted(set(matched.split(';')) - {'none'}) if matched else None
        row = {field: copy.get(field) or None for field in
               ('mint', 'anchor', 'token_name', 'tier', 'launch_time', 'first_seen_at',
                'creator', 'creator_method', 'creation_signature')}
        row.update(coingecko_ids=coin_ids.get(row['anchor'], []), lists_coin_links=kinds,
                   good_gt_score=boolean(copy.get('good_gt_score')), corrected=None,
                   evidence=['https://solscan.io/token/' + row['mint']])
        if row['creation_signature']:
            row['evidence'].append('https://solscan.io/tx/' + row['creation_signature'])
        result.append(row)
    if len({r['mint'] for r in result}) != len(result):
        raise ValueError('Feed requires one row per mint.')
    return sorted(result, key=lambda row: row['mint'])


def correction_value(field, value):
    if field in ('lists_coin_links', 'coingecko_ids', 'good_gt_score'):
        parsed = json.loads(value or 'null')
        if field == 'good_gt_score':
            if parsed is not None and type(parsed) is not bool:
                raise ValueError('Score correction must be true, false or null.')
        elif parsed is not None and (not isinstance(parsed, list) or not all(isinstance(v, str) for v in parsed)):
            raise ValueError('Link and coin ID corrections must be arrays or null.')
        if field == 'coingecko_ids' and parsed is None:
            raise ValueError('Coin ID corrections must be arrays; use [] for unknown.')
        if field == 'lists_coin_links' and parsed is not None and not set(parsed) <= {'website', 'x', 'telegram'}:
            raise ValueError('Unknown coin link kind.')
        return parsed
    return value or None


def correct(rows, path):
    by_mint = {row['mint']: dict(row) for row in rows}
    removed, count = {}, 0
    for change in read(path, ('mint', 'field', 'old', 'new', 'reason', 'source', 'date')) if path else []:
        row = by_mint.get(change['mint'])
        if row is None:
            continue
        field = change['field']
        if field not in row or field in ('mint', 'evidence', 'corrected'):
            raise ValueError('Unsupported correction field.')
        new = correction_value(field, change['new'])
        if field == 'tier' and new not in (*TIERS, 'not_a_copy'):
            raise ValueError('Unsupported corrected tier.')
        row[field] = new
        row['corrected'] = [*(row['corrected'] or []), change]
        count += 1
        if field == 'tier' and new == 'not_a_copy':
            removed.setdefault(row['mint'], []).append(change['reason'])
    removed = {mint: reasons for mint, reasons in removed.items() if by_mint[mint]['tier'] == 'not_a_copy'}
    kept = [row for mint, row in sorted(by_mint.items()) if mint not in removed]
    for row in kept:
        row['evidence'] = ['https://solscan.io/token/' + row['mint']]
        if row['creation_signature']:
            row['evidence'].append('https://solscan.io/tx/' + row['creation_signature'])
    return kept, removed, count


def publish(copies, anchors, links, snapshot_date, as_of, out, corrections=LABELS / 'corrections.csv'):
    date.fromisoformat(snapshot_date)
    out = Path(out)
    current, removed, count = correct(rows(copies, anchors, links), corrections)
    payload = encoded(current)
    digest = hashlib.sha256(payload).hexdigest()
    previous = json.loads((out / 'latest.json').read_text()) if (out / 'latest.json').exists() else None
    if previous and previous['snapshot_date'] > snapshot_date:
        raise ValueError('Cannot append an older snapshot to this feed.')
    old_bytes = (out / 'full.json').read_bytes() if (out / 'full.json').exists() else None
    if previous and old_bytes is not None and hashlib.sha256(old_bytes).hexdigest() != previous['sha256']:
        raise ValueError('Previous feed hash does not match full.json.')
    old = {row['mint']: row for row in json.loads(old_bytes)} if old_bytes else {}
    new = {row['mint']: row for row in current}
    same = previous and old_bytes is not None and previous['snapshot_date'] == snapshot_date and previous['sha256'] == digest
    prior = previous.get('previous') if same else (
        {key: previous[key] for key in ('snapshot_date', 'sha256')} if previous else None)
    delta = {'snapshot_date': snapshot_date, 'previous_date': previous['snapshot_date'] if previous and old_bytes is not None else None,
             'added': sorted(new.keys() - old.keys()), 'removed': sorted((old.keys() - new.keys()) | removed.keys()),
             'changed': [{'mint': mint, 'field': field, 'from': old[mint].get(field), 'to': new[mint].get(field)}
                         for mint in sorted(new.keys() & old.keys()) for field in COMPARE
                         if old[mint].get(field) != new[mint].get(field)], 'removal_reasons': removed}
    # Per-mint receipts: the day's root chains to the previous day's root (kept on a same-day rerun).
    from .receipt import write as write_receipt
    prior_receipt = (previous or {}).get('receipt') or {}
    previous_root = prior_receipt.get('previous_root') if same else prior_receipt.get('root')
    # The same feed again keeps the receipt already published for it, rules hash included: its root may be in a Memo
    # already, and a rules file edited since must not turn the same rows into a root no memo carries.
    published = json.loads((out / 'receipt.json').read_bytes()) if same and (out / 'receipt.json').is_file() else {}
    rules = published.get('rules_sha256') if published.get('full_sha256') == digest else None
    root = write_receipt(out, current, snapshot_date, digest, previous_root, rules)
    latest = {'feed_version': '1', 'snapshot_date': snapshot_date, 'as_of': as_of, 'rows': len(current),
              'sha256': digest, 'previous': prior, 'corrections': count, 'attribution': ATTRIBUTION,
              'receipt': {'root': root, 'previous_root': previous_root, 'file': 'receipt.json'},
              'scope': {'names': sorted(row['symbol'] for row in anchors),
                        'searched_names': sorted(row['symbol'] for row in anchors
                                                 if row.get('search_status') in ('exhausted', 'search_page_cap')),
                        'tiers': list(TIERS),
                        'rule': 'Exact normalized ticker; listed mints, coin identities and named bridges or wrappers set aside.',
                        'lookalike': 'Token name matches the coin name or ticker, ignoring a trailing token, coin or official.',
                        'ticker_share': 'Same normalized ticker, different token name; observed candidates.'}}
    (out / 'deltas').mkdir(parents=True, exist_ok=True)
    if not same:
        (out / 'deltas' / (snapshot_date + '.json')).write_bytes(encoded(delta))
    (out / 'full.json').write_bytes(payload)
    (out / 'latest.json').write_bytes(encoded(latest))
    return current, latest


def build(derived, out, corrections=LABELS / 'corrections.csv'):
    derived = Path(derived)
    copies = read_csv(derived / 'copies.csv', ('snapshot_date', 'mint', 'anchor', 'tier'))
    anchors = read_csv(derived / 'anchors.csv', ('symbol',))
    links = read(derived / 'coin_links.csv', ('mint', 'anchor', 'matched'))
    summary = json.loads((derived / 'summary.json').read_text())
    dates = {row['snapshot_date'] for row in copies} | {row['snapshot_date'] for row in links if row.get('snapshot_date')}
    if not dates and summary.get('snapshot_date'):
        dates.add(summary['snapshot_date'])
    if len(dates) != 1:
        raise ValueError('Derived tables must belong to one dated snapshot.')
    return publish(copies, anchors, links, dates.pop(), summary.get('as_of'), out, corrections)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--derived', type=Path, default=Path('data/derived'))
    parser.add_argument('--out', type=Path, default=Path('data/feed/v1'))
    parser.add_argument('--corrections', type=Path, default=LABELS / 'corrections.csv')
    args = parser.parse_args(argv)
    try:
        current, latest = build(args.derived, args.out, args.corrections)
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f'Unable to build feed: {error}')
        return 1
    print(f"Feed v1: {len(current)} mints, snapshot {latest['snapshot_date']}.")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
