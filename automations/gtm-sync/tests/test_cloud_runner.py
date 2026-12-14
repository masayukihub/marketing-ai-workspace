"""Cloud boundary/integration checks using synthetic data and no network."""
import base64
import contextlib
from datetime import datetime, timezone
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest import mock
import urllib.error
import zipfile

CLOUD = Path(__file__).resolve().parents[1] / "cloud"
sys.path.insert(0, str(CLOUD))
import feishu_collect as FC
import state_store as SS
SPEC = importlib.util.spec_from_file_location("cloud_runner", CLOUD / "cloud_runner.py")
CR = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CR)

KEY = bytes(range(32))
APP_SECRET = "SYNTHETIC_APP_SECRET"
TOKEN = "SYNTHETIC_TENANT_TOKEN"
GH_TOKEN = "SYNTHETIC_GH_TOKEN"
PRIVATE_TEXT = "PRIVATE_SYNTHETIC_PRODUCT_TEXT"
REGISTRY = {"schema_version": 1, "auth_mode": "tenant", "sources": [
    {"source_id": "doc-source", "registered_scope_id": "doc-scope-v1", "kind": "feishu_docx",
     "candidate_scope_id": "test-product", "product_scope": "synthetic-only", "document_id": "private-doc-id"}]}
ENV = {"FEISHU_APP_ID": "synthetic-app", "FEISHU_APP_SECRET": APP_SECRET,
       "GTM_SOURCE_REGISTRY": json.dumps(REGISTRY), "GTM_STATE_KEY": base64.b64encode(KEY).decode(),
       "GH_TOKEN": GH_TOKEN, "GITHUB_REPOSITORY": "synthetic/repo", "GITHUB_RUN_ID": "80",
       "GITHUB_RUN_NUMBER": "8", "GITHUB_REF": "refs/heads/main"}


def run_record(**changes):
    value = {"id": 70, "run_number": 7, "run_attempt": 1, "head_branch": "main",
             "event": "schedule", "status": "completed", "head_repository": {"full_name": "synthetic/repo"}}
    value.update(changes)
    return value


def response(data):
    result = mock.MagicMock()
    result.__enter__.return_value = result
    result.read.return_value = data
    return result


def archive(payload, filename="checkpoint.enc"):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as handle:
        handle.writestr(filename, payload)
    return buffer.getvalue()


class CloudRunnerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.environment = mock.patch.dict(os.environ, ENV, clear=True)
        self.environment.start()

    def tearDown(self):
        self.environment.stop()
        self.tmp.cleanup()

    def inventory(self, runs, artifacts=None, persisted_ids=None):
        def api(path, *args, **kwargs):
            if path == "/repos/synthetic/repo":
                return {"private": True, "default_branch": "main"}
            if "/workflows/" in path:
                return {"workflow_runs": runs}
            if "/jobs?" in path:
                run_id = int(path.split("/runs/")[1].split("/")[0])
                persisted = persisted_ids is None or run_id in persisted_ids
                return {"total_count": 1, "jobs": [{"steps": [{
                    "name": "Persist authenticated encrypted state before writing GitHub proposals",
                    "conclusion": "success" if persisted else "skipped"}]}]}
            if "/artifacts?" in path:
                return {"artifacts": artifacts or []}
            self.fail("Unexpected API call")
        return api

    def test_preflight_validates_real_collector_contract_without_live_read(self):
        output = io.StringIO()
        with mock.patch.object(CR, "request_json") as remote, contextlib.redirect_stdout(output):
            result = CR.preflight()
        self.assertTrue(result["ready_for_live_read"])
        self.assertFalse(result["live_read_performed"])
        remote.assert_not_called()
        for private in (APP_SECRET, TOKEN, GH_TOKEN, "private-doc-id", ENV["GTM_STATE_KEY"]):
            self.assertNotIn(private, output.getvalue())

    def test_cloud_rejects_user_mode_and_missing_config_without_auth_fallback(self):
        user_registry = dict(REGISTRY, auth_mode="user")
        with mock.patch.dict(os.environ, {"GTM_SOURCE_REGISTRY": json.dumps(user_registry), "FEISHU_USER_ACCESS_TOKEN": "SYNTHETIC_USER_TOKEN"}):
            with mock.patch.object(CR, "request_json") as remote, contextlib.redirect_stdout(io.StringIO()):
                self.assertFalse(CR.preflight()["ready_for_live_read"])
            remote.assert_not_called()
        with mock.patch.dict(os.environ, {"FEISHU_APP_SECRET": ""}), mock.patch.object(CR, "tenant_token") as auth, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(CR.main(["collect", "--workspace", str(self.root / "private")]), 2)
            auth.assert_not_called()
        self.assertFalse((self.root / "private").exists())

    def test_tenant_token_uses_only_fixed_internal_endpoint(self):
        with mock.patch.object(CR, "request_json", return_value={"code": 0, "tenant_access_token": TOKEN}) as request:
            self.assertEqual(CR.tenant_token(), TOKEN)
        self.assertEqual(request.call_args.args, ("https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal",))
        self.assertEqual(request.call_args.kwargs["data"], {"app_id": "synthetic-app", "app_secret": APP_SECRET})
        for data in [{"code": 999, "msg": APP_SECRET}, {"code": False, "tenant_access_token": TOKEN}, {"code": 0, "tenant_access_token": ""}, {"code": 0, "tenant_access_token": "bad token"}]:
            with self.subTest(data_type=list(data)), mock.patch.object(CR, "request_json", return_value=data):
                with self.assertRaises(CR.CloudError):
                    CR.tenant_token()

    def test_redirects_refused_and_http_errors_do_not_expose_body_or_token(self):
        request = CR.urllib.request.Request("https://open.feishu.cn/synthetic")
        self.assertIsNone(CR.NoRedirect().redirect_request(request, None, 302, "", {}, "https://evil.invalid"))
        opener = mock.Mock()
        opener.open.side_effect = urllib.error.HTTPError("https://example.invalid/" + TOKEN, 302, APP_SECRET, {"Location": "https://evil.invalid"}, io.BytesIO(APP_SECRET.encode()))
        with mock.patch.object(CR.urllib.request, "build_opener", return_value=opener), self.assertRaisesRegex(CR.CloudError, "^REMOTE_REQUEST_FAILED$"):
            CR.request_json("https://open.feishu.cn/synthetic", token=TOKEN)
        self.assertEqual(opener.open.call_count, 1)
        output = io.StringIO()
        with mock.patch.object(CR, "collect", side_effect=RuntimeError(TOKEN + APP_SECRET)), contextlib.redirect_stdout(output):
            self.assertEqual(CR.main(["collect", "--workspace", str(self.root / "private")]), 2)
        self.assertNotIn(TOKEN, output.getvalue())
        self.assertNotIn(APP_SECRET, output.getvalue())
        self.assertEqual(json.loads(output.getvalue())["error_code"], "CLOUD_RUNTIME_ERROR")

    def test_checkpoint_missing_requires_explicit_first_bootstrap(self):
        with mock.patch.object(CR, "github", side_effect=self.inventory([])):
            with self.assertRaises(CR.CloudError):
                CR.latest_checkpoint(self.root, False)
            self.assertEqual(CR.latest_checkpoint(self.root, True), (None, None))

    def test_preflight_only_history_allows_first_explicit_bootstrap(self):
        with mock.patch.object(CR, "github", side_effect=self.inventory([run_record()], persisted_ids=set())):
            self.assertEqual(CR.latest_checkpoint(self.root, True), (None, None))
            with self.assertRaises(CR.CloudError):
                CR.latest_checkpoint(self.root, False)

    def test_failed_unpersisted_attempt_does_not_invalidate_prior_checkpoint(self):
        runs = [run_record(), run_record(id=60, run_number=6)]
        with mock.patch.object(CR, "github", side_effect=self.inventory(runs, persisted_ids={60})) as api:
            with self.assertRaisesRegex(CR.CloudError, "^LATEST_CHECKPOINT_MISSING$"):
                CR.latest_checkpoint(self.root, False)
        paths = [call.args[0] for call in api.call_args_list]
        self.assertTrue(any("/runs/60/artifacts" in path for path in paths))
        self.assertFalse(any("/runs/70/artifacts" in path for path in paths))

    def test_prior_successful_attempt_is_found_after_later_failed_attempt_and_job_page(self):
        ordinary = self.inventory([run_record(run_attempt=2), run_record(id=60, run_number=6)])
        def api(path, *args, **kwargs):
            if "/runs/70/jobs?" in path:
                if "filter=all" not in path:
                    return {"jobs": [{"run_attempt": 2, "steps": []}]}
                if "page=2" in path:
                    return {"jobs": [{"run_attempt": 1, "steps": [{
                        "name": "Persist authenticated encrypted state before writing GitHub proposals",
                        "conclusion": "success"}]}]}
                return {"jobs": [{"run_attempt": 2, "steps": []} for _ in range(100)]}
            return ordinary(path, *args, **kwargs)
        with mock.patch.object(CR, "github", side_effect=api) as github:
            with self.assertRaisesRegex(CR.CloudError, "^LATEST_CHECKPOINT_MISSING$"):
                CR.latest_checkpoint(self.root, False)
        paths = [call.args[0] for call in github.call_args_list]
        self.assertTrue(any("/runs/70/jobs?" in path and "page=2" in path for path in paths))
        self.assertTrue(any("/runs/70/artifacts" in path for path in paths))
        self.assertFalse(any("/runs/60/artifacts" in path for path in paths))

    def test_missing_latest_never_falls_back_or_allows_bootstrap(self):
        runs = [run_record(), run_record(id=60, run_number=6)]
        for bootstrap in (False, True):
            with mock.patch.object(CR, "github", side_effect=self.inventory(runs)) as api, self.assertRaisesRegex(CR.CloudError, "^LATEST_CHECKPOINT_MISSING$"):
                CR.latest_checkpoint(self.root, bootstrap)
            paths = [call.args[0] for call in api.call_args_list]
            self.assertTrue(any("/runs/70/artifacts" in path for path in paths))
            self.assertFalse(any("/runs/60/artifacts" in path for path in paths))

    def test_untrusted_branch_event_running_run_and_fork_cannot_supply_checkpoint(self):
        cases = [run_record(head_branch="untrusted"), run_record(event="pull_request"),
                 run_record(status="in_progress"), run_record(id=80),
                 run_record(head_repository={"full_name": "attacker/fork"})]
        for row in cases:
            with self.subTest(row=row), mock.patch.object(CR, "github", side_effect=self.inventory([row])) as api:
                with self.assertRaises(CR.CloudError):
                    CR.latest_checkpoint(self.root, False)
                self.assertFalse(any("/artifacts?" in call.args[0] for call in api.call_args_list))

    def test_public_repo_and_nondefault_execution_cannot_download(self):
        with mock.patch.object(CR, "github", return_value={"private": False, "default_branch": "main"}), self.assertRaisesRegex(CR.CloudError, "^PRIVATE_REPOSITORY_REQUIRED$"):
            CR.latest_checkpoint(self.root, True)
        with mock.patch.dict(os.environ, {"GITHUB_REF": "refs/heads/other"}), mock.patch.object(CR, "github", side_effect=self.inventory([])), self.assertRaisesRegex(CR.CloudError, "^DEFAULT_BRANCH_REQUIRED$"):
            CR.latest_checkpoint(self.root, True)

    def test_artifact_download_does_not_forward_auth_or_extract_paths(self):
        artifacts = [{"id": 9, "name": CR.ARTIFACT, "expired": False}]
        for name, succeeds in [("checkpoint.enc", True), ("../checkpoint.enc", False)]:
            with self.subTest(name=name):
                opener = mock.Mock()
                opener.open.side_effect = [urllib.error.HTTPError("https://api.github.com/artifact", 302, "", {"Location": "https://test.blob.core.windows.net/signed"}, None), response(archive(b"encrypted", name))]
                with mock.patch.object(CR, "github", side_effect=self.inventory([run_record()], artifacts)), mock.patch.object(CR.urllib.request, "build_opener", return_value=opener):
                    if succeeds:
                        CR.latest_checkpoint(self.root, False)
                        self.assertEqual((self.root / "previous.enc").read_bytes(), b"encrypted")
                    else:
                        with self.assertRaises(CR.CloudError):
                            CR.latest_checkpoint(self.root, False)
                first, second = [call.args[0] for call in opener.open.call_args_list]
                self.assertEqual(first.get_header("Authorization"), "Bearer " + GH_TOKEN)
                self.assertIsInstance(second, str)
                self.assertNotIn(GH_TOKEN, second)

    def test_expired_or_ambiguous_latest_artifact_is_not_usable(self):
        variants = [[{"id": 9, "name": CR.ARTIFACT, "expired": True}],
                    [{"id": number, "name": CR.ARTIFACT, "expired": False} for number in (9, 10)]]
        for artifacts in variants:
            with mock.patch.object(CR, "github", side_effect=self.inventory([run_record()], artifacts)), mock.patch.object(CR.urllib.request, "build_opener") as network:
                with self.assertRaisesRegex(CR.CloudError, "^LATEST_CHECKPOINT_MISSING$"):
                    CR.latest_checkpoint(self.root, False)
                network.assert_not_called()

    def test_artifact_redirect_requires_expected_https_download_host(self):
        artifacts = [{"id": 9, "name": CR.ARTIFACT, "expired": False}]
        for url in ("http://test.blob.core.windows.net/file", "https://evil.invalid/file", "https://test.blob.core.windows.net.evil.invalid/file", "https://user@test.blob.core.windows.net/file"):
            opener = mock.Mock()
            opener.open.side_effect = urllib.error.HTTPError("https://api.github.com/artifact", 302, "", {"Location": url}, None)
            with mock.patch.object(CR, "github", side_effect=self.inventory([run_record()], artifacts)), mock.patch.object(CR.urllib.request, "build_opener", return_value=opener):
                with self.assertRaises(CR.CloudError):
                    CR.latest_checkpoint(self.root, False)
            self.assertEqual(opener.open.call_count, 1)

    def test_ciphertext_sequence_must_match_selected_trusted_run(self):
        for sequence in (6, 8):
            encrypted = SS.seal_bundle({"state/collector/state.json": b'{"schema_version":1,"sources":{}}'},
                                       KEY, context=CR.identity(), sequence=sequence,
                                       created_at=datetime.now(timezone.utc).isoformat())
            path = self.root / ("prior-" + str(sequence))
            path.write_bytes(encrypted)
            with mock.patch.object(CR, "latest_checkpoint", return_value=(path, 7)), mock.patch.object(CR, "tenant_token") as auth, contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(CR.main(["collect", "--workspace", str(self.root / ("out-" + str(sequence)))]), 2)
            auth.assert_not_called()

    def test_rerun_cannot_overwrite_a_run_checkpoint(self):
        with mock.patch.dict(os.environ, {"GITHUB_RUN_ATTEMPT": "2"}), mock.patch.object(CR, "latest_checkpoint") as previous, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(CR.main(["collect", "--workspace", str(self.root / "retry")]), 2)
        previous.assert_not_called()

    def synthetic_subprocess(self, failed=False, text=PRIVATE_TEXT, now=None):
        def execute(command, *, env, capture_output):
            self.assertTrue(capture_output)
            self.assertEqual(env["FEISHU_ACCESS_TOKEN"], TOKEN)
            for forbidden in ("FEISHU_APP_SECRET", "FEISHU_USER_ACCESS_TOKEN", "GTM_STATE_KEY", "GTM_SOURCE_REGISTRY", "GH_TOKEN"):
                self.assertNotIn(forbidden, env)
            def request(path, *args, **kwargs):
                if failed:
                    raise FC.CaptureError("ACCESS_DENIED")
                return {"content": text} if path.endswith("/raw_content") else {"document": {"revision_id": 1}}
            args = dict(zip(command[2::2], command[3::2]))
            with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(FC, "Client", return_value=types.SimpleNamespace(request=request)):
                result = FC.collect(args["--registry"], args["--state-dir"], args["--output-dir"], now)
            return types.SimpleNamespace(returncode=0 if all(x["capture_complete"] for x in result["sources"]) else 1,
                                         stdout=b"synthetic summary", stderr=b"")
        return execute

    def test_same_second_restore_unchanged_then_one_edit(self):
        now = datetime.now(timezone.utc).replace(microsecond=0)
        prior = (None, None)
        refs = set()
        for i, text in enumerate([PRIVATE_TEXT, PRIVATE_TEXT, PRIVATE_TEXT + " revision"], 8):
            workspace = self.root / str(i)
            env = {"GITHUB_RUN_NUMBER": str(i), "GITHUB_RUN_ID": str(i * 10)}
            with mock.patch.dict(os.environ, env), mock.patch.object(CR, "latest_checkpoint", return_value=prior), mock.patch.object(CR, "tenant_token", return_value=TOKEN), mock.patch.object(CR.subprocess, "run", side_effect=self.synthetic_subprocess(text=text, now=now)), contextlib.redirect_stdout(io.StringIO()):
                CR.collect(workspace, bootstrap=i == 8)
            bundle = workspace / "checkpoint.enc"
            opened = SS.open_bundle(bundle.read_bytes(), KEY, context=CR.identity(), minimum_sequence=i)
            self.assertEqual(opened["sequence"], i)
            self.assertNotIn(PRIVATE_TEXT.encode(), bundle.read_bytes())
            raw = json.loads((workspace / "snapshot/raw/collection.json").read_text())
            diff = raw["sources"][0]["diff"]
            self.assertEqual(diff["baseline"], i == 8)
            self.assertEqual(len(diff["changed"]), int(i == 10))
            manifest = json.loads(next((workspace / "safe").glob("*.json")).read_text())
            self.assertFalse(manifest["formal_state_updated"])
            self.assertEqual(manifest["collection_status"], "PARTIAL")
            self.assertEqual(manifest["sources"][0]["error_code"], "TEXT_ONLY_CAPTURE")
            refs.add(manifest["run_ref"])
            prior = bundle, i
        self.assertEqual(len(refs), 3)

    def test_production_bridge_preserves_docx_text_only_partial_coverage(self):
        self.check_bridge(failed=False)

    def test_public_runner_has_no_live_job_or_preflight(self):
        workflows = CLOUD.parents[2] / ".github/workflows"
        weekly = (workflows / "gtm-cloud-weekly.yml").read_text()
        guard = "github.event.repository.private == true"
        self.assertIn(guard, weekly.split("Show cloud configuration")[1].split("env:")[0])
        self.assertIn(guard, weekly.split("  sync:")[1].split("runs-on:")[0])
        inventory = (workflows / "gtm-connection-check.yml").read_text()
        self.assertIn(guard, inventory)
        self.assertIn("permissions: {}", inventory)
        self.assertNotIn("uses:", inventory)
        self.assertNotIn("pull_request", inventory)
        for key in CR.REQUIRED:
            self.assertEqual(inventory.count("secrets." + key + " != ''"), 1)
        self.assertEqual(inventory.count("secrets."), len(CR.REQUIRED))

    def test_no_baseline_when_every_read_failed(self):
        workspace = self.root / "failed"
        output = io.StringIO()
        with mock.patch.object(CR, "github", side_effect=self.inventory([])), mock.patch.object(CR, "tenant_token", return_value=TOKEN), mock.patch.object(CR.subprocess, "run", side_effect=self.synthetic_subprocess(True)), contextlib.redirect_stdout(output):
            self.assertEqual(CR.main(["collect", "--workspace", str(workspace), "--bootstrap"]), 2)
        self.assertIn("NO_READABLE_SOURCES", output.getvalue())
        self.assertFalse((workspace / "checkpoint.enc").exists())
        self.assertFalse((workspace / "safe").exists())

    def test_group_registry_stops_before_tenant_auth(self):
        src = dict(REGISTRY["sources"][0], kind="feishu_chat", chat_id="synthetic")
        del src["document_id"]
        with mock.patch.dict(os.environ, {"GTM_SOURCE_REGISTRY": json.dumps(dict(REGISTRY, sources=[src]))}), mock.patch.object(CR, "tenant_token") as token, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(CR.preflight()["configuration_error"], "GROUP_SOURCES_REQUIRE_SEPARATE_SCOPE")
            self.assertEqual(CR.main(["collect", "--workspace", str(self.root / "blocked")]), 2)
            token.assert_not_called()

    def test_partial_first_capture_is_not_a_baseline(self):
        other = dict(REGISTRY["sources"][0], source_id="second-doc", document_id="another-doc")
        registry = dict(REGISTRY, sources=REGISTRY["sources"] + [other])
        execute = self.synthetic_subprocess()
        def partial(command, **kwargs):
            result = execute(command, **kwargs)
            path = Path(command[command.index("--output-dir") + 1]) / "collection.json"
            data = json.loads(path.read_text())
            data["sources"][1]["capture_complete"] = False
            path.write_text(json.dumps(data))
            result.returncode = 1
            return result
        workspace = self.root / "partial"
        with mock.patch.dict(os.environ, {"GTM_SOURCE_REGISTRY": json.dumps(registry)}), mock.patch.object(CR, "github", side_effect=self.inventory([])), mock.patch.object(CR, "tenant_token", return_value=TOKEN), mock.patch.object(CR.subprocess, "run", side_effect=partial), contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(CR.CloudError, "^INCOMPLETE_INITIAL_CAPTURE$"):
                CR.collect(workspace, bootstrap=True)
        self.assertFalse((workspace / "checkpoint.enc").exists())

    def test_omitted_scope_output_cannot_look_complete(self):
        extra = dict(REGISTRY["sources"][0], source_id="second-doc", registered_scope_id="second-v1",
                     candidate_scope_id="second-product", document_id="second-private-doc")
        registry = dict(REGISTRY, sources=REGISTRY["sources"] + [extra])
        real_fake = self.synthetic_subprocess()
        def omit_scope(command, **kwargs):
            result = real_fake(command, **kwargs)
            output_dir = Path(command[command.index("--output-dir") + 1])
            for path in (output_dir / "normalized").glob("*.json"):
                if json.loads(path.read_text()).get("candidate_scope_id") == "second-product":
                    path.unlink()
            return result
        workspace = self.root / "omitted"
        with mock.patch.dict(os.environ, {"GTM_SOURCE_REGISTRY": json.dumps(registry)}), mock.patch.object(CR, "github", side_effect=self.inventory([])), mock.patch.object(CR, "tenant_token", return_value=TOKEN), mock.patch.object(CR.subprocess, "run", side_effect=omit_scope), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(CR.main(["collect", "--workspace", str(workspace), "--bootstrap"]), 2)
        self.assertFalse((workspace / "checkpoint.enc").exists())

    def check_bridge(self, failed):
        workspace = self.root / "private"
        output = io.StringIO()
        with mock.patch.object(CR, "github", side_effect=self.inventory([])), mock.patch.object(CR, "tenant_token", return_value=TOKEN), mock.patch.object(CR.subprocess, "run", side_effect=self.synthetic_subprocess(failed)), contextlib.redirect_stdout(output):
            result = CR.main(["collect", "--workspace", str(workspace), "--bootstrap"])
        self.assertEqual(result, 0, output.getvalue())
        self.assertTrue((workspace / "checkpoint.enc").is_file())
        opened = SS.open_bundle((workspace / "checkpoint.enc").read_bytes(), KEY, context=CR.identity(), minimum_sequence=8)
        self.assertEqual(opened["sequence"], 8)
        self.assertTrue(any(name.startswith("reports/") for name in opened["files"]))
        manifests = list((workspace / "safe").glob("*.json"))
        self.assertEqual(len(manifests), 1)
        manifest_text = manifests[0].read_text()
        outcome = json.loads((workspace / "outcome.json").read_text())
        self.assertEqual(outcome["status"], "PARTIAL")
        collection = json.loads((workspace / "snapshot/raw/collection.json").read_text())
        self.assertEqual(collection["sources"][0]["capture_complete"], not failed)
        self.assertFalse(outcome["formal_state_updated"])
        for sensitive in (TOKEN, APP_SECRET, GH_TOKEN, PRIVATE_TEXT, "private-doc-id"):
            self.assertNotIn(sensitive, output.getvalue())
            self.assertNotIn(sensitive, manifest_text)
        for value in opened["files"].values():
            for secret in (TOKEN, APP_SECRET, GH_TOKEN):
                self.assertNotIn(secret.encode(), value)


if __name__ == "__main__":
    unittest.main()
