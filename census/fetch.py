"""Paced, cached HTTP and the daily derived-snapshot command (stdlib only)."""

import argparse
import fcntl
import hashlib
import http.client
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import timedelta
from pathlib import Path

from .anchors import registry_anchors
from .classify import classify_candidates, classify_token, coin_link_match, listed_mints, load_official
from .common import iso, parse_time, utcnow, write_json
from .metrics import (anchor_metrics, high_volume_launchers, repeat_creators, trade_metrics,
                      trade_observations)
from .solana import PUMP, bonding_curve, curve_creator, mint_facts
from .store import Store
from .trend import read_trends, trend_metrics

CG_BASE = 'https://pro-api.coingecko.com/api/v3'
RPC_DEFAULT = 'https://api.mainnet-beta.solana.com'


class FetchError(Exception):
    """Only constant, credential-free messages cross the transport boundary."""


class DailyCapReached(FetchError):
    pass


class Client:
    def __init__(self, cache='data/cache', daily_cap=6000, *, opener=None,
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
            return {'data': rows, 'complete': True, 'reason': None if rows else 'no_trades_seen'}
        if cursor in seen:
            return {'data': rows, 'complete': False, 'reason': 'repeated_cursor'}
        seen.add(cursor)
    return {'data': rows, 'complete': False, 'reason': 'trade_page_cap'}


def _fetch_fee_payer(client, mint, max_pages, page_size):
    result = {'fee_payer': None, 'creation_signature': None}

    def unknown(status):
        return {**result, 'status': status}

    before, oldest = None, None
    for _ in range(max_pages):
        options = {'limit': page_size, 'commitment': 'finalized'}
        if before:
            options['before'] = before
        try:
            rows = client.rpc('getSignaturesForAddress', [mint, options])
        except FetchError:
            return unknown('rpc_unavailable')
        if not isinstance(rows, list):
            return unknown('rpc_unavailable')
        for row in rows:
            if row.get('signature') and row.get('err') is None:
                oldest = row['signature']
        if len(rows) < page_size:
            break
        next_before = rows[-1].get('signature')
        if not next_before or next_before == before:
            return unknown('signature_page_cap')
        before = next_before
    else:
        return unknown('signature_page_cap')
    if not oldest:
        return unknown('no_signatures')
    result['creation_signature'] = oldest
    try:
        transaction = client.rpc('getTransaction', [oldest, {
            'encoding': 'jsonParsed', 'maxSupportedTransactionVersion': 1, 'commitment': 'finalized',
        }])
        if transaction.get('meta', {}).get('err'):
            return unknown('transaction_failed')
        keys = transaction.get('transaction', {}).get('message', {}).get('accountKeys', [])
        wallet = keys[0].get('pubkey') if keys and isinstance(keys[0], dict) else keys[0] if keys else None
        return {**result, 'fee_payer': wallet,
                'status': 'oldest_available_fee_payer' if wallet else 'transaction_unavailable'}
    except (FetchError, AttributeError, TypeError):
        return unknown('transaction_unavailable')


def fetch_creator(client, mint, max_pages=5, page_size=1000, curve=None):
    """Prefer the pump curve's creator; preserve the oldest available fee payer."""
    curve_wallet, curve_status = None, 'not_applicable'
    launchpad = 'bonk suffix' if mint.endswith('bonk') else 'other'
    if mint.endswith('pump') and curve:
        curve_wallet, curve_status, launchpad = curve['wallet'], curve['status'], curve['launchpad']
    elif mint.endswith('pump'):
        try:
            address, _ = bonding_curve(mint)
            account = client.rpc('getAccountInfo', [address, {'encoding': 'base64'}])['value']
            found = isinstance(account, dict) and account.get('owner') == PUMP
            curve_status = 'found' if found else 'absent'
            curve_wallet = curve_creator(account)
            launchpad = 'pump.fun' if found else 'pump suffix, no curve'
        except (FetchError, ValueError, KeyError, TypeError):
            curve_status, launchpad = 'unavailable', 'unknown'
    payer = _fetch_fee_payer(client, mint, max_pages, page_size)
    wallet = curve_wallet or payer['fee_payer'] or 'unknown'
    transient = payer['status'] in ('rpc_unavailable', 'transaction_unavailable', 'transaction_failed')
    return {**payer, 'wallet': wallet,
            'status': 'bonding_curve' if curve_wallet else payer['status'],
            'creator_method': 'bonding_curve' if curve_wallet else 'fee_payer' if payer['fee_payer'] else 'unknown',
            'launched_via': payer['fee_payer'] if curve_wallet and payer['fee_payer'] != curve_wallet else None,
            'curve_status': curve_status, 'launchpad': launchpad,
            'curve_creator': curve_wallet, 'payer_status': payer['status'],
            # A capped or empty signature walk gives the same answer tomorrow: keep it instead of re-walking daily.
            'final': (curve_status != 'unavailable' and not transient
                      and (wallet != 'unknown' or payer['status'] in ('signature_page_cap', 'no_signatures')))}


def wallet_rate(client, wallet, store, as_of):
    name = 'wallets/' + wallet + '.json'
    cached = store.read(name)
    recorded = parse_time(cached.get('as_of'))
    if (recorded and timedelta(0) <= as_of - recorded <= timedelta(days=7)
            and isinstance(cached.get('tx_per_day'), (int, float))
            and isinstance(cached.get('high_volume'), bool)):
        return cached
    result = {'as_of': iso(as_of), 'tx_per_day': None, 'high_volume': None}
    try:
        rows = client.rpc('getSignaturesForAddress', [wallet, {'limit': 1000, 'commitment': 'finalized'}])
        if not isinstance(rows, list):
            return result
        times = [row['blockTime'] for row in rows if isinstance(row.get('blockTime'), (int, float))]
        if not times:
            return result
        span = (max(times) - min(times)) / 86400
        rate = len(rows) / max(span, 1 / 24)
        result.update(n=len(rows), span_days=span, tx_per_day=rate, high_volume=rate >= 500)
        store.write(name, result)
    except FetchError:
        pass
    return result


def parse_token_info(response, mint):
    """Coin id and the links a token's /info lists; None when the response is not about this mint."""
    data = response.get('data') if isinstance(response, dict) else None
    attr = data.get('attributes') if isinstance(data, dict) else None
    if not isinstance(attr, dict) or attr.get('address') != mint:
        return None
    websites = attr.get('websites') if isinstance(attr.get('websites'), list) else []
    score = attr.get('gt_score')
    return {'status': 'available', 'coin_id': attr.get('coingecko_coin_id'), 'source': 'info',
            'websites': [url for url in websites if isinstance(url, str) and url],
            'twitter_handle': attr.get('twitter_handle') or None,
            'telegram_handle': attr.get('telegram_handle') or None,
            # GeckoTerminal score on the day the info was read; megafilter's good_gt_score check keeps 75 and up.
            'gt_score': float(score) if isinstance(score, (int, float)) and not isinstance(score, bool) else None}


def fetch_token_info(client, mint):
    return parse_token_info(client.cg('/onchain/networks/solana/tokens/' + urllib.parse.quote(mint, safe='') + '/info'),
                            mint)


def read_activity(client, rows, batch=30):
    """Each copy's 24 h trading volume at the run, from /tokens/multi (30 mints a call). A failed batch stays unknown;
    the daily cap stops the reads like any other call."""
    mints = sorted({row['mint'] for row in rows})
    activity = {}
    for start in range(0, len(mints), batch):
        chunk = mints[start:start + batch]
        try:
            response = client.cg('/onchain/networks/solana/tokens/multi/' + ','.join(
                urllib.parse.quote(mint, safe='') for mint in chunk))
        except DailyCapReached:
            raise
        except FetchError:
            continue
        for token in response.get('data', []) if isinstance(response, dict) and isinstance(response.get('data'), list) else []:
            attr = token.get('attributes') if isinstance(token, dict) else None
            if isinstance(attr, dict) and attr.get('address') in chunk:
                volume = (attr.get('volume_usd') or {}).get('h24') if isinstance(attr.get('volume_usd'), dict) else None
                activity[attr['address']] = str(volume) if volume not in (None, '') else None
    return activity


COIN_LINKS_DAYS = 7


def coin_links(client, store, coin_id, as_of, refresh=True):
    """The coin's own website, X account and Telegram from /coins/{id}, kept in the store for 7 days."""
    name = 'coins/' + re.sub(r'[^A-Za-z0-9._-]', '_', coin_id) + '.json'
    saved = store.read(name)
    fetched = parse_time(saved.get('fetched_at'))
    if (isinstance(saved.get('links'), dict) and fetched
            and timedelta(0) <= as_of - fetched <= timedelta(days=COIN_LINKS_DAYS)):
        return saved['links']
    if not refresh:
        return saved.get('links') if isinstance(saved.get('links'), dict) else None
    try:
        response = client.cg('/coins/' + urllib.parse.quote(coin_id, safe=''), localization='false',
                             tickers='false', market_data='false', community_data='false',
                             developer_data='false', sparkline='false')
    except DailyCapReached:
        raise
    except FetchError:
        response = None
    if not isinstance(response, dict) or response.get('id') != coin_id:
        return saved.get('links') if isinstance(saved.get('links'), dict) else None
    links = response.get('links') if isinstance(response.get('links'), dict) else {}
    value = {'homepage': [url for url in links.get('homepage') or [] if isinstance(url, str) and url],
             'twitter': links.get('twitter_screen_name') or None,
             'telegram': links.get('telegram_channel_identifier') or None}
    store.write(name, {'links': value, 'fetched_at': iso(as_of)})
    return value


def real_token_scores(client, store, anchor, as_of, refresh=True):
    """GT Score of each Solana token CoinGecko lists for the name (its /info), kept in the store for 7 days; None when
    not read. The real token's score is what a copy's score is compared with."""
    scores = {}
    for mint in anchor.get('official_mints') or []:
        name = 'real/' + re.sub(r'[^A-Za-z0-9]', '_', mint) + '.json'
        saved = store.read(name)
        fetched = parse_time(saved.get('fetched_at'))
        if 'gt_score' in saved and fetched and timedelta(0) <= as_of - fetched <= timedelta(days=COIN_LINKS_DAYS):
            scores[mint] = saved['gt_score']
            continue
        info = None
        if refresh:
            try:
                info = fetch_token_info(client, mint)
            except DailyCapReached:
                raise
            except FetchError:
                info = None
        if info:
            store.write(name, {'gt_score': info['gt_score'], 'fetched_at': iso(as_of)})
        scores[mint] = info['gt_score'] if info else saved.get('gt_score')
    return scores


def enrich_copy(client, row, anchor, store, as_of, trade_pages, rpc_pages, *, refresh=True):
    name = 'mints/' + row['mint'] + '.json'
    saved = store.read(name)
    info = saved.get('token_info')
    if not isinstance(info, dict) or info.get('status') != 'available' or 'coin_id' not in info:
        info = {'coin_id': None, 'status': 'unavailable'}
        try:
            fetched = fetch_token_info(client, row['mint']) if refresh else None
            if fetched:
                info = fetched
                saved['token_info'] = info
                store.write(name, saved)
        except DailyCapReached:
            raise
        except FetchError:
            pass
    row['token_info'] = info
    if info['status'] == 'available' and info['coin_id'] in anchor['coin_ids']:
        row.update(classification='official', official_reason='anchor CoinGecko identity')
        row.pop('tier', None)
        return
    creator = saved.get('creator')
    fields = {'wallet', 'status', 'creation_signature', 'fee_payer', 'creator_method', 'launched_via', 'launchpad'}
    if (not isinstance(creator, dict) or not creator.get('final') or not fields.issubset(creator)
            or ((creator.get('status') == 'signature_page_cap'
                 or creator.get('payer_status') == 'signature_page_cap')
                and creator.get('rpc_pages', 0) < rpc_pages)):
        curve = saved.get('curve')
        if not isinstance(curve, dict) or not {'wallet', 'status', 'launchpad'}.issubset(curve):
            curve = None
        if refresh:
            creator = fetch_creator(client, row['mint'], max_pages=rpc_pages, curve=curve)
        else:
            wallet = curve['wallet'] if curve else None
            launchpad = (curve['launchpad'] if curve else 'unknown' if row['mint'].endswith('pump')
                         else 'bonk suffix' if row['mint'].endswith('bonk') else 'other')
            creator = {'wallet': wallet or 'unknown', 'status': 'bonding_curve' if wallet else 'not_fetched',
                       'creation_signature': None, 'fee_payer': None, 'launched_via': None,
                       'creator_method': 'bonding_curve' if wallet else 'unknown', 'launchpad': launchpad,
                       'curve_status': 'not_fetched', 'final': False}
        launched = parse_time(row.get('launch_time'))
        if creator['status'] == 'no_signatures' and (not launched or as_of - launched < timedelta(hours=1)):
            # A mint minutes old can show no finalized signatures yet; only an older empty history is final.
            creator = {**creator, 'final': False}
        if creator['final']:
            saved['creator'] = {**creator, 'rpc_pages': rpc_pages}
        if creator['curve_status'] in ('found', 'absent'):
            saved['curve'] = {'wallet': creator['curve_creator'], 'status': creator['curve_status'],
                              'launchpad': creator['launchpad']}
        if creator['launchpad'] != 'unknown':
            saved['launchpad'] = creator['launchpad']
        if refresh:
            store.write(name, saved)
    row.update({key: creator[key] for key in ('creation_signature', 'fee_payer', 'creator_method', 'launched_via')})
    row.update(creator_status=creator['status'], launchpad=creator['launchpad'])
    row['metrics'] = trade_metrics([], row['launch_time'], creator['wallet'], now=as_of,
                                   complete=False, reason='not_fetched')
    launch = parse_time(row['launch_time'])
    final = saved.get('trades')
    metric = None
    # The launch service of a curve creator is not a buyer of its own launch either.
    exclude = {creator['launched_via']} if creator.get('launched_via') else set()
    # A page-capped window is kept too; it is fetched again only when a run allows more pages.
    reusable = (isinstance(final, dict) and final.get('launch_time') == row['launch_time']
                and isinstance(final.get('observations'), dict)
                and (final.get('complete', True) is True or final.get('reason') == 'trade_page_cap')
                and not (final.get('reason') == 'trade_page_cap' and final.get('pages', 0) < trade_pages))
    if reusable:
        try:
            metric = trade_metrics([], row['launch_time'], creator['wallet'], now=as_of,
                                   complete=final.get('complete', True), reason=final.get('reason'),
                                   observations=final['observations'], exclude=exclude)
        except (KeyError, TypeError, ValueError, ArithmeticError, AttributeError):
            pass
    if metric is None and launch and launch + timedelta(hours=48) > as_of:
        # Only closed windows are measured; fetching an open one daily would buy the same pages again.
        metric = trade_metrics([], row['launch_time'], creator['wallet'], now=as_of,
                               complete=False, reason='window_open')
    if metric is None and refresh:
        result = (fetch_trades(client, row['mint'], launch, min(launch + timedelta(hours=48), as_of), trade_pages)
                  if launch else {'data': [], 'complete': False, 'reason': 'missing_launch'})
        observations = trade_observations(result['data'], row['launch_time'], as_of, row['mint'])
        metric = trade_metrics([], row['launch_time'], creator['wallet'], now=as_of,
                               complete=result['complete'], reason=result['reason'], observations=observations,
                               exclude=exclude)
        if (launch and launch + timedelta(hours=48) <= as_of
                and metric['coverage'] in ('complete', 'no_trades_seen', 'trade_page_cap')):
            saved['trades'] = {'launch_time': row['launch_time'], 'observations': observations,
                               'complete': result['complete'], 'reason': result['reason'], 'pages': trade_pages}
    if metric is not None:
        row['metrics'] = metric
    if metric is not None and 'trades' in saved:
        saved['metrics'] = metric
    if refresh:
        store.write(name, saved)


def read_mint_facts(client, rows, store, batch=100):
    """Token program, transfer fee and permanent delegate per copy mint: read once over Solana RPC (no CoinGecko
    calls) and kept in the store. A mint whose account cannot be read stays without facts (unknown)."""
    pending = {}
    for row in rows:
        saved = store.read('mints/' + row['mint'] + '.json')
        if isinstance(saved.get('mint_facts'), dict):
            row['mint_facts'] = saved['mint_facts']
        else:
            pending.setdefault(row['mint'], []).append(row)
    if not pending:
        return
    try:
        epoch = int(client.rpc('getEpochInfo', [])['epoch'])
    except (FetchError, KeyError, TypeError, ValueError):
        return
    mints = sorted(pending)
    for start in range(0, len(mints), batch):
        chunk = mints[start:start + batch]
        try:
            accounts = client.rpc('getMultipleAccounts', [chunk, {'encoding': 'jsonParsed'}])['value']
        except (FetchError, KeyError, TypeError):
            continue
        for mint, account in zip(chunk, accounts):
            facts = mint_facts(account, epoch)
            if facts is None:
                continue
            saved = store.read('mints/' + mint + '.json')
            saved['mint_facts'] = facts
            store.write('mints/' + mint + '.json', saved)
            for row in pending[mint]:
                row['mint_facts'] = facts


SEEN_FIELDS = ('mint', 'name', 'symbol', 'coin_id', 'launch_time', 'pool', 'pools')
SEARCHED = ('search_page_cap', 'exhausted')


def carry_seen(anchor, store, seen_at, official, exceptions):
    """Follow each copy by address once a search has returned it. Pool search does not return the same pools
    every day, so a copy seen on an earlier day stays in the census, its classification checked again today.
    returned_today is False only when today's search finished; otherwise unknown."""
    name = 'seen/' + re.sub(r'[^A-Za-z0-9._-]', '_', anchor['id']) + '.json'
    seen = store.read(name)
    copies = seen.setdefault('copies', {})
    if anchor.get('search_pages') and not seen.get('first_searched_at'):
        seen['first_searched_at'] = seen_at
    anchor['first_searched_at'] = seen.get('first_searched_at')
    today = {row['mint'] for row in anchor['candidates']}
    for row in anchor['candidates']:
        if row['classification'] == 'copy':
            entry = copies.setdefault(row['mint'], {'first_seen_at': seen_at})
            entry['token'] = {field: row.get(field) for field in SEEN_FIELDS}
            row.update(first_seen_at=entry['first_seen_at'], returned_today=True)
    for mint, entry in sorted(copies.items()):
        if mint in today:
            continue
        token = dict(entry['token'])
        if classify_token(anchor, token, official, exceptions) and token['classification'] == 'copy':
            token.update(first_seen_at=entry['first_seen_at'],
                         returned_today=False if anchor['search_status'] in SEARCHED else None)
            anchor['candidates'].append(token)
    anchor['candidates'].sort(key=lambda row: row['mint'])
    store.write(name, seen)


def build_snapshot(client, *, anchors=20, search_pages=10, trade_pages=20, rpc_pages=5,
                   official_path='labels/known_official.csv', pairs_path='labels/pairs.csv',
                   fixed_path='labels/fixed_anchors.csv', store_path='data/store',
                   trending_path='data/trending'):
    from .labels import evaluate, read_pairs

    as_of = client.now()
    snapshot = {'schema_version': 1, 'date': as_of.date().isoformat(), 'as_of': iso(as_of),
                'demo': False, 'status': 'complete', 'warnings': [], 'anchors': [],
                'coverage': {'requested_anchors': anchors, 'search_page_limit': search_pages,
                             'trade_page_limit': trade_pages, 'signature_page_limit': rpc_pages}}
    store = Store(store_path)
    official, exceptions, carried, activity = None, set(), set(), {}
    try:
        # Listing availability is required before calling any unlisted token a copy.
        coins = client.cg('/coins/list', include_platform='true')
        if not isinstance(coins, list):
            raise FetchError('CoinGecko listing unavailable; classification stopped.')
        trending, pools = {}, {}
        try:
            trending = client.cg('/search/trending', show_max='coins')
        except FetchError:
            snapshot['status'] = 'partial'
            snapshot['warnings'].append('Trending searches unavailable; fixed and registry names remain included.')
        try:
            pools = client.cg('/onchain/networks/solana/trending_pools', include='base_token')
        except FetchError:
            snapshot['status'] = 'partial'
            snapshot['warnings'].append('Trending pools unavailable; fixed and registry names remain included.')
        selected = registry_anchors(store, trending, pools, coins, snapshot['date'], anchors, fixed_path)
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
            carry_seen(anchor, store, snapshot['as_of'], official, exceptions)
            carried.add(anchor['id'])
        # The coin's own links (one call per coin id a week), before its copies are read.
        for anchor in selected:
            anchor['coin_links'] = {coin: coin_links(client, store, coin, as_of) for coin in anchor.get('coin_ids', [])}
            anchor['real_gt_scores'] = real_token_scores(client, store, anchor, as_of)
        # Whether each copy still trades: one call per 30 copies, before the trade windows take the budget.
        activity = read_activity(client, [row for anchor in selected for row in anchor['candidates']
                                          if row['classification'] == 'copy'])
        # Discover all names before spending the remaining budget on enrichment.
        pending = [(row, anchor) for anchor in selected for row in anchor['candidates']
                   if row['classification'] == 'copy']
        pending.sort(key=lambda pair: pair[0].get('launch_time') or '', reverse=True)
        enriched = {}
        for row, anchor in pending:
            if row['mint'] in enriched:
                prior = enriched[row['mint']]
                row.update({key: value for key, value in prior.items()
                            if key in ('metrics', 'creator_status', 'token_info', 'creation_signature',
                                       'fee_payer', 'creator_method', 'launched_via', 'launchpad')})
                continue
            enrich_copy(client, row, anchor, store, as_of, trade_pages, rpc_pages)
            enriched[row['mint']] = row
    except DailyCapReached:
        snapshot['status'] = 'partial'
        snapshot['warnings'].append('Daily CoinGecko call cap reached. Unfinished observations are unknown.')
    except FetchError:
        snapshot['status'] = 'partial'
        snapshot['warnings'].append('A required data source was unavailable. Check API access and retry.')
    if official is not None:
        for anchor in snapshot['anchors']:
            if anchor['id'] not in carried:
                carry_seen(anchor, store, snapshot['as_of'], official, exceptions)
    # Solana RPC only, so it runs even when the CoinGecko cap stopped the run.
    read_mint_facts(client, [row for anchor in snapshot['anchors'] for row in anchor['candidates']
                             if row['classification'] == 'copy'], store)
    trends = read_trends(trending_path, as_of)
    for anchor in snapshot['anchors']:
        links = anchor.setdefault('coin_links', {})
        for coin in anchor.get('coin_ids', []):
            if links.get(coin) is None:
                links[coin] = coin_links(client, store, coin, as_of, refresh=False)
        if anchor.get('real_gt_scores') is None:
            anchor['real_gt_scores'] = real_token_scores(client, store, anchor, as_of, refresh=False)
        for row in anchor['candidates']:
            if row['classification'] == 'copy' and 'metrics' not in row:
                enrich_copy(client, row, anchor, store, as_of, trade_pages, rpc_pages, refresh=False)
            if row['classification'] == 'copy':
                row['coin_link_match'] = coin_link_match(row.get('token_info'), list(links.values()))
                row['volume_24h_usd'] = activity.get(row['mint'])
                row.setdefault('launchpad', 'bonk suffix' if row['mint'].endswith('bonk') else
                               'unknown' if row['mint'].endswith('pump') else 'other')
        anchor['summary'] = anchor_metrics(anchor['candidates'], as_of)
        anchor['trend'] = trend_metrics(anchor, as_of, trends)
    if any(anchor['search_status'] != 'exhausted' for anchor in snapshot['anchors']):
        snapshot['warnings'].append('Pool search is bounded; counts are observed candidates, not an exhaustive token census.')
    unavailable = {'not_fetched', 'missing_launch', 'trades_unavailable', 'trade_page_cap',
                   'repeated_cursor', 'invalid_trades', 'window_not_started'}
    if any(row.get('metrics', {}).get('coverage') in unavailable
           for anchor in snapshot['anchors'] for row in anchor['candidates']):
        snapshot['status'] = 'partial'
        snapshot['warnings'].append('Some copy trade windows are unavailable or incomplete; their USD is excluded.')
    snapshot['not_refreshed'] = [anchor['symbol'] for anchor in snapshot['anchors']
                                 if anchor['search_status'] in ('not_started', 'daily_cap', 'search_unavailable')]
    if snapshot['not_refreshed']:
        snapshot['status'] = 'partial'
    wallets = {wallet for anchor in snapshot['anchors'] for row in anchor['candidates']
               if row['classification'] == 'copy'
               for wallet in (row.get('metrics', {}).get('creator'), row.get('launched_via'))
               if wallet and wallet != 'unknown'}
    rates = {wallet: wallet_rate(client, wallet, store, as_of) for wallet in sorted(wallets)}
    snapshot['wallet_rates'] = rates
    snapshot['repeat_creators'] = repeat_creators(snapshot['anchors'], rates)
    snapshot['high_volume_launchers'] = high_volume_launchers(snapshot['anchors'], rates)
    snapshot['validation'] = evaluate(snapshot['anchors'], read_pairs(pairs_path))
    snapshot['calls_this_run'] = dict(client.calls)
    return client.clean(snapshot)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--anchors', type=int, default=20, help='New names per day, up to 10 from each source.')
    parser.add_argument('--cache', type=Path, default=Path('data/cache'))
    parser.add_argument('--daily-cap', type=int, default=5900, help='Leaves room under 6,000 for the hourly trending recorder.')
    parser.add_argument('--search-pages', type=int, default=10, choices=range(1, 11))
    parser.add_argument('--trade-pages', type=int, default=20)
    parser.add_argument('--rpc-pages', type=int, default=5)
    parser.add_argument('--official', type=Path, default=Path('labels/known_official.csv'))
    parser.add_argument('--pairs', type=Path, default=Path('labels/pairs.csv'))
    parser.add_argument('--fixed', type=Path, default=Path('labels/fixed_anchors.csv'))
    parser.add_argument('--store', type=Path, default=Path('data/store'))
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
                                  official_path=args.official, pairs_path=args.pairs,
                                  fixed_path=args.fixed, store_path=args.store)
    write_json(args.out / 'snapshot.json', snapshot)
    print('Snapshot written; status=' + snapshot['status'] + ('; SYNTHETIC DEMO' if snapshot['demo'] else ''))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
