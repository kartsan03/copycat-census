"""Before/after rates from the locally recorded trending lists."""

import json
from datetime import timedelta
from pathlib import Path

from .classify import normalize, pool_tokens
from .common import iso, parse_time

FRESH = timedelta(hours=26)


def read_trends(folder, as_of):
    start, first = None, {}
    for path in sorted(Path(folder).glob('*/*.json')):
        try:
            record = json.loads(path.read_text(encoding='utf-8'))
            recorded = parse_time(record['recorded_at'])
            response = record['response']
            if not recorded or recorded > as_of:
                continue
            source = record['source']
            if source.endswith('/search/trending'):
                symbols = [row.get('item', {}).get('symbol', '') for row in response.get('coins', [])]
            elif source.endswith('/trending_pools'):
                symbols = [row['symbol'] for row in pool_tokens(response)]
            else:
                continue
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
        hour = recorded.replace(minute=0, second=0, microsecond=0)
        start = min(start, hour) if start else hour
        for symbol in symbols:
            key = normalize(symbol)
            if key:
                first[key] = min(first.get(key, hour), hour)
    return start, first


def trend_metrics(anchor, as_of, record):
    start, first = record
    t0 = first.get(normalize(anchor['symbol']))
    status = ('not_trending' if t0 is None else 'trending_at_record_start' if t0 == start
              else 'final' if as_of >= t0 + timedelta(hours=72) else 'open')
    hours = min(72, max(0, (as_of - t0).total_seconds() / 3600)) if t0 else None

    watched = parse_time(anchor.get('first_searched_at'))

    def rates(rows):
        # Pool search drops pools from day to day, so a copy counts only if a search saw it within FRESH of its
        # launch, and the before window starts where the name's daily search could do that.
        result = {'before_per_day': None, 'after_per_day': None, 'after_hours_observed': None,
                  'before_hours_watched': None}
        if (status not in ('open', 'final') or not watched or
                anchor.get('search_status') in ('not_started', 'daily_cap', 'search_unavailable')):
            return result
        start = max(t0 - timedelta(days=7), watched - FRESH)
        before_hours = max(0, (t0 - start).total_seconds() / 3600)
        launches = []
        for row in rows:
            launch, seen = parse_time(row.get('launch_time')), parse_time(row.get('first_seen_at'))
            if launch and seen and seen - launch <= FRESH:
                launches.append(launch)
        before = sum(start <= launch < t0 for launch in launches)
        after = sum(t0 <= launch < t0 + timedelta(hours=72) and launch <= as_of for launch in launches)
        return {'before_per_day': before / (before_hours / 24) if before_hours else None,
                'after_per_day': after / (hours / 24) if hours else None,
                'after_hours_observed': hours, 'before_hours_watched': round(before_hours, 1)}

    copies = [row for row in anchor.get('candidates', []) if row['classification'] == 'copy']
    return {'t0': iso(t0) if t0 else None, 'trend_status': status, **rates(copies),
            'tiers': {tier: rates([row for row in copies if row.get('tier') == tier])
                      for tier in ('lookalike', 'ticker_share')}}
