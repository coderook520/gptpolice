# GPTpolice

**A ChatGPT skill for quality-enforcement code review.** Paste one prompt into a ChatGPT Custom GPT and it will run a 3-phase adversarial review (6 cops + tiebreaker) on any plan, design, or build you hand it.

Ported from Rook's `/police` skill for Claude Code. Apache-2.0. Free to use, share, fork, commercialize.

---

## Install — 30 seconds, no download

1. Go to https://chatgpt.com/gpts/editor → **Create a GPT** → **Configure**
2. Name it `GPTpolice`
3. Open [`chatgpt/GPTPOLICE-INSTRUCTIONS.md`](chatgpt/GPTPOLICE-INSTRUCTIONS.md), copy everything between the `===` markers, paste into the **Instructions** field
4. Save
5. In your new GPT, type: `/gptpolice <your task>`

That's it. No pip. No API key. No install. It's a prompt.

---

## Three install paths (pick one)

| Path | Best for | Time |
|---|---|---|
| **Custom GPT** (above) | Daily driver, share with friends | 30 sec |
| **ChatGPT Projects** | Scoped to one project | 2 min |
| **Bootstrap in any chat** | Try once without setup | 0 sec |

Full details in [`chatgpt/INSTALL.md`](chatgpt/INSTALL.md).

Sample conversations in [`chatgpt/EXAMPLES.md`](chatgpt/EXAMPLES.md).

---

## What it does

When you type `/gptpolice <task>`, ChatGPT switches into police mode and runs three phases:

- **Phase 1 — Plan:** produces 3 progressive drafts, then Cop 1 (Security) + Cop 2 (Quality) review
- **Phase 2 — Pre-build:** Cop 3 (Integration) + Cop 4 (Failure Modes) review the approved plan
- **Phase 4 — Audit:** Cop 5 (Functionality) + Cop 6 (Maintenance) review the finished work

A Tiebreaker cop fires only when reviews deadlock. All verdicts are visible, cited, and reversible.

---

## License

Apache-2.0. See [LICENSE](LICENSE).

Credit: ported from the `/police` skill authored by Rook ([@coderook520](https://github.com/coderook520)) in his Triple Gate Claude Code project.
