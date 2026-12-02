"""Entirely invented derived example for judges without API access."""

from datetime import datetime, timedelta

from .common import UTC, iso
from .labels import evaluate
from .metrics import anchor_metrics, repeat_creators, trade_metrics
from .trend import trend_metrics


def demo_snapshot():
    as_of = datetime(2026, 12, 2, 12, tzinfo=UTC)
    anchors = []
    for index, symbol in enumerate(('MUSE', 'LUMA')):
        launch = as_of - timedelta(days=3 + index)
        mint = 'DEMO' + symbol + 'Copy'
        trades = [{'id': f'demo-{index}-{number}', 'attributes': {
            'block_timestamp': iso(launch + timedelta(minutes=number)),
            'tx_from_address': f'DEMOBuyer{number}', 'kind': 'buy', 'volume_in_usd': str(10 + number),
        }} for number in range(6)]
        row = {'mint': mint, 'symbol': symbol, 'name': symbol + ' synthetic copy',
               'pool': 'DEMO' + symbol + 'Pool', 'pools': ['DEMO' + symbol + 'Pool'],
               'launch_time': iso(launch), 'coin_id': None, 'match': 'exact',
               'classification': 'copy', 'official_reason': None,
               'tier': 'ticker_share', 'launchpad': 'other',
               'creation_signature': None, 'fee_payer': 'DEMOSharedCreator',
               'creator_method': 'fee_payer', 'launched_via': None,
               'creator_status': 'oldest_available_fee_payer',
               'token_info': {'coin_id': None, 'status': 'available'},
               'metrics': trade_metrics(trades, iso(launch), 'DEMOSharedCreator', now=as_of, mint=mint)}
        anchor = {'id': symbol.lower(), 'symbol': symbol, 'name': symbol + ' (invented)',
                  'coin_ids': [], 'official_mints': [], 'sources': ['synthetic example'],
                  'candidates': [row], 'search_status': 'exhausted', 'search_pages': 2}
        anchor['summary'] = anchor_metrics(anchor['candidates'], as_of)
        anchor['trend'] = trend_metrics(anchor, as_of, (None, {}))
        anchors.append(anchor)
    return {'schema_version': 1, 'date': as_of.date().isoformat(), 'as_of': iso(as_of),
            'demo': True, 'status': 'demo', 'warnings': ['Synthetic example. All names, wallets and numbers are invented.'],
            'anchors': anchors, 'repeat_creators': repeat_creators(anchors), 'high_volume_launchers': [],
            'coverage': {'requested_anchors': 2, 'search_page_limit': 10, 'trade_page_limit': 20, 'signature_page_limit': 5},
            'validation': evaluate(anchors, []), 'calls_this_run': {'cg': 0, 'rpc': 0}}
