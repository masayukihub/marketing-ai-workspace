#!/usr/bin/env python3
"""GitHub-hosted orchestration. Never print source data or credential values."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
import zipfile

HERE = Path(__file__).resolve().parent
REPOSITORY = HERE.parents[2]
WORKFLOW = "gtm-cloud-weekly.yml"
ARTIFACT = "gtm-cloud-checkpoint"
SCOPE = "feishu-cloud-v1"
REQUIRED = ("FEISHU_APP_ID", "FEISHU_APP_SECRET", "GTM_SOURCE_REGISTRY", "GTM_STATE_KEY")


class CloudError(ValueError):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def request_json(url, token=None, data=None, method=None):
    headers = {"Accept": "application/json", "User-Agent": "gtm-cloud-sync/1"}
    if token:
        headers["Authorization"] = "Bearer " + token
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=json.dumps(data).encode() if data is not None else None,
                                 headers=headers, method=method)
    try:
        with urllib.request.build_opener(NoRedirect).open(req, timeout=45) as response:
            raw = response.read(20 * 1024 * 1024 + 1)
        if len(raw) > 20 * 1024 * 1024:
            raise CloudError("RESPONSE_TOO_LARGE")
        return json.loads(raw)
    except (urllib.error.URLError, json.JSONDecodeError, TimeoutError):
        raise CloudError("REMOTE_REQUEST_FAILED") from None


def github(path, data=None, method=None):
    if not path.startswith("/") or ".." in path:
        raise CloudError("INVALID_API_PATH")
    return request_json("https://api.github.com" + path, os.environ["GH_TOKEN"], data, method)


def identity():
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
        raise CloudError("INVALID_REPOSITORY")
    return {"repository": repo, "workflow": WORKFLOW, "scope": SCOPE}


def tenant_token():
    # A new app token per run. No desktop UAT, refresh token or identity fallback.
    payload = request_json("https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal",
                           data={"app_id": os.environ["FEISHU_APP_ID"],
                                 "app_secret": os.environ["FEISHU_APP_SECRET"]})
    token = payload.get("tenant_access_token")
    if (type(payload.get("code")) is not int or payload["code"] != 0 or not isinstance(token, str)
            or not token or re.search(r"[\x00-\x20\x7f]", token)):
        raise CloudError("FEISHU_AUTH_FAILED")
    return token


def preflight():
    from state_store import decode_key
    present = {key: bool(os.environ.get(key)) for key in REQUIRED}
    result = {"schema_version": 1, "execution": "GITHUB_HOSTED",
              "configuration_present": present, "ready_for_live_read": False,
              "live_read_performed": False, "mastergo": "DEFERRED_NONBLOCKING"}
    if all(present.values()):
        try:
            registry = json.loads(os.environ["GTM_SOURCE_REGISTRY"])
            from feishu_collect import validate
            validate(registry)
            if registry.get("auth_mode") != "tenant":
                raise CloudError("DURABLE_TENANT_AUTH_REQUIRED")
            if any(s["kind"] == "feishu_chat" for s in registry["sources"]):
                raise CloudError("GROUP_SOURCES_REQUIRE_SEPARATE_SCOPE")
            decode_key(os.environ["GTM_STATE_KEY"])
            result["ready_for_live_read"] = True
        except CloudError as error:
            result["configuration_error"] = str(error)
        except Exception:
            result["configuration_error"] = "INVALID_CLOUD_CONFIGURATION"
    result["status"] = "CONFIGURED_NOT_VERIFIED" if result["ready_for_live_read"] else "NOT_CONFIGURED"
    print(json.dumps(result))
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as out:
            out.write("## GTM cloud configuration\n\n")
            out.write("Status: **" + result["status"] + "**. This check performs no Feishu reads.\n\n")
            out.write("MasterGo is deferred and does not block Feishu.\n\n")
            for name, value in present.items():
                out.write(f"- {name}: {'configured' if value else 'missing'}\n")
    return result


def latest_checkpoint(workspace, bootstrap):
    """Only a persisted checkpoint from a trusted default-branch run is used.

    Missing/expired state never silently falls back to an older artifact.
    Explicit bootstrap is permitted only when no previous checkpoint exists.
    """
    repo = identity()["repository"]
    current = int(os.environ["GITHUB_RUN_ID"])
    metadata = github(f"/repos/{repo}")
    if metadata.get("private") is not True:
        raise CloudError("PRIVATE_REPOSITORY_REQUIRED")
    branch = metadata["default_branch"]
    if os.environ.get("GITHUB_REF") != "refs/heads/" + branch:
        raise CloudError("DEFAULT_BRANCH_REQUIRED")
    candidates = []
    # Bounded inventory: refuse ambiguity rather than guessing beyond the limit.
    for page in range(1, 11):
        response = github(f"/repos/{repo}/actions/workflows/{WORKFLOW}/runs?per_page=100&page={page}")
        rows = response.get("workflow_runs", [])
        candidates.extend(x for x in rows if x["id"] != current and x.get("head_branch") == branch
                          and x.get("event") in {"schedule", "workflow_dispatch"}
                          and x.get("head_repository", {}).get("full_name") == repo
                          and x.get("status") == "completed")
        if len(rows) < 100:
            break
    else:
        raise CloudError("RUN_HISTORY_LIMIT")
    if not candidates:
        if bootstrap:
            return None, None
        raise CloudError("CHECKPOINT_REQUIRED_USE_EXPLICIT_BOOTSTRAP")
    prior = None
    for run in sorted(candidates, key=lambda x: (x["run_number"], x.get("run_attempt", 1)), reverse=True):
        persisted = False
        for page in range(1, 11):
            jobs = github(f"/repos/{repo}/actions/runs/{run['id']}/jobs?filter=all&per_page=100&page={page}")
            persisted = persisted or any(
                step.get("name") == "Persist authenticated encrypted state before writing GitHub proposals"
                and step.get("conclusion") == "success"
                for job in jobs.get("jobs", []) for step in job.get("steps", []))
            if persisted or len(jobs.get("jobs", [])) < 100:
                break
        else:
            raise CloudError("JOB_HISTORY_LIMIT")
        if persisted:
            prior = run
            break
        # This run never committed state. A failed preflight/collection cannot
        # invalidate the preceding persisted checkpoint or advance its cursor.
    if prior is None:
        if bootstrap:
            return None, None
        raise CloudError("CHECKPOINT_REQUIRED_USE_EXPLICIT_BOOTSTRAP")
    artifacts = github(f"/repos/{repo}/actions/runs/{prior['id']}/artifacts?per_page=100")
    matches = [a for a in artifacts.get("artifacts", []) if a["name"] == ARTIFACT and not a["expired"]]
    if len(matches) != 1:
        # After a pre-check failure an operator must restore a reviewed checkpoint;
        # bootstrap cannot erase earlier history.
        raise CloudError("LATEST_CHECKPOINT_MISSING")
    if bootstrap:
        raise CloudError("BOOTSTRAP_REFUSED_EXISTING_HISTORY")
    artifact = matches[0]
    # GitHub returns a short-lived download URL. Never forward Authorization to it.
    url = f"https://api.github.com/repos/{repo}/actions/artifacts/{artifact['id']}/zip"
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + os.environ["GH_TOKEN"],
                                              "User-Agent": "gtm-cloud-sync/1"})
    try:
        urllib.request.build_opener(NoRedirect).open(req, timeout=45)
    except urllib.error.HTTPError as error:
        if error.code != 302:
            raise CloudError("CHECKPOINT_DOWNLOAD_FAILED") from None
        from urllib.parse import urlsplit
        location = error.headers.get("Location", "")
        parsed = urlsplit(location)
        if parsed.scheme != "https" or parsed.username or parsed.password or not parsed.hostname:
            raise CloudError("INVALID_ARTIFACT_LOCATION")
        allowed = (".blob.core.windows.net", ".actions.githubusercontent.com")
        if not any(parsed.hostname.endswith(suffix) for suffix in allowed):
            raise CloudError("INVALID_ARTIFACT_HOST")
        try:
            with urllib.request.build_opener(NoRedirect).open(location, timeout=60) as response:
                raw = response.read(100 * 1024 * 1024 + 1)
        except urllib.error.URLError:
            raise CloudError("CHECKPOINT_DOWNLOAD_FAILED") from None
    else:
        raise CloudError("INVALID_ARTIFACT_RESPONSE")
    if len(raw) > 100 * 1024 * 1024:
        raise CloudError("CHECKPOINT_TOO_LARGE")
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        entries = archive.infolist()
        if len(entries) != 1 or entries[0].filename != "checkpoint.enc" or entries[0].file_size > 100 * 1024 * 1024:
            raise CloudError("INVALID_CHECKPOINT_ARCHIVE")
        target = workspace / "previous.enc"
        target.write_bytes(archive.read(entries[0]))
        target.chmod(0o600)
    return target, prior["run_number"]


def load_runtime():
    spec = importlib.util.spec_from_file_location("gtm_sync", HERE.parent / "gtm_sync.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def collect(workspace, bootstrap=False):
    from state_store import decode_key, restore_checkpoint, seal_bundle
    if not preflight()["ready_for_live_read"]:
        raise CloudError("CLOUD_CONFIGURATION_REQUIRED")
    if os.environ.get("GITHUB_RUN_ATTEMPT", "1") != "1":
        raise CloudError("START_NEW_WORKFLOW_DISPATCH_INSTEAD_OF_RERUN")
    key = decode_key(os.environ["GTM_STATE_KEY"])
    context = identity()
    if workspace.resolve().is_relative_to(REPOSITORY):
        raise CloudError("PRIVATE_WORKSPACE_REQUIRED")
    workspace.mkdir(mode=0o700, parents=True, exist_ok=False)
    previous, expected_sequence = latest_checkpoint(workspace, bootstrap)
    snapshot = workspace / "snapshot"
    metadata = restore_checkpoint(previous, snapshot, key, context=context, bootstrap=bootstrap,
                                  minimum_sequence=expected_sequence or 1)
    if metadata and metadata["sequence"] != expected_sequence:
        raise CloudError("CHECKPOINT_LINEAGE_MISMATCH")
    snapshot.mkdir(mode=0o700, exist_ok=True)
    runtime = load_runtime()
    identity_path = snapshot / "state/cloud-identity.json"
    identity_hash = hashlib.sha256(os.environ["FEISHU_APP_ID"].encode()).hexdigest()
    if identity_path.exists() and json.loads(identity_path.read_text()).get("app_identity_hash") != identity_hash:
        raise CloudError("CLOUD_IDENTITY_CHANGED")
    runtime.atomic_write(identity_path, runtime.json_text({"app_identity_hash": identity_hash, "auth_mode": "tenant"}))
    sequence = int(os.environ["GITHUB_RUN_NUMBER"])
    if metadata and sequence <= metadata["sequence"]:
        raise CloudError("CHECKPOINT_SEQUENCE_NOT_ADVANCING")
    # Retain durable state/history, but only this run's evidence and report copies.
    for name in ("raw", "reports"):
        if (snapshot / name).exists():
            shutil.rmtree(snapshot / name)
    registry = workspace / "registry.json"
    registry.write_text(os.environ["GTM_SOURCE_REGISTRY"])
    registry.chmod(0o600)
    token = tenant_token()
    env = {k: v for k, v in os.environ.items() if k not in REQUIRED and not k.startswith("FEISHU_")
           and k not in {"GH_TOKEN", "GITHUB_TOKEN"}}
    env["FEISHU_ACCESS_TOKEN"] = token
    collector = subprocess.run([sys.executable, str(HERE / "feishu_collect.py"), "--registry", str(registry),
                                "--state-dir", str(snapshot / "state/collector"),
                                "--output-dir", str(snapshot / "raw")], env=env, capture_output=True)
    if collector.returncode not in {0, 1} or not (snapshot / "raw/collection.json").is_file():
        raise CloudError("COLLECTOR_FAILED")
    collection = json.loads((snapshot / "raw/collection.json").read_text())
    if collection.get("schema_version") != 1 or not collection.get("sources"):
        raise CloudError("INVALID_COLLECTION_OUTPUT")
    registered = json.loads(registry.read_text())["sources"]
    expected = {}
    for source in registered:
        scope = source.get("project_id") or source["candidate_scope_id"]
        expected.setdefault(scope, set()).add(source["source_id"])
    health_ids = [s.get("source_id") for s in collection["sources"]]
    if len(set(health_ids)) != len(health_ids) or set(health_ids) != {s["source_id"] for s in registered}:
        raise CloudError("COLLECTION_SCOPE_MISMATCH")
    # A text-only Docx can succeed within its read scope while overall coverage is partial.
    # Never start a baseline with failed sources or seal a later all-failed attempt.
    usable = [s for s in collection["sources"] if s.get("capture_complete") is True]
    if not usable:
        raise CloudError("NO_READABLE_SOURCES")
    if (bootstrap or any(s.get("previous_checkpoint") is None and s.get("capture_complete") is not True
                         for s in collection["sources"])) and len(usable) != len(registered):
        raise CloudError("INCOMPLETE_INITIAL_CAPTURE")
    results = []
    safe_dir = workspace / "safe"
    safe_dir.mkdir(mode=0o700)
    seen_scopes = set()
    for normalized in sorted((snapshot / "raw/normalized").glob("*.json")):
        payload = json.loads(normalized.read_text())
        scope = payload.get("project_id") or payload["candidate_scope_id"]
        if not re.fullmatch(r"[a-z0-9_-]{1,96}", scope):
            raise CloudError("INVALID_SCOPE")
        if (scope in seen_scopes or scope not in expected or set(payload.get("expected_source_ids", [])) != expected[scope]
                or {s.get("source_id") for s in payload.get("sources", [])} != expected[scope]):
            raise CloudError("NORMALIZED_SCOPE_MISMATCH")
        seen_scopes.add(scope)
        state_path = snapshot / "state/scopes" / scope / "state.json"
        old = json.loads(state_path.read_text()) if state_path.exists() else None
        state, report, manifest, _ = runtime.process(payload, old, REPOSITORY)
        runtime.atomic_write(state_path, runtime.json_text(state))
        report_dir = snapshot / "reports" / scope
        runtime.atomic_write(report_dir / "weekly-gtm-status.md", runtime.markdown(report))
        runtime.atomic_write(report_dir / "weekly-gtm-status.html", runtime.offline_html(report))
        runtime.atomic_write(report_dir / "weekly-gtm-status.json", runtime.json_text(report))
        safe_scope = payload.get("project_id") or runtime.opaque(scope)
        runtime.atomic_write(safe_dir / ("cloud-" + safe_scope + ".json"), runtime.json_text(manifest))
        results.append(manifest)
    if seen_scopes != set(expected):
        raise CloudError("NORMALIZED_SCOPE_MISMATCH")
    created_at = datetime.now(timezone.utc).isoformat()
    files = {}
    for path in snapshot.rglob("*"):
        if path.is_symlink():
            raise CloudError("CHECKPOINT_SYMLINK_FORBIDDEN")
        if path.is_file():
            relative = path.relative_to(snapshot).as_posix()
            if relative.split("/")[0] not in {"state", "raw", "reports"}:
                raise CloudError("CHECKPOINT_PATH_FORBIDDEN")
            files[relative] = path.read_bytes()
    checkpoint = seal_bundle(files, key, context=context, sequence=sequence, created_at=created_at)
    (workspace / "checkpoint.enc").write_bytes(checkpoint)
    (workspace / "checkpoint.enc").chmod(0o600)
    status = "COMPLETE" if all(x["collection_status"] == "COMPLETE" for x in results) else "PARTIAL"
    summary = {"status": status, "scopes": len(results), "formal_state_updated": False,
               "approval_status": "NOT_EVALUATED", "mastergo": "DEFERRED_NONBLOCKING"}
    (workspace / "outcome.json").write_text(json.dumps(summary))
    print(json.dumps(summary))
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as out:
            out.write(f"\nCollection: **{status}** across {len(results)} scopes. Product facts remain unapproved.\n")
            out.write("Coverage excludes chat and non-text content. Full reports are encrypted.\n")


def publish(workspace):
    """Commit only generated manifests; open/update an unmerged draft PR."""
    repo = identity()["repository"]
    default = github(f"/repos/{repo}")["default_branch"]
    run_id = os.environ["GITHUB_RUN_ID"]
    if not run_id.isdecimal():
        raise CloudError("INVALID_RUN_ID")
    branch = "feature/gtm-cloud-" + run_id
    base = github(f"/repos/{repo}/git/ref/heads/{default}")["object"]["sha"]
    refs = github(f"/repos/{repo}/git/matching-refs/heads/{branch}")
    exact = [r for r in refs if r["ref"] == "refs/heads/" + branch]
    parent = exact[0]["object"]["sha"] if exact else base
    tree = github(f"/repos/{repo}/git/commits/{parent}")["tree"]["sha"]
    changes = []
    for path in sorted((workspace / "safe").glob("cloud-*.json")):
        # The directory is created only by collect(), never copied from source responses.
        changes.append({"path": "automations/gtm-sync/runs/" + path.name, "mode": "100644",
                        "type": "blob", "content": path.read_text()})
    if not changes:
        raise CloudError("NO_SAFE_MANIFESTS")
    newtree = github(f"/repos/{repo}/git/trees", {"base_tree": tree, "tree": changes})["sha"]
    commit = github(f"/repos/{repo}/git/commits", {"message": "chore(gtm): refresh cloud collection health",
                                                "tree": newtree, "parents": [parent]})["sha"]
    if exact:
        github(f"/repos/{repo}/git/refs/heads/{branch}", {"sha": commit, "force": False}, "PATCH")
    else:
        github(f"/repos/{repo}/git/refs", {"ref": "refs/heads/" + branch, "sha": commit})
    owner = repo.split("/")[0]
    prs = github(f"/repos/{repo}/pulls?state=open&head={owner}:{branch}")
    body = ("更新已登记飞书来源的采集覆盖、读取时间与差异数量。完整证据及报告仅保存在加密 checkpoint。\n\n"
            "所有观察仍为 UNVERIFIED / NOT_EVALUATED；未改写产品事实、Claim、价格、日期或正式项目状态。"
            "PARTIAL 必须连同来源缺口阅读，不能解释为全部资料最新。MasterGo 延后接入，不计入本轮飞书范围。\n\n"
            f"运行与加密报告：https://github.com/{repo}/actions/runs/{run_id}")
    if prs:
        pr = github(f"/repos/{repo}/pulls/{prs[0]['number']}", {"body": body}, "PATCH")
    else:
        pr = github(f"/repos/{repo}/pulls", {"title": "chore(gtm): 飞书云端周更采集状态",
                    "head": branch, "base": default, "draft": True, "body": body})
    print(json.dumps({"draft_pr": pr["html_url"], "merged": False}))


def main(argv=None):
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("preflight", "collect", "publish"))
    parser.add_argument("--workspace", type=Path)
    parser.add_argument("--bootstrap", action="store_true")
    parser.add_argument("--require-ready", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.mode == "preflight":
            ready = preflight()["ready_for_live_read"]
            return 0 if ready or not args.require_ready else 2
        if not args.workspace:
            raise CloudError("PRIVATE_WORKSPACE_REQUIRED")
        if args.mode == "collect":
            collect(args.workspace, args.bootstrap)
        else:
            publish(args.workspace)
        return 0
    except Exception as error:
        # API bodies, URLs, private IDs and credentials must never enter logs.
        code = str(error) if isinstance(error, CloudError) else "CLOUD_RUNTIME_ERROR"
        print(json.dumps({"status": "BLOCKED", "error_code": code, "formal_state_updated": False}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
