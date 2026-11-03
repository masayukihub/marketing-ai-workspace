"""Synthetic tests: no product facts, credentials or private source identifiers."""
import copy
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

MODULE_PATH = Path(__file__).resolve().parents[1] / "gtm_sync.py"
SPEC = importlib.util.spec_from_file_location("gtm_sync", MODULE_PATH)
SYNC = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SYNC)


def observation(identifier="item-a", summary="Synthetic copy requires review"):
    return {"id": identifier, "classification": "UNVERIFIED", "summary": summary,
            "evidence_location": "synthetic section 1", "source_id": "source-a",
            "observed_at": "2026-01-01T09:00:00+08:00", "product_scope": "synthetic variant",
            "owner_role": "Marketing", "priority": "P1", "next_action": "Review synthetic evidence"}


def payload():
    return {"schema_version": 1, "run_id": "run-a", "project_id": "synthetic-project",
            "run_at": "2026-01-01T09:01:00+08:00", "expected_source_ids": ["source-a"],
            "sources": [{"source_id": "source-a", "kind": "feishu_docx", "status": "success",
                         "attempted_at": "2026-01-01T09:00:00+08:00", "source_as_of": None,
                         "coverage": {"complete": True, "truncated": False, "scope": "synthetic document"},
                         "observations": [observation()]}]}


class SyncTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.repository = self.root / "repository"
        manifest = self.repository / "projects/synthetic-project/project.yaml"
        manifest.parent.mkdir(parents=True)
        manifest.write_text("project_id: synthetic-project\n")

    def tearDown(self):
        self.temporary.cleanup()

    def run_input(self, value=None, state=None):
        return SYNC.process(value or payload(), state, self.repository)

    def test_initial_run_creates_observed_proposal_not_approval(self):
        state, report, manifest, replay = self.run_input()
        self.assertEqual(report["counts"], {"added": 1, "changed": 0, "withdrawn": 0})
        self.assertEqual(report["collection_status"], "COMPLETE")
        self.assertEqual(report["current_observations"][0]["approval_status"], "NOT_EVALUATED")
        self.assertFalse(manifest["formal_state_updated"])
        self.assertFalse(replay)
        self.assertIsNone(manifest["sources"][0]["source_as_of"])
        self.assertTrue(report["baseline"])
        self.assertEqual(manifest["run_type"], "BASELINE")
        self.assertIn("新增观察数不等于本周实际产品变化", SYNC.markdown(report))
        self.assertIn("新增观察数不等于本周实际产品变化", SYNC.offline_html(report))

    def test_same_run_replays_without_state_change(self):
        first_state, first_report, first_manifest, _ = self.run_input()
        state, report, manifest, replay = self.run_input(state=first_state)
        self.assertEqual(state, first_state)
        self.assertEqual(report, first_report)
        self.assertEqual(manifest, first_manifest)
        self.assertTrue(replay)

    def test_reused_run_id_with_different_input_fails(self):
        state, _, _, _ = self.run_input()
        value = payload()
        value["sources"][0]["observations"][0]["summary"] = "Changed synthetic assertion"
        with self.assertRaises(SYNC.InputError):
            self.run_input(value, state)

    def test_new_read_timestamp_does_not_create_content_change(self):
        state, _, _, _ = self.run_input()
        value = payload()
        value["run_id"] = "run-b"
        value["run_at"] = "2026-01-02T09:01:00+08:00"
        value["sources"][0]["attempted_at"] = "2026-01-02T09:00:00+08:00"
        value["sources"][0]["observations"][0]["observed_at"] = "2026-01-02T09:00:00+08:00"
        state, report, _, _ = self.run_input(value, state)
        self.assertEqual(report["counts"], {"added": 0, "changed": 0, "withdrawn": 0})
        self.assertIsNone(report["sources"][0]["source_as_of"])
        self.assertFalse(report["baseline"])
        self.assertEqual(report["run_type"], "INCREMENTAL")
        self.assertEqual(state["sources"]["source-a"]["last_successful_sync"], value["sources"][0]["attempted_at"])

    def test_changed_observation_keeps_previous_revision(self):
        state, _, _, _ = self.run_input()
        value = payload()
        value["run_id"] = "run-b"
        value["sources"][0]["observations"][0]["summary"] = "Revised synthetic wording"
        state, report, _, _ = self.run_input(value, state)
        self.assertEqual(report["counts"]["changed"], 1)
        self.assertEqual(report["changes"][0]["before"]["summary"], observation()["summary"])
        self.assertEqual(len(state["sources"]["source-a"]["history"]), 2)

    def test_partial_read_can_add_evidence_but_never_advances_success(self):
        state, _, _, _ = self.run_input()
        old_success = state["sources"]["source-a"]["last_successful_sync"]
        value = payload()
        value["run_id"] = "run-b"
        value["run_at"] = "2026-01-02T09:01:00+08:00"
        source = value["sources"][0]
        source.update(status="partial", attempted_at="2026-01-02T09:00:00+08:00", error_code="PAGINATION_INCOMPLETE")
        source["coverage"].update(complete=False, truncated=True)
        source["observations"].append(observation("item-b", "Synthetic additional evidence"))
        state, report, manifest, _ = self.run_input(value, state)
        self.assertEqual(report["collection_status"], "PARTIAL")
        self.assertEqual(manifest["sources"][0]["last_successful_sync"], old_success)
        self.assertEqual(report["counts"]["added"], 1)
        self.assertEqual(len(report["current_observations"]), 2)

    def test_failed_or_missing_source_retains_old_observation_without_freshness(self):
        state, _, _, _ = self.run_input()
        value = payload()
        value["run_id"] = "run-b"
        value["sources"] = []
        state, report, manifest, _ = self.run_input(value, state)
        self.assertEqual(report["collection_status"], "PARTIAL")
        self.assertEqual(manifest["sources"][0]["error_code"], "SOURCE_MISSING")
        self.assertEqual(len(report["current_observations"]), 1)
        self.assertEqual(report["counts"]["withdrawn"], 0)
        value["run_id"] = "run-c"
        value["sources"] = payload()["sources"]
        value["sources"][0].update(status="failed", observations=[], error_code="ACCESS_DENIED")
        value["sources"][0]["coverage"]["complete"] = False
        _, report, _, _ = self.run_input(value, state)
        self.assertEqual(report["sources"][0]["last_successful_sync"], "2026-01-01T09:00:00+08:00")

    def test_explicit_tombstone_retracts_observation_not_formal_fact(self):
        state, _, _, _ = self.run_input()
        value = payload()
        value["run_id"] = "run-b"
        value["sources"][0].update(observations=[], tombstones=["item-a"])
        state, report, manifest, _ = self.run_input(value, state)
        self.assertEqual(report["counts"]["withdrawn"], 1)
        self.assertEqual(report["current_observations"], [])
        self.assertFalse(manifest["formal_state_updated"])
        self.assertTrue(state["sources"]["source-a"]["observations"]["item-a"]["withdrawn"])

    def test_complete_snapshot_omission_is_not_automatic_retraction(self):
        state, _, _, _ = self.run_input()
        value = payload()
        value["run_id"] = "run-b"
        value["sources"][0]["observations"] = []
        _, report, _, _ = self.run_input(value, state)
        self.assertEqual(len(report["current_observations"]), 1)
        self.assertEqual(report["counts"]["withdrawn"], 0)

    def test_safe_manifest_does_not_copy_private_content(self):
        value = payload()
        private = value["sources"][0]["observations"][0]
        private.update(summary="PRIVATE_SYNTHETIC_VALUE", evidence_location="https://private.invalid/synthetic", deadline="PRIVATE_DEADLINE")
        value["sources"][0]["coverage"]["scope"] = "PRIVATE_SOURCE_SCOPE"
        _, report, manifest, _ = self.run_input(value)
        text = json.dumps(manifest)
        for secret_marker in ["PRIVATE_SYNTHETIC_VALUE", "private.invalid", "PRIVATE_DEADLINE", "PRIVATE_SOURCE_SCOPE", "source-a"]:
            self.assertNotIn(secret_marker, text)
        self.assertIn("PRIVATE_SYNTHETIC_VALUE", json.dumps(report))

    def test_html_escapes_source_markup(self):
        value = payload()
        value["sources"][0]["observations"][0]["summary"] = '<script>alert("synthetic")</script>'
        _, report, _, _ = self.run_input(value)
        page = SYNC.offline_html(report)
        self.assertNotIn("<script>", page)
        self.assertIn("&lt;script&gt;", page)
        self.assertIn("default-src 'none'", page)

    def test_unknown_scope_requires_bootstrap_and_no_formal_project_creation(self):
        value = payload()
        value["project_id"] = "not-a-formal-project"
        with self.assertRaises(SYNC.InputError):
            self.run_input(value)
        value["project_id"] = None
        value["candidate_scope_id"] = "candidate-event"
        _, report, manifest, _ = self.run_input(value)
        self.assertEqual(manifest["scope_type"], "CANDIDATE_NOT_BOOTSTRAPPED")
        self.assertIsNone(manifest["project_id"])
        self.assertFalse((self.repository / "projects/candidate-event").exists())

    def test_invalid_timestamps_coverage_and_approval_fields_fail_closed(self):
        cases = []
        value = payload(); value["run_at"] = "2026-01-01T09:01:00"; cases.append(value)
        value = payload(); value["sources"][0]["source_as_of"] = "2027-01-01T00:00:00Z"; cases.append(value)
        value = payload(); value["sources"][0]["coverage"]["truncated"] = True; cases.append(value)
        value = payload(); value["sources"][0]["observations"][0]["approved_status"] = "Approved"; cases.append(value)
        value = payload(); value["sources"][0]["observations"][0]["source_id"] = "source-b"; cases.append(value)
        value = payload(); value["sources"][0]["error_code"] = "raw server response https://private.invalid"; cases.append(value)
        for value in cases:
            with self.subTest(value=value):
                with self.assertRaises(SYNC.InputError):
                    self.run_input(value)

    def test_out_of_order_run_does_not_overwrite_current_state(self):
        state, _, _, _ = self.run_input()
        value = payload()
        value["run_id"] = "run-old"
        value["run_at"] = "2025-12-31T09:01:00+08:00"
        value["sources"][0]["attempted_at"] = "2025-12-31T09:00:00+08:00"
        value["sources"][0]["observations"][0]["observed_at"] = "2025-12-31T09:00:00+08:00"
        with self.assertRaises(SYNC.InputError):
            self.run_input(value, state)

    def test_private_paths_inside_repository_and_manifest_escape_are_rejected(self):
        private = self.root / "private"
        safe = self.repository / "automations/gtm-sync/runs/example.json"
        SYNC.path_boundaries(self.repository, private / "input.json", private / "state", private / "reports", safe)
        with self.assertRaises(SYNC.InputError):
            SYNC.path_boundaries(self.repository, self.repository / "input.json", private / "state", private / "reports", safe)
        with self.assertRaises(SYNC.InputError):
            SYNC.path_boundaries(self.repository, private / "input.json", private / "state", private / "reports", self.repository / "projects/project.yaml")

    def test_old_replay_cannot_replace_newer_safe_manifest(self):
        path = self.root / "latest.json"
        path.write_text(json.dumps({"generated_at": "2026-01-02T09:00:00+08:00"}))
        with self.assertRaises(SYNC.InputError):
            SYNC.manifest_freshness(path, {"generated_at": "2026-01-01T09:00:00+08:00"})
        SYNC.manifest_freshness(path, {"generated_at": "2026-01-02T09:00:00+08:00"})

    def test_legacy_cache_is_not_presented_as_a_known_incremental_run(self):
        _, report, _, _ = self.run_input()
        del report["baseline"]
        del report["run_type"]
        self.assertIn("运行类型未记录（旧缓存）", SYNC.markdown(report))

    def test_stable_observation_cannot_change_product_scope(self):
        state, _, _, _ = self.run_input()
        value = payload()
        value["run_id"] = "run-b"
        value["sources"][0]["observations"][0]["product_scope"] = "another synthetic product"
        with self.assertRaises(SYNC.InputError):
            self.run_input(value, state)

    def test_unknown_private_error_code_is_not_exported(self):
        value = payload()
        value["sources"][0].update(status="failed", observations=[], error_code="PRIVATE_SYNTHETIC_SOURCE_ID_12345")
        value["sources"][0]["coverage"]["complete"] = False
        _, report, manifest, _ = self.run_input(value)
        self.assertEqual(report["sources"][0]["error_code"], "PRIVATE_SYNTHETIC_SOURCE_ID_12345")
        self.assertEqual(manifest["sources"][0]["error_code"], "SOURCE_READ_ERROR")
        self.assertNotIn("PRIVATE_SYNTHETIC_SOURCE_ID_12345", json.dumps(manifest))

    def test_registered_source_set_cannot_be_silently_reduced(self):
        value = payload()
        value["expected_source_ids"].append("source-b")
        state, _, _, _ = self.run_input(value)
        value = payload()
        value["run_id"] = "run-b"
        with self.assertRaises(SYNC.InputError):
            self.run_input(value, state)

    def test_registered_scope_is_stable_but_window_description_may_change(self):
        value = payload()
        value["sources"][0]["registered_scope_id"] = "synthetic-source-contract-v1"
        state, _, _, _ = self.run_input(value)
        value["run_id"] = "run-b"
        value["sources"][0]["coverage"]["scope"] = "synthetic incremental window"
        state, report, _, _ = self.run_input(value, state)
        self.assertEqual(report["collection_status"], "COMPLETE")
        value["run_id"] = "run-c"
        value["sources"][0]["registered_scope_id"] = "narrower-synthetic-contract"
        with self.assertRaises(SYNC.InputError):
            self.run_input(value, state)
        del value["sources"][0]["registered_scope_id"]
        with self.assertRaises(SYNC.InputError):
            self.run_input(value, state)


if __name__ == "__main__":
    unittest.main()
