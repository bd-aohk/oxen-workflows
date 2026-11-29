# oxen-workflows

A Claude skill for building custom generative workflows on [Oxen.ai](https://oxen.ai): reference images, video shots, voices, music, copy, structured data, fine-tuned styles and personas, with every output versioned and nothing published without a person's yes.

It's written for creatives (art directors, writers, producers, game and story teams) who want repeatable pipelines rather than one-off prompts, and who want to see exactly what was generated, from what, and who approved it.

> Unofficial. This is a community skill that uses Oxen.ai's public API. It is not made or endorsed by Oxen.ai.

## What it does

Every workflow follows the same five-phase chain:

| Phase | What happens |
|---|---|
| **Ground** | Gather the facts the output must respect: a brief, a style guide, a character sheet, a dataset. |
| **Generate** | Pick a model, validate the request, run it through Oxen's queue. |
| **Verify** | Check the output against your source of truth: a checklist, a reviewer, or a judge model. |
| **Version** | Outputs land in an Oxen repo, with a manifest row for every asset: prompt, model, params, seed, review status. |
| **Dispose** | A person approves, rejects or merges. Nothing ships without a yes. |

The AI proposes; the human disposes.

Ten ready patterns cover most jobs. Each one is a step-by-step recipe in [`references/patterns.md`](references/patterns.md):

| | Pattern | Good for |
|---|---|---|
| P1 | Reference images | hero images, turnarounds, product shots, plates |
| P2 | Reference-locked video | shots, shorts, social clips |
| P3 | Text batch in a voice | dialogue, posts, menus, listings |
| P4 | Audio | voiceover, podcasts, songs, effects |
| P5 | Structured data | stats, rules, levels, card text |
| P6 | Fine-tune a style or persona | one look across hundreds of assets; a character model |
| P7 | Screen and gate a batch | the approval gate before anything merges |
| P8 | Re-sync on source change | keep generated assets current when the brief changes |
| P9 | Evidence record | audits and clearances (no generation, no credits) |
| P10 | Caption and label | training sets for P6 |

## Safety built in

- **Your key stays yours.** The client reads `OXEN_API_KEY` from your environment. It is never printed, logged, put in a URL or written to a file.
- **No surprise spending.** Every call that costs Oxen credits is refused unless you switch spending on. The workflow runner also needs each paid step approved by id.
- **Dry run by default.** Everything shows you the exact request it would send before it sends anything.
- **Invented details are labeled.** When a prompt adds something your brief doesn't say, it's recorded as an extension in the manifest.
- **Consent for likeness and voice.** The skill won't clone a real person's voice or likeness without their consent.

## What you need

- **An Oxen.ai account** with credits for generation, and an API key from your account settings. Browsing models, creating repos and versioning files are free. Generating, fine-tuning and evaluations spend credits.
- **[Claude Code](https://claude.com/claude-code)**: the terminal app, or the Code tab in the Claude desktop app. The skill runs small Python scripts that call Oxen from your own computer, using a key that stays on that computer.
- **Python 3** (preinstalled on macOS; nothing else to install).

> **Claude.ai chat:** the skill can be uploaded there to help you *plan* workflows. Running them needs Claude to reach `hub.oxen.ai` with your key, and that isn't set up or tested for Claude.ai's sandbox. Use Claude Code to run them.

## Install

**1. Put the skill in your skills folder.** Either clone it:

```bash
git clone https://github.com/bd-aohk/oxen-workflows ~/.claude/skills/oxen-workflows
```

Or, without git: on GitHub click **Code → Download ZIP**, unzip it, rename the folder from `oxen-workflows-main` to `oxen-workflows`, and move it to `~/.claude/skills/`. `SKILL.md` must sit directly inside that folder: `~/.claude/skills/oxen-workflows/SKILL.md`.

**2. Give it your Oxen details.** Add these lines to your shell profile (`~/.zshrc` on a Mac). Never put them in a file in this repo:

```bash
export OXEN_API_KEY=...          # from your Oxen.ai account settings
export OXEN_AUTHOR_NAME="Your Name"
export OXEN_AUTHOR_EMAIL="you@example.com"
```

Then open a new terminal, or quit and reopen the Claude desktop app, so it picks them up.

**3. Start a chat.** Open Claude Code in your project folder and describe what you want to make, for example:

- *"Set up an Oxen repo for my comic and make four reference images of the lead from this character sheet."*
- *"I need a 5-second vertical shot of her walking into the lighthouse, consistent with the approved references."*
- *"Design a workflow that turns my weekly newsletter into three voiced audio clips, with a check against my style guide before anything is generated."*

Claude picks the closest pattern, adapts a workflow spec to your job, shows you each request and its price before sending it, and waits for your yes at every paid step and before anything merges.

## Use the scripts directly

Standard-library Python 3 only. Nothing to install.

```bash
python3 scripts/oxen_tools.py list                      # every tool, and which ones spend
python3 scripts/oxen_tools.py call oxen_get_model '{"model_id":"nano-banana-2"}' --live
python3 scripts/run_workflow.py scripts/workflows/reference-images.json --inputs my-inputs.json
```

- [`scripts/oxen_client.py`](scripts/oxen_client.py): a small, dependency-free client for the Oxen.ai API
- [`scripts/oxen_tools.py`](scripts/oxen_tools.py) and [`scripts/tools.json`](scripts/tools.json): 26 tool definitions in Claude tool-use format, plus a dispatcher
- [`scripts/run_workflow.py`](scripts/run_workflow.py): runs a JSON workflow spec. It stops at every check you do outside Oxen and at every approval gate.
- [`scripts/workflows/`](scripts/workflows): six worked specs to copy and adapt

Regenerate `tools.json` after editing tool definitions:

```bash
python3 scripts/oxen_tools.py export > scripts/tools.json
```

## Tests

Offline, with a fake transport: no network, no key, no credits.

```bash
python3 -I -m unittest discover -s scripts/tests -v
```

## Known gaps

The API notes were read from docs.oxen.ai in November 2026. A few routes the docs don't show are marked `UNVERIFIED` in the client. Check them against a live server before relying on them. Full list in [`references/oxen-api.md`](references/oxen-api.md#9-errors-limits-gotchas).

## Contributing

Issues and pull requests are welcome, especially new workflow specs, corrections to the API notes, and patterns from your own production work. Please keep private briefs, client material and keys out of examples.

## License

[Apache-2.0](LICENSE)
