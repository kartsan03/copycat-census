"""Export candidate pairs for hand review and score the rule on labelled pairs."""

import argparse
import csv
import json
from pathlib import Path

from .classify import normalize

FIELDS = ['anchor', 'mint', 'label', 'note']
# 'derivative' refers to the coin under another ticker (BABYCLAUDIA): outside the census by definition.
LABELS = {'copy', 'official', 'namesake', 'unsure', 'derivative'}


def read_pairs(path):
    path = Path(path)
    if not path.exists():
        return []
    with path.open(newline='', encoding='utf-8') as stream:
        reader = csv.DictReader(stream)
        if not set(FIELDS).issubset(reader.fieldnames or []):
            raise ValueError('Pair CSV requires anchor,mint,label,note columns.')
        rows = []
        seen = set()
        for row in reader:
            row = {field: (row.get(field) or '').strip() for field in FIELDS}
            if row['label'] and row['label'] not in LABELS:
                raise ValueError('Pair label must be copy, official, namesake, unsure, derivative, or blank.')
            key = (normalize(row['anchor']), row['mint'])
            if not key[0] or not key[1] or key in seen:
                raise ValueError('Pair CSV has an empty or duplicate anchor/mint pair.')
            seen.add(key)
            rows.append(row)
        return rows


def evaluate(anchors, labels, tier=None):
    if tier not in (None, 'lookalike', 'ticker_share'):
        raise ValueError('Tier must be lookalike or ticker_share.')
    predicted = {(normalize(anchor['symbol']), row['mint']): row['classification'] == 'copy'
                 for anchor in anchors for row in anchor.get('candidates', [])
                 if tier is None or row.get('tier') == tier}
    outside_tier = {(normalize(anchor['symbol']), row['mint'])
                    for anchor in anchors for row in anchor.get('candidates', [])
                    if tier is not None and row.get('tier') != tier}
    tp = fp = fn = tn = unsure = derivative = unobserved = labelled = 0
    for row in labels:
        if (normalize(row['anchor']), row['mint']) in outside_tier:
            continue
        if not row['label']:
            continue
        if row['label'] == 'unsure':
            unsure += 1
            continue
        if row['label'] == 'derivative':
            derivative += 1
            continue
        key = (normalize(row['anchor']), row['mint'])
        if key not in predicted:
            unobserved += 1
            continue
        labelled += 1
        positive = row['label'] == 'copy'
        if predicted[key] and positive:
            tp += 1
        elif predicted[key]:
            fp += 1
        elif positive:
            fn += 1
        else:
            tn += 1
    return {'precision': tp / (tp + fp) if tp + fp else None,
            'recall': tp / (tp + fn) if tp + fn else None,
            'tp': tp, 'fp': fp, 'fn': fn, 'tn': tn,
            'labelled': labelled, 'unsure': unsure, 'derivative': derivative, 'unobserved': unobserved,
            'scope': 'Labelled, retrieved candidate pairs only; not global discovery recall.'}


def export_pairs(snapshot, path):
    path = Path(path)
    rows = read_pairs(path)
    seen = {(normalize(row['anchor']), row['mint']) for row in rows}
    for anchor in snapshot['anchors']:
        for candidate in anchor['candidates']:
            key = (normalize(anchor['symbol']), candidate['mint'])
            if key not in seen:
                rows.append({'anchor': anchor['symbol'], 'mint': candidate['mint'], 'label': '',
                             'note': ''})
                seen.add(key)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    return rows


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--snapshot', type=Path, required=True)
    parser.add_argument('--out', type=Path, default=Path('labels/pairs.csv'))
    parser.add_argument('--tier', choices=('lookalike', 'ticker_share'))
    args = parser.parse_args(argv)
    snapshot = json.loads((args.snapshot / 'snapshot.json').read_text(encoding='utf-8'))
    rows = export_pairs(snapshot, args.out)
    print('anchor\tmint\tauto rule\thand label')
    labels = {(normalize(row['anchor']), row['mint']): row['label'] for row in rows}
    for anchor in snapshot['anchors']:
        for row in anchor['candidates']:
            print('\t'.join([anchor['symbol'], row['mint'], row['classification'],
                             labels[(normalize(anchor['symbol']), row['mint'])] or '(pending)']))
    print(json.dumps(evaluate(snapshot['anchors'], rows, tier=args.tier), indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
