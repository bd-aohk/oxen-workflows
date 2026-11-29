# Discovery

The goal of discovery is a tool the person will actually use. Most failed creative-AI projects solve the wrong problem: they generate impressive things nobody needed, or they build a generator when the real pain was review, consistency or volume.

Ask three to five questions at a time. Use their words back to them. Skip anything they've already told you.

## Contents
- The questions
- Common project shapes
- Reading the signals
- The "what we're making" statement

## The questions

**The work and the pain**
- What do you make, and for whom? (A webcomic for readers; product shots for Instagram; NPC dialogue for a game.)
- Which part of making it is slow, expensive or inconsistent today? Walk me through last week's version.
- If this worked, what would be different a month from now?

**What the outputs must stay true to**
- What's the source of truth: character sheets, a brand book, a lore wiki, a style, approved photos, a script?
- What does "right" mean here? On-model faces? Exact packaging? Nothing the character couldn't know?
- What would make an output unusable, even if it looked good?

**Who uses the tool, and how it should feel**
- Who will use it day to day? How comfortable are they with software?
- What should using it feel like? (Upload a sketch and pick from four? A weekly batch that lands in a review grid? A button in the engine?)
- Where do they already work: a browser, Figma, Photoshop, Unity, a spreadsheet, Notion? Can the tool live next to that?

**Volume and rhythm**
- How many outputs, how often? (One 8-panel strip a week; 40 NPCs once, then patches; 4 videos a week.)
- Is it a one-off batch, a steady weekly routine, or live (generated while a player or customer waits)?

**Approval and risk**
- Who has to approve before something is used or posted? Is there a second sign-off (legal, a lead writer, a client)?
- Any real people's faces or voices involved? Do you have consent or releases?
- Any claims, platforms or rules to respect (regulated claims, AI-disclosure rules, union rules, client contracts)?

**Budget and people**
- What's a comfortable monthly spend on generation? (Oxen bills per image, per video second, per character of speech, per token.)
- Who can build it: you, with Claude Code; a freelance developer; an in-house programmer? Any stack they already use?
- When do you need a first version?

## Common project shapes

Offer these when someone isn't sure what they want. Pick the two or three that fit.

| Who | Usually needs | Tool shape | Patterns |
|---|---|---|---|
| Solo illustrator or comic artist | consistent characters across many drawings | Private web page: upload a rough, pick characters, get 4 on-model versions, keep or reject | P1, then P6 if references drift |
| Small brand or marketing team | on-brand stills and short videos every week | Internal web app: product + scene preset → 4 stills → video from an approved still; creative and legal review screens | P1, P2, P7 |
| Game studio, narrative team | many voiced lines; an in-character NPC | Pipeline from the lore source into versioned lines and audio, with writer review and an engine importer; companion behind a small backend | P3, P4, P7, P6 persona |
| Writer or newsletter author | the same text in several voices or formats | Batch tool: one source in, drafts per format out, side-by-side diff, approve | P3, P7 |
| Musician or podcaster | voiced segments, beds, stingers | Script → voice → music bed → transcript check; review queue | P4 |
| Filmmaker or animator | shots that keep characters and sets consistent | Shot list → reference-locked drafts → approve → final render; proxies from 3D for new angles | P1, P2 |
| Educator or course creator | illustrated lessons, narrated explainers | Lesson text → images and narration per section, checked against the lesson | P1, P3, P4 |
| Archive, label or studio with a catalog | a house style or captioned dataset | Caption the catalog, train a style model, generate through it | P10, P6 |

## Reading the signals

- **"Keeping it consistent is killing me"** → references and review (P1, P7) before generation volume. A fine-tune (P6) only if reference-based edits drift.
- **"We need a lot of it"** → batch on a schedule, a review grid, and a monthly cost cap in the PRD.
- **"Legal / the writers / the client must see everything"** → two-stage approval in the app, provenance on every asset (P9 for the record).
- **"It must never say X"** → the app controls what the model is given (knowledge gated by progress, rules in the prompt) plus a screen (P7). Training alone doesn't keep secrets.
- **"I'm not technical"** → the smallest possible tool: one page, few buttons, hosted for them. Say who will build it.
- **"Can it make the final thing?"** → be honest: often the best use is drafts they finish, or roughs they ink. Design for that.
- **3D, physical products, print** → Oxen makes references and textures; the 3D or print work happens in their own tools, versioned in the repo.

## The "what we're making" statement

Close discovery with one paragraph and get a yes:

> We're making **[tool shape]** for **[who uses it]** so they can **[job]** **[how often]**, staying true to **[source of truth]**. It's working when **[observable result]**, at about **[budget]** a month. **[Approver]** approves everything before it's used.

Example:

> We're making a private web page for Sam so they can turn each week's 8 rough panels into on-model drafts of their four characters, staying true to the character sheets. It's working when Sam stops redrawing faces and keeps at least half the drafts, at about $50 a month. Sam approves every panel before it's inked.
