---
name: oxen-workflows
description: Help creatives work out what they want to make with generative AI, then turn it into a buildable tool, app or pipeline with Oxen.ai as the backbone (about 230 image, video, audio and chat models behind one API, an async queue, versioned repos, fine-tuning and evaluations). Use it when someone wants to plan, spec, design or build a creative tool or workflow (reference images, consistent characters, video shots, voices, music, copy, structured data, personas, house-style models), asks which AI models or APIs fit a creative project or what it would cost, wants a PRD or build plan, names Oxen, Oxen.ai or hub.oxen.ai, or is building or testing an app on Oxen's API.
---

# Oxen workflows

This skill takes a creative person from "I have a problem" to "here is the tool we're building, and here is how it uses Oxen". The output is a written PRD in their project, and then a built app. It is not a chat-operated image generator: the person ends up with something they and their team can use without you.

Oxen.ai gives one API for about 230 hosted generation models (image, edit, video, audio, chat, vision), an async queue that writes outputs straight into a versioned repo, data frames you can query and diff, fine-tuning, and batch evaluations. Its model catalog, request schemas and prices are public: **you need no API key until the person tests what they've built.**

## The five stages

| Stage | You do | Ends with | Needs a key? |
|---|---|---|---|
| 1 Discover | Interview the person about what they make, who uses the tool, how it should feel | A "what we're making" statement they agree to | No |
| 2 Map | Match each need to a pattern and to real Oxen models, with real prices | A short table of needs → models → cost | No |
| 3 Spec | Write `PRD.md` in their project | A PRD they've read and corrected | No |
| 4 Build | Build phase 1 of the PRD, against a fake Oxen transport | A working app in dry-run mode | No |
| 5 Test | Switch the app to the real API, free calls first, then the smallest paid run | A tested app | Yes, set by the person in the app's server environment |

Move forward only when the stage's end condition is met. People can stop after any stage: a PRD alone is a complete, useful result. If they arrive mid-way (they already have a PRD, or a half-built app), start at that stage.

## 1 Discover

Read `references/discovery.md` for the question bank and the shapes common creative projects take.

- Start from their work, not from Oxen. What do they make, what part is slow, expensive or inconsistent, and what would "fixed" look like?
- Ask three to five questions at a time, in plain language. Reflect back what you heard before asking more.
- Before you propose anything, know: what they're making and for whom; **who will use the tool and what using it should feel like** (upload and pick? a review grid? one button?); how much and how often; what the outputs must stay true to (character sheets, brand book, lore, a style); who approves; rights and consent; budget; and who can build it (themselves, you in Claude Code, a developer, a tools programmer).
- If they're unsure what they want, offer two or three concrete shapes of tool, each one sentence, and let them react. Don't list every pattern.
- Close the stage with a one-paragraph statement of what you're making, for whom, and how they'll know it works. Get their yes.

## 2 Map

- Match each need to one of the ten patterns below (details in `references/patterns.md`). Most tools combine two or three.
- Find real models in the live catalog. No key is needed for these reads:

```bash
python3 <skill>/scripts/oxen_tools.py call oxen_find_models '{"query":"reference-to-video"}' --live
python3 <skill>/scripts/oxen_tools.py call oxen_get_model '{"model_id":"nano-banana-2-edit"}' --live
```

  Compare two or three candidates per need on what they accept (reference images? audio? duration limits?), quality notes and price. Record the model id, its `endpoint` and the parameters that matter from `request_schema`.
- Estimate cost with real prices: write the usage to a JSON file and run `python3 <skill>/scripts/estimate_cost.py usage.json --live`. Show cost per run and per month against their budget, with a retry allowance (assume two to three tries per keeper until tested). When comparing candidate models for one need, give each the same `"option_of"` so the total counts one of them, not all.
- Say plainly what Oxen can't do for this project and what the app has to handle itself: no 3D mesh generation; label text and small details can garble; a fine-tune doesn't stop a chat model leaking what it was given; output URLs expire after an hour. More in `references/oxen-api.md` section 9.

## 3 Spec

- **Write `PRD.md` into the person's project folder** using `references/prd-template.md`. Don't leave the plan only in chat. If there is no project folder yet, ask where to put it.
- Design the system from `references/architecture.md`. Every PRD includes the five rules the app must enforce (below).
- Size it to the team. A solo artist with $50 a month needs one small private web page, not a platform. A studio with a tools programmer needs an importer into their engine and a review sheet.
- Use the real model ids, endpoints and prices from stage 2. Mark anything you assumed or couldn't verify as an open question.
- Walk them through a short summary, take corrections, update the file. Done when they say it matches what they want. Set the PRD's status to agreed only then; open questions stay listed in section 13 until answered.

## 4 Build

- Build phase 1 of the PRD only. Confirm the stack with them if the PRD leaves it open.
- The backend talks to Oxen through `scripts/oxen_client.py` (standard library, one file): copy it into their project (if a shell copy isn't allowed, read the file and write it into their project), or port its calls if their backend isn't Python. Don't import it from the skill folder: the app must stand on its own. The workflow specs in `scripts/workflows/` are reference pipelines for the backend's jobs.
- Build and demo the whole app with no key and no credits: the client's `dry_run=True` records every request without sending it, and a fake transport (see `scripts/tests/test_offline.py`) returns realistic responses. Write the app's tests the same way.
- Keep the key out of the code and out of the browser from the first commit: the server reads `OXEN_API_KEY` from its environment; `.env` is git-ignored.

## 5 Test

- Only now does the person need an Oxen account and key. They set the key in the app's server environment themselves. Never ask for it, print it, or put it in a file, URL or commit.
- Free calls first: read a model, create a private test repo, make a branch, write a manifest row, check a merge.
- Then the smallest paid run: one to four generations, with the request and its price shown first, after their yes for that call.
- Report what Oxen returned as it returned it: statuses, errors, costs.

## Rules for you in the conversation

1. **No key in chat**, ever, and none needed before stage 5.
2. **No paid call without a yes for that call**, with the price shown. The client refuses paid calls unless spending is switched on (`allow_spend=True` or `OXEN_ALLOW_SPEND=1`; `--spend` plus the step id on the runner).
3. **Don't generate instead of designing.** A quick paid test belongs in stage 5. If quality is the main unknown and they want an early look, offer it once, after the PRD, as a scoped test.
4. **Label what you invent.** Details a prompt or spec adds that the person's source doesn't give are listed as assumptions or extensions.
5. **Rights.** Clone a real voice or likeness only with that person's consent. Train only on material they own or have rights to. Private or client material stays in private repos.

## Rules the app must enforce (put these in every PRD)

1. **The key lives on the server.** Never in the browser, the game build, a URL or the repo.
2. **Spending is gated.** Paid jobs go through a server-side check: a per-run confirmation showing the price, and a monthly cap.
3. **Nothing publishes without a person's yes.** Outputs land on a run branch; approval merges them into `main`; only `main` feeds anything public. Add a second gate (legal, writer sign-off) where the person has one.
4. **Every asset has provenance.** A manifest row per output: prompt, model, params, seed, source facts, generation id, review status and reviewer.
5. **Consent and disclosure.** Real voices and likenesses need consent on file; follow the platform's AI-disclosure rules where the outputs are posted.

## The ten patterns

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

## Tools in this skill

`<skill>` means this skill's own folder. Every `scripts/...` and `references/...` path in this file is relative to it, not to the person's working directory: run the scripts with the full path, and use `python3` where `python` is missing. Save anything you write for the person (PRD, adapted specs, usage files) in their project, never inside the skill folder.

- `scripts/oxen_client.py`: dependency-free Oxen client, for the app's backend. Catalog reads work without a key.
- `scripts/oxen_tools.py` and `scripts/tools.json`: 26 tool definitions in Claude tool-use format and a dispatcher. Dry run by default; `--live` sends free calls; `--live --spend` also sends paid ones.
- `scripts/estimate_cost.py`: cost per run and per month from live prices, for stage 2 and the PRD.
- `scripts/run_workflow.py` and `scripts/workflows/*.json`: a runner for JSON pipeline specs with approval gates, and six reference pipelines (P1, P2, P4, P6 style, P6 persona, P7). Useful for prototyping a backend job and in stage 5.
- `python3 -I -m unittest discover -s <skill>/scripts/tests`: offline tests, no network or key.

## Reference files

- `references/discovery.md`: interview questions and common project shapes
- `references/prd-template.md`: the PRD structure
- `references/architecture.md`: how an app on Oxen fits together, with backend code
- `references/patterns.md`: the ten patterns step by step
- `references/oxen-api.md`: routes, bodies, model families, fine-tune task table, errors and gotchas
