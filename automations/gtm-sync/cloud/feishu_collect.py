#!/usr/bin/env python3
"""Private, bounded Feishu evidence capture; no source or credential writes to Git.

Official contracts: open.feishu.cn/document/{server-docs/im-v1/message/list,
server-docs/docs/docs/docx-v1/document/raw_content,
server-docs/docs/sheets-v3/data-operation/reading-a-single-range,
docs/bitable-v1/app-table-record/search}.md
"""
import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

REPOSITORY = Path(__file__).resolve().parents[3]
BASE = "https://open.feishu.cn"
LIMIT = 10 * 1024 * 1024
SLUG = re.compile(r"[a-z0-9][a-z0-9_-]{0,95}\Z")
REF = re.compile(r"[A-Za-z0-9_-]{1,120}\Z")
CONTACT = re.compile(r"email|e-mail|phone|mobile|address|邮箱|電話|电话|手机号|私联|住址|收货地址", re.I)
ENDPOINTS = (
    r"/open-apis/docx/v1/documents/[A-Za-z0-9_-]+(?:/raw_content)?",
    r"/open-apis/sheets/v3/spreadsheets/[A-Za-z0-9_-]+/sheets/query",
    r"/open-apis/sheets/v2/spreadsheets/[A-Za-z0-9_-]+/values/[A-Za-z0-9_!:%-]+",
    r"/open-apis/bitable/v1/apps/[A-Za-z0-9_-]+/tables/[A-Za-z0-9_-]+/records/search",
    r"/open-apis/im/v1/messages",
)


class CaptureError(Exception):
    pass


def require(ok, code="INVALID_REGISTRY"):
    if not ok:
        raise CaptureError(code)


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def scrub(value, token=""):
    """Minimize known contact fields; free text still needs private-only storage."""
    if isinstance(value, dict):
        return {k: scrub(v, token) for k, v in value.items()
                if not CONTACT.search(k) and k not in {"sender", "mentions", "created_by", "last_modified_by"}}
    if isinstance(value, list):
        return [scrub(v, token) for v in value]
    if isinstance(value, str):
        value = value.replace(token, "[REDACTED_TOKEN]") if token else value
        value = re.sub(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", "[REDACTED_EMAIL]", value)
        return re.sub(r"(?i)(?:tel|phone|mobile|電話|电话|手机)\s*[:：]?\s*\+?[\d ()-]{7,}",
                      "[REDACTED_PHONE]", value)
    return value


def checked_url(url, method):
    parsed = urllib.parse.urlsplit(url)
    require(parsed.scheme == "https" and parsed.netloc == "open.feishu.cn" and not parsed.fragment
            and any(re.fullmatch(p, parsed.path) for p in ENDPOINTS), "URL_NOT_ALLOWED")
    require(method == ("POST" if parsed.path.endswith("/records/search") else "GET"), "METHOD_NOT_ALLOWED")
    return url


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise CaptureError("REDIRECT_BLOCKED")


class Client:
    def __init__(self, token):
        self.token = token
        self.opener = urllib.request.build_opener(
            NoRedirect(), urllib.request.HTTPSHandler(context=ssl.create_default_context()))

    def request(self, path, params=None, body=None):
        method = "POST" if body is not None else "GET"
        url = checked_url(BASE + path + ("?" + urllib.parse.urlencode(params) if params else ""), method)
        req = urllib.request.Request(url, data=canonical(body) if body is not None else None,
                                     method=method, headers={"Authorization": "Bearer " + self.token,
                                     "Content-Type": "application/json; charset=utf-8"})
        for attempt in range(3):
            try:
                with self.opener.open(req, timeout=45) as response:
                    checked_url(response.geturl(), method)
                    raw = response.read(LIMIT + 1)
                require(len(raw) <= LIMIT, "RESPONSE_TOO_LARGE")
                result = json.loads(raw)
                require(isinstance(result, dict) and type(result.get("code")) is int, "INVALID_RESPONSE")
                require(result["code"] == 0, "API_ERROR_" + str(abs(result["code"])))
                require(isinstance(result.get("data"), dict), "INVALID_RESPONSE")
                return scrub(result["data"], self.token)
            except urllib.error.HTTPError as exc:
                if exc.code in {429, 500, 502, 503, 504} and attempt < 2:
                    time.sleep(0.5 * (2 ** attempt))
                    continue
                raise CaptureError({401: "AUTH_REQUIRED", 403: "ACCESS_DENIED", 429: "RATE_LIMITED"}.get(exc.code, "HTTP_ERROR")) from None
            except (urllib.error.URLError, OSError, TimeoutError, http.client.HTTPException):
                raise CaptureError("NETWORK_ERROR") from None
            except (ValueError, UnicodeError):
                raise CaptureError("INVALID_RESPONSE") from None


def private_path(path):
    path = Path(path).resolve()
    require(not path.is_relative_to(REPOSITORY), "PRIVATE_PATH_REQUIRED")
    return path


def save(path, value):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(canonical(value) + b"\n")


def column_number(value):
    require(isinstance(value, str) and bool(re.fullmatch(r"[A-Z]{1,3}", value)))
    result = 0
    for char in value:
        result = result * 26 + ord(char) - 64
    return result


def validate(registry):
    require(isinstance(registry, dict) and registry.get("schema_version") == 1)
    require(set(registry) <= {"schema_version", "auth_mode", "lookback_days", "overlap_hours", "max_pages", "sources"})
    require(registry.get("auth_mode", "user") in {"user", "tenant"})
    for key, default, maximum in (("lookback_days", 7, 365), ("overlap_hours", 24, 168), ("max_pages", 1000, 10000)):
        require(type(registry.get(key, default)) is int and 1 <= registry.get(key, default) <= maximum)
    require(isinstance(registry.get("sources"), list) and 1 <= len(registry["sources"]) <= 100)
    seen = set()
    common = {"source_id", "registered_scope_id", "kind", "project_id", "candidate_scope_id", "product_scope"}
    kinds = {"feishu_docx": {"document_id"}, "feishu_sheet": {"spreadsheet_token", "sheet_id", "start_column", "end_column", "start_row", "end_row"},
             "feishu_bitable": {"app_token", "table_id", "field_names"}, "feishu_chat": {"chat_id", "thread_ids"}}
    for source in registry["sources"]:
        require(isinstance(source, dict) and source.get("kind") in kinds)
        require(set(source) <= common | kinds[source["kind"]])
        for key in ("source_id", "registered_scope_id"):
            require(isinstance(source.get(key), str) and SLUG.fullmatch(source[key]))
        scope = source.get("project_id") or source.get("candidate_scope_id")
        require(isinstance(scope, str) and SLUG.fullmatch(scope))
        require(isinstance(source.get("product_scope"), str) and bool(source["product_scope"].strip()))
        require(source["source_id"] not in seen)
        seen.add(source["source_id"])
        for key in kinds[source["kind"]] - {"thread_ids", "field_names", "start_column", "end_column", "start_row", "end_row"}:
            require(isinstance(source.get(key), str) and REF.fullmatch(source[key]))
        if source["kind"] == "feishu_sheet":
            require(column_number(source.get("start_column")) <= column_number(source.get("end_column")))
            if "start_row" in source or "end_row" in source:
                require(type(source.get("start_row")) is int and type(source.get("end_row")) is int
                        and 1 <= source["start_row"] <= source["end_row"] <= 1_000_000)
        if source["kind"] == "feishu_bitable":
            fields = source.get("field_names")
            require(isinstance(fields, list) and 1 <= len(fields) <= 200)
            require(all(isinstance(f, str) and f and not CONTACT.search(f) for f in fields))
        if source["kind"] == "feishu_chat":
            threads = source.get("thread_ids", [])
            require(isinstance(threads, list) and all(isinstance(t, str) and REF.fullmatch(t) for t in threads))


class SourceCapture:
    def __init__(self, client, source, directory, max_pages):
        self.client, self.source, self.directory, self.max_pages = client, source, directory, max_pages
        self.artifacts = []

    def read(self, path, params=None, body=None):
        data = self.client.request(path, params, body)
        name = f"{self.source['source_id']}-{len(self.artifacts):05d}.json"
        save(self.directory / name, data)
        self.artifacts.append({"file": name, "sha256": digest(data), "bytes": len(canonical(data))})
        return data

    def pages(self, path, params, body=None):
        seen = set()
        for _ in range(self.max_pages):
            data = self.read(path, params, body)
            require(isinstance(data.get("items"), list) and type(data.get("has_more")) is bool, "INVALID_PAGINATION")
            yield data
            if not data["has_more"]:
                return
            token = data.get("page_token")
            require(isinstance(token, str) and token and token not in seen, "PAGINATION_LOOP")
            seen.add(token)
            params = dict(params, page_token=token)
        raise CaptureError("PAGE_LIMIT")

    def run(self, previous, start, cutoff):
        source, entities = self.source, {}
        kind = source["kind"]
        if kind == "feishu_docx":
            path = "/open-apis/docx/v1/documents/" + source["document_id"]
            first = self.read(path)["document"]["revision_id"]
            require(type(first) is int and first >= 1, "INVALID_RESPONSE")
            data = self.read(path + "/raw_content")
            require(isinstance(data.get("content"), str), "INVALID_RESPONSE")
            last = self.read(path)["document"]["revision_id"]
            require(type(last) is int and first == last, "SOURCE_CHANGED_DURING_READ")
            entities["document"] = data["content"]
            scope = "Registered Docx plain text; excludes images, attachments and embedded Sheet/Base content."
        elif kind == "feishu_sheet":
            path = "/open-apis/sheets/v3/spreadsheets/" + source["spreadsheet_token"] + "/sheets/query"
            def grid():
                sheets = self.read(path)["sheets"]
                found = [x for x in sheets if x.get("sheet_id") == source["sheet_id"]]
                require(len(found) == 1 and found[0].get("resource_type") == "sheet", "SHEET_NOT_FOUND")
                return found[0]["grid_properties"]
            before = grid()
            rows = before["row_count"]
            require(type(rows) is int and rows > 0, "INVALID_RESPONSE")
            require(column_number(source["end_column"]) <= before["column_count"], "SHEET_SCOPE_OUT_OF_BOUNDS")
            first_row, last_row = source.get("start_row", 1), source.get("end_row", rows)
            require(last_row <= rows, "SHEET_SCOPE_OUT_OF_BOUNDS")
            require((last_row - first_row + 200) // 200 <= self.max_pages, "PAGE_LIMIT")
            revisions = set()
            for row in range(first_row, last_row + 1, 200):
                area = f"{source['sheet_id']}!{source['start_column']}{row}:{source['end_column']}{min(row + 199, last_row)}"
                data = self.read("/open-apis/sheets/v2/spreadsheets/" + source["spreadsheet_token"] + "/values/" + urllib.parse.quote(area, safe=""),
                                 {"valueRenderOption": "ToString", "dateTimeRenderOption": "FormattedString", "user_id_type": "open_id"})
                value = data["valueRange"]
                require(value.get("majorDimension") == "ROWS" and isinstance(value.get("values"), list), "INVALID_RESPONSE")
                require(len(value["values"]) <= min(200, last_row - row + 1), "INVALID_RESPONSE")
                revisions.add(data["revision"])
                require(type(data["revision"]) is int and data["revision"] >= 0, "INVALID_RESPONSE")
                for offset, cells in enumerate(value["values"]):
                    require(isinstance(cells, list) and
                            len(cells) <= column_number(source["end_column"]) - column_number(source["start_column"]) + 1,
                            "INVALID_RESPONSE")
                    if any(cell is not None and cell != "" for cell in cells):
                        entities[f"row-{row + offset}"] = cells
            require(len(revisions) == 1 and grid() == before, "SOURCE_CHANGED_DURING_READ")
            scope = f"Registered sheet columns {source['start_column']}:{source['end_column']}, rows {first_row}:{last_row}; no images or cross-sheet/array formula results."
        elif kind == "feishu_bitable":
            path = f"/open-apis/bitable/v1/apps/{source['app_token']}/tables/{source['table_id']}/records/search"
            totals = set()
            for data in self.pages(path, {"page_size": 500}, {"field_names": source["field_names"], "automatic_fields": False}):
                require(type(data.get("total")) is int, "INVALID_RESPONSE")
                totals.add(data["total"])
                for record in data["items"]:
                    rid = record["record_id"]
                    require(rid not in entities, "DUPLICATE_RECORD")
                    entities[rid] = {k: v for k, v in record["fields"].items() if k in source["field_names"]}
            require(totals == {len(entities)}, "INCONSISTENT_TOTAL")
            scope = "Registered Base table and explicit field allowlist; full pagination, not an atomic snapshot or attachment download."
        else:
            threads = set(previous.get("threads", [])) | set(source.get("thread_ids", []))
            params = {"container_id_type": "chat", "container_id": source["chat_id"], "start_time": str(int(start.timestamp())),
                      "end_time": str(int(cutoff.timestamp())), "page_size": 50, "sort_type": "ByCreateTimeAsc"}
            def consume(data):
                for item in data["items"]:
                    require(item.get("chat_id") == source["chat_id"], "SCOPE_MISMATCH")
                    created = int(item["create_time"]) / 1000
                    if created <= cutoff.timestamp():
                        entities[item["message_id"]] = item
                    if item.get("thread_id"):
                        threads.add(item["thread_id"])
            for data in self.pages("/open-apis/im/v1/messages", params):
                consume(data)
            for thread in sorted(threads):
                require(REF.fullmatch(thread), "INVALID_THREAD")
                for data in self.pages("/open-apis/im/v1/messages", {"container_id_type": "thread", "container_id": thread,
                                       "page_size": 50, "sort_type": "ByCreateTimeAsc"}):
                    consume(data)
            scope = f"Creation-time window {start.isoformat()} to {cutoff.isoformat()} plus registered/discovered threads. PARTIAL: replies in undiscovered older threads and older message edits may be absent; no images/files."
            return entities, scope, sorted(threads)
        require(bool(entities) and (kind != "feishu_docx" or bool(entities["document"].strip())),
                "EMPTY_SNAPSHOT_REVIEW_REQUIRED")
        return entities, scope, []


def collect(registry_path, state_dir, output_dir, now=None):
    registry_path, state_dir, output_dir = map(private_path, (registry_path, state_dir, output_dir))
    require(not registry_path.stat().st_mode & 0o077, "REGISTRY_MUST_BE_PRIVATE")
    registry = json.loads(registry_path.read_text())
    validate(registry)
    instant = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    cutoff = instant.replace(microsecond=0)
    # Time is evidence, not a run identifier. Preserve the replay check for a
    # given Actions run, and avoid embedding the private scope name in the ID.
    run_key = (["actions", os.environ["GITHUB_RUN_ID"]] if os.environ.get("GITHUB_RUN_ID")
               else ["local", instant.isoformat()])
    state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    require(not state_dir.stat().st_mode & 0o077, "STATE_MUST_BE_PRIVATE")
    output_dir.mkdir(mode=0o700, parents=True, exist_ok=False)
    raw_dir, normalized_dir = output_dir / "raw", output_dir / "normalized"
    raw_dir.mkdir(mode=0o700)
    normalized_dir.mkdir(mode=0o700)
    lock = state_dir / ".capture-lock"
    lock_fd = os.open(lock, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    os.close(lock_fd)
    try:
        state_path = state_dir / "state.json"
        if state_path.exists():
            require(not state_path.is_symlink() and not state_path.stat().st_mode & 0o077, "STATE_MUST_BE_PRIVATE")
        state = json.loads(state_path.read_text()) if state_path.exists() else {"schema_version": 1, "sources": {}}
        require(state.get("schema_version") == 1 and isinstance(state.get("sources"), dict), "INVALID_STATE")
        require(set(state["sources"]) <= {s["source_id"] for s in registry["sources"]}, "SOURCE_SCOPE_REMOVED")
        mode = registry.get("auth_mode", "user")
        token = os.environ.get("FEISHU_ACCESS_TOKEN", "").strip()
        if mode == "user" and not token:
            token = os.environ.get("FEISHU_USER_ACCESS_TOKEN", "").strip()
        require(not token or not re.search(r"[\x00-\x20\x7f]", token), "INVALID_CREDENTIAL")
        client = Client(token) if token else None
        groups, health = {}, []
        for source in registry["sources"]:
            sid = source["source_id"]
            previous = state["sources"].get(sid, {})
            fingerprint = digest({"source": source, "auth_mode": mode})
            require(not previous or previous.get("scope_hash") == fingerprint, "SOURCE_SCOPE_CHANGED")
            initial = cutoff - timedelta(days=registry.get("lookback_days", 7))
            start = datetime.fromisoformat(previous["window_checkpoint"]) - timedelta(hours=registry.get("overlap_hours", 24)) if previous.get("window_checkpoint") else initial
            if previous.get("window_checkpoint"):
                require(datetime.fromisoformat(previous["window_checkpoint"]) <= cutoff, "STATE_FROM_FUTURE")
            require(start <= cutoff, "STATE_FROM_FUTURE")
            captured = SourceCapture(client, source, raw_dir, registry.get("max_pages", 1000))
            record = {k: source[k] for k in ("source_id", "registered_scope_id", "kind")}
            record.update(attempted_at=cutoff.isoformat(), source_as_of=None, status="not_configured",
                          coverage={"complete": False, "truncated": False, "scope": "Registered source not read."}, observations=[])
            report = {"source_id": sid, "capture_complete": False, "previous_checkpoint": previous.get("window_checkpoint"), "diff": None}
            if client:
                try:
                    entities, scope, threads = captured.run(previous, start, cutoff)
                    is_chat = source["kind"] == "feishu_chat"
                    partial_scope = is_chat or source["kind"] == "feishu_docx"
                    record.update(status="partial" if partial_scope else "success", coverage={"complete": not partial_scope, "truncated": False, "scope": scope})
                    if is_chat:
                        record["error_code"] = "HISTORICAL_THREAD_GAP"
                    elif partial_scope:
                        record["error_code"] = "TEXT_ONLY_CAPTURE"
                    hashes = {key: digest(value) for key, value in entities.items()}
                    old = previous.get("hashes", {})
                    report["diff"] = {"baseline": not bool(previous), "baseline_items": len(hashes) if not previous else 0,
                                      "added": sorted(set(hashes) - set(old)) if previous else [],
                                      "changed": sorted(k for k in hashes.keys() & old.keys() if hashes[k] != old[k]),
                                      "removed_review_only": sorted(set(old) - set(hashes)) if not is_chat else []}
                    for key, value in entities.items():
                        oid = "e-" + hashlib.sha256(key.encode()).hexdigest()[:32]
                        record["observations"].append({"id": oid, "classification": "UNVERIFIED",
                            "source_id": sid, "observed_at": cutoff.isoformat(), "product_scope": source["product_scope"],
                            "summary": (value if isinstance(value, str) else json.dumps(value, ensure_ascii=False))[:1200] or "Empty source text.",
                            "evidence_location": f"entity:{key}; content-sha256:{hashes[key]}",
                            "next_action": "Review source evidence; capture is not fact or publication approval."})
                    # A bounded chat checkpoint is NOT a whole-source success watermark.
                    state["sources"][sid] = {"scope_hash": fingerprint, "hashes": dict(old, **hashes) if is_chat else hashes,
                        "threads": threads, "window_checkpoint": cutoff.isoformat(),
                        "last_complete_source_capture": previous.get("last_complete_source_capture") if partial_scope else cutoff.isoformat()}
                    report["capture_complete"] = True
                except (CaptureError, KeyError, TypeError, ValueError) as exc:
                    record.update(status="partial" if captured.artifacts else "failed",
                                  error_code=str(exc) if isinstance(exc, CaptureError) else "INVALID_RESPONSE")
                    record["coverage"]["complete"] = False
                    record["coverage"]["truncated"] = record["error_code"] in {"PAGE_LIMIT", "RESPONSE_TOO_LARGE", "PAGINATION_LOOP"}
                    record["coverage"]["scope"] = "Registered source capture incomplete; previous complete baseline retained; inspect private artifacts."
            else:
                record["error_code"] = "ADAPTER_NOT_CONFIGURED"
            report.update(status=record["status"], error_code=record.get("error_code"), artifacts=captured.artifacts,
                          coverage=record["coverage"], source_as_of=None)
            health.append(report)
            group = source.get("project_id") or source["candidate_scope_id"]
            if group not in groups:
                groups[group] = {"schema_version": 1, "run_id": "cloud-" + digest([run_key, group]),
                    "project_id": source.get("project_id"), "run_at": cutoff.isoformat(), "expected_source_ids": [], "sources": []}
                if not source.get("project_id"):
                    groups[group]["candidate_scope_id"] = group
            groups[group]["expected_source_ids"].append(sid)
            groups[group]["sources"].append(record)
        for group, normalized in groups.items():
            save(normalized_dir / (group + ".json"), normalized)
        result = {"schema_version": 1, "captured_at": cutoff.isoformat(), "auth_mode": mode,
                  "production_ready": False, "credential_mode_readiness": "TENANT_TOKEN_INJECTED" if mode == "tenant" and token else "NOT_READY",
                  "semantic_review_required": True,
                  "sources": health, "normalized_files": ["normalized/" + name + ".json" for name in groups],
                  "privacy": "Known contact fields/patterns removed; unstructured text is private and must never be uploaded to Git."}
        save(output_dir / "collection.json", result)
        staged = state_dir / ("state-" + cutoff.strftime("%Y%m%dT%H%M%SZ") + ".tmp")
        save(staged, state)
        os.replace(staged, state_path)
        return result
    finally:
        lock.unlink()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", required=True)
    parser.add_argument("--state-dir", required=True)
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args(argv)
    os.umask(0o077)
    try:
        result = collect(args.registry, args.state_dir, args.output_dir)
    except (CaptureError, OSError, ValueError):
        print("FEISHU_CAPTURE_FAILED", file=sys.stderr)
        return 2
    print(json.dumps({"sources": len(result["sources"]), "capture_complete": sum(x["capture_complete"] for x in result["sources"]),
                      "auth_mode": result["auth_mode"], "production_ready": result["production_ready"]}))
    return 0 if all(x["capture_complete"] for x in result["sources"]) else 1


if __name__ == "__main__":
    sys.exit(main())
