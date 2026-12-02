"""First-48-hour observations. Missing coverage is never a measured zero."""

import hashlib
import json
from collections import Counter, defaultdict
from datetime import timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from .common import iso, parse_time, utcnow


def dollars(value):
    try:
        amount = Decimal(str(value))
        return amount if amount.is_finite() and amount >= 0 else None
    except (InvalidOperation, ValueError):
        return None


def money(amount):
    return float(amount.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))


def trade_metrics(trades, launch_time, creator='unknown', *, now=None, complete=True, reason=None, mint=None):
    now = now or utcnow()
    launch = parse_time(launch_time)
    end = min(launch + timedelta(hours=48), now) if launch else None
    mature = bool(launch and launch + timedelta(hours=48) <= now)
    buy_usd = defaultdict(Decimal)
    buyers, sellers, wallets, seen = set(), set(), set(), set()
    buys = sells = missing_usd = invalid_rows = 0
    for trade in trades:
        attr = trade.get('attributes', trade)
        timestamp = parse_time(attr.get('block_timestamp'))
        if not timestamp or not attr.get('tx_from_address'):
            invalid_rows += 1
            continue
        if not launch or not (launch <= timestamp < end):
            continue
        key = trade.get('id') or hashlib.sha256(json.dumps(attr, sort_keys=True).encode()).hexdigest()
        if key in seen:
            continue
        seen.add(key)
        wallet = attr['tx_from_address']
        if creator != 'unknown' and wallet == creator:
            continue
        kind = attr.get('kind')
        if mint and (attr.get('from_token_address') or attr.get('to_token_address')):
            if attr.get('to_token_address') == mint and attr.get('from_token_address') != mint:
                kind = 'buy'
            elif attr.get('from_token_address') == mint and attr.get('to_token_address') != mint:
                kind = 'sell'
            else:
                continue
        if kind not in ('buy', 'sell'):
            invalid_rows += 1
            continue
        wallets.add(wallet)
        if kind == 'buy':
            buys += 1
            buyers.add(wallet)
            amount = dollars(attr.get('volume_in_usd'))
            if amount is None:
                missing_usd += 1
            else:
                buy_usd[wallet] += amount
        else:
            sells += 1
            sellers.add(wallet)
    stuck = buyers - sellers
    observed = money(sum((buy_usd[wallet] for wallet in stuck), Decimal(0)))
    covered = bool(complete and mature and launch and not invalid_rows)
    status = reason or ('missing_launch' if not launch else 'immature' if not mature
                        else 'invalid_trades' if invalid_rows else 'complete' if complete else 'incomplete')
    return {
        'launch_time': iso(launch) if launch else None,
        'window_end': iso(end) if end else None, 'coverage': status,
        'window_complete': covered, 'creator': creator,
        'creator_excluded': creator != 'unknown',
        'wallets': len(wallets), 'buyers': len(buyers), 'buys': buys, 'sells': sells,
        'stuck_buyers': len(stuck), 'observed_stuck_usd': observed,
        'stuck_buyer_usd': observed if covered else None,
        'missing_buy_usd': missing_usd, 'invalid_trades': invalid_rows,
        'honeypot_flag': (buys >= 5 and sells == 0) if covered and creator != 'unknown' else None,
    }


def anchor_metrics(candidates, as_of):
    copies = [row for row in candidates if row['classification'] == 'copy']
    cutoff = as_of - timedelta(days=7)
    days = Counter()
    recent = 0
    measured = 0
    measured_recent = 0
    total_usd = Decimal(0)
    recent_usd = Decimal(0)
    for row in copies:
        launch = parse_time(row.get('launch_time'))
        if launch and launch <= as_of:
            days[launch.date().isoformat()] += 1
            if launch >= cutoff:
                recent += 1
        metric = row.get('metrics', {})
        if metric.get('stuck_buyer_usd') is not None:
            measured += 1
            total_usd += Decimal(str(metric['stuck_buyer_usd']))
            if launch and cutoff <= launch <= as_of:
                measured_recent += 1
                recent_usd += Decimal(str(metric['stuck_buyer_usd']))
    return {'copies': len(copies), 'copies_7d': recent, 'copies_by_day': dict(sorted(days.items())),
            'stuck_buyer_usd': money(total_usd) if measured else None,
            'stuck_buyer_usd_7d': money(recent_usd) if measured_recent else None,
            'measured_copies_7d': measured_recent,
            'measured_copies': measured, 'near_matches': sum(row['match'] == 'near' for row in candidates)}


def repeat_creators(anchors):
    creators = defaultdict(lambda: {'anchors': set(), 'mints': set()})
    for anchor in anchors:
        for row in anchor.get('candidates', []):
            if row['classification'] != 'copy':
                continue
            creator = row.get('metrics', {}).get('creator', 'unknown')
            if creator and creator != 'unknown':
                creators[creator]['anchors'].add(anchor['symbol'])
                creators[creator]['mints'].add(row['mint'])
    return sorted(({'creator': creator, 'anchors': sorted(data['anchors']), 'mints': sorted(data['mints']),
                    'names': len(data['anchors']), 'copies': len(data['mints'])}
                   for creator, data in creators.items() if len(data['anchors']) >= 2),
                  key=lambda row: (-row['names'], -row['copies'], row['creator']))
