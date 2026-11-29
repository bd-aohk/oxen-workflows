#!/usr/bin/env python3
"""Tool definitions (JSON Schema) for the Oxen.ai API, plus a dispatcher.

    python oxen_tools.py export                    # print tools.json (Claude tool-use format)
    python oxen_tools.py list                      # names, and which ones spend credits
    python oxen_tools.py call NAME 'JSON'          # dry run: prints the request it would send
    python oxen_tools.py call NAME 'JSON' --live   # sends free calls only
    python oxen_tools.py call NAME 'JSON' --live --spend   # also sends paid calls

The key comes from OXEN_API_KEY in the environment. Paid calls (marked
"spends": true) need --spend, which a person approves call by call.
"""
from __future__ import annotations

import json
import os
import sys
import uuid
from typing import Any, Callable, Dict, List

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from oxen_client import OxenClient, generation_urls, validate_request  # noqa: E402

REPO = {
    "namespace": {"type": "string", "description": "Oxen user or org that owns the repo"},
    "repo": {"type": "string", "description": "Repository name"},
}
BRANCH = {"type": "string", "description": "Branch name (no '/')", "default": "main"}
SPEND_NOTE = " Spends Oxen credits: run it only after the person has approved this call."


def _obj(props: Dict[str, Any], required: List[str]) -> Dict[str, Any]:
    return {"type": "object", "properties": props, "required": required, "additionalProperties": False}


TOOLS: List[Dict[str, Any]] = [
    # ---------------- models and inference
    {
        "name": "oxen_find_models",
        "description": "Search Oxen's model catalog (about 230 hosted models plus your fine-tunes). Use before any generation to pick a model id by task: text-to-image, image edit, text/image/reference-to-video, video edit, upscale, TTS, music, sound effects, chat or vision.",
        "input_schema": _obj({
            "query": {"type": "string", "description": "Free-text search, e.g. 'reference-to-video' or 'seedance'"},
            "developer_name": {"type": "string"},
            "action": {"type": "string", "description": "Catalog action filter, as the hub names it"},
        }, []),
        "spends": False,
    },
    {
        "name": "oxen_get_model",
        "description": "Read one model: its endpoint (which route to call), input/output capabilities, request_schema (the exact parameters it takes) and pricing. Read it before writing a generation request; parameter names differ by model (input_image vs input_images, integer vs string duration).",
        "input_schema": _obj({"model_id": {"type": "string"}}, ["model_id"]),
        "spends": False,
    },
    {
        "name": "oxen_check_request",
        "description": "Validate a generation request body against the model's request_schema and return its pricing, without sending it. The async queue only validates at run time, so run this first.",
        "input_schema": _obj({
            "model_id": {"type": "string"},
            "body": {"type": "object", "description": "The parameters you plan to send (prompt, duration, input_image...)"},
        }, ["model_id", "body"]),
        "spends": False,
    },
    {
        "name": "oxen_chat",
        "description": "OpenAI-compatible chat completion on Oxen (text, vision via image_url/video_url/audio_url/file parts, tools, JSON mode). Use for drafting prompts, shot lists, copy and structured data, for captioning references, and for calling a fine-tuned 'oxen:' model." + SPEND_NOTE,
        "input_schema": _obj({
            "model": {"type": "string"},
            "messages": {"type": "array", "items": {"type": "object"}, "description": "OpenAI-format messages"},
            "max_tokens": {"type": "integer"},
            "temperature": {"type": "number"},
            "response_format": {"type": "object", "description": "e.g. {\"type\": \"json_object\"}"},
        }, ["model", "messages"]),
        "spends": True,
    },
    {
        "name": "oxen_generate",
        "description": "Generate images, video or audio through Oxen's async queue and, by default, wait for the result. Outputs are written straight into the Oxen repo you name (target_namespace/target_repo/target_directory), so they are versioned from the start. Chain steps by passing an output URL into the next call's input_image/input_video. Result URLs expire after an hour; keep the generation_id." + SPEND_NOTE,
        "input_schema": _obj({
            "model": {"type": "string"},
            "prompt": {"type": "string"},
            "params": {"type": "object", "description": "Model-specific fields from request_schema: aspect_ratio, duration, seed, input_image(s), input_video(s), input_audios, multi_prompt, generate_audio, resolution, voice, output_format..."},
            "num_generations": {"type": "integer", "minimum": 1, "maximum": 4, "default": 1},
            "target_namespace": {"type": "string", "description": "Who stores and pays (user or org)"},
            "target_repo": {"type": "string", "description": "Repo to write outputs into (default 'playground')"},
            "target_directory": {"type": "string", "description": "Folder in that repo, e.g. runs/2026-11-03-hero-images"},
            "workbench_session_id": {"type": "string"},
            "wait": {"type": "boolean", "default": True, "description": "Poll until every generation is terminal"},
        }, ["model"]),
        "spends": True,
    },
    {
        "name": "oxen_generation_status",
        "description": "Status of one queued generation (queued, processing, succeeded, failed, cancelled), with fresh output URLs or the error, its source and whether it is retryable.",
        "input_schema": _obj({"generation_id": {"type": "string"}}, ["generation_id"]),
        "spends": False,
    },
    {
        "name": "oxen_cancel_generation",
        "description": "Cancel a queued or processing generation.",
        "input_schema": _obj({"generation_id": {"type": "string"}}, ["generation_id"]),
        "spends": False,
    },
    # ---------------- repositories and versioning
    {
        "name": "oxen_create_repo",
        "description": "Create an Oxen repo for a project's generated assets (private by default, with a README so workspaces have a branch to start from). Returns status 'exists' if it is already there.",
        "input_schema": _obj({**REPO, "description": {"type": "string"}, "is_public": {"type": "boolean", "default": False},
                              "readme": {"type": "string", "default": "# Generated assets\n"}}, ["namespace", "repo"]),
        "spends": False,
    },
    {
        "name": "oxen_create_branch",
        "description": "Create a branch for one experiment, prompt variant or model run (idempotent). Merge the winner later with oxen_merge.",
        "input_schema": _obj({**REPO, "new_name": {"type": "string"}, "from_name": BRANCH}, ["namespace", "repo", "new_name"]),
        "spends": False,
    },
    {
        "name": "oxen_upload_files",
        "description": "Upload local files to a branch and commit them in one call (prompts, 3D proxies, exports, briefs, evidence files).",
        "input_schema": _obj({**REPO, "branch": BRANCH, "dst_dir": {"type": "string"},
                              "paths": {"type": "array", "items": {"type": "string"}}, "message": {"type": "string"}},
                             ["namespace", "repo", "paths", "message"]),
        "spends": False,
    },
    {
        "name": "oxen_stage_and_commit",
        "description": "Stage many local files in a workspace and commit them as one commit; optionally mark a manifest column to render as images on the hub. Use for batches.",
        "input_schema": _obj({**REPO, "branch": BRANCH, "dst_dir": {"type": "string"},
                              "paths": {"type": "array", "items": {"type": "string"}}, "message": {"type": "string"},
                              "render": {"type": "object", "description": "{\"path\": \"runs/x/manifest.csv\", \"column\": \"file\", \"func\": \"image\"}"}},
                             ["namespace", "repo", "dst_dir", "paths", "message"]),
        "spends": False,
    },
    {
        "name": "oxen_import_url",
        "description": "Have Oxen download a URL (for example a generation's output) into the repo and commit it.",
        "input_schema": _obj({**REPO, "branch": BRANCH, "dst_dir": {"type": "string"}, "download_url": {"type": "string"},
                              "filename": {"type": "string"}, "message": {"type": "string"}},
                             ["namespace", "repo", "dst_dir", "download_url"]),
        "spends": False,
    },
    {
        "name": "oxen_append_manifest",
        "description": "Append provenance rows to a JSONL manifest and commit: one row per generated asset with its prompt, model, params, seed, generation_id, file path, the source facts it rests on, check results, labeled extensions and review status.",
        "input_schema": _obj({**REPO, "branch": BRANCH, "path": {"type": "string", "description": "e.g. runs/2026-11-03-hero/manifest.jsonl"},
                              "rows": {"type": "array", "items": {"type": "object"}}, "message": {"type": "string"}},
                             ["namespace", "repo", "path", "rows", "message"]),
        "spends": False,
    },
    {
        "name": "oxen_list_dir",
        "description": "List files in a repo folder at a branch or commit.",
        "input_schema": _obj({**REPO, "revision": BRANCH, "path": {"type": "string", "default": ""},
                              "page": {"type": "integer"}, "page_size": {"type": "integer"}}, ["namespace", "repo"]),
        "spends": False,
    },
    {
        "name": "oxen_query_data_frame",
        "description": "Read or query a committed CSV/JSONL/Parquet file server-side: paginate, filter, or run SQL where the table is called df (e.g. SELECT * FROM df WHERE review = 'pending').",
        "input_schema": _obj({**REPO, "revision": BRANCH, "path": {"type": "string"}, "sql": {"type": "string"},
                              "page": {"type": "integer"}, "page_size": {"type": "integer"}}, ["namespace", "repo", "path"]),
        "spends": False,
    },
    {
        "name": "oxen_compare",
        "description": "What changed between two revisions: the changed files with counts, or one file's diff when path is given.",
        "input_schema": _obj({**REPO, "base": {"type": "string"}, "head": {"type": "string"}, "path": {"type": "string"}},
                             ["namespace", "repo", "base", "head"]),
        "spends": False,
    },
    {
        "name": "oxen_compare_data_frames",
        "description": "Row-level diff of a data frame between two revisions, matched on key columns: compare two runs' outputs or scores.",
        "input_schema": _obj({**REPO, "path": {"type": "string"}, "base": {"type": "string"}, "head": {"type": "string"},
                              "keys": {"type": "array", "items": {"type": "string"}},
                              "compare": {"type": "array", "items": {"type": "string"}}},
                             ["namespace", "repo", "path", "base", "head", "keys", "compare"]),
        "spends": False,
    },
    {
        "name": "oxen_merge",
        "description": "Check whether head merges cleanly into base, or merge it. Merging into a shared branch is the Dispose step: set check_only false only on the person's yes.",
        "input_schema": _obj({**REPO, "base": {"type": "string"}, "head": {"type": "string"},
                              "check_only": {"type": "boolean", "default": True}}, ["namespace", "repo", "base", "head"]),
        "spends": False,
    },
    # ---------------- fine-tuning
    {
        "name": "oxen_create_fine_tune",
        "description": "Create (not start) a fine-tune from a committed dataset. script_type and its columns: text_generation (question_column, answer_column), text_chat_messages (messages_column), image_generation (image_column, caption_column), image_editing (control_image_column, image_column, caption_column), multi_image_editing (control_image_columns, image_column, caption_column), image_to_text (image_columns, question_column, answer_column), image_to_video and text_to_video (caption_column plus video_column and/or image_column).",
        "input_schema": _obj({**REPO, "resource": {"type": "string", "description": "<branch>/<path to parquet|csv|jsonl>"},
                              "base_model": {"type": "string"},
                              "script_type": {"type": "string", "enum": ["text_generation", "text_chat_messages", "image_generation", "image_editing",
                                                                          "multi_image_editing", "image_to_text", "image_to_video", "text_to_video"]},
                              "training_params": {"type": "object", "description": "Column mappings plus hyperparameters (steps, epochs, learning_rate, lora_rank, samples, sample_every...)"}},
                             ["namespace", "repo", "resource", "base_model", "script_type", "training_params"]),
        "spends": False,
    },
    {
        "name": "oxen_run_fine_tune",
        "description": "Start a created fine-tune. Billed for GPU time while it runs; stop it early when samples look right." + SPEND_NOTE,
        "input_schema": _obj({**REPO, "fine_tune_id": {"type": "string"}}, ["namespace", "repo", "fine_tune_id"]),
        "spends": True,
    },
    {
        "name": "oxen_fine_tune_status",
        "description": "A fine-tune's status, current step, sample outputs, credits used and errors, with its checkpoints (loss per step, inference samples).",
        "input_schema": _obj({**REPO, "fine_tune_id": {"type": "string"}, "include_checkpoints": {"type": "boolean", "default": True}},
                             ["namespace", "repo", "fine_tune_id"]),
        "spends": False,
    },
    {
        "name": "oxen_stop_fine_tune",
        "description": "Stop a running or queued fine-tune.",
        "input_schema": _obj({**REPO, "fine_tune_id": {"type": "string"}}, ["namespace", "repo", "fine_tune_id"]),
        "spends": False,
    },
    {
        "name": "oxen_deploy_checkpoint",
        "description": "Deploy one checkpoint as a callable model (fast or normal). Ready in about 2 to 5 minutes; deployed models bill while awake." + SPEND_NOTE,
        "input_schema": _obj({**REPO, "fine_tune_id": {"type": "string"}, "step": {"type": "integer"},
                              "deployment_type": {"type": "string", "enum": ["fast", "normal"], "default": "normal"}},
                             ["namespace", "repo", "fine_tune_id", "step"]),
        "spends": True,
    },
    {
        "name": "oxen_set_model_awake",
        "description": "Wake (activate) or sleep (deactivate) a deployed custom model. Sleep it when a run ends so it stops billing." + SPEND_NOTE,
        "input_schema": _obj({"model_id": {"type": "string"}, "awake": {"type": "boolean"}}, ["model_id", "awake"]),
        "spends": True,
    },
    # ---------------- evaluations
    {
        "name": "oxen_run_evaluation",
        "description": "Run a model over every row (or a sample) of a repo dataset with a prompt template that fills {column} placeholders, writing outputs to target_column and committing the results. Use to caption or label training data, to score a fine-tune against the base model, or to have a judge model grade generated assets." + SPEND_NOTE,
        "input_schema": _obj({**REPO, "revision": BRANCH, "path": {"type": "string"}, "prompt": {"type": "string"},
                              "model_id": {"type": "string", "description": "The model's uuid, not its oxen: slug"},
                              "target_column": {"type": "string"}, "input_type": {"type": "string", "default": "text"},
                              "output_type": {"type": "string", "default": "text"}, "is_sample": {"type": "boolean"},
                              "sample_count": {"type": "integer"}, "target_branch": {"type": "string"}, "target_path": {"type": "string"},
                              "name": {"type": "string"}},
                             ["namespace", "repo", "path", "prompt", "model_id", "target_column"]),
        "spends": True,
    },
    {
        "name": "oxen_evaluation_status",
        "description": "Status and progress (processed/total) of an evaluation, and where its results were committed.",
        "input_schema": _obj({**REPO, "evaluation_id": {"type": "string"}}, ["namespace", "repo", "evaluation_id"]),
        "spends": False,
    },
]

TOOL_INDEX = {t["name"]: t for t in TOOLS}


def _r(a: Dict[str, Any]) -> tuple:
    return a["namespace"], a["repo"]


def _generate(c: OxenClient, a: Dict[str, Any]) -> Any:
    opts = dict(a.get("params") or {})
    for key in ("num_generations", "target_namespace", "target_repo", "target_directory", "workbench_session_id"):
        if a.get(key) is not None:
            opts[key] = a[key]
    if a.get("wait", True):
        rows = c.queue_and_wait(a["model"], a.get("prompt"), interval=10.0 if "video" in a["model"] else 3.0, **opts)
        return {"generations": rows, "urls": generation_urls(rows)}
    return c.queue_submit(a["model"], a.get("prompt"), **opts)


def _check(c: OxenClient, a: Dict[str, Any]) -> Any:
    obj = c.get_model(a["model_id"])
    model = obj.get("model", obj) if isinstance(obj, dict) else {}
    schema = model.get("request_schema") or {}
    return {"problems": validate_request(schema, a["body"]) if schema else ["model has no request_schema to check against"],
            "endpoint": model.get("endpoint"), "pricing": model.get("pricing")}


def _stage(c: OxenClient, a: Dict[str, Any]) -> Any:
    ns, repo = _r(a)
    branch = a.get("branch", "main")
    ws = str(uuid.uuid4())
    c.workspace_get_or_create(ns, repo, branch, ws)
    c.workspace_add_files(ns, repo, ws, a["dst_dir"], a["paths"])
    if a.get("render"):
        r = a["render"]
        c.set_column_render(ns, repo, ws, r["path"], r["column"], r.get("func", "image"))
    return c.workspace_commit(ns, repo, ws, branch, a["message"])


def _ft_status(c: OxenClient, a: Dict[str, Any]) -> Any:
    ns, repo = _r(a)
    out = {"fine_tune": c.get_fine_tune(ns, repo, a["fine_tune_id"])}
    if a.get("include_checkpoints", True):
        out["checkpoints"] = c.fine_tune_checkpoints(ns, repo, a["fine_tune_id"])
    return out


def _eval(c: OxenClient, a: Dict[str, Any]) -> Any:
    ns, repo = _r(a)
    keys = ("is_sample", "sample_count", "target_branch", "target_path", "name")
    opts = {k: a[k] for k in keys if k in a}
    return c.create_evaluation(ns, repo, a.get("revision", "main"), a["path"], a["prompt"], a["model_id"], a["target_column"],
                               a.get("input_type", "text"), a.get("output_type", "text"), **opts)


HANDLERS: Dict[str, Callable[[OxenClient, Dict[str, Any]], Any]] = {
    "oxen_find_models": lambda c, a: c.search_models(a["query"], **{k: v for k, v in a.items() if k != "query"}) if a.get("query") else c.list_models(**a),
    "oxen_get_model": lambda c, a: c.get_model(a["model_id"]),
    "oxen_check_request": _check,
    "oxen_chat": lambda c, a: c.chat(a["model"], a["messages"], **{k: v for k, v in a.items() if k not in ("model", "messages")}),
    "oxen_generate": _generate,
    "oxen_generation_status": lambda c, a: c.queue_get(a["generation_id"]),
    "oxen_cancel_generation": lambda c, a: c.queue_cancel(a["generation_id"]),
    "oxen_create_repo": lambda c, a: c.create_repo(a["namespace"], a["repo"], a.get("description", ""), a.get("is_public", False), a.get("readme", "# Generated assets\n")),
    "oxen_create_branch": lambda c, a: c.create_branch(*_r(a), a["new_name"], a.get("from_name", "main")),
    "oxen_upload_files": lambda c, a: c.upload_files(*_r(a), a.get("branch", "main"), a.get("dst_dir", ""), a["paths"], a["message"]),
    "oxen_stage_and_commit": _stage,
    "oxen_import_url": lambda c, a: c.import_url(*_r(a), a.get("branch", "main"), a["dst_dir"], a["download_url"], a.get("filename"), a.get("message", "Import generation")),
    "oxen_append_manifest": lambda c, a: c.append_rows(*_r(a), a.get("branch", "main"), a["path"], a["rows"], a["message"]),
    "oxen_list_dir": lambda c, a: c.list_dir(*_r(a), a.get("revision", "main"), a.get("path", ""), page=a.get("page"), page_size=a.get("page_size")),
    "oxen_query_data_frame": lambda c, a: c.query_data_frame(*_r(a), a.get("revision", "main"), a["path"], sql=a.get("sql"), page=a.get("page"), page_size=a.get("page_size")),
    "oxen_compare": lambda c, a: c.compare_file(*_r(a), a["base"], a["head"], a["path"]) if a.get("path") else c.compare_entries(*_r(a), a["base"], a["head"]),
    "oxen_compare_data_frames": lambda c, a: c.compare_data_frames(*_r(a), a["path"], a["base"], a["head"], a["keys"], a["compare"]),
    "oxen_merge": lambda c, a: c.mergeable(*_r(a), a["base"], a["head"]) if a.get("check_only", True) else c.merge(*_r(a), a["base"], a["head"]),
    "oxen_create_fine_tune": lambda c, a: c.create_fine_tune(*_r(a), a["resource"], a["base_model"], a["script_type"], a["training_params"]),
    "oxen_run_fine_tune": lambda c, a: c.run_fine_tune(*_r(a), a["fine_tune_id"]),
    "oxen_fine_tune_status": _ft_status,
    "oxen_stop_fine_tune": lambda c, a: c.stop_fine_tune(*_r(a), a["fine_tune_id"]),
    "oxen_deploy_checkpoint": lambda c, a: c.deploy_checkpoint(*_r(a), a["fine_tune_id"], a["step"], a.get("deployment_type", "normal")),
    "oxen_set_model_awake": lambda c, a: c.activate_model(a["model_id"]) if a["awake"] else c.deactivate_model(a["model_id"]),
    "oxen_run_evaluation": _eval,
    "oxen_evaluation_status": lambda c, a: c.get_evaluation(*_r(a), a["evaluation_id"]),
}

assert set(HANDLERS) == set(TOOL_INDEX), set(HANDLERS) ^ set(TOOL_INDEX)


def call_tool(client: OxenClient, name: str, args: Dict[str, Any]) -> Any:
    if name not in HANDLERS:
        raise KeyError(f"unknown tool {name}")
    return HANDLERS[name](client, args)


def export_tools(include_spends_flag: bool = False) -> List[Dict[str, Any]]:
    """Claude tool-use definitions. The 'spends' flag is not part of that format, so
    it is dropped unless asked for; the description already says it."""
    out = []
    for t in TOOLS:
        d = {k: v for k, v in t.items() if k != "spends" or include_spends_flag}
        out.append(d)
    return out


def main(argv: List[str]) -> int:
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    cmd = argv[0]
    if cmd == "export":
        print(json.dumps(export_tools(include_spends_flag="--with-spends" in argv), indent=2))
        return 0
    if cmd == "list":
        for t in TOOLS:
            print(f"{t['name']:28} {'SPENDS' if t['spends'] else ''}")
        return 0
    if cmd == "call":
        name, args = argv[1], json.loads(argv[2]) if len(argv) > 2 else {}
        live = "--live" in argv
        client = OxenClient(dry_run=not live, allow_spend=live and "--spend" in argv)
        result = call_tool(client, name, args)
        print(json.dumps(result if not client.dry_run else {"would_send": client.sent}, indent=2, default=str))
        return 0
    print(f"unknown command {cmd}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
