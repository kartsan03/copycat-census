"""Publish derived copy rows and reproducible headlines, without raw responses."""

import argparse
import csv
import json
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

from .classify import coin_link_values, normalize
from .common import write_json
from .labels import evaluate, read_pairs
from .metrics import dollars, money

TIERS = ('lookalike', 'ticker_share')
COPY_FIELDS = ['snapshot_date', 'anchor', 'anchor_listed_on_coingecko', 'anchor_has_listed_solana_mint', 'mint', 'token_name',
               'tier', 'launch_time', 'first_seen_at', 'returned_today', 'launchpad', 'token_program', 'transfer_fee_bps', 'permanent_delegate',
               'coin_link_match', 'good_gt_score', 'volume_24h_usd',
               'creator', 'creator_method', 'launched_via',
               'creation_signature', 'creator_high_volume', 'launched_via_high_volume', 'coverage',
               'buyers', 'buys', 'sells', 'stuck_buyers', 'stuck_buyer_usd', 'stuck_launch_second_buyers',
               'stuck_launch_second_usd', 'no_sells_seen_48h']
ANCHOR_FIELDS = ['symbol', 'name', 'listed_on_coingecko', 'has_listed_solana_mint', 'sources', 'first_selected',
                 'search_status', 'search_pages', 'trend_t0', 'trend_status'] + [
    tier + '_' + field for tier in TIERS
    for field in ('before_per_day', 'after_per_day', 'after_hours_observed', 'before_hours_watched')] + ['real_token_gt_score']
LINK_LIST_FIELDS = ['snapshot_date', 'anchor', 'coingecko_ids', 'mint', 'token_name', 'tier', 'launch_time', 'matched',
                    'website', 'x', 'telegram', 'good_gt_score']
GOOD_GT_SCORE = 75
UNOBSERVED = {'', 'not_fetched', 'missing_launch', 'trades_unavailable', 'window_open',
              'window_not_started', 'unavailable', 'no_trades_seen', 'invalid_trades',
              'repeated_cursor', 'incomplete'}


def boolean(value):
    if value is True or value == 'true':
        return True
    if value is False or value == 'false':
        return False
    return None


def number(value):
    amount = dollars(value)
    return float(amount) if amount is not None else None


def metric_cells(metric):
    """Keep partial counts as observations, but never export an unfetched or empty-window zero."""
    coverage = metric.get('coverage') or ''
    measured = coverage == 'complete' and metric.get('window_complete') is True
    observed = measured or (coverage not in UNOBSERVED
                            and any(metric.get(field) for field in ('buyers', 'buys', 'sells')))
    return {'coverage': coverage,
            **{field: metric.get(field) if observed else None
               for field in ('buyers', 'buys', 'sells', 'stuck_buyers', 'stuck_launch_second_buyers')},
            'stuck_buyer_usd': metric.get('stuck_buyer_usd') if measured else None,
            'stuck_launch_second_usd': metric.get('stuck_launch_second_usd') if measured else None,
            'no_sells_seen_48h': metric.get('no_sells_seen_48h') if measured else None}


def solana_listing(anchor):
    """True/False when every coin id of the name is in /coins/list; unknown when one is missing or none recorded."""
    if 'official_mints' not in anchor or anchor.get('unlisted_coin_ids'):
        return None
    return bool(anchor['official_mints'])


def good_score(token_info):
    """True when the GT Score read with the token info reaches 75 (megafilter's good_gt_score check); None unknown."""
    score = (token_info or {}).get('gt_score') if isinstance(token_info, dict) else None
    return None if score is None else score >= GOOD_GT_SCORE


def link_cell(kinds):
    """'website;x' style kinds, 'none' when read with no match, None (blank) when unknown."""
    if kinds is None:
        return None
    return ';'.join(sorted(kinds)) or 'none'


def copy_rows(snapshot):
    """One derived row per anchor/mint classified as a copy; no candidate payloads."""
    rates = {}
    for wallet, entry in (snapshot.get('wallet_rates') or {}).items():
        rates[wallet] = entry.get('high_volume') if isinstance(entry, dict) else entry
    for entry in snapshot.get('repeat_creators', []):
        if rates.get(entry['creator']) is None:
            rates[entry['creator']] = (entry.get('rate') or {}).get('high_volume')
    for entry in snapshot.get('high_volume_launchers', []):
        rates[entry['wallet']] = True
    rows, seen = [], set()
    for anchor in snapshot['anchors']:
        listed = solana_listing(anchor)
        on_coingecko = bool(anchor['coin_ids']) if 'coin_ids' in anchor else None
        for copy in anchor.get('candidates', []):
            if copy['classification'] != 'copy':
                continue
            key = (normalize(anchor['symbol']), copy['mint'])
            if key in seen:
                continue
            seen.add(key)
            metric = copy.get('metrics', {})
            creator = metric.get('creator')
            creator = creator if creator and creator != 'unknown' else None
            via = copy.get('launched_via')
            rows.append({'snapshot_date': snapshot['date'], 'anchor': anchor['symbol'],
                         'anchor_listed_on_coingecko': on_coingecko,
                         'anchor_has_listed_solana_mint': listed, 'mint': copy['mint'],
                         'token_name': copy.get('name'), 'tier': copy.get('tier'),
                         'launch_time': copy.get('launch_time'), 'first_seen_at': copy.get('first_seen_at'),
                         'returned_today': boolean(copy.get('returned_today')), 'launchpad': copy.get('launchpad'),
                         'token_program': (copy.get('mint_facts') or {}).get('token_program'),
                         'transfer_fee_bps': (copy.get('mint_facts') or {}).get('transfer_fee_bps'),
                         'permanent_delegate': boolean((copy.get('mint_facts') or {}).get('permanent_delegate')),
                         'coin_link_match': link_cell(copy.get('coin_link_match')),
                         'good_gt_score': good_score(copy.get('token_info')),
                         'volume_24h_usd': copy.get('volume_24h_usd'),
                         'creator': creator, 'creator_method': copy.get('creator_method', 'unknown'),
                         'launched_via': via, 'creation_signature': copy.get('creation_signature'),
                         'creator_high_volume': boolean(rates.get(creator)),
                         'launched_via_high_volume': boolean(rates.get(via)), **metric_cells(metric)})
    return sorted(rows, key=lambda row: (row['anchor'], row['mint']))


def link_list_rows(snapshot):
    """Copies whose token info lists the coin's own website, X account or Telegram, with the matched host or handle:
    a list a wallet or indexer can load. Derived values only."""
    rows, seen = [], set()
    for anchor in snapshot['anchors']:
        links = list((anchor.get('coin_links') or {}).values())
        for copy in anchor.get('candidates', []):
            key = (normalize(anchor['symbol']), copy['mint'])
            if copy['classification'] != 'copy' or key in seen:
                continue
            seen.add(key)
            found = coin_link_values(copy.get('token_info'), links)
            if not found:
                continue
            rows.append({'snapshot_date': snapshot['date'], 'anchor': anchor['symbol'],
                         'coingecko_ids': ';'.join(anchor.get('coin_ids') or []), 'mint': copy['mint'],
                         'token_name': copy.get('name'), 'tier': copy.get('tier'), 'launch_time': copy.get('launch_time'),
                         'matched': ';'.join(sorted(found)), 'website': found.get('website'), 'x': found.get('x'),
                         'telegram': found.get('telegram'), 'good_gt_score': good_score(copy.get('token_info'))})
    return sorted(rows, key=lambda row: (row['anchor'], row['mint']))


def anchor_rows(snapshot):
    rows = []
    for anchor in snapshot['anchors']:
        trend = anchor.get('trend', {})
        row = {'symbol': anchor['symbol'], 'name': anchor.get('name'),
               'listed_on_coingecko': bool(anchor['coin_ids']) if 'coin_ids' in anchor else None,
               'has_listed_solana_mint': solana_listing(anchor),
               'sources': '; '.join(anchor.get('sources', [])), 'first_selected': anchor.get('first_selected'),
               'search_status': anchor.get('search_status'), 'search_pages': anchor.get('search_pages'),
               'trend_t0': trend.get('t0'), 'trend_status': trend.get('trend_status')}
        for tier in TIERS:
            for field in ('before_per_day', 'after_per_day', 'after_hours_observed', 'before_hours_watched'):
                row[tier + '_' + field] = trend.get('tiers', {}).get(tier, {}).get(field)
        # The GT Score of the Solana token CoinGecko lists for the name (the higher one if it lists two); blank unread.
        scores = [score for score in (anchor.get('real_gt_scores') or {}).values() if isinstance(score, (int, float))]
        row['real_token_gt_score'] = max(scores) if scores else None
        rows.append(row)
    return sorted(rows, key=lambda row: row['symbol'])


def write_csv(path, fields, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows({key: 'true' if value is True else 'false' if value is False else value
                          for key, value in row.items()} for row in rows)


def read_csv(path, fields):
    with Path(path).open(newline='', encoding='utf-8') as stream:
        reader = csv.DictReader(stream)
        if not set(fields).issubset(reader.fieldnames or []):
            raise ValueError('Derived CSV is missing required columns.')
        rows = list(reader)
        if any(None in row or any(value is None for value in row.values()) for row in rows):
            raise ValueError('Derived CSV has an incomplete row.')
        return rows


def other_chain_lookalikes(copies, anchors=(), pairs=()):
    """Lookalike pairs of coins CoinGecko lists with no Solana address (issued on other chains); top three, and top
    three among the fixed big names (labels/fixed_anchors.csv, "fixed" in anchors.csv sources).
    Unlisted names (memes that trended only as a pool) are not other-chain coins and are left out."""
    selected = [row for row in copies if row['tier'] == 'lookalike']
    counts = Counter(row['anchor'] for row in selected
                     if boolean(row['anchor_listed_on_coingecko']) is True
                     and boolean(row['anchor_has_listed_solana_mint']) is False)
    fixed = {row['symbol'] for row in anchors if 'fixed' in (row.get('sources') or '').split('; ')}
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    return {'copies': sum(counts.values()), 'anchors': len(counts),
            'top_anchors': [{'anchor': anchor, 'copies': count} for anchor, count in ranked[:3]],
            'top_fixed': [{'anchor': anchor, 'copies': count} for anchor, count in ranked if anchor in fixed][:3],
            'listing_unknown': sum(boolean(row['anchor_has_listed_solana_mint']) is None
                                   or boolean(row['anchor_listed_on_coingecko']) is None for row in selected),
            'lookalike_copies': len(selected)}


def high_volume_wallets(copies):
    return {row[role] for row in copies for role in ('creator', 'launched_via')
            if row.get(role) and boolean(row.get(role + '_high_volume')) is True}


def repeat_creators(copies, anchors=(), pairs=()):
    """Known creators spanning at least two anchors, excluding wallets flagged high-volume in either role; unknown rates remain eligible. Copies and signatures count distinct mints."""
    high_volume = high_volume_wallets(copies)
    groups = defaultdict(list)
    for row in copies:
        if row.get('creator') and row['creator'] != 'unknown' and row['creator'] not in high_volume:
            groups[row['creator']].append(row)
    repeated = []
    for creator, rows in groups.items():
        names = sorted({row['anchor'] for row in rows})
        if len(names) >= 2:
            repeated.append({'creator': creator, 'anchors': names,
                             'copies': len({row['mint'] for row in rows}),
                             'creation_signatures': len({row['mint'] for row in rows
                                                         if row.get('creation_signature')})})
    repeated.sort(key=lambda row: (-len(row['anchors']), -row['copies'], row['creator']))
    return {'wallets': len(repeated), 'top_wallet': repeated[0] if repeated else None,
            'eligible_creators': len(groups),
            'rate_unknown_creators': sum(all(boolean(row.get('creator_high_volume')) is None
                                            for row in rows) for rows in groups.values())}


def high_volume_launchers(copies, anchors=(), pairs=()):
    """Wallets flagged high-volume as creator or launched-via; share of all anchor/mint pairs listing one in either role."""
    wallets = high_volume_wallets(copies)
    count = sum(row.get('creator') in wallets or row.get('launched_via') in wallets for row in copies)
    unknown = sum(not (row.get('creator') in wallets or row.get('launched_via') in wallets)
                  and (not row.get('creator') or boolean(row.get('creator_high_volume')) is None
                       or (bool(row.get('launched_via')) and boolean(row.get('launched_via_high_volume')) is None))
                  for row in copies)
    return {'wallets': len(wallets), 'copies': count, 'total_copies': len(copies),
            'share': count / len(copies) if copies else None, 'volume_unknown_copies': unknown}


MIN_AFTER_HOURS = 24
MIN_BEFORE_HOURS = 24


def trend_bursts(copies, anchors=(), pairs=()):
    """Open/final anchors: lookalike copies/day before t0 (up to 168 hours, only the hours the name's daily search was watching) versus up to 72 hours after, counting only copies a search saw within 26 hours of launch. An anchor is measured only with at least 24 hours watched before and 24 hours observed after t0 (a few hours would turn one or two copies into a large daily rate); hours are reported."""
    rows = []
    for anchor in anchors:
        if anchor.get('trend_status') not in ('open', 'final'):
            continue
        before = number(anchor.get('lookalike_before_per_day'))
        rows.append({'anchor': anchor['symbol'], 't0': anchor.get('trend_t0') or None,
                     'status': anchor['trend_status'], 'before_per_day': before,
                     'after_per_day': number(anchor.get('lookalike_after_per_day')),
                     'before_hours': number(anchor.get('lookalike_before_hours_watched')),
                     'after_hours_observed': number(anchor.get('lookalike_after_hours_observed'))})
    measured = [row for row in rows if row['before_per_day'] is not None and row['after_per_day'] is not None
                and (row['before_hours'] or 0) >= MIN_BEFORE_HOURS
                and (row['after_hours_observed'] or 0) >= MIN_AFTER_HOURS]
    for row in rows:
        row['measured'] = row in measured
        row['burst'] = row['measured'] and row['after_per_day'] > row['before_per_day']
    return {'anchors': sorted(rows, key=lambda row: row['anchor']), 'eligible_anchors': len(rows),
            'measured_anchors': len(measured), 'min_after_hours': MIN_AFTER_HOURS,
            'min_before_hours': MIN_BEFORE_HOURS,
            'bursts': sum(row['burst'] for row in rows)}


def usd_kept_lookalike(copies, anchors=(), pairs=()):
    """Per tier, sum the USD put in by buyers who sold nothing in complete first-48-hour windows, and the part of it that is 48-hour buy volume by wallets whose first buy came in the launch second (the same second as the first pool; all their buys in the window count, not only that second). Blank USD is excluded; no-trades windows are counted separately, never dollar zeroes. Counts are anchor/mint pairs."""
    result = {}
    for tier in TIERS:
        rows = [row for row in copies if row['tier'] == tier]
        amounts = [dollars(row.get('stuck_buyer_usd')) for row in rows if row.get('coverage') == 'complete']
        amounts = [amount for amount in amounts if amount is not None]
        measured = [row for row in rows if row.get('coverage') == 'complete' and dollars(row.get('stuck_buyer_usd')) is not None]
        split = [dollars(row.get('stuck_launch_second_usd')) for row in measured]
        split = [amount for amount in split if amount is not None]
        result[tier] = {'usd_kept': money(sum(amounts, Decimal(0))) if amounts else None,
                        'measured': len(amounts), 'total': len(rows),
                        'no_trades_seen': sum(row.get('coverage') == 'no_trades_seen' for row in rows),
                        'launch_second_usd': money(sum(split, Decimal(0))) if split else None,
                        'split_known': len(split),
                        # Buyers whose first buy came after the launch second; only when every measured copy has the split.
                        'after_launch_usd': (money(sum(amounts, Decimal(0)) - sum(split, Decimal(0)))
                                             if amounts and len(split) == len(measured) else None),
                        'top_creators': top_creators(measured)}
    return result


def top_creators(measured, limit=3):
    """The creators whose copies hold the most of this money (known creators only), largest first, so a reader can see
    how much of the total a few wallets' copies carry; [] when no measured copy has a known creator."""
    by = defaultdict(lambda: [Decimal(0), 0])
    for row in measured:
        if row.get('creator') and row['creator'] != 'unknown':
            by[row['creator']][0] += dollars(row['stuck_buyer_usd'])
            by[row['creator']][1] += 1
    ranked = sorted(by.items(), key=lambda item: (-item[1][0], item[0]))[:limit]
    return [{'creator': creator, 'copies': copies, 'usd': money(usd)} for creator, (usd, copies) in ranked]


def no_sells_seen(copies, anchors=(), pairs=()):
    """Per tier, true no-sells-seen-48h flags out of known flags; blanks excluded. The existing metric requires a complete nonempty 48-hour window, known creator, at least five buys and zero sells after role exclusions."""
    result = {}
    for tier in TIERS:
        flags = [boolean(row.get('no_sells_seen_48h')) for row in copies if row['tier'] == tier]
        result[tier] = {'true': sum(flag is True for flag in flags),
                        'known': sum(flag is not None for flag in flags), 'total': len(flags)}
    return result


def tier_precision_recall(copies, anchors=(), pairs=()):
    """Precision per tier on copy versus namesake/official labels; recall across either tier over all labelled copies. Absent pairs predict negative. Unsure, derivative and blank labels are reported, never scored; this is not global discovery recall."""
    grouped = defaultdict(dict)
    for row in copies:
        grouped[normalize(row['anchor'])][row['mint']] = {
            'mint': row['mint'], 'classification': 'copy', 'tier': row['tier']}
    absent = 0
    for row in pairs:
        candidates = grouped[normalize(row['anchor'])]
        if row['mint'] not in candidates:
            absent += 1
            # evaluate normally excludes unobserved pairs. H7 explicitly scores them as negative.
            candidates[row['mint']] = {'mint': row['mint'], 'classification': 'not_copy'}
    candidates = [{'symbol': symbol, 'candidates': list(rows.values())} for symbol, rows in grouped.items()]
    score = evaluate(candidates, pairs)
    precision = {}
    for tier in TIERS:
        result = evaluate(candidates, pairs, tier=tier)
        precision[tier] = {'value': result['precision'], 'copy': result['tp'],
                           'negative': result['fp'], 'scored': result['tp'] + result['fp']}
    return {'precision': precision, 'recall': score['recall'], 'found': score['tp'],
            'labelled_copies': score['tp'] + score['fn'], 'labelled': score['labelled'],
            'unsure': score['unsure'], 'derivative': score['derivative'],
            'blank': sum(not row['label'] for row in pairs), 'absent_pairs': absent,
            'total_pairs': len(pairs)}


def coverage(copies, anchors=(), pairs=()):
    """All anchor/mint pairs: creator resolution by curve/fee payer/unknown; windows complete/no trades/page cap/open/unavailable; returned by today's finished search / seen on an earlier day but not returned / search unfinished or not recorded, and how many were first seen on an earlier day; all anchors fully searched/page capped/other."""
    creators = Counter({'curve': 0, 'fee_payer': 0, 'unknown': 0})
    windows = Counter({'complete': 0, 'no_trades_seen': 0, 'page_cap': 0, 'open': 0, 'unavailable': 0})
    for row in copies:
        method = row.get('creator_method') if row.get('creator') and row['creator'] != 'unknown' else None
        creators['curve' if method == 'bonding_curve' else 'fee_payer' if method == 'fee_payer' else 'unknown'] += 1
        status = row.get('coverage')
        category = (status if status in ('complete', 'no_trades_seen') else
                    'page_cap' if status == 'trade_page_cap' else
                    'open' if status in ('immature', 'window_open', 'window_not_started') else 'unavailable')
        windows[category] += 1
    searches = Counter(row.get('search_status') for row in anchors)
    returned = Counter({'returned': 0, 'not_returned': 0, 'unknown': 0, 'seen_earlier': 0})
    for row in copies:
        flag = boolean(row.get('returned_today'))
        returned['returned' if flag else 'not_returned' if flag is False else 'unknown'] += 1
        first = row.get('first_seen_at') or ''
        returned['seen_earlier'] += bool(first and row.get('snapshot_date') and first[:10] < row['snapshot_date'])
    return {'copies': len(copies), 'creators': dict(creators), 'windows': dict(windows),
            'search': dict(returned),
            'names': {'total': len(anchors), 'fully_searched': searches['exhausted'],
                      'page_capped': searches['search_page_cap'],
                      'other': len(anchors) - searches['exhausted'] - searches['search_page_cap']}}


def coin_link_copies(copies, anchors=(), pairs=()):
    """Copies whose CoinGecko token info lists the coin's own website, X account or Telegram as CoinGecko lists them for the coin, per tier. Unknown (blank) when the token info or the coin's links were not read. Also how many names have at least one such copy, the top three among the fixed big names (labels/fixed_anchors.csv), and how many of the matched copies had a GT Score of 75 or more (megafilter's good_gt_score check) when their token info was read."""
    fixed = {row['symbol'] for row in anchors if 'fixed' in (row.get('sources') or '').split('; ')}
    result = {}
    for tier in TIERS:
        rows = [row for row in copies if row['tier'] == tier]
        known = [row for row in rows if row.get('coin_link_match')]
        kinds = [set(row['coin_link_match'].split(';')) - {'none'} for row in known]
        matched = Counter(row['anchor'] for row, kind in zip(known, kinds) if kind)
        ranked = sorted(matched.items(), key=lambda item: (-item[1], item[0]))
        scores = [boolean(row.get('good_gt_score')) for row, kind in zip(known, kinds) if kind]
        result[tier] = {'known': len(known), 'total': len(rows), 'matched': sum(matched.values()), 'names': len(matched),
                        'gt_known': sum(score is not None for score in scores), 'gt_good': sum(score is True for score in scores),
                        **{kind: sum(kind in found for found in kinds) for kind in ('website', 'x', 'telegram')},
                        'top_anchors': [{'anchor': anchor, 'matched': count} for anchor, count in ranked[:3]],
                        'top_fixed': [{'anchor': anchor, 'matched': count} for anchor, count in ranked if anchor in fixed][:3]}
    # The bar the copies are held to, applied to the real thing: names with a Solana token CoinGecko lists.
    real = [number(row.get('real_token_gt_score')) for row in anchors if boolean(row.get('has_listed_solana_mint'))]
    known = [score for score in real if score is not None]
    result['real_tokens'] = {'names': len(real), 'known': len(known), 'good': sum(score >= GOOD_GT_SCORE for score in known)}
    return result


def usd_in_quiet_copies(copies, anchors=(), pairs=()):
    """Per tier: of the USD put in by buyers who sold nothing in complete first-48-hour windows (as in H5), the part in copies with no trade in the 24 hours before the snapshot (24 h volume 0 on /tokens/multi); copies whose volume was not read are counted apart. Also how many of all copies with a known volume had no trade in those 24 hours."""
    result = {}
    for tier in TIERS:
        rows = [row for row in copies if row['tier'] == tier]
        measured = [row for row in rows if row.get('coverage') == 'complete' and dollars(row.get('stuck_buyer_usd')) is not None]
        known = [row for row in rows if dollars(row.get('volume_24h_usd')) is not None]
        quiet = [row for row in measured if dollars(row.get('volume_24h_usd')) == 0]
        unread = [row for row in measured if dollars(row.get('volume_24h_usd')) is None]
        total = lambda group: money(sum((dollars(row['stuck_buyer_usd']) for row in group), Decimal(0))) if group else None
        read = [row for row in measured if dollars(row.get('volume_24h_usd')) is not None]
        result[tier] = {'usd_kept': total(measured), 'measured': len(measured),
                        'quiet_usd': total(quiet) if quiet else (0.0 if read else None),
                        'quiet': len(quiet), 'unread': len(unread), 'unread_usd': total(unread),
                        'volume_known': len(known), 'no_trade_24h': sum(dollars(row['volume_24h_usd']) == 0 for row in known),
                        'total': len(rows)}
    return result


HEADLINES = [
    ('H1', other_chain_lookalikes, ('copies.csv', 'anchors.csv')),
    ('H2', repeat_creators, ('copies.csv',)),
    ('H3', high_volume_launchers, ('copies.csv',)),
    ('H5', usd_kept_lookalike, ('copies.csv',)),
    ('H6', no_sells_seen, ('copies.csv',)),
    ('H7', tier_precision_recall, ('copies.csv', 'labels/pairs.csv')),
    ('H8', coverage, ('copies.csv', 'anchors.csv')),
    ('H9', coin_link_copies, ('copies.csv', 'anchors.csv')),
    ('H10', usd_in_quiet_copies, ('copies.csv',)),
]


def display(value):
    return 'not measured' if value is None else str(value)


def percent(value):
    return 'not measured' if value is None else f'{100 * value:.2f}%'


def claim_text(claim_id, value):
    if claim_id == 'H1':
        top = ', '.join(f"{row['anchor']} ({row['copies']})" for row in value['top_anchors']) or 'none'
        big = ', '.join(f"{row['anchor']} ({row['copies']})" for row in value.get('top_fixed', []))
        return (f"{value['copies']} lookalikes of {value['anchors']} coins CoinGecko lists with no Solana address; top: {top}"
                + (f"; big coins from other chains: {big}." if big else '.'),
                f"{value['lookalike_copies'] - value['listing_unknown']} of {value['lookalike_copies']} listing statuses known")
    if claim_id == 'H2':
        top = value['top_wallet']
        detail = (f" Top wallet {top['creator']}: {len(top['anchors'])} anchors ({', '.join(top['anchors'])}), "
                  f"{top['copies']} distinct mints, {top['creation_signatures']} with creation signatures." if top else '')
        return (f"{value['wallets']} repeat creator wallets.{detail}",
                f"{value['eligible_creators']} eligible creators; {value['rate_unknown_creators']} have unknown volume")
    if claim_id == 'H3':
        return (f"{value['wallets']} high-volume launcher wallets; {value['copies']} of {value['total_copies']} copies "
                f"({percent(value['share'])}) list one in either role.",
                f"{value['total_copies'] - value['volume_unknown_copies']} of {value['total_copies']} volume statuses known")
    if claim_id == 'H5':
        statements, counts = [], []
        for tier in TIERS:
            row = value[tier]
            amount = 'not measured yet' if row['usd_kept'] is None else f"USD {row['usd_kept']:,.2f}"
            early = row.get('launch_second_usd')
            if early is not None and row['usd_kept'] is not None:
                amount += f", of which USD {early:,.2f} is 48-hour buy volume by wallets whose first buy came in the launch second"
                if row.get('after_launch_usd') is not None:
                    amount += f" and USD {row['after_launch_usd']:,.2f} by wallets that first bought later"
            top = row.get('top_creators') or []
            if top and row['usd_kept'] is not None:
                amount += "; the most by one creator's copies: " + ', '.join(
                    f"USD {item['usd']:,.2f} in {item['copies']} copies of {item['creator']}" for item in top)
            statements.append(f"{tier}: USD bought by buyers with no sale in the trade rows {amount}; {row['no_trades_seen']} had no trades seen")
            counts.append(f"{row['measured']} of {row['total']} {tier} copies measured; "
                          f"launch-second split known for {row.get('split_known', 0)} of them")
        return '; '.join(statements) + '.', '; '.join(counts)
    if claim_id == 'H6':
        return ('; '.join(f"{tier}: {value[tier]['true']} of {value[tier]['known']} known flags show no sells seen in 48 h"
                          for tier in TIERS) + '.',
                '; '.join(f"{tier}: {value[tier]['known']} of {value[tier]['total']} flags known" for tier in TIERS))
    if claim_id == 'H7':
        precisions = '; '.join(f"{tier} precision {percent(value['precision'][tier]['value'])} "
                               f"({value['precision'][tier]['copy']}/{value['precision'][tier]['scored']})" for tier in TIERS)
        return (f"{precisions}; classification recall among retrieved candidates {percent(value['recall'])} "
                f"({value['found']}/{value['labelled_copies']}); discovery is bounded by the 10-page search cap.",
                f"{value['labelled']} scored of {value['total_pairs']} pairs; {value['unsure']} unsure, "
                f"{value['derivative']} derivative, {value['blank']} blank; {value['absent_pairs']} absent predict negative")
    if claim_id == 'H10':
        statements, counts = [], []
        for tier in TIERS:
            row = value[tier]
            if row['quiet_usd'] is None or row['usd_kept'] is None:
                statements.append(f"{tier}: 24 h volume of measured copies not read yet")
                counts.append(f"{tier}: 24 h volume read for {row['volume_known']} of {row['total']} copies; "
                              f"{row['unread']} measured copies unread")
                continue
            quiet, kept = f"USD {row['quiet_usd']:,.2f}", f"USD {row['usd_kept']:,.2f}"
            statements.append(f"{tier}: {quiet} of the {kept} bought by buyers with no sale in the trade rows is in {row['quiet']} of "
                              f"{row['measured']} measured copies with no trade in the 24 hours before the snapshot; "
                              f"{row['no_trade_24h']} of {row['volume_known']} copies with a known 24 h volume had no trade")
            counts.append(f"{tier}: 24 h volume read for {row['volume_known']} of {row['total']} copies; "
                          f"{row['unread']} measured copies unread")
        return '; '.join(statements) + '.', '; '.join(counts)
    if claim_id == 'H9':
        statements = []
        for tier in TIERS:
            row = value[tier]
            top = ', '.join(f"{item['anchor']} ({item['matched']})" for item in row['top_anchors'])
            big = ', '.join(f"{item['anchor']} ({item['matched']})" for item in row.get('top_fixed', []))
            statements.append(f"{tier}: {row['matched']} of {row['known']} copies whose token info was read list the "
                              f"coin's own website, X account or Telegram (website {row['website']}, X {row['x']}, "
                              f"Telegram {row['telegram']})"
                              + (f"; {row['gt_good']} of {row['gt_known']} of them with a GT Score read had 75 or more, "
                                 f"the bar of megafilter's good_gt_score check" if row.get('gt_known') else '')
                              + (f"; top: {top}" if top else '')
                              + (f"; big coins from other chains: {big}" if big else ''))
        real = value.get('real_tokens') or {}
        if real.get('known'):
            statements.append(f"real tokens: {real['good']} of {real['known']} Solana tokens CoinGecko lists for these "
                              f"names with a GT Score read had 75 or more")
        return ('; '.join(statements) + '.',
                '; '.join(f"{tier}: {value[tier]['known']} of {value[tier]['total']} token info read" for tier in TIERS)
                + (f"; real tokens: {real['known']} of {real['names']} GT Scores read" if real.get('names') else ''))
    creators, windows, names = value['creators'], value['windows'], value['names']
    return (f"{value['copies']} copies; creators: " + ', '.join(f'{key} {count}' for key, count in creators.items())
            + '; windows: ' + ', '.join(f'{key} {count}' for key, count in windows.items())
            + f"; today's search returned {value['search']['returned']}, seen earlier but not returned "
            f"{value['search']['not_returned']} of {value['search'].get('seen_earlier', 0)} first seen on an earlier day, "
            f"unknown {value['search']['unknown']}"
            + f"; names fully searched {names['fully_searched']}, page capped {names['page_capped']}, other {names['other']}.",
            f"{value['copies']} copy rows; {names['total']} anchor rows")


def summarize(copies, anchors, pairs):
    claims = {}
    for claim_id, function, files in HEADLINES:
        value = function(copies, anchors, pairs)
        statement, count = claim_text(claim_id, value)
        claims[claim_id] = {'value': value, 'definition': function.__doc__, 'function': function.__name__,
                            'files': list(files), 'statement': statement, 'count': count}
    return {'schema_version': 1, 'claims': claims}


def write_claims(path, summary, out, pairs_path):
    def cell(value):
        return str(value).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('|', '\\|').replace('\n', ' ')

    lines = ['# Copycat Census claims', '',
             'Counts use anchor/mint pairs unless stated otherwise. Blank values are unknown and excluded.',
             f'Definitions and exact values are in `{Path(out) / "summary.json"}`. Recheck: `python3 -m census.recheck`.', '',
             '| Claim id | Statement | Source files | Function in census.derived | Count behind claim |',
             '| --- | --- | --- | --- | --- |']
    for claim_id, entry in summary['claims'].items():
        sources = [str(pairs_path if name == 'labels/pairs.csv' else Path(out) / name) for name in entry['files']]
        lines.append('| ' + ' | '.join(cell(value) for value in
                     (claim_id, entry['statement'], ', '.join(sources), entry['function'], entry['count'])) + ' |')
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--snapshot', type=Path, help='Snapshot directory or snapshot JSON file.')
    parser.add_argument('--out', type=Path, default=Path('data/derived'))
    parser.add_argument('--pairs', type=Path, default=Path('labels/pairs.csv'))
    parser.add_argument('--claims', type=Path)
    args = parser.parse_args(argv)
    try:
        if not args.pairs.is_file():
            raise ValueError('Labelled pairs CSV is required.')
        if args.snapshot:
            source = args.snapshot / 'snapshot.json' if args.snapshot.is_dir() else args.snapshot
            snapshot = json.loads(source.read_text(encoding='utf-8'))
            write_csv(args.out / 'copies.csv', COPY_FIELDS, copy_rows(snapshot))
            write_csv(args.out / 'anchors.csv', ANCHOR_FIELDS, anchor_rows(snapshot))
            listed = link_list_rows(snapshot)
            write_csv(args.out / 'coin_links.csv', LINK_LIST_FIELDS, listed)
            write_json(args.out / 'coin_links.json', {'snapshot_date': snapshot['date'], 'fields': LINK_LIST_FIELDS,
                                                      'rows': listed})
        # Headline values are always computed by reading the CSVs, never snapshot summaries.
        copies = read_csv(args.out / 'copies.csv', COPY_FIELDS)
        anchors = read_csv(args.out / 'anchors.csv', ANCHOR_FIELDS)
        summary = summarize(copies, anchors, read_pairs(args.pairs))
        write_json(args.out / 'summary.json', summary)
        if args.claims:
            write_claims(args.claims, summary, args.out, args.pairs)
    except (OSError, ValueError, KeyError, TypeError):
        print('Unable to build derived claims; check snapshot, CSV files and labels.')
        return 1
    print(f'Derived claims written; {len(copies)} copy rows, {len(anchors)} anchor rows.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
