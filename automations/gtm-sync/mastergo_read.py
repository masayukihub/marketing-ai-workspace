#!/usr/bin/env python3
"""Bounded read-only MasterGo capture. Private evidence, never approved GTM facts."""
import argparse
from datetime import datetime, timezone
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import ssl
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

BASE = "https://mastergo.com"
ENDPOINTS = {"catalog": "/mcp/page-layers", "dsl": "/mcp/dsl"}
LIMIT = 20 * 1024 * 1024
REPOSITORY = Path(__file__).resolve().parents[2]
SLUG = re.compile(r"[a-z0-9][a-z0-9_-]{0,95}\Z")
LAYER = re.compile(r"[A-Za-z0-9_:;-]{1,96}\Z")


def now():
    return datetime.now(timezone.utc).isoformat()


def credential():
    """Environment wins; macOS fallback reads an existing item, never creates one."""
    value = os.environ.get("MASTERGO_ACCESS_TOKEN", "").strip()
    if not value and sys.platform == "darwin":
        try:
            result = subprocess.run(
                ["/usr/bin/security", "find-generic-password", "-s",
                 "marketing-ai-workspace.mastergo", "-a", "gtm-sync", "-w"],
                stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=5)
            if result.returncode == 0:
                value = result.stdout.strip()
        except (OSError, subprocess.SubprocessError):
            pass
    return value if value and not re.search(r"[\x00-\x20\x7f]", value) else None


def checked_url(url):
    parts = urllib.parse.urlsplit(url)
    if (parts.scheme != "https" or parts.netloc != "mastergo.com" or
            parts.path not in ENDPOINTS.values() or parts.fragment):
        raise ValueError("MASTERGO_URL_NOT_ALLOWED")
    return url


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # No credential-bearing request follows even a same-host redirect.
        raise urllib.error.HTTPError(req.full_url, code, "REDIRECT_BLOCKED", {}, None)


def client():
    context = ssl.create_default_context()
    return urllib.request.build_opener(NoRedirect(), urllib.request.HTTPSHandler(context=context))


def fetch(opener, token, kind, file_id, layer_id):
    query = urllib.parse.urlencode({"fileId": file_id, "layerId": layer_id})
    url = checked_url(BASE + ENDPOINTS[kind] + "?" + query)
    req = urllib.request.Request(url, method="GET", headers={
        "X-MG-UserAccessToken": token, "Accept": "application/json",
        "Content-Type": "application/json"})
    try:
        with opener.open(req, timeout=120 if kind == "catalog" else 30) as response:
            checked_url(response.geturl())
            raw = response.read(LIMIT + 1)
        too_large = len(raw) > LIMIT
        # Never persist an echoed credential, including in an HTTP-200 error object.
        raw = raw.replace(token.encode(), b"[REDACTED_ACCESS_TOKEN]")
        if too_large:
            return raw[:LIMIT], None, "PARTIAL_RESPONSE", True
        data = json.loads(raw)
        if not isinstance(data, dict):
            return raw, None, "SOURCE_READ_ERROR", False
        if kind == "catalog":
            valid = (data.get("fileId") == file_id and data.get("pageLayerId") == layer_id
                     and isinstance(data.get("layers"), list)
                     and type(data.get("totalLayers")) is int)
            incomplete = (data.get("partial") is True or
                          (valid and data["totalLayers"] != len(data["layers"])))
        else:
            # Official DslResponse is open-ended; unknown envelopes are retained privately.
            valid = (isinstance(data.get("nodes"), list) and
                     any(isinstance(n, dict) and n.get("id") == layer_id for n in data["nodes"]))
            incomplete = any(data.get(k) is True for k in ("partial", "truncated", "hasMore"))
        return raw, data if valid else None, ("PARTIAL_RESPONSE" if incomplete else None) if valid else "SOURCE_READ_ERROR", incomplete
    except urllib.error.HTTPError as error:
        code = {401: "AUTH_REQUIRED", 403: "ACCESS_DENIED",
                413: "PARTIAL_RESPONSE", 429: "RATE_LIMITED"}.get(error.code, "SOURCE_READ_ERROR")
        return None, None, code, error.code == 413
    except (urllib.error.URLError, OSError, TimeoutError, http.client.HTTPException):
        return None, None, "NETWORK_ERROR", False
    except (ValueError, UnicodeError):
        return None, None, "SOURCE_READ_ERROR", False


def validate_registry(value):
    if not isinstance(value, dict) or set(value) != {"schema_version", "sources"} or value["schema_version"] != 1:
        raise ValueError("INVALID_REGISTRY")
    items = value["sources"]
    if not isinstance(items, list) or not 1 <= len(items) <= 20:
        raise ValueError("INVALID_REGISTRY")
    seen = set()
    for item in items:
        if not isinstance(item, dict) or set(item) != {"source_id", "registered_scope_id", "file_id", "page_id", "node_ids"}:
            raise ValueError("INVALID_REGISTRY")
        if any(not isinstance(item[k], str) or not SLUG.fullmatch(item[k]) for k in ("source_id", "registered_scope_id")):
            raise ValueError("INVALID_REGISTRY")
        if item["source_id"] in seen or not re.fullmatch(r"\d{1,30}", str(item["file_id"])):
            raise ValueError("INVALID_REGISTRY")
        if not isinstance(item["file_id"], str) or not isinstance(item["page_id"], str) or not LAYER.fullmatch(item["page_id"]):
            raise ValueError("INVALID_REGISTRY")
        nodes = item["node_ids"]
        if (not isinstance(nodes, list) or len(nodes) > 100 or
                any(not isinstance(n, str) or not LAYER.fullmatch(n) for n in nodes) or len(nodes) != len(set(nodes))):
            raise ValueError("INVALID_REGISTRY")
        seen.add(item["source_id"])


def private_path(path):
    resolved = Path(path).resolve()
    if resolved.is_relative_to(REPOSITORY.resolve()):
        raise ValueError("PRIVATE_PATH_REQUIRED")
    return resolved


def save(path, raw):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(raw)


def collect(registry_path, output_dir):
    registry_path, output_dir = private_path(registry_path), private_path(output_dir)
    if registry_path.stat().st_mode & 0o077:
        raise ValueError("REGISTRY_MUST_BE_PRIVATE")
    value = json.loads(registry_path.read_text(encoding="utf-8"))
    validate_registry(value)
    # Fresh directory prevents overwriting prior evidence or following file symlinks.
    output_dir.mkdir(mode=0o700, parents=True, exist_ok=False)
    os.chmod(output_dir, 0o700)
    token = credential()
    opener = client() if token else None
    result = {"schema_version": 1, "captured_at": now(), "sources": [], "artifacts": [],
              "complete_text_verified": False, "rendered_images_read": False}
    for entry in value["sources"]:
        source = {"source_id": entry["source_id"], "registered_scope_id": entry["registered_scope_id"],
                  "kind": "mastergo", "attempted_at": now(), "source_as_of": None,
                  "status": "not_configured", "error_code": "ADAPTER_NOT_CONFIGURED",
                  "coverage": {"complete": False, "truncated": False,
                               "scope": "Registered page catalog and explicit node DSL only; no automatic node expansion, rendered images, complete copy audit, comments, approval or version history."},
                  "observations": []}
        jobs = [("catalog", entry["page_id"])] + [("dsl", node) for node in entry["node_ids"]]
        fetched = 0
        errors = []
        if token:
            for index, (kind, layer) in enumerate(jobs):
                raw, data, error, truncated = fetch(opener, token, kind, entry["file_id"], layer)
                artifact = {"source_id": entry["source_id"], "kind": kind, "file_id": entry["file_id"],
                            "layer_id": layer, "captured_at": now(), "error_code": error,
                            "truncated": truncated, "source_as_of": None,
                            "capture_success": data is not None and error is None}
                if raw is not None:
                    name = f"{entry['source_id']}-{index:03d}.json" if not truncated else f"{entry['source_id']}-{index:03d}.partial"
                    save(output_dir / name, raw)
                    artifact.update(file=name, bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())
                    fetched += int(data is not None)
                result["artifacts"].append(artifact)
                source["coverage"]["truncated"] |= truncated
                if error:
                    errors.append(error)
            # DSL shape is permissive and images are not fetched: do not claim full GTM coverage.
            source.update(status="partial" if fetched else "failed",
                          error_code=errors[0] if errors else "PARTIAL_RESPONSE")
        source["attempted_at"] = now()
        result["sources"].append(source)
    result["collection_status"] = "PARTIAL" if token else "NOT_CONFIGURED"
    save(output_dir / "collection.json", (json.dumps(result, ensure_ascii=False, indent=2) + "\n").encode())
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", required=True)
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args(argv)
    os.umask(0o077)
    try:
        result = collect(args.registry, args.output_dir)
    except (ValueError, OSError):
        print("MASTERGO_CAPTURE_FAILED", file=sys.stderr)
        return 2
    print(json.dumps({"collection_status": result["collection_status"], "sources": len(result["sources"])}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
