#!/usr/bin/env python3
"""Review-gated, one-way generic Skill ports. Never export upstream file bodies.

All operational mappings, snapshots, proposals and receipts stay in ignored
private/skills-kit-sync. This is NOT the Codex Global Skill mirror installer.
"""
from __future__ import annotations

import argparse
import copy
import difflib
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit


class Blocked(ValueError):
    pass


LOCK = "distribution/manifest.json"
ALLOWED_ROOTS = {"skills", "modules", "kit", "scripts", "templates", "docs", "tests"}
TEXT_SUFFIXES = {".md", ".py", ".json", ".yaml", ".yml", ".txt", ".csv", ".html", ".css"}
FORBIDDEN_PARTS = {".git", ".github", "private", "private-runtime", "raw-private", "secrets",
                   "memory", "projects", "products", "knowledge", "assets", "outputs", "local-logs"}
MAX_BYTES = 1_000_000


def require(ok, code):
    if not ok:
        raise Blocked(code)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()


def git(root, *args):
    result = subprocess.run(["git", "-C", str(root), *args], capture_output=True)
    require(result.returncode == 0, "GIT_COMMAND_FAILED")
    return result.stdout.decode().strip()


def relative(name):
    require(isinstance(name, str) and bool(name), "INVALID_PATH")
    p = PurePosixPath(name)
    require(not p.is_absolute() and ".." not in p.parts and "\\" not in name
            and p.as_posix() == name and not any(ord(c) < 32 for c in name), "UNSAFE_PATH")
    return p


def no_symlink(path):
    require(".." not in path.parts, "UNSAFE_PATH")
    require(not any(p.is_symlink() for p in [path, *path.parents]), "SYMLINK_BLOCKED")


def private_path(source, path):
    path = Path(path).absolute()
    no_symlink(path)
    require(path.is_relative_to(source / "private/skills-kit-sync"), "LOCAL_PRIVATE_PATH_REQUIRED")
    # Do not assume a directory named private is ignored in an arbitrary repo.
    result = subprocess.run(["git", "-C", str(source), "check-ignore", "-q", str(path)], capture_output=True)
    require(result.returncode == 0, "LOCAL_PATH_NOT_IGNORED")
    return path


def read_json(path):
    no_symlink(path)
    return json.loads(path.read_text(encoding="utf-8"))


def create_json(path, value):
    no_symlink(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(encoded(value))


def config_at(source, path):
    cfg = read_json(private_path(source, path))
    require(cfg.get("schema_version") == 1 and bool(cfg.get("components")), "INVALID_CONFIG")
    ids = set()
    for item in cfg["components"]:
        require(re.fullmatch(r"[a-z][a-z0-9-]*", item["id"]) and item["id"] not in ids, "INVALID_COMPONENT_ID")
        ids.add(item["id"])
        require(item.get("watch") and item.get("destinations"), "EMPTY_MAPPING")
        for p in item["watch"] + item["destinations"]:
            relative(p)
    return cfg


def commit(root, ref):
    require(not ref.startswith("-"), "INVALID_REF")
    return git(root, "rev-parse", "--verify", ref + "^{commit}")


def snapshot(source, ref, cfg):
    head = commit(source, ref)
    entries = {}
    # Git object IDs and modes only; discovery never copies raw source content.
    for line in git(source, "ls-tree", "-rz", head).split("\0"):
        if not line:
            continue
        meta, name = line.split("\t", 1)
        mode, kind, oid = meta.split()
        entries[name] = {"mode": mode, "kind": kind, "git_object_id": oid}
    components, missing_watches = {}, {}
    for item in cfg["components"]:
        selected = {}
        for prefix in item["watch"]:
            found = {p: v for p, v in entries.items() if p == prefix or p.startswith(prefix + "/")}
            if not found:
                missing_watches.setdefault(item["id"], []).append(prefix)
            selected.update(found)
        components[item["id"]] = selected
    return {"source_commit": head, "config_sha256": sha(encoded(cfg)), "components": components,
            "missing_watches": missing_watches}


def scan(source, ref, cfg, baseline):
    old = read_json(baseline)
    current = snapshot(source, ref, cfg)
    require(old["config_sha256"] == current["config_sha256"], "MAPPING_CHANGED_REVIEW_NEW_BASELINE")
    changes = []
    for cid, entries in current["components"].items():
        before = old["components"].get(cid, {})
        for name in sorted(set(entries) | set(before)):
            if before.get(name) != entries.get(name):
                changes.append({"component": cid, "path": name, "change":
                                "added" if name not in before else "removed" if name not in entries else "changed"})
    result = {"status": "REVIEW_REQUIRED" if changes or current["missing_watches"] else "NO_UPSTREAM_CHANGE",
              "baseline_commit": old["source_commit"], "snapshot": current, "changes": changes,
              "upstream_content_exported": False, "automatic_publication": False}
    result["report_sha256"] = sha(encoded(result))
    return result


def matches(name, prefixes):
    return any(name == p or name.startswith(p + "/") for p in prefixes)


def destination(name, cfg):
    p = relative(name)
    require(p.parts[0] in ALLOWED_ROOTS and p.suffix.lower() in TEXT_SUFFIXES, "DESTINATION_TYPE_BLOCKED")
    require(not any(part.lower() in FORBIDDEN_PARTS or part.startswith(".") for part in p.parts), "DESTINATION_SCOPE_BLOCKED")
    require(matches(name, [p for c in cfg["components"] for p in c["destinations"]]), "DESTINATION_NOT_ALLOWLISTED")


def inspect_text(name, data, cfg):
    require(len(data) <= MAX_BYTES and b"\0" not in data, "BINARY_OR_OVERSIZE_BLOCKED")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise Blocked("NON_UTF8_BLOCKED") from None
    text = name + "\n" + text
    policy = cfg.get("privacy", {})
    terms = policy.get("deny_terms", [])
    require(policy.get("reviewed") is True and isinstance(terms, list) and bool(terms)
            and all(isinstance(t, str) and t.strip() for t in terms), "PRIVATE_POLICY_REVIEW_REQUIRED")
    require(not any(term.casefold() in text.casefold() for term in policy["deny_terms"] if term), "PRIVATE_TERM_DETECTED")
    patterns = [r"/(?:Users|home)/[A-Za-z0-9_.-]+/", r"[A-Za-z]:\\Users\\", r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----",
                r"\b(?:gh[pousr]_|github_pat_|sk-)[A-Za-z0-9_\-]{16,}",
                r"(?i)(?:access_token|refresh_token|client_secret|api_key)\s*[:=]\s*[\"']?[A-Za-z0-9_\-]{12,}",
                r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b"]
    require(not any(re.search(p, text, re.I) for p in patterns), "SENSITIVE_PATTERN_DETECTED")
    for pattern in policy.get("deny_patterns", []):
        require(not re.search(pattern, text, re.I), "PRIVATE_PATTERN_DETECTED")
    allowed_hosts = set(policy.get("allowed_public_hosts", []))
    for url in re.findall(r"https?://[^\s<>\"')]+", text):
        parsed = urlsplit(url)
        host = parsed.hostname or ""
        require(host in allowed_hosts and not parsed.username and not parsed.password
                and not parsed.query and not parsed.fragment
                and not host.endswith(("feishu.cn", "larksuite.com")), "URL_REVIEW_REQUIRED")
    return data


def target_state(target):
    no_symlink(target)
    require(git(target, "status", "--porcelain", "--untracked-files=all") == "", "TARGET_NOT_CLEAN")
    head = commit(target, "HEAD")
    require(head == commit(target, "origin/main"), "TARGET_BASE_NOT_CURRENT_MAIN")
    tracked = set(git(target, "ls-files").splitlines())
    lock = read_json(target / LOCK)
    require(lock.get("export_mode") == "exact_file_allowlist" and lock.get("copy_git_history") is False,
            "EXACT_DISTRIBUTION_LOCK_REQUIRED")
    require(set(lock["files"]) | {LOCK} == tracked, "DISTRIBUTION_FILESET_MISMATCH")
    for name, digest in lock["files"].items():
        relative(name)
        path = target / name
        no_symlink(path)
        require(path.is_file() and sha(path.read_bytes()) == digest, "DISTRIBUTION_HASH_MISMATCH")
    return head, lock


def prepare(source, ref, cfg, target, candidates, report):
    require(source != target and not target.is_relative_to(source) and not source.is_relative_to(target),
            "SEPARATE_REPOSITORIES_REQUIRED")
    current = snapshot(source, ref, cfg)
    require(current["source_commit"] == commit(source, "origin/main"), "SOURCE_NOT_CURRENT_MAIN")
    require(report["snapshot"] == current, "STALE_DISCOVERY_REPORT")
    expected_report = dict(report)
    digest = expected_report.pop("report_sha256")
    require(sha(encoded(expected_report)) == digest, "DISCOVERY_REPORT_CHANGED")
    head, lock = target_state(target)
    files = {}
    for path in sorted(candidates.rglob("*")):
        no_symlink(path)
        if path.is_dir():
            continue
        name = path.relative_to(candidates).as_posix()
        destination(name, cfg)
        data = inspect_text(name, path.read_bytes(), cfg)
        output = target / name
        no_symlink(output)
        require(not output.exists() or name in lock["files"], "UNTRACKED_TARGET_COLLISION")
        before = output.read_bytes() if output.exists() else None
        if data != before:
            files[name] = {"before_sha256": sha(before) if before is not None else None,
                           "after_sha256": sha(data)}
    require(bool(files), "NO_CANDIDATE_CHANGES")
    # Rescan the complete proposed public distribution, not just newly added text.
    for name in lock["files"]:
        path = candidates / name if name in files else target / name
        inspect_text(name, path.read_bytes(), cfg)
    new_lock = copy.deepcopy(lock)
    new_lock["files"].update({name: item["after_sha256"] for name, item in files.items()})
    manifest_bytes = encoded(new_lock)
    files[LOCK] = {"before_sha256": sha((target / LOCK).read_bytes()), "after_sha256": sha(manifest_bytes)}
    plan = {"schema_version": 1, "status": "AWAITING_HUMAN_REVIEW", "source_snapshot": current,
            "target_commit": head, "report_sha256": digest, "files": files,
            "automatic_publication": False, "source_history_copied": False}
    plan["plan_sha256"] = sha(encoded(plan))
    patch = []
    for name in sorted(files):
        before = (target / name).read_text(encoding="utf-8") if (target / name).exists() else ""
        after = manifest_bytes.decode() if name == LOCK else (candidates / name).read_text(encoding="utf-8")
        patch.extend(difflib.unified_diff(before.splitlines(True), after.splitlines(True),
                                         fromfile="a/" + name if files[name]["before_sha256"] else "/dev/null",
                                         tofile="b/" + name))
    return plan, "".join(patch), manifest_bytes


def apply_plan(source, ref, cfg, target, candidates, report, saved_plan, approval):
    plan, _, lock_bytes = prepare(source, ref, cfg, target, candidates, report)
    require(plan == saved_plan, "PLAN_CHANGED_REVIEW_AGAIN")
    require(approval.get("decision") == "APPROVE" and bool(approval.get("reviewer", "").strip())
            and approval.get("privacy_reviewed") is True and approval.get("rights_reviewed") is True
            and approval.get("plan_sha256") == plan["plan_sha256"], "EXACT_HUMAN_APPROVAL_REQUIRED")
    branch = git(target, "branch", "--show-current")
    require(branch not in {"", "main", "master"}, "TARGET_REVIEW_BRANCH_REQUIRED")
    # Read/hash all payloads before mutation; do not run code from any candidate.
    payload = {name: lock_bytes if name == LOCK else (candidates / name).read_bytes() for name in plan["files"]}
    for name, data in payload.items():
        require(sha(data) == plan["files"][name]["after_sha256"], "CANDIDATE_CHANGED")
    backups = {name: (target / name).read_bytes() if (target / name).exists() else None for name in payload}
    written = []
    try:
        for name, data in payload.items():
            path = target / name
            no_symlink(path)
            require((sha(path.read_bytes()) if path.exists() else None) == plan["files"][name]["before_sha256"],
                    "TARGET_CHANGED_DURING_APPLY")
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("wb" if backups[name] is not None else "xb") as stream:
                written.append(name)
                stream.write(data)
    except Exception:
        for name in reversed(written):
            path = target / name
            if backups[name] is None:
                path.unlink(missing_ok=True)
            else:
                path.write_bytes(backups[name])
        raise
    return {"status": "APPLIED_TO_REVIEW_BRANCH", "files": sorted(payload), "commit_created": False,
            "pr_created": False, "published": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["baseline", "scan", "prepare", "apply", "acknowledge"])
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--ref", default="origin/main", help="Fetch main explicitly before running; no network access here")
    for name in ["baseline", "output", "report", "candidates", "plan", "approval", "target"]:
        parser.add_argument("--" + name, type=Path)
    parser.add_argument("--dry-run", action="store_true", help="apply: regenerate/compare proposal without target writes")
    args = parser.parse_args()
    source = args.source.absolute()
    no_symlink(source)
    cfg = config_at(source, args.config)

    def local(name):
        value = getattr(args, name)
        require(value is not None, "MISSING_ARGUMENT_" + name.upper())
        return private_path(source, value)

    if args.command == "baseline":
        result = snapshot(source, args.ref, cfg)
        require(all(result["components"].values()) and not result["missing_watches"], "SOURCE_WATCH_MISSING")
        result["note"] = "Observed only; this baseline does not certify a port or disclosure approval."
        create_json(local("output"), result)
    elif args.command == "scan":
        result = scan(source, args.ref, cfg, local("baseline"))
        create_json(local("output"), result)
    elif args.command == "acknowledge":
        report = read_json(local("report"))
        receipt = read_json(local("approval"))
        require(report["snapshot"] == snapshot(source, args.ref, cfg), "STALE_DISCOVERY_REPORT")
        check = dict(report)
        digest = check.pop("report_sha256")
        require(sha(encoded(check)) == digest, "DISCOVERY_REPORT_CHANGED")
        require(receipt.get("decision") in {"NO_PORT_NEEDED", "REVIEW_COMPLETED"}
                and bool(receipt.get("reviewer", "").strip()) and bool(receipt.get("reason", "").strip())
                and receipt.get("report_sha256") == digest, "DISCOVERY_REVIEW_RECEIPT_REQUIRED")
        result = dict(report["snapshot"], review_receipt=receipt,
                      note="Reviewed source cursor only; not a claim that the target release was updated or published.")
        create_json(local("output"), result)
    else:
        require(args.target is not None, "MISSING_ARGUMENT_TARGET")
        target = args.target.absolute()
        candidates, report = local("candidates"), read_json(local("report"))
        if args.command == "apply" and not args.dry_run:
            output = local("output")
            require(not output.exists(), "OUTPUT_EXISTS")
            result = apply_plan(source, args.ref, cfg, target, candidates, report,
                                read_json(local("plan")), read_json(local("approval")))
            create_json(output, result)
        else:
            plan, patch, _ = prepare(source, args.ref, cfg, target, candidates, report)
            if args.command == "apply":
                require(plan == read_json(local("plan")), "PLAN_CHANGED_REVIEW_AGAIN")
            output = local("output")
            require(not output.exists(), "OUTPUT_EXISTS")
            output.mkdir(parents=True)
            create_json(output / "plan.json", plan)
            create_json(output / "approval-template.json", {"plan_sha256": plan["plan_sha256"],
                        "decision": "", "reviewer": "", "privacy_reviewed": False, "rights_reviewed": False})
            (output / "preview.patch").write_text(patch, encoding="utf-8")
            result = {"status": "AWAITING_HUMAN_REVIEW", "changed_files": len(plan["files"]),
                      "target_unchanged": True, "plan_sha256": plan["plan_sha256"]}
    # Detailed mapping and source paths only go into local ignored files.
    print(json.dumps({k: result[k] for k in ["status", "changed_files", "target_unchanged", "plan_sha256"] if k in result}
                     or {"status": "LOCAL_SNAPSHOT_WRITTEN"}))


if __name__ == "__main__":
    try:
        main()
    except (Blocked, OSError, ValueError, KeyError, TypeError) as exc:
        # Do not echo file contents, private matches, token-bearing URLs or local paths.
        print(json.dumps({"status": "BLOCKED", "reason": str(exc) if isinstance(exc, Blocked) else type(exc).__name__}))
        sys.exit(2)
