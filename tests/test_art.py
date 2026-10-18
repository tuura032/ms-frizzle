from pathlib import Path

from frizzle.app import create_app
from frizzle.config import load_config
from frizzle.fakellm import FakeLLM
from frizzle.pipeline import load_prompts
from frizzle.store import Store

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def client(tmp_path, monkeypatch, content_dir):
    monkeypatch.setenv("FRIZZLE_CONTENT", str(content_dir))
    cfg = load_config(FIXTURES / "config" / "frizzle.toml")
    app = create_app(cfg=cfg, store=Store(tmp_path / "t.db"), llm_factory=lambda p: FakeLLM([]),
                     episodes=[], prompts=load_prompts(FIXTURES / "content"))
    return app.test_client()


def test_art_defaults_to_builtin_svg(tmp_path, monkeypatch):
    c = client(tmp_path, monkeypatch, tmp_path / "empty-content")
    for name in ("hero", "avatar"):
        r = c.get("/art/" + name)
        assert r.status_code == 200
        assert r.mimetype == "image/svg+xml"
        assert b"<svg" in r.data


def test_art_owner_file_wins(tmp_path, monkeypatch):
    content = tmp_path / "content"
    (content / "art").mkdir(parents=True)
    (content / "art" / "hero.png").write_bytes(b"\x89PNG fake")
    c = client(tmp_path, monkeypatch, content)
    r = c.get("/art/hero")
    assert r.status_code == 200
    assert r.mimetype == "image/png"
    assert r.data == b"\x89PNG fake"
    assert c.get("/art/avatar").mimetype == "image/svg+xml"


def test_art_unknown_name_404(tmp_path, monkeypatch):
    c = client(tmp_path, monkeypatch, tmp_path)
    assert c.get("/art/../config").status_code == 404
    assert c.get("/art/secret").status_code == 404
