# Brief: Ask Ms. Frizzle

Background for BACKLOG.md (the spec the builder follows). Written 2026-10-18 from a planning conversation with the owner.

## What the owner asked for

A kid-friendly web page on the home network where the owner's kids (elementary school) ask questions and
"Ms. Frizzle" answers. It should promote curiosity and learning, feel like a character rather than a chatbot (the kids
shouldn't really know it's an LLM), and have firm but polite guardrails on what it will answer.

- Typed chat first. Often the parent types the question and reads the answer aloud. Voice is wanted later.
- No profiles. Kids start fresh each time; 1–2 follow-up questions are typical. A hidden transcript is kept for the
  parent to look over.
- Starts on the owner's local model (llm-box vLLM, currently `thinkingcap38-27b`). A Claude API option comes later, with
  a way to pick the model and see whether the local 27B keeps up with basic kids' questions.
- Launched from project-gateway (sibling folder). Web app with mobile support; tablet/phone later; eventually part
  of a Home Assistant wall panel of family apps.
- Magic School Bus content: not needed for answers. One UI touch: sometimes suggest an episode to watch.

## How a question becomes an answer (the architecture decision)

A fixed pipeline in ordinary code, not an agent and not a CLI:

```
kid types question
  → server validates it (length, empty)
  → call 1, "sort": small JSON-only prompt, thinking off → learning | chat | family | grownup | off_limits
  → family / grownup / off_limits: a fixed, parent-written reply from config. The model never writes these.
  → learning / chat: call 2, "answer": the Ms. Frizzle prompt + the last few exchanges, thinking off
  → code checks the answer: strip markdown, banned words → retry once → fixed fallback; cut to a length cap
  → code picks a matching episode by keywords (no model involved)
  → saved to the transcript, shown to the kid
```

Why not a router model or a CLI: the code decides every step, so each step is testable and fast. A model "deciding
what to do next" adds latency and new ways to fail, and kids don't need tools. `claude -p` and similar CLIs are agents
for coding: slow to start, with tools this app must not have. The sort call is the small, bounded version of "the
local model reads the question and decides": it picks one of five labels, and code acts on the label.

Later the same seam takes a second provider (Anthropic Messages API) with no change to the pipeline: providers are
config entries, and the parent page picks the active one.

## Roadmap (not in v1)

- **v1.1 Claude API**: provider `type = "anthropic"` (Sonnet or Haiku), key from an env var; a parent-page "compare"
  box that runs one question through two providers side by side; a monthly spend cap.
- **v1.2 Voice input**: browser speech recognition needs HTTPS (or localhost), so first serve over HTTPS
  (Tailscale cert or Caddy). Later local Whisper/Piper, possibly the Home Assistant voice stack (Wyoming).
- **Wall panel**: a Home Assistant dashboard with family apps as tiles or webpage cards. Project-gateway stays the
  developer dashboard (its Start/Terminal buttons should not be on a LAN-facing wall screen).

## What was in archive/ (removed 2026-12-29)

The first version of this project: an Open WebUI DuckDuckGo plugin, a Copilot agent persona (its rules were carried into
`content/prompts/answer.md`), fandom wiki pages and seven episode transcripts. The app never read any of it; the folder
was deleted to keep the public repo free of third-party text. It is still in git history at `d8a4fd1` if ever needed.
