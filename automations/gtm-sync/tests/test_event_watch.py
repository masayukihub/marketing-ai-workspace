"""Pure synthetic tests. Neither Feishu nor its SDK is contacted."""
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cloud"))
import event_watch as ew

COMMON = dict(registered_scope_id="fixture-only", candidate_scope_id="fixture", product_scope="test")
DOC = dict(COMMON, source_id="private-doc", kind="feishu_docx", document_id="fixture-doc-token")
SHEET = dict(COMMON, source_id="private-sheet", kind="feishu_sheet", spreadsheet_token="fixture-sheet-token",
             sheet_id="fixture-tab", start_column="B", end_column="C")
REG = dict(schema_version=1, auth_mode="tenant", sources=[DOC, SHEET])


def event(eid="one", kind="docx", token=DOC["document_id"], sheet=None, **overrides):
    header = dict(event_type=ew.EVENT, app_id="fixture-app", tenant_key="fixture-tenant", event_id=eid)
    return NS(header=NS(**{**header, **overrides}), event=NS(file_type=kind, file_token=token, sheet_id=sheet))


def doc(text, last=5):
    return [{"document": {"revision_id": 5}}, {"content": text}, {"document": {"revision_id": last}}]


class WatchTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "watch.json"
        self.token = self.mock(ew.cloud_runner, "tenant_token", return_value="synthetic-token")
        self.client = self.mock(ew.fc, "Client").return_value
        self.watch = ew.Watch(REG, self.path, "fixture-app", "fixture-tenant")
        self.key = ew.fc.digest(DOC)

    def mock(self, *args, **kwargs):
        p = patch.object(*args, **kwargs)
        self.addCleanup(p.stop)
        return p.start()

    def test_identity_and_resource_filter(self):
        for e in (None, NS(), event(app_id="other"), event(tenant_key="other"), event(event_type="other"),
                  event(token="unregistered"), event(kind="doc"), event(eid=""),
                  event(kind="sheet", token=SHEET["spreadsheet_token"], sheet="other")):
            self.watch.receive(e)
        self.assertFalse(self.watch.drain())
        self.watch.receive(event())
        self.watch.receive(event(eid="two"))
        self.assertEqual(self.watch.drain(), {self.key})
        self.watch.receive(event())
        self.assertFalse(self.watch.drain())
        self.token.assert_not_called()

    def test_registry_rejects_non_doc_or_user_identity(self):
        chat = dict(COMMON, source_id="chat", kind="feishu_chat", chat_id="fixture")
        for reg in (dict(REG, sources=[DOC, chat]), dict(REG, auth_mode="user")):
            with self.assertRaises(ew.fc.CaptureError):
                ew.Watch(reg, self.path, "fixture-app", "fixture-tenant")
        with self.assertRaises(ew.fc.CaptureError):
            self.watch.refresh({"unknown"})
        self.token.assert_not_called()

    def test_baseline_restart_full_digest_and_scope_lock(self):
        value = "synthetic-raw-content" * 100
        self.client.request.side_effect = doc(value) + doc(value) + doc(value + "B")
        self.assertEqual(self.watch.refresh({self.key})["baseline"], 1)
        again = ew.Watch(REG, self.path, "fixture-app", "fixture-tenant")
        self.assertEqual(again.refresh({self.key})["unchanged"], 1)
        self.assertEqual(again.refresh({self.key})["changed"], 1)
        self.assertEqual(again.rows[self.key]["count"], 1)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        for raw in ("fixture", "synthetic", "private-doc", "content", DOC["document_id"]):
            self.assertNotIn(raw, self.path.read_text())
        for reg, app in ((REG, "other"), (dict(REG, sources=[DOC]), "fixture-app")):
            with self.assertRaises(ew.fc.CaptureError):
                ew.Watch(reg, self.path, app, "fixture-tenant")

    def test_failed_reads_keep_prior_state(self):
        self.client.request.side_effect = doc("ok") + doc("race", 6) + doc("") + [ew.fc.CaptureError("ACCESS_DENIED")]
        self.watch.refresh({self.key})
        before = self.path.read_bytes()
        for _ in range(3):
            self.assertEqual(self.watch.refresh({self.key})["failed"], 1)
        self.token.side_effect = ValueError("private-error")
        self.assertEqual(self.watch.refresh({self.key})["failed"], 1)
        self.assertEqual(before, self.path.read_bytes())

    def test_sheet_scope_and_memory_only(self):
        grid = {"sheets": [{"resource_type": "sheet", "sheet_id": SHEET["sheet_id"],
                            "grid_properties": {"row_count": 12, "column_count": 9}}]}
        values = {"valueRange": {"majorDimension": "ROWS", "values": [["synthetic-cell"]]}, "revision": 1}
        self.client.request.side_effect = [grid, values, grid]
        self.watch.receive(event(kind="sheet", token=SHEET["spreadsheet_token"], sheet=SHEET["sheet_id"]))
        keys = self.watch.drain()
        self.assertEqual(keys, {ew.fc.digest(SHEET)})
        self.assertEqual(self.watch.refresh(keys)["baseline"], 1)
        self.assertIn("fixture-tab%21B1%3AC12", self.client.request.call_args_list[1].args[0])
        self.assertNotIn("synthetic-cell", self.path.read_text())

    def test_no_write_or_advance_on_initial_error(self):
        self.client.request.side_effect = ew.fc.CaptureError("AUTH_REQUIRED")
        self.assertEqual(self.watch.refresh(self.watch.sources)["failed"], 2)
        self.assertFalse(self.path.exists())
        self.assertFalse(self.watch.rows)

    def test_private_state_directory_and_symlink(self):
        with ew.locked_directory(self.path.parent) as path:
            self.assertEqual(path, self.path)
        self.path.symlink_to(self.path.parent / "anything")
        with self.assertRaises(ew.fc.CaptureError):
            ew.Watch(REG, self.path, "fixture-app", "fixture-tenant")
        self.path.parent.chmod(0o755)
        with self.assertRaises(ew.fc.CaptureError), ew.locked_directory(self.path.parent):
            self.fail()

    def test_poll_mode_needs_no_sdk(self):
        env = dict(FEISHU_APP_ID="fixture-app", FEISHU_APP_SECRET="fixture-test",
                   FEISHU_TENANT_KEY="fixture-tenant", GTM_WATCH_REGISTRY=json.dumps(REG))
        with patch.dict(os.environ, env, clear=True), patch.object(ew.os, "umask"), patch.object(
                sys, "argv", ["watch", "--poll", "--state-dir", str(self.path.parent)]), patch.dict(
                sys.modules, {"lark_oapi": None}), patch.object(ew.Watch, "reconcile") as poll:
            self.assertEqual(ew.main(), 0)
            self.assertEqual(poll.call_args.args[1], 3600)

    def test_sdk_handler_and_reconcile(self):
        sdk = Mock()
        socket = ew.connection(sdk, self.watch, "synthetic")
        builder = sdk.EventDispatcherHandler.builder
        builder.assert_called_once_with("", "")
        builder.return_value.register_p2_drive_file_edit_v1.assert_called_once_with(self.watch.receive)
        socket.start.assert_not_called()
        stop = Mock()
        stop.is_set.side_effect = [False, False, True]
        stop.wait.side_effect = lambda _: self.watch.receive(event())
        with patch.object(self.watch, "refresh", return_value={"failed": 0}) as read, patch("builtins.print") as emit:
            self.watch.reconcile(stop, 60)
        self.assertEqual([c.args[0] for c in read.call_args_list], [set(self.watch.sources), {self.key}])
        self.assertEqual([json.loads(c.args[0])["trigger"] for c in emit.call_args_list], ["reconcile", "edit"])


if __name__ == "__main__":
    unittest.main()
