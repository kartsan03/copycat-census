"""Case data for pages: the official-link finding, the big coins, the Warren case, one creator's FluxBeam copies and
the money reconcile, as one JSON file.

Every number is read from a committed file (named in each section's `source`), and the sums are checked here, so a page
can show these numbers without retyping them. Nothing here is page copy beyond short labels.

Rebuild:  python3 -m census.stories --out data/derived/stories.json
"""

import argparse
import csv
import json
import sys
from pathlib import Path

from .feed import ATTRIBUTION as FEED_ATTRIBUTION

ATTRIBUTION = FEED_ATTRIBUTION + '; chain reads: Solana public RPC'
OUTCOMES = ['sold on chain', 'sent out of its account', 'burned', 'held at the end of the window',
            'received without paying', 'no copy moved in its own accounts', 'not read']
SOURCES = {'summary': 'data/derived/summary.json', 'copies': 'data/derived/copies.csv',
           'case': 'docs/cases/warren_kEDx.json', 'case_result': 'docs/cases/warren_kEDx.result.json',
           'reconcile': 'docs/audit/reconcile_1206/result.json', 'funding': 'docs/audit/funding_9xkt_1205.json'}


class Mismatch(ValueError):
    pass


def check(condition, message):
    if not condition:
        raise Mismatch(message)


def number(value):
    """A case result value as a number ('5,047.07' -> 5047.07, '200 of 200' -> 200); None when it is not one."""
    head = str(value).split(' of ')[0].replace(',', '')
    try:
        return int(head) if head.lstrip('-').isdigit() else float(head)
    except ValueError:
        return None


def official_links(claims):
    h9 = claims['H9']['value']
    look, real = h9['lookalike'], h9['real_tokens']
    check(look['gt_known'] <= look['matched'] <= look['known'] <= look['total'], 'H9 counts out of order')
    check(real['good'] <= real['known'], 'H9 real-token counts out of order')
    return {'source': SOURCES['summary'] + ' claims.H9',
            'lookalikes': look['total'], 'links_read': look['known'], 'list_the_coins_own_links': look['matched'],
            'names': look['names'], 'by_link': {key: look[key] for key in ('website', 'x', 'telegram')},
            'top_big_coins': look['top_fixed'], 'top_names': look['top_anchors'],
            'quality_vs_identity': {
                'rule': 'GeckoTerminal GT Score of 75 or more',
                'lookalikes_listing_links': {'pass': look['gt_good'], 'scored': look['gt_known']},
                'real_solana_tokens': {'pass': real['good'], 'scored': real['known']}}}


def big_coins(claims):
    h1 = claims['H1']['value']
    return {'source': SOURCES['summary'] + ' claims.H1', 'lookalikes_of_other_chain_coins': h1['copies'],
            'coins': h1['anchors'], 'top_big_coins': h1['top_fixed'], 'top_names': h1['top_anchors'],
            'all_lookalikes': h1['lookalike_copies']}


def warren(case, result, claims):
    check(result['mint'] == case['mint'] and result['case'] == case['case'], 'case result is for another case')
    check(result['all_pass'], 'a Warren case check failed on its last run')
    checks = {item['name']: {row['check']: number(row['value']) for row in item['results']} for item in result['checks']}
    launch, sells = case['checks']
    buy, sell = checks[launch['name']], checks[sells['name']]
    creators = {row['creator']: row for row in claims['H5']['value']['lookalike']['top_creators']}
    check(case['creator'] in creators, 'Warren creator is not in H5 top creators')
    return {'source': f"{SOURCES['case']} + {SOURCES['case_result']} (checked {result['checked_at']}) + "
                      f"{SOURCES['summary']} claims.H5",
            'anchor': case['anchor'], 'mint': case['mint'], 'creator': case['creator'], 'pool': case['pool'],
            'launch': {'second': launch['second'], 'buyer': launch['wallet'], 'transactions': len(launch['txs']),
                       'sol_into_pool': buy['SOL into the pool'], 'tokens_out_of_pool': buy['copy tokens out of the pool']},
            'sell': {'second': sells['second'], 'transactions': len(sells['txs']),
                     'wallets': sell['wallets that gave up the copy'], 'sold_everything': sell['sold everything they held'],
                     'sol_out_of_pool': sell['SOL out of the pool'],
                     'token_accounts_opened_by_buyer': sell[next(k for k in sell if k.startswith('token account opened'))]},
            'flow': flow(result, launch, sells, sell),
            'transactions': len(launch['txs']) + len(sells['txs']), 'checks': sum(len(item['results']) for item in result['checks']),
            'buy_value_no_sale_usd': creators[case['creator']]['usd'],
            'recheck': f"python3 -m census.case {SOURCES['case']} --json"}


def flow(result, launch, sells, sell):
    """The case's transactions in slot order, for a flow chart; their sums must equal the checked totals."""
    rows = result.get('flows') or {}
    check(launch['name'] in rows and sells['name'] in rows, 'case result has no per-transaction flows (rerun with --json)')
    buy = [row for row in rows[launch['name']] if row['read']]
    out = [row for row in rows[sells['name']] if row['read']]
    check(len(out) == len(sells['txs']) and len(buy) == len(launch['txs']), 'some case transactions were not read')
    check(abs(sum(row['pool_sol'] for row in out) + sell['SOL out of the pool']) < 0.01, 'sell flows do not add up to SOL out')
    wallets = {seller['wallet'] for row in out for seller in row['sellers']}
    check(len(wallets) == sell['wallets that gave up the copy'], 'sell flows do not name every selling wallet')
    return {'launch': [{'slot': row['slot'], 'signature': row['signature'], 'pool_sol': row['pool_sol'],
                        'pool_tokens': row['pool_tokens']} for row in buy],
            'sell': [{'slot': row['slot'], 'signature': row['signature'], 'pool_sol': row['pool_sol'],
                      'wallets': len(row['sellers']), 'tokens': round(sum(seller['tokens'] for seller in row['sellers']), 6)}
                     for row in out],
            'sell_slots': len({row['slot'] for row in out}),
            'tokens_sold': round(sum(seller['tokens'] for row in out for seller in row['sellers']), 6)}


def creator_copies(claims, funding, reconcile):
    creator = funding['creator']
    top = {row['creator']: row for row in claims['H5']['value']['lookalike']['top_creators']}
    check(creator in top, 'funding creator is not in H5 top creators')
    drawn = [pair for pair in reconcile['pairs'] if pair['creator'] == creator]
    burned = sum(1 for pair in drawn if pair['events'].get('bought and burned in one transaction'))
    outcome = funding['outcome']
    check(sum(row['wallets'] for row in outcome.values()) == funding['wallets'], 'funding wallets do not add up')
    check(abs(sum(row['usd'] for row in outcome.values()) - funding['usd']) < 0.05, 'funding dollars do not add up')
    return {'source': f"{SOURCES['summary']} claims.H5 + {SOURCES['funding']} + {SOURCES['reconcile']}",
            'creator': creator, 'pools': 'FluxBeam', 'copies': top[creator]['copies'],
            'buy_value_no_sale_usd': top[creator]['usd'],
            'funding': {'read': funding['read'], 'wallets': funding['wallets'], 'usd': funding['usd'], 'outcome': outcome,
                        'creator_funded_window': funding['creator_linked_first_funding'],
                        'buy_and_burn_sample': {key: funding['buy_and_burn_sample'][key] for key in ('wallets', 'outcome')}},
            'drawn_pairs': {'pairs': len(drawn), 'bought_and_burned_in_one_transaction': burned}}


def money(reconcile):
    summary = reconcile['summary']
    strata = {}
    for name, label in (('largest 50', 'largest_50'), ('drawn by buy value', 'drawn_40')):
        outcomes = summary['by_outcome'][name]
        check(set(outcomes) <= set(OUTCOMES), f'unknown outcome in {name}')
        pairs = sum(row['pairs'] for row in outcomes.values())
        usd = round(sum(row['usd'] for row in outcomes.values()), 2)
        strata[label] = {'pairs': pairs, 'usd': usd,
                         'outcomes': [{'outcome': key, **outcomes[key]} for key in OUTCOMES if outcomes.get(key, {}).get('pairs')]}
    check((strata['largest_50']['pairs'], strata['drawn_40']['pairs']) == (50, 40), 'reconcile strata are not 50 + 40 pairs')
    check(summary['not_read'] == 0, 'some reconcile pairs were not read')
    covered = round(strata['largest_50']['usd'] + strata['drawn_40']['usd'], 2)
    check(abs(covered - summary['covered_usd']) < 0.01, 'reconcile outcomes do not add up to the covered dollars')
    not_read = round(summary['population_usd'] - covered, 2)
    check(abs(not_read - summary['unknown_usd']) < 0.01, 'reconcile population minus covered is not the unread dollars')
    return {'source': SOURCES['reconcile'], 'population': {'pairs': summary['population'], 'usd': summary['population_usd']},
            'largest_50': strata['largest_50'], 'drawn_40': strata['drawn_40'], 'not_read_usd': not_read,
            'note': 'Two samples, shown apart: the 50 largest pairs by dollars, and 40 others drawn in proportion to buy value '
                    '(seed 1206). Buy value is not money lost or still held.'}


def snapshot_date(copies):
    with open(copies, newline='', encoding='utf-8') as handle:
        dates = {row['snapshot_date'] for row in csv.DictReader(handle)}
    check(len(dates) == 1, 'copies.csv holds more than one snapshot date')
    return dates.pop()


def build(root='.'):
    root = Path(root)
    load = lambda key: json.loads((root / SOURCES[key]).read_text(encoding='utf-8'))
    claims = load('summary')['claims']
    reconcile, funding = load('reconcile'), load('funding')
    return {'schema_version': 1, 'snapshot_date': snapshot_date(root / SOURCES['copies']), 'attribution': ATTRIBUTION,
            'official_links': official_links(claims), 'big_coins': big_coins(claims),
            'warren': warren(load('case'), load('case_result'), claims),
            'creator_9xkt': creator_copies(claims, funding, reconcile), 'money': money(reconcile)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--root', default='.')
    parser.add_argument('--out', default='data/derived/stories.json')
    args = parser.parse_args(argv)
    stories = build(args.root)
    Path(args.out).write_text(json.dumps(stories, indent=1, ensure_ascii=False) + '\n', encoding='utf-8')
    print(f"stories: {args.out} (snapshot {stories['snapshot_date']}, {len(stories) - 3} sections)")
    return 0


if __name__ == '__main__':
    sys.exit(main())
