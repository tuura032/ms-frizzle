"""End-to-end QA journeys over real HTTP, with fake whisper/kokoro services.

Why not Playwright: this repo allows flask/gunicorn/pytest only, and a browser
download would also make QA depend on the internet. These journeys drive the real
app through werkzeug and check what a user would notice, offline and in seconds.

Run: python scripts/qa.py     (exits 0 and prints QA OK, or lists failures)
"""

import json
import os
import random
import socket
import sys
import tempfile
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib import request as urlrequest
from urllib.error import HTTPError

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from werkzeug.serving import make_server  # noqa: E402

from frizzle import paths  # noqa: E402
from frizzle.app import create_app  # noqa: E402
from frizzle.config import load_config  # noqa: E402
from frizzle.episodes import load_episodes  # noqa: E402
from frizzle.fakellm import FakeLLM  # noqa: E402
from frizzle.pipeline import load_prompts  # noqa: E402
from frizzle.store import Store  # noqa: E402
from frizzle.tts import Speaker  # noqa: E402
from frizzle.voice import Transcriber  # noqa: E402

CLASSIFY = json.dumps({"kind": "learning", "reason": "science question about volcanoes"})
ANSWER = "Deep underground, rock gets so hot it melts into magma, and it bursts out as lava!"
WAV = b"RIFF----WAVEfmt " + b"\x00" * 16
TRANSCRIPT = "why do volcanoes erupt"

FAILURES: list[str] = []
CHECKS = 0


def check(ok: bool, label: str) -> None:
    global CHECKS
    CHECKS += 1
    if not ok:
        FAILURES.append(label)
        print(f"  FAIL {label}")
    else:
        print(f"  ok   {label}")


class FakeService:
    """One stub standing in for whisper, kokoro, or any future media service."""

    def __init__(self, kind: str):
        self.kind = kind
        self.calls = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _reply(self, payload: bytes, ctype: str, status: int = 200):
                self.send_response(status)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def do_POST(self):
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length) if length else b""
                outer.calls.append({"path": self.path, "bytes": len(body)})
                if outer.kind == "whisper":
                    self._reply(TRANSCRIPT.encode(), "text/plain")
                else:
                    self._reply(WAV, "audio/wav")

            def do_GET(self):
                outer.calls.append({"path": self.path})
                self._reply(b"ok", "text/plain")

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


def call(base, method, path, body=None, headers=None, raw=False):
    data = None
    hdrs = dict(headers or {})
    if body is not None:
        if isinstance(body, bytes) or raw:
            data = body  # already encoded (multipart); caller sets Content-Type
        else:
            data = json.dumps(body).encode()
            hdrs.setdefault("Content-Type", "application/json")
    req = urlrequest.Request(base + path, data=data, headers=hdrs, method=method)
    try:
        with urlrequest.urlopen(req, timeout=20) as resp:
            payload = resp.read()
            return resp.status, (payload if raw else _maybe_json(payload))
    except HTTPError as e:
        payload = e.read()
        return e.code, (payload if raw else _maybe_json(payload))


def _maybe_json(payload):
    try:
        return json.loads(payload.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return payload


def main() -> int:
    work = Path(tempfile.mkdtemp(prefix="frizzle-qa-"))
    cfg = load_config(paths.config_path())
    pin = {"X-Parent-Pin": cfg.parent_pin}
    llm = FakeLLM([CLASSIFY, ANSWER, CLASSIFY, ANSWER])
    store = Store(work / "qa.db")
    whisper = FakeService("whisper")
    kokoro = FakeService("kokoro")
    app = create_app(
        cfg=cfg,
        store=store,
        llm_factory=lambda p: llm,
        episodes=load_episodes(paths.content_dir() / "episodes.json"),
        prompts=load_prompts(paths.content_dir()),
        rng=random.Random(7),
        transcriber=Transcriber(whisper.url),
        speaker_factory=lambda v: Speaker(kokoro.url, v),
        audio_dir=work / "audio",
    )
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    httpd = make_server("127.0.0.1", port, app)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"

    try:
        print("journey 1: a kid asks a question")
        status, page = call(base, "GET", "/")
        check(status == 200 and "Ask Ms. Frizzle" in page.decode(), "kid page loads")
        check(b"Grown-ups" not in page, "kid page has no 'Grown-ups' wording")
        check(b"settings-corner" in page and b"grownups-link" in page, "the settings gear is there")
        check(b"https://" not in page and b"cdn" not in page.lower(), "nothing loaded from outside")

        status, starters = call(base, "GET", "/api/starters?n=6")
        check(status == 200 and len(starters["starters"]) == 6, "six starter questions")

        cid = uuid.uuid4().hex
        status, asked = call(
            base, "POST", "/api/ask", {"conversation_id": cid, "question": "Why do volcanoes erupt?"}
        )
        check(status == 200 and asked["answer"] == ANSWER, "the answer comes back")
        check(asked["episode"] is not None, "an episode is suggested")
        turn = asked["turn_id"]

        status, _ = call(base, "POST", "/api/ask", {"conversation_id": cid, "question": "   "})
        check(status == 400, "an empty question is refused kindly")

        print("journey 2: hearing the answer")
        status, voice = call(base, "GET", "/api/speaking")
        check(status == 200 and voice["speaking"] is True, "a server voice is available")
        check(len(voice["voices"]) >= 3, "several voices to choose from")

        status, wav = call(base, "GET", f"/api/speech?turn_id={turn}", raw=True)
        check(status == 200 and wav == WAV, "the answer is spoken")
        before = len(kokoro.calls)
        call(base, "GET", f"/api/speech?turn_id={turn}", raw=True)
        check(len(kokoro.calls) == before, "listening again is cached, not re-synthesized")

        print("journey 3: swapping the voice")
        status, _ = call(base, "PUT", "/api/parent/speaker", {"voice": "af_sky"})
        check(status == 401, "without the PIN nothing changes")
        status, saved = call(base, "PUT", "/api/parent/speaker", {"voice": "af_sky"}, pin)
        check(status == 200 and saved["voice"] == "af_sky", "the new voice is saved")
        status, _ = call(base, "PUT", "/api/parent/speaker", {"voice": "elvis"}, pin)
        check(status == 400, "an unknown voice is refused")
        status, _ = call(base, "GET", f"/api/speech?turn_id={turn}", raw=True)
        check(len(kokoro.calls) == before + 1, "the new voice synthesizes exactly once")
        status, kidview = call(base, "GET", "/api/speaking")
        check(kidview["voice"] == "af_sky", "the kid page agrees about the voice")

        print("journey 4: asking by voice")
        status, listening = call(base, "GET", "/api/listening")
        check(status == 200 and listening["listening"] is True, "the mic button will show")
        body, ctype = multipart("audio", "clip.webm", b"fakewebm")
        status, heard = call(base, "POST", "/api/transcribe", body, {"Content-Type": ctype})
        check(status == 200 and heard["question"] == TRANSCRIPT, "the clip becomes a question")
        check(any("transcriptions" in c["path"] for c in whisper.calls), "whisper really was called")
        status, _ = call(base, "POST", "/api/transcribe", b"", {"Content-Type": ctype})
        check(status == 400, "an empty recording is refused")
        check(len(store.conversations(limit=5)[0]["turns"]) >= 1, "the transcript kept the turn")

        print("journey 5: settings are private")
        for path in ["/api/parent/status", "/api/parent/conversations", "/api/parent/speaker"]:
            status, _ = call(base, "GET", path)
            check(status == 401, f"{path} needs the PIN")
        status, _ = call(base, "GET", "/api/parent/status", None, {"X-Parent-Pin": "wrong"})
        check(status == 401, "a wrong PIN is refused")

        print("journey 6: when the bus is in the shop")
        dead = FakeService("kokoro")
        dead.stop()
        down_store = Store(work / "down.db")
        down_store.add_turn(
            conversation_id="b" * 32,
            created_at=__import__("datetime").datetime.now(__import__("datetime").timezone.utc),
            question="Why do volcanoes erupt?",
            answer=ANSWER,
            kind="learning",
            source="model",
            reason="",
            episode_id=None,
            model="m",
            ms_classify=1,
            ms_answer=1,
            flagged=False,
        )
        down = create_app(
            cfg=cfg,
            store=down_store,
            llm_factory=lambda p: FakeLLM([]),
            episodes=load_episodes(paths.content_dir() / "episodes.json"),
            prompts=load_prompts(paths.content_dir()),
            rng=random.Random(1),
            speaker_factory=lambda v: Speaker(dead.url, v, timeout_s=2),
            audio_dir=work / "audio-down",
        ).test_client()
        resp = down.get("/api/speech?turn_id=1")
        check(resp.status_code == 503 and "tune-up" in resp.get_json()["message"], "a dead voice says so kindly")
        off = create_app(
            cfg=cfg,
            store=Store(work / "off.db"),
            llm_factory=lambda p: FakeLLM([]),
            episodes=load_episodes(paths.content_dir() / "episodes.json"),
            prompts=load_prompts(paths.content_dir()),
            rng=random.Random(1),
            audio_dir=work / "audio-off",
        ).test_client()
        check(off.get("/api/speaking").get_json()["speaking"] is False, "no voice configured is allowed")
        check(off.get("/api/listening").get_json()["listening"] is False, "no mic configured is allowed")
        check(off.post("/api/transcribe").status_code == 503, "typing still works without the mic")
    finally:
        httpd.shutdown()
        whisper.stop()
        kokoro.stop()

    print()
    if FAILURES:
        print(f"QA FAILED: {len(FAILURES)} of {CHECKS} checks")
        return 1
    print(f"QA OK ({CHECKS} checks)")
    return 0


def multipart(field, filename, blob):
    boundary = "----qaboundary"
    head = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="{field}"; filename="{filename}"\r\n'
        f"Content-Type: application/octet-stream\r\n\r\n"
    ).encode()
    return head + blob + f"\r\n--{boundary}--\r\n".encode(), f"multipart/form-data; boundary={boundary}"


if __name__ == "__main__":
    sys.exit(main())