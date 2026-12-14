#!/usr/bin/env python3
"""Verify repository Skill Lock and optional Codex global installation mirrors."""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path
from typing import Any

from runtime_contract import (
    RuntimeContractError,
    compare_hashes,
    directory_file_hashes,
    is_safe_runtime_file,
    load_skill_lock,
    repository_file_hashes,
    resolve_codex_home,
    sha256_file,
    tree_hash,
)


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_LOCK = ROOT / "runtime/skill-lock.json"
VALID_STATUSES = {
    "RUNTIME_IN_SYNC",
    "RUNTIME_DRIFT",
    "MIRROR_MISSING",
    "REPOSITORY_RUNTIME_MISSING",
}


def verify_runtime(
    workspace: Path,
    lock_path: Path,
    codex_home: Path,
    repository_only: bool = False,
    selected_skills: set[str] | None = None,
) -> dict[str, Any]:
    workspace = workspace.resolve()
    lock = load_skill_lock(lock_path)
    rows: list[dict[str, Any]] = []
    for skill in lock["skills"]:
        name = skill["name"]
        if selected_skills and name not in selected_skills:
            continue
        repository_hashes: dict[str, str] = {}
        mismatches: list[dict[str, str]] = []
        try:
            repository_hashes = repository_file_hashes(workspace, skill["repository_path"])
        except RuntimeContractError as exc:
            rows.append({
                "name": name,
                "role": skill["role"],
                "status": "REPOSITORY_RUNTIME_MISSING",
                "repository_path": skill["repository_path"],
                "repository_tree_hash_expected": skill["repository_tree_hash"],
                "repository_tree_hash_actual": None,
                "global_skill_path": f"$CODEX_HOME/skills/{name}",
                "global_tree_hash": None,
                "mismatches": [{"reason": str(exc)}],
            })
            continue

        repository_tree = tree_hash(repository_hashes)
        for required in skill["required_runtime_files"]:
            if required not in repository_hashes:
                mismatches.append({"path": required, "reason": "required_runtime_file_missing"})
        if repository_tree != skill["repository_tree_hash"]:
            mismatches.append({
                "reason": "repository_tree_hash_mismatch",
                "expected": skill["repository_tree_hash"],
                "actual": repository_tree,
            })

        global_tree: str | None = None
        if repository_only or not skill.get("mirror_required", False):
            status = "RUNTIME_DRIFT" if mismatches else "RUNTIME_IN_SYNC"
        else:
            global_root = codex_home / "skills" / name
            global_hashes = directory_file_hashes(global_root)
            if not global_hashes:
                status = "RUNTIME_DRIFT" if mismatches else "MIRROR_MISSING"
            else:
                global_tree = tree_hash(global_hashes)
                mismatches.extend(compare_hashes(repository_hashes, global_hashes))
                status = "RUNTIME_DRIFT" if mismatches else "RUNTIME_IN_SYNC"

        rows.append({
            "name": name,
            "role": skill["role"],
            "status": status,
            "repository_path": skill["repository_path"],
            "repository_tree_hash_expected": skill["repository_tree_hash"],
            "repository_tree_hash_actual": repository_tree,
            "global_skill_path": f"$CODEX_HOME/skills/{name}",
            "global_tree_hash": global_tree,
            "mismatches": mismatches,
        })

    if selected_skills:
        found = {row["name"] for row in rows}
        missing = sorted(selected_skills - found)
        if missing:
            raise RuntimeContractError(f"SKILL_NOT_IN_LOCK:{','.join(missing)}")
    statuses = {row["status"] for row in rows}
    if "REPOSITORY_RUNTIME_MISSING" in statuses:
        overall = "REPOSITORY_RUNTIME_MISSING"
    elif "RUNTIME_DRIFT" in statuses:
        overall = "RUNTIME_DRIFT"
    elif "MIRROR_MISSING" in statuses:
        overall = "MIRROR_MISSING"
    else:
        overall = "RUNTIME_IN_SYNC"
    assert overall in VALID_STATUSES
    return {
        "status": overall,
        "verification_scope": "repository_only" if repository_only else "repository_and_global_mirror",
        "execution_source": "repository",
        "global_auto_use": False,
        "lock_path": lock_path.relative_to(workspace).as_posix() if lock_path.is_relative_to(workspace) else str(lock_path),
        "skills": rows,
    }


def _shared_files(root: Path) -> dict[str, str]:
    """Only compare the entry document, code and reference text. Do not follow links."""
    if root.is_symlink() or not root.is_dir():
        raise RuntimeContractError("INVALID_SKILL_DIRECTORY")
    files = {}
    for part in ("SKILL.md", "scripts", "references"):
        item = root / part
        if item.is_symlink():
            raise RuntimeContractError("SYMLINK_IN_COMPARISON")
        paths = [item] if part == "SKILL.md" else item.rglob("*")
        for path in paths:
            relative = path.relative_to(root).as_posix()
            if path.is_symlink():
                raise RuntimeContractError("SYMLINK_IN_COMPARISON")
            if (path.is_file() and is_safe_runtime_file(relative)
                    and path.suffix in {".md", ".py", ".js", ".mjs", ".ts", ".rb", ".sh"}):
                files[relative] = sha256_file(path)
    if "SKILL.md" not in files:
        raise RuntimeContractError("MISSING_ENTRY_DOCUMENT")
    return files


def compare_personal(workspace: Path, root: Path) -> dict[str, Any]:
    """An explicit, local audit. Personal entries are never treated as runtime mirrors."""
    import yaml
    from build_skill_inventory import skill_frontmatter

    if root.is_symlink() or not root.is_dir():
        raise RuntimeContractError("INVALID_PERSONAL_ROOT")
    with (workspace / "inventory/skill_inventory.csv").open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    official = {row["skill_name"] for row in rows}
    if not official or len(official) != len(rows) or not all(official):
        raise RuntimeContractError("INVALID_SKILL_INVENTORY")
    seen = set()
    shared = []
    for folder in sorted(root.glob("skill-*")):
        doc = folder / "SKILL.md"
        if folder.is_symlink() or not folder.is_dir() or doc.is_symlink() or not doc.is_file():
            raise RuntimeContractError("INVALID_PERSONAL_ENTRY")
        try:
            name = skill_frontmatter(doc).get("name")
        except (ValueError, yaml.YAMLError):
            raise RuntimeContractError("INVALID_PERSONAL_METADATA") from None
        if not isinstance(name, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", name) or name in seen:
            raise RuntimeContractError("INVALID_OR_DUPLICATE_PERSONAL_NAME")
        seen.add(name)
        if name not in official:
            continue
        canonical = workspace / "skills" / name
        if canonical.resolve().parent != workspace.resolve() / "skills":
            raise RuntimeContractError("INVALID_REPOSITORY_ENTRY")
        left = _shared_files(canonical)
        right = _shared_files(folder)
        shared.append({
            "name": name,
            "entry_matches": left["SKILL.md"] == right["SKILL.md"],
            "changed": sum(left[k] != right[k] for k in left.keys() & right.keys()),
            "repository_only": len(left.keys() - right.keys()),
            "personal_only": len(right.keys() - left.keys()),
        })
    if not seen:
        raise RuntimeContractError("NO_PERSONAL_ENTRIES")
    return {
        "verification_scope": "personal_code_and_docs_only",
        "status": "DIFFERENCES" if any(r["changed"] or r["repository_only"] or r["personal_only"]
                                       for r in shared) else "NO_SHARED_DIFFERENCES",
        "shared": sorted(shared, key=lambda r: r["name"]),
        "independent_count": len(seen - official),
        "repository_only_count": len(official - seen),
        "global_auto_use": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", default=str(ROOT))
    parser.add_argument("--lock")
    parser.add_argument("--compare-personal", type=Path, metavar="DIR",
                        help="Local diagnostic only. Never installs, writes or approves a mirror.")
    parser.add_argument("--codex-home")
    parser.add_argument("--repository-only", action="store_true")
    parser.add_argument("--skill", action="append", default=[])
    args = parser.parse_args()
    workspace = Path(args.workspace).resolve()
    if args.compare_personal is not None:
        if args.skill or args.lock or args.repository_only or args.codex_home:
            parser.error("--compare-personal is separate from runtime verification")
        try:
            report = compare_personal(workspace, args.compare_personal)
        except (OSError, RuntimeContractError, ValueError, KeyError):
            print(json.dumps({"status": "PERSONAL_CHECK_INCOMPLETE", "global_auto_use": False}))
            return 2
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    try:
        result = verify_runtime(
            workspace,
            Path(args.lock) if args.lock else workspace / DEFAULT_LOCK.relative_to(ROOT),
            resolve_codex_home(args.codex_home),
            repository_only=args.repository_only,
            selected_skills=set(args.skill) or None,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["status"] == "RUNTIME_IN_SYNC" else 2
    except (OSError, RuntimeContractError) as exc:
        print(json.dumps({
            "status": "REPOSITORY_RUNTIME_MISSING",
            "execution_source": "repository",
            "global_auto_use": False,
            "error": str(exc),
        }, ensure_ascii=False, indent=2))
        return 2


if __name__ == "__main__":
    sys.exit(main())
