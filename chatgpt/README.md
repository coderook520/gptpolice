# ChatGPT install pack for GPTpolice

This folder is the **primary way to use gptpolice** — as a Custom GPT (or project instructions, or a bootstrap prompt) inside ChatGPT.

## Files in this folder

| File | What it is |
|---|---|
| [`INSTALL.md`](INSTALL.md) | Three install paths + verification steps |
| [`GPTPOLICE-INSTRUCTIONS.md`](GPTPOLICE-INSTRUCTIONS.md) | The paste-ready Custom GPT Instructions field content |
| [`EXAMPLES.md`](EXAMPLES.md) | Real example conversations showing what GPTpolice looks like in use |

## 30-second path

1. Open [`GPTPOLICE-INSTRUCTIONS.md`](GPTPOLICE-INSTRUCTIONS.md), copy everything between the `===` markers.
2. Go to https://chatgpt.com/gpts/editor → Create a GPT → Configure.
3. Paste into **Instructions** field. Save.
4. In that GPT, type `/gptpolice <your task>`.

That's it. See [`INSTALL.md`](INSTALL.md) for the full guide + alternate paths.

## Want real parallel agents + filesystem enforcement?

The ChatGPT version simulates the cops sequentially in one conversation (that's the only way it works inside a chatbot). For true parallel agent spawning, GPG-signed emergency overrides, OS-level FORBIDDEN_PATHS enforcement, and append-only audit logs, use the **Python CLI** — see the root [`README.md`](../README.md).

Both versions implement the same protocol and produce the same verdict shape. Pick the one that fits your workflow.
