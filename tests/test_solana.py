import base64
import json
import unittest
from pathlib import Path

from census.fetch import FetchError, fetch_creator
from census.solana import (PUMP, TOKEN_2022, TOKEN_CLASSIC, b58decode, b58encode, bonding_curve, curve_creator,
                           mint_facts, on_curve)

VECTORS = json.loads((Path(__file__).parent / 'data/pump_curve_samples.json').read_text())


class CurveClient:
    def __init__(self, vector, *, capped=False, unavailable=False, curve_error=False):
        self.vector = vector
        self.capped, self.unavailable, self.curve_error = capped, unavailable, curve_error
        self.calls = []

    def rpc(self, method, params):
        self.calls.append((method, params))
        if method == 'getAccountInfo':
            if self.curve_error:
                raise FetchError('Fixture error')
            return {'value': self.vector['getAccountInfo_result_value']}
        if method == 'getSignaturesForAddress':
            if self.unavailable:
                raise FetchError('Fixture error')
            return [{'signature': 'Creation', 'err': None}] * (1000 if self.capped else 1)
        return {'meta': {'err': None}, 'transaction': {'message': {
            'accountKeys': [self.vector['oldest_tx_fee_payer']]}}}


class SolanaTests(unittest.TestCase):
    def test_mint_facts_program_fee_in_effect_and_delegate(self):
        self.assertEqual(mint_facts({'owner': TOKEN_CLASSIC}, 900),
                         {'token_program': 'token', 'transfer_fee_bps': 0, 'permanent_delegate': False})
        fee = {'extension': 'transferFeeConfig', 'state': {
            'newerTransferFee': {'epoch': 901, 'transferFeeBasisPoints': 1000},
            'olderTransferFee': {'epoch': 10, 'transferFeeBasisPoints': 250}}}
        delegate = {'extension': 'permanentDelegate', 'state': {'delegate': 'Delegate1111111111111111111111111111111111'}}
        account = {'owner': TOKEN_2022, 'data': {'parsed': {'info': {'extensions': [fee, delegate]}}}}
        # The newer fee applies from its epoch on; before that the older one is in effect.
        self.assertEqual(mint_facts(account, 900),
                         {'token_program': 'token-2022', 'transfer_fee_bps': 250, 'permanent_delegate': True})
        self.assertEqual(mint_facts(account, 901)['transfer_fee_bps'], 1000)
        cleared = {'owner': TOKEN_2022, 'data': {'parsed': {'info': {'extensions': [
            {'extension': 'permanentDelegate', 'state': {'delegate': None}}]}}}}
        self.assertFalse(mint_facts(cleared, 900)['permanent_delegate'])
        self.assertIsNone(mint_facts(None, 900))
        self.assertIsNone(mint_facts({'owner': 'OtherProgram1111111111111111111111111111111'}, 900))

    def test_real_pda_addresses_and_bumps(self):
        for label, vector in VECTORS.items():
            with self.subTest(label=label):
                address, bump = bonding_curve(vector['mint'])
                self.assertEqual((address, bump), (vector['curve_pda'], vector['bump']))
                self.assertFalse(on_curve(b58decode(address)))
                self.assertEqual(b58encode(b58decode(vector['mint'])), vector['mint'])
        self.assertTrue(on_curve(bytes.fromhex('58' + '66' * 31)))
        self.assertEqual(b58encode(b'\0' * 32), '1' * 32)
        with self.assertRaises(ValueError):
            bonding_curve('bad0pump')

    def test_real_creator_fields_zero_short_wrong_owner(self):
        for label, vector in VECTORS.items():
            with self.subTest(label=label):
                creator = curve_creator(vector['getAccountInfo_result_value'])
                if label.startswith('match'):
                    self.assertEqual(creator, vector['oldest_tx_fee_payer'])
                elif label.startswith('differs'):
                    self.assertIsNotNone(creator)
                    self.assertNotEqual(creator, vector['oldest_tx_fee_payer'])
                else:
                    self.assertIsNone(creator)
        account = VECTORS['match_166']['getAccountInfo_result_value']
        self.assertIsNone(curve_creator({**account, 'owner': 'AnotherProgram'}))
        for raw in (b'', bytes(80), bytes(81)):
            self.assertIsNone(curve_creator({'owner': PUMP, 'data': [base64.b64encode(raw).decode(), 'base64']}))
        self.assertIsNone(curve_creator({'owner': PUMP, 'data': ['invalid!', 'base64']}))

    def test_curve_creator_fee_payer_signature_and_launchpad(self):
        for label, vector in VECTORS.items():
            with self.subTest(label=label):
                client = CurveClient(vector)
                result = fetch_creator(client, vector['mint'])
                expected = curve_creator(vector['getAccountInfo_result_value'])
                self.assertEqual(result['wallet'], expected or vector['oldest_tx_fee_payer'])
                self.assertEqual(result['fee_payer'], vector['oldest_tx_fee_payer'])
                self.assertEqual(result['creation_signature'], 'Creation')
                self.assertEqual(result['creator_method'], 'bonding_curve' if expected else 'fee_payer')
                self.assertEqual(result['launched_via'], vector['oldest_tx_fee_payer'] if label.startswith('differs') else None)
                self.assertEqual(result['launchpad'], 'pump suffix, no curve' if label == 'no_curve' else 'pump.fun')
                self.assertTrue(result['final'])
                self.assertEqual(client.calls[0], ('getAccountInfo', [vector['curve_pda'], {'encoding': 'base64'}]))

    def test_curve_resolves_capped_history_but_signature_stays_unknown(self):
        vector = VECTORS['differs_206']
        client = CurveClient(vector, capped=True)
        result = fetch_creator(client, vector['mint'], max_pages=1)
        self.assertEqual(result['wallet'], curve_creator(vector['getAccountInfo_result_value']))
        self.assertIsNone(result['creation_signature'])
        self.assertIsNone(result['fee_payer'])
        self.assertTrue(result['final'])
        self.assertEqual([call[0] for call in client.calls], ['getAccountInfo', 'getSignaturesForAddress'])

    def test_transient_curve_and_signature_failures_are_not_final(self):
        vector = VECTORS['differs_166']
        result = fetch_creator(CurveClient(vector, curve_error=True), vector['mint'])
        self.assertEqual(result['creator_method'], 'fee_payer')
        self.assertEqual(result['launchpad'], 'unknown')
        self.assertFalse(result['final'])
        result = fetch_creator(CurveClient(vector, unavailable=True), vector['mint'])
        self.assertEqual(result['creator_method'], 'bonding_curve')
        self.assertFalse(result['final'])

    def test_short_wrong_owner_and_non_pump_launchpad_fallbacks(self):
        vector = VECTORS['differs_166']
        account = vector['getAccountInfo_result_value']
        for value, launchpad in [({**account, 'owner': 'OtherProgram'}, 'pump suffix, no curve'),
                                 ({**account, 'data': [base64.b64encode(bytes(80)).decode(), 'base64']}, 'pump.fun')]:
            result = fetch_creator(CurveClient({**vector, 'getAccountInfo_result_value': value}), vector['mint'])
            self.assertEqual(result['wallet'], vector['oldest_tx_fee_payer'])
            self.assertEqual(result['creator_method'], 'fee_payer')
            self.assertEqual(result['launchpad'], launchpad)
        for mint, launchpad in [('Mintbonk', 'bonk suffix'), ('Mint', 'other')]:
            client = CurveClient(vector)
            self.assertEqual(fetch_creator(client, mint)['launchpad'], launchpad)
            self.assertNotIn('getAccountInfo', [method for method, _ in client.calls])
