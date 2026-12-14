"""Offline contract check. Uses a synthetic SDK event object, never opens a socket."""
import importlib.metadata
import tempfile
from pathlib import Path

import lark_oapi as lark
from lark_oapi.api.drive.v1.model.p2_drive_file_edit_v1 import P2DriveFileEditV1

import event_watch as ew


def main():
    registry = {"schema_version": 1, "auth_mode": "tenant", "sources": [
        {"source_id": "test", "registered_scope_id": "example", "candidate_scope_id": "demo",
         "product_scope": "synthetic", "kind": "feishu_sheet", "spreadsheet_token": "file",
         "sheet_id": "tab", "start_column": "B", "end_column": "D", "start_row": 2, "end_row": 12}]}
    with tempfile.TemporaryDirectory() as temp:
        watch = ew.Watch(registry, Path(temp) / "watch.json", "app", "tenant")
        socket = ew.connection(lark, watch, "synthetic")
        event = P2DriveFileEditV1({"schema": "2.0", "header":
            {"event_id": "test", "event_type": ew.EVENT, "app_id": "app", "tenant_key": "tenant"},
            "event": {"file_type": "sheet", "file_token": "file", "sheet_id": "tab"}})
        watch.receive(event)
        if not isinstance(socket, lark.ws.Client) or watch.drain() != set(watch.sources):
            raise RuntimeError("SDK_CONTRACT_MISMATCH")
        watch.receive(event)
        if watch.drain():
            raise RuntimeError("DUPLICATE_EVENT")
    print("SDK contracts OK", importlib.metadata.version("lark-oapi"))


if __name__ == "__main__":
    main()
