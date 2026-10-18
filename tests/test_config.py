from pathlib import Path

import pytest

from frizzle.config import ConfigError, Provider, load_config

FIXTURE = Path(__file__).parent / "fixtures" / "config" / "frizzle.toml"

BASE = """
[app]
port = 8430
parent_pin = "1234"
max_question_chars = 300
max_words = 120
history_turns = 3
transcript_days = 90
episode_threshold = 2
default_provider = "local"

[[providers]]
id = "local"
label = "Local"
type = "openai"
base_url = "http://127.0.0.1:8010/v1"
model = "auto"
api_key_env = ""

[canned]
off_limits = "a"
family = "b"
grownup = "c"
fallback = "d"
unavailable = "e"

[filters]
banned = ["GPT", "Claude"]

[starters]
questions = ["One?", "Two?", "Three?"]
"""


def expect_error(tmp_path, text, fragment):
    p = tmp_path / "c.toml"
    p.write_text(text, encoding="utf-8")
    with pytest.raises(ConfigError, match=fragment):
        load_config(p)


def test_load_real_config():
    cfg = load_config(FIXTURE)
    assert cfg.port == 8430
    assert cfg.parent_pin == "1234"
    assert cfg.max_question_chars == 300
    assert cfg.max_words == 120
    assert cfg.history_turns == 3
    assert cfg.transcript_days == 90
    assert cfg.episode_threshold == 2
    assert cfg.default_provider == "local"
    assert len(cfg.providers) == 1
    p = cfg.providers[0]
    assert isinstance(p, Provider)
    assert p.id == "local"
    assert p.type == "openai"
    assert p.base_url == "http://192.168.1.252:8010/v1"
    assert p.model == "auto"
    assert p.api_key_env == ""
    assert set(cfg.canned) == {"off_limits", "family", "grownup", "fallback", "unavailable"}
    assert cfg.banned[0] == "language model"
    assert len(cfg.starters) >= 3
    assert cfg.provider("local") is p
    with pytest.raises(KeyError):
        cfg.provider("nope")


def test_load_valid_minimal(tmp_path):
    p = tmp_path / "c.toml"
    p.write_text(BASE, encoding="utf-8")
    cfg = load_config(p)
    assert cfg.port == 8430
    assert cfg.starters == ("One?", "Two?", "Three?")


def test_missing_app_key(tmp_path):
    expect_error(tmp_path, BASE.replace("port = 8430\n", ""), "missing key app\\.port")


def test_unknown_app_key(tmp_path):
    expect_error(
        tmp_path,
        BASE.replace("port = 8430", "port = 8430\nmax_word = 120"),
        "unknown key app\\.max_word",
    )


def test_number_not_positive(tmp_path):
    expect_error(tmp_path, BASE.replace("port = 8430", "port = 0"), "app\\.port")


def test_number_wrong_type(tmp_path):
    expect_error(
        tmp_path, BASE.replace("max_words = 120", 'max_words = "120"'), "app\\.max_words"
    )


def test_number_bool(tmp_path):
    expect_error(tmp_path, BASE.replace("port = 8430", "port = true"), "app\\.port")


def test_empty_providers(tmp_path):
    i, j = BASE.index("[[providers]]"), BASE.index("[canned]")
    expect_error(tmp_path, BASE[:i] + BASE[j:], "providers")


def test_duplicate_provider_id(tmp_path):
    dup = (
        "\n[[providers]]\nid = \"local\"\nlabel = \"Dup\"\ntype = \"openai\"\n"
        "base_url = \"http://x\"\nmodel = \"auto\"\napi_key_env = \"\"\n"
    )
    expect_error(tmp_path, BASE.replace("[canned]", dup + "\n[canned]"), "duplicate provider id 'local'")


def test_provider_type_anthropic(tmp_path):
    expect_error(
        tmp_path,
        BASE.replace('type = "openai"', 'type = "anthropic"'),
        "provider type 'anthropic' is not supported yet",
    )


def test_provider_type_other(tmp_path):
    expect_error(
        tmp_path,
        BASE.replace('type = "openai"', 'type = "mistral"'),
        "type must be 'openai'",
    )


def test_provider_missing_key(tmp_path):
    expect_error(tmp_path, BASE.replace('label = "Local"\n', ""), "providers\\[0\\]\\.label")


def test_provider_unknown_key(tmp_path):
    expect_error(
        tmp_path,
        BASE.replace('api_key_env = ""\n', 'api_key_env = ""\nextra = 1\n'),
        "providers\\[0\\]\\.extra",
    )


def test_default_provider_unknown(tmp_path):
    expect_error(
        tmp_path,
        BASE.replace('default_provider = "local"', 'default_provider = "cloud"'),
        "default_provider names unknown provider 'cloud'",
    )


def test_canned_missing_key(tmp_path):
    expect_error(tmp_path, BASE.replace('fallback = "d"\n', ""), "canned missing key 'fallback'")


def test_canned_extra_key(tmp_path):
    expect_error(
        tmp_path,
        BASE.replace('unavailable = "e"\n', 'unavailable = "e"\ngadget = "f"\n'),
        "canned unknown key 'gadget'",
    )


def test_starters_too_few(tmp_path):
    expect_error(
        tmp_path,
        BASE.replace('questions = ["One?", "Two?", "Three?"]', 'questions = ["One?", "Two?"]'),
        "starters\\.questions needs at least 3 entries",
    )


def test_missing_starters_section(tmp_path):
    i = BASE.index("[starters]")
    expect_error(tmp_path, BASE[:i], "starters\\.questions")


def test_unknown_top_level_section(tmp_path):
    expect_error(tmp_path, BASE + "\n[bogus]\nx = 1\n", "unknown section bogus")
