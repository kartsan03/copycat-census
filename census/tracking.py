"""Cross-check official-link matches against the sampled search by mint."""
import csv
from collections import Counter
from pathlib import Path


def summarize(anchors, copies):
    capped = {a['symbol'] for a in anchors if a.get('search_status') == 'search_page_cap'}
    seen = set()
    counts = Counter()
    for row in copies:
        if row['tier'] != 'lookalike':
            continue
        if row['mint'] in seen:
            raise ValueError('duplicate lookalike mint')
        seen.add(row['mint'])
        match = row.get('coin_link_match')
        if match in (None, ''):
            counts['unread'] += 1
        elif match and match != 'none':
            returned = row.get('returned_today')
            if returned in (True, 'true'):
                counts['found'] += 1
            elif returned in (False, 'false'):
                counts['retained'] += 1
                counts['capped'] += int(row['anchor'] in capped)
            else:
                counts['unknown'] += 1
    counts['readable'] = len(seen) - counts['unread']
    counts['matches'] = counts['found'] + counts['retained'] + counts['unknown']
    return counts


def from_tables(root):
    """Reproduce the graphic from the two public CSVs without an API key."""
    with (root / 'anchors.csv').open(newline='', encoding='utf-8') as a, (root / 'copies.csv').open(newline='', encoding='utf-8') as c:
        return summarize(csv.DictReader(a), csv.DictReader(c))


if __name__ == '__main__':
    print(dict(from_tables(Path('data/derived'))))
