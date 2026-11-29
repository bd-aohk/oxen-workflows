# oxen-workflows

A Claude skill that helps creatives work out what they want to make with generative AI, and turn it into a tool they can actually use, with [Oxen.ai](https://oxen.ai) as the backbone.

You bring the problem ("keeping my characters on-model takes hours", "we need on-brand product videos every week", "40 NPCs need voiced lines"). Claude interviews you, finds the Oxen models that fit, prices them, writes a PRD for the tool, and then helps build it. Oxen supplies about 230 image, video, audio and chat models behind one API, plus versioned storage, fine-tuning and evaluations.

> Unofficial. This is a community skill that uses Oxen.ai's public API. It is not made or endorsed by Oxen.ai.

## How it works

| Stage | What happens | You end up with | Oxen key? |
|---|---|---|---|
| **1 Discover** | Claude asks about your work, who'll use the tool, how it should feel, volume, budget, approvals and rights | A one-paragraph "what we're making" you agree to | No |
| **2 Map** | Each need is matched to a pattern and to real Oxen models, with real prices from Oxen's public catalog | Needs → models → monthly cost, against your budget | No |
| **3 Spec** | Claude writes `PRD.md` in your project: user flow, screens, architecture, data, costs, build phases, acceptance criteria | A PRD you can build from or hand to a developer | No |
| **4 Build** | Phase 1 is built against a fake Oxen connection, so the whole app runs with no key and no credits | A working app in dry-run mode | No |
| **5 Test** | You add your key to the app's server and test: free calls first, then one small paid run | A tested tool | Yes |

You can stop after any stage. A PRD on its own is a complete result.

### The ten patterns

The bridge from "what I want" to "which Oxen pieces". Details in [`references/patterns.md`](references/patterns.md).

| | Pattern | Good for |
|---|---|---|
| P1 | Reference images | hero images, turnarounds, product shots, plates |
| P2 | Reference-locked video | shots, shorts, social clips |
| P3 | Text batch in a voice | dialogue, posts, menus, listings |
| P4 | Audio | voiceover, podcasts, songs, effects |
| P5 | Structured data | stats, rules, levels, card text |
| P6 | Fine-tune a style or persona | one look across hundreds of assets; a character model |
| P7 | Screen and gate a batch | the approval gate before anything is used |
| P8 | Re-sync on source change | keep generated assets current when the brief changes |
| P9 | Evidence record | audits and clearances (no generation, no credits) |
| P10 | Caption and label | training sets for P6 |

### Rules every tool it designs follows

1. **The Oxen key lives on the server.** Never in the browser, a game build, a URL or the repo.
2. **Spending is gated.** Paid jobs show their price, need a confirmation, and stop at a monthly cap.
3. **Nothing publishes without a person's yes.** Outputs land on a run branch. Approval merges them into `main`, and only `main` feeds anything public.
4. **Every asset has provenance.** One manifest row per output: prompt, model, settings, sources, cost, who approved it.
5. **Consent and disclosure.** Real voices and likenesses need consent. Follow each platform's AI-disclosure rules.

## What you need

- **[Claude Code](https://claude.com/claude-code)**: the terminal app, or the Code tab in the Claude desktop app.
- **Python 3**, which is preinstalled on macOS. There's nothing else to install.
- **An Oxen.ai account**, but only when you reach stage 5. Planning, pricing and building all work without one.

> **Claude.ai chat:** you can upload the skill there for stages 1 to 3 (planning and the PRD). Live price lookups and building need Claude Code.

## Install

Clone it into your skills folder:

```bash
git clone https://github.com/bd-aohk/oxen-workflows ~/.claude/skills/oxen-workflows
```

Or, without git: on GitHub click **Code → Download ZIP**, unzip it, rename the folder from `oxen-workflows-main` to `oxen-workflows`, and move it to `~/.claude/skills/`. `SKILL.md` must sit directly inside that folder: `~/.claude/skills/oxen-workflows/SKILL.md`.

## Start a conversation

Open Claude Code in a folder for your project and describe your problem in your own words:

- *"I draw a weekly webcomic and keeping four characters on-model takes hours. What could I build with Oxen?"*
- *"Our skincare brand needs on-brand product shots and short vertical videos every week. Could we build a simple internal tool for the team?"*
- *"We're a small game studio. We need voiced barks for 40 NPCs and a companion players can chat with who never spoils the plot. Where do we start?"*

Claude takes it from there. It asks questions before suggesting anything, and it saves the PRD in your folder.

### When you reach stage 5

Your key goes in the **app's server environment**, never into the chat. Locally that's usually a git-ignored `.env` file; in production it's your host's secret settings:

```bash
OXEN_API_KEY=...            # from your Oxen.ai account settings
OXEN_AUTHOR_NAME="Your Name"
OXEN_AUTHOR_EMAIL="you@example.com"
```

## What's in the repo

- [`SKILL.md`](SKILL.md): the instructions Claude follows
- [`references/discovery.md`](references/discovery.md): interview questions and common project shapes
- [`references/prd-template.md`](references/prd-template.md): the PRD structure
- [`references/architecture.md`](references/architecture.md): how an app on Oxen fits together, with backend code
- [`references/patterns.md`](references/patterns.md) and [`references/oxen-api.md`](references/oxen-api.md): the ten patterns, and Oxen's API routes and gotchas
- [`scripts/oxen_client.py`](scripts/oxen_client.py): a small, dependency-free Oxen client for your app's backend. Catalog reads need no key.
- [`scripts/estimate_cost.py`](scripts/estimate_cost.py): cost per run and per month from live Oxen prices
- [`scripts/oxen_tools.py`](scripts/oxen_tools.py) and [`scripts/tools.json`](scripts/tools.json): 26 Oxen tools in Claude tool-use format, plus a dispatcher
- [`scripts/run_workflow.py`](scripts/run_workflow.py) and [`scripts/workflows/`](scripts/workflows): a runner for pipeline specs with approval gates, and six reference pipelines

Try them directly:

```bash
python3 scripts/oxen_tools.py call oxen_find_models '{"query":"reference-to-video"}' --live   # no key needed
python3 scripts/estimate_cost.py my-usage.json --live                                       # no key needed
python3 scripts/oxen_tools.py list                                                          # which tools spend credits
```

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

The API notes were read from docs.oxen.ai in November 2026. A few routes the docs don't show are marked `UNVERIFIED` in the client. Check them against a live server before relying on them. The docs also don't say which branch queue outputs land on, so the architecture sends them to a staging repo first. Full list in [`references/oxen-api.md`](references/oxen-api.md#9-errors-limits-gotchas).

## Contributing

Issues and pull requests are welcome, especially new project shapes for discovery, workflow specs, corrections to the API notes, and patterns from your own production work. Please keep private briefs, client material and keys out of examples.

## License

[Apache-2.0](LICENSE)
