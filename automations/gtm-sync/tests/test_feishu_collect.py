import importlib.util
import json
import os
from pathlib import Path
import ssl
import tempfile
import unittest
from datetime import datetime, timezone, timedelta
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location("feishu_collect", Path(__file__).parents[1] / "cloud" / "feishu_collect.py")
f = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(f)
NOW = datetime(2030, 3, 10, tzinfo=timezone.utc)


def source(kind, **extra):
    return dict(source_id="synthetic-source", registered_scope_id="synthetic-source-v1", kind=kind,
                project_id=None, candidate_scope_id="synthetic-scope", product_scope="Synthetic variant", **extra)


class FakeClient:
    def __init__(self, responses):
        self.responses, self.calls = iter(responses), []

    def request(self, path, params=None, body=None):
        self.calls.append((path, params, body))
        result = next(self.responses)
        if isinstance(result, Exception):
            raise result
        return result


class CollectorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.registry = self.base / "registry.json"
        self.state = self.base / "state"
        self.counter = 0

    def tearDown(self):
        self.temp.cleanup()

    def run_capture(self, item, responses, now=NOW, **settings):
        self.counter += 1
        self.registry.write_text(json.dumps(dict(schema_version=1, sources=[item], **settings)))
        self.registry.chmod(0o600)
        client = FakeClient(responses)
        output = self.base / str(self.counter)
        with patch.dict(os.environ, {"FEISHU_ACCESS_TOKEN": "synthetic-secret"}, clear=True), patch.object(f, "Client", return_value=client):
            result = f.collect(self.registry, self.state, output, now)
        normalized = json.loads((output / "normalized/synthetic-scope.json").read_text())
        return result, normalized, client, output

    def test_missing_token_no_network_and_no_identity_fallback(self):
        self.registry.write_text(json.dumps({"schema_version": 1, "auth_mode": "tenant", "sources": [source("feishu_docx", document_id="doc")]}))
        self.registry.chmod(0o600)
        with patch.dict(os.environ, {"FEISHU_USER_ACCESS_TOKEN": "user-only"}, clear=True), patch.object(f, "Client") as client:
            result = f.collect(self.registry, self.state, self.base / "missing", NOW)
        client.assert_not_called()
        self.assertEqual(result["sources"][0]["status"], "not_configured")
        self.assertFalse(result["production_ready"])

    def test_doc_revision_drift_does_not_replace_success(self):
        item = source("feishu_docx", document_id="doc")
        result, normalized, _, _ = self.run_capture(item, [{"document": {"revision_id": 1}}, {"content": "first"}, {"document": {"revision_id": 1}}])
        previous = (self.state / "state.json").read_bytes()
        result, normalized, _, _ = self.run_capture(item, [{"document": {"revision_id": 1}}, {"content": "second"}, {"document": {"revision_id": 2}}], NOW + timedelta(days=7))
        self.assertEqual(result["sources"][0]["status"], "partial")
        self.assertIsNone(result["sources"][0]["diff"])
        self.assertEqual((self.state / "state.json").read_bytes(), previous)
        self.assertEqual(normalized["sources"][0]["observations"], [])

    def test_full_hash_detects_change_beyond_excerpt(self):
        item = source("feishu_docx", document_id="doc")
        text = "x" * 1500
        first = self.run_capture(item, [{"document": {"revision_id": 1}}, {"content": text + "A"}, {"document": {"revision_id": 1}}])
        self.assertEqual(first[1]["sources"][0]["status"], "partial")
        self.assertEqual(first[1]["sources"][0]["error_code"], "TEXT_ONLY_CAPTURE")
        second = self.run_capture(item, [{"document": {"revision_id": 2}}, {"content": text + "B"}, {"document": {"revision_id": 2}}], NOW + timedelta(days=7))
        self.assertTrue(first[0]["sources"][0]["diff"]["baseline"])
        self.assertEqual(second[0]["sources"][0]["diff"]["changed"], ["document"])
        a, b = first[1]["sources"][0]["observations"][0], second[1]["sources"][0]["observations"][0]
        self.assertEqual(a["id"], b["id"])
        self.assertEqual(a["summary"], b["summary"])
        self.assertNotEqual(a["evidence_location"], b["evidence_location"])
        self.assertEqual(b["classification"], "UNVERIFIED")

    def test_base_real_pagination_and_failure_preserves_checkpoint(self):
        item = source("feishu_bitable", app_token="base", table_id="table", field_names=["Task"])
        result, _, client, _ = self.run_capture(item, [
            {"items": [{"record_id": "r1", "fields": {"Task": "A", "email": "hidden"}}], "total": 2, "has_more": True, "page_token": "next"},
            {"items": [{"record_id": "r2", "fields": {"Task": "B"}}], "total": 2, "has_more": False}])
        self.assertTrue(result["sources"][0]["capture_complete"])
        self.assertEqual(client.calls[1][1]["page_token"], "next")
        self.assertEqual(client.calls[0][2], {"field_names": ["Task"], "automatic_fields": False})
        previous = (self.state / "state.json").read_bytes()
        result, _, _, _ = self.run_capture(item, [
            {"items": [], "total": 2, "has_more": True, "page_token": "next"}, f.CaptureError("ACCESS_DENIED")], NOW + timedelta(days=7))
        self.assertFalse(result["sources"][0]["capture_complete"])
        self.assertEqual((self.state / "state.json").read_bytes(), previous)

    def test_chat_window_threads_partial_and_tracked_threads(self):
        item = source("feishu_chat", chat_id="oc_test", thread_ids=[])
        msg = {"message_id": "om_test", "chat_id": "oc_test", "thread_id": "omt_test", "create_time": str(int(NOW.timestamp() * 1000) - 1000), "body": {"content": "Synthetic"}}
        result, normalized, client, _ = self.run_capture(item, [{"items": [msg], "has_more": False}, {"items": [msg], "has_more": False}])
        self.assertEqual(result["sources"][0]["status"], "partial")
        self.assertTrue(result["sources"][0]["capture_complete"])
        self.assertNotIn("start_time", client.calls[1][1])
        self.assertEqual(client.calls[1][1]["container_id_type"], "thread")
        saved = json.loads((self.state / "state.json").read_text())["sources"]["synthetic-source"]
        self.assertIsNone(saved["last_complete_source_capture"])
        _, _, client, _ = self.run_capture(item, [{"items": [], "has_more": False}, {"items": [msg], "has_more": False}], NOW + timedelta(days=7))
        self.assertEqual(client.calls[0][1]["start_time"], str(int((NOW - timedelta(hours=24)).timestamp())))
        self.assertEqual(client.calls[1][1]["container_id"], "omt_test")
        spec = importlib.util.spec_from_file_location("runtime", Path(__file__).parents[1] / "gtm_sync.py")
        runtime = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(runtime)
        runtime.validate(normalized, f.REPOSITORY)

    def test_base_empty_success_cannot_retract_or_advance(self):
        item = source("feishu_bitable", app_token="base", table_id="table", field_names=["Task"])
        self.run_capture(item, [{"items": [{"record_id": "r1", "fields": {"Task": "A"}}], "total": 1, "has_more": False}])
        prior = (self.state / "state.json").read_bytes()
        result, normalized, _, _ = self.run_capture(item, [{"items": [], "total": 0, "has_more": False}], NOW + timedelta(days=7))
        record = normalized["sources"][0]
        self.assertEqual(record["status"], "partial")
        self.assertFalse(record["coverage"]["complete"])
        self.assertEqual(record["error_code"], "EMPTY_SNAPSHOT_REVIEW_REQUIRED")
        self.assertNotIn("tombstones", record)
        self.assertIsNone(result["sources"][0]["diff"])
        self.assertEqual((self.state / "state.json").read_bytes(), prior)

    def test_sheet_chunks_all_rows_and_revision_mismatch(self):
        item = source("feishu_sheet", spreadsheet_token="sheet", sheet_id="tab", start_column="A", end_column="C")
        grid = {"sheets": [{"sheet_id": "tab", "resource_type": "sheet", "grid_properties": {"row_count": 201, "column_count": 3}}]}
        def values(revision):
            return {"revision": revision, "valueRange": {"majorDimension": "ROWS", "values": [["test"]]}}
        result, _, client, _ = self.run_capture(item, [grid, values(1), values(1), grid])
        self.assertTrue(result["sources"][0]["capture_complete"])
        self.assertIn("A201%3AC201", client.calls[2][0])
        result, _, _, _ = self.run_capture(item, [grid, values(1), values(2)], NOW + timedelta(days=7))
        self.assertFalse(result["sources"][0]["capture_complete"])

    def test_sheet_bounded_rows_and_same_tab_different_file(self):
        item = source("feishu_sheet", spreadsheet_token="workbookA", sheet_id="shared",
                      start_column="C", end_column="H", start_row=5, end_row=8)
        grid = {"sheets": [{"sheet_id": "shared", "resource_type": "sheet",
                           "grid_properties": {"row_count": 250, "column_count": 10}}]}
        values = {"revision": 2, "valueRange": {"majorDimension": "ROWS", "values": [[1], [], [3]]}}
        result, _, client, _ = self.run_capture(item, [grid, values, grid])
        self.assertTrue(result["sources"][0]["capture_complete"])
        self.assertIn("/workbookA/values/shared%21C5%3AH8", client.calls[1][0])
        previous = (self.state / "state.json").read_bytes()
        with self.assertRaisesRegex(f.CaptureError, "SOURCE_SCOPE_CHANGED"):
            self.run_capture(dict(item, spreadsheet_token="workbookB"), [], NOW + timedelta(days=1))
        for rows in ([], [[None], [""]], [[1]] * 5, [[1] * 7]):
            data = {"revision": 3, "valueRange": {"majorDimension": "ROWS", "values": rows}}
            result, _, _, _ = self.run_capture(item, [grid, data, grid], NOW + timedelta(days=2))
            self.assertFalse(result["sources"][0]["capture_complete"])
            self.assertEqual(previous, (self.state / "state.json").read_bytes())

    def test_bad_bounds_and_empty_first_capture_do_not_pass(self):
        item = source("feishu_sheet", spreadsheet_token="synthetic", sheet_id="shared",
                      start_column="C", end_column="H")
        for extra in (dict(start_row=2), dict(end_row=2), dict(start_row=3, end_row=2),
                      dict(start_row=True, end_row=2), dict(start_row=0, end_row=2)):
            with self.assertRaises(f.CaptureError):
                f.validate(dict(schema_version=1, sources=[dict(item, **extra)]))
        data = source("feishu_bitable", app_token="base", table_id="table", field_names=["Task"])
        result, _, _, _ = self.run_capture(data, [{"total": 0, "items": [], "has_more": False}])
        self.assertFalse(result["sources"][0]["capture_complete"])
        self.assertEqual(result["sources"][0]["error_code"], "EMPTY_SNAPSHOT_REVIEW_REQUIRED")

    def test_page_cap_loop_and_private_files(self):
        item = source("feishu_bitable", app_token="base", table_id="table", field_names=["Task"])
        result, _, _, output = self.run_capture(item, [{"items": [], "total": 1, "has_more": True, "page_token": "p"}], max_pages=1)
        self.assertEqual(result["sources"][0]["error_code"], "PAGE_LIMIT")
        for path in output.rglob("*"):
            self.assertEqual(path.stat().st_mode & 0o077, 0)
        self.assertEqual((self.state / "state.json").stat().st_mode & 0o777, 0o600)

    def test_tls_host_method_and_redaction(self):
        client = f.Client("synthetic-secret")
        https = next(h for h in client.opener.handlers if isinstance(h, f.urllib.request.HTTPSHandler))
        self.assertEqual(https._context.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(https._context.check_hostname)
        for url in ("http://open.feishu.cn/open-apis/im/v1/messages", "https://evil.test/open-apis/im/v1/messages", "https://open.feishu.cn/open-apis/im/v1/messages/om_1"):
            with self.assertRaises(f.CaptureError):
                f.checked_url(url, "GET")
        with self.assertRaises(f.CaptureError):
            f.checked_url("https://open.feishu.cn/open-apis/im/v1/messages", "POST")
        with self.assertRaises(f.CaptureError):
            f.NoRedirect().redirect_request(None, None, 302, "", {}, "https://evil.test")
        clean = f.scrub({"email": "a@example.com", "text": "a@example.com token-synthetic phone: 123-456-7890", "sender": {"id": "hidden"}}, "token-synthetic")
        self.assertNotIn("sender", clean)
        self.assertNotIn("example.com", json.dumps(clean))
        self.assertNotIn("token-synthetic", json.dumps(clean))

    def test_scope_and_contact_field_guards(self):
        for item in (source("feishu_bitable", app_token="base", table_id="table", field_names=["Phone"]),
                     source("feishu_docx", document_id="https://evil.test")):
            with self.assertRaises(f.CaptureError):
                f.validate({"schema_version": 1, "sources": [item]})
        with self.assertRaises(f.CaptureError):
            f.private_path(f.REPOSITORY / "raw.json")


if __name__ == "__main__":
    unittest.main()
