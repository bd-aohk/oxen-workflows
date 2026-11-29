# Workflow patterns

Ten patterns cover most generative jobs on Oxen. Each follows the same chain: Ground, Generate, Verify, Version, Dispose. Steps marked $ spend Oxen credits and wait for the person's yes.

Use them two ways. In **stage 2 (Map)**, a pattern is the bridge from what the person wants to which Oxen pieces the tool needs: read its steps and turn each one into a screen, a backend job or a review gate in the PRD. In **stage 5 (Test)** and in backend code, the steps are the actual sequence of calls. In a built app, "the person's yes" is a confirm button or an approval screen, and outputs from the queue land in a staging repo first (see `architecture.md`).

"Source of truth" below means whatever your project treats as authoritative: a brief, a style guide, a character sheet, a product spec, a dataset. Where a pattern says "check against the source of truth", use your own tool, a checklist, a human reviewer, or an Oxen evaluation with a judge model. A judge model pre-sorts; a person decides.

## Contents
- P1 Reference images
- P2 Reference-locked video
- P3 Text batch in a voice
- P4 Audio
- P5 Structured data
- P6 Fine-tune a style or a persona
- P7 Screen and gate a batch
- P8 Re-sync when the source changes
- P9 Evidence record
- P10 Caption and label a dataset

---

## P1 Reference images
For hero images, turnarounds, location plates, product shots, storyboard frames, style guides.
1. Ground: collect the facts the image must respect (appearance notes, palette, materials, a style anchor sentence you reuse in every prompt).
2. Compose the prompt from those facts only. Every detail the source leaves open is a design choice: list it under `extensions` in the manifest and say so to the person.
3. Check the prompt against the source of truth. A contradiction stops the run.
4. Pick a model (`oxen_find_models`, `oxen_get_model`), then validate (`oxen_check_request`).
5. $ `oxen_generate` with `target_repo` = the project's staging repo and `target_directory` = `runs/<date>-<slug>`. Up to 4 per call. Import the keepers into the assets repo on a run branch.
6. Turnarounds and consistency: take the approved front view and $ edit it into side, back and three-quarter views with a multi-reference edit model (`input_image: [front]`, prompt "same subject, side view, same outfit"). Use the same style anchor text in every prompt of one set.
7. Version: `oxen_append_manifest`. Outside check if relevant: a reverse image search for lookalikes, logged in the row.
8. Dispose: a person picks; record `review: approved` rows. Only approved rows feed P2, P6 or a 3D build in your own tool.

## P2 Reference-locked video
For shots, shorts, social clips, VFX plates, animatics.
1. Ground: the shot's brief, the approved P1 images, any continuity notes (who is in the shot, what time period, what props).
2. Write the shot prompt. Reference approved images by position (`@Image1`, ...). Check it against the brief.
3. Re-sign or pin reference URLs older than an hour (`resolve_references`).
4. $ Draft first where the model supports it (Seedance 2.5 `draft: true`), review, then $ finalize with `draft_task_id`. Otherwise generate one take and review before more.
5. New angle on a shot that already looks right: build a rough proxy and render a guide frame or depth pass in your 3D tool, upload it (`oxen_upload_files` to `proxies/<scene>/`), and pass it as the start frame or control input with the character references. Keep the proxy in the repo so every later angle comes from the same room.
6. Optional: $ upscale the approved take and $ add sound (effects, dialogue from P4).
7. Version: manifest row per take (scene, references, prompt, model, take number, review notes on drift in faces, props and period).

## P3 Text batch in a voice
For dialogue, posts, newsletters, menus, product listings, puzzles and clue text, one-sheets.
1. Ground: a voice profile (traits, speech habits, what the speaker knows, a few sample lines).
2. $ `oxen_chat` with a system prompt built from that profile, asking for JSON (`response_format: {"type":"json_object"}`) so each line or item is one row. A small model is fine for drafting.
3. Check every row against the source of truth. Mark rows `contradicts` for rewrite, `unclear` for a person to rule on, `agrees` to keep.
4. Version: write the rows as a JSONL data frame on a run branch (`oxen_create_branch`, `oxen_append_manifest`). The data frame diff shows exactly which lines changed between drafts.
5. Dispose: the person approves the batch; merge the branch (`oxen_merge`, check first). Posting or publishing stays with your own scheduler or site builder.

## P4 Audio
For voiceover, podcasts, character voices, songs, sound beds.
1. Script through P3.
2. Voice: $ design a voice from a written description (`elevenlabs-voice-design`) once per character and record the voice id in the repo (`voices.jsonl`). Cloning a real person's voice needs their consent; never clone from anything the person did not supply with that consent.
3. $ `oxen_generate` with a TTS or dialogue model (`elevenlabs-eleven-v4-dialogue`, `fish-audio-drama-3`); music with `elevenlabs-music-v2-5` from approved lyrics; effects with `elevenlabs-sound-effects-v2`.
4. Optional check: $ transcribe the output (`elevenlabs-scribe-v2`) and compare the transcript to the script to catch mispronounced or swapped names.
5. Version: manifest row per clip (speaker, script, voice id, checks).

## P5 Structured data
For stats and ability kits, factions, rules and progression, level structure, schedules, card text.
1. Ground: the source's own words for how things work. Do not turn prose into numbers until a person asks.
2. $ `oxen_chat` in JSON mode to translate the source into a table, with a `basis` column quoting where each row came from and an `is_extension` flag for every number the source does not give.
3. Check each row that restates the source.
4. Version: commit the table (CSV or Parquet) on a branch; diff it against the last version with `oxen_compare_data_frames` (keys = the item id) so designers see every changed value.
5. Dispose: pushing data into an engine or a shared repo waits for the person's yes.

## P6 Fine-tune a style or a persona
Use when a look or a voice must hold across hundreds of assets, or an interactive character must run on its own.
- Style: build a dataset from approved P1 rows only (image + caption). $ Caption gaps with P10. `oxen_create_fine_tune` (`image_generation`, or `image_editing` for a consistent edit), $ run, read checkpoint samples, stop early when right, $ deploy the chosen checkpoint, generate through the deployed `oxen:` model, sleep it after.
- Persona: build `text_chat_messages` rows: system = the persona description; turns whose facts passed your check; out-of-knowledge questions answered "I don't know" or in character without the fact. Hold out a test set. After training, $ P7 the base and tuned models on the held-out set and check the answers.
- Record the source version and the dataset commit id in the fine-tune's description and in the dataset's schema metadata, so anyone can tell what the model learned from.

## P7 Screen and gate a batch
1. Check every claim against the source of truth; that verdict is the one of record.
2. $ Optional extra screen with `oxen_run_evaluation`: a vision or chat model reads every manifest row for tone, safety and rule violations and writes PASS/FAIL to a column. It flags rows for a person; it never overrules your source of truth.
3. `oxen_compare_data_frames` between the last approved branch and this run (keys = file or item id; compare = review, screen).
4. `oxen_merge` with check_only true; then, on the person's yes, merge. Merging into main is the Dispose step that makes a batch "approved".

## P8 Re-sync when the source changes
1. Find what changed since the last sync (keep a cursor in the repo as `sync/cursor.json`).
2. Find affected assets: `oxen_query_data_frame` on manifests (`SELECT * FROM df WHERE entity_id IN (...)`).
3. Regenerate only those rows on a `resync-<date>` branch (P1 to P5), re-check.
4. Diff and gate (P7). Applying the change to anything live waits for the person's yes.
5. A scheduled routine can run steps 1 and 2; generation and publishing stay approved runs.

## P9 Evidence record
For jobs that are all checking and no generating: reviews, audits, clearance files, QA reports.
- Run your checks, then version the report and its evidence (verdicts, the text checked) in an Oxen repo (`reviews/<date>-<subject>/`), one JSONL row per claim. The commit history is the audit trail: who checked what, against which version, when.
- No generation, so no credits. Diffs between two audits show what changed.

## P10 Caption and label a dataset
1. Commit the media and a table with a `file` column.
2. $ `oxen_run_evaluation` with a vision model and a prompt template that names your own vocabulary ("Describe {file} using only these terms: ..."), `target_column: caption`.
3. Check a sample of captions; fix and commit.
4. The captioned table feeds P6.
