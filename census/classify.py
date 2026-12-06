"""Symbol matching is evidence of a lookalike, never evidence of intent."""

import csv
import re
import urllib.parse
from pathlib import Path

from .common import iso, parse_time

# Explicit, reproducible exclusions; this is not a changing market-cap cutoff.
SKIP_SYMBOLS = frozenset('btc wbtc cbbtc eth weth sol wsol bnb xrp ada doge trx '
                         'avax dot link ltc bch ton usdc usdt dai usds usde '
                         'susde fdusd tusd pyusd eurc'.split())


# A bridged or wrapped version of the coin is the coin itself on Solana, not a copy. Name-based, so it is
# reported as its own reason and checked against the labelled set.
BRIDGE_NAME = re.compile(r'\b(?:allbridge|wormhole|portal|bridged|wrapped|omnibridge)\b', re.I)


def normalize(symbol):
    return re.sub(r'[^a-z0-9]', '', str(symbol).lower())


def normalize_name(name):
    words = re.findall(r'[a-z0-9]+', str(name).lower())
    if len(words) > 1 and words[-1] in ('token', 'coin', 'official'):
        words.pop()
    return ''.join(words)


def copy_tier(anchor, name):
    return ('lookalike' if normalize_name(name) in
            (normalize_name(anchor.get('name', anchor['symbol'])), normalize(anchor['symbol']))
            else 'ticker_share')


def listed_mints(coins):
    return {row.get('platforms', {}).get('solana') for row in coins
            if row.get('platforms', {}).get('solana')}


def pool_tokens(response):
    """Use included metadata, not a guessed symbol from a pool's display name."""
    included = {row['id']: row.get('attributes', {})
                for row in response.get('included', []) if row.get('type') == 'token'}
    for pool in response.get('data', []):
        if not pool.get('id', '').startswith('solana_'):
            continue
        ref = pool.get('relationships', {}).get('base_token', {}).get('data') or {}
        token = included.get(ref.get('id'))
        if not token or not token.get('address') or not normalize(token.get('symbol', '')):
            continue
        attr = pool.get('attributes', {})
        launch = parse_time(attr.get('pool_created_at'))
        yield {
            'mint': token['address'], 'symbol': token['symbol'],
            'name': token.get('name', token['symbol']),
            'coin_id': token.get('coingecko_coin_id'),
            'pool': attr.get('address') or pool['id'].removeprefix('solana_'),
            'launch_time': iso(launch) if launch else None,
        }


def select_anchors(trending, pools, coins, limit=20, existing=()):
    by_symbol = {}
    coin_addresses = {row['id']: row.get('platforms', {}).get('solana') for row in coins}

    def add(symbol, name, coin_id, source, own_mint=None):
        symbol_key = normalize(symbol)
        if not symbol_key or symbol_key in SKIP_SYMBOLS:
            return
        anchor = by_symbol.setdefault(symbol_key, {
            'id': symbol_key, 'symbol': symbol, 'name': name,
            'coin_ids': [], 'official_mints': [], 'sources': [],
        })
        if source not in anchor['sources']:
            anchor['sources'].append(source)
        if coin_id and coin_id not in anchor['coin_ids']:
            anchor['coin_ids'].append(coin_id)
        # An unlisted trending pool does not certify its base token as official, but the token that trended
        # is the name's reference: it is set aside, never counted as a copy of itself.
        address = coin_addresses.get(coin_id)
        if address and address not in anchor['official_mints']:
            anchor['official_mints'].append(address)
        if own_mint and own_mint != address and own_mint not in anchor.setdefault('trending_mints', []):
            anchor['trending_mints'].append(own_mint)

    search_ids, pool_ids = [], []
    for row in trending.get('coins', []):
        item = row.get('item', {})
        add(item.get('symbol', ''), item.get('name', ''), item.get('id'), 'trending searches')
        search_ids.append(normalize(item.get('symbol', '')))
    for token in pool_tokens(pools):
        add(token['symbol'], token['name'], token['coin_id'], 'trending pools', token['mint'])
        pool_ids.append(normalize(token['symbol']))
    if limit is None:
        return list(by_symbol.values())
    selected, seen = [], set(existing)
    queues = [iter(search_ids), iter(pool_ids)]
    counts = [0, 0]
    while len(selected) < limit:
        added = False
        for index, queue in enumerate(queues):
            if counts[index] >= 10 or len(selected) >= limit:
                continue
            for key in queue:
                if key in by_symbol and key not in seen:
                    selected.append(by_symbol[key])
                    seen.add(key)
                    counts[index] += 1
                    added = True
                    break
        if not added:
            break
    return selected


def load_official(path):
    """CSV: anchor,mint,note. '*' applies to every anchor; addresses are case-sensitive."""
    path = Path(path)
    if not path.exists():
        return set()
    with path.open(newline='', encoding='utf-8') as stream:
        return {('*' if row['anchor'].strip() == '*' else normalize(row['anchor']), row['mint'].strip())
                for row in csv.DictReader(stream) if row.get('mint', '').strip()}


def classify_token(anchor, token, official_mints, exceptions=()):
    """Set match, classification, official_reason and tier on one token; False when the symbol does not match."""
    anchor_id = normalize(anchor['symbol'])
    symbol = normalize(token['symbol'])
    match = 'exact' if symbol == anchor_id else 'near' if anchor_id in symbol else None
    if not match:
        return False
    mint = token['mint']
    override = (anchor_id, mint) in exceptions or ('*', mint) in exceptions
    listed = mint in official_mints or mint in anchor.get('official_mints', ())
    own_identity = bool(token['coin_id'] and token['coin_id'] in anchor.get('coin_ids', []))
    bridge = bool(BRIDGE_NAME.search(token['name'] or ''))
    trended = mint in anchor.get('trending_mints', ())
    classification = ('official' if listed or override or own_identity or trended
                      or (bridge and match == 'exact')
                      else 'copy' if match == 'exact' else 'near')
    token.update(match=match, classification=classification,
                 official_reason='hand label' if override else 'CoinGecko listing' if listed
                 else 'anchor CoinGecko identity' if own_identity
                 else 'trending token (unlisted)' if trended
                 else 'bridge or wrapped name' if classification == 'official' else None)
    if classification == 'copy':
        token['tier'] = copy_tier(anchor, token['name'])
    return True


def classify_candidates(anchor, responses, official_mints, exceptions=()):
    candidates = {}
    official_mints = set(official_mints) | set(anchor.get('official_mints', []))
    for response in responses:
        for token in pool_tokens(response):
            if not classify_token(anchor, token, official_mints, exceptions):
                continue
            mint = token['mint']
            if mint in candidates:
                prior = candidates[mint]
                pools = sorted(set(prior['pools']) | {token['pool']})
                if token['launch_time'] and (not prior['launch_time'] or token['launch_time'] < prior['launch_time']):
                    candidates[mint] = token
                candidates[mint]['pools'] = pools
            else:
                token['pools'] = [token['pool']]
                candidates[mint] = token
    return sorted(candidates.values(), key=lambda row: row['mint'])


# Links many projects share; a match on one of these (or a subdomain) says nothing about the coin.
SHARED_HOSTS = frozenset('medium.com github.com x.com twitter.com t.me telegram.me linktr.ee youtube.com youtu.be '
                         'discord.gg discord.com reddit.com facebook.com instagram.com tiktok.com pump.fun '
                         'dexscreener.com coingecko.com geckoterminal.com google.com notion.site gitbook.io '
                         'substack.com linkedin.com warpcast.com bitcointalk.org'.split())
X_HOSTS = frozenset({'x.com', 'twitter.com', 'mobile.twitter.com'})
TELEGRAM_HOSTS = frozenset({'t.me', 'telegram.me'})


def url_host(value):
    text = str(value or '').strip().lower()
    if not text:
        return ''
    host = urllib.parse.urlsplit(text if '://' in text else 'http://' + text).hostname or ''
    return host[4:] if host.startswith('www.') else host


def shared_host(host):
    return any(host == shared or host.endswith('.' + shared) for shared in SHARED_HOSTS)


def handle(value, hosts):
    """A social handle from '@name', 'name', 'name/status/1' or a URL on one of hosts; '' when none."""
    text = str(value or '').strip()
    if not text:
        return ''
    first = text.lower().split('/')[0]
    if '://' in text or first.removeprefix('www.') in hosts:
        host = url_host(text)
        if host not in hosts:
            return ''
        text = urllib.parse.urlsplit(text if '://' in text else 'http://' + text).path.strip('/')
    return text.lstrip('@').split('/')[0].split('?')[0].strip().lower()


def coin_link_values(token_info, coin_links):
    """The coin's own links a copy's token info lists, by kind: {'website': host, 'x': handle, 'telegram': handle};
    {} when read with no match; None when the token info (from /info) or every link set of the coin is unknown."""
    if not isinstance(token_info, dict) or token_info.get('source') != 'info':
        return None
    known = [links for links in coin_links or () if isinstance(links, dict)]
    if not known:
        return None
    found = {}
    homes = {url_host(url) for links in known for url in links.get('homepage') or ()}
    homes = {host for host in homes if host and not shared_host(host)}
    hosts = sorted({url_host(url) for url in token_info.get('websites') or ()} & homes)
    if hosts:
        found['website'] = hosts[0]
    for kind, field, coin_field, hosts in (('x', 'twitter_handle', 'twitter', X_HOSTS),
                                           ('telegram', 'telegram_handle', 'telegram', TELEGRAM_HOSTS)):
        coin = {handle(links.get(coin_field), hosts) for links in known} - {''}
        own = handle(token_info.get(field), hosts)
        if own in coin:
            found[kind] = own
    return found


def coin_link_match(token_info, coin_links):
    """Kinds of the coin's own links ('website', 'x', 'telegram') that a copy's token info lists; [] when read with no
    match; None when the token info (from /info) or every link set of the coin is unknown."""
    found = coin_link_values(token_info, coin_links)
    return None if found is None else sorted(found)


def check_index(anchors, exceptions=()):
    """What a browser needs to classify one pasted mint the way classify_token and coin_link_values do: per tracked
    name its symbol, name, CoinGecko ids, official and trending mints, and the coin's own website hosts and handles
    (None when no link set of the coin was read). exceptions are load_official pairs."""
    names = []
    for anchor in anchors:
        known = [links for links in (anchor.get('coin_links') or {}).values() if isinstance(links, dict)]
        links = None
        if known:
            homes = {url_host(url) for links_ in known for url in links_.get('homepage') or ()}
            links = {'homes': sorted(host for host in homes if host and not shared_host(host)),
                     'x': sorted({handle(links_.get('twitter'), X_HOSTS) for links_ in known} - {''}),
                     'telegram': sorted({handle(links_.get('telegram'), TELEGRAM_HOSTS) for links_ in known} - {''})}
        names.append({'symbol': anchor['symbol'], 'name': anchor.get('name', anchor['symbol']),
                      'coin_ids': sorted(anchor.get('coin_ids') or []),
                      'official_mints': sorted(anchor.get('official_mints') or []),
                      'trending_mints': sorted(anchor.get('trending_mints') or []), 'links': links})
    return {'names': sorted(names, key=lambda row: normalize(row['symbol'])),
            'hand_labels': sorted([anchor, mint] for anchor, mint in exceptions)}
