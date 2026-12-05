"""Small Solana address helpers and pump.fun creator-field decoding."""

import base64
import binascii
import hashlib

B58 = '123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz'
PUMP = '6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P'
ATA_PROGRAM = 'ATokenGPvbdGVxr1b2hvZbsiqW5xWH25efTNsLJA8knL'
P = 2 ** 255 - 19
D = -121665 * pow(121666, P - 2, P) % P


def b58decode(value):
    number = 0
    for char in value:
        number = number * 58 + B58.index(char)
    raw = number.to_bytes((number.bit_length() + 7) // 8, 'big')
    return b'\0' * (len(value) - len(value.lstrip('1'))) + raw


def b58encode(raw):
    number, result = int.from_bytes(raw, 'big'), ''
    while number:
        number, remainder = divmod(number, 58)
        result = B58[remainder] + result
    return '1' * (len(raw) - len(raw.lstrip(b'\0'))) + result


def on_curve(raw):
    if len(raw) != 32:
        return False
    y = int.from_bytes(raw, 'little') & ((1 << 255) - 1)
    if y >= P:
        return False
    x2 = (y * y - 1) * pow((D * y * y + 1) % P, P - 2, P) % P
    return x2 == 0 or pow(x2, (P - 1) // 2, P) == 1


def bonding_curve(mint):
    raw = b58decode(mint)
    if len(raw) != 32:
        raise ValueError('Mint must decode to 32 bytes.')
    for bump in range(255, -1, -1):
        digest = hashlib.sha256(b'bonding-curve' + raw + bytes([bump]) +
                                b58decode(PUMP) + b'ProgramDerivedAddress').digest()
        if not on_curve(digest):
            return b58encode(digest), bump
    raise ValueError('No off-curve address found.')


def ata(owner, mint, token_program):
    """The owner's associated token account for a mint under a token program (classic or Token-2022)."""
    seeds = b58decode(owner) + b58decode(token_program) + b58decode(mint)
    for bump in range(255, -1, -1):
        digest = hashlib.sha256(seeds + bytes([bump]) + b58decode(ATA_PROGRAM) + b'ProgramDerivedAddress').digest()
        if not on_curve(digest):
            return b58encode(digest)
    raise ValueError('No off-curve address found.')


def curve_creator(account):
    if not isinstance(account, dict) or account.get('owner') != PUMP:
        return None
    try:
        data, encoding = account['data']
        raw = base64.b64decode(data, validate=True) if encoding == 'base64' else b''
    except (KeyError, ValueError, TypeError, binascii.Error):
        return None
    return b58encode(raw[49:81]) if len(raw) >= 81 and any(raw[49:81]) else None


TOKEN_CLASSIC = 'TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA'
TOKEN_2022 = 'TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb'


def mint_facts(account, epoch):
    """Token program, the transfer fee in effect at `epoch` (basis points) and whether a permanent delegate is set,
    from a jsonParsed mint account. Classic mints cannot carry either extension; anything else is unknown (None)."""
    if not isinstance(account, dict):
        return None
    if account.get('owner') == TOKEN_CLASSIC:
        return {'token_program': 'token', 'transfer_fee_bps': 0, 'permanent_delegate': False}
    data = account.get('data')
    info = ((data.get('parsed') or {}).get('info') or {}) if isinstance(data, dict) else None
    if account.get('owner') != TOKEN_2022 or not isinstance(info, dict):
        return None
    fee, delegate = 0, False
    for extension in info.get('extensions') or []:
        state = extension.get('state') or {}
        if extension.get('extension') == 'transferFeeConfig':
            newer, older = state.get('newerTransferFee') or {}, state.get('olderTransferFee') or {}
            active = newer if int(newer.get('epoch') or 0) <= epoch else older
            fee = int(active.get('transferFeeBasisPoints') or 0)
        elif extension.get('extension') == 'permanentDelegate':
            delegate = bool(state.get('delegate'))
    return {'token_program': 'token-2022', 'transfer_fee_bps': fee, 'permanent_delegate': delegate}
