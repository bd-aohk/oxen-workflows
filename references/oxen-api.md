# Oxen.ai API cheatsheet

Read from docs.oxen.ai on 2026-11-03. Every route below has a matching method in `scripts/oxen_client.py` and, where a workflow needs it, a tool in `scripts/tools.json`. "UNVERIFIED" means the docs pages did not show the route; check it against a live server first.

## Contents
1. Auth and base URLs
2. Picking a model
3. Inference routes (chat, image, edit, video, audio)
4. Async queue (the default for media)
5. Repositories and versioning
6. Data frames (manifests, SQL, diffs)
7. Fine-tuning and deploy
8. Evaluations (batch inference)
9. Errors, limits, gotchas

## 1. Auth and base URLs
- Header on every call: `Authorization: Bearer $OXEN_API_KEY`. Keep the key in your own environment. Never paste it into chat, print it or write it to a file.
- Public without a key (checked 2026-11-29): `GET /api/ai/models`, `/api/ai/models/search`, `/api/ai/models/{id}`, including `pricing` and `request_schema`. Everything else needs the key.
- Hub: `https://hub.oxen.ai`. AI routes: `/api/ai/...`. Repo routes: `/api/repos/{namespace}/{repo}/...`. OpenAI SDK base URL: `https://hub.oxen.ai/api/ai`.
- Self-hosted oxen-server (`http://<host>:3000`) has no auth of its own; it needs a gateway.
- Identity for commits: the client reads `OXEN_AUTHOR_NAME` and `OXEN_AUTHOR_EMAIL`.

## 2. Picking a model
- Search: `GET /api/ai/models/search?search=...`, `GET /api/ai/models` (filters developer_name, provider_name, action), `GET /api/ai/models/featured`.
- Read before you send: `GET /api/ai/models/{id}` gives `endpoint` (which route), `capabilities.input/output`, `request_schema` (the exact params), `pricing`, `context_length`. Parameter names differ by model, so always read it. `oxen_check_request` does this and validates a body.
- Ids follow `<vendor>-<family>-<version>-<task>`, e.g. `bytedance-seedance-2-5-reference-to-video`.

Model families seen in the catalog (confirm with `GET /api/ai/models/{id}`; the catalog changes):

| Need | Families on Oxen |
|---|---|
| Text-to-image | nano-banana-2 / nano-banana-pro (Google), flux-2-pro/dev/klein (BFL), gpt-image-2, seedream-5, qwen-image-3, ideogram-v4-5, krea-3, z-image-turbo |
| Image edit / multi-reference edit | nano-banana-2-edit, flux-kontext-dev, qwen-image-edit-2511 / -max, gpt-image-2-edit, ideogram-v4-5-edit, xai-grok-imagine-image-edit |
| Image repair and upscale | flux-erase, flux-deblur, flux-image-upscaler, topazlabs-bloom / wonder / image-upscale; segmentation sam-3-image |
| Text-to-video / image-to-video | kling v2.6 pro, kling o3 pro, seedance 2.0 / 2.5, wan v2.7 / v3, google-veo-3, minimax-h3, luma-ray-v3-2, ltx-2-3 / 2-5, happyhorse |
| Reference-to-video (keep subjects consistent) | seedance-2-x-reference-to-video (@Image1, @Video1, @Audio1), kling-video-o3-pro-reference-to-video (@Element1), wan-v2-7-reference-to-video, minimax-h3-max-reference-to-video |
| Video edit / reframe / extend | kling-video-o3-pro-video-to-video-edit, wan-v2-7-edit-video, flux-video-edit, ltx-2-3-retake / -reframe / -extend, luma-ray-v3-2-reframe |
| Motion and control | kling-video-v3-pro-motion-control, ltx-2-3-pro IC-LoRA union control, bytedance-depth-anything-video, sam-3-video |
| Video upscale | topazlabs starlight 2.5 / 2.6, hyperion, proteus, iris (faces), flux-video-upscaler |
| Avatars | bytedance-omnihuman-2-0 |
| Speech, dialogue, voices | elevenlabs-eleven-v4 / -turbo / -dialogue, voice-design, voice-clone, voice-changer, dubbing, fish-audio-drama-3, bytedance-seed-audio-1-0 |
| Music and effects | elevenlabs-music-v2-5 (+ -composition), elevenlabs-sound-effects-v2 |
| Speech-to-text | elevenlabs-scribe-v2 |
| Chat / vision / reasoning | Claude, GPT, Gemini, Qwen3-VL, Llama, Mistral/Pixtral, DeepSeek, GLM, Kimi; Perplexity sonar for web-grounded answers |

Not on Oxen: 3D mesh or world generation. Make reference images on Oxen, build 3D in your own tool (Blender, for example), and version the masters and exports (.blend, GLB, FBX, USD) in the repo.

## 3. Inference routes
| Route | Body | Returns |
|---|---|---|
| `POST /api/ai/chat/completions` | OpenAI format: model, messages, max_tokens, temperature, stream, tools, tool_choice, response_format, reasoning_effort | choices[0].message.content, usage |
| Vision/audio/PDF via chat | content parts `image_url`, `video_url`, `audio_url` (20 MB), `file` (PDF 24 MB). Media before text; URLs must be public | same |
| `POST /api/ai/images/generate` | model, prompt, aspect_ratio, seed, num_inference_steps, n, size, response_format (url or b64_json), target_namespace | images[{url, revised_prompt?}] (5 to 30 s) |
| `POST /api/ai/images/edit` | model, prompt, input_image (url or [urls]); OpenAPI page says image (+ mask) | images[] |
| `POST /api/ai/videos/generate` | model, prompt or multi_prompt[{prompt,duration}], duration, aspect_ratio, input_image, input_video, generate_audio, draft, draft_task_id + model fields (elements, start_image_url, tail_image_url, negative_prompt, input_images, input_videos, input_audios, resolution) | videos[{url, draft_task_id?}] (1 to 15 min: use the queue) |
| `POST /api/ai/audio/generate` | model, prompt, voice, audio_urls, image_url, output_format (wav, mp3, pcm, ogg_opus), sample_rate, speed, pitch, volume | audios[{url}] |
| Fine-tuned models | address as `oxen:<name>` on the route its Model `endpoint` names | |

Prompt reference syntax: `@Image1`, `@Element1` (Kling); `@Image1`, `@Video1`, `@Audio1` (Seedance). 1-based, in array order.

Seedance 2.5 draft mode: generate a cheap draft (`draft: true`, billed as 480p), review it, then finalize with `draft_task_id` (billed as 1080p, or 4k). Use it whenever a person reviews before the full render.

## 4. Async queue (default for image, video and audio)
1. `POST /api/ai/queue` with model + model params + `num_generations` (1 to 4) + `target_namespace`, `target_repo` (default "playground"), `target_directory`, optional `workbench_session_id`. Returns `{generations:[{generation_id, status:"queued"}]}`. Credit is checked here (402 insufficient_credits counts pending jobs). Params are validated only at run time.
2. Poll `GET /api/ai/queue/{id}`: queued, processing, then succeeded, failed or cancelled. Images every 2 to 5 s, video every 10 to 30 s. Or listen to SSE `GET /api/events` for `media_generation_completed` (subscribe first; no replay).
3. On success read `images[]`, `videos[]`, `audios[]`, `texts[]` (prefer these to legacy `result_url`). On failure read `error_message`, `error_source` (user, provider_policy, provider, oxen), `error_retryable`.
4. `DELETE /api/ai/queue/{id}` cancels; `POST /api/ai/queue/{id}/retry` retries (409 if it already succeeded).
5. Cost and history: `GET /api/ai/generations` (page, page_size, per-row cost), `GET /api/ai/generations/{id}`.

Outputs land in the Oxen repo `target_namespace/target_repo/target_directory`. Point that at your project's asset repo and a run folder, and every output is versioned the moment it exists. Signed URLs expire after an hour: keep the generation_id, re-GET it, or `POST /api/repos/{ns}/{repo}/workbench/references/resolve {urls}` (up to 100) for `resolved_url` / commit-`pinned_url` before chaining into the next step.

Workbench sessions (`/api/repos/{ns}/{repo}/workbench/sessions`) group a run's generations and carry up to 1 MB of JSON (labels, workflow state). History: `GET /workbench/history?filter[workbench_session_id]=`.

## 5. Repositories and versioning
| Job | Call |
|---|---|
| Create repo | `POST /api/repos {namespace, name, description, is_public, files?, user?}`; 409 = exists. Add a README so workspaces have a branch |
| Branch per run or variant | `POST /branches {new_name, from_name}` (idempotent). No `/` in names |
| One-shot upload + commit | `PUT /file/{branch}/{dir}` multipart `files[]`, `message`, `name`, `email` |
| Save a URL into the repo | `POST /import/{branch}/{dir} {download_url, filename, message, name, email}` (one commit per call) |
| Many files, one commit | `PUT /workspaces/get_or_create {branch_name, workspace_id}`; `POST /workspaces/{id}/files/{dir}` (multipart `file` per file); `POST /workspaces/{id}/merge/{branch} {message, author, email}`. 409 = the branch moved under a staged file: new workspace, re-stage |
| Large files | `POST /versions/uploads {hash (XXH3-128), size, destination{workspace_id, path}}`, then `PUT /versions/uploads/{upload_id}/parts/{n}` until completed |
| Read | `GET /file/{rev}/{path}` (width, height for thumbnails; thumbnail=true&timestamp=1.5 for a video frame); `GET /dir/{rev}/{path}`; `GET /metadata/{rev}/{path}` |
| History | `GET /branches/{b}/versions/{path}`, `GET /commits/history/{rev}/{path}` |
| Diff | `GET /compare/{base}..{head}/entries`, `/file/{path}`, `/tree`, `/commits` (three dots = from merge base) |
| Merge | `GET /merge/{base}..{head}` (is_mergeable, conflicts), `POST /merge/{base}..{head} {name, email}` |
| Catalog a folder | `POST /data_frames/from_directory/{branch}/{dir} {output_path, recursive, commit_message, user_name, user_email}` |
| Export | `GET /export/download/{rev}/{dir}` (zip) |

## 6. Data frames
- Read and query a committed CSV, TSV, JSONL or Parquet: `GET /data_frames/{rev}/{path}` with query params page, page_size, columns, filter, `sql` (table name `df`), sort_by, reverse, randomize, take.
- Row diff between two revisions: `POST /compare/data_frames {compare_id, left{path,version}, right{path,version}, keys, compare, display}` then `GET /compare/data_frames/{id}/diff`. Pass stable keys (file path or asset id), or a changed row reads as removed plus added.
- Render a column as images, links or markdown on the hub: `POST /workspaces/{id}/data_frames/columns/schema/metadata/{path} {"column_name":"file","metadata":{"_oxen":{"render":{"func":"image"}}}}`, then commit the workspace.
- Run-level provenance: `PUT /workspaces/{id}/data_frames/schema/{path} {"metadata":{...}}`. Both metadata writes replace what is there: read, merge, write. `_oxen` is reserved.
- Row edits in a workspace (UNVERIFIED over HTTP; the Python `DataFrame` class does insert_row, update_row, delete_row, query, commit): `PUT /workspaces/{id}/data_frames/resource/{path} {"is_indexed":true}`, `POST /workspaces/{id}/data_frames/rows/resource/{path} {"data":{...}}`. Documented fallback used by `append_rows`: download the JSONL, append, upload and commit.

## 7. Fine-tuning and deploy
1. Commit media plus a table (Parquet preferred) whose media columns hold repo-relative paths.
2. `POST /api/repos/{ns}/{repo}/fine_tunes {resource:"<branch>/<path>", base_model, script_type, training_params}` (201). Free.
3. `POST /fine_tunes/{id}/actions/run` (billed GPU time). Optional `/tokenize` first for text.
4. Poll `GET /fine_tunes/{id}` about every 30 s: status (created, tokenizing, enqueued, running, completed, errored, stopped, deployed), current_step, sample_outputs[].url, queue_position, credits_used, error. Also `/logs`, `/train_status`, `/checkpoints` (metrics.loss and inference_samples per step). Stop early with `/actions/stop`.
5. Deploy a checkpoint: `POST /fine_tunes/{id}/checkpoints/{step}/deploy {"deployment_type":"fast"|"normal"}`. Ready in 2 to 5 minutes. Whole-job `POST /fine_tunes/{id}/deploy` appears only in tutorials.
6. Wake and sleep: `POST /api/ai/models/{id}/activate` and `/deactivate`. Sleep it when a batch ends; deployed models bill while awake.
7. Weights land on a model branch in the same repo (`checkpoints.branch`).

| script_type | Required columns | Base models in the docs |
|---|---|---|
| text_generation | question_column, answer_column | Llama 3.1/3.2 Instruct, gpt-oss-20b, Qwen3 0.6B to 4B |
| text_chat_messages | messages_column (list of {role, content}) | gpt-oss-20b, Llama 3.1 8B, Llama 4 Scout, Llama 3.2 3B, Qwen3 |
| image_generation | image_column, caption_column (steps 2000) | Qwen-Image, FLUX.1-dev, FLUX.2-dev, Z-Image-Turbo |
| image_editing | control_image_column, image_column, caption_column (steps 3000) | Qwen-Image-Edit, FLUX.1-Kontext-dev |
| multi_image_editing | control_image_columns[], image_column, caption_column | Qwen-Image-Edit-2509 / 2511 |
| image_to_text | image_columns[], question_column, answer_column | Qwen3-VL 2B/4B/8B |
| image_to_video | image_column, caption_column (+ video_column per quickstart); num_frames 81 | Wan2.1 1.3B/14B, Wan2.2 A14B |
| text_to_video | caption_column + video_column (quickstart) or image_column (reference); send both if validation asks | Wan models; UI also offers LTX-2.3 Pro |

Samples during training: image and video `samples: [{prompt}]`; edit `[{ctrl_img_url, prompt}]`; multi-edit `[{ctrl_img_urls:[...], prompt}]`; `sample_every` 200. Base model names are the Hugging Face style canonical names (e.g. `Qwen/Qwen-Image-Edit-2511`).

## 8. Evaluations (batch inference over a dataset)
- `POST /api/repos/{ns}/{repo}/evaluations/{rev}/{path} {prompt (with {column} placeholders), input_type, output_type, model_id (uuid), target_column, is_sample, sample_count, batch_size, auto_commit, commit_message, target_branch, target_path, name}`.
- Poll `GET /evaluations/{id}`: queued, running, committing, completed, errored, cancelled; progress.processed/total; token and credit use.
- Results are committed as a data frame at target_branch/target_path with outputs in target_column.
- Uses: caption or label a training set; compare base and tuned models into two columns; run a screening judge over a manifest. A model judge pre-sorts for a person; treat your own source of truth, or a human reviewer, as the verdict of record.

## 9. Errors, limits, gotchas
- 400 bad params, 401 no auth, 402 insufficient credits, 404 not found, 409 conflict or retry-on-success, 422 validation or bad session, 429 slow down (no published limits).
- Every repo response is wrapped: `{status, status_message, oxen_version, <payload>}`.
- `{resource}` is `{revision}/{path}`; comparisons are `base..head`.
- Send paging and filter options as query strings even where the spec says path.
- Author field names differ by endpoint (see the client: it sends the right ones).
- Billing goes to `target_namespace`; an org there needs admin or editor rights and bills only the org.
- Queue outputs go to `target_repo/target_directory`, but the docs don't say which branch. Don't rely on them landing on a run branch: send them to a staging repo and import the keepers into the assets repo on a run branch (see `architecture.md`).
- Pricing comes in several shapes (`method`: per_image with an optional quality/resolution grid, per_video_output_second with optional per-resolution and with-audio rates, per_character, per_audio_output_second, per_audio_input_second, token). `scripts/estimate_cost.py` handles these and reports any other shape instead of guessing.
