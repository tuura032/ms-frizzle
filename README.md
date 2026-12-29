# Ask Ms. Frizzle

A small web app for the home network. An elementary-school kid types a question and Ms.
Frizzle, a warm, curious science teacher, answers in a few kid-sized sentences, sometimes
with a "watch next" Magic School Bus episode card and a read-aloud button.

Every question goes through a fixed pipeline: a small "sort" call labels it (learning,
chat, family, grownup, off_limits); unsafe or grown-up topics get a fixed, parent-written
reply from config; only learning and small-talk questions reach the answer prompt. Code
checks every answer (markdown stripped, banned words, length cap) before the kid sees it,
and a keyword match in plain code picks the episode card. A PIN-gated settings page
(`/parent`, reached by the gear in the corner) shows the hidden transcript, picks the model
provider, and chooses the spoken voice. The kid page never shows model names, provider names, or "AI".

Kids can also *ask* by voice: a mic button records a clip and a local Whisper service turns it
into a question (the kid still taps Ask!, since child speech is imperfectly recognized). Answers
can be read aloud by one warm server voice on every device, with the browser's own voice as the
fallback. Both are optional — see the environment variables below.

## Run

Python (serves on `0.0.0.0:8430`, reachable from other devices on the LAN):

    pip install -r requirements.txt
    python -m frizzle serve            # --port N to override the config port

Docker:

    docker compose up -d --build       # http://<host>:8430

Tests, smoke test and end-to-end QA journeys (no real model needed):

    python -m pytest
    python scripts/smoke.py            # real HTTP with a fake model
    python scripts/qa.py               # six user journeys, 30 checks, exits non-zero on failure

## Voice and hearing (all optional, all environment)

| Variable | Default | Meaning |
|---|---|---|
| `FRIZZLE_TRANSCRIBE_URL` | *(empty)* | Whisper service; empty hides the mic button |
| `FRIZZLE_TRANSCRIBE_MODEL` | `whisper-1` | model name sent to that service |
| `FRIZZLE_SPEECH_URL` | *(empty)* | Kokoro TTS; empty uses the device's own voices |
| `FRIZZLE_SPEECH_VOICE` | `af_heart` | default voice until someone picks one in Settings |
| `FRIZZLE_SPEECH_SPEED` | `1.05` | clamped to 0.5–2.0 |
| `FRIZZLE_AUDIO_DIR` | `data/audio` | where spoken answers are cached |

`docker compose up` starts both services (`whisper`, `kokoro`) already wired to these.
The mic needs a secure context, so serve over HTTPS (or localhost) for voice input.

## Config: `config/frizzle.toml`

- `[app]`: `port`, `parent_pin` (settings page), `max_question_chars`, `max_words`
  (answer length cap), `history_turns` (earlier exchanges sent with a follow-up),
  `transcript_days` (older turns are deleted at startup), `episode_threshold` (minimum
  match score for an episode card), `default_provider`.
- `[[providers]]`: `id`, `label`, `type` (`"openai"` = any OpenAI-compatible server;
  `"anthropic"` is reserved for v1.1), `base_url`, `model` (`"auto"` asks the server),
  `api_key_env` (name of an env var holding a key; empty = no key). The active provider
  can be switched in Settings; the choice is stored in the DB.
- `[canned]`: the five fixed replies (`off_limits`, `family`, `grownup`, `fallback`,
  `unavailable`). The model never writes these; edit them to your voice.
- `[filters].banned`: whole words/phrases, case-insensitive. A hit in an answer is
  retried once, then replaced by the fallback.
- `[starters].questions`: the "try asking" buttons on the kid page.

## Prompts and episodes: `content/`

- `prompts/answer.md` is who Ms. Frizzle is; `prompts/classify.md` is the sort call.
  Edit by hand, then rerun the eval (below) to make sure the model still behaves.
- `episodes.json` is the watch-next list: `id`, `display`, `code`, `topic`, `keywords`.
  Multi-word keywords must appear in order in the question or answer; a card is shown
  when the score reaches `episode_threshold`, at most once per conversation.
- `art/` (optional) swaps the pictures: drop in `hero.png` (start-screen picture) and/or
  `avatar.png` (round face in the header and answers). jpg, webp, gif and svg work too.
  Without them the built-in bus and teacher drawings are used. With Docker, `content/` is
  mounted, so a restart (`docker compose restart`) picks them up; no rebuild needed.

## Eval

`evals/cases.toml` is a fixed set of questions with expected labels, episode cards, and
rubric points a human grades by reading. Run it against the live provider:

    python -m frizzle eval                 # default provider
    python -m frizzle eval --provider ID   # a specific provider from config
    python -m frizzle eval --only 3        # just case 3

Per case it prints `#n PASS|FAIL kind=... (want ...) source=... words=... episode=...
ms=...`, the answer, and each rubric line as `[ ]` to tick by hand; the last line is
`Score: x/y checks`. The same data is written to `data/evals/<timestamp>.json`, and every
model call is logged to `data/llm.jsonl`. The command always exits 0; if the model box is
unreachable, the cases fail cleanly. Rerun the eval after every prompt, config, or model
change.

## Fact check: export the answers

The local model gets the core facts right but can slip on extra details. Export the
recent model answers to a Markdown file, then paste or attach the file in a Claude Code
session and let it grade each answer (the file's header says how to reply: its number
and ok / check / wrong, plus a short note for check or wrong). The export never calls
the model; only learning answers are included (canned, chat and error turns are left
out).

    python -m frizzle export                    # last 7 days, max 500, data/exports/answers-<date>.md
    python -m frizzle export --days 30 --limit 200 --out my-check.md

## Roadmap (not in v1)

- **v1.1 Claude API**: provider `type = "anthropic"` (Sonnet or Haiku), a parent-page
  "compare" box that runs one question through two providers side by side, a monthly
  spend cap.
- **v1.2 Voice input**: browser speech recognition needs HTTPS first (Tailscale cert or
  Caddy); later local Whisper/Piper, possibly the Home Assistant voice stack.
- **Wall panel**: a Home Assistant dashboard with the family apps as tiles; this app
  becomes one of them.
