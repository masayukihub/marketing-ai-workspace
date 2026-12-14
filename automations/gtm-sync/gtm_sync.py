#!/usr/bin/env python3
"""Turn private normalized observations into review reports, never formal truth."""
from __future__ import annotations

import argparse
import copy
from datetime import datetime, timedelta, timezone
import hashlib
import html
import json
import os
from pathlib import Path
import re
import sys
import tempfile

VERSION = 1
KINDS = {"feishu_chat", "feishu_docx", "feishu_sheet", "feishu_bitable", "mastergo"}
STATUSES = {"success", "partial", "failed", "not_configured"}
CLASSES = {"FACT", "DECISION", "HYPOTHESIS", "RECOMMENDATION", "UNVERIFIED",
           "CONFLICT", "OUTDATED", "RISK", "DATA_GAP"}
OPTIONAL_OBSERVATION = {"owner_role", "deadline", "priority", "impact", "next_action"}
REQUIRED_OBSERVATION = {"id", "classification", "summary", "evidence_location",
                        "source_id", "observed_at", "product_scope"}
SLUG = re.compile(r"^[a-z0-9][a-z0-9_-]{0,95}$")
ERROR_CODE = re.compile(r"^[A-Z][A-Z0-9_]{0,63}$")
PUBLIC_ERRORS = {"ACCESS_DENIED", "AUTH_REQUIRED", "TOKEN_EXPIRED", "NETWORK_ERROR", "RATE_LIMITED",
                 "PAGINATION_INCOMPLETE", "SOURCE_NOT_FOUND", "SOURCE_MISSING", "ADAPTER_NOT_CONFIGURED",
                 "SOURCE_READ_ERROR", "CONTENT_NOT_READ", "PARTIAL_RESPONSE", "SHEET_NOT_FOUND",
                 "SHEET_SCOPE_OUT_OF_BOUNDS", "SOURCE_CHANGED_DURING_READ", "EMPTY_SNAPSHOT_REVIEW_REQUIRED",
                 "TEXT_ONLY_CAPTURE", "PAGE_LIMIT", "RESPONSE_TOO_LARGE"}
TIME_SLACK = timedelta(minutes=5)


class InputError(ValueError):
    """Messages intentionally contain no submitted values or source text."""


def require(condition, message):
    if not condition:
        raise InputError(message)


def timestamp(value, label):
    require(isinstance(value, str) and "T" in value, label + " requires an ISO timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise InputError(label + " has an invalid timestamp") from None
    require(parsed.tzinfo is not None, label + " requires a timezone")
    return parsed.astimezone(timezone.utc)


def slug(value, label):
    require(isinstance(value, str) and bool(SLUG.fullmatch(value)), label + " must be a short slug")


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":")).encode()).hexdigest()


def opaque(value):
    return "ref-" + hashlib.sha256(value.encode()).hexdigest()[:20]


def validate(payload, repository):
    require(isinstance(payload, dict), "Input must be an object")
    require(payload.get("schema_version") == VERSION, "Unsupported input schema")
    slug(payload.get("run_id"), "run_id")
    project = payload.get("project_id")
    if project is not None:
        slug(project, "project_id")
        require((repository / "projects" / project / "project.yaml").is_file(),
                "project_id must already have a formal Manifest")
    else:
        slug(payload.get("candidate_scope_id"), "candidate_scope_id")
    run_at = timestamp(payload.get("run_at"), "run_at")
    expected = payload.get("expected_source_ids")
    require(isinstance(expected, list) and bool(expected), "expected_source_ids must not be empty")
    for item in expected:
        slug(item, "source_id")
    require(len(set(expected)) == len(expected), "expected_source_ids contains duplicates")
    require(isinstance(payload.get("sources"), list), "sources must be a list")
    source_ids = set()
    for source in payload["sources"]:
        require(isinstance(source, dict), "Source must be an object")
        sid = source.get("source_id")
        slug(sid, "source_id")
        require(sid in expected and sid not in source_ids, "Unexpected or duplicate source_id")
        source_ids.add(sid)
        require(source.get("kind") in KINDS, "Unsupported source kind")
        require(source.get("status") in STATUSES, "Unsupported source status")
        if source.get("registered_scope_id") is not None:
            slug(source["registered_scope_id"], "registered_scope_id")
        attempted = timestamp(source.get("attempted_at"), "attempted_at")
        require(attempted <= run_at + TIME_SLACK, "attempted_at is after run_at")
        require("source_as_of" in source, "source_as_of must be explicit, use null when unknown")
        if source["source_as_of"] is not None:
            require(timestamp(source["source_as_of"], "source_as_of") <= attempted + TIME_SLACK,
                    "source_as_of is after attempted_at")
        coverage = source.get("coverage")
        require(isinstance(coverage, dict), "coverage is required")
        require(type(coverage.get("complete")) is bool and type(coverage.get("truncated")) is bool,
                "coverage must explicitly state complete and truncated")
        require(isinstance(coverage.get("scope"), str) and bool(coverage["scope"].strip()),
                "coverage.scope is required")
        require(not (coverage["complete"] and coverage["truncated"]),
                "A truncated source cannot have complete coverage")
        if source["status"] == "success":
            require(coverage["complete"] and not coverage["truncated"],
                    "success requires complete, untruncated coverage")
        else:
            require(not coverage["complete"], "Non-successful sources cannot have complete coverage")
        if source.get("error_code") is not None:
            require(isinstance(source["error_code"], str) and bool(ERROR_CODE.fullmatch(source["error_code"])),
                    "error_code must be a fixed uppercase code, never an API error body")
        observations = source.get("observations")
        require(isinstance(observations, list), "observations must be a list")
        if source["status"] in {"failed", "not_configured"}:
            require(not observations, "Failed sources cannot introduce observations")
        ids = set()
        for item in observations:
            require(isinstance(item, dict), "Observation must be an object")
            require(REQUIRED_OBSERVATION <= item.keys(), "Observation is missing required fields")
            require(item.keys() <= REQUIRED_OBSERVATION | OPTIONAL_OBSERVATION,
                    "Unknown observation field; approval promotion is not supported")
            slug(item["id"], "observation id")
            require(item["id"] not in ids, "Duplicate observation id in source")
            ids.add(item["id"])
            require(item["source_id"] == sid, "Observation source_id mismatch")
            require(item["classification"] in CLASSES, "Unsupported classification")
            for field in ("summary", "evidence_location", "product_scope"):
                require(isinstance(item[field], str) and bool(item[field].strip()), field + " is required")
            require(timestamp(item["observed_at"], "observed_at") <= attempted + TIME_SLACK,
                    "observed_at is after attempted_at")
            for field in OPTIONAL_OBSERVATION:
                require(item.get(field) is None or isinstance(item[field], str), field + " must be text or null")
            if item.get("priority") is not None:
                require(item["priority"] in {"P0", "P1", "P2"}, "Unsupported priority")
        tombstones = source.get("tombstones", [])
        require(isinstance(tombstones, list), "tombstones must be a list")
        for item in tombstones:
            slug(item, "tombstone id")
        require(len(set(tombstones)) == len(tombstones) and not (set(tombstones) & ids),
                "Duplicate tombstone or observation/tombstone conflict")
        require(not tombstones or source["status"] == "success",
                "Retractions require successful complete evidence collection")


def semantic(item):
    return {key: value for key, value in item.items() if key != "observed_at"}


def process(payload, old_state, repository):
    """Pure transformation. Every normalized item remains an observed review proposal."""
    validate(payload, repository)
    fingerprint = digest(payload)
    old_state = old_state or {"schema_version": VERSION, "sources": {}, "runs": {}}
    require(old_state.get("schema_version") == VERSION, "Unsupported state schema")
    prior = old_state.get("runs", {}).get(payload["run_id"])
    if prior:
        require(prior["input_digest"] == fingerprint, "run_id was already used with different input")
        return copy.deepcopy(old_state), copy.deepcopy(prior["report"]), copy.deepcopy(prior["manifest"]), True
    scope = payload.get("project_id") or "candidate:" + payload["candidate_scope_id"]
    baseline = not bool(old_state.get("runs"))
    require(old_state.get("scope", scope) == scope, "State directory belongs to another scope")
    if old_state.get("last_run_at"):
        require(timestamp(payload["run_at"], "run_at") >= timestamp(old_state["last_run_at"], "last_run_at"),
                "Out-of-order run cannot replace newer state")
    state = copy.deepcopy(old_state)
    prior_expected = set(state.get("expected_source_ids", state.get("sources", {})))
    require(prior_expected <= set(payload["expected_source_ids"]),
            "Registered sources cannot be silently removed; use a separately reviewed scope and state directory")
    state["scope"] = scope
    state["expected_source_ids"] = list(payload["expected_source_ids"])
    state["last_run_at"] = payload["run_at"]
    supplied = {item["source_id"]: item for item in payload["sources"]}
    changes, source_reports = [], []
    for sid in payload["expected_source_ids"]:
        source = supplied.get(sid)
        previous = state["sources"].get(sid, {"observations": {}, "history": []})
        if source is None:
            source_reports.append({"source_id": sid, "kind": previous.get("kind"), "status": "missing",
                                   "coverage": {"complete": False, "truncated": False, "scope": "未提供本轮读取结果"},
                                   "last_attempt_at": previous.get("last_attempt_at"),
                                   "last_successful_sync": previous.get("last_successful_sync"),
                                   "source_as_of": None, "last_successful_source_as_of": previous.get("last_successful_source_as_of"),
                                   "error_code": "SOURCE_MISSING"})
            continue
        require(previous.get("kind", source["kind"]) == source["kind"], "Source kind changed for an existing id")
        if previous.get("registered_scope_id") is not None:
            require(source.get("registered_scope_id") == previous["registered_scope_id"],
                    "Registered scope identity changed or was omitted for an existing source")
        if previous.get("last_attempt_at"):
            require(timestamp(source["attempted_at"], "attempted_at") >= timestamp(previous["last_attempt_at"], "last_attempt_at"),
                    "Out-of-order source attempt cannot replace newer state")
        current = copy.deepcopy(previous)
        current.update({"kind": source["kind"], "last_attempt_at": source["attempted_at"],
                        "status": source["status"], "coverage": source["coverage"],
                        "registered_scope_id": source.get("registered_scope_id"),
                        "source_as_of": source["source_as_of"], "error_code": source.get("error_code")})
        if source["status"] == "success":
            current["last_successful_sync"] = source["attempted_at"]
            current["last_successful_source_as_of"] = source["source_as_of"]
        for item in source["observations"]:
            before = current["observations"].get(item["id"])
            if before:
                require(before["observation"]["product_scope"] == item["product_scope"],
                        "product_scope changed for an existing observation; new entities require new stable ids")
            content_changed = before is None or before.get("withdrawn", False) or semantic(before["observation"]) != semantic(item)
            if content_changed:
                event = {"change": "added" if before is None else "changed", "source_id": sid,
                         "id": item["id"], "before": before["observation"] if before else None,
                         "after": copy.deepcopy(item)}
                changes.append(event)
                current["history"].append({"run_id": payload["run_id"], **event})
            current["observations"][item["id"]] = {"observation": copy.deepcopy(item), "withdrawn": False,
                                                      "first_observed_at": before["first_observed_at"] if before else item["observed_at"],
                                                      "approval_status": "NOT_EVALUATED"}
        for item_id in source.get("tombstones", []):
            before = current["observations"].get(item_id)
            require(before is not None, "Tombstone refers to an unknown observation")
            if not before.get("withdrawn"):
                event = {"change": "withdrawn", "source_id": sid, "id": item_id,
                         "before": before["observation"], "after": None}
                changes.append(event)
                current["history"].append({"run_id": payload["run_id"], **event})
                before["withdrawn"] = True
        state["sources"][sid] = current
        source_reports.append({"source_id": sid, **{key: current.get(key) for key in
                               ("kind", "status", "coverage", "last_attempt_at", "last_successful_sync",
                                "source_as_of", "last_successful_source_as_of", "error_code")}})
    active = []
    for sid in payload["expected_source_ids"]:
        for record in state["sources"].get(sid, {}).get("observations", {}).values():
            if not record.get("withdrawn"):
                active.append({**copy.deepcopy(record["observation"]), "approval_status": "NOT_EVALUATED"})
    active.sort(key=lambda item: (item["source_id"], item["id"]))
    complete = all(item["status"] == "success" for item in source_reports)
    status = "COMPLETE" if complete else "PARTIAL"
    counts = {kind: sum(item["change"] == kind for item in changes) for kind in ("added", "changed", "withdrawn")}
    report = {"schema_version": VERSION, "run_id": payload["run_id"], "project_id": payload.get("project_id"),
              "candidate_scope_id": payload.get("candidate_scope_id"), "generated_at": payload["run_at"],
              "baseline": baseline, "run_type": "BASELINE" if baseline else "INCREMENTAL",
              "collection_status": status, "formal_state_updated": False,
              "approval_status": "NOT_EVALUATED", "counts": counts, "sources": source_reports,
              "changes": changes, "current_observations": active,
              "limitations": ["只表示已登记范围的采集覆盖；不证明内容正确、完整或获准发布。",
                              "observed_at 是读取时间；source_as_of 才是来源时间，未知不补写。",
                              "FACT/DECISION 是来源中的声明类别；全部观察仍需独立事实与业务审核。",
                              "没有执行 Product Knowledge、Decision、Manifest 或外部系统写回。"]}
    manifest = {"schema_version": VERSION, "run_ref": opaque(payload["run_id"]),
                "project_id": payload.get("project_id"),
                "run_type": "BASELINE" if baseline else "INCREMENTAL",
                "scope_type": "FORMAL_PROJECT" if payload.get("project_id") else "CANDIDATE_NOT_BOOTSTRAPPED",
                "generated_at": payload["run_at"], "collection_status": status,
                "formal_state_updated": False, "approval_status": "NOT_EVALUATED", "counts": counts,
                "current_observation_count": len(active), "sources": []}
    for item in source_reports:
        manifest["sources"].append({"evidence_ref": opaque(scope + ":" + item["source_id"]),
                                    "kind": item["kind"], "status": item["status"],
                                    "coverage_complete": item["coverage"]["complete"],
                                    "truncated": item["coverage"]["truncated"],
                                    "last_attempt_at": item["last_attempt_at"],
                                    "last_successful_sync": item["last_successful_sync"],
                                    "source_as_of": item["source_as_of"],
                                    "last_successful_source_as_of": item["last_successful_source_as_of"],
                                    "error_code": (item["error_code"] if item["error_code"] in PUBLIC_ERRORS
                                                   else "SOURCE_READ_ERROR" if item["error_code"] else None)})
    state["runs"][payload["run_id"]] = {"input_digest": fingerprint, "report": report, "manifest": manifest}
    return state, report, manifest, False


def markdown(report):
    if report.get("baseline") is True:
        run_note = "**首次基线：新增观察数不等于本周实际产品变化。** 本轮用于建立可比较的观察记录。"
    elif report.get("baseline") is False:
        run_note = "增量更新：变化数表示相较已保存观察的差异，不代表产品正式变更或获批。"
    else:
        run_note = "运行类型未记录（旧缓存）；不能把新增观察数解释为本周实际产品变化。"
    lines = ["# GTM 周度更新 · 内部审核稿", "", f"采集状态：**{report['collection_status']}**；正式状态：未修改；批准：未评估。",
             f"生成时间：{report['generated_at']}。本时间不代表来源最后更新时间。", "",
             run_note, "",
             "## 本轮变化", "", f"新增 {report['counts']['added']}；变更 {report['counts']['changed']}；撤回观察 {report['counts']['withdrawn']}。", "",
             "## 来源覆盖与新鲜度", ""]
    for source in report["sources"]:
        lines.extend([f"- {source['source_id']}：{source['status']}；完整覆盖={source['coverage']['complete']}；截断={source['coverage']['truncated']}",
                      f"  - 范围：{source['coverage']['scope']}",
                      f"  - 原来源时间：{source['source_as_of'] or '未知'}；本轮尝试：{source['last_attempt_at'] or '未尝试'}；最近完整成功：{source['last_successful_sync'] or '无'}"])
    lines.extend(["", "## 变化明细（只形成更新提案）", ""])
    for change in report["changes"]:
        before = change["before"]["summary"] if change["before"] else "无"
        after = change["after"]["summary"] if change["after"] else "来源观察已撤回，需检查下游引用"
        lines.extend([f"### {change['change']} · {change['source_id']} / {change['id']}", "", f"此前：{before}", "", f"本轮：{after}", ""])
    lines.extend(["## 当前观察与 Owner Action", ""])
    for item in report["current_observations"]:
        lines.extend([f"### {item.get('priority') or '优先级待定'} · {item['id']} · {item['classification']}", "",
                      item["summary"], "", f"- 产品范围：{item['product_scope']}",
                      f"- 证据：{item['source_id']} / {item['evidence_location']}",
                      f"- 读取时间：{item['observed_at']}；批准：未评估", f"- 影响：{item.get('impact') or '待分析'}",
                      f"- Owner：{item.get('owner_role') or '待分配'}；期限：{item.get('deadline') or '未确认'}",
                      f"- Next Action：{item.get('next_action') or '核实来源并形成 scoped review proposal'}", ""])
    lines.extend(["## 边界", "", *["- " + value for value in report["limitations"]], ""])
    return "\n".join(lines)


def offline_html(report):
    # Text-only and no remote resources: source text cannot introduce active HTML.
    return ('<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'">'
            '<title>GTM 内部更新审核</title><style>body{font:16px/1.65 system-ui,sans-serif;max-width:960px;'
            'margin:32px auto;padding:0 20px;color:#18212a}pre{white-space:pre-wrap;overflow-wrap:anywhere}</style>'
            '<body><pre>' + html.escape(markdown(report)) + '</pre></body></html>')


def atomic_write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor, temporary = tempfile.mkstemp(prefix=".gtm-sync-", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def json_text(value):
    return json.dumps(value, ensure_ascii=False, indent=2) + "\n"


def path_boundaries(repository, input_path, state_dir, report_dir, manifest_path):
    for path in (input_path, state_dir, report_dir):
        require(not path.resolve().is_relative_to(repository.resolve()),
                "Private input, state and report paths must stay outside the repository")
    safe_root = (repository / "automations/gtm-sync/runs").resolve()
    require(manifest_path.resolve().is_relative_to(safe_root) and manifest_path.suffix == ".json",
            "Safe manifest output must be a JSON file under automations/gtm-sync/runs")


def manifest_freshness(manifest_path, incoming):
    if manifest_path.exists():
        prior = json.loads(manifest_path.read_text(encoding="utf-8"))
        require(timestamp(incoming["generated_at"], "generated_at") >=
                timestamp(prior.get("generated_at"), "previous generated_at"),
                "Older run cannot overwrite a newer safe manifest; use a separate historical filename")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--state-dir", required=True, type=Path)
    parser.add_argument("--report-dir", required=True, type=Path)
    parser.add_argument("--manifest-output", required=True, type=Path)
    args = parser.parse_args(argv)
    repository = Path(__file__).resolve().parents[2]
    lock = None
    try:
        path_boundaries(repository, args.input, args.state_dir, args.report_dir, args.manifest_output)
        payload = json.loads(args.input.read_text(encoding="utf-8"))
        validate(payload, repository)
        args.state_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        lock = args.state_dir / ".run.lock"
        try:
            descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            lock = None
            raise InputError("Another run holds the state lock; verify its process before removing a stale lock") from None
        os.close(descriptor)
        state_path = args.state_dir / "state.json"
        state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else None
        state, report, manifest, replay = process(payload, state, repository)
        manifest_freshness(args.manifest_output, manifest)
        run_dir = args.report_dir / payload["run_id"]
        atomic_write(run_dir / "weekly-gtm-status.json", json_text(report))
        atomic_write(run_dir / "weekly-gtm-status.md", markdown(report))
        atomic_write(run_dir / "weekly-gtm-status.html", offline_html(report))
        atomic_write(args.manifest_output, json_text(manifest))
        if not replay:
            atomic_write(state_path, json_text(state))
        print(json.dumps({"status": report["collection_status"], "replay": replay,
                          "counts": report["counts"], "formal_state_updated": False}))
        return 0
    except (InputError, json.JSONDecodeError) as error:
        message = str(error) if isinstance(error, InputError) else "Invalid JSON input or state"
        print("GTM_SYNC_INPUT_ERROR: " + message, file=sys.stderr)
        return 2
    except OSError:
        print("GTM_SYNC_IO_ERROR: could not read or write the configured paths", file=sys.stderr)
        return 3
    finally:
        if lock is not None:
            lock.unlink(missing_ok=True)


if __name__ == "__main__":
    raise SystemExit(main())
