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
from frizzle.tts import Speaker, cache_name, prune_audio
from frizzle import voices
from frizzle.voice import VoiceBadReply, VoiceUnavailable
from tests.test_app import FIXTURES, base_cfg

WAV = b"RIFF----WAVEfmt " + b"\x00" * 16
CLASSIFY = json.dumps({"kind": "learning", "reason": "science question"})
ANSWER = "Volcanoes erupt because hot rock melts into magma underground!"


class StubKokoro:
    def __init__(self):
        self.requests = []
        self.status = 200
        self.payload = WAV
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length) if length else b""
                try:
                    parsed = json.loads(body) if body else None
                except ValueError:
                    parsed = None
                outer.requests.append({"path": self.path, "json": parsed})
                data = outer.payload if outer.status == 200 else b"{}"
                self.send_response(outer.status)
                self.send_header("Content-Type", "audio/wav")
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

    def calls(self):
        return [r for r in self.requests if r["path"] == "/v1/audio/speech"]


@pytest.fixture
def stub():
    s = StubKokoro()
    yield s
    s.stop()


def closed_url():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return f"http://127.0.0.1:{port}/v1"


def build(tmp_path, speaker=None, answers=()):
    from datetime import datetime, timezone

    store = Store(tmp_path / "t.db")
    for i, text in enumerate(answers):
        store.add_turn(
            conversation_id="a" * 32,
            created_at=datetime.now(timezone.utc),
            question=f"q{i}",
            answer=text,
            kind="learning",
            source="model",
            reason="",
            episode_id=None,
            model="m",
            ms_classify=1,
            ms_answer=1,
            flagged=False,
        )
    app = create_app(
        cfg=base_cfg(),
        store=store,
        llm_factory=lambda p: FakeLLM([CLASSIFY, ANSWER]),
        episodes=load_episodes(FIXTURES / "content" / "episodes.json"),
        prompts=load_prompts(FIXTURES / "content"),
        rng=random.Random(1),
        speaker_factory=(lambda v: speaker) if speaker else None,
        audio_dir=tmp_path / "audio",
    )
    return app.test_client(), store


# ---- Speaker client ----


def test_synthesize_request_body_and_audio(stub):
    s = Speaker(stub.url, voice="af_sky", speed=1.1)
    assert s.synthesize("hello!") == WAV
    req = stub.calls()[0]
    assert req["json"]["voice"] == "af_sky"
    assert req["json"]["input"] == "hello!"
    assert req["json"]["response_format"] == "wav"
    assert req["json"]["speed"] == 1.1


def test_base_url_tolerates_v1_suffix(stub):
    assert Speaker(stub.url.rstrip("/")).base == stub.url[: -len("/v1")]


def test_cache_name_is_stable_and_voice_specific():
    assert cache_name("hi", "af_heart") == cache_name("hi", "af_heart")
    assert cache_name("hi", "af_heart") != cache_name("hi", "af_sky")
    assert cache_name("hi", "af_heart").endswith(".wav")


def test_empty_audio_is_bad_reply(stub):
    stub.status = 500
    with pytest.raises(VoiceUnavailable):
        Speaker(stub.url).synthesize("hi")


def test_unreachable_is_unavailable():
    with pytest.raises(VoiceUnavailable):
        Speaker(closed_url(), timeout_s=2).synthesize("hi")


def test_log_line_written(stub, tmp_path):
    log = tmp_path / "llm.jsonl"
    Speaker(stub.url, log_path=log).synthesize("hi")
    line = json.loads(log.read_text(encoding="utf-8").splitlines()[0])
    assert line["role"] == "speak"
    assert line["ok"] is True
    assert line["prompt_chars"] == 2


def test_speed_is_clamped(monkeypatch):
    monkeypatch.setenv("FRIZZLE_SPEECH_SPEED", "9")
    from frizzle import paths

    assert paths.speech_speed() == 2.0
    monkeypatch.setenv("FRIZZLE_SPEECH_SPEED", "not a number")
    assert paths.speech_speed() == 1.05


def test_prune_audio_keeps_newest(tmp_path):
    d = tmp_path / "audio"
    d.mkdir()
    for i in range(5):
        (d / f"{i}.wav").write_bytes(b"x")
    assert prune_audio(d, keep=2) == 3
    assert len(list(d.glob("*.wav"))) == 2


# ---- Routes ----


def test_speaking_false_without_speaker(tmp_path):
    client, _ = build(tmp_path)
    resp = client.get("/api/speaking")
    assert resp.status_code == 200
    assert resp.get_json() == {"speaking": False, "voice": "", "voices": []}


def test_speaking_true_with_speaker(stub, tmp_path):
    client, _ = build(tmp_path, speaker=Speaker(stub.url, voice="af_heart"))
    body = client.get("/api/speaking").get_json()
    assert body["speaking"] is True
    assert body["voice"] == "af_heart"
    assert [v["id"] for v in body["voices"]] == list(voices.ALL_IDS)


def test_speech_route_off_is_503(tmp_path):
    client, _ = build(tmp_path)
    resp = client.get("/api/speech?turn_id=1")
    assert resp.status_code == 503
    body = resp.get_json()
    assert body["error"] == "speaking_unavailable"
    assert body["message"]  # the canned "bus is in the shop" line


def test_speech_route_unknown_turn_is_404(stub, tmp_path):
    client, _ = build(tmp_path, speaker=Speaker(stub.url), answers=["one answer"])
    resp = client.get("/api/speech?turn_id=99")
    assert resp.status_code == 404
    assert stub.calls() == []  # never synthesized anything


def test_speech_route_bad_turn_id_is_400(stub, tmp_path):
    client, _ = build(tmp_path, speaker=Speaker(stub.url))
    assert client.get("/api/speech?turn_id=abc").status_code == 400
    assert client.get("/api/speech").status_code == 400


def test_speech_route_returns_wav_and_caches(stub, tmp_path):
    client, _ = build(tmp_path, speaker=Speaker(stub.url, voice="af_heart"), answers=[ANSWER])
    resp = client.get("/api/speech?turn_id=1")
    assert resp.status_code == 200
    assert resp.mimetype == "audio/wav"
    assert resp.data == WAV
    assert len(stub.calls()) == 1
    cached = list((tmp_path / "audio").glob("*.wav"))
    assert len(cached) == 1
    assert cached[0].name == cache_name(ANSWER, "af_heart")

    again = client.get("/api/speech?turn_id=1")
    assert again.data == WAV
    assert len(stub.calls()) == 1  # second time is served from the cache


def test_speech_route_service_down_is_503(tmp_path):
    client, _ = build(tmp_path, speaker=Speaker(closed_url(), timeout_s=2), answers=[ANSWER])
    resp = client.get("/api/speech?turn_id=1")
    assert resp.status_code == 503
    assert resp.get_json()["error"] == "speaking_unavailable"
    assert not list((tmp_path / "audio").glob("*.wav"))  # nothing half-written


def test_only_stored_answers_can_be_spoken(stub, tmp_path):
    """No arbitrary text endpoint: an unknown turn never reaches the synthesizer."""
    client, store = build(tmp_path, speaker=Speaker(stub.url))
    assert store.answer(1) is None
    client.get("/api/speech?turn_id=1")
    assert stub.calls() == []


# ---- The voice toggle (grown-ups page) ----


def pin():
    return {"X-Parent-Pin": "1234"}


def test_parent_speaker_requires_pin(stub, tmp_path):
    client, _ = build(tmp_path, speaker=Speaker(stub.url))
    assert client.get("/api/parent/speaker").status_code == 401
    assert client.put("/api/parent/speaker", json={"voice": "af_sky"}).status_code == 401


def test_parent_speaker_lists_and_persists_choice(stub, tmp_path):
    client, store = build(tmp_path, speaker=Speaker(stub.url))
    got = client.get("/api/parent/speaker", headers=pin()).get_json()
    assert got["speaking"] is True
    assert [v["id"] for v in got["voices"]] == list(voices.ALL_IDS)
    assert got["voice"] == "af_heart"  # default before anyone picks

    saved = client.put("/api/parent/speaker", json={"voice": "af_sky"}, headers=pin())
    assert saved.status_code == 200
    assert saved.get_json() == {"voice": "af_sky"}
    assert store.get_setting("speaker") == "af_sky"
    assert client.get("/api/parent/speaker", headers=pin()).get_json()["voice"] == "af_sky"
    # the kid page agrees without a pin
    assert client.get("/api/speaking").get_json()["voice"] == "af_sky"


def test_parent_speaker_rejects_unknown_voice(stub, tmp_path):
    client, store = build(tmp_path, speaker=Speaker(stub.url))
    resp = client.put("/api/parent/speaker", json={"voice": "someone-elses-voice"}, headers=pin())
    assert resp.status_code == 400
    assert "listed voices" in resp.get_json()["message"]
    assert store.get_setting("speaker") is None  # nothing was stored


def test_changing_voice_uses_a_separate_cache_entry(stub, tmp_path):
    """Two voices means two clips; neither overwrites the other."""
    client, _ = build(
        tmp_path, speaker=Speaker(stub.url), answers=[ANSWER]
    )
    assert client.get("/api/speech?turn_id=1").status_code == 200
    client.put("/api/parent/speaker", json={"voice": "af_sky"}, headers=pin())
    assert client.get("/api/speech?turn_id=1").status_code == 200
    assert len(list((tmp_path / "audio").glob("*.wav"))) == 2
    names = {p.name for p in (tmp_path / "audio").glob("*.wav")}
    assert names == {cache_name(ANSWER, "af_heart"), cache_name(ANSWER, "af_sky")}


def test_voices_module_is_consistent():
    assert len(voices.ALL_IDS) == len(set(voices.ALL_IDS))
    assert all(voices.label(v) for v in voices.ALL_IDS)
    assert voices.is_known(voices.DEFAULT_VOICE)
    assert not voices.is_known("")
    assert voices.label("nope") == ""
    assert [v["id"] for v in voices.as_options()] == list(voices.ALL_IDS)


def test_prune_audio_missing_dir(tmp_path):
    assert prune_audio(tmp_path / "nope") == 0