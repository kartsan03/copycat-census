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


# A buy's USD amount is trusted only when it was paid in SOL or a dollar stablecoin; a pool quoted in a thin token
# could otherwise report an inflated amount. Other buys still count as buys, with no USD amount.
PRICED_QUOTES = frozenset({
    'So11111111111111111111111111111111111111112',   # wrapped SOL
    'EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v',  # USDC
    'Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB',  # USDT
    'USD1ttGY1N17NEEHLmELoaybftRBUSErhqYiQzvEmuB',   # USD1
})


def trade_observations(trades, launch_time, now, mint=None):
    """Keep wallet aggregates privately so a recovered creator needs no trade refetch."""
    launch = parse_time(launch_time)
    end = min(launch + timedelta(hours=48), now) if launch else None
    wallets, seen = {}, set()
    invalid_rows = anomalous = rows_seen = 0
    for trade in trades:
        attr = trade.get('attributes', trade)
        timestamp = parse_time(attr.get('block_timestamp'))
        key = trade.get('id') or hashlib.sha256(json.dumps(attr, sort_keys=True).encode()).hexdigest()
        if key in seen:
            continue
        seen.add(key)
        if attr.get('is_anomalous'):
            if launch and (not timestamp or launch <= timestamp < end):
                anomalous += 1
            continue
        if not timestamp:
            invalid_rows += 1
            continue
        if not launch or not (launch <= timestamp < end):
            continue
        if not attr.get('tx_from_address'):
            invalid_rows += 1
            continue
        wallet = attr['tx_from_address']
        kind = attr.get('kind')
        if mint and (attr.get('from_token_address') or attr.get('to_token_address')):
            if attr.get('to_token_address') == mint and attr.get('from_token_address') != mint:
                kind = 'buy'
            elif attr.get('from_token_address') == mint and attr.get('to_token_address') != mint:
                kind = 'sell'
            else:
                continue
        counts = wallets.setdefault(wallet, {'buys': 0, 'sells': 0, 'buy_usd': '0',
                                             'missing_usd': 0, 'invalid_trades': 0, 'launch_second_buys': 0})
        if kind not in ('buy', 'sell'):
            counts['invalid_trades'] += 1
            continue
        rows_seen += 1
        if kind == 'buy':
            counts['buys'] += 1
            # Same second as the first pool: the launch's own bundle or a sniper more often than an outside buyer.
            if timestamp < launch + timedelta(seconds=1):
                counts['launch_second_buys'] += 1
            amount = dollars(attr.get('volume_in_usd'))
            paid_in = attr.get('from_token_address')
            if mint and paid_in and paid_in not in PRICED_QUOTES:
                amount = None
            if amount is None:
                counts['missing_usd'] += 1
            else:
                counts['buy_usd'] = str(Decimal(counts['buy_usd']) + amount)
        else:
            counts['sells'] += 1
    return {'wallets': wallets, 'invalid_trades': invalid_rows,
            'anomalous_trades': anomalous, 'rows_seen': rows_seen}


def trade_metrics(trades, launch_time, creator='unknown', *, now=None, complete=True, reason=None,
                  mint=None, observations=None, exclude=()):
    now = now or utcnow()
    launch = parse_time(launch_time)
    end = min(launch + timedelta(hours=48), now) if launch else None
    mature = bool(launch and launch + timedelta(hours=48) <= now)
    data = observations if observations is not None else trade_observations(trades, launch_time, now, mint)
    eligible = [counts for wallet, counts in data['wallets'].items()
                if (creator == 'unknown' or wallet != creator) and wallet not in exclude]
    wallets = [counts for counts in eligible if counts['buys'] or counts['sells']]
    stuck = [counts for counts in wallets if counts['buys'] and not counts['sells']]
    buys = sum(row['buys'] for row in wallets)
    sells = sum(row['sells'] for row in wallets)
    observed = money(sum((Decimal(row['buy_usd']) for row in stuck), Decimal(0)))
    # Missing amounts make the sum a floor; with no amount at all for any buyer who kept tokens it is unknown, not $0.
    no_amounts = bool(stuck) and not any(Decimal(row['buy_usd']) for row in stuck) and any(row['missing_usd'] for row in stuck)
    # Buyers whose first buy came in the launch second are reported apart; windows stored before the split are unknown.
    split_known = all('launch_second_buys' in row for row in stuck)
    early = [row for row in stuck if row.get('launch_second_buys')]
    early_usd = money(sum((Decimal(row['buy_usd']) for row in early), Decimal(0)))
    invalid_rows = data['invalid_trades'] + sum(row.get('invalid_trades', 0) for row in eligible)
    covered = bool(complete and reason in (None, 'no_trades_seen') and mature and launch and not invalid_rows)
    empty = covered and (data['rows_seen'] == 0 or reason == 'no_trades_seen')
    explicit = reason if reason and reason != 'no_trades_seen' else None
    status = explicit or ('missing_launch' if not launch else 'immature' if not mature
                          else 'invalid_trades' if invalid_rows else 'no_trades_seen' if empty
                          else 'complete' if complete else 'incomplete')
    kept_usd = observed if covered and not empty and not no_amounts else None
    return {
        'launch_time': iso(launch) if launch else None,
        'window_end': iso(end) if end else None, 'coverage': status,
        'window_complete': covered and not empty, 'creator': creator,
        'creator_excluded': creator != 'unknown', 'launched_via_excluded': bool(exclude),
        'wallets': len(wallets), 'buyers': sum(bool(row['buys']) for row in wallets), 'buys': buys, 'sells': sells,
        'stuck_buyers': len(stuck), 'observed_stuck_usd': observed,
        'stuck_buyer_usd': kept_usd,
        'stuck_launch_second_buyers': len(early) if split_known else None,
        'stuck_launch_second_usd': early_usd if kept_usd is not None and split_known else None,
        'missing_buy_usd': sum(row['missing_usd'] for row in wallets), 'invalid_trades': invalid_rows,
        'anomalous_trades': data['anomalous_trades'],
        'no_sells_seen_48h': (buys >= 5 and sells == 0) if covered and not empty and creator != 'unknown' else None,
    }


def anchor_metrics(candidates, as_of, *, tiers=True):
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
    result = {'copies': len(copies), 'copies_7d': recent, 'copies_by_day': dict(sorted(days.items())),
            'stuck_buyer_usd': money(total_usd) if measured else None,
            'stuck_buyer_usd_7d': money(recent_usd) if measured_recent else None,
            'measured_copies_7d': measured_recent,
            'measured_copies': measured, 'near_matches': sum(row['match'] == 'near' for row in candidates),
            'no_trades_seen': sum(row.get('metrics', {}).get('coverage') == 'no_trades_seen' for row in copies),
            'no_sells_seen_48h': sum(row.get('metrics', {}).get('no_sells_seen_48h') is True for row in copies),
            'launchpads': dict(sorted(Counter(row.get('launchpad', 'unknown') for row in copies).items()))}
    if tiers:
        result['tiers'] = {tier: anchor_metrics([row for row in copies if row.get('tier') == tier], as_of, tiers=False)
                           for tier in ('lookalike', 'ticker_share')}
    return result


def repeat_creators(anchors, rates=None):
    rates = rates or {}
    creators = defaultdict(lambda: {'anchors': set(), 'mints': set()})
    for anchor in anchors:
        for row in anchor.get('candidates', []):
            if row['classification'] != 'copy':
                continue
            creator = row.get('metrics', {}).get('creator', 'unknown')
            if creator and creator != 'unknown' and not rates.get(creator, {}).get('high_volume'):
                creators[creator]['anchors'].add(anchor['symbol'])
                creators[creator]['mints'].add(row['mint'])
    return sorted(({'creator': creator, 'anchors': sorted(data['anchors']), 'mints': sorted(data['mints']),
                    'names': len(data['anchors']), 'copies': len(data['mints']),
                    'rate': rates.get(creator),
                    'creation_signatures': {row['mint']: row.get('creation_signature')
                        for anchor in anchors for row in anchor.get('candidates', [])
                        if row['classification'] == 'copy' and row['mint'] in data['mints']}}
                   for creator, data in creators.items() if len(data['anchors']) >= 2),
                  key=lambda row: (-row['names'], -row['copies'], row['creator']))


def high_volume_launchers(anchors, rates):
    launchers = defaultdict(lambda: {'anchors': set(), 'mints': set()})
    for anchor in anchors:
        for row in anchor.get('candidates', []):
            if row['classification'] != 'copy':
                continue
            for wallet in (row.get('metrics', {}).get('creator'), row.get('launched_via')):
                if rates.get(wallet, {}).get('high_volume'):
                    launchers[wallet]['anchors'].add(anchor['symbol'])
                    launchers[wallet]['mints'].add(row['mint'])
    return sorted(({'wallet': wallet, 'anchors': sorted(data['anchors']), 'mints': sorted(data['mints']),
                    'names': len(data['anchors']), 'copies': len(data['mints']), 'rate': rates[wallet],
                    'role': 'high-volume launcher, likely a service'} for wallet, data in launchers.items()),
                  key=lambda row: (-row['names'], -row['copies'], row['wallet']))
