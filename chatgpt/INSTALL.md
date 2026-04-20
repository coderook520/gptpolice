# Install GPTpolice in ChatGPT — 3 paths

Pick one. All three give you the same behavior — you type `/gptpolice <task>` in ChatGPT, and GPT runs the triple-gate review protocol on your task.

---

## Path 1 — Custom GPT (recommended, one-time setup, always available)

1. Go to https://chatgpt.com/gpts/editor
2. Click **Create a GPT** → **Configure** tab.
3. **Name:** `GPTpolice`
4. **Description:** `Triple-gate quality-enforcement review for any plan, design, or build. Ported from the /police Claude Code skill.`
5. **Instructions:** paste the full content of `chatgpt/GPTPOLICE-INSTRUCTIONS.md` from this repo.
6. **Conversation starters** (optional, copy any of these):
   - `/gptpolice design a FastAPI auth middleware`
   - `/gptpolice review this Python function for security`
   - `/gptpolice plan a migration from REST to GraphQL`
   - `/gptpolice audit my settings.yaml`
7. **Knowledge** (optional, upload for deeper fidelity):
   - Upload `AGENT.md` from this repo — the full protocol doc.
   - Upload each file from `prompts/cop-*.md` — detailed cop briefings.
   - Upload `docs/COPS-REFERENCE.md` — one-page reference card per cop.
8. **Capabilities:** keep Web Browsing ON (lets cops check for security CVEs), Code Interpreter ON (lets Cop 5 verify functionality by running test cases), DALL-E off.
9. **Actions:** none needed.
10. Click **Create** → **Only me** (or **Public** / **Link only** if you want to share with friends).

Now whenever you want a police review, open your GPTpolice GPT and type your task.

---

## Path 2 — ChatGPT Projects (scoped to a specific project)

1. Open ChatGPT, click your project or create a new one.
2. Click **Instructions** (top right of the project).
3. Paste the content of `chatgpt/GPTPOLICE-INSTRUCTIONS.md`.
4. Now any conversation started inside this project honors the protocol.

Good if you want police behavior for one project (e.g. "my side-project in Rust") but normal ChatGPT for everything else.

---

## Path 3 — Bootstrap in any conversation (one-shot, no setup)

1. Open a new ChatGPT conversation.
2. Paste the content of `chatgpt/GPTPOLICE-INSTRUCTIONS.md` as your FIRST message.
3. Add a blank line, then your actual task.
4. GPT will adopt the protocol for the rest of the conversation.

Good for testing the prompt, or if you don't want to create a Custom GPT.

---

## Which path to pick?

| Path | Best for | Setup time |
|---|---|---|
| Custom GPT | Daily driver, repeated use | 5 min one-time |
| Projects | Scoped to one project | 2 min per project |
| Bootstrap | Try it once, share the prompt with a friend | 0 min |

---

## Verifying it works

Paste this as a test task after install:

> `/gptpolice write a Python function that fetches a URL and returns its contents`

You should see:

1. A greeting: `GPTpolice active. I'll run triple-gate review on your task.`
2. Draft 1 → Draft 2 → Draft 3 with `CLOSED:` labels
3. `=== COP 1 — Security — Cycle 1 ===` block with a verdict
4. `=== COP 2 — Quality — Cycle 1 ===` block with a verdict
5. If split/reject, a loop with feedback; if both pass, advance to Phase 2.

If you get a generic code sample with no cop blocks, the instructions didn't load — recheck the paste.

---

## Known limits (vs. the full Claude Code /police skill)

The Custom GPT version runs in one conversation and plays all roles itself. It can't:

- Spawn true parallel agents (it simulates them sequentially and labels clearly)
- Read/write files on your machine (no filesystem access)
- Enforce `FORBIDDEN_PATHS` at the OS level (you trust the protocol)
- Use GPG signing for emergency overrides (the user explicitly typing "force pass" replaces GPG)
- Track state across conversations (each conversation is fresh)

For the terminal version with real parallel agents, filesystem enforcement, and GPG signing, see the root `README.md` — `gptpolice` Python CLI.

---

## If something breaks

Open an issue at https://github.com/coderook520/gptpolice/issues with:
- Which install path you used
- The task you asked it to police
- The first 5 lines of GPT's response
- What you expected vs. what happened
