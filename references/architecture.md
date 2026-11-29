# Architecture: an app on Oxen

How a creative tool built on Oxen fits together. Adapt it in the PRD's section 7; keep the five rules whatever the stack.

## Contents
- The shape
- A job, end to end
- Repos and branches
- Keys, spending and limits
- Data: the manifest row
- Failures and timing
- Stacks
- Backend sketch (Python)
- Building without a key

## The shape

```
 Browser / engine / sheet           Your backend (holds OXEN_API_KEY)            Oxen.ai
 ┌──────────────────────┐   HTTPS   ┌───────────────────────────────┐   API   ┌─────────────────────────┐
 │ upload, pick, review │ ────────▶ │ auth · price check · cap      │ ──────▶ │ queue (image/video/audio)│
 │ approve / reject     │ ◀──────── │ job worker (poll or SSE)      │ ◀────── │ chat / evaluations      │
 └──────────────────────┘  status   │ manifest writer · merge gate  │         │ repos: staging, assets  │
                                    └───────────────────────────────┘         └─────────────────────────┘
                                                   │ approved only
                                                   ▼
                                  download folder · CMS · engine importer
```

The browser (or game, or spreadsheet) never talks to Oxen directly. Everything that needs the key, costs money or changes `main` happens on the backend.

## A job, end to end

1. **Request.** The user picks inputs (a rough, a product, an NPC) and a preset. The backend builds the model request from the preset and the source of truth.
2. **Price and confirm.** The backend reads the model's pricing (public catalog), computes the job's cost, checks the monthly cap, and shows the price. The user confirms.
3. **Submit.** `POST /api/ai/queue` with 1 to 4 generations, `target_repo` = the **staging** repo, `target_directory` = `runs/<date>-<slug>`. Store the generation ids.
4. **Wait.** A worker polls `GET /api/ai/queue/{id}` (images every 2 to 5 s, video every 10 to 30 s) or listens to the SSE stream `GET /api/events` for `media_generation_completed`. The UI shows progress.
5. **Review.** Show the outputs. Output URLs expire after an hour: re-GET the generation, or resolve them, before showing old ones.
6. **Keep.** For each output the user keeps, import it into the **assets** repo on the run branch (`POST /import/{branch}/{dir}`) and append a manifest row with its provenance and `review: approved`.
7. **Approve the batch.** When the run is reviewed (and passes any second gate), the backend checks mergeability and merges the run branch into `main`.
8. **Use.** Only `main` feeds the download folder, CMS or engine importer.

## Repos and branches

- **`<project>-staging`**: where the queue writes raw outputs. Disposable. Oxen's docs don't say which branch queue outputs land on, so keep them out of the assets repo's `main` either way.
- **`<project>-assets`**: private. `main` holds approved assets only. One branch per run or batch (`run-2026-11-29-strip-42`; no `/` in names). References, voices, datasets and manifests live here.
- Layout inside the assets repo:

```
references/<subject>/        approved reference images
runs/<date>-<slug>/          kept outputs + manifest.jsonl
voices/voices.jsonl          designed voice ids
datasets/                    training and evaluation tables
reviews/                     screening results and sign-offs
```

## Keys, spending and limits

- `OXEN_API_KEY` is read from the server environment (a `.env` that's git-ignored locally; the host's secret store in production). It never reaches the browser, a game build, logs or the repo.
- Every paid call goes through one server function that: looks up the price, adds it to the month's running total, refuses if it would pass the cap, and records the cost against the user and job. Show the price before the user confirms.
- Billing goes to `target_namespace`. For an org, the account needs admin or editor rights.
- Per-call limits: `num_generations` 1 to 4. No published rate limits; back off on 429.
- Deployed fine-tunes bill while awake: the backend sleeps them (`/deactivate`) when a batch ends.

## Data: the manifest row

One JSON line per kept output, in `runs/<run>/manifest.jsonl`:

```json
{"file": "runs/2026-11-29-strip-42/panel_03_b.png", "generation_id": "…", "model": "nano-banana-2-edit",
 "prompt": "…", "params": {"aspect_ratio": "4:3", "seed": 7}, "inputs": ["references/maya/front.png", "uploads/rough_03.png"],
 "source_facts": {"maya": "round glasses, green hoodie with fox patch"}, "extensions": ["background props"],
 "cost": 0.08, "requested_by": "sam", "review": "approved", "reviewed_by": "sam", "reviewed_at": "2026-11-29T18:02:00Z"}
```

Add the project's own fields (panel number, NPC id and trigger, product SKU, legal status). Keep a stable key (`file` or an item id) so data-frame diffs match rows across runs. Render the `file` column as images on the hub with `set_column_render`.

## Failures and timing

- The queue validates model parameters only when the job runs. A bad one shows up as `failed` with `error_message`, `error_source` (user, provider_policy, provider, oxen) and `error_retryable`. Validate first against the model's `request_schema` (`validate_request` in the client).
- `provider_policy` failures are content refusals: show them to the user, don't retry blindly.
- Images take 5 to 30 s; video 1 to 15 min. Design the UI for waiting: a job list, notifications, or a "come back later" batch.
- 402 = not enough credits (pending jobs count). 409 on a workspace commit = the branch moved; restage.

## Stacks

Pick what the builder knows. Common fits:

- **Small internal web tool:** Next.js (server routes hold the key) or FastAPI + a simple frontend; a login for the few people who use it; a background worker for polling.
- **Game studio:** an editor tool or script in the engine (Unity/Unreal) that pulls approved lines and clips from `main` by stable id; a build check that fails on anything unapproved; a small backend if anything runs live.
- **Spreadsheet-centred teams:** the review sheet is the UI (status column), a scheduled job syncs statuses into the manifest and merges approved batches.

## Backend sketch (Python)

Using `scripts/oxen_client.py` (copy it into the project):

```python
from oxen_client import OxenClient, generation_urls

oxen = OxenClient()                      # reads OXEN_API_KEY from the server env
NS, STAGING, ASSETS = "studio", "comic-staging", "comic-assets"

def price_of(model_id: str, images: int) -> float:
    pricing = oxen.get_model(model_id)["pricing"]   # public; no key needed for this read
    return pricing["cost_per_image"] * images

def start_job(user, model_id, prompt, refs, run_dir, n=4):
    cost = price_of(model_id, n)
    budget.reserve(user, cost)            # your code: refuses past the monthly cap
    oxen.allow_spend = True               # only inside this confirmed path
    out = oxen.queue_submit(model_id, prompt, num_generations=n, input_image=refs,
                            target_namespace=NS, target_repo=STAGING, target_directory=run_dir)
    oxen.allow_spend = False
    return [g["generation_id"] for g in out["generations"]]

def keep(user, generation_id, branch, run_dir, filename, record):
    gen = oxen.wait_for_generation(generation_id)
    url = generation_urls(gen)[0]
    oxen.create_branch(NS, ASSETS, branch)          # idempotent
    return oxen.save_generation(NS, ASSETS, branch, run_dir, url, filename,
                                {**record, "generation_id": generation_id, "review": "approved",
                                 "reviewed_by": user})

def approve_batch(branch):
    if not oxen.mergeable(NS, ASSETS, "main", branch).get("is_mergeable", True):
        raise RuntimeError("conflicts: resolve before merging")
    return oxen.merge(NS, ASSETS, "main", branch)
```

## Building without a key

Phase 1 runs entirely offline:

- `OxenClient(dry_run=True)` records every request and sends nothing; inspect `client.sent` to check what the app would send.
- For realistic responses, pass a fake `transport` (see `FakeTransport` in `scripts/tests/test_offline.py`): map routes to canned JSON, including `queued → processing → succeeded` sequences and `failed` cases.
- Catalog reads (`get_model`, `search_models`, `list_models`) work live without a key, so the app can show real models and prices during development.
