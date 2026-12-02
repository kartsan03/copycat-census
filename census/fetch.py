"""Paced, cached HTTP and the daily derived-snapshot command (stdlib only)."""

import argparse
import fcntl
import hashlib
import http.client
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import timedelta
from pathlib import Path

from .classify import classify_candidates, listed_mints, load_official, select_anchors
from .common import iso, parse_time, utcnow, write_json
from .metrics import anchor_metrics, repeat_creators, trade_metrics

CG_BASE = 'https://pro-api.coingecko.com/api/v3'
RPC_DEFAULT = 'https://api.mainnet-beta.solana.com'


class FetchError(Exception):
    """Only constant, credential-free messages cross the transport boundary."""


class DailyCapReached(FetchError):
    pass


class Client:
    def __init__(self, cache='data/cache', daily_cap=4000, *, opener=None,
                 now=utcnow, sleep=time.sleep, monotonic=time.monotonic, retries=3):
        self.cache = Path(cache)
        self.cache.mkdir(parents=True, exist_ok=True)
        self.daily_cap = daily_cap
        self.opener = opener or urllib.request.urlopen
        self.now, self.sleep, self.monotonic = now, sleep, monotonic
        self.retries = retries
        self.last = {}
        self.calls = {'cg': 0, 'rpc': 0}

    def clean(self, value):
        # Never retain a server echo of credentials, even in the private cache.
        secrets = [os.environ.get('COINGECKO_API_KEY', ''), os.environ.get('SOLANA_RPC_URL', '')]
        if isinstance(value, str):
            for secret in secrets:
                if secret:
                    value = value.replace(secret, '[redacted]')
            return value
        if isinstance(value, list):
            return [self.clean(item) for item in value]
        if isinstance(value, dict):
            return {self.clean(key): self.clean(item) for key, item in value.items()}
        return value

    def _reserve_cg_call(self):
        # Count attempts, including retries, across runs and processes on this host.
        path = self.cache / ('cg-calls-' + self.now().date().isoformat() + '.json')
        with path.open('a+', encoding='utf-8') as stream:
            fcntl.flock(stream, fcntl.LOCK_EX)
            stream.seek(0)
            content = stream.read()
            try:
                count = json.loads(content)['calls'] if content else 0
                if not isinstance(count, int) or count < 0:
                    raise ValueError
            except (ValueError, KeyError, TypeError):
                raise FetchError('Daily call ledger is invalid; refusing uncounted requests.') from None
            if count >= self.daily_cap:
                raise DailyCapReached('Daily CoinGecko call cap reached; snapshot is partial.')
            stream.seek(0)
            stream.truncate()
            json.dump({'calls': count + 1}, stream)
            stream.flush()
            os.fsync(stream.fileno())

    def _pace(self, service):
        interval = 0.25 if service == 'cg' else 0.5
        if service in self.last:
            delay = interval - (self.monotonic() - self.last[service])
            if delay > 0:
                self.sleep(delay)
        self.last[service] = self.monotonic()

    def _request(self, url, service, body=None, fresh=False):
        encoded = json.dumps(body, sort_keys=True).encode() if body is not None else None
        digest = hashlib.sha256(url.encode() + (encoded or b'')).hexdigest()
        path = self.cache / (digest + '.json')
        try:
            cached = json.loads(path.read_text(encoding='utf-8'))
            if not fresh and cached['date'] == self.now().date().isoformat():
                return self.clean(cached['response'])
        except (OSError, ValueError, KeyError, TypeError):
            pass
        for attempt in range(self.retries + 1):
            headers = {'Accept': 'application/json', 'User-Agent': 'Copycat-Census/0.1'}
            if service == 'cg':
                key = os.environ.get('COINGECKO_API_KEY')
                if not key:
                    raise FetchError('Set COINGECKO_API_KEY before fetching live data.')
                headers['x-cg-pro-api-key'] = key
            else:
                headers['Content-Type'] = 'application/json'
            self._pace(service)
            if service == 'cg':
                self._reserve_cg_call()
            self.calls[service] += 1
            delay = min(2 ** attempt, 30)
            try:
                request = urllib.request.Request(url, data=encoded, headers=headers)
                with self.opener(request, timeout=30) as response:
                    data = json.loads(response.read())
                if service == 'rpc' and isinstance(data, dict) and ('error' in data or data.get('result') is None):
                    raise FetchError('RPC returned an error or unavailable result.')
                if service == 'cg' and isinstance(data, dict) and ('error' in data or 'status' in data):
                    raise FetchError('CoinGecko returned an API error.')
                data = self.clean(data)
                write_json(path, {'date': self.now().date().isoformat(), 'response': data})
                return data
            except urllib.error.HTTPError as error:
                retry = error.code == 429 or 500 <= error.code < 600
                if error.code == 429:
                    try:
                        delay = max(delay, min(float(error.headers.get('Retry-After', '0')), 60))
                    except (ValueError, TypeError, AttributeError):
                        pass
                error.close()
                if not retry:
                    raise FetchError('HTTP request failed; check API access and endpoint availability.') from None
            except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError, FetchError):
                pass
            if attempt < self.retries:
                self.sleep(delay)
        raise FetchError('Request failed after retries; response details withheld to protect credentials.') from None

    def cg(self, path, fresh=False, **params):
        query = urllib.parse.urlencode(sorted(params.items()))
        return self._request(CG_BASE + path + ('?' + query if query else ''), 'cg', fresh=fresh)

    def rpc(self, method, params):
        return self._request(os.environ.get('SOLANA_RPC_URL') or RPC_DEFAULT, 'rpc',
                             {'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params})['result']


def fetch_trades(client, mint, start, end, max_pages=20):
    """The API permits a <=30-day window; historical availability is plan-dependent."""
    end = min(end, client.now())
    if start >= end:
        return {'data': [], 'complete': False, 'reason': 'window_not_started'}
    if end - start > timedelta(days=30):
        raise ValueError('Trade window must not exceed 30 days.')
    rows, seen = [], set()
    cursor = None
    for _ in range(max_pages):
        # The API accepts UNIX seconds or YYYY-MM-DDTHH:MM; ISO with seconds and "Z" gets 400 "Invalid from".
        params = {'from': int(start.timestamp()), 'to': int(end.timestamp()), 'per_page': 300}
        if cursor:
            params['cursor'] = cursor
        try:
            response = client.cg('/onchain/networks/solana/tokens/' + urllib.parse.quote(mint, safe='') + '/trades/range', **params)
            if not isinstance(response.get('data'), list):
                raise FetchError('Missing trade data.')
        except DailyCapReached:
            raise
        except FetchError:
            return {'data': rows, 'complete': False, 'reason': 'trades_unavailable'}
        rows.extend(response['data'])
        cursor = (response.get('meta') or {}).get('next_cursor')
        if not cursor:
            return {'data': rows, 'complete': True, 'reason': None}
        if cursor in seen:
            return {'data': rows, 'complete': False, 'reason': 'repeated_cursor'}
        seen.add(cursor)
    return {'data': rows, 'complete': False, 'reason': 'trade_page_cap'}


def fetch_creator(client, mint, max_pages=5, page_size=1000):
    """Fee payer of the oldest available successful transaction: a creator proxy."""
    before, oldest = None, None
    for _ in range(max_pages):
        options = {'limit': page_size, 'commitment': 'finalized'}
        if before:
            options['before'] = before
        try:
            rows = client.rpc('getSignaturesForAddress', [mint, options])
        except FetchError:
            return {'wallet': 'unknown', 'status': 'rpc_unavailable'}
        if not isinstance(rows, list):
            return {'wallet': 'unknown', 'status': 'rpc_unavailable'}
        for row in rows:
            if row.get('signature') and row.get('err') is None:
                oldest = row['signature']
        if len(rows) < page_size:
            break
        next_before = rows[-1].get('signature')
        if not next_before or next_before == before:
            return {'wallet': 'unknown', 'status': 'signature_page_cap'}
        before = next_before
    else:
        return {'wallet': 'unknown', 'status': 'signature_page_cap'}
    if not oldest:
        return {'wallet': 'unknown', 'status': 'no_signatures'}
    try:
        transaction = client.rpc('getTransaction', [oldest, {
            'encoding': 'jsonParsed', 'maxSupportedTransactionVersion': 1, 'commitment': 'finalized',
        }])
        if transaction.get('meta', {}).get('err'):
            return {'wallet': 'unknown', 'status': 'transaction_failed'}
        keys = transaction.get('transaction', {}).get('message', {}).get('accountKeys', [])
        wallet = keys[0].get('pubkey') if keys and isinstance(keys[0], dict) else keys[0] if keys else None
        return {'wallet': wallet or 'unknown', 'status': 'oldest_available_fee_payer' if wallet else 'transaction_unavailable'}
    except (FetchError, AttributeError, TypeError):
        return {'wallet': 'unknown', 'status': 'transaction_unavailable'}


def build_snapshot(client, *, anchors=10, search_pages=10, trade_pages=20, rpc_pages=5,
                   official_path='labels/known_official.csv', pairs_path='labels/pairs.csv'):
    from .labels import evaluate, read_pairs

    as_of = client.now()
    snapshot = {'schema_version': 1, 'date': as_of.date().isoformat(), 'as_of': iso(as_of),
                'demo': False, 'status': 'complete', 'warnings': [], 'anchors': [],
                'coverage': {'requested_anchors': anchors, 'search_page_limit': search_pages,
                             'trade_page_limit': trade_pages, 'signature_page_limit': rpc_pages}}
    enriched = {}
    try:
        # Listing availability is required before calling any unlisted token a copy.
        coins = client.cg('/coins/list', include_platform='true')
        if not isinstance(coins, list):
            raise FetchError('CoinGecko listing unavailable; classification stopped.')
        trending = client.cg('/search/trending', show_max='coins')
        pools = client.cg('/onchain/networks/solana/trending_pools', include='base_token')
        selected = select_anchors(trending, pools, coins, anchors)
        official = listed_mints(coins)
        exceptions = load_official(official_path)
        # Keep all selected anchors in a partial snapshot, including unsearched ones.
        for anchor in selected:
            anchor.update(candidates=[], search_status='not_started', search_pages=0)
        snapshot['anchors'] = selected
        for anchor in selected:
            responses = []
            anchor['search_status'] = 'search_page_cap'
            for page in range(1, search_pages + 1):
                try:
                    response = client.cg('/onchain/search/pools', query=anchor['symbol'], network='solana',
                                         include='base_token', page=page)
                    if not isinstance(response.get('data'), list):
                        raise FetchError('Pool search data unavailable.')
                except DailyCapReached:
                    anchor['search_status'] = 'daily_cap'
                    raise
                except FetchError:
                    anchor['search_status'] = 'search_unavailable'
                    snapshot['warnings'].append('One name has incomplete pool-search coverage.')
                    break
                responses.append(response)
                anchor['search_pages'] = page
                anchor['candidates'] = classify_candidates(anchor, responses, official, exceptions)
                if not response['data']:
                    anchor['search_status'] = 'exhausted'
                    break
            for row in anchor['candidates']:
                if row['classification'] != 'copy':
                    continue
                if row['mint'] in enriched:
                    # A token cannot be an exact symbol match for two distinct normalized names.
                    row.update(enriched[row['mint']])
                    continue
                launch = parse_time(row['launch_time'])
                info_status = 'unavailable'
                try:
                    info = client.cg('/onchain/networks/solana/tokens/' + urllib.parse.quote(row['mint'], safe=''))
                    attr = info.get('data', {}).get('attributes', {})
                    info_status = 'available' if attr.get('address') == row['mint'] else 'unavailable'
                    row['token_info'] = {'coin_id': attr.get('coingecko_coin_id'), 'status': info_status}
                    if info_status == 'available' and attr.get('coingecko_coin_id') in anchor['coin_ids']:
                        row.update(classification='official', official_reason='anchor CoinGecko identity')
                        continue
                except DailyCapReached:
                    raise
                except FetchError:
                    row['token_info'] = {'coin_id': None, 'status': info_status}
                creator = fetch_creator(client, row['mint'], max_pages=rpc_pages)
                row['creator_status'] = creator['status']
                # Preserve resolved creator evidence even if the quota ends during trades.
                row['metrics'] = trade_metrics([], row['launch_time'], creator['wallet'], now=as_of,
                                               complete=False, reason='not_fetched')
                if launch:
                    result = fetch_trades(client, row['mint'], launch, min(launch + timedelta(hours=48), as_of), trade_pages)
                else:
                    result = {'data': [], 'complete': False, 'reason': 'missing_launch'}
                row['metrics'] = trade_metrics(result['data'], row['launch_time'], creator['wallet'], now=as_of,
                                               complete=result['complete'], reason=result['reason'], mint=row['mint'])
                enriched[row['mint']] = {key: row[key] for key in ('metrics', 'creator_status', 'token_info')}
    except DailyCapReached:
        snapshot['status'] = 'partial'
        snapshot['warnings'].append('Daily CoinGecko call cap reached. Unfinished observations are unknown.')
    except FetchError:
        snapshot['status'] = 'partial'
        snapshot['warnings'].append('A required data source was unavailable. Check API access and retry.')
    for anchor in snapshot['anchors']:
        for row in anchor['candidates']:
            if row['classification'] == 'copy' and 'metrics' not in row:
                row['metrics'] = trade_metrics([], row['launch_time'], now=as_of, complete=False, reason='not_fetched')
        anchor['summary'] = anchor_metrics(anchor['candidates'], as_of)
    if any(anchor['search_status'] != 'exhausted' for anchor in snapshot['anchors']):
        snapshot['warnings'].append('Pool search is bounded; counts are observed minima, not an exhaustive token census.')
    unavailable = {'not_fetched', 'missing_launch', 'trades_unavailable', 'trade_page_cap',
                   'repeated_cursor', 'invalid_trades', 'window_not_started'}
    if any(row.get('metrics', {}).get('coverage') in unavailable
           for anchor in snapshot['anchors'] for row in anchor['candidates']):
        snapshot['status'] = 'partial'
        snapshot['warnings'].append('Some copy trade windows are unavailable or incomplete; their USD is excluded.')
    snapshot['repeat_creators'] = repeat_creators(snapshot['anchors'])
    snapshot['validation'] = evaluate(snapshot['anchors'], read_pairs(pairs_path))
    snapshot['calls_this_run'] = dict(client.calls)
    return client.clean(snapshot)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--anchors', type=int, default=10)
    parser.add_argument('--cache', type=Path, default=Path('data/cache'))
    parser.add_argument('--daily-cap', type=int, default=4000)
    parser.add_argument('--search-pages', type=int, default=10, choices=range(1, 11))
    parser.add_argument('--trade-pages', type=int, default=20)
    parser.add_argument('--rpc-pages', type=int, default=5)
    parser.add_argument('--official', type=Path, default=Path('labels/known_official.csv'))
    parser.add_argument('--pairs', type=Path, default=Path('labels/pairs.csv'))
    parser.add_argument('--demo', action='store_true', help='Synthetic offline example; never a live finding.')
    args = parser.parse_args(argv)
    if min(args.anchors, args.trade_pages, args.rpc_pages) < 1 or args.daily_cap < 0:
        parser.error('Limits must be positive (daily cap may be zero).')
    if args.demo:
        from .demo import demo_snapshot
        snapshot = demo_snapshot()
    else:
        client = Client(args.cache, args.daily_cap)
        snapshot = build_snapshot(client, anchors=args.anchors, search_pages=args.search_pages,
                                  trade_pages=args.trade_pages, rpc_pages=args.rpc_pages,
                                  official_path=args.official, pairs_path=args.pairs)
    write_json(args.out / 'snapshot.json', snapshot)
    print('Snapshot written; status=' + snapshot['status'] + ('; SYNTHETIC DEMO' if snapshot['demo'] else ''))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
