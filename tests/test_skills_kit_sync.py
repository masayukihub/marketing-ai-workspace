"""Offline synthetic-repository tests; no account, private sources or network."""
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

SPEC = importlib.util.spec_from_file_location("sync_skills_kit", Path(__file__).resolve().parents[1] / "scripts/sync_skills_kit.py")
sync = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(sync)


class SyncTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        self.source, self.target = self.root / "source", self.root / "target"
        self.cfg = {"schema_version": 1, "components": [
            {"id": "context", "watch": ["skills/example"],
             "destinations": ["docs", "kit", "tests", "skills"]}],
            "privacy": {"reviewed": True, "deny_terms": ["Private Example Name"],
                        "deny_patterns": [], "allowed_public_hosts": ["docs.python.org"]}}
        for repo in [self.source, self.target]:
            repo.mkdir()
            self.git(repo, "init", "-b", "main")
            self.git(repo, "config", "user.email", "fixture@example.test")
            self.git(repo, "config", "user.name", "Synthetic Fixture")
        self.write(self.source / ".gitignore", "private/\n")
        self.write(self.source / "skills/example/SKILL.md", "Internal metadata-only source v1\n")
        self.commit(self.source)
        self.write(self.target / ".gitignore", "local-logs/\n")
        self.write(self.target / "docs/base.md", "Generic original\n")
        manifest = {"schema_version": "1.0", "export_mode": "exact_file_allowlist", "copy_git_history": False,
                    "files": {n: sync.sha((self.target / n).read_bytes()) for n in [".gitignore", "docs/base.md"]}}
        self.write(self.target / sync.LOCK, sync.encoded(manifest))
        self.commit(self.target)
        self.private = self.source / "private/skills-kit-sync"
        self.baseline = self.private / "baseline.json"
        self.write(self.baseline, sync.encoded(sync.snapshot(self.source, "origin/main", self.cfg)))
        self.candidates = self.private / "candidates"
        self.write(self.candidates / "docs/new.md", "A newly authored generic review contract.\n")
        self.report = sync.scan(self.source, "origin/main", self.cfg, self.baseline)

    def tearDown(self):
        self.temp.cleanup()

    def git(self, repo, *args):
        result = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, check=True)
        return result.stdout.decode().strip()

    def write(self, path, content):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content if isinstance(content, bytes) else content.encode())

    def commit(self, repo):
        self.git(repo, "add", ".")
        self.git(repo, "commit", "-qm", "synthetic fixture")
        self.git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")

    def prepare(self):
        return sync.prepare(self.source, "origin/main", self.cfg, self.target, self.candidates, self.report)

    def approve(self, plan):
        return {"decision": "APPROVE", "reviewer": "Synthetic Test Only", "privacy_reviewed": True,
                "rights_reviewed": True, "plan_sha256": plan["plan_sha256"]}

    def apply(self, plan, approval):
        return sync.apply_plan(self.source, "origin/main", self.cfg, self.target, self.candidates, self.report, plan, approval)

    def test_nochange_and_no_raw_source_body(self):
        self.assertEqual(self.report["status"], "NO_UPSTREAM_CHANGE")
        self.assertNotIn("Internal metadata-only", json.dumps(self.report))

    def test_scan_added_changed_removed_and_no_baseline_advance(self):
        baseline = self.baseline.read_bytes()
        self.write(self.source / "skills/example/SKILL.md", "v2")
        self.write(self.source / "skills/example/new.py", "pass")
        self.commit(self.source)
        report = sync.scan(self.source, "origin/main", self.cfg, self.baseline)
        self.assertEqual({c["change"] for c in report["changes"]}, {"added", "changed"})
        self.git(self.source, "rm", "skills/example/SKILL.md")
        self.commit(self.source)
        report = sync.scan(self.source, "origin/main", self.cfg, self.baseline)
        self.assertIn("removed", [c["change"] for c in report["changes"]])
        self.assertEqual(self.baseline.read_bytes(), baseline)

    def test_dirty_upstream_not_exported(self):
        self.write(self.source / "skills/example/SKILL.md", "Private Example Name")
        self.assertEqual(sync.scan(self.source, "origin/main", self.cfg, self.baseline), self.report)

    def test_changed_mapping_fails_closed(self):
        self.cfg["components"][0]["destinations"].append("templates")
        with self.assertRaisesRegex(sync.Blocked, "MAPPING_CHANGED"):
            sync.scan(self.source, "origin/main", self.cfg, self.baseline)

    def test_missing_watch_reported_even_when_other_path_exists(self):
        self.cfg["components"][0]["watch"].append("skills/missing")
        snap = sync.snapshot(self.source, "origin/main", self.cfg)
        self.assertEqual(snap["missing_watches"], {"context": ["skills/missing"]})

    def test_prepare_no_target_writes_exact_allowlist(self):
        self.write(self.target / "local-logs/run.log", "Never export ignored logs")
        plan, patch, lock_bytes = self.prepare()
        self.assertEqual(set(plan["files"]), {"docs/new.md", sync.LOCK})
        self.assertIn("A newly authored", patch)
        self.assertNotIn("local-logs", json.loads(lock_bytes)["files"])
        self.assertEqual(self.git(self.target, "status", "--porcelain"), "")
        self.assertFalse((self.target / "docs/new.md").exists())

    def test_apply_requires_review_branch(self):
        plan, _, _ = self.prepare()
        with self.assertRaisesRegex(sync.Blocked, "REVIEW_BRANCH"):
            self.apply(plan, self.approve(plan))

    def test_apply_and_manifest_consistency(self):
        plan, _, _ = self.prepare()
        self.git(self.target, "switch", "-c", "review/generic-port")
        result = self.apply(plan, self.approve(plan))
        self.assertEqual(result["status"], "APPLIED_TO_REVIEW_BRANCH")
        self.assertFalse(result["commit_created"])
        manifest = json.loads((self.target / sync.LOCK).read_text())
        self.assertEqual(manifest["files"]["docs/new.md"], sync.sha((self.target / "docs/new.md").read_bytes()))
        self.assertEqual((self.target / "docs/base.md").read_text(), "Generic original\n")

    def test_apply_failure_rolls_back_written_files(self):
        plan, _, _ = self.prepare()
        self.git(self.target, "switch", "-c", "review/test")
        original_open = Path.open

        def fail_manifest(path, mode="r", *args, **kwargs):
            if path == self.target / sync.LOCK and mode == "wb":
                raise OSError("synthetic write failure")
            return original_open(path, mode, *args, **kwargs)

        with patch.object(Path, "open", fail_manifest), self.assertRaises(OSError):
            self.apply(plan, self.approve(plan))
        self.assertEqual(self.git(self.target, "status", "--porcelain"), "")
        self.assertFalse((self.target / "docs/new.md").exists())

    def test_blank_reviewer_and_unapproved_receipt_blocked(self):
        plan, _, _ = self.prepare()
        self.git(self.target, "switch", "-c", "review/test")
        for receipt in [{}, dict(self.approve(plan), reviewer=""), dict(self.approve(plan), rights_reviewed=False),
                        dict(self.approve(plan), privacy_reviewed=False), dict(self.approve(plan), decision="REJECT")]:
            with self.subTest(receipt=receipt), self.assertRaisesRegex(sync.Blocked, "EXACT_HUMAN_APPROVAL"):
                self.apply(plan, receipt)
        self.assertEqual(self.git(self.target, "status", "--porcelain"), "")

    def test_candidate_changed_invalidates_approval(self):
        plan, _, _ = self.prepare()
        self.write(self.candidates / "docs/new.md", "Changed proposal")
        with self.assertRaisesRegex(sync.Blocked, "PLAN_CHANGED"):
            self.apply(plan, self.approve(plan))

    def test_stale_source_requires_rescan(self):
        self.write(self.source / "skills/example/SKILL.md", "v2")
        self.commit(self.source)
        with self.assertRaisesRegex(sync.Blocked, "STALE_DISCOVERY"):
            self.prepare()

    def test_unmerged_source_ref_cannot_prepare(self):
        self.git(self.source, "switch", "-c", "draft/source")
        self.write(self.source / "skills/example/SKILL.md", "unmerged")
        self.git(self.source, "add", ".")
        self.git(self.source, "commit", "-qm", "draft")
        report = sync.scan(self.source, "HEAD", self.cfg, self.baseline)
        with self.assertRaisesRegex(sync.Blocked, "SOURCE_NOT_CURRENT_MAIN"):
            sync.prepare(self.source, "HEAD", self.cfg, self.target, self.candidates, report)

    def test_report_tamper_blocked(self):
        self.report["changes"].append({"invented": True})
        with self.assertRaisesRegex(sync.Blocked, "REPORT_CHANGED"):
            self.prepare()

    def test_dirty_target_blocked(self):
        self.write(self.target / "docs/base.md", "User edit")
        with self.assertRaisesRegex(sync.Blocked, "TARGET_NOT_CLEAN"):
            self.prepare()

    def test_untracked_target_blocked(self):
        self.write(self.target / "docs/untracked.md", "User file")
        with self.assertRaisesRegex(sync.Blocked, "TARGET_NOT_CLEAN"):
            self.prepare()

    def test_ignored_target_collision_blocked(self):
        self.write(self.target / ".gitignore", "docs/new.md\n")
        lock = json.loads((self.target / sync.LOCK).read_text())
        lock["files"][".gitignore"] = sync.sha((self.target / ".gitignore").read_bytes())
        self.write(self.target / sync.LOCK, sync.encoded(lock))
        self.commit(self.target)
        self.write(self.target / "docs/new.md", "User ignored file")
        with self.assertRaisesRegex(sync.Blocked, "UNTRACKED_TARGET_COLLISION"):
            self.prepare()

    def test_lock_file_set_mismatch_blocked(self):
        self.write(self.target / "docs/forgotten.md", "Not in release")
        self.commit(self.target)
        with self.assertRaisesRegex(sync.Blocked, "FILESET_MISMATCH"):
            self.prepare()

    def test_lock_hash_mismatch_blocked(self):
        self.write(self.target / "docs/base.md", "Committed but lock stale")
        self.commit(self.target)
        with self.assertRaisesRegex(sync.Blocked, "HASH_MISMATCH"):
            self.prepare()

    def test_target_not_at_main_blocked(self):
        self.git(self.target, "commit", "--allow-empty", "-qm", "different base")
        with self.assertRaisesRegex(sync.Blocked, "TARGET_BASE_NOT_CURRENT_MAIN"):
            self.prepare()

    def test_path_traversal_and_forbidden_scopes(self):
        for name in ["../docs/a.md", "/docs/a.md", "docs/../a.md", "docs//a.md", "docs\\a.md",
                     "docs/.env", "docs/assets/a.md", "projects/demo/project.json", ".github/workflows/ci.yml",
                     "docs/picture.png", "docs/private/a.md"]:
            with self.subTest(name=name), self.assertRaises(sync.Blocked):
                sync.destination(name, self.cfg)

    def test_symlink_candidate_blocked(self):
        (self.candidates / "docs/link.md").symlink_to(self.source / "skills/example/SKILL.md")
        with self.assertRaisesRegex(sync.Blocked, "SYMLINK"):
            self.prepare()

    def test_symlink_target_ancestor_blocked(self):
        self.git(self.target, "rm", "docs/base.md")
        if (self.target / "docs").exists():
            (self.target / "docs").rmdir()
        (self.target / "docs").symlink_to(self.candidates / "docs", target_is_directory=True)
        self.commit(self.target)
        with self.assertRaises(sync.Blocked):
            self.prepare()

    def test_private_paths_ignored_and_no_escape(self):
        self.assertEqual(sync.private_path(self.source, self.baseline), self.baseline)
        for p in [self.source / "docs/report.json", self.private / "../../escaped.json"]:
            with self.assertRaises(sync.Blocked):
                sync.private_path(self.source, p)

    def test_binary_and_oversize_blocked(self):
        for data in [b"x\0y", b"\xff", b"x" * (sync.MAX_BYTES + 1)]:
            with self.assertRaises(sync.Blocked):
                sync.inspect_text("docs/test.md", data, self.cfg)

    def test_private_terms_tokens_urls_and_emails_blocked(self):
        for value in ["Private Example Name", "gh" + "p_" + "a" * 30,
                      "https://tenant." + "feishu.cn/wiki/example", "https://unreviewed.example.test/resource",
                      "https://docs.python.org/path?token=demo", "https://docs.python.org/path#internal",
                      "/" + "Users/example/local-file", "user" + "@" + "example.test"]:
            with self.subTest(value=value), self.assertRaises(sync.Blocked):
                sync.inspect_text("docs/test.md", value.encode(), self.cfg)

    def test_allowlisted_public_documentation(self):
        sync.inspect_text("docs/test.md", b"See https://docs.python.org/3/", self.cfg)

    def test_policy_required_and_whole_release_scanned(self):
        self.cfg["privacy"]["reviewed"] = False
        self.report = sync.scan(self.source, "origin/main", self.cfg, self.rebaseline())
        with self.assertRaisesRegex(sync.Blocked, "POLICY_REVIEW"):
            self.prepare()
        self.cfg["privacy"]["reviewed"] = True
        self.cfg["privacy"]["deny_terms"].append("Generic original")
        self.report = sync.scan(self.source, "origin/main", self.cfg, self.rebaseline())
        with self.assertRaisesRegex(sync.Blocked, "PRIVATE_TERM"):
            self.prepare()

    def rebaseline(self):
        self.write(self.baseline, sync.encoded(sync.snapshot(self.source, "origin/main", self.cfg)))
        return self.baseline

    def test_separate_repos_required(self):
        with self.assertRaisesRegex(sync.Blocked, "SEPARATE_REPOSITORIES"):
            sync.prepare(self.source, "origin/main", self.cfg, self.source, self.candidates, self.report)

    def test_cli_dry_run_no_approval_no_target_writes(self):
        config = self.private / "config.json"
        report = self.private / "report.json"
        plan, _, _ = self.prepare()
        plan_path = self.private / "plan.json"
        for path, value in [(config, self.cfg), (report, self.report), (plan_path, plan)]:
            self.write(path, sync.encoded(value))
        result = subprocess.run([sys.executable, str(SPEC.origin), "apply", "--dry-run", "--source", str(self.source),
                                 "--config", str(config), "--target", str(self.target), "--candidates", str(self.candidates),
                                 "--report", str(report), "--plan", str(plan_path), "--output", str(self.private / "dry-run")],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(json.loads(result.stdout)["target_unchanged"])
        self.assertEqual(self.git(self.target, "status", "--porcelain"), "")

    def test_cli_acknowledge_requires_exact_receipt(self):
        config, report = self.private / "config.json", self.private / "report.json"
        approval, output = self.private / "receipt.json", self.private / "next-baseline.json"
        self.write(config, sync.encoded(self.cfg))
        self.write(report, sync.encoded(self.report))
        argv = [sys.executable, str(SPEC.origin), "acknowledge", "--source", str(self.source), "--config", str(config),
                "--report", str(report), "--approval", str(approval), "--output", str(output)]
        receipt = {"decision": "NO_PORT_NEEDED", "reviewer": "Synthetic Test Only", "reason": "fixture unchanged",
                   "report_sha256": "stale"}
        self.write(approval, sync.encoded(receipt))
        failed = subprocess.run(argv, capture_output=True, text=True)
        self.assertEqual(failed.returncode, 2)
        self.assertFalse(output.exists())
        receipt["report_sha256"] = self.report["report_sha256"]
        self.write(approval, sync.encoded(receipt))
        passed = subprocess.run(argv, capture_output=True, text=True)
        self.assertEqual(passed.returncode, 0, passed.stdout)
        self.assertIn("not a claim", json.loads(output.read_text())["note"])
        again = subprocess.run(argv, capture_output=True, text=True)
        self.assertEqual(again.returncode, 2)

    def test_cli_never_auto_approves(self):
        config, report = self.private / "config.json", self.private / "report.json"
        output = self.private / "review"
        self.write(config, sync.encoded(self.cfg))
        self.write(report, sync.encoded(self.report))
        argv = [sys.executable, str(SPEC.origin), "prepare", "--source", str(self.source), "--config", str(config),
                "--report", str(report), "--candidates", str(self.candidates), "--target", str(self.target),
                "--output", str(output)]
        result = subprocess.run(argv, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout)
        approval = json.loads((output / "approval-template.json").read_text())
        self.assertEqual(approval["decision"], "")
        self.assertEqual(approval["reviewer"], "")
        self.assertFalse(approval["rights_reviewed"])
        self.assertFalse(approval["privacy_reviewed"])

    def test_cli_output_does_not_echo_sensitive_match(self):
        config, report = self.private / "config.json", self.private / "report.json"
        self.write(config, sync.encoded(self.cfg))
        self.write(report, sync.encoded(self.report))
        self.write(self.candidates / "docs/new.md", "Private Example Name")
        result = subprocess.run([sys.executable, str(SPEC.origin), "prepare", "--source", str(self.source),
                                 "--config", str(config), "--report", str(report), "--target", str(self.target),
                                 "--candidates", str(self.candidates), "--output", str(self.private / "review")],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("PRIVATE_TERM_DETECTED", result.stdout)
        self.assertNotIn("Private Example Name", result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
