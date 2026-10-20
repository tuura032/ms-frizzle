"""Real-HTTP smoke test with FakeLLM. Starts the app on a free port, makes real
requests, prints SMOKE OK and exits 0, or prints the failure and exits 1. Stops by itself."""

import json
import os
import random
import socket
import sys
import threading
import uuid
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

CLASSIFY = json.dumps({"kind": "learning", "reason": "science question about volcanoes"})
ANSWER = (
    "Deep underground, rock gets so hot it melts into magma. "
    "The magma pushes up and bursts out as lava!"
)


def fail(message: str) -> None:
    print(f"SMOKE FAIL: {message}")
    sys.exit(1)


def check(condition: bool, message: str) -> None:
    if not condition:
        fail(message)


def get(base: str, path: str, pin: str | None = None) -> tuple[int, dict | str]:
    req = urlrequest.Request(base + path)
    if pin is not None:
        req.add_header("X-Parent-Pin", pin)
    try:
        with urlrequest.urlopen(req, timeout=15) as resp:
            body = resp.read().decode("utf-8")
            return resp.status, json.loads(body) if path.startswith("/api/") else body
    except HTTPError as e:
        body = e.read().decode("utf-8")
        try:
            return e.code, json.loads(body)
        except ValueError:
            return e.code, body


def post(base: str, path: str, body: dict) -> tuple[int, dict]:
    req = urlrequest.Request(
        base + path,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlrequest.urlopen(req, timeout=15) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))


def main() -> None:
    workdir = ROOT / "tmp" / "smoke"
    workdir.mkdir(parents=True, exist_ok=True)
    db_path = workdir / f"smoke-{os.getpid()}.db"

    cfg = load_config(paths.config_path())
    prompts = load_prompts(paths.content_dir())
    episodes = load_episodes(paths.content_dir() / "episodes.json")
    fake = FakeLLM([CLASSIFY, ANSWER])
    store = Store(db_path)
    app = create_app(
        cfg=cfg,
        store=store,
        llm_factory=lambda p: fake,
        episodes=episodes,
        prompts=prompts,
        rng=random.Random(1),
    )

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    httpd = make_server("127.0.0.1", port, app)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    try:
        status, body = get(base, "/")
        check(status == 200 and "Ask Ms. Frizzle" in body, f"GET / -> {status} {body!r:.80}")

        status, body = get(base, "/parent")
        check(status == 200 and "Grown-ups" in body, f"GET /parent -> {status} {body!r:.80}")

        status, body = get(base, "/api/health")
        check(status == 200 and body == {"ok": True}, f"GET /api/health -> {status} {body!r}")

        status, body = get(base, "/api/starters?n=6")
        check(status == 200, f"GET /api/starters -> {status}")
        check(len(body.get("starters", [])) == 6, f"starters not 6: {body!r}")
        check(len(set(body["starters"])) == 6, f"starters have repeats: {body!r}")

        status, body = get(base, "/api/voice")
        check(status == 200 and body == {"voice": "auto"}, f"GET /api/voice -> {status} {body!r}")

        status, body = post(
            base, "/api/ask", {"conversation_id": uuid.uuid4().hex, "question": "Why do volcanoes erupt?"}
        )
        check(status == 200, f"POST /api/ask -> {status} {body!r}")
        check(body.get("answer") == ANSWER, f"ask answer: {body!r}")
        check(body.get("kind") == "learning", f"ask kind: {body!r}")
        check(body.get("source") == "model", f"ask source: {body!r}")
        check(isinstance(body.get("turn_id"), int), f"ask turn_id: {body!r}")
        check(body.get("episode") == {"id": "blows-its-top", "display": "The Magic School Bus Blows Its Top"},
              f"ask episode: {body.get('episode')!r}")

        status, body = get(base, "/api/parent/status")
        check(status == 401 and body == {"error": "unauthorized"}, f"status no pin -> {status} {body!r}")

        status, body = get(base, "/api/parent/status", pin="0000")
        check(status == 401 and body == {"error": "unauthorized"}, f"status wrong pin -> {status} {body!r}")

        status, body = get(base, "/api/parent/status", pin=cfg.parent_pin)
        check(status == 200, f"status right pin -> {status} {body!r}")
        check(body.get("reachable") is True, f"status reachable: {body!r}")
        check(body.get("model") == "fake-model", f"status model: {body!r}")
        check(body.get("provider", {}).get("id") == cfg.default_provider, f"status provider: {body!r}")
    finally:
        httpd.shutdown()
        thread.join(timeout=5)

    print("SMOKE OK")


if __name__ == "__main__":
    main()
