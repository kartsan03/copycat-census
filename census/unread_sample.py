"""Reproduce the December 12 unread-link sample and estimate from the published tables."""

import csv
import hashlib
import math
from collections import defaultdict
from pathlib import Path

SEED = 'copycat-unread-audit-2026-12-12'
SIZE = 400
DATE = '2026-12-12'
ROOT = Path('data/derived')
SAMPLE = ROOT / f'unread_sample_{DATE}.csv'
GROUP = ('returned_today', 'anchor_has_listed_solana_mint')


def frame(path=ROOT / 'copies.csv'):
    groups = defaultdict(list)
    comparable = set()
    seen = set()
    matches = 0
    with path.open(encoding='utf-8', newline='') as stream:
        for row in csv.DictReader(stream):
            if row['tier'] != 'lookalike':
                continue
            mint = row['mint']
            if mint in seen or row['snapshot_date'] != DATE:
                raise ValueError('Wrong snapshot or duplicate lookalike')
            seen.add(mint)
            if row['coin_link_match']:
                matches += row['coin_link_match'] != 'none'
            else:
                key = tuple(row[field] for field in GROUP)
                if any(value not in ('false', 'true') for value in key):
                    raise ValueError('Missing stratum')
                if row['anchor_listed_on_coingecko'] == 'true':
                    comparable.add(mint)
                elif row['anchor_listed_on_coingecko'] != 'false':
                    raise ValueError('Missing coin ID status')
                groups[key].append((mint, row['anchor']))
    if (len(seen), matches, sum(map(len, groups.values())), len(groups)) != (18406, 2843, 10171, 4):
        raise ValueError('Unexpected December 12 cohort')
    return groups, comparable, len(seen), matches


def draw(groups):
    """Proportional allocation by largest remainders, then seeded ranks without replacement."""
    total = sum(map(len, groups.values()))
    quotas = {k: divmod(len(v) * SIZE, total) for k, v in groups.items()}
    order = sorted(groups, key=lambda k: (-quotas[k][1], k))
    extra = set(order[:SIZE - sum(q for q, _ in quotas.values())])

    def rank(pair):
        return hashlib.sha256((SEED + '\n' + pair[0]).encode()).digest(), pair[0]

    for key in sorted(groups):
        count = quotas[key][0] + (key in extra)
        for mint, anchor in sorted(groups[key], key=rank)[:count]:
            yield key, mint, anchor


def estimate(cells):
    """(Eligible population, eligible draws, matches) per stratum, conditional on draw counts."""
    total = variance = 0.0
    for population, n, hits in cells:
        if not 0 <= hits <= n <= population or n < 2:
            raise ValueError('Invalid stratum counts')
        rate = hits / n
        total += population * rate
        variance += population ** 2 * (1 - n / population) * rate * (1 - rate) / (n - 1)
    margin = 1.96 * math.sqrt(variance)
    return total, total - margin, total + margin


def audit(path=SAMPLE):
    groups, comparable, population, observed = frame()
    with path.open(encoding='utf-8', newline='') as stream:
        sample = list(csv.DictReader(stream))
    cells = {key: [sum(m in comparable for m, _ in rows), 0, 0] for key, rows in groups.items()}
    for (key, mint, anchor), row in zip(draw(groups), sample, strict=True):
        if (tuple(row[k] for k in GROUP), row['mint'], row['anchor']) != (key, mint, anchor):
            raise ValueError('Sample differs from seeded draw')
        source = row['info_source']
        match = row['coin_link_match']
        if source not in {DATE, '2026-12-13', '2026-12-14', 'audit-2026-12-14'}:
            raise ValueError('Unknown metadata source')
        if mint not in comparable:
            if match != 'no_coin_id':
                raise ValueError('No coin ID for comparison')
            continue
        kinds = match.split(';')
        if source == DATE or (match != 'none' and
                              (set(kinds) - {'telegram', 'website', 'x'} or kinds != sorted(set(kinds)))):
            raise ValueError('Invalid follow-up observation')
        cells[key][1] += 1
        cells[key][2] += match != 'none'
    unread = sum(map(len, groups.values()))
    missing = unread - len(comparable)
    counts = estimate(cells.values())
    return cells, counts, observed, population - missing, missing


if __name__ == '__main__':
    cells, counts, observed, eligible, missing = audit()
    print('returned / listed Solana mint: comparable population, sampled, matched')
    for key in sorted(cells):
        print(*key, *cells[key])
    print(f'{missing:,} without coin ID, excluded from comparison')
    print('Weighted estimates (approximate 95% sampling intervals)')
    for label, base, size in [('Previously unread with ID', 0, sum(n for n, _, _ in cells.values())),
                              ('All comparable', observed, eligible)]:
        point, lower, upper = [(base + count) / size for count in counts]
        print(f'{label} (N={size:,}): {point:.2%} ({lower:.2%} to {upper:.2%})')
