"""Offline tests: every HTTP call goes to a fake transport. Run with
    python -I -m unittest discover -s scripts/tests -v
No network, no key, no credits."""
import glob
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(HERE)
sys.path.insert(0, SCRIPTS)

from oxen_client import OxenClient, OxenError, Response, SpendBlocked, generation_urls, validate_request  # noqa: E402
import estimate_cost  # noqa: E402
import oxen_tools  # noqa: E402
import run_workflow  # noqa: E402

FAKE_KEY = "test-key-not-real"


class FakeTransport:
    def __init__(self, routes=None):
        self.calls = []
        self.routes = routes or {}

    def __call__(self, method, url, headers, data, timeout):
        self.calls.append({"method": method, "url": url, "headers": headers, "data": data})
        path = url.split("hub.oxen.ai", 1)[-1].split("?")[0]
        for (m, p), handler in self.routes.items():
            if m == method and (p == path or (p.endswith("*") and path.startswith(p[:-1]))):
                status, body = handler(url, data) if callable(handler) else handler
                raw = body if isinstance(body, bytes) else json.dumps(body).encode()
                return Response(status, {}, raw)
        return Response(200, {}, json.dumps({"status": "success", "path": path}).encode())


def client(routes=None, **kw):
    t = FakeTransport(routes)
    c = OxenClient(host="https://hub.oxen.ai", transport=t, author_name="Test", author_email="t@example.com", **kw)
    return c, t


class ClientTests(unittest.TestCase):
    def setUp(self):
        os.environ["OXEN_API_KEY"] = FAKE_KEY
        os.environ.pop("OXEN_ALLOW_SPEND", None)

    def tearDown(self):
        os.environ.pop("OXEN_API_KEY", None)

    def test_bearer_header_and_key_never_logged(self):
        c, t = client()
        c.get_repo("acme", "demo-assets")
        self.assertEqual(t.calls[0]["headers"]["Authorization"], f"Bearer {FAKE_KEY}")
        self.assertNotIn(FAKE_KEY, json.dumps(c.sent))
        self.assertNotIn(FAKE_KEY, t.calls[0]["url"])

    def test_missing_key_refuses_live_call(self):
        os.environ.pop("OXEN_API_KEY")
        c, _ = client()
        with self.assertRaises(RuntimeError):
            c.get_repo("acme", "x")

    def test_paid_calls_blocked_without_approval(self):
        c, t = client()
        for call in (lambda: c.chat("gpt-5-mini", [{"role": "user", "content": "hi"}]),
                     lambda: c.queue_submit("flux-2-pro", "a red cube"),
                     lambda: c.run_fine_tune("ns", "r", "ft1"),
                     lambda: c.create_evaluation("ns", "r", "main", "d.csv", "{q}", "uuid", "out"),
                     lambda: c.deploy_checkpoint("ns", "r", "ft1", 200)):
            with self.assertRaises(SpendBlocked) as ctx:
                call()
            self.assertTrue(ctx.exception.preview["spends"])
        self.assertEqual(t.calls, [])

    def test_paid_call_goes_when_allowed(self):
        c, t = client({("POST", "/api/ai/queue"): (200, {"generations": [{"generation_id": "g1", "status": "queued"}]})}, allow_spend=True)
        out = c.queue_submit("flux-2-pro", "a red cube", num_generations=2, target_repo="demo-assets", target_directory="runs/a")
        self.assertEqual(out["generations"][0]["generation_id"], "g1")
        body = json.loads(t.calls[0]["data"])
        self.assertEqual(body["target_repo"], "demo-assets")
        self.assertEqual(body["num_generations"], 2)

    def test_num_generations_limit(self):
        c, _ = client(allow_spend=True)
        with self.assertRaises(ValueError):
            c.queue_submit("flux-2-pro", "x", num_generations=5)

    def test_dry_run_sends_nothing(self):
        os.environ.pop("OXEN_API_KEY")
        c, t = client(dry_run=True)
        out = c.generate_video("kling-video-v2-6-pro-text-to-video", "a sunrise")
        self.assertTrue(out["dry_run"])
        self.assertEqual(t.calls, [])
        self.assertEqual(c.sent[0]["path"], "/api/ai/videos/generate")

    def test_queue_and_wait_polls_to_terminal(self):
        states = iter(["queued", "processing", "succeeded"])
        routes = {
            ("POST", "/api/ai/queue"): (200, {"generations": [{"generation_id": "g1", "status": "queued"}]}),
            ("GET", "/api/ai/queue/g1"): lambda u, d: (200, {"generation_id": "g1", "status": next(states),
                                                              "videos": [{"url": "https://hub.oxen.ai/v.mp4"}]}),
        }
        c, t = client(routes, allow_spend=True)
        rows = c.queue_and_wait("kling", "x", sleep=lambda s: None)
        self.assertEqual(rows[0]["status"], "succeeded")
        self.assertEqual(generation_urls(rows), ["https://hub.oxen.ai/v.mp4"])
        self.assertEqual(sum(1 for c_ in t.calls if c_["method"] == "GET"), 3)

    def test_upload_is_multipart_with_author(self):
        c, t = client()
        c.upload_files("acme", "demo-assets", "main", "runs/a", [("p.txt", b"hello")], "Add prompt")
        call = t.calls[0]
        self.assertEqual(call["method"], "PUT")
        self.assertTrue(call["url"].endswith("/api/repos/acme/demo-assets/file/main/runs/a"))
        self.assertIn("multipart/form-data", call["headers"]["Content-Type"])
        self.assertIn(b'name="files[]"; filename="p.txt"', call["data"])
        self.assertIn(b"Add prompt", call["data"])
        self.assertIn(b'name="name"', call["data"])

    def test_workspace_commit_uses_author_field(self):
        c, t = client()
        c.workspace_commit("acme", "r", "ws1", "main", "batch")
        body = json.loads(t.calls[0]["data"])
        self.assertEqual(body, {"message": "batch", "author": "Test", "email": "t@example.com"})

    def test_append_rows_downloads_then_uploads(self):
        routes = {("GET", "/api/repos/acme/r/file/main/runs/a/manifest.jsonl"): (200, b'{"file":"a.png"}')}
        c, t = client(routes)
        c.append_rows("acme", "r", "main", "runs/a/manifest.jsonl", [{"file": "b.png"}], "log")
        self.assertEqual([x["method"] for x in t.calls], ["GET", "PUT"])
        self.assertIn(b'{"file":"a.png"}\n{"file": "b.png"}\n', t.calls[1]["data"])

    def test_append_rows_creates_new_manifest_on_404(self):
        routes = {("GET", "/api/repos/acme/r/file/main/m.jsonl"): (404, {"status_message": "not found"})}
        c, t = client(routes)
        c.append_rows("acme", "r", "main", "m.jsonl", [{"x": 1}], "log")
        self.assertEqual(t.calls[-1]["method"], "PUT")

    def test_create_repo_409_is_exists(self):
        c, _ = client({("POST", "/api/repos"): (409, {"status_message": "conflict"})})
        self.assertEqual(c.create_repo("acme", "r")["status"], "exists")

    def test_errors_raise(self):
        c, _ = client({("GET", "/api/repos/acme/missing"): (404, {"status_message": "resource_not_found"})})
        with self.assertRaises(OxenError) as ctx:
            c.get_repo("acme", "missing")
        self.assertEqual(ctx.exception.status, 404)

    def test_branch_with_slash_refused(self):
        c, _ = client()
        with self.assertRaises(ValueError):
            c.create_branch("acme", "r", "feature/x")

    def test_path_segments_are_quoted(self):
        c, t = client()
        c.download_file("acme", "r", "main", "runs/hero faces/a#1.png")
        self.assertIn("/file/main/runs/hero%20faces/a%231.png", t.calls[0]["url"])

    def test_validate_request(self):
        schema = {"type": "object", "required": ["prompt"], "properties": {
            "prompt": {"type": "string"}, "duration": {"type": "string", "enum": ["auto", "5", "10"]},
            "input_images": {"type": "array"}}, "additionalProperties": False}
        self.assertEqual(validate_request(schema, {"prompt": "x", "duration": "5"}), [])
        probs = validate_request(schema, {"duration": 5, "input_image": "u"})
        self.assertTrue(any("missing required field 'prompt'" in p for p in probs))
        self.assertTrue(any("duration" in p for p in probs))
        self.assertTrue(any("unknown field 'input_image'" in p for p in probs))


class ToolTests(unittest.TestCase):
    def test_tools_json_matches_definitions(self):
        # tools.json is generated: python scripts/oxen_tools.py export > scripts/tools.json
        path = os.path.join(SCRIPTS, "tools.json")
        if not os.path.exists(path):
            self.skipTest("tools.json not generated yet")
        with open(path) as fh:
            exported = json.load(fh)
        self.assertEqual(exported, oxen_tools.export_tools())

    def test_tool_definitions_are_well_formed(self):
        for t in oxen_tools.export_tools():
            self.assertRegex(t["name"], r"^[a-zA-Z0-9_-]{1,64}$")
            self.assertEqual(t["input_schema"]["type"], "object")
            for req in t["input_schema"]["required"]:
                self.assertIn(req, t["input_schema"]["properties"], t["name"])

    def test_paid_tools_say_so(self):
        for t in oxen_tools.TOOLS:
            self.assertEqual(t["spends"], "Spends Oxen credits" in t["description"], t["name"])

    def test_every_tool_dry_runs(self):
        os.environ.pop("OXEN_API_KEY", None)
        samples = {
            "oxen_find_models": {"query": "seedance"}, "oxen_get_model": {"model_id": "m"},
            "oxen_chat": {"model": "m", "messages": []}, "oxen_generate": {"model": "m", "prompt": "p"},
            "oxen_generation_status": {"generation_id": "g"}, "oxen_cancel_generation": {"generation_id": "g"},
            "oxen_set_model_awake": {"model_id": "m", "awake": False},
        }
        repo = {"namespace": "acme", "repo": "r"}
        for t in oxen_tools.TOOLS:
            if t["name"] == "oxen_check_request":
                continue  # needs a model read back; covered below
            args = samples.get(t["name"])
            if args is None:
                props = t["input_schema"]["properties"]
                args = {**repo}
                for k in t["input_schema"]["required"]:
                    if k in args:
                        continue
                    typ = props[k].get("type")
                    args[k] = {"array": [], "object": {}, "integer": 1, "boolean": True}.get(typ, "x.jsonl" if k == "path" else "x")
                if t["name"] in ("oxen_upload_files", "oxen_stage_and_commit"):
                    args["paths"] = [__file__]
            c = OxenClient(dry_run=True)
            oxen_tools.call_tool(c, t["name"], args)
            self.assertTrue(c.sent, t["name"])

    def test_check_request_reads_schema(self):
        os.environ["OXEN_API_KEY"] = FAKE_KEY
        routes = {("GET", "/api/ai/models/m"): (200, {"model": {"endpoint": "/ai/queue", "pricing": {"per_second": 0.07},
                                                                 "request_schema": {"required": ["prompt"], "properties": {"prompt": {"type": "string"}}}}})}
        c, _ = client(routes)
        out = oxen_tools.call_tool(c, "oxen_check_request", {"model_id": "m", "body": {}})
        self.assertEqual(out["problems"], ["missing required field 'prompt'"])
        self.assertEqual(out["pricing"], {"per_second": 0.07})
        os.environ.pop("OXEN_API_KEY", None)


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        os.environ.pop("OXEN_API_KEY", None)
        self.specs = {}
        for p in glob.glob(os.path.join(SCRIPTS, "workflows", "*.json")):
            with open(p) as fh:
                self.specs[os.path.basename(p)[:-5]] = json.load(fh)

    def _inputs(self, spec):
        return {k: (v.get("default") if isinstance(v, dict) and "default" in v else f"<{k}>") for k, v in spec["inputs"].items()}

    def spec_step(self, spec, sid):
        return next(s for s in spec["steps"] if s["id"] == sid)

    def test_specs_reference_real_tools_and_phases(self):
        self.assertGreaterEqual(len(self.specs), 6)
        for name, spec in self.specs.items():
            for s in spec["steps"]:
                if s["type"] == "oxen":
                    self.assertIn(s["tool"], oxen_tools.TOOL_INDEX, name)
                self.assertIn(s.get("phase"), {"Ground", "Verify", "Generate", "Version", "Dispose", "Publish"}, (name, s["id"]))

    def test_paid_steps_come_after_an_approval(self):
        for name, spec in self.specs.items():
            ids = [s["id"] for s in spec["steps"]]
            paid = [s for s in spec["steps"] if s["type"] == "oxen" and oxen_tools.TOOL_INDEX[s["tool"]]["spends"]]
            for p in paid:
                before = ids[:ids.index(p["id"])]
                self.assertTrue(any(self.spec_step(spec, i)["type"] == "approval" for i in before), (name, p["id"]))

    def test_stops_at_first_external_step(self):
        spec = self.specs["reference-images"]
        res = run_workflow.run(spec, self._inputs(spec), {})
        self.assertEqual(res["status"], "stopped")
        self.assertEqual(res["stopped_at"], "check_prompt")

    def test_stops_at_approval_then_completes_dry(self):
        spec = self.specs["reference-images"]
        external = {"check_prompt": {"verdict": "agrees", "notes": ""}}
        res = run_workflow.run(spec, self._inputs(spec), external)
        self.assertEqual(res["stopped_at"], "approve_generate")
        res = run_workflow.run(spec, self._inputs(spec), external, approve=["approve_generate"])
        self.assertEqual(res["status"], "completed")
        gen = next(e for e in res["log"] if e["id"] == "generate")
        self.assertTrue(gen["dry_run"])

    def test_live_paid_step_needs_spend_and_approval(self):
        os.environ["OXEN_API_KEY"] = FAKE_KEY
        spec = self.specs["voice-audio"]
        external = {"check_script": {"verdict": "agrees"}}
        c, t = client()
        res = run_workflow.run(spec, self._inputs(spec), external, live=True, approve=["approve_generate"], client=c)
        gen = next(e for e in res["log"] if e["id"] == "generate")
        self.assertTrue(gen["dry_run"])  # no --spend, so not sent
        self.assertFalse(any("/api/ai/" in x["url"] for x in t.calls))
        self.assertTrue(any("/file/main/" in x["url"] for x in t.calls))  # free manifest write did go
        os.environ.pop("OXEN_API_KEY", None)

    def test_templating_keeps_types(self):
        ctx = {"inputs": {"n": 3, "urls": ["a", "b"]}, "steps": {"g": {"urls": ["u1"]}}}
        self.assertEqual(run_workflow.render("{{inputs.n}}", ctx), 3)
        self.assertEqual(run_workflow.render({"x": "{{inputs.urls}}"}, ctx), {"x": ["a", "b"]})
        self.assertEqual(run_workflow.render("first {{steps.g.urls.0}}", ctx), "first u1")


class PublicCatalogTests(unittest.TestCase):
    def setUp(self):
        os.environ.pop("OXEN_API_KEY", None)

    def test_catalog_reads_work_without_key_and_send_no_auth(self):
        routes = {("GET", "/api/ai/models/m"): (200, {"id": "m", "pricing": {"method": "per_image", "cost_per_image": 0.1}})}
        c, t = client(routes)
        self.assertEqual(c.get_model("m")["id"], "m")
        c.search_models("seedance")
        c.list_models()
        for call in t.calls:
            self.assertNotIn("Authorization", call["headers"])

    def test_non_catalog_calls_still_need_key(self):
        c, t = client()
        with self.assertRaises(RuntimeError):
            c.create_repo("acme", "r")
        self.assertEqual(t.calls, [])

    def test_key_still_sent_on_catalog_reads_when_set(self):
        os.environ["OXEN_API_KEY"] = FAKE_KEY
        c, t = client()
        c.get_model("m")
        self.assertEqual(t.calls[0]["headers"]["Authorization"], f"Bearer {FAKE_KEY}")
        os.environ.pop("OXEN_API_KEY", None)


class EstimateCostTests(unittest.TestCase):
    def test_each_pricing_method(self):
        u = estimate_cost.unit_cost
        self.assertAlmostEqual(u({"method": "per_image", "cost_per_image": 0.08}, {"images": 4}), 0.32)
        grid = {"method": "per_image", "cost_per_image": 0.13, "cost_per_image_grid": {"high": {"1K": 0.09, "2K": 0.13}}}
        self.assertAlmostEqual(u(grid, {"images": 2, "quality": "high", "resolution": "1K"}), 0.18)
        video = {"method": "per_video_output_second", "cost_per_second": 0.263,
                 "cost_per_second_by_resolution": {"480p": 0.117, "1080p": 0.647}}
        self.assertAlmostEqual(u(video, {"seconds": 5}), 1.315)
        self.assertAlmostEqual(u(video, {"seconds": 5, "resolution": "480p"}), 0.585)
        kling = {"method": "per_video_output_second", "cost_per_second": 0.07, "cost_per_second_with_audio": 0.14}
        self.assertAlmostEqual(u(kling, {"seconds": 10, "with_audio": True}), 1.4)
        self.assertAlmostEqual(u({"method": "per_character", "cost_per_character": 0.0001}, {"characters": 1000}), 0.1)
        self.assertAlmostEqual(u({"method": "per_audio_output_second", "cost_per_second": 0.003}, {"seconds": 60}), 0.18)
        self.assertAlmostEqual(u({"method": "per_audio_input_second", "cost_per_input_second": 0.0001}, {"input_seconds": 600}), 0.06)
        tok = {"method": "token", "input_cost_per_token": 1e-05, "output_cost_per_token": 5e-05}
        self.assertAlmostEqual(u(tok, {"input_tokens": 1000, "output_tokens": 200}), 0.02)

    def test_bad_usage_is_reported_not_guessed(self):
        video = {"method": "per_video_output_second", "cost_per_second_by_resolution": {"720p": 0.263}}
        with self.assertRaises(estimate_cost.PricingError):
            estimate_cost.unit_cost(video, {"seconds": 5, "resolution": "8k"})
        with self.assertRaises(estimate_cost.PricingError):
            estimate_cost.unit_cost({"method": "per_frame", "x": 1}, {})

    def test_plan_totals_retries_and_budget(self):
        plan = {"budget_per_month": 30, "retries": 2, "items": [
            {"label": "a", "model": "m1", "pricing": {"method": "per_image", "cost_per_image": 0.1}, "per_run": {"images": 4}, "runs_per_month": 10},
            {"label": "b", "model": "m2", "pricing": {"method": "per_character", "cost_per_character": 0.001}, "per_run": {"characters": 1000}, "runs_per_month": 2, "retries": 1},
            {"label": "c", "model": "m3", "pricing": {"method": "mystery"}}]}
        res = estimate_cost.estimate(plan)
        self.assertEqual(res["total_per_month"], 10.0)   # 0.4*2*10 + 1.0*1*2
        self.assertTrue(res["within_budget"])
        self.assertEqual(res["unpriced"], ["c"])

    def test_options_count_once_at_most_expensive(self):
        img = lambda c: {"method": "per_image", "cost_per_image": c}
        plan = {"items": [
            {"model": "a", "option_of": "drafts", "pricing": img(0.1), "per_run": {"images": 1}, "runs_per_month": 10},
            {"model": "b", "option_of": "drafts", "pricing": img(0.3), "per_run": {"images": 1}, "runs_per_month": 10},
            {"model": "c", "pricing": img(0.05), "per_run": {"images": 1}, "runs_per_month": 20}]}
        res = estimate_cost.estimate(plan)
        self.assertEqual(res["total_per_month"], 4.0)   # 3.0 (max option) + 1.0
        self.assertEqual(res["options_counted_at_most_expensive"], ["drafts"])

    def test_fetches_pricing_from_catalog_without_key(self):
        os.environ.pop("OXEN_API_KEY", None)
        routes = {("GET", "/api/ai/models/m1"): (200, {"id": "m1", "pricing": {"method": "per_image", "cost_per_image": 0.05}})}
        c, _ = client(routes)
        res = estimate_cost.estimate({"items": [{"model": "m1", "per_run": {"images": 2}, "runs_per_month": 3}]}, c)
        self.assertEqual(res["total_per_month"], 0.3)


class SkillFilesTests(unittest.TestCase):
    ROOT = os.path.dirname(SCRIPTS)

    def test_skill_frontmatter(self):
        with open(os.path.join(self.ROOT, "SKILL.md")) as fh:
            text = fh.read()
        self.assertTrue(text.startswith("---\n"))
        front = text.split("---\n")[1]
        name = next(l for l in front.splitlines() if l.startswith("name: "))[6:]
        desc = next(l for l in front.splitlines() if l.startswith("description: "))[13:]
        self.assertRegex(name, r"^[a-z0-9-]{1,64}$")
        self.assertLessEqual(len(desc), 1024)

    def test_referenced_files_exist(self):
        with open(os.path.join(self.ROOT, "SKILL.md")) as fh:
            text = fh.read()
        import re
        for rel in set(re.findall(r"`((?:references|scripts)/[\w./-]+\.(?:md|py|json))`", text)):
            self.assertTrue(os.path.exists(os.path.join(self.ROOT, rel)), rel)


if __name__ == "__main__":
    unittest.main()
