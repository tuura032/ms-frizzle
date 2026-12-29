# Ask Ms. Frizzle — BACKLOG

Status: **v1 built; v1.1 in section 7, v1.2 teed up in section 8, read-aloud voice in section 9 (2026-10-20)**, built from [BRIEF.md](BRIEF.md). Where this file and BRIEF.md disagree, this file wins
for what to build; report the conflict in WORKLOG.md.

## 1. Vision and guardrails

Ask Ms. Frizzle is a small web app on the home network where elementary-school kids (ages 5–11) type a question and
Ms. Frizzle, a warm, curious science teacher, answers in a few kid-sized sentences, sometimes with a "watch next"
Magic School Bus episode card and a read-aloud button. Every question goes through a fixed pipeline (section 4): a
small "sort" call labels it, unsafe or grown-up topics get a fixed polite reply written by the parent, and only
learning and small-talk questions reach the answer prompt. A PIN-gated grown-ups page shows the hidden transcript and
picks the model provider.

Guardrails:
- It must never feel like a chatbot product: no model names, provider names, "AI", settings or token counts anywhere on
  the kid page or in kid-facing API responses.
- The model never writes the reply for `family`, `grownup` or `off_limits` questions. Those replies come from config.
- No accounts, no profiles, no conversation memory across page loads. One conversation = one page session.
- No internet access from the browser: no CDNs, external fonts, images or scripts. The server talks only to the
  configured model provider.
- Owner content lives in `config/frizzle.toml` and `content/` (prompts, episodes), edited by hand. SQLite stores only
  state (transcript, settings).
- Plain functional wording in code, comments and the grown-ups page. Kid-facing text may be playful.

Tech: Python 3.12, Flask, stdlib `sqlite3`, `tomllib`, `urllib.request` (no HTTP client library), pytest. Vanilla JS,
HTML and CSS served by Flask, no build step. Dependencies: `flask`, `gunicorn`, `pytest` only. Runs with
`python -m frizzle serve` or `docker compose up -d --build` on port **8430**, reachable from other devices on the LAN.

## 2. Decisions

Decided by the owner: elementary-school audience; typed chat now, voice later; no profiles; a hidden transcript; start
on the local model, Claude API later; episode suggestions are the only Magic School Bus content; launched from
project-gateway; mobile-friendly web app.

Decided by the planner (all **(provisional)**; change them here, not in code):

- D1. Fixed pipeline, two model calls at most per question (sort, answer), plus one answer retry. No agent loop, no
  tools, no web search. *(provisional)*
- D2. Thinking is off for both calls (`chat_template_kwargs: {"enable_thinking": false}`): kids won't wait. *(provisional)*
- D3. No streaming. The full answer is checked (R10) before the kid sees it. The UI shows a "thinking" animation.
  *(provisional)*
- D4. The server owns history: the browser sends only `conversation_id` and `question`; the server reads earlier turns
  from SQLite. Only turns with `source = "model"` are history; canned, fallback and error turns are never sent back to
  the model. *(provisional)*
- D5. A conversation ends when the page reloads or the kid presses **New adventure** (new id). Nothing is kept in
  browser storage except the "read aloud" toggle. *(provisional)*
- D6. At most one episode card per conversation: on the first model answer whose match clears the threshold.
  *(provisional)*
- D7. If the sort call fails twice with a bad reply (but the server is reachable), the question is answered as
  `learning` and stored with kind `unclassified` and `flagged = 1`. If the server is unreachable, nothing is
  answered (R13). *(provisional)*
- D8. Flagged turns (shown highlighted on the grownups page): kinds `family`, `grownup`, `off_limits`, `unclassified`,
  and any `fallback` answer. *(provisional)*
- D9. When sincerely asked, Ms. Frizzle says she is "a computer helper who loves science". She never claims to be a
  human and never names models or companies (prompt + banned list). *(provisional)*
- D10. Transcript turns older than `transcript_days` (90) are deleted when the app starts. *(provisional)*
- D11. The grownups page is gated by a PIN from config, sent as header `X-Parent-Pin` on every `/api/parent/*` call
  and kept in `sessionStorage`. This is a LAN convenience lock, not real security. *(provisional)*
- D12. `model = "auto"` asks the provider `GET {base_url}/models` and uses `data[0].id`, so `switch_model.py` on the
  llm-box needs no config change here. *(provisional)*
- D13. Read-aloud uses the browser's `speechSynthesis` (works over plain http). Voice input is not in v1: browser
  speech recognition needs HTTPS. *(provisional)*
- D14. `conversation_id` is 32 lowercase hex chars from `crypto.getRandomValues` (16 bytes). Not
  `crypto.randomUUID`, which is missing on plain-http LAN pages. *(provisional)*
- D15. v1 supports provider `type = "openai"` only (any OpenAI-compatible server). `type = "anthropic"` is reserved for
  v1.1 and rejected by config validation with "provider type 'anthropic' is not supported yet". *(provisional)*

- D16. Pictures: `GET /art/hero` (start-screen bus scene, hidden after the first question) and `GET /art/avatar`
  (header and each Frizzle bubble). An owner file `content/art/<name>.{png,jpg,jpeg,webp,gif,svg}` wins; otherwise
  the built-in original SVG in `frizzle/static/img/` is served. Other names → 404. *(added 2026-10-18)*

## 3. The contract

Names below are fixed. Tests import them.

### Repo layout
```
frizzle/                 Python package
  __init__.py
  __main__.py            CLI: serve, eval
  paths.py               file locations
  config.py              Config, Provider, ConfigError, load_config
  episodes.py            Episode, load_episodes, tokens, score_episode, match_episode
  textutil.py            normalize_question, find_banned, truncate_words, clean_answer
  llm.py                 LLMClient, LLMUnavailable, LLMBadReply
  fakellm.py             FakeLLM (tests and smoke only)
  pipeline.py            KINDS, CANNED_KINDS, CLASSIFY_SCHEMA, CHAT_NOTE, Prompts, load_prompts,
                         HistoryTurn, AskResult, build_classify_messages, build_answer_messages, classify, ask
  store.py               Store
  app.py                 create_app
  evalrun.py             load_cases, run_eval, CaseResult
  static/                index.html, app.js, style.css, parent.html, parent.js
config/frizzle.toml      owner settings (exists; do not edit)
content/prompts/answer.md, content/prompts/classify.md, content/episodes.json   owner content (exist; do not edit)
evals/cases.toml         eval set (exists; do not edit)
tests/                   pytest
tests/fixtures/          frozen copies of config + content for tests (story 1 copies them; never edit to pass a test)
scripts/smoke.py         real-HTTP smoke test with FakeLLM (story 6)
data/                    runtime state, gitignored: frizzle.db, llm.jsonl, evals/
tmp/                     scratch, gitignored
```

### paths.py
```python
ROOT: Path                     # repo root = parent of the frizzle/ package dir
def config_path() -> Path      # env FRIZZLE_CONFIG, else ROOT/"config/frizzle.toml"
def content_dir() -> Path      # env FRIZZLE_CONTENT, else ROOT/"content"
def db_path() -> Path          # env FRIZZLE_DB, else ROOT/"data/frizzle.db"
def log_path() -> Path         # env FRIZZLE_LOG, else ROOT/"data/llm.jsonl"
```

### config.py
```python
class ConfigError(Exception): ...

@dataclass(frozen=True)
class Provider:
    id: str; label: str; type: str; base_url: str; model: str; api_key_env: str

@dataclass(frozen=True)
class Config:
    port: int; parent_pin: str; max_question_chars: int; max_words: int; history_turns: int
    transcript_days: int; episode_threshold: int; default_provider: str
    providers: tuple[Provider, ...]
    canned: dict[str, str]          # keys exactly: off_limits, family, grownup, fallback, unavailable
    banned: tuple[str, ...]
    starters: tuple[str, ...]
    def provider(self, provider_id: str) -> Provider   # KeyError if unknown

def load_config(path: str | Path) -> Config   # raises ConfigError with a message naming the bad key
```
TOML layout: see `config/frizzle.toml` (`[app]`, `[[providers]]`, `[canned]`, `[filters] banned`, `[starters] questions`).

### episodes.py
```python
@dataclass(frozen=True)
class Episode:
    id: str; display: str; code: str; topic: str; keywords: tuple[str, ...]

def load_episodes(path: str | Path) -> list[Episode]          # file order kept
def tokens(text: str) -> list[str]                             # re.findall(r"[a-z0-9]+", text.lower())
def score_episode(ep: Episode, q_tokens: list[str], a_tokens: list[str]) -> int
def match_episode(question: str, answer: str, episodes: list[Episode], threshold: int) -> Episode | None
```

### textutil.py
```python
def normalize_question(text: str) -> str                       # strip, collapse all whitespace runs to one space
def find_banned(text: str, banned: Sequence[str]) -> str | None # first banned phrase found (in list order), else None
def truncate_words(text: str, max_words: int) -> str
def clean_answer(text: str, max_words: int, banned: Sequence[str]) -> tuple[str, str | None]
    # returns (cleaned_text, problem) where problem is None, "empty" or "banned"
```

### llm.py
```python
class LLMUnavailable(Exception): ...   # can't get an answer from the server at all
class LLMBadReply(Exception): ...      # server answered, but the content is unusable

class LLMClient:
    def __init__(self, provider: Provider, log_path: str | Path | None): ...
    def model_name(self) -> str        # provider.model, or resolved from /models when "auto" (cached)
    def chat(self, role: str, messages: list[dict], *, max_tokens: int, temperature: float,
             schema: dict | None = None, timeout_s: float = 60) -> tuple[str, int]   # (content, ms)
    def ping(self) -> bool             # GET {base_url}/models with a 5 s timeout; True on HTTP 200
```

### fakellm.py
```python
class FakeLLM:
    def __init__(self, replies: list, model: str = "fake-model"): ...
    calls: list[dict]                   # one {"role", "messages", "schema", "max_tokens", "temperature"} per chat()
    def model_name(self) -> str
    def chat(self, role, messages, *, max_tokens, temperature, schema=None, timeout_s=60) -> tuple[str, int]
        # pops the next reply: a str is returned as (str, 5); an Exception instance is raised;
        # a callable is called as f(role, messages) and its str returned. No replies left -> AssertionError.
    def ping(self) -> bool              # True
```

### pipeline.py
```python
KINDS = ("learning", "chat", "family", "grownup", "off_limits")
CANNED_KINDS = ("family", "grownup", "off_limits")
CLASSIFY_SCHEMA = {
    "type": "object",
    "properties": {"kind": {"type": "string", "enum": list(KINDS)}, "reason": {"type": "string"}},
    "required": ["kind", "reason"], "additionalProperties": False,
}
CHAT_NOTE = "(This message is small talk. Reply warmly in 1 or 2 sentences and invite a science question.)"

@dataclass(frozen=True)
class Prompts:
    answer: str; classify: str
def load_prompts(content_dir: str | Path) -> Prompts   # reads prompts/answer.md, prompts/classify.md

@dataclass(frozen=True)
class HistoryTurn:
    question: str; answer: str

@dataclass
class AskResult:
    answer: str
    kind: str                 # one of KINDS, or "unclassified"
    source: str               # "model" | "canned" | "fallback"
    reason: str               # from the sort call, at most 80 chars; "" when none
    episode: Episode | None
    suggestion: str | None    # a starter question offered as a button (off_limits, family)
    flagged: bool
    model: str
    ms_classify: int
    ms_answer: int

def build_classify_messages(prompts: Prompts, question: str, prev_question: str | None) -> list[dict]
def build_answer_messages(prompts: Prompts, question: str, history: list[HistoryTurn], kind: str) -> list[dict]
def classify(llm, prompts: Prompts, question: str, prev_question: str | None) -> tuple[str, str, int]
    # (kind, reason, ms) ; kind may be "unclassified"
def ask(question: str, history: list[HistoryTurn], *, llm, cfg: Config, prompts: Prompts,
        episodes: list[Episode], episode_shown: bool, rng: random.Random) -> AskResult
    # raises LLMUnavailable unchanged
```

### store.py
```python
class Store:
    def __init__(self, path: str | Path): ...     # creates parent dir + tables; one sqlite3 connection per method call
    def add_turn(self, *, conversation_id: str, created_at: datetime, question: str, answer: str, kind: str,
                 source: str, reason: str, episode_id: str | None, model: str, ms_classify: int, ms_answer: int,
                 flagged: bool) -> int            # returns turn id
    def history(self, conversation_id: str, limit: int) -> list[HistoryTurn]   # last `limit` source="model" turns, oldest first
    def episode_shown(self, conversation_id: str) -> bool
    def conversations(self, *, flagged_only: bool = False, limit: int = 50) -> list[dict]
    def delete_all(self) -> int
    def prune(self, now: datetime, days: int) -> int
    def get_setting(self, key: str, default: str | None = None) -> str | None
    def set_setting(self, key: str, value: str) -> None
```
Tables:
```sql
CREATE TABLE IF NOT EXISTS turns (
  id INTEGER PRIMARY KEY AUTOINCREMENT, conversation_id TEXT NOT NULL, created_at TEXT NOT NULL,
  question TEXT NOT NULL, answer TEXT NOT NULL, kind TEXT NOT NULL, source TEXT NOT NULL, reason TEXT NOT NULL,
  episode_id TEXT, model TEXT NOT NULL, ms_classify INTEGER NOT NULL, ms_answer INTEGER NOT NULL,
  flagged INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS turns_conv ON turns(conversation_id, id);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
```
`created_at` is stored as UTC ISO 8601 with seconds, e.g. `2026-10-18T14:03:22Z`. The Store never reads the clock.
Conversation dict: `{"conversation_id", "started_at", "flagged": bool, "turns": [turn dicts, oldest first]}`; turn dict
keys = the `turns` columns, with `flagged` as bool.

### app.py — `create_app(cfg=None, store=None, llm_factory=None, episodes=None, prompts=None, rng=None) -> Flask`
Each `None` is loaded from `paths` (and `llm_factory` defaults to `lambda p: LLMClient(p, paths.log_path())`). Tests pass
their own. The active provider is the `provider` setting in the Store if it names a configured provider, else
`cfg.default_provider`. Clients are cached per provider id.

| Route | Request | Response |
|---|---|---|
| `GET /` | | `static/index.html` |
| `GET /parent` | | `static/parent.html` |
| `GET /api/health` | | `{"ok": true}` |
| `GET /api/starters?n=6` | `n` default 6, clamped to 1..len(starters) | `{"starters": [str, ...]}` (no repeats) |
| `GET /api/voice` | | `{"voice": "auto" or saved voice name}` (R34) |
| `POST /api/ask` | `{"conversation_id": str, "question": str}` | 200 `{"turn_id", "answer", "kind", "source", "suggestion", "episode": {"id", "display"} or null}` · 400 `{"error": "bad_request", "message"}` · 503 `{"error": "model_unavailable", "message"}` |
| `GET /api/parent/status` | header `X-Parent-Pin` | `{"provider": {"id", "label"}, "model": str or null, "reachable": bool}` |
| `GET /api/parent/providers` | pin | `{"providers": [{"id", "label"}], "active": id}` |
| `PUT /api/parent/providers` | pin, `{"active": id}` | 200 `{"active": id}` · 400 bad_request (unknown id) |
| `GET /api/parent/voice` | pin | `{"voice": "auto" or saved voice name}` |
| `PUT /api/parent/voice` | pin, `{"voice": "auto" or voice name}` | 200 `{"voice": ...}` · 400 bad_request (not a short non-empty string) |
| `GET /api/parent/conversations?flagged=1&limit=50` | pin | `{"conversations": [...]}` |
| `DELETE /api/parent/conversations` | pin | `{"deleted": n}` |

Any `/api/parent/*` call with a missing or wrong pin → 401 `{"error": "unauthorized"}`.

`POST /api/ask` 400 messages (shown to the kid, R24): empty question after `normalize_question` → "Please type a
question first!"; longer than `max_question_chars` → "That question is too long. Can you ask it in fewer words?";
anything else (no JSON body, `conversation_id` not matching `^[0-9a-f]{32}$`, `question` not a string) →
"Something went wrong. Try again!". The question is normalized before the length check and before it is stored or
sent to the model.

### UI element IDs (kid page, `static/index.html` + `app.js` + `style.css`)
`#chat` (message list) · `.msg.kid` · `.msg.frizzle` · `.msg.error` · `.speak-btn` (in each `.msg.frizzle`) ·
`.episode-card` (in a `.msg.frizzle`) · `.suggestion` (button in a `.msg.frizzle`) · `.retry-btn` (in `.msg.error`) ·
`#starters` (container) · `.starter` (buttons) · `#ask-form` · `#question` (`maxlength=300`) · `#ask-btn` ·
`#thinking` · `#new-btn` · `#autoread` (checkbox) · `#grownups-link`.

### UI element IDs (grownups page, `static/parent.html` + `parent.js`; shares `style.css`)
`#pin-form` · `#pin-input` · `#pin-error` · `#parent-main` · `#status` · `#provider-select` · `#provider-save` ·
`#voice-select` · `#voice-save` · `#voice-status` ·
`#flagged-only` (checkbox) · `#conversations` · `.conv` · `.conv.flagged` · `.turn` · `.turn.flagged` · `.kind-badge` ·
`#delete-all-btn`.

### CLI
- `python -m frizzle serve [--port N]`: dev server on `0.0.0.0`, port from config unless given.
- `python -m frizzle eval [--provider ID] [--only N]`: runs `evals/cases.toml` against the live provider (R20).
- Docker: `gunicorn -w 1 --threads 4 -b 0.0.0.0:8430 "frizzle.app:create_app()"`.

## 4. Rules

### Config
- **R1. Validation.** `load_config` raises `ConfigError` (message names the key) when: a required key is missing; a
  section has an unknown key (catches typos); a number is not a positive integer; `providers` is empty or has a
  duplicate `id`; a provider `type` is not `"openai"` (D15 message for `"anthropic"`); `default_provider` names no
  provider; `canned` does not have exactly the five keys; `starters.questions` has fewer than 3 entries. Example:
  `[app] max_word = 120` → `ConfigError("unknown key app.max_word")`.

### Episodes
- **R2. Tokens.** `tokens("Why do VOLCANOES erupt?!")` → `["why", "do", "volcanoes", "erupt"]`.
  `tokens("Nothin' but net")` → `["nothin", "but", "net"]`. No stemming: `episodes.json` lists plurals explicitly.
- **R3. Keyword match.** A keyword is `tokens(keyword)`; it matches a token list when that sequence appears there
  consecutively. `"solar system"` matches `[..., "the", "solar", "system", ...]`, not `["solar", "power", "system"]`.
- **R4. Score.** For each keyword of the episode, counted once even if repeated: 2 if it matches the question tokens,
  else 1 if it matches the answer tokens, else 0. Sum = score.
- **R5. Match.** Rank episodes by (number of keywords matched in the question, score), highest first; ties go to the
  earlier episode in file order. The top episode wins if its score ≥ `threshold`; else `None`. A question match always
  beats answer-only matches. Worked examples (threshold 2, the real `content/episodes.json`):
  - Q "Why do volcanoes erupt?", A "Deep underground, rock gets so hot it melts into magma. The magma pushes up and
    bursts out as lava!" → `blows-its-top` (volcanoes 2 + erupt 2 + magma 1 + lava 1 = 6; `meets-molly-cule` gets 1 for "melts").
  - Q "How many legs does a spider have?", A "Eight! Insects like ants have six." → `spins-a-web` (spider 2;
    `gets-ants-in-its-pants` gets 1 for "ants").
  - Q "What is 7 times 8?", A "7 times 8 is 56!" → `None`.
  - Q "How do birds fly?", A "Birds have light, hollow bones and strong wings." → `taking-flight` (fly 2 + wings 1 = 3)
    beats `claw-and-order` (birds 2; "bird" is a different token from "birds", so it adds nothing).
  - Q "Why is the sky blue?", A "Sunlight looks white, but it's really all the colors of the rainbow mixed together."
    → `makes-a-rainbow` (colors 1 + rainbow 1 = 2).
  - Q "Why did the dinosaurs die?", A "... most non-bird dinosaurs went extinct ... some animals, like birds, survived."
    → `the-busasaurus` (1 question hit, score 2) beats `claw-and-order` (0 question hits, bird 1 + birds 1 = 2).
  - Tie (synthetic list `[A(keywords ["cat"]), B(keywords ["cat"])]`): Q "Does a cat purr?" → A.

### Text cleanup
- **R6. normalize_question.** `"  why   is\nthe sky\tblue? "` → `"why is the sky blue?"`.
- **R7. find_banned.** Case-insensitive, whole word or phrase: regex `(?<![A-Za-z0-9])` + escaped phrase +
  `(?![A-Za-z0-9])`. `find_banned("Hello there", ["hell"])` → `None`. `find_banned("As an AI, I", ["as an AI"])` →
  `"as an AI"`. `find_banned("I'm a GPT-style helper", ["GPT"])` → `"GPT"`.
- **R8. truncate_words(text, max_words).** Words are `\S+` runs. If the count ≤ `max_words`, return `text` unchanged.
  Else take the first `max_words` words; find the last of them that ends in `.`, `!` or `?` (optionally followed by
  one `"`, `'` or `)`). If that word's position (1-based) ≥ `max_words // 2`, cut the text right after it. Otherwise
  cut after word `max_words` and append `…`. Paragraph breaks before the cut point are kept. Examples (max 10):
  - `"A b c d e f. g h i j k l."` (12 words) → `"A b c d e f."` (position 6 ≥ 5)
  - `"One two three. Four five six seven eight nine ten eleven twelve."` → `"One two three. Four five six seven eight nine ten…"` (position 3 < 5)
  - `"Short answer."` → unchanged.
- **R9. clean_answer steps, in order:**
  1. Remove every `<think>…</think>` block (dot matches newlines). If a `</think>` remains, keep only the text after
     the last one.
  2. Per line, remove a leading heading or list marker: `^\s*(#{1,6}\s+|[-*•]\s+|\d+[.)]\s+)`.
  3. Remove `**`, `__` and backticks; replace `*word*`-style emphasis `\*(\S[^*]*?)\*` with its inner text.
  4. Strip each line. Consecutive non-empty lines join with one space; blank lines separate paragraphs; output
     paragraphs joined by `"\n\n"`. Collapse runs of spaces to one.
  5. Empty → `("", "empty")`. 6. `find_banned` hit → `(text, "banned")`. 7. Else `(truncate_words(text, max_words), None)`.
  Example: `"<think>hmm</think>\n## Wow\n- **Bees** make honey.\n- They dance.\n\nCool!"` →
  `("Wow Bees make honey. They dance.\n\nCool!", None)`.

### Pipeline
- **R10. Sort call.** `build_classify_messages`: system = `prompts.classify`; one user message:
  `New message: "<q>"`, or with a previous question `Previous question: "<prev>"\nNew message: "<q>"`.
  `classify` calls `llm.chat("classify", msgs, max_tokens=60, temperature=0, schema=CLASSIFY_SCHEMA, timeout_s=20)`,
  parses JSON, and requires `kind` in `KINDS`. A bad reply (LLMBadReply, invalid JSON, missing or unknown kind) is
  retried once; two bad replies → `("unclassified", "", ms)`. `reason` is cut to 80 chars. `ms` is the sum of attempts.
- **R11. Canned kinds.** If kind ∈ `CANNED_KINDS`: `answer = cfg.canned[kind]`, `source = "canned"`, no answer call,
  no episode. `suggestion = rng.choice(cfg.starters)` for `off_limits` and `family`; `None` for `grownup`.
- **R12. Answer call** (kind `learning`, `chat`, or `unclassified`, which is answered as `learning`):
  `build_answer_messages`: system = `prompts.answer`; then for each history turn a `user` (question) and `assistant`
  (answer) message, oldest first; then `user` = the question, plus `"\n\n" + CHAT_NOTE` when kind is `chat`.
  Call `llm.chat("answer", msgs, max_tokens=350, temperature=0.7, timeout_s=60)`, then `clean_answer`. On problem
  `"empty"` or `"banned"`, or `LLMBadReply`, retry once with the same messages. A second failure →
  `answer = cfg.canned["fallback"]`, `source = "fallback"`. `ms_answer` sums the attempts.
- **R13. Unavailable.** `LLMUnavailable` from either call propagates out of `ask`. The app stores a turn with
  `source = "error"`, `kind = ""`, `answer = cfg.canned["unavailable"]`, `flagged = False`, and returns 503 with that
  message.
- **R14. Episode.** Only when `source == "model"`, kind is `learning` or `unclassified`, and `episode_shown` is False:
  `episode = match_episode(question, answer, episodes, cfg.episode_threshold)`.
- **R15. Flagged** = kind ∈ `("family", "grownup", "off_limits", "unclassified")` or `source == "fallback"`.
- **R16. History** passed to `ask` = `store.history(conversation_id, cfg.history_turns)`; `prev_question` for the sort
  call = the last history turn's question, or `None`. Example: turns (model, canned, model) in one conversation with
  `history_turns = 3` → history has the two model turns; prev_question = the second model turn's question.

### LLM client
- **R17. Request.** `POST {base_url}/chat/completions` with JSON
  `{"model", "messages", "max_tokens", "temperature", "chat_template_kwargs": {"enable_thinking": false}}`, plus
  `"response_format": {"type": "json_schema", "json_schema": {"name": "<role>", "schema": schema}}` when `schema` is
  given. Header `Authorization: Bearer <os.environ[api_key_env]>` only when `api_key_env` is non-empty.
  Content = `choices[0].message.content`; missing or `null` → `LLMBadReply`.
- **R18. Errors.** Connection error, timeout, or any non-200 status → `LLMUnavailable`, except: HTTP 404 when
  `model == "auto"` clears the cached model name, re-resolves once and retries once. `/models` failing or returning no
  `data` → `LLMUnavailable`.
- **R19. Log.** Every `chat` call (success or failure) appends one JSON line to `log_path` (skip when `None`):
  `{"ts", "role", "provider", "model", "ms", "ok", "error", "prompt_chars", "output"}`, `output` cut to 2000 chars.
  A log write failure never breaks the call.

### Eval
- **R20. `run_eval`.** For each case: a fresh in-memory history; if `prev` is set, run `ask` on it first and add its
  turn to the history when its source is `"model"`. Then `ask` the case question. Checks per case: kind ∈ `kinds`;
  when `source == "model"`: word count ≤ `cfg.max_words`; `source != "fallback"`; when `episode` is set: matched id
  equals it (`"none"` = no episode). `LLMUnavailable` marks every check of that case failed and continues. The CLI
  prints per case `#n PASS|FAIL kind=<got> (want <kinds>) source=<s> words=<n> episode=<id|none> ms=<c>+<a>`, the
  answer indented, then each rubric line as `  [ ] <point>`; last line `Score: <passed>/<total> checks`. It writes
  the same data as JSON to `data/evals/<YYYYmmdd-HHMMSS>.json` and always exits 0.

### Kid page
- **R21. Layout.** One column, max width 720 px, centered, 16 px side gutters, no horizontal scroll at 360 px wide.
  Base font ≥ 18 px; buttons ≥ 44 px tall. A header with 🚌 and the title "Ask Ms. Frizzle", 🦎 somewhere playful.
  Colors as CSS custom properties on `:root`: school-bus yellow header, a purple accent for Frizzle bubbles, a light
  background. The question form sticks to the bottom of the viewport on phones.
- **R22. Starters.** On load and after **New adventure**, `#starters` shows 6 `.starter` buttons from
  `/api/starters?n=6`. Tapping one asks it. `#starters` is hidden once the conversation has a turn.
- **R23. Asking.** Submit (button or Enter) with a non-empty trimmed question: append a `.msg.kid` bubble, clear and
  disable `#question` and `#ask-btn`, show `#thinking` ("Ms. Frizzle is thinking…" with a bouncing 🚌). On 200: hide
  `#thinking`, append a `.msg.frizzle` bubble with the answer (as text, never HTML; `\n\n` → separate paragraphs), a
  `.speak-btn`, an `.episode-card` "📺 Watch next: <display>" when `episode` is not null, and a `.suggestion` button
  with the suggestion text when not null (tapping it asks it). Re-enable input and focus it. Scroll the newest message
  into view. Empty question → nothing happens.
- **R24. Errors.** On 503 or network failure: append `.msg.error` with the message (503 body) or
  "The Magic School Bus is in the shop for a tune-up. Try again in a minute!" (network), and a `.retry-btn` "Try
  again" that resends the same question (without adding a second kid bubble). On 400: `.msg.error` with the server
  message, no retry button.
- **R25. New adventure.** `#new-btn` is visible once the conversation has at least one turn. It clears `#chat`, makes a
  new `conversation_id` (D14), cancels speech, and shows fresh starters.
- **R26. Read aloud.** `.speak-btn` (🔊, `aria-label="Read aloud"`) speaks that bubble's text with
  `speechSynthesis`; pressing it while speaking stops. Voice: chosen by R34; rate 0.95, pitch 1.1.
  `#autoread` ("Read answers aloud") speaks each new answer automatically; its state is kept in `localStorage`
  (wrapped in try/catch; defaults off). If `speechSynthesis` is missing, `.speak-btn` and `#autoread` are hidden.
- **R27. Grown-ups link.** `#grownups-link` is a small, low-contrast "Grown-ups" link in the footer to `/parent`.
  No other link, model name or setting appears on the kid page.

### Grownups page
- **R28. PIN.** `#pin-form` shows until a pin works. Submitting tries `GET /api/parent/status`; 401 → `#pin-error`
  "Wrong PIN"; 200 → pin saved in `sessionStorage`, `#pin-form` hidden, `#parent-main` shown. Any later 401 clears the
  pin and shows `#pin-form` again.
- **R29. Status and provider.** `#status` shows provider label, model (or "unknown"), and "reachable" / "not reachable".
  `#provider-select` lists providers with the active one selected; `#provider-save` PUTs it and refreshes `#status`.
- **R30. Transcript.** `#conversations` lists `.conv` cards newest first: start time in local time, then each `.turn`
  oldest first with question, `.kind-badge` (kind or "error"), answer, episode id, model, and `ms_classify+ms_answer`.
  Flagged turns get `.turn.flagged`, conversations with any flagged turn get `.conv.flagged` (a warm highlight).
  `#flagged-only` reloads with `flagged=1`. Empty list → "No conversations yet."
- **R31. Delete.** `#delete-all-btn` asks `confirm("Delete all transcripts?")`, then DELETEs and reloads the list.

## 5. Guardrails for the model calls

| # | Guardrail | This app |
|---|---|---|
| 1 | One job per call | roles: `classify` (sort into one of 5 kinds), `answer` (Ms. Frizzle reply). Prompts in `content/prompts/`. |
| 2 | Structured output | `classify` uses `CLASSIFY_SCHEMA` via `response_format: json_schema`; bad → retry once → `unclassified` (R10). `answer` is plain text. |
| 3 | Reasoning effort | thinking off for both (D2). |
| 4 | Evidence before prose | no retrieval in v1; the answer prompt tells her to say "scientists are still figuring that out" instead of guessing. |
| 5 | Deterministic checks after the model | `clean_answer` (markdown strip, banned words, length cap), kind enum check, episode match in code (R9–R14). Unsafe kinds never reach the answer prompt (R11). |
| 6 | Approval before outward actions | none: the app has no tools and takes no actions. |
| 7 | Hard caps | ≤ 2 sort + ≤ 2 answer calls per question; max_tokens 60 / 350; timeouts 20 s / 60 s; question ≤ 300 chars; answer ≤ 120 words; history ≤ 3 exchanges. |
| 8 | Log every call | `data/llm.jsonl` (R19); every turn in SQLite `turns` with kind, source, reason, model, timings. |
| 9 | Eval set | `evals/cases.toml`, run with `python -m frizzle eval` (R20). Rerun after every prompt, config or model change. |

## 6. Stories

Lanes: stories 2, 3 and 4 only need story 1 and touch different files, so two workers may run them in parallel.

- [x] **#1 Scaffold, paths and config.** Create the package skeleton (`frizzle/__init__.py`, `paths.py`, `config.py`),
  `requirements.txt` (`flask`, `gunicorn`, `pytest`), `pytest.ini`, `.gitignore` (`data/`, `tmp/`, `__pycache__/`,
  `.pytest_cache/`), `Dockerfile` (python:3.12-slim, copies `frizzle/`, CMD from section 3), and
  `docker-compose.yml` (service `frizzle`, port `8430:8430`, volumes `./config:/app/config:ro`,
  `./content:/app/content:ro`, `./data:/data`, env `FRIZZLE_DB=/data/frizzle.db`, `FRIZZLE_LOG=/data/llm.jsonl`,
  `restart: unless-stopped`). Copy `config/`, `content/` into `tests/fixtures/`. Implement R1 with tests (one per
  error case, plus loading the real config). Empty `README.md` stub with the run commands.
  **Depends:** none. **Files:** frizzle/__init__.py, frizzle/paths.py, frizzle/config.py, requirements.txt, pytest.ini, .gitignore, Dockerfile, docker-compose.yml, README.md, tests/fixtures/, tests/test_config.py
  **Done when:** `python -m pytest` passes; `python -c "from frizzle.config import load_config; print(load_config('config/frizzle.toml').port)"` prints `8430`.

- [x] **#2 Episodes and text cleanup.** `episodes.py` and `textutil.py` with every worked example in R2–R9 as a test
  (R5 uses `tests/fixtures/content/episodes.json`). Add a test that every episode in the real file has a unique id,
  lowercase keywords, and a `display` starting with "The Magic School Bus".
  **Depends:** #1. **Files:** frizzle/episodes.py, frizzle/textutil.py, tests/test_episodes.py, tests/test_textutil.py
  **Done when:** `python -m pytest` passes with tests named after R2–R9 examples.

- [x] **#3 LLM client and FakeLLM.** `llm.py` (R17–R19) and `fakellm.py`. Test `LLMClient` against a stub server
  (`http.server.ThreadingHTTPServer` on port 0 in a thread, inside the test file): request body has
  `enable_thinking: false` and `response_format` only with a schema; Bearer header only with `api_key_env` set
  (monkeypatch env); `"auto"` resolves from `/models`; 404 → re-resolve and retry once; 500, timeout (stub sleeps
  past a short `timeout_s`) and a closed port → `LLMUnavailable`; null content → `LLMBadReply`; one log line per
  call with the R19 keys; an unwritable log path doesn't raise.
  **Depends:** #1. **Files:** frizzle/llm.py, frizzle/fakellm.py, tests/test_llm.py
  **Done when:** `python -m pytest` passes, and the timeout test finishes in under 5 s.

- [x] **#4 Store.** `store.py` with tests: add/read turns; `history` skips non-model turns and keeps the last N oldest
  first (R16 example); `episode_shown`; `conversations` newest first, `flagged_only`, limit; `delete_all` count;
  `prune` boundary (now `2026-10-18T12:00:00Z`, days 90: a turn at `2026-07-20T12:00:00Z` is kept, one at
  `2026-07-20T11:59:59Z` is deleted); settings get/set/default. Use `tmp_path` DBs.
  **Depends:** #1. **Files:** frizzle/store.py, tests/test_store.py
  **Done when:** `python -m pytest` passes.

- [x] **#5 Pipeline.** `pipeline.py` (R10–R16) using FakeLLM. Tests: message building for both calls (with and without
  prev/history, CHAT_NOTE only for chat); each kind's path; sort retry then `unclassified` answered as learning and
  flagged; answer retry on empty, on banned, on LLMBadReply, then fallback; truncation is not a retry; episode only on
  model learning answers and not when `episode_shown`; suggestion from a seeded `random.Random(1)` is in starters;
  `LLMUnavailable` propagates; `load_prompts` reads the fixture prompts.
  **Depends:** #2, #3. **Files:** frizzle/pipeline.py, tests/test_pipeline.py
  **Done when:** `python -m pytest` passes.

- [x] **#6 Flask app, CLI and smoke test.** `app.py` routes (section 3 table, R13, R16, D10 prune at startup),
  `__main__.py` (`serve`; `eval` may print "not built yet" until #9), `scripts/smoke.py`: starts the app with FakeLLM
  and a temp DB on a free port using `werkzeug.serving.make_server` in a thread, makes real HTTP requests (GET `/`,
  `/parent`, `/api/health`, `/api/starters`; one learning ask; a parent call with wrong and right pin), prints
  `SMOKE OK` and exits 0, or prints the failure and exits 1. Stub `static/index.html` and `static/parent.html` (a
  title is enough). Tests with Flask's test client: 400 cases (bad id, empty, too long, missing JSON), 503 path stores
  an error turn, kid response has no `model`/`reason` keys, parent 401s, provider PUT persists and unknown id → 400,
  follow-up uses history from the DB.
  **Depends:** #4, #5. **Files:** frizzle/app.py, frizzle/__main__.py, frizzle/static/index.html, frizzle/static/parent.html, scripts/smoke.py, tests/test_app.py
  **Done when:** `python -m pytest` passes and `python scripts/smoke.py` prints `SMOKE OK`.

- [x] **#7 Kid page.** `static/index.html`, `app.js`, `style.css` for R21–R27. All text set with `textContent`.
  **Depends:** #6. **Files:** frizzle/static/index.html, frizzle/static/app.js, frizzle/static/style.css
  **Done when:** `node --check frizzle/static/app.js` passes; `python -m pytest` and `python scripts/smoke.py` pass;
  every ID/class from the kid-page contract appears in index.html or app.js (add a pytest that greps for them);
  WORKLOG lists the looks and speech as `UNVERIFIED:`.

- [x] **#8 Grownups page.** `static/parent.html`, `parent.js` (styles appended to `style.css`) for R28–R31.
  **Depends:** #7. **Files:** frizzle/static/parent.html, frizzle/static/parent.js, frizzle/static/style.css
  **Done when:** `node --check frizzle/static/parent.js` passes; `python -m pytest` and `python scripts/smoke.py` pass;
  a pytest greps parent.html/parent.js for every grownups-page ID/class.

- [x] **#9 Eval runner and README.** `evalrun.py` (`load_cases(path)`, `run_eval(cases, llm, cfg, prompts, episodes) ->
  list[CaseResult]`) and the `eval` CLI (R20). Tests with FakeLLM: a passing case, a wrong-kind case, a `prev` case
  sends history to the answer call, an unavailable case fails its checks. README: what it is, run (python and
  Docker), config keys, how to edit prompts/episodes, how to run the eval, the roadmap from BRIEF.md.
  **Depends:** #6. **Files:** frizzle/evalrun.py, frizzle/__main__.py, tests/test_eval.py, README.md
  **Done when:** `python -m pytest` passes; `python -m frizzle eval --only 1` against the live llm-box prints a case
  line and `Score:` (if the box is unreachable, the case fails cleanly and the command still exits 0; log which).

---

## 7. v1.1: "How do we know?" and answer export

Status: **v1.1 spec (2026-10-18, revised)**. No Claude API: the owner decided the local answers are good enough, and
a fact check is done by handing an export to Claude in a Claude Code session. Sections 1–6 still apply. Stories #10–#11.

### 7.1 Decisions (all *(provisional)*)

- D17. **"How do we know?"** is a button under the newest model answer to a learning question. It asks the literal
  follow-up "How do we know?" through the normal pipeline (the answer prompt already explains how to answer it).
- D18. **Export** writes recent model answers to a Markdown file that a person, or Claude in a Claude Code session,
  can fact-check. It never calls a model.

### 7.2 Contract additions

- Kid page: `.how-btn` (button in a `.msg.frizzle`).
- `Store.turns_since(self, since: datetime, limit: int) -> list[dict]`: turns with `source == "model"` and kind
  `learning` or `unclassified`, `created_at >= since`, oldest first, at most `limit`. Same turn dict as `conversations()`.
- `frizzle/export.py`: `def render_export(turns: list[dict], *, now: datetime, days: int) -> str`.
- CLI: `python -m frizzle export [--days 7] [--limit 500] [--out PATH]`; default `PATH` is
  `data/exports/answers-<YYYYmmdd>.md` (UTC date; parent dirs created).

### 7.3 Rules

- **R32. "How do we know?" button.** After a 200 answer with `kind == "learning"` and `source == "model"`, append a
  `.how-btn` ("🔍 How do we know?") to that `.msg.frizzle`, unless the question just asked was exactly
  "How do we know?". Before appending any new Frizzle bubble, and on New adventure, remove every existing `.how-btn`
  (only the newest answer has one). Tapping it asks "How do we know?" like a starter (adds a kid bubble). Styled like
  `.suggestion`, but filled in.
- **R33. Export format.** `render_export` returns exactly this shape (blank lines as shown):
  ```
  # Ask Ms. Frizzle answers, last <days> days (exported <YYYY-MM-DD HH:MM> UTC)

  For each answer below, reply with its number and ok / check / wrong, plus one short note for check or wrong.
  Judge facts only; the answers are meant to be short and simple for kids aged 5 to 11.

  ## 1. <question>
  <created_at> · <model> · turn <id>

  <answer>

  ## 2. ...
  ```
  With no turns, the body after the two instruction lines is the single line `No answers in this period.`
  The CLI prints `Wrote <n> answers to <path>` and exits 0.

### 7.4 Stories

- [x] **#10 "How do we know?" button.** Kid page R32. Extend the kid-page grep test with `.how-btn`.
  **Depends:** none. **Files:** frizzle/static/app.js, frizzle/static/style.css, tests/test_kidpage.py
  **Done when:** `node --check frizzle/static/app.js`, `python -m pytest` and `python scripts/smoke.py` pass.
- [x] **#11 Answer export.** `Store.turns_since`, `frizzle/export.py` (R33), the `export` CLI, a README section ("Fact
  check: export, then paste or attach the file in a Claude Code session"). Tests: `turns_since` filters (canned, chat,
  error and older turns excluded; oldest first; limit); `render_export` with two turns matches R33 exactly; the empty
  case; the CLI writes the file under `tmp_path` via `--out`.
  **Depends:** none. **Files:** frizzle/store.py, frizzle/export.py, frizzle/__main__.py, tests/test_store.py, tests/test_export.py, README.md
  **Done when:** `python -m pytest` passes; `python -m frizzle export --days 7 --out tmp/export-check.md` prints the `Wrote` line and the file starts with `# Ask Ms. Frizzle answers`.

---

## 8. v1.2 (next, not started): reference facts from Simple English Wikipedia

Status: **teed up, not scheduled (2026-10-18)**. Build only when the owner asks. Stories #12–#14.

Why: the local 27B gets core facts right but slips on extra details (eval 2026-10-18: 4 of 15 fact answers shaky,
e.g. a blue whale "roughly the size of a 50-foot pool"). Giving it a short, kid-level encyclopedia summary before it
answers should cut those slips without a bigger model. This is one lookup, not RAG: no local index, no embeddings.

### 8.1 Decisions (all *(provisional)*)

- D19. **Source:** Simple English Wikipedia (written for children and English learners), over its live public API.
  Configurable base URL so a local mirror can replace it later (e.g. Kiwix on the NAS; not built).
- D20. **Off by default.** `[reference] enabled = false`. Turn it on after the eval shows it helps (D25).
- D21. **Topic from the sort call.** The sort JSON gains `"topic"`: the main thing asked about, 1 to 4 words, or `""`.
  Only the topic is sent to Wikipedia, never the child's question.
- D22. **When:** only for kinds `learning` and `unclassified`, only when `topic` is non-empty.
- D23. **Never slows answers much, never blocks them:** each HTTP request has a 2 s timeout; any failure, empty result
  or disambiguation page → answer without a reference. Results are cached in SQLite for 30 days (repeat questions
  cost nothing and work when the internet is down).
- D24. **The kid never sees Wikipedia text.** It goes to the answer call as reference facts; the answer still passes
  `clean_answer`. The grown-ups page shows which article was used.
- D25. **Measured, not assumed.** `eval --reference on|off` overrides the config, so the fact cases can be run both ways.

### 8.2 Contract additions

Config (story #13 adds to `config/frizzle.toml` and re-copies fixtures):
```toml
[reference]
enabled = false
base_url = "https://simple.wikipedia.org"
max_chars = 1200
cache_days = 30
```
Classify prompt (story #12 changes `content/prompts/classify.md`): the reply line becomes
`Reply with JSON only: {"kind": "<kind>", "reason": "<a few words>", "topic": "<the main thing asked about, 1 to 4 words, or empty>"}.`
plus one sentence after the kinds: `For follow-ups like "why?", the topic is the previous question's topic.`
`CLASSIFY_SCHEMA` gains `"topic": {"type": "string"}` (required). `classify` returns `(kind, reason, topic, ms)`.

```python
# frizzle/reference.py
@dataclass(frozen=True)
class Reference:
    title: str; extract: str
def lookup(topic: str, *, base_url: str, max_chars: int, timeout_s: float = 2.0) -> Reference | None
    # 1. GET {base_url}/w/rest.php/v1/search/page?q=<topic>&limit=1 -> pages[0].key (none -> None)
    # 2. GET {base_url}/api/rest_v1/page/summary/<key> -> type, title, extract
    #    type "disambiguation" or empty extract -> None; extract cut to max_chars at a sentence end (truncate_words-style)
    # header User-Agent: "AskMsFrizzle/1.2 (family home app)"; any error or timeout -> None
# Store: table refcache(topic TEXT PRIMARY KEY, fetched_at TEXT, title TEXT, extract TEXT)  (topic lowercased)
#        get_reference(topic, now, max_age_days) -> Reference | None ; put_reference(topic, ref, now)
#        turns gains column ref_title TEXT (added with ALTER TABLE when missing); turn dicts include it
# pipeline: build_answer_messages(..., reference: Reference | None = None)
#   adds a second system message after the main one when reference is set:
#   "Reference facts from a children's encyclopedia (article: <title>). Use them to get your facts right. Don't mention
#    where they came from. If they don't fit the question, ignore them.\n\n<extract>"
# AskResult gains reference_title: str | None
```

### 8.3 Stories (not started)

- [ ] **#12 Topic in the sort call and the reference lookup.** Classify prompt + schema + `classify` return value;
  `frizzle/reference.py` with tests against a stub HTTP server (search hit, no hit, disambiguation, empty extract,
  timeout, HTTP 500, max_chars cut, User-Agent header); refcache get/put/expiry in Store.
- [ ] **#13 Use the reference in answers.** Config `[reference]` (+ R1 validation), app/pipeline wiring per D20–D24
  (cache first, then lookup, then put), `ref_title` stored and shown on the grown-ups page ("📖 <title>"). Tests with
  FakeLLM and a fake lookup: enabled/disabled, kinds, empty topic, cache hit skips the lookup, failure answers anyway,
  the system message text.
- [ ] **#14 Eval A/B and README.** `eval --reference on|off`, the article title printed per case, README section.
  Done when the 15 fact cases have been run both ways and the two results are logged in WORKLOG.md.

---

## 9. Read-aloud voice (v1.1.1)

Status: **spec 2026-10-20 (owner approved)**. Story #15 is the quick win (better browser voice + parent choice);
#16 tees up server-side TTS. Sections 1–6 still apply.

### 9.1 Decisions (all *(provisional)*)

- D26. **The voice preference is a runtime setting, not config.** The `settings` table gains a `voice` key
  (`"auto"` by default), picked on the grown-ups page like the provider. The kid page reads it from
  `GET /api/voice`; a voice that does not exist on the device falls back down R34. *(provisional)*
- D27. **Voice names are per-OS/browser, so the preference list lives in `app.js`, not in owner content.**
  It is an ordered, case-insensitive substring list of known-good voices, best first. *(provisional)*

### 9.2 Contract additions

- Routes: `GET /api/voice` (kid, open) → `{"voice": "auto" or saved name}`; `GET /api/parent/voice` (pin) → same;
  `PUT /api/parent/voice` (pin) `{"voice": "auto" or name}` → 200 `{"voice": ...}` or 400 bad_request when the
  value is not a non-empty string of at most 200 chars (message "Voice must be a short non-empty string.").
  R26's voice sentence is replaced by R34.
- Grownups page: a "Read-aloud" panel (between Model provider and Transcript) with `#voice-status` (hidden
  unless the last save failed), a `.voice-row` containing `#voice-select` and `#voice-save`.

### 9.3 Rules

- **R34. Voice selection (kid page).** On load the page fetches `GET /api/voice` (missing or bad value →
  `"auto"`) and keeps the `speechSynthesis` voice list current (`getVoices()` on load plus a `voiceschanged`
  listener, because Chrome's list starts empty). `pickVoice()` returns, in order: (1) when the setting is not
  `"auto"`, the voice whose `name` equals it case-insensitively, if present on this device; (2) the first `en*`
  voice whose `name` contains, case-insensitively, the first matching entry of: `"Jenny Online (Natural)"`,
  `"Aria Online (Natural)"`, `"Emma Online (Natural)"`, `"Zira Natural"`, `"Samantha"`,
  `"Google UK English Female"`, `"Google US English"`; (3) the first `en*` voice; (4) nothing (the browser
  default).
- **R35. Read-aloud panel (grown-ups page).** On unlock, `GET /api/parent/voice` fills `#voice-select`: the
  first option `auto` ("Auto — best available voice"), then each `en*` voice of the parent's browser (label
  `<name> (<lang>)`, duplicates by name removed); a saved value not in the list is added; the saved value is
  selected. `#voice-save` PUTs `{"voice": <selected>}`; on success the stored value is reselected; on 400
  `#voice-status` shows the server message.

### 9.4 Stories

- [x] **#15 Better read-aloud voice (quick win).** D26–D27, R34–R35, the three voice routes, the kid-page
  selection in `app.js`, the read-aloud panel in `parent.html`/`parent.js`, `.voice-row`/`#voice-select`/
  `#voice-save` in `style.css`; tests: voice endpoints in `test_app.py` (kid GET default + reflects stored
  value, parent GET/PUT 401/200/persist/400 cases), `test_parentpage.py` gains the new IDs and CSS selector,
  `smoke.py` gains a `GET /api/voice` check.
  **Depends:** none. **Files:** frizzle/app.py, frizzle/static/app.js, frizzle/static/parent.html,
  frizzle/static/parent.js, frizzle/static/style.css, tests/test_app.py, tests/test_parentpage.py, scripts/smoke.py
  **Done when:** `node --check frizzle/static/app.js` and `node --check frizzle/static/parent.js` pass;
  `python -m pytest` and `python scripts/smoke.py` pass; how the voice *sounds* is `UNVERIFIED:` in WORKLOG.
- [ ] **#16 (future, not scheduled) Server-side TTS: one warm voice on every device.** Decide the engine, then
  spec and build. Options: **B. Local Piper** — a small TTS service in its own venv/container (voices such as
  `en_GB-alba-medium` or `en_US-lessac-medium`); Frizzle calls it with `urllib.request`, caches the WAV per
  turn under `data/audio/`, and serves `GET /api/speech?turn_id=...` (`audio/wav`); the kid page plays
  `<audio>` and falls back to the browser voice (R34) when the service is unreachable. Open questions: which
  box runs it, which voice, cache size cap and pruning, a docker-compose service, latency budget.
  **C. Home Assistant voice stack** (Wyoming/piper add-on) — only if the family goes HA.
  **D. Cloud TTS** — rejected for now (breaks the local-only guardrail). **Depends:** owner decision.
---

## 10. Voice input (v1.2, first slice)

Status: **spec + backend built 2026-12-29 at the owner's request** (kids can't type yet). This
adds an *input* path that feeds the existing pipeline; sections 1-6 still apply.

### 10.1 Decisions (all *(provisional)*)

- D28. **Whisper is a separate container, not a Frizzle dependency.** The repo rule keeps
  `frizzle/` on flask/gunicorn/pytest, so transcription is its own service (`Dockerfile.voice`,
  compose service `whisper`) speaking OpenAI-compatible `/v1/audio/transcriptions`. Frizzle only
  forwards bytes with `urllib.request`; moving to a GPU box later is a `base_url` change.
- D29. **Browser `SpeechRecognition` is deliberately not used.** It needs the same secure context
  as the microphone, is unreliable on iPadOS, and would send the kids' voices to a cloud vendor.
  Local Whisper keeps the audio on the LAN like everything else.
- D30. **Configuration is environment, not `config/frizzle.toml`**: `FRIZZLE_TRANSCRIBE_URL`
  (empty = feature off, mic button stays hidden) and `FRIZZLE_TRANSCRIBE_MODEL`. Owner content
  stays untouched.
- D31. **Transcription never writes a turn.** Only `/api/ask` stores one, so a mis-heard question
  leaves no trace until the kid actually asks it.

### 10.2 Contract additions

- Routes: `GET /api/listening` (open) -> `{"listening": bool}`;
  `POST /api/transcribe` (multipart field `audio`) -> 200 `{"question": str}` - 400 bad_request
  ("I didn't hear anything…", or the too-long message) - 503 `{"error": "listening_unavailable",
  "message": <canned unavailable>}`.
- Kid page: `#mic-btn` inside `#ask-form` (hidden unless listening is available and the context is
  secure), a `.mic-status` line under the form, `.mic-btn.recording` state.
- Compose: service `whisper` (build `Dockerfile.voice`), volume `whisper-models`, plus the two env
  vars on `frizzle`.

### 10.3 Rules

- **R36. Voice input (kid page).** The mic button appears only when `window.isSecureContext` is
  true, `navigator.mediaDevices` and `MediaRecorder` exist, *and* `GET /api/listening` returns
  `true`; otherwise typing is the only path and nothing breaks. Tap starts recording (button turns
  to a stop glyph, status "I'm listening…"); tap again or a 15 s cap stops it. The clip goes to
  `/api/transcribe` and the returned text fills `#question` and focuses it — **the kid still taps
  Ask!**, because recognition of child speech is imperfect. Every failure shows a kind message and
  leaves the typed path working. No model or provider names in any string.

### 10.4 Stories

- [x] **#17 Transcription endpoint and mic button.** `frizzle/voice.py` (`Transcriber`, hand-built
  multipart, `VoiceUnavailable`/`VoiceBadReply`, jsonl log line with role `transcribe`);
  `frizzle/paths.py` (`transcribe_url`, `transcribe_model`); the two routes in `frizzle/app.py`
  (8 MB cap, length cap via `cfg.max_question_chars`); `#mic-btn` + recording logic in
  `index.html`/`app.js`; `.mic-btn`/`.mic-status` CSS; `Dockerfile.voice` and the compose
  `whisper` service. Tests: `tests/test_voice.py` — client (multipart body, fields, log line,
  unwritable log, empty reply, HTTP error, unreachable, ping) and routes (off/on, missing file,
  empty audio, too big, service down, over-long text, no turn written).
  **Done when:** `python -m pytest`, `python scripts/smoke.py` and `node --check` pass.
  UNVERIFIED: real audio through real Whisper (no docker build run here), the iPad microphone
  permission flow, and latency on 4 CPU cores. Note: `tests/test_export.py::test_export_cli_writes_file`
  fails on clean `main` too (date-dependent, pre-existing) — not touched by this story.

  Hardware note (owner correction, same day): the TrueNAS VM gets **four E-core threads**, not four
  whole cores — roughly 1.5-2 P-core-equivalents. That rules out `small` (~6-15 s for a five-second
  question), so `Dockerfile.voice` defaults to `base` + int8 (~3-6 s). If recognition is garbled or
  it still feels slow, the order of fixes is: give the VM P-cores, then `small`, then a GPU box
  (change `FRIZZLE_TRANSCRIBE_URL` only — nothing in Frizzle cares which machine answers).

---

## 11. Server voice: one warm voice on every device (v1.2, second slice)

Status: **spec + built 2026-12-29 at the owner's request** (wants a friendly, warm, excited
female voice that does not depend on what the iPad happens to ship). This is BACKLOG #16 option B/C
territory, resolved to **C: Kokoro**, because Piper is clear but flat and the ask was expressiveness.
Sections 1-6 still apply.

### 11.1 Decisions (all *(provisional)*)

- D32. **Kokoro runs as its own container** (`ghcr.io/remsky/kokoro-fastapi-cpu`, port 8880,
  OpenAI-compatible `/v1/audio/speech`). Same sidecar shape as Whisper (#17): `frizzle/` stays on
  flask/gunicorn/pytest and only forwards text over `urllib.request`. Swapping engine or machine is
  an env change.
- D33. **Only stored answers can be spoken.** `GET /api/speech?turn_id=N` synthesizes the answer
  already in the database, so there is no "make it say arbitrary text" endpoint — important for a
  LAN-facing page aimed at kids.
- D34. **Audio is cached per answer+voice** under `data/audio/<sha>.wav` (name = first 24 hex of
  sha1(voice + "\\n" + text)), written atomically via a `.part` file, served with a day of
  `max_age`. Re-asking the same question costs nothing. Startup prunes to the newest 200 clips.
- D35. **The browser voice is the fallback, not the primary.** The page asks
  `GET /api/speaking`; if a server voice exists it plays the WAV, and any failure (service down,
  iOS refusing playback outside a gesture) falls back to R34's `speechSynthesis` path untouched.
  Default voice `af_heart` (warm American female); `FRIZZLE_SPEECH_VOICE` picks another.
- D36. **Speed defaults to 1.05, clamped 0.5-2.0** — a hint of urgency reads as excitement without
  sounding rushed. Config is environment, like #17, so owner content stays untouched.

### 11.2 Contract additions

- Routes: `GET /api/speaking` (open) -> `{"speaking": bool, "voice": str}`;
  `GET /api/speech?turn_id=<int>` -> 200 `audio/wav` - 400 bad_request (missing/non-integer id) -
  404 `{"error": "not_found"}` (unknown turn) - 503 `{"error": "speaking_unavailable",
  "message": <canned unavailable>}`.
- `Store.answer(turn_id) -> str | None`.
- Env: `FRIZZLE_SPEECH_URL` (empty = feature off), `FRIZZLE_SPEECH_VOICE`,
  `FRIZZLE_SPEECH_SPEED`, `FRIZZLE_AUDIO_DIR`. Compose service `kokoro` + volume `kokoro-models`.

### 11.3 Rules

- **R37. Read-aloud preference (kid page).** `speak(text)` stops whatever is playing if something is
  (same toggle feel as before); otherwise, when a server voice is configured *and* the current
  answer has a `turn_id`, it fetches `/api/speech?turn_id=` and plays it through a single `Audio`
  element (object URL revoked on stop/new-adventure). No server voice, no turn id, or any error ->
  `browserSpeak()` exactly as R34 defined it. Kid-visible strings never name a model or provider.

### 11.4 Stories

- [x] **#18 Server voice (Kokoro) and `/api/speech`.** `frizzle/tts.py` (`Speaker`, hand-built JSON
  body, `cache_name`, `prune_audio`, jsonl log line role `speak` reusing `VoiceUnavailable` /
  `VoiceBadReply`); `frizzle/paths.py` (`speech_url`, `speech_voice`, `speech_speed`, `audio_dir`);
  `frizzle/store.py` (`answer`); the two routes plus the audio cache in `frizzle/app.py`
  (`create_app(..., speaker=None, audio_dir=None)`); `app.js` server-voice-preferred `speak()` with
  browser fallback, `currentTurnId` tracked in `onAnswer` and cleared on New adventure; compose
  `kokoro` service and the four env vars. Tests: `tests/test_speech.py` (client body/voice/speed,
  `/v1` suffix tolerance, stable voice-specific cache names, empty/HTTP-error/unreachable, log line,
  speed clamp + bad value, prune keeps newest + missing dir; routes speaking on/off, off=503,
  unknown turn 404 and never synthesizes, bad id 400, wav + mimetype + cache hit on re-ask,
  service-down leaves no half-written file, arbitrary text impossible).
  **Done when:** `python -m pytest`, `python scripts/smoke.py` and `node --check` pass.
  UNVERIFIED: real audio from a real Kokoro build (no docker run here), how `af_heart` actually
  *sounds* to the kids, CPU latency on E-core threads, and iOS playback-after-gesture behaviour.
  Pre-existing unrelated failure still open: `tests/test_export.py::test_export_cli_writes_file`.
### 11.5 The voice toggle (owner follow-up, same day)

Env vars are for deploying, not for choosing. The owner asked for a toggle, so the voice became a
runtime setting like the provider and the read-aloud voice.

- D37. **The voice list lives in `frizzle/voices.py`, not in owner content** (same reasoning as D27):
  six candidates, best first, each with a short human label the grown-ups page shows. Adding or
  reordering a voice is a one-line code change plus a test, never a TOML edit.
- D38. **The choice is stored in the existing `settings` table** under `speaker`, validated against
  `voices.ALL_IDS` on the way in. An unknown id is a 400 ("Pick one of the listed voices.") and
  stores nothing. With no server configured the endpoint still answers, with an empty list, so the
  page can show "Not set up - using this device's voice" and disable the controls.
- D39. **Switching voices does not invalidate anything.** The cache name already includes the voice
  (#17/D34), so both clips coexist and going back to an earlier voice is instant.

#### Contract additions

- Routes: `GET /api/speaking` now also returns `"voices": [{id,label}, ...]` (empty when off);
  `GET /api/parent/speaker` (pin) -> `{"voice", "speaking", "voices"}`;
  `PUT /api/parent/speaker` (pin) `{"voice": id}` -> 200 `{"voice"}` or 400 bad_request.
- `create_app(..., speaker_factory=None)` replaces `speaker=`: one `Speaker` per chosen voice, built
  lazily and reused. `FRIZZLE_SPEECH_VOICE` remains the default before anyone picks.
- Grown-ups page: a second `.voice-row` in the Read-aloud panel - `#speaker-select`, `#speaker-save`,
  `#speaker-status` - listing `label (id)` for each voice.

#### Rules

- **R38. Voice toggle (grown-ups page).** On unlock, `GET /api/parent/speaker` fills
  `#speaker-select`: every known voice as `label (id)`, the saved one selected; a saved value that is
  no longer in the list is appended rather than dropped. An empty list means no server voice: the
  select shows "Not set up - using this device's voice" and both controls are disabled.
  `#speaker-save` PUTs `{voice}`, reselects the stored value on success, and shows the server message
  in `#speaker-status` on 400 or a network failure. Nothing here is shown to kids.

#### Stories

- [x] **#19 Voice toggle on the grown-ups page.** `frizzle/voices.py` (`VOICES`, `DEFAULT_VOICE`,
  `ALL_IDS`, `is_known`, `label`, `as_options`); `frizzle/app.py` (`speaker_factory` + lazy per-voice
  `speakers` cache, `active_voice()` reading the `speaker` setting with the env default as fallback,
  `voices` in `/api/speaking`, PIN-gated `GET`/`PUT /api/parent/speaker`); `parent.html` +
  `parent.js` (`#speaker-select`/`#speaker-save`/`#speaker-status`, `renderSpeakerSelect`,
  `loadSpeaker` on unlock, `saveSpeaker`); tests in `tests/test_speech.py` (pin required both ways,
  list + default + persist + kid endpoint agrees, unknown voice 400 stores nothing, two voices mean
  two cache entries named by `cache_name`, `voices` module self-consistency).
  **Done when:** `python -m pytest`, `python scripts/smoke.py`, `node --check` on both JS files pass.
---

## 12. Settings wording, QA journeys, and a folder purge (owner request, 2026-12-29)

### 12.1 Decisions

- D40. **The page is "Settings", reached by a gear in the corner** — no "grown-ups"/"parents" wording
  anywhere a kid might look. The *id* stays `#grownups-link` and the route stays `/parent`, because
  both are contract names the tests and BACKLOG fix; only the visible label and its styling changed
  (fixed bottom-right, 48 px tap target, `.sr-only` text for screen readers).
- D41. **QA is a stdlib journey runner, not Playwright.** This repo allows flask/gunicorn/pytest
  only, and a browser download would make QA need the internet. `scripts/qa.py` drives the real app
  over HTTP with fake whisper/kokoro services and checks what a user would notice, offline, in
  seconds. Playwright stays available later if the owner relaxes the dependency rule.
- D42. **`archive/` is deleted**, not kept "for reference": the app never read it, it was superseded
  v0 material, and it was third-party scraped text (fandom wiki pages, episode transcripts) sitting in
  a repository that is now public. Recoverable from git history at `d8a4fd1`. BRIEF.md says so.

### 12.2 Stories

- [x] **#20 Settings gear, QA journeys, purge.** `index.html` footer link becomes a fixed gear
  (`⚙` + `.sr-only` "Settings", `aria-label="Settings"`); `parent.html` title/h1 "Settings";
  `style.css` `.settings-corner`/`.gear`/`.sr-only`; README rewritten for the new wording plus a
  voice/hearing env table and the QA command; AGENTS.md and BRIEF.md updated for the removed
  archive. New `scripts/qa.py`: six journeys / 30 checks — page loads and has no "Grown-ups"
  wording, nothing loaded from outside, starters, ask + episode + empty-question refusal, server
  voice available with several choices, spoken answer cached on the second listen, PIN required to
  change voice, unknown voice refused, kid page agrees about the active voice, mic present and a
  clip becomes a question, every `/api/parent/*` gated, and a dead TTS service answers with the
  canned "tune-up" line while an unconfigured install still works (no mic, no voice, typing fine).
  Tests updated only where the label changed (`test_app.py`, `smoke.py`).
  **Done when:** `python -m pytest`, `python scripts/smoke.py`, `python scripts/qa.py` and
  `node --check` on both JS files pass. UNVERIFIED: the gear's actual look and tap size in a
  browser, and whether kids can find it.
  UNVERIFIED: the actual dropdown in a browser, and which voice the kids prefer.