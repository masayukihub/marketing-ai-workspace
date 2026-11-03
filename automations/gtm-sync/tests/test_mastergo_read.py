"""Synthetic protocol/privacy checks. No network or actual credentials."""
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import ssl
import tempfile
import unittest
from unittest import mock
import urllib.error

SPEC = importlib.util.spec_from_file_location("mastergo_read", Path(__file__).resolve().parents[1] / "mastergo_read.py")
MG = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MG)
TOKEN = "SYNTHETIC-CREDENTIAL-NOT-REAL"


def response(data, url="https://mastergo.com/mcp/dsl"):
    result = mock.MagicMock()
    result.__enter__.return_value = result
    result.geturl.return_value = url
    result.read.return_value = json.dumps(data).encode()
    return result


class MasterGoTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.registry = self.root / "private-registry.json"
        self.entry = {"source_id": "synthetic-source", "registered_scope_id": "synthetic-v1",
                      "file_id": "123", "page_id": "1:1", "node_ids": ["2:2"]}
        self.registry.write_text(json.dumps({"schema_version": 1, "sources": [self.entry]}))
        self.registry.chmod(0o600)
        self.output = self.root / "capture"

    def tearDown(self):
        self.tmp.cleanup()

    def test_missing_token_does_not_create_network_client_or_log_identifiers(self):
        with mock.patch.object(MG, "credential", return_value=None), mock.patch.object(MG, "client") as network:
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                self.assertEqual(MG.main(["--registry", str(self.registry), "--output-dir", str(self.output)]), 0)
            network.assert_not_called()
        self.assertEqual(json.loads(stdout.getvalue()), {"collection_status": "NOT_CONFIGURED", "sources": 1})
        result = json.loads((self.output / "collection.json").read_text())
        self.assertEqual(result["sources"][0]["status"], "not_configured")
        self.assertEqual(result["artifacts"], [])

    def test_environment_precedes_fixed_read_only_keychain_fallback(self):
        with mock.patch.dict(os.environ, {"MASTERGO_ACCESS_TOKEN": TOKEN}), mock.patch.object(MG.subprocess, "run") as run:
            self.assertEqual(MG.credential(), TOKEN)
            run.assert_not_called()
        with mock.patch.dict(os.environ, {"MASTERGO_ACCESS_TOKEN": ""}), mock.patch.object(MG.sys, "platform", "darwin"):
            with mock.patch.object(MG.subprocess, "run", return_value=mock.Mock(returncode=0, stdout=TOKEN + "\n")) as run:
                self.assertEqual(MG.credential(), TOKEN)
                self.assertEqual(run.call_args.args[0], ["/usr/bin/security", "find-generic-password", "-s", "marketing-ai-workspace.mastergo", "-a", "gtm-sync", "-w"])
                self.assertNotIn(TOKEN, str(run.call_args))
            with mock.patch.object(MG.subprocess, "run", return_value=mock.Mock(returncode=44, stdout="")):
                self.assertIsNone(MG.credential())

    def test_tls_verification_and_redirect_host_boundary(self):
        with mock.patch.object(MG.urllib.request, "build_opener") as build:
            MG.client()
        https = next(h for h in build.call_args.args if isinstance(h, MG.urllib.request.HTTPSHandler))
        self.assertEqual(https._context.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(https._context.check_hostname)
        for url in ["http://mastergo.com/mcp/dsl", "https://evil.invalid/mcp/dsl", "https://mastergo.com.evil.invalid/mcp/dsl",
                    "https://user@mastergo.com/mcp/dsl", "https://mastergo.com:444/mcp/dsl", "https://mastergo.com/mcp/c2d"]:
            with self.subTest(url=url), self.assertRaises(ValueError):
                MG.checked_url(url)
        req = MG.urllib.request.Request("https://mastergo.com/mcp/dsl")
        with self.assertRaises(urllib.error.HTTPError):
            MG.NoRedirect().redirect_request(req, None, 302, "", {}, "https://evil.invalid/")

    def test_fixed_requests_partial_coverage_and_private_outputs(self):
        catalog = {"fileId": "123", "pageLayerId": "1:1", "totalLayers": 2,
                   "layers": [{"id": "2:2", "name": "PRIVATE_SYNTHETIC_TITLE"}], "partial": True}
        dsl = {"nodes": [{"id": "2:2", "text": "PRIVATE_SYNTHETIC_COPY " + TOKEN}]}
        opener = mock.Mock()
        opener.open.side_effect = [response(catalog, "https://mastergo.com/mcp/page-layers"), response(dsl)]
        with mock.patch.object(MG, "credential", return_value=TOKEN), mock.patch.object(MG, "client", return_value=opener):
            result = MG.collect(self.registry, self.output)
        self.assertEqual(opener.open.call_count, 2)
        requests = [call.args[0] for call in opener.open.call_args_list]
        self.assertEqual([r.full_url for r in requests], ["https://mastergo.com/mcp/page-layers?fileId=123&layerId=1%3A1", "https://mastergo.com/mcp/dsl?fileId=123&layerId=2%3A2"])
        self.assertTrue(all(r.get_method() == "GET" for r in requests))
        self.assertEqual(requests[0].get_header("X-mg-useraccesstoken"), TOKEN)
        source = result["sources"][0]
        self.assertEqual(source["status"], "partial")
        self.assertFalse(source["coverage"]["complete"])
        self.assertTrue(source["coverage"]["truncated"])
        self.assertIsNone(source["source_as_of"])
        self.assertFalse(result["complete_text_verified"])
        self.assertFalse(result["rendered_images_read"])
        self.assertFalse(result["artifacts"][0]["capture_success"])
        self.assertTrue(result["artifacts"][1]["capture_success"])
        self.assertEqual(self.output.stat().st_mode & 0o777, 0o700)
        for path in self.output.iterdir():
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertNotIn(TOKEN, path.read_text())
        self.assertIn("PRIVATE_SYNTHETIC_COPY", (self.output / "synthetic-source-001.json").read_text())

    def test_unknown_dsl_schema_and_mismatched_target_fail_closed(self):
        for payload in [{"code": 0, "data": {}}, {"nodes": [{"id": "99:99"}]}, {"nodes": []}]:
            opener = mock.Mock()
            opener.open.return_value = response(payload)
            raw, data, error, truncated = MG.fetch(opener, TOKEN, "dsl", "123", "2:2")
            self.assertIsNotNone(raw)
            self.assertIsNone(data)
            self.assertEqual(error, "SOURCE_READ_ERROR")
            self.assertFalse(truncated)

    def test_oversize_and_http_errors_do_not_expose_error_body(self):
        opener = mock.Mock()
        opener.open.return_value = response({"nodes": [{"id": "2:2", "text": "x" * 100}]})
        with mock.patch.object(MG, "LIMIT", 64):
            raw, data, error, truncated = MG.fetch(opener, TOKEN, "dsl", "123", "2:2")
        self.assertEqual(len(raw), 64)
        self.assertIsNone(data)
        self.assertEqual(error, "PARTIAL_RESPONSE")
        self.assertTrue(truncated)
        opener.open.side_effect = urllib.error.HTTPError("https://mastergo.com/mcp/dsl", 403, TOKEN, {}, io.BytesIO(TOKEN.encode()))
        self.assertEqual(MG.fetch(opener, TOKEN, "dsl", "123", "2:2"), (None, None, "ACCESS_DENIED", False))
        opener.open.side_effect = MG.http.client.BadStatusLine(TOKEN)
        self.assertEqual(MG.fetch(opener, TOKEN, "dsl", "123", "2:2"), (None, None, "NETWORK_ERROR", False))

    def test_repo_and_unregistered_endpoint_paths_rejected_before_credentials(self):
        with mock.patch.object(MG, "REPOSITORY", self.root), mock.patch.object(MG, "credential") as credential:
            with self.assertRaises(ValueError):
                MG.collect(self.registry, self.output)
            credential.assert_not_called()
        bad = {"schema_version": 1, "sources": [dict(self.entry, base_url="https://evil.invalid")]}
        with self.assertRaises(ValueError):
            MG.validate_registry(bad)
        self.registry.chmod(0o644)
        with self.assertRaises(ValueError):
            MG.collect(self.registry, self.output)


if __name__ == "__main__":
    unittest.main()
