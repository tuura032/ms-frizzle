# Ask Ms. Frizzle — BACKLOG

Status: **v1 built; v1.1 spec in section 7 (2026-10-18)**, built from [BRIEF.md](BRIEF.md). Where this file and BRIEF.md disagree, this file wins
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
| `POST /api/ask` | `{"conversation_id": str, "question": str}` | 200 `{"turn_id", "answer", "kind", "source", "suggestion", "episode": {"id", "display"} or null}` · 400 `{"error": "bad_request", "message"}` · 503 `{"error": "model_unavailable", "message"}` |
| `GET /api/parent/status` | header `X-Parent-Pin` | `{"provider": {"id", "label"}, "model": str or null, "reachable": bool}` |
| `GET /api/parent/providers` | pin | `{"providers": [{"id", "label"}], "active": id}` |
| `PUT /api/parent/providers` | pin, `{"active": id}` | 200 `{"active": id}` · 400 bad_request (unknown id) |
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
  `speechSynthesis`; pressing it while speaking stops. Voice: the first `en*` voice whose name matches
  `/female|samantha|zira|jenny|aria|karen/i`, else the first `en*` voice, else the default; rate 0.95, pitch 1.1.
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

## 7. v1.1: Claude answers, cost cap, compare, "How do we know?", fact review

Status: **v1.1 spec (2026-10-18)**. Sections 1–6 still apply; this section adds to them. Where it changes an earlier
rule it says so ("replaces R…"). Stories #10–#16 build it.

Why: the local 27B gets the core fact right but slips on extra details (eval run 2026-10-18: 4 of 15 fact answers
shaky, e.g. a blue whale "roughly the size of a 50-foot pool"). v1.1 lets Claude write answers while the local model
keeps sorting, caps the spend, adds a side-by-side compare for grown-ups, a "How do we know?" button for kids, and a
fact review of past answers by a stronger model.

### 7.1 Decisions (all *(provisional)*)

- D17. **Roles go to providers.** `classify_provider` (config) sorts every question. The **active provider** (grown-ups
  picker, as in v1) writes answers. `fallback_provider` answers when the active provider is unavailable or over the
  monthly cap. `review_provider` runs `review` and `eval --grade`. All four name ids in `[[providers]]`.
- D18. **Claude via the official SDK.** New dependency `anthropic>=1.15,<2` (the only new one). Provider
  `type = "anthropic"` is now accepted (replaces D15). The OpenAI-compatible client is unchanged.
- D19. **Claude call shape** (Claude Sonnet 5.5): no `temperature` (non-default sampling is rejected), no `thinking`
  parameter (adaptive thinking; `output_config.effort = "low"` keeps it short), at least 2000 `max_tokens` because
  thinking tokens count toward it (answer length is still capped by `clean_answer`). Server-side refusal fallback is
  on (`betas=["server-side-fallback-2026-07-01"]`, `fallbacks="default"`). A refusal still reaching us is a bad reply.
- D20. **Cost.** Each provider has `price_in` / `price_out` (USD per million tokens; local = 0). Every call's token
  usage is stored per UTC day, provider and role. `monthly_cap_usd` applies per provider per UTC calendar month.
  When the active provider's month cost ≥ the cap, answers go to `fallback_provider`, and `review` / `eval --grade`
  stop. Cost is an estimate from token counts, not a bill.
- D21. **Sort fallback.** If `classify_provider` is unavailable and the answer client is a different one, sort with
  the answer client (Claude sorts well too). Only if both fail is the question unanswered (R13 still applies).
- D22. **Compare** (grown-ups page) runs one question through two providers with no history, side by side. Nothing is
  stored as a turn (usage and cost still are). It ignores the fallback, so you see each provider's own answer.
- D23. **"How do we know?"** is a button under the newest model answer to a learning question. It asks the literal
  follow-up "How do we know?" through the normal pipeline (the answer prompt already explains how to answer it).
- D24. **Review** is a CLI command run by hand or on a schedule (`docker compose exec -T frizzle python -m frizzle
  review`). It grades past model answers for facts only (`ok` / `check` / `wrong` + a one-line note) with
  `review_provider`, one call per turn, and stores the verdict. The grown-ups page shows the verdicts. Scheduling it
  (Task Scheduler, cron) is documented in the README, not built.
- D25. **Eval grading.** `eval --grade` asks `review_provider` to grade each case's rubric points. Rubric points are
  reported separately (`Rubric: p/t points`) and never change the `Score:` line.
- D26. The API key lives in env var `ANTHROPIC_API_KEY` (from `.env` next to `docker-compose.yml`, gitignored). No key
  → the Claude provider is "unavailable" and the app answers with the fallback provider. Nothing breaks.

### 7.2 Contract additions

**Config.** Story #10 applies this exact text to `config/frizzle.toml`, then re-copies `config/` to
`tests/fixtures/config/` (the one time a story edits owner config). Add to `[app]`, after `default_provider`:

```toml
classify_provider = "local"  # sorts every question (fast, free)
fallback_provider = "local"  # answers when the active provider is down or over the monthly cap
review_provider = "claude"   # runs `review` and `eval --grade`; use a stronger model than the one answering
monthly_cap_usd = 5          # per provider, per UTC calendar month
```

Add to the existing `local` provider: `price_in = 0` and `price_out = 0`. Add a second provider:

```toml
[[providers]]
id = "claude"
label = "Claude Sonnet"
type = "anthropic"
base_url = ""                # empty = Anthropic's API
model = "claude-sonnet-5-5"
api_key_env = "ANTHROPIC_API_KEY"
effort = "low"
price_in = 2.0               # USD per million input tokens
price_out = 10.0             # USD per million output tokens
```

`Provider` gains `effort: str = ""`, `price_in: float = 0.0`, `price_out: float = 0.0` (all optional in TOML).
`Config` gains `classify_provider: str`, `fallback_provider: str`, `review_provider: str`, `monthly_cap_usd: float`.
The three new `[app]` provider keys are optional and default to `default_provider`; `monthly_cap_usd` defaults to 5.

**New and changed modules**

```python
# frizzle/llm.py (additions)
UsageHook = Callable[[Provider, str, int, int], None]   # (provider, role, input_tokens, output_tokens)
class LLMClient:
    def __init__(self, provider, log_path, on_usage: UsageHook | None = None): ...   # on_usage optional
def make_client(provider: Provider, log_path, on_usage: UsageHook | None = None):
    # type "openai" -> LLMClient, type "anthropic" -> AnthropicClient
def cost_usd(provider: Provider, input_tokens: int, output_tokens: int) -> float

# frizzle/anthropic_llm.py (new)
class AnthropicClient:            # same interface as LLMClient: model_name(), ping(), chat(...)
    def __init__(self, provider: Provider, log_path, on_usage: UsageHook | None = None): ...

# frizzle/pipeline.py (two new optional keyword args; existing callers unchanged)
def ask(question, history, *, llm, cfg, prompts, episodes, episode_shown, rng,
        answer_llm=None, fallback_llm=None) -> AskResult
REVIEW_SCHEMA = {"type": "object",
    "properties": {"verdict": {"type": "string", "enum": ["ok", "check", "wrong"]}, "note": {"type": "string"}},
    "required": ["verdict", "note"], "additionalProperties": False}
GRADE_SCHEMA = {"type": "object",
    "properties": {"points": {"type": "array", "items": {"type": "object",
        "properties": {"pass": {"type": "boolean"}, "why": {"type": "string"}},
        "required": ["pass", "why"], "additionalProperties": False}}},
    "required": ["points"], "additionalProperties": False}
@dataclass(frozen=True)
class Prompts:            # gains two fields; load_prompts also reads prompts/review.md and prompts/grade.md
    answer: str; classify: str; review: str = ""; grade: str = ""

# frizzle/review.py (new)
@dataclass
class ReviewSummary:
    reviewed: int; ok: int; check: int; wrong: int; skipped: int; stopped: str   # stopped: "" or a reason
def review_turns(store, llm, prompts, *, now: datetime, days: int, limit: int,
                 capped: Callable[[], bool] = lambda: False) -> ReviewSummary

# frizzle/evalrun.py (changed)
def run_eval(cases, llm, cfg, prompts, episodes, *, answer_llm=None, grader=None) -> list[CaseResult]
# CaseResult gains: rubric_results: list[tuple[str, bool | None, str]]   # (point, passed or None = ungraded, why)
```

**Store additions** (new tables, created with `IF NOT EXISTS`; existing tables unchanged):

```sql
CREATE TABLE IF NOT EXISTS usage (
  day TEXT NOT NULL, provider TEXT NOT NULL, role TEXT NOT NULL, calls INTEGER NOT NULL,
  input_tokens INTEGER NOT NULL, output_tokens INTEGER NOT NULL, cost_usd REAL NOT NULL,
  PRIMARY KEY (day, provider, role));
CREATE TABLE IF NOT EXISTS reviews (
  turn_id INTEGER PRIMARY KEY, verdict TEXT NOT NULL, note TEXT NOT NULL, model TEXT NOT NULL,
  created_at TEXT NOT NULL);
```

```python
def add_usage(self, *, day: str, provider: str, role: str, input_tokens: int, output_tokens: int,
              cost_usd: float) -> None      # upsert: calls += 1; tokens and cost added
def month_cost(self, provider: str, now: datetime) -> float          # sum of cost_usd where day starts with now's "YYYY-MM"
def turns_to_review(self, since: datetime, limit: int) -> list[dict]  # source "model", kind learning|unclassified,
                                                                      # created_at >= since, no review row; oldest first
def add_review(self, *, turn_id: int, verdict: str, note: str, model: str, created_at: datetime) -> None
def conversations(self, *, flagged_only=False, review_only=False, limit=50) -> list[dict]
    # each turn dict gains "review": {"verdict", "note"} or None; review_only = conversations with a check/wrong turn
```

`day` is `YYYY-MM-DD` (UTC). `delete_all` and `prune` also delete the reviews of the turns they delete.

**API additions** (pin-gated like the other `/api/parent/*` routes)

| Route | Request | Response |
|---|---|---|
| `GET /api/parent/status` | | adds `"month_cost_usd"` (active provider, rounded to 2 places), `"monthly_cap_usd"`, `"capped": bool`, `"fallback": {"id", "label"}` |
| `POST /api/parent/compare` | `{"question": str, "providers": [id, id]}` | 200 `{"results": [{"provider": {"id", "label"}, "answer", "kind", "source", "model", "ms_classify", "ms_answer", "episode": id or null, "error": null or str}, ...]}` · 400 `bad_request` |
| `GET /api/parent/conversations?review=1` | | conversations with any `check` / `wrong` turn |

**UI additions**
- Kid page: `.how-btn` (button in a `.msg.frizzle`).
- Grown-ups page: `#cost` (in the status panel) · `#compare-form` · `#compare-question` · `#compare-a` · `#compare-b`
  (selects) · `#compare-btn` · `#compare-results` · `.compare-card` · `#needs-look` (checkbox) · `.review-badge`.

**CLI additions**
- `python -m frizzle eval [--provider ID] [--only N] [--grade]`: `--provider` now picks the **answer** provider
  (default: `default_provider`); sorting uses `classify_provider`. `--grade` grades rubric points with `review_provider`.
- `python -m frizzle review [--days 7] [--limit 200]`.
- Both record usage into the Store at `paths.db_path()`, so the cap is shared with the app.

**Docker.** `requirements.txt` adds `anthropic>=1.15,<2`. `docker-compose.yml` adds
`ANTHROPIC_API_KEY: ${ANTHROPIC_API_KEY:-}` under `environment`. `.gitignore` adds `.env`.

### 7.3 Rules

- **R32. Config validation** (extends R1). `type` is `"openai"` or `"anthropic"`; anything else → ConfigError. An
  `anthropic` provider needs a non-empty `model` that is not `"auto"` and a non-empty `api_key_env`. `price_in`,
  `price_out` and `monthly_cap_usd` are numbers ≥ 0 (int or float, not bool). `classify_provider`,
  `fallback_provider` and `review_provider` must name providers. `effort` is `""`, `"low"`, `"medium"` or `"high"`.
  Unknown keys still fail.
- **R33. Claude request.** `AnthropicClient.chat(role, messages, *, max_tokens, temperature, schema=None, timeout_s=60)`:
  - No key: if `os.environ.get(api_key_env)` is empty → `LLMUnavailable("<ENV> is not set")`, no network call.
  - Client: `anthropic.Anthropic(api_key=key, max_retries=1, base_url=provider.base_url or None)`, created once and
    reused; per call `client.with_options(timeout=timeout_s)`.
  - `system` = the `content` of every `role: "system"` message, joined by `"\n\n"`; `messages` = the user and
    assistant messages in order, unchanged.
  - Call `client.beta.messages.create(model=provider.model, max_tokens=max(max_tokens, 2000), system=...,
    messages=..., output_config=..., betas=["server-side-fallback-2026-07-01"], fallbacks="default")`. If the
    installed SDK raises `TypeError` for the `fallbacks` keyword, pass it as `extra_body={"fallbacks": "default"}`.
  - `output_config = {"effort": provider.effort or "low"}`, plus `"format": {"type": "json_schema", "schema": schema}`
    when a schema is given. `temperature` is accepted and ignored. Never send `thinking` or `temperature`.
  - Content = the `text` of every block with `type == "text"`, joined. `stop_reason == "refusal"` or empty content →
    `LLMBadReply`.
  - `anthropic.APIConnectionError` (includes timeouts) and `anthropic.APIStatusError` (any HTTP error, including 401
    and 429) → `LLMUnavailable(str(e))`.
  - `model_name()` → `provider.model`. `ping()` → False with no key; else `client.models.retrieve(provider.model)`
    with a 5 s timeout: True on success, False on any error.
  - Logs every call like R19 (same keys) and calls `on_usage(provider, role, usage.input_tokens,
    usage.output_tokens)` after a successful response.
- **R34. Usage from the local client.** `LLMClient` calls `on_usage` with `usage.prompt_tokens` and
  `usage.completion_tokens` when the response has a `usage` object; otherwise it doesn't call it.
- **R35. Cost.** `cost_usd(p, i, o) = (i * p.price_in + o * p.price_out) / 1_000_000`. Example: Claude Sonnet, 900 in
  and 150 out → (900·2 + 150·10) / 1e6 = **0.0033**. The app's `on_usage` hook stores
  `add_usage(day=<UTC today>, provider=p.id, role=role, input_tokens=i, output_tokens=o, cost_usd=cost_usd(p, i, o))`.
- **R36. Answer routing** (app, per question). `classify_llm = client(classify_provider)`,
  `active = client(active provider)`, `fallback = client(fallback_provider)`.
  `capped = (p.price_in > 0 or p.price_out > 0) and store.month_cost(p.id, now) >= cfg.monthly_cap_usd` for the active
  provider `p`. Then `ask(..., llm=classify_llm, answer_llm=fallback if capped else active, fallback_llm=fallback)`.
  Examples: cap 5 and Claude's month cost 5.00 → answered by `local`; 4.99 → Claude. A free provider is never capped.
- **R37. Fallback inside ask** (extends R12 and R13). Sorting uses `llm`; on `LLMUnavailable`, if `answer_llm` is a
  different object, sort again with `answer_llm` (D21); if that also fails, raise. The answer uses
  `answer_llm or llm`; on `LLMUnavailable`, if `fallback_llm` is given and is a different object, the whole R12 answer
  step (both attempts) runs again on `fallback_llm`; if that raises too, raise. `AskResult.model` = `model_name()` of
  the client that wrote the answer (canned kinds: of the client that sorted).
- **R38. Status.** `/api/parent/status` reports the active provider (as in v1) plus the cost fields. `#cost` shows
  `This month: $0.42 of $5.00` and, when capped, `Cap reached: answering with <fallback label>`.
- **R39. Compare.** The body needs a non-empty `question` (after `normalize_question`, ≤ `max_question_chars`) and
  `providers` = a list of exactly 2 known ids (they may be equal), else 400 `bad_request`. For each id, in order: if
  that provider is capped (R36 test) → `error: "monthly cap reached"`; else run `ask(question, [], llm=classify_llm,
  answer_llm=client(id), fallback_llm=None, episode_shown=False, ...)`; `LLMUnavailable` → `error: "unavailable"`.
  Nothing is written to `turns`. UI: `#compare-question`, `#compare-a` and `#compare-b` (default: the first and
  second provider, or the first twice when there is only one), `#compare-btn` (disabled while running, text
  "Comparing…"). Results: two `.compare-card`s side by side (stacked below 600 px) with provider label, kind, answer,
  model, `ms_classify+ms_answer` and episode, or the error text.
- **R40. "How do we know?" button.** After a 200 answer with `kind == "learning"` and `source == "model"`, append a
  `.how-btn` ("🔍 How do we know?") to that `.msg.frizzle`, unless the question just asked was exactly
  "How do we know?". Before appending a new Frizzle bubble, and on New adventure, remove every existing `.how-btn`
  (only the newest answer has one). Tapping it asks "How do we know?" like a starter (adds a kid bubble).
- **R41. Review.** `review_turns`: for each turn from `store.turns_to_review(now - timedelta(days=days), limit)`:
  first, if `capped()` → stop with `stopped = "monthly cap reached"`. Messages: system = `prompts.review`; user =
  `Question: "<question>"\nAnswer: "<answer>"`. Call `llm.chat("review", msgs, max_tokens=300, temperature=0,
  schema=REVIEW_SCHEMA, timeout_s=60)`, parse the JSON, and require a verdict from the enum. Bad reply → retry once →
  still bad → `skipped += 1`, no row. `LLMUnavailable` → stop with `stopped = "unavailable: <message>"`. Good →
  `add_review(turn_id=..., verdict=..., note=note[:200], model=llm.model_name(), created_at=now)`. The CLI prints one
  line per `check` / `wrong` (`[check] <question> — <note>`), then `Reviewed <n>: ok <a>, check <b>, wrong <c>,
  skipped <d>`, plus `Stopped: <reason>` when stopped. Always exits 0.
- **R42. Review on the grown-ups page.** A turn reviewed `check` or `wrong` shows a `.review-badge` ("⚠ check" or
  "✖ wrong") followed by the note; `ok` shows nothing. `#needs-look` ("Needs a look") reloads with `review=1`. With
  `#flagged-only` also on, both filters apply (a conversation must match both).
- **R43. Eval grading.** With `grader` set, for each case whose final answer has `source == "model"` and a non-empty
  rubric: system = `prompts.grade`; user = `Question: "<q>"\nAnswer: "<a>"\nRubric:\n1. <point>\n2. <point>…`; call
  `grader.chat("grade", msgs, max_tokens=500, temperature=0, schema=GRADE_SCHEMA, timeout_s=60)`. The reply must have
  exactly one entry per point; anything else is a bad reply → retry once → all points `None` (ungraded).
  `LLMUnavailable` → all points `None` for that case. The CLI prints `  [x] <point> — <why>`,
  `  [ ] <point> — <why>`, or `  [?] <point>` in place of `  [ ] <point>`, and adds
  `Rubric: <passed>/<graded> points (<ungraded> ungraded)` before `Score:`. Without `--grade` the output is unchanged.
- **R44. Kid-facing text stays clean.** Answers from any provider go through the same `clean_answer` and banned list
  (it already includes "Claude" and "Anthropic"). Compare, cost and review text appear only on the grown-ups page.

### 7.4 Guardrails update (adds to section 5)

| # | Guardrail | v1.1 |
|---|---|---|
| 1 | One job per call | new roles `review` (facts verdict) and `grade` (rubric points), each with its own prompt in `content/prompts/`. |
| 2 | Structured output | `review` → `REVIEW_SCHEMA`, `grade` → `GRADE_SCHEMA`; Claude via `output_config.format`, local via `response_format`. Bad → retry once → skipped / ungraded. |
| 3 | Reasoning effort | Claude: `effort = "low"` for every role (D19); local: thinking off (D2). |
| 5 | Checks after the model | a different, stronger model reviews answers after the fact (D24), never the same call grading itself. |
| 7 | Hard caps | `monthly_cap_usd` per provider (D20); review ≤ `--limit` turns per run; ≤ 2 calls per reviewed turn. |
| 8 | Log every call | R19 for both clients; token usage and cost per day in `usage`. |

### 7.5 Stories

- [ ] **#10 Config v1.1 and Store additions.** Apply the 7.2 config text to `config/frizzle.toml` and re-copy `config/`
  and `content/` to `tests/fixtures/`. Extend `config.py` (R32, new fields with defaults) and `store.py` (usage and
  reviews tables and methods; `conversations(review_only=...)` and the `review` key; delete/prune remove reviews).
  Add `anthropic>=1.15,<2` to `requirements.txt`, the env line to `docker-compose.yml`, `.env` to `.gitignore`. Tests:
  every R32 error case; defaults when the new keys are missing; the real config loads with 2 providers; `add_usage`
  upsert (two calls on one day → calls 2, sums added); `month_cost` boundaries (`2026-10-31` counts for October,
  `2026-11-01` does not; other providers excluded); `turns_to_review` (skips reviewed, canned, chat and older than
  `since`; oldest first; limit); the review_only filter; delete_all and prune remove reviews.
  **Depends:** none. **Files:** config/frizzle.toml, tests/fixtures/, frizzle/config.py, frizzle/store.py, requirements.txt, docker-compose.yml, .gitignore, tests/test_config.py, tests/test_store.py
  **Done when:** `pip install -r requirements.txt` succeeds; `python -m pytest` passes; `python -c "from frizzle.config import load_config; c=load_config('config/frizzle.toml'); print(c.review_provider, len(c.providers))"` prints `claude 2`.
- [ ] **#11 Claude client, usage hook and make_client.** `frizzle/anthropic_llm.py` (R33), `make_client`, `cost_usd`,
  `on_usage` in `LLMClient` (R34), `UsageHook`. Tests never touch the network: monkeypatch
  `frizzle.anthropic_llm.anthropic.Anthropic` with a fake whose `beta.messages.create` records its kwargs and returns
  `SimpleNamespace` responses (`content=[SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text",
  text="Hi")]`, `stop_reason`, `usage`). Check: the system/messages split; the `max_tokens` floor of 2000; no
  `temperature` or `thinking` kwarg; `output_config` with and without a schema; betas and fallbacks; text-only join;
  refusal and empty → `LLMBadReply`; SDK errors → `LLMUnavailable` (build `APIConnectionError` / `APIStatusError`
  instances the way their constructors require; check with `inspect.signature`); missing key → `LLMUnavailable` and
  no client created; `on_usage` called once with the right numbers; the R35 example equals 0.0033 (`pytest.approx`);
  log line keys; the OpenAI client's `on_usage` from the stub server with and without a `usage` object; `make_client`
  picks the right class.
  **Depends:** #10. **Files:** frizzle/anthropic_llm.py, frizzle/llm.py, tests/test_anthropic_llm.py, tests/test_llm.py
  **Done when:** `python -m pytest` passes with no network access to api.anthropic.com.
- [ ] **#12 Routing, fallback and cost in the app.** `pipeline.ask` gains `answer_llm` / `fallback_llm` (R37);
  `load_prompts` reads all four prompts; `app.py` builds clients with `make_client` and an `on_usage` hook (R35),
  routes per R36 and extends `/api/parent/status` (R38). `create_app`'s `llm_factory` is now called as
  `llm_factory(provider, on_usage)`; update existing tests and `scripts/smoke.py` to pass a lambda taking both. Tests (FakeLLM): sort falls
  back to the answer client when the sort client is unavailable; answer fallback runs both attempts on the fallback;
  both down → 503; canned kinds report the sorter's model name; capped vs. not capped (5.00 / 4.99) routing; a free
  provider is never capped; status fields; usage rows written by the hook.
  **Depends:** #11. **Files:** frizzle/pipeline.py, frizzle/app.py, scripts/smoke.py, tests/test_pipeline.py, tests/test_app.py, tests/test_art.py
  **Done when:** `python -m pytest` passes and `python scripts/smoke.py` prints `SMOKE OK`.
- [ ] **#13 "How do we know?" button.** Kid page R40, styled like `.suggestion` but filled in. Extend the kid-page grep
  test with `.how-btn`.
  **Depends:** #10. **Files:** frizzle/static/app.js, frizzle/static/style.css, tests/test_kidpage.py
  **Done when:** `node --check frizzle/static/app.js`, `python -m pytest` and `python scripts/smoke.py` pass.
- [ ] **#14 Compare and cost on the grown-ups page.** `POST /api/parent/compare` (R39) and the grown-ups UI for R38
  (`#cost`) and R39. Tests: 400 cases (missing question, too long, 1 or 3 providers, unknown id); two results in
  order; a capped provider → error text and no model call; unavailable → `"unavailable"`; no `turns` rows written;
  grep test for the new IDs.
  **Depends:** #12, #13. **Files:** frizzle/app.py, frizzle/static/parent.html, frizzle/static/parent.js, frizzle/static/style.css, tests/test_compare.py, tests/test_parentpage.py
  **Done when:** `node --check frizzle/static/parent.js`, `python -m pytest` and `python scripts/smoke.py` pass.
- [ ] **#15 Fact review.** `frizzle/review.py` (R41), the `review` CLI, `GET /api/parent/conversations?review=1`, and
  the grown-ups badges and filter (R42). Tests with FakeLLM: ok/check/wrong stored; bad reply twice → skipped;
  unavailable stops the run; `capped()` stops before the first call; reviewed turns aren't sent again; the
  conversations route with `review=1` and with both filters; grep test for `#needs-look` and `.review-badge`. README:
  how to run it in Docker and how to schedule it weekly (Windows Task Scheduler and cron examples).
  **Depends:** #14. **Files:** frizzle/review.py, frizzle/__main__.py, frizzle/app.py, frizzle/static/parent.js, frizzle/static/style.css, tests/test_review.py, tests/test_parentpage.py, README.md
  **Done when:** `python -m pytest` passes; `python -m frizzle review --days 1` prints the `Reviewed` line (with no API key it also prints `Stopped: unavailable: ANTHROPIC_API_KEY is not set`) and exits 0.
- [ ] **#16 Eval: answer provider and rubric grading.** `run_eval(..., answer_llm=None, grader=None)` and R43; the eval
  CLI's `--provider` now picks the answer provider while sorting uses `classify_provider`; `--grade`; usage recorded.
  Tests with FakeLLM: grading pass/fail/why printed; wrong number of points → retry → ungraded; grader unavailable →
  ungraded; canned cases not graded; `Score:` unchanged by grading; `answer_llm` used for answers and `llm` for
  sorting. README: the eval section covers `--provider claude` and `--grade`.
  **Depends:** #15. **Files:** frizzle/evalrun.py, frizzle/__main__.py, tests/test_eval.py, README.md
  **Done when:** `python -m pytest` passes; `python -m frizzle eval --only 1` still prints a case line and `Score:` against the live llm-box.
