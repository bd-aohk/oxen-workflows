---
name: oxen-workflows
description: Design and run custom generative AI workflows on Oxen.ai's API: image, video, audio and chat models, an async generation queue, versioned repos and data frames, fine-tuning and batch evaluations. Use this whenever someone wants to generate, batch-produce, version, fine-tune on or evaluate assets with Oxen, names Oxen, Oxen.ai or hub.oxen.ai, or asks how to build a "custom workflow" for generative content (reference images, turnarounds, video shots, voices, music, copy, structured data, personas, captioned datasets). Also use it to set up an Oxen repo for a project's generated assets, or to gate and merge a batch of generations.
---

# Oxen workflows

Oxen.ai gives you one API for about 230 hosted generation models (image, edit, video, audio, chat, vision), an async queue that writes outputs straight into a versioned repo, data frames you can query and diff, fine-tuning, and batch evaluations. This skill turns that into repeatable, reviewable workflows.

## The chain

Every workflow follows the same five phases. Skip or swap phases to fit the job.

| Phase | What happens |
|---|---|
| Ground | Gather the facts the generation must respect: a style guide, a brief, a character sheet, a dataset. Your own source of truth, in whatever form it lives. |
| Generate | Pick a model, validate the request, then run it through the queue. |
| Verify | Check the output or the prompt against the source of truth (a checklist, a script, a reviewer, or a judge model run as an Oxen evaluation). |
| Version | Outputs land in an Oxen repo. A manifest row records the prompt, model, params, seed and review status. |
| Dispose | A person decides: approve, reject, merge into main, publish. Nothing ships without a yes. |

The loop behind it: the AI proposes, the human disposes.

## Rules that keep it safe

1. **The key stays out of sight.** The client reads `OXEN_API_KEY` from the environment. Never ask for it, print it, or put it in a file, a URL, a manifest or a commit. If it is missing, say so and stop.
2. **Paid calls wait for a yes.** Chat, generation, fine-tune runs, deploys, model wake-ups and evaluations spend Oxen credits. Show the request first (dry run, plus `oxen_check_request` for pricing), get a yes for that call, then send it. The client refuses paid calls unless spending is switched on (`allow_spend=True` or `OXEN_ALLOW_SPEND=1`, or `--spend` plus the step id on the runner).
3. **Dispose is the person's.** Merging into main, sending, posting and publishing wait for their yes. Reading, checking, drafting and committing to a run branch do not.
4. **Label what you invent.** If a prompt adds details your source of truth does not give, list them as extensions in the manifest and tell the person.
5. **Rights.** Clone a real voice or likeness only with that person's consent. Keep private or client material in private repos.

## Set up once per project

Environment (set these yourself): `OXEN_API_KEY`, `OXEN_AUTHOR_NAME`, `OXEN_AUTHOR_EMAIL`, and optionally `OXEN_HOST` for a self-hosted server (which has no auth of its own and needs a gateway).

Repo: one private repo per project, e.g. `<org>/<project>-assets`, created with a README (`oxen_create_repo`) so workspaces have a branch to start from. Point every queued generation at it with `target_namespace`, `target_repo` and `target_directory`, so outputs are versioned the moment they exist.

Suggested layout:

```
runs/<yyyy-mm-dd>-<slug>/            one folder per run; the queue writes outputs here
runs/<...>/manifest.jsonl            one row per asset
references/<subject>/                approved reference assets only
voices/voices.jsonl                  designed voice ids
datasets/                            training and evaluation tables
reviews/                             screening results and sign-offs
```

Branches: one per run or variant (`run-2026-11-03-hero`), no `/` in names. Main holds only approved assets; the merge is the gate.

Manifest row (JSONL; render the `file` column as images with `set_column_render`):

```json
{"file": "runs/2026-11-03-hero/img_01.png", "generation_id": "...", "model": "nano-banana-2",
 "prompt": "...", "params": {"aspect_ratio": "1:1", "seed": 7},
 "source_facts": {"hair": "..."}, "extensions": ["eye colour (not in brief)"],
 "checks": [{"check": "matches brief", "result": "pass"}],
 "review": "pending", "reviewed_by": null}
```

Record the input dataset's commit id in any row built from another dataset, so a run can be reproduced.

## Pick a pattern

Ten patterns cover most jobs. Each is a step-by-step recipe in `references/patterns.md`.

| Pattern | Use it for | Oxen pieces |
|---|---|---|
| P1 Reference images | hero images, turnarounds, product shots, plates | text-to-image, multi-reference edit, queue, manifest |
| P2 Reference-locked video | shots, shorts, social clips | reference-to-video, draft then final, URL pinning, upscale |
| P3 Text batch in a voice | dialogue, posts, menus, listings, clues | chat in JSON mode, data frame on a branch, diff |
| P4 Audio | voiceover, podcasts, songs, effects | voice design, dialogue TTS, music, transcription check |
| P5 Structured data | stats, rules, levels, card text | chat in JSON mode, tables with a basis column, row diff |
| P6 Fine-tune a style or persona | one look across hundreds of assets; a character model | dataset, fine-tune, checkpoints, deploy, sleep |
| P7 Screen and gate a batch | the approval gate | evaluations, data frame diff, mergeability, merge on yes |
| P8 Re-sync on source change | keep generated copies current | SQL on manifests, resync branch |
| P9 Evidence record | audits, reviews, clearances (no generation) | versioned reports and verdict tables, no credits |
| P10 Caption and label | training sets for P6 | evaluation with a vision model |

## Run it

**Where things are.** Every `scripts/...` and `references/...` path in this file is relative to this skill's own folder, not the person's working directory: run the scripts with that folder's full path, and use `python3` where `python` is missing. When you adapt a workflow spec for a job, save the copy and its inputs in the person's project (for example `workflows/`), never inside the skill folder.

**Tools.** `scripts/tools.json` holds 26 tool definitions in Claude tool-use format; `scripts/oxen_tools.py` dispatches them to `scripts/oxen_client.py` (standard library only). Paid tools say "Spends Oxen credits" in their description.

```bash
python scripts/oxen_tools.py list          # names, and which spend
python scripts/oxen_tools.py call oxen_get_model '{"model_id":"bytedance-seedance-2-5-reference-to-video"}' --live
python scripts/oxen_tools.py call oxen_generate '{"model":"nano-banana-2","prompt":"...","target_repo":"..."}'          # dry run: shows the request
python scripts/oxen_tools.py call oxen_generate '{...}' --live --spend      # only after the person's yes
```

**Workflow specs.** `scripts/run_workflow.py` runs a JSON spec of `external`, `oxen`, `approval` and `note` steps with `{{inputs.x}}`, `{{steps.id.path}}` and `{{external.id.path}}` templating. An `external` step is anything outside Oxen: a lookup in your own database, a style-guide check, a human review. The runner cannot make that call itself, so it stops at each one and names what is needed. Do the check, save the result under the step id in an `--external` JSON file, and run again. It stops at every approval step until that id is passed in `--approve`. Dry run unless `--live`; paid steps also need `--spend`.

```bash
python scripts/run_workflow.py scripts/workflows/reference-images.json --inputs in.json
python scripts/run_workflow.py scripts/workflows/reference-images.json --inputs in.json --external checks.json \
    --live --spend --approve approve_generate,generate
```

Worked specs in `scripts/workflows/`:
- `reference-images.json`: P1, reference images from a brief
- `video-shot-from-references.json`: P2, a video shot locked to approved references
- `voice-audio.json`: P4, audio from a checked script
- `style-model-fine-tune.json`: P6, a house-style image model
- `persona-chat-fine-tune.json`: P6, a persona chat model
- `judge-generated-batch.json`: P7, screen and gate a batch

Copy the nearest one for a new job and change the inputs and the external steps.

**Tests.** `python -I -m unittest discover -s scripts/tests` runs the offline tests with a fake transport: no network, no key, no credits.

## Working habits

- Read the model before writing the request: `oxen_get_model` gives `endpoint`, `request_schema` and `pricing`. Field names differ by model (`input_image` vs `input_images`, integer vs string `duration`, `@Image1` vs `@Element1`). Then `oxen_check_request`.
- Use the queue for media. It returns at once; poll images every few seconds and video every 10 to 30 s. Parameters are validated only when the job runs, so a bad one shows up as `failed` with `error_message` and `error_retryable`.
- Start small: one to four generations, review, then scale. Use draft modes where the model has one.
- Output URLs expire after an hour. Keep the `generation_id`; re-sign or pin URLs (`resolve_references`) before chaining an output into the next model.
- Oxen has no 3D mesh generator. Make references on Oxen, build 3D in your own tool, and version the masters and exports in the repo.
- Sleep deployed fine-tunes when a batch ends (`oxen_set_model_awake` false).
- Report what Oxen returned as it returned it: statuses, scores and costs.

## Gaps to know

Full list in `references/oxen-api.md` section 9. The ones that change a workflow:
- Data frame row edits over HTTP are not on the docs pages; the client's `workspace_add_row` is marked UNVERIFIED, and `append_rows` (download, append, upload) is the documented fallback it uses.
- No per-file metadata write: provenance lives in the manifest and in data frame schema metadata.
- Video fine-tunes: the docs disagree on `video_column` vs `image_column`; send what validation asks for.
- The OpenAPI specs could not be read; routes come from the docs pages.

## Reference files

- `references/patterns.md`: the ten patterns step by step
- `references/oxen-api.md`: routes, bodies, model families, fine-tune task table, errors and gotchas
