import io
import json
import random
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from frizzle.app import create_app
from frizzle.episodes import load_episodes
from frizzle.fakellm import FakeLLM
from frizzle.pipeline import load_prompts
from frizzle.store import Store
from frizzle.voice import Transcriber, VoiceBadReply, VoiceUnavailable
from tests.test_app import FIXTURES, base_cfg


class StubWhisper:
    """Minimal OpenAI-compatible /v1/audio/transcriptions stand-in."""

    def __init__(self):
        self.requests = []
        self.reply = "why do volcanoes erupt"
        self.status = 200
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length) if length else b""
                outer.requests.append(
                    {
                        "path": self.path,
                        "content_type": self.headers.get("Content-Type", ""),
                        "body": body,
                    }
                )
                text = outer.reply if isinstance(outer.reply, str) else ""
                data = text.encode("utf-8")
                self.send_response(outer.status)
                self.send_header("Content-Type", "text/plain")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                outer.requests.append({"path": self.path})
                data = b"ok"
                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server.server_address[1]}/v1"

    def stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)


@pytest.fixture
def stub():
    s = StubWhisper()
    yield s
    s.stop()


def build_client(tmp_path, transcriber=None, cfg=None):
    llm = FakeLLM([])
    app = create_app(
        cfg=cfg if cfg is not None else base_cfg(),
        store=Store(tmp_path / "t.db"),
        llm_factory=lambda p: llm,
        episodes=load_episodes(FIXTURES / "content" / "episodes.json"),
        prompts=load_prompts(FIXTURES / "content"),
        rng=random.Random(1),
        transcriber=transcriber,
        audio_dir=tmp_path / "audio",
    )
    return app.test_client()


def closed_url():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return f"http://127.0.0.1:{port}/v1"


# ---- Transcriber client ----


def test_transcribe_sends_multipart_and_returns_text(stub):
    t = Transcriber(stub.url, model="small")
    assert t.transcribe(b"audio-bytes", "clip.webm") == "why do volcanoes erupt"
    req = stub.requests[0]
    assert req["path"] == "/v1/audio/transcriptions"
    assert req["content_type"].startswith("multipart/form-data; boundary=")
    body = req["body"]
    assert b'name="file"; filename="clip.webm"' in body
    assert b"audio-bytes" in body
    assert b"small" in body
    assert b"language" in body


def test_transcribe_logs_line(stub, tmp_path):
    log = tmp_path / "llm.jsonl"
    Transcriber(stub.url, log_path=log).transcribe(b"x")
    line = json.loads(log.read_text(encoding="utf-8").splitlines()[0])
    assert line["role"] == "transcribe"
    assert line["ok"] is True
    assert line["output"] == "why do volcanoes erupt"
    assert isinstance(line["ms"], int)


def test_transcribe_unwritable_log_does_not_raise(stub, tmp_path):
    t = Transcriber(stub.url, log_path=tmp_path / "nope" / "llm.jsonl")
    assert t.transcribe(b"x")


def test_empty_transcript_is_bad_reply(stub):
    stub.reply = ""
    with pytest.raises(VoiceBadReply):
        Transcriber(stub.url).transcribe(b"x")


def test_http_error_is_unavailable(stub):
    stub.status = 500
    with pytest.raises(VoiceUnavailable):
        Transcriber(stub.url).transcribe(b"x")


def test_unreachable_is_unavailable():
    with pytest.raises(VoiceUnavailable):
        Transcriber(closed_url(), timeout_s=2).transcribe(b"x")


def test_ping_true_and_false(stub):
    assert Transcriber(stub.url).ping() is True
    assert Transcriber("http://127.0.0.1:1/v1").ping() is False


# ---- Routes ----


def test_listening_false_without_transcriber(tmp_path):
    client = build_client(tmp_path)
    resp = client.get("/api/listening")
    assert resp.status_code == 200
    assert resp.get_json() == {"listening": False}


def test_listening_true_with_transcriber(stub, tmp_path):
    client = build_client(tmp_path, transcriber=Transcriber(stub.url))
    assert client.get("/api/listening").get_json() == {"listening": True}


def test_transcribe_route_off(tmp_path):
    client = build_client(tmp_path)
    resp = client.post(
        "/api/transcribe", data={"audio": (io.BytesIO(b"x"), "c.webm")}
    )
    assert resp.status_code == 503
    body = resp.get_json()
    assert body["error"] == "listening_unavailable"
    assert "type it instead" in body["message"]


def test_transcribe_route_happy_path(stub, tmp_path):
    client = build_client(tmp_path, transcriber=Transcriber(stub.url))
    resp = client.post(
        "/api/transcribe", data={"audio": (io.BytesIO(b"audio"), "c.webm")}
    )
    assert resp.status_code == 200
    assert resp.get_json() == {"question": "why do volcanoes erupt"}
    assert b"audio" in stub.requests[0]["body"]


def test_transcribe_route_missing_file(tmp_path):
    client = build_client(tmp_path, transcriber=Transcriber(closed_url()))
    resp = client.post("/api/transcribe", data={}, content_type="multipart/form-data")
    assert resp.status_code == 400
    assert "try again" in resp.get_json()["message"]


def test_transcribe_route_empty_audio(tmp_path):
    client = build_client(tmp_path, transcriber=Transcriber(closed_url()))
    resp = client.post(
        "/api/transcribe", data={"audio": (io.BytesIO(b""), "c.webm")}
    )
    assert resp.status_code == 400


def test_transcribe_route_too_big_is_400(tmp_path):
    from frizzle import app as app_module

    client = build_client(tmp_path, transcriber=Transcriber(closed_url()))
    big = b"a" * (app_module.MAX_AUDIO_BYTES + 1)
    resp = client.post(
        "/api/transcribe", data={"audio": (io.BytesIO(big), "c.webm")}
    )
    assert resp.status_code == 400


def test_transcribe_route_service_down_is_503(tmp_path):
    client = build_client(tmp_path, transcriber=Transcriber(closed_url(), timeout_s=2))
    resp = client.post(
        "/api/transcribe", data={"audio": (io.BytesIO(b"a"), "c.webm")}
    )
    assert resp.status_code == 503
    assert resp.get_json()["error"] == "listening_unavailable"


def test_transcribe_route_long_text_is_400(stub, tmp_path):
    stub.reply = "word " * 400  # longer than cfg.max_question_chars (300)
    client = build_client(tmp_path, transcriber=Transcriber(stub.url))
    resp = client.post(
        "/api/transcribe", data={"audio": (io.BytesIO(b"a"), "c.webm")}
    )
    assert resp.status_code == 400
    assert "fewer words" in resp.get_json()["message"]


def test_transcription_does_not_write_a_turn(stub, tmp_path):
    """Only /api/ask stores turns; transcribing must not touch the transcript."""
    store = Store(tmp_path / "t.db")
    app = create_app(
        cfg=base_cfg(),
        store=store,
        llm_factory=lambda p: FakeLLM([]),
        episodes=load_episodes(FIXTURES / "content" / "episodes.json"),
        prompts=load_prompts(FIXTURES / "content"),
        rng=random.Random(1),
        transcriber=Transcriber(stub.url),
    )
    client = app.test_client()
    client.post(
        "/api/transcribe", data={"audio": (io.BytesIO(b"a"), "c.webm")}
    )
    assert store.conversations(limit=10) == []
    assert Transcriber("http://127.0.0.1:1/v1").ping() is False