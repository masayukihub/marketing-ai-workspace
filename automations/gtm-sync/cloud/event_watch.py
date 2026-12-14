"""Optional private Feishu edit monitor. Never writes to Feishu, Git or messaging."""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import tempfile
import threading
import time

import cloud_runner
import feishu_collect as fc

EVENT = "drive.file.edit_v1"
TYPES = {"feishu_docx": ("docx", "document_id"), "feishu_sheet": ("sheet", "spreadsheet_token")}


class MemoryCapture(fc.SourceCapture):
    """Use the same bounded, revision-checked read path without saving responses."""
    def read(self, path, params=None, body=None):
        return self.client.request(path, params, body)


@contextmanager
def locked_directory(directory):
    import fcntl  # Dedicated Unix host, no public HTTP endpoint.
    fc.require(not directory.is_symlink(), "UNSAFE_DIRECTORY")
    directory = fc.private_path(directory)
    fd = os.open(directory, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        fc.require(info.st_uid == os.getuid() and info.st_mode & 0o777 == 0o700, "PRIVATE_DIRECTORY_REQUIRED")
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield directory / "watch.json"
    finally:
        os.close(fd)


def save(path, state):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        try:
            tmp.write(fc.canonical(state))
            tmp.flush()
            os.fsync(tmp.fileno())
            os.replace(tmp.name, path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)


def valid_hash(value):
    return isinstance(value, str) and re.fullmatch("[a-f0-9]{64}", value)


class Watch:
    def __init__(self, registry, path, app_id, tenant_key):
        fc.validate(registry)
        fc.require(registry.get("auth_mode") == "tenant" and app_id and tenant_key, "IDENTITY_REQUIRED")
        self.app_id, self.tenant_key, self.path = app_id, tenant_key, path
        self.max_pages = registry.get("max_pages", 1000)
        self.sources = {}
        for source in registry["sources"]:
            fc.require(source["kind"] in TYPES, "DOCUMENTS_ONLY")
            self.sources[fc.digest(source)] = source
        self.binding = fc.digest([app_id, tenant_key, sorted(self.sources)])
        self.rows = {}
        if path.is_symlink() or path.exists():
            fc.require(not path.is_symlink() and path.is_file() and not path.stat().st_mode & 0o077, "UNSAFE_STATE")
            stored = json.loads(path.read_bytes())
            fc.require(stored["binding"] == self.binding, "IDENTITY_OR_SCOPE_CHANGED")
            self.rows = stored["rows"]
            fc.require(isinstance(self.rows, dict) and self.rows.keys() <= self.sources.keys(), "BAD_STATE")
            for row in self.rows.values():
                fc.require(set(row) == {"digest", "checked", "changed", "count"} and valid_hash(row["digest"])
                           and all(type(row[k]) is int and row[k] >= 0 for k in ("checked", "changed", "count")),
                           "BAD_STATE")
        self.lock = threading.Lock()
        self.pending, self.recent = set(), {}

    def receive(self, data):
        """Callback only enqueues allowlisted keys. No I/O or event body logging."""
        h, e = getattr(data, "header", None), getattr(data, "event", None)
        if (getattr(h, "event_type", None) != EVENT or getattr(h, "app_id", None) != self.app_id
                or getattr(h, "tenant_key", None) != self.tenant_key):
            return
        eid = getattr(h, "event_id", None)
        if not isinstance(eid, str) or not 0 < len(eid) <= 256:
            return
        keys = set()
        for key, source in self.sources.items():
            kind, token = TYPES[source["kind"]]
            if kind != getattr(e, "file_type", None) or source[token] != getattr(e, "file_token", None):
                continue
            if kind == "sheet" and getattr(e, "sheet_id", None) not in (None, "", source["sheet_id"]):
                continue
            keys.add(key)
        if keys:
            with self.lock:
                if eid in self.recent:
                    return
                if len(self.recent) >= 2048:
                    self.recent.pop(next(iter(self.recent)))
                self.recent[eid] = True
                self.pending.update(keys)

    def drain(self):
        with self.lock:
            keys, self.pending = self.pending, set()
            return keys

    def refresh(self, keys):
        """Return counts only. Never replace a good digest on a failed or ambiguous read."""
        counts = dict(baseline=0, changed=0, unchanged=0, failed=0)
        fc.require(set(keys) <= self.sources.keys(), "UNKNOWN_SOURCE")
        try:
            client = fc.Client(cloud_runner.tenant_token())
        except Exception:
            return dict(counts, failed=len(keys))
        for key in sorted(keys):
            try:
                capture = MemoryCapture(client, self.sources[key], None, self.max_pages)
                entities, _, _ = capture.run({}, None, None)
                fc.require(entities and str(entities.get("document", "ok")).strip(), "EMPTY_REVIEW_REQUIRED")
                digest = fc.digest([key, entities])
                old = self.rows.get(key)
                now = int(time.time())
                status = "baseline" if not old else "unchanged" if old["digest"] == digest else "changed"
                row = dict(old or {"changed": 0, "count": 0}, digest=digest, checked=now)
                if status == "changed":
                    row.update(changed=now, count=row["count"] + 1)
                rows = {**self.rows, key: row}
                save(self.path, {"binding": self.binding, "rows": rows})
                self.rows = rows
                counts[status] += 1
            except Exception:
                counts["failed"] += 1
        return counts

    def reconcile(self, stop, seconds):
        deadline = 0
        while not stop.is_set():
            keys = self.drain()
            full = time.monotonic() >= deadline
            trigger = "edit" if keys else "reconcile"
            if full:
                keys = set(self.sources)
                trigger = "reconcile+edit" if trigger == "edit" else trigger
            if keys:
                result = self.refresh(keys)
                print(json.dumps(dict(result, trigger=trigger)), flush=True)
                if full:
                    deadline = time.monotonic() + seconds
            stop.wait(3)


def connection(lark, watch, secret):
    handler = lark.EventDispatcherHandler.builder("", "").register_p2_drive_file_edit_v1(watch.receive).build()
    return lark.ws.Client(watch.app_id, secret, event_handler=handler, log_level=lark.LogLevel.CRITICAL)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", type=Path, required=True)
    parser.add_argument("--reconcile-seconds", type=int, default=3600)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--poll", action="store_true", help="Periodic reads only, without event subscriptions")
    mode.add_argument("--once", action="store_true", help="One read, no socket or event subscription")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        env = os.environ
        secret = env["FEISHU_APP_SECRET"]
        fc.require(secret and args.reconcile_seconds >= 60, "CONFIG_REQUIRED")
        with locked_directory(args.state_dir) as path:
            watch = Watch(json.loads(env["GTM_WATCH_REGISTRY"]), path, env["FEISHU_APP_ID"], env["FEISHU_TENANT_KEY"])
            if args.once:
                result = watch.refresh(watch.sources)
                print(json.dumps(result))
                return 1 if result["failed"] else 0
            if args.poll:
                watch.reconcile(threading.Event(), args.reconcile_seconds)
                return 0
            import lark_oapi as lark
            socket = connection(lark, watch, secret)
            stop = threading.Event()
            worker = threading.Thread(target=watch.reconcile, args=(stop, args.reconcile_seconds))
            worker.start()
            try:
                socket.start()
            finally:
                stop.set()
                worker.join()
            print("EVENT_WATCH_STOPPED")
            return 1
    except KeyboardInterrupt:
        return 0
    except Exception:
        print("EVENT_WATCH_BLOCKED")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
