# PRD template

Write this as `PRD.md` in the person's project. Keep it as short as the project allows: a solo tool fits on two pages; a studio pipeline may need more. Plain language first; technical detail in sections 6 to 9 is for whoever builds it. Fill every section, or write "not needed" and why.

```markdown
# <Tool name>: PRD

Status: draft | agreed (<date>, by <name>)
Owner: <person>   Builder: <who builds it>

## 1. What we're making
<The "what we're making" statement from discovery, agreed with the person.>

## 2. The problem today
<How the work is done now, what's slow, costly or inconsistent. Their words.>

## 3. Users
| Who | Role in the tool | Comfort with software |
|---|---|---|

## 4. How it works for the user
<The main flow as numbered steps, from the user's side. One flow per job.>

Screens (or touchpoints, if there's no screen):
| Screen | What the user does there | What they see |
|---|---|---|

## 5. Source of truth and quality bar
- Inputs the outputs must stay true to: <character sheets, brand book, lore…> and where they live.
- "Right" means: <on-model faces, exact packaging, no spoilers…>
- Unusable if: <…>

## 6. How it uses Oxen
| Step | Pattern | Oxen route | Model id (from the live catalog) | Key params | Price |
|---|---|---|---|---|---|

What Oxen doesn't do here, and how the app handles it: <…>

## 7. Architecture
<Components and how a job flows through them. Adapt the diagram in architecture.md.>

- Frontend: <…>
- Backend (holds the key): <…>
- Oxen repo: `<namespace>/<repo>`, private. Branch per run; `main` = approved only.
- Where outputs go after approval: <download folder, CMS, engine importer…>

## 8. Data
Manifest row per output (JSONL in the run folder):
<the fields this project needs, starting from the standard row in architecture.md>

## 9. Rules the app enforces
1. The Oxen key lives only in the server environment.
2. Paid jobs show the price and need a confirmation; monthly cap of <$X> enforced server-side.
3. Nothing is used or published until <approver> approves; <second gate if any>.
4. Every output has a manifest row with provenance and review status.
5. Consent and disclosure: <releases, platform AI labels, union rules…>

## 10. Cost
| Item | Per run | Runs a month | Per month |
|---|---|---|---|
Estimated with live Oxen prices on <date>, including <N>x retries. Cap: <$X>/month.

## 11. Build phases
| Phase | Delivers | Done when |
|---|---|---|
| 1 | <smallest useful version, runs on a fake Oxen transport> | <…> |
| 2 | <…> | <…> |
| Test | Real key in the server env; free calls, then one small paid run | <acceptance criteria below pass> |

## 12. Acceptance criteria
- [ ] <observable check tied to section 1's "it's working when">
- [ ] Key never reaches the browser or repo (checked).
- [ ] A paid job without confirmation is refused.
- [ ] An unapproved output can't reach <the public place>.

## 13. Risks and open questions
| Risk or question | Owner | How we'll settle it |
|---|---|---|
```

## Notes for filling it in

- Section 4 is the one the person cares about most. Write it so they can picture using the tool on a normal Tuesday.
- Section 6 uses real ids and prices from the catalog lookups. If two models are close, list both and make "pick the model" a phase 1 test.
- Section 10 comes from `scripts/estimate_cost.py`. Say the date: prices change.
- Phase 1 should be usable on its own and buildable in days, not weeks.
- Anything you assumed goes in section 13, not silently into the design.
