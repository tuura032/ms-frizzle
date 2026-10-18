import tomllib
from dataclasses import dataclass
from pathlib import Path

APP_KEYS = (
    "port",
    "parent_pin",
    "max_question_chars",
    "max_words",
    "history_turns",
    "transcript_days",
    "episode_threshold",
    "default_provider",
)
APP_INT_KEYS = (
    "port",
    "max_question_chars",
    "max_words",
    "history_turns",
    "transcript_days",
    "episode_threshold",
)
PROVIDER_KEYS = ("id", "label", "type", "base_url", "model", "api_key_env")
CANNED_KEYS = ("off_limits", "family", "grownup", "fallback", "unavailable")
SECTIONS = ("app", "providers", "canned", "filters", "starters")


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Provider:
    id: str
    label: str
    type: str
    base_url: str
    model: str
    api_key_env: str


@dataclass(frozen=True)
class Config:
    port: int
    parent_pin: str
    max_question_chars: int
    max_words: int
    history_turns: int
    transcript_days: int
    episode_threshold: int
    default_provider: str
    providers: tuple[Provider, ...]
    canned: dict[str, str]
    banned: tuple[str, ...]
    starters: tuple[str, ...]

    def provider(self, provider_id: str) -> Provider:
        for p in self.providers:
            if p.id == provider_id:
                return p
        raise KeyError(provider_id)


def load_config(path: str | Path) -> Config:
    p = Path(path)
    try:
        raw = tomllib.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ConfigError(f"config file not found: {p}")
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"invalid TOML in {p}: {e}")

    for k in raw:
        if k not in SECTIONS:
            raise ConfigError(f"unknown section {k}")

    app = raw.get("app", {})
    for k in APP_KEYS:
        if k not in app:
            raise ConfigError(f"missing key app.{k}")
    for k in app:
        if k not in APP_KEYS:
            raise ConfigError(f"unknown key app.{k}")
    for k in APP_INT_KEYS:
        v = app[k]
        if isinstance(v, bool) or not isinstance(v, int) or v <= 0:
            raise ConfigError(f"app.{k} must be a positive integer")
    for k in ("parent_pin", "default_provider"):
        if not isinstance(app[k], str):
            raise ConfigError(f"app.{k} must be a string")

    plist = raw.get("providers", [])
    if not plist:
        raise ConfigError("providers: at least one provider is required")
    providers = []
    ids = set()
    for i, pr in enumerate(plist):
        for k in PROVIDER_KEYS:
            if k not in pr:
                raise ConfigError(f"missing key providers[{i}].{k}")
        for k in pr:
            if k not in PROVIDER_KEYS:
                raise ConfigError(f"unknown key providers[{i}].{k}")
        for k in PROVIDER_KEYS:
            if not isinstance(pr[k], str):
                raise ConfigError(f"providers[{i}].{k} must be a string")
        if not pr["id"]:
            raise ConfigError(f"providers[{i}].id must not be empty")
        if pr["id"] in ids:
            raise ConfigError(f"duplicate provider id '{pr['id']}'")
        ids.add(pr["id"])
        if pr["type"] == "anthropic":
            raise ConfigError("provider type 'anthropic' is not supported yet")
        if pr["type"] != "openai":
            raise ConfigError(f"providers[{i}].type must be 'openai'")
        providers.append(
            Provider(
                id=pr["id"],
                label=pr["label"],
                type=pr["type"],
                base_url=pr["base_url"],
                model=pr["model"],
                api_key_env=pr["api_key_env"],
            )
        )

    if app["default_provider"] not in ids:
        raise ConfigError(
            f"default_provider names unknown provider '{app['default_provider']}'"
        )

    canned = raw.get("canned", {})
    for k in CANNED_KEYS:
        if k not in canned:
            raise ConfigError(f"canned missing key '{k}'")
    for k in canned:
        if k not in CANNED_KEYS:
            raise ConfigError(f"canned unknown key '{k}'")
    for k in CANNED_KEYS:
        if not isinstance(canned[k], str):
            raise ConfigError(f"canned.{k} must be a string")

    filters = raw.get("filters", {})
    for k in filters:
        if k != "banned":
            raise ConfigError(f"unknown key filters.{k}")
    if "banned" not in filters:
        raise ConfigError("missing key filters.banned")
    banned = filters["banned"]
    if not isinstance(banned, list) or not all(isinstance(x, str) for x in banned):
        raise ConfigError("filters.banned must be a list of strings")

    starters = raw.get("starters", {})
    for k in starters:
        if k != "questions":
            raise ConfigError(f"unknown key starters.{k}")
    if "questions" not in starters:
        raise ConfigError("missing key starters.questions")
    questions = starters["questions"]
    if not isinstance(questions, list) or not all(isinstance(x, str) for x in questions):
        raise ConfigError("starters.questions must be a list of strings")
    if len(questions) < 3:
        raise ConfigError("starters.questions needs at least 3 entries")

    return Config(
        port=app["port"],
        parent_pin=app["parent_pin"],
        max_question_chars=app["max_question_chars"],
        max_words=app["max_words"],
        history_turns=app["history_turns"],
        transcript_days=app["transcript_days"],
        episode_threshold=app["episode_threshold"],
        default_provider=app["default_provider"],
        providers=tuple(providers),
        canned=dict(canned),
        banned=tuple(banned),
        starters=tuple(questions),
    )
