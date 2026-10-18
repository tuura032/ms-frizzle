import os
from pathlib import Path

ROOT: Path = Path(__file__).resolve().parent.parent


def config_path() -> Path:
    env = os.environ.get("FRIZZLE_CONFIG")
    return Path(env) if env else ROOT / "config" / "frizzle.toml"


def content_dir() -> Path:
    env = os.environ.get("FRIZZLE_CONTENT")
    return Path(env) if env else ROOT / "content"


def db_path() -> Path:
    env = os.environ.get("FRIZZLE_DB")
    return Path(env) if env else ROOT / "data" / "frizzle.db"


def log_path() -> Path:
    env = os.environ.get("FRIZZLE_LOG")
    return Path(env) if env else ROOT / "data" / "llm.jsonl"
