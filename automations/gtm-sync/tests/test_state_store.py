"""Synthetic offline encrypted checkpoint safety checks; no real credentials."""
import base64
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

SPEC = importlib.util.spec_from_file_location("state_store", Path(__file__).resolve().parents[1] / "cloud/state_store.py")
SS = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SS)
KEY = bytes(range(32))
CONTEXT = {"repository": "synthetic/repo", "workflow": "weekly.yml", "scope": "private-scope"}
NOW = "2026-11-03T01:00:00Z"
FILES = {"state/s30/state.json": b'{"test": "PRIVATE_SYNTHETIC_STATE"}',
         "raw/source.txt": b"PRIVATE_SYNTHETIC_SOURCE", "reports/status.md": b"pending review"}


class StateStoreTests(unittest.TestCase):
    def seal(self, **kw):
        args = dict(files=FILES, key=KEY, context=CONTEXT, sequence=7, created_at=NOW)
        args.update(kw)
        return SS.seal_bundle(**args)

    def open(self, bundle, **kw):
        args = dict(key=KEY, context=CONTEXT, minimum_sequence=7, now=NOW)
        args.update(kw)
        return SS.open_bundle(bundle, **args)

    def test_roundtrip_private_envelope_and_random_nonce(self):
        a, b = self.seal(), self.seal()
        self.assertNotEqual(a, b)
        self.assertEqual(self.open(a)["files"], FILES)
        for value in [b"PRIVATE", b"state/s30", b"private-scope", KEY, base64.b64encode(KEY)]:
            self.assertNotIn(value, a)

    def test_missing_or_invalid_key_no_output(self):
        for value, code in [(None, "STATE_KEY_MISSING"), ("invalid", "STATE_KEY_INVALID"), (base64.b64encode(b"short"), "STATE_KEY_INVALID")]:
            with self.subTest(code=code), self.assertRaisesRegex(SS.StateStoreError, "^" + code + "$"):
                SS.decode_key(value)
        self.assertEqual(SS.decode_key(base64.b64encode(KEY)), KEY)

    def test_tamper_wrong_key_and_cross_scope_fail_authentication(self):
        original = self.seal()
        envelope = json.loads(original)
        changed = bytearray(base64.b64decode(envelope["ciphertext"]))
        changed[4] ^= 1
        envelope["ciphertext"] = base64.b64encode(changed).decode()
        for blob, args in [(json.dumps(envelope).encode(), {}), (original, {"key": b"x" * 32}), (original, {"context": dict(CONTEXT, scope="other")}), (original, {"context": dict(CONTEXT, workflow="other")})]:
            with self.assertRaisesRegex(SS.StateStoreError, "^CHECKPOINT_AUTH_FAILED$"):
                self.open(blob, **args)

    def test_stale_sequence_age_and_future_are_rejected(self):
        for kw in [{"minimum_sequence": 8}, {"now": "2027-11-03T01:00:00Z"}, {"now": "2026-11-02T01:00:00Z"}]:
            with self.assertRaisesRegex(SS.StateStoreError, "^CHECKPOINT_STALE$"):
                self.open(self.seal(), **kw)

    def test_missing_checkpoint_requires_explicit_bootstrap(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            with self.assertRaisesRegex(SS.StateStoreError, "^CHECKPOINT_MISSING$"):
                SS.restore_checkpoint(path / "missing", path / "out", KEY, context=CONTEXT)
            self.assertIsNone(SS.restore_checkpoint(None, path / "out", KEY, context=CONTEXT, bootstrap=True))
            self.assertFalse((path / "out").exists())
            (path / "bad").write_bytes(b"invalid")
            with self.assertRaises(SS.StateStoreError):
                SS.restore_checkpoint(path / "bad", path / "out", KEY, context=CONTEXT, bootstrap=True)
            (path / "broken-link").symlink_to(path / "missing")
            with self.assertRaisesRegex(SS.StateStoreError, "^CHECKPOINT_UNSAFE_PATH$"):
                SS.restore_checkpoint(path / "broken-link", path / "out", KEY, context=CONTEXT, bootstrap=True)

    def test_paths_duplicates_and_file_directory_conflicts_rejected(self):
        for name in ["../out", "/tmp/out", "raw/../../out", "raw/./out", "raw//out", "raw/a\\b", "raw/C:out", "other/file", "raw/.env"]:
            with self.subTest(name=name), self.assertRaises(SS.StateStoreError):
                self.seal(files=dict(FILES, **{name: b"data"}))
        for extra in [{"raw/SOURCE.txt": b"data"}, {"raw/source.txt/child": b"data"}]:
            with self.assertRaisesRegex(SS.StateStoreError, "^CHECKPOINT_UNSAFE_PATH$"):
                self.seal(files=dict(FILES, **extra))

    def test_credentials_rejected(self):
        for name, value in [("state/credentials.json", b"x"), ("raw/item.json", b'{"refresh_token":"SYNTHETIC"}'),
                            ("raw/item.json", b'{"nested":[{"app\\u005fsecret":"SYNTHETIC"}]}'),
                            ("raw/item.json", b'{"nested":{"clientSecret":"SYNTHETIC"}}'),
                            ("raw/item.txt", base64.b64encode(KEY))]:
            with self.assertRaisesRegex(SS.StateStoreError, "^CHECKPOINT_CREDENTIALS_FORBIDDEN$"):
                self.seal(files=dict(FILES, **{name: value}))

    def test_size_limits_before_restore(self):
        with mock.patch.object(SS, "MAX_CONTENT_BYTES", 10), self.assertRaisesRegex(SS.StateStoreError, "^CHECKPOINT_TOO_LARGE$"):
            self.seal()
        with mock.patch.object(SS, "MAX_BUNDLE_BYTES", 10), self.assertRaisesRegex(SS.StateStoreError, "^CHECKPOINT_TOO_LARGE$"):
            self.open(b"x" * 11)

    def test_restore_private_permissions_no_overwrite_no_logs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            checkpoint, dest = root / "checkpoint.enc", root / "restore"
            checkpoint.write_bytes(self.seal())
            output = io.StringIO()
            with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
                result = SS.restore_checkpoint(checkpoint, dest, KEY, context=CONTEXT, now=NOW, minimum_sequence=7)
            self.assertEqual(result["file_count"], 3)
            self.assertEqual(output.getvalue(), "")
            self.assertEqual(dest.stat().st_mode & 0o777, 0o700)
            for name, expected in FILES.items():
                self.assertEqual((dest / name).read_bytes(), expected)
                self.assertEqual((dest / name).stat().st_mode & 0o777, 0o600)
                self.assertEqual((dest / name).parent.stat().st_mode & 0o777, 0o700)
            with self.assertRaisesRegex(SS.StateStoreError, "^CHECKPOINT_DESTINATION_EXISTS$"):
                SS.restore_checkpoint(checkpoint, dest, KEY, context=CONTEXT, now=NOW)
            (root / "linked").symlink_to(dest, target_is_directory=True)
            with self.assertRaises(SS.StateStoreError):
                SS.restore_checkpoint(checkpoint, root / "linked", KEY, context=CONTEXT, now=NOW)

    def test_duplicate_json_and_invalid_structure_fixed_errors(self):
        for blob in [b'{"version":1,"version":1}', b"[]", b"\xff", b'{"version":1,"nonce":[],"ciphertext":""}']:
            with self.assertRaisesRegex(SS.StateStoreError, "^CHECKPOINT_INVALID$"):
                self.open(blob)

    def test_authenticated_malicious_payload_not_extracted(self):
        payload = {"sequence": 7, "created_at": NOW, "files": {"state/x": "eA==", "raw/../../escape": "eA=="}}
        nonce = os.urandom(12)
        ct = SS.AESGCM(KEY).encrypt(nonce, SS.json_bytes(payload), SS.aad(CONTEXT))
        envelope = SS.json_bytes({"version": 1, "nonce": base64.b64encode(nonce).decode(), "ciphertext": base64.b64encode(ct).decode()})
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "checkpoint").write_bytes(envelope)
            with self.assertRaisesRegex(SS.StateStoreError, "^CHECKPOINT_UNSAFE_PATH$"):
                SS.restore_checkpoint(root / "checkpoint", root / "out", KEY, context=CONTEXT, now=NOW)
            self.assertFalse((root / "out").exists())


if __name__ == "__main__":
    unittest.main()
