import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from census import commit
from census.solana import b58decode, b58encode

# RFC 8032 section 7.1, test 1: empty message.
RFC_SEED = '9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60'
RFC_PUBLIC = 'd75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a'
RFC_SIGNATURE = ('e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e39701cf9b46b'
                 'd25bf5f0595bbe24655141438e7a100b')


class CommitTests(unittest.TestCase):
    def setUp(self):
        Path('/tmp/ptS').mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir='/tmp/ptS')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.feed = self.root / 'feed'
        self.feed.mkdir()
        self.write_feed(b'[{"mint":"A"}]', '2026-12-06', previous='ab' * 32)
        self.keypair = self.root / 'key.json'
        self.keypair.write_text(json.dumps(list(bytes.fromhex(RFC_SEED) + bytes.fromhex(RFC_PUBLIC))))
        self.chain = {}

    def write_feed(self, body, day, previous=None):
        (self.feed / 'full.json').write_bytes(body)
        latest = {'feed_version': '1', 'snapshot_date': day, 'sha256': hashlib.sha256(body).hexdigest(),
                  'previous': {'snapshot_date': '2026-12-05', 'sha256': previous} if previous else None}
        (self.feed / 'latest.json').write_text(json.dumps(latest))
        return latest

    def fake_rpc(self, url, method, params):
        """A cluster that keeps what it was sent and gives it back as getTransaction would."""
        if method == 'getLatestBlockhash':
            return {'value': {'blockhash': b58encode(bytes(range(32)))}}
        if method == 'sendTransaction':
            import base64
            wire = base64.b64decode(params[0])
            signature = b58encode(wire[1:65])
            message = wire[65:]
            length, shift, at = 0, 0, 104  # header, 2 keys, blockhash (100 bytes), then 1 / program / 1 / account
            while True:
                byte, at = message[at], at + 1
                length, shift = length | (byte & 0x7f) << shift, shift + 7
                if not byte & 0x80:
                    break
            data = message[at:at + length].decode()
            self.assertEqual(at + length, len(message))
            self.chain[signature] = {'blockTime': 1765000000, 'meta': {'err': None, 'logMessages': [
                f'Program log: Memo (len {len(data.encode())}): "{data}"']},
                'transaction': {'message': {'accountKeys': [b58encode(message[4:36]), commit.MEMO_PROGRAM]}}}
            return signature
        if method == 'getSignatureStatuses':
            return {'value': [{'confirmationStatus': 'confirmed', 'err': None, 'slot': 7}]}
        if method == 'getTransaction':
            return self.chain.get(params[0])
        raise AssertionError(method)

    def test_shortvec_matches_solana_compact_u16(self):
        for value, raw in [(0, '00'), (127, '7f'), (128, '8001'), (16383, 'ff7f'), (16384, '808001')]:
            self.assertEqual(commit.shortvec(value).hex(), raw)

    def test_memo_names_the_day_its_hash_and_the_day_before(self):
        latest = json.loads((self.feed / 'latest.json').read_text())
        self.assertEqual(commit.memo_for(latest),
                         f"copycat-census feed/v1 2026-12-06 sha256:{latest['sha256']} prev:{'ab' * 32}")
        latest['previous'] = None
        self.assertTrue(commit.memo_for(latest).endswith(' prev:none'))
        root = dict(latest, receipt={'root': 'cd' * 32, 'previous_root': None})
        self.assertEqual(commit.memo_for(root), f"copycat-census feed/v1 2026-12-06 sha256:{latest['sha256']} root:{'cd' * 32} prev:none")
        self.assertLessEqual(len(commit.memo_for(root).encode()), 566)

    def test_message_is_one_signer_paying_for_one_memo_instruction(self):
        payer, blockhash = b58encode(bytes([9] * 32)), b58encode(bytes(range(32)))
        raw = commit.message(payer, blockhash, 'hi')
        self.assertEqual(raw[:4], bytes([1, 0, 1, 2]))
        self.assertEqual(raw[4:36], bytes([9] * 32))
        self.assertEqual(raw[36:68], b58decode(commit.MEMO_PROGRAM))
        self.assertEqual(raw[68:100], bytes(range(32)))
        self.assertEqual(raw[100:], bytes([1, 1, 1, 0, 2]) + b'hi')
        with self.assertRaises(ValueError):
            commit.message(payer[:-3], blockhash, 'hi')

    def test_signing_gives_the_rfc_8032_signature(self):
        self.assertEqual(commit.public_key(self.keypair), b58encode(bytes.fromhex(RFC_PUBLIC)))
        self.assertEqual(commit.sign(b'', self.keypair).hex(), RFC_SIGNATURE)

    def test_a_broken_keypair_file_fails_without_showing_its_bytes(self):
        broken = self.root / 'broken.json'
        broken.write_text('[157, 97, 177, oops]')
        with self.assertRaises(RuntimeError) as caught:
            commit.sign(b'x', broken)
        self.assertNotIn('157', str(caught.exception))
        mismatched = self.root / 'mismatched.json'
        mismatched.write_text(json.dumps(list(bytes.fromhex(RFC_SEED)) + [0] * 32))
        with self.assertRaises(RuntimeError):
            commit.sign(b'x', mismatched)

    def test_node_comes_from_the_callers_path_with_nothing_else_from_the_environment(self):
        from unittest.mock import patch
        empty = self.root / 'empty'
        empty.mkdir()
        with patch.dict('os.environ', {'PATH': str(empty)}):
            with self.assertRaisesRegex(RuntimeError, 'not found on PATH'):
                commit.sign(b'', self.keypair)
        with patch.dict('os.environ', {'COINGECKO_API_KEY': 'k'}):
            command, env = commit.node()
        self.assertEqual(list(env), ['PATH'])

    def test_keygen_writes_a_private_file_that_signs(self):
        path = self.root / 'new.json'
        public = commit.keygen(path)
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(len(b58decode(public)), 32)
        self.assertEqual(len(commit.sign(b'abc', path)), 64)

    def test_send_records_the_memo_once_per_feed_hash(self):
        record, sent = commit.send(self.keypair, 'devnet', self.feed, call=self.fake_rpc, wait=2)
        self.assertTrue(sent)
        again, sent_again = commit.send(self.keypair, 'devnet', self.feed, call=self.fake_rpc, wait=2)
        self.assertFalse(sent_again)
        self.assertEqual(again, record)
        log = commit.read_log(self.feed / commit.LOG_NAME)
        self.assertEqual(len(log), 1)
        self.assertEqual(log[0]['memo'], commit.memo_for(json.loads((self.feed / 'latest.json').read_text())))
        self.assertEqual(log[0]['signer'], b58encode(bytes.fromhex(RFC_PUBLIC)))

    def test_verify_passes_a_chain_and_flags_edits_gaps_and_unknown_hashes(self):
        first, _ = commit.send(self.keypair, 'devnet', self.feed, call=self.fake_rpc, wait=2)
        second = self.write_feed(b'[{"mint":"A"},{"mint":"B"}]', '2026-12-07', previous=first['sha256'])
        commit.send(self.keypair, 'devnet', self.feed, call=self.fake_rpc, wait=2)
        history = {first['sha256'], second['sha256']}
        rows, problems, notes = commit.verify(self.feed, call=self.fake_rpc, history=history)
        self.assertEqual((len(rows), problems, notes), (2, [], []))
        self.assertEqual([row[-1] for row in rows], ['ok', 'ok'])

        # A hash nobody committed to git, a memo edited after the fact, a day skipped, a feed changed after its memo.
        _, problems, _ = commit.verify(self.feed, call=self.fake_rpc, history={second['sha256'], 'f' * 64})
        self.assertTrue(any('no committed full.json' in problem for problem in problems))
        log = self.feed / commit.LOG_NAME
        lines = log.read_text().splitlines()
        edited = json.loads(lines[0])
        edited['sha256'] = 'c' * 64
        log.write_text(json.dumps(edited) + '\n' + lines[1] + '\n')
        _, problems, notes = commit.verify(self.feed, call=self.fake_rpc, history=set())
        self.assertTrue(any('does not match the record' in problem for problem in problems))
        self.assertEqual(notes, ['devnet: no memo between 2026-12-06 and 2026-12-07'])
        log.write_text('\n'.join(lines) + '\n')
        self.write_feed(b'[{"mint":"Z"}]', '2026-12-07', previous=first['sha256'])
        _, problems, _ = commit.verify(self.feed, call=self.fake_rpc, history=set())
        self.assertTrue(any('newest memo hash is not latest.json' in problem for problem in problems))

    def test_a_memo_with_a_receipt_root_verifies_against_a_committed_receipt(self):
        latest = self.write_feed(b'[{"mint":"A"}]', '2026-12-09', previous='ab' * 32)
        latest['receipt'] = {'root': 'cd' * 32, 'previous_root': None, 'file': 'receipt.json'}
        (self.feed / 'latest.json').write_text(json.dumps(latest))
        record, _ = commit.send(self.keypair, 'devnet', self.feed, call=self.fake_rpc, wait=2)
        self.assertEqual(record['root'], 'cd' * 32)
        self.assertIn(f"root:{'cd' * 32} prev:{'ab' * 32}", record['memo'])
        rows, problems, notes = commit.verify(self.feed, call=self.fake_rpc, history={latest['sha256']},
                                              receipts={'cd' * 32: latest['sha256']})
        self.assertEqual((problems, [row[-1] for row in rows]), ([], ['ok']))
        # No committed receipt with that root, or one that names another feed: the root is not backed by git.
        for receipts in ({}, {'cd' * 32: 'e' * 64}):
            _, problems, _ = commit.verify(self.feed, call=self.fake_rpc, history={latest['sha256']}, receipts=receipts)
            self.assertEqual(problems, ['devnet 2026-12-09: no committed receipt.json has this root for this feed'])

    def test_a_failed_transaction_is_not_recorded(self):
        def failing(url, method, params):
            if method == 'getSignatureStatuses':
                return {'value': [{'confirmationStatus': 'confirmed', 'err': {'InstructionError': [0, 'x']}}]}
            return self.fake_rpc(url, method, params)
        with self.assertRaises(RuntimeError):
            commit.send(self.keypair, 'devnet', self.feed, call=failing, wait=2)
        self.assertEqual(commit.read_log(self.feed / commit.LOG_NAME), [])

    # The 7-9 Dec cohort: one extra memo a day for the append-only sightings file, all offline against fake_rpc.
    def cohort_files(self):
        sightings, prereg, log = self.root / 'cohort/sightings.jsonl', self.root / 'prereg.md', self.root / 'cohort/commitments.jsonl'
        sightings.parent.mkdir()
        sightings.write_bytes(b'{"mint":"A","source":"live"}\n{"mint":"B","source":"feed"}\n')
        prereg.write_text('# fixed in advance\n')
        return sightings, prereg, log

    def test_cohort_memo_names_the_day_the_file_state_the_prereg_and_the_day_before(self):
        sightings, prereg, _ = self.cohort_files()
        state = commit.cohort_state(sightings, prereg)
        body = sightings.read_bytes()
        self.assertEqual(state, {'lines': 2, 'bytes': len(body), 'sha256': hashlib.sha256(body).hexdigest(),
                                 'prereg_sha256': hashlib.sha256(b'# fixed in advance\n').hexdigest()})
        memo = commit.cohort_memo_for(dict(state, day='2026-12-07', previous=None))
        self.assertEqual(memo, f"copycat-census cohort/v1 2026-12-07 sightings:2 bytes:{len(body)} "
                               f"sha256:{state['sha256']} prereg:{state['prereg_sha256']} prev:none")
        self.assertLessEqual(len(commit.cohort_memo_for(dict(state, day='2026-12-07', previous='f' * 64)).encode()), 566)

    def test_cohort_dry_run_builds_the_memo_and_calls_nothing(self):
        sightings, prereg, log = self.cohort_files()
        def no_call(*args):
            raise AssertionError('a dry run made a network call')
        record, sent = commit.cohort_send(self.keypair, 'mainnet', sightings, log, prereg, '2026-12-07', call=no_call, dry_run=True)
        self.assertFalse(sent)
        self.assertFalse(log.exists())
        self.assertEqual(record['fee_lamports'], 5000)
        self.assertEqual(record['signer'], b58encode(bytes.fromhex(RFC_PUBLIC)))
        self.assertTrue(record['memo'].startswith('copycat-census cohort/v1 2026-12-07 sightings:2 '))
        self.assertNotIn('signature', record)
        # Without a keypair the dry run still shows the memo; no signer is claimed.
        record, _ = commit.cohort_send(None, 'mainnet', sightings, log, prereg, '2026-12-07', call=no_call, dry_run=True)
        self.assertIsNone(record['signer'])

    def test_cohort_sends_once_a_day_chains_the_days_and_appends_the_log(self):
        sightings, prereg, log = self.cohort_files()
        first, sent = commit.cohort_send(self.keypair, 'devnet', sightings, log, prereg, '2026-12-07', call=self.fake_rpc, wait=2)
        self.assertTrue(sent)
        self.assertIsNone(first['previous'])
        with sightings.open('ab') as handle:
            handle.write(b'{"mint":"C","source":"live"}\n')
        again, sent_again = commit.cohort_send(self.keypair, 'devnet', sightings, log, prereg, '2026-12-07', call=self.fake_rpc, wait=2)
        self.assertFalse(sent_again)
        self.assertEqual(again, first)
        second, sent = commit.cohort_send(self.keypair, 'devnet', sightings, log, prereg, '2026-12-08', call=self.fake_rpc, wait=2)
        self.assertTrue(sent)
        self.assertEqual((second['previous'], second['lines']), (first['sha256'], 3))
        records = commit.read_log(log)
        self.assertEqual([r['day'] for r in records], ['2026-12-07', '2026-12-08'])
        self.assertEqual(records[1]['memo'], commit.cohort_memo_for(records[1]))
        # The memo on the (fake) chain is the logged one, signed by the keypair's public key.
        logs = self.chain[records[1]['signature']]['meta']['logMessages']
        self.assertIn(records[1]['memo'], logs[0])
        # The feed memo log is untouched by the cohort memo.
        self.assertFalse((self.feed / commit.LOG_NAME).exists())

    def test_cohort_verify_passes_appends_and_flags_rewritten_sightings_and_edited_records(self):
        sightings, prereg, log = self.cohort_files()
        commit.cohort_send(self.keypair, 'devnet', sightings, log, prereg, '2026-12-07', call=self.fake_rpc, wait=2)
        with sightings.open('ab') as handle:
            handle.write(b'{"mint":"C","source":"live"}\n')
        commit.cohort_send(self.keypair, 'devnet', sightings, log, prereg, '2026-12-08', call=self.fake_rpc, wait=2)
        with sightings.open('ab') as handle:
            handle.write(b'{"mint":"D","source":"live"}\n')  # appended after the last memo: still fine
        rows, problems, notes = commit.cohort_verify(sightings, log, call=self.fake_rpc)
        self.assertEqual((problems, notes), ([], []))
        self.assertEqual([row[-2:] for row in rows], [('prefix ok', 'ok'), ('prefix ok', 'ok')])
        # One earlier sighting rewritten after its memo: both days' prefixes now fail.
        sightings.write_bytes(sightings.read_bytes().replace(b'"B"', b'"X"'))
        _, problems, _ = commit.cohort_verify(sightings, log, call=self.fake_rpc)
        self.assertEqual(len([p for p in problems if 'changed' in p]), 2)
        # A record edited after the fact no longer matches the memo on chain.
        sightings.write_bytes(sightings.read_bytes().replace(b'"X"', b'"B"'))
        lines = log.read_text().splitlines()
        edited = json.loads(lines[0]); edited['lines'] = 9
        log.write_text(json.dumps(edited) + '\n' + lines[1] + '\n')
        _, problems, _ = commit.cohort_verify(sightings, log, call=self.fake_rpc)
        self.assertTrue(any('does not match the record' in p for p in problems))
        # A missing file is a note, not a pass on its prefixes.
        log.write_text('\n'.join(lines) + '\n')
        sightings.unlink()
        rows, problems, notes = commit.cohort_verify(sightings, log, call=self.fake_rpc)
        self.assertEqual(problems, [])
        self.assertEqual([row[-2] for row in rows], ['no file', 'no file'])
        self.assertTrue(notes and 'not found' in notes[0])

    def test_cohort_cli_dry_run_and_verify_exit_codes(self):
        import contextlib, io
        from unittest.mock import patch
        sightings, prereg, log = self.cohort_files()
        out = io.StringIO()
        with patch.object(commit, 'rpc', side_effect=AssertionError('network')), contextlib.redirect_stdout(out):
            code = commit.main(['send', '--cohort', str(sightings.parent), '--log', str(log), '--prereg', str(prereg),
                                '--cluster', 'mainnet', '--day', '2026-12-07', '--dry-run'])
        self.assertEqual(code, 0)
        self.assertIn('dry run, nothing sent: mainnet 2026-12-07', out.getvalue())
        self.assertIn('fee 5000 lamports', out.getvalue())
        self.assertFalse(log.exists())
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            commit.main(['send', '--cohort', str(sightings.parent), '--cluster', 'mainnet'])  # a real send needs a keypair
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            commit.main(['send', '--keypair', str(self.keypair), '--dry-run'])  # dry run is for the cohort memo
        commit.cohort_send(self.keypair, 'devnet', sightings, log, prereg, '2026-12-07', call=self.fake_rpc, wait=2)
        fake = lambda url, method, params: self.fake_rpc(url, method, params)
        with patch.object(commit, 'rpc', side_effect=fake), contextlib.redirect_stdout(io.StringIO()) as shown:
            self.assertEqual(commit.main(['verify', '--cohort', str(sightings.parent), '--log', str(log)]), 0)
        self.assertIn('1 memos read; PASS', shown.getvalue())
        sightings.write_bytes(b'rewritten\n' * 20)
        with patch.object(commit, 'rpc', side_effect=fake), contextlib.redirect_stdout(io.StringIO()) as shown:
            self.assertEqual(commit.main(['verify', '--cohort', str(sightings.parent), '--log', str(log)]), 1)
        self.assertIn('FAIL', shown.getvalue())


if __name__ == '__main__':
    unittest.main()
