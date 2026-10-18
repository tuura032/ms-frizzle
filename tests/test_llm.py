import json
import re
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from frizzle.config import Provider
from frizzle.fakellm import FakeLLM
from frizzle.llm import LLMBadReply, LLMClient, LLMUnavailable

DEFAULT_OK = {"choices": [{"message": {"content": "ok answer"}}]}


def make_provider(base_url, model="test-model", api_key_env=""):
    return Provider(
        id="p1", label="P1", type="openai", base_url=base_url, model=model, api_key_env=api_key_env
    )


class Stub:
    def __init__(self):
        self.requests = []
        self.queue = []  # (status, payload-dict) or ("sleep", seconds)
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _handle(self):
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length) if length else b""
                outer.requests.append(
                    {
                        "method": self.command,
                        "path": self.path,
                        "headers": dict(self.headers),
                        "body": json.loads(body) if body else None,
                    }
                )
                item = outer.queue.pop(0) if outer.queue else (200, DEFAULT_OK)
                if item[0] == "sleep":
                    time.sleep(item[1])
                    status, payload = 200, DEFAULT_OK
                else:
                    status, payload = item
                data = json.dumps(payload).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                self._handle()

            def do_POST(self):
                self._handle()

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server.server_address[1]}"

    def stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)

    def posts(self):
        return [r for r in self.requests if r["path"] == "/chat/completions"]

    def gets(self):
        return [r for r in self.requests if r["path"] == "/models"]


@pytest.fixture
def stub():
    s = Stub()
    yield s
    s.stop()


def test_r17_request_body_no_schema(stub):
    client = LLMClient(make_provider(stub.url), None)
    content, ms = client.chat(
        "classify",
        [{"role": "system", "content": "s"}, {"role": "user", "content": "q"}],
        max_tokens=60,
        temperature=0.0,
        schema=None,
        timeout_s=5,
    )
    assert content == "ok answer"
    assert isinstance(ms, int) and ms >= 0
    body = stub.posts()[0]["body"]
    assert body["model"] == "test-model"
    assert body["messages"] == [{"role": "system", "content": "s"}, {"role": "user", "content": "q"}]
    assert body["max_tokens"] == 60
    assert body["temperature"] == 0.0
    assert body["chat_template_kwargs"] == {"enable_thinking": False}
    assert "response_format" not in body


def test_r17_request_body_with_schema(stub):
    schema = {"type": "object", "properties": {"kind": {"type": "string"}}}
    client = LLMClient(make_provider(stub.url), None)
    client.chat("classify", [{"role": "user", "content": "q"}], max_tokens=60, temperature=0.0, schema=schema)
    body = stub.posts()[0]["body"]
    assert body["response_format"] == {
        "type": "json_schema",
        "json_schema": {"name": "classify", "schema": schema},
    }


def test_r17_bearer_header_only_with_api_key_env(stub, monkeypatch):
    monkeypatch.setenv("FRIZZLE_TEST_KEY", "sekret")
    with_key = LLMClient(make_provider(stub.url, api_key_env="FRIZZLE_TEST_KEY"), None)
    no_key = LLMClient(make_provider(stub.url), None)
    with_key.chat("answer", [{"role": "user", "content": "q"}], max_tokens=10, temperature=0.7)
    no_key.chat("answer", [{"role": "user", "content": "q"}], max_tokens=10, temperature=0.7)
    assert stub.requests[0]["headers"].get("Authorization") == "Bearer sekret"
    assert "Authorization" not in stub.requests[1]["headers"]


def test_r18_auto_resolves_from_models(stub):
    stub.queue.append((200, {"data": [{"id": "real-model-1"}]}))
    client = LLMClient(make_provider(stub.url, model="auto"), None)
    assert client.model_name() == "real-model-1"
    content, _ = client.chat("answer", [{"role": "user", "content": "hi"}], max_tokens=10, temperature=0.7)
    assert content == "ok answer"
    assert stub.posts()[0]["body"]["model"] == "real-model-1"
    assert len(stub.gets()) == 1  # cached, not re-fetched per chat


def test_r18_404_re_resolves_and_retries_once(stub):
    stub.queue.extend(
        [
            (200, {"data": [{"id": "stale"}]}),
            (404, {"error": "no such model"}),
            (200, {"data": [{"id": "fresh"}]}),
        ]
    )
    client = LLMClient(make_provider(stub.url, model="auto"), None)
    content, _ = client.chat("answer", [{"role": "user", "content": "hi"}], max_tokens=10, temperature=0.7)
    assert content == "ok answer"
    posts = stub.posts()
    assert len(posts) == 2
    assert posts[0]["body"]["model"] == "stale"
    assert posts[1]["body"]["model"] == "fresh"


def test_r18_404_twice_is_unavailable(stub):
    stub.queue.extend(
        [
            (200, {"data": [{"id": "stale"}]}),
            (404, {"error": "no"}),
            (200, {"data": [{"id": "fresh"}]}),
            (404, {"error": "still no"}),
        ]
    )
    client = LLMClient(make_provider(stub.url, model="auto"), None)
    with pytest.raises(LLMUnavailable):
        client.chat("answer", [{"role": "user", "content": "hi"}], max_tokens=10, temperature=0.7)
    assert len(stub.posts()) == 2  # retried exactly once


def test_r18_500_is_unavailable(stub):
    stub.queue.append((500, {"error": "boom"}))
    client = LLMClient(make_provider(stub.url), None)
    with pytest.raises(LLMUnavailable):
        client.chat("answer", [{"role": "user", "content": "hi"}], max_tokens=10, temperature=0.7)


def test_r18_timeout_is_unavailable(stub):
    stub.queue.append(("sleep", 3))
    client = LLMClient(make_provider(stub.url), None)
    t0 = time.monotonic()
    with pytest.raises(LLMUnavailable):
        client.chat("answer", [{"role": "user", "content": "hi"}], max_tokens=10, temperature=0.7, timeout_s=1.0)
    assert time.monotonic() - t0 < 5


def test_r18_closed_port_is_unavailable():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    client = LLMClient(make_provider(f"http://127.0.0.1:{port}"), None)
    with pytest.raises(LLMUnavailable):
        client.chat("answer", [{"role": "user", "content": "hi"}], max_tokens=10, temperature=0.7, timeout_s=2)


def test_r18_null_content_is_bad_reply(stub):
    stub.queue.append((200, {"choices": [{"message": {"content": None}}]}))
    client = LLMClient(make_provider(stub.url), None)
    with pytest.raises(LLMBadReply):
        client.chat("answer", [{"role": "user", "content": "hi"}], max_tokens=10, temperature=0.7)


def test_r18_missing_content_is_bad_reply(stub):
    stub.queue.append((200, {"choices": [{"message": {}}]}))
    client = LLMClient(make_provider(stub.url), None)
    with pytest.raises(LLMBadReply):
        client.chat("answer", [{"role": "user", "content": "hi"}], max_tokens=10, temperature=0.7)


def test_r18_models_without_data_is_unavailable(stub):
    stub.queue.append((200, {"data": []}))
    client = LLMClient(make_provider(stub.url, model="auto"), None)
    with pytest.raises(LLMUnavailable):
        client.model_name()


def test_r18_models_http_error_is_unavailable(stub):
    stub.queue.append((500, {"error": "boom"}))
    client = LLMClient(make_provider(stub.url, model="auto"), None)
    with pytest.raises(LLMUnavailable):
        client.model_name()


def test_r18_models_unreachable_is_unavailable():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    client = LLMClient(make_provider(f"http://127.0.0.1:{port}", model="auto"), None)
    with pytest.raises(LLMUnavailable):
        client.model_name()


def test_r19_log_lines(stub, tmp_path):
    log = tmp_path / "llm.jsonl"
    client = LLMClient(make_provider(stub.url), log)
    client.chat(
        "classify",
        [{"role": "system", "content": "sys"}, {"role": "user", "content": 'New message: "x"'}],
        max_tokens=60,
        temperature=0.0,
        schema={"type": "object"},
    )
    stub.queue.append((500, {"error": "boom"}))
    with pytest.raises(LLMUnavailable):
        client.chat("answer", [{"role": "user", "content": "hi"}], max_tokens=10, temperature=0.7)
    lines = [json.loads(l) for l in log.read_text(encoding="utf-8").splitlines()]
    assert len(lines) == 2
    ok_line, bad_line = lines
    assert set(ok_line) == {"ts", "role", "provider", "model", "ms", "ok", "error", "prompt_chars", "output"}
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", ok_line["ts"])
    assert ok_line["role"] == "classify"
    assert ok_line["provider"] == "p1"
    assert ok_line["model"] == "test-model"
    assert ok_line["ok"] is True
    assert ok_line["error"] is None
    assert ok_line["output"] == "ok answer"
    assert ok_line["prompt_chars"] == len("sys") + len('New message: "x"')
    assert isinstance(ok_line["ms"], int) and ok_line["ms"] >= 0
    assert bad_line["ok"] is False
    assert bad_line["error"].startswith("LLMUnavailable")
    assert bad_line["output"] is None
    assert set(bad_line) == set(ok_line)


def test_r19_log_output_truncated_to_2000(stub, tmp_path):
    log = tmp_path / "llm.jsonl"
    stub.queue.append((200, {"choices": [{"message": {"content": "x" * 3000}}]}))
    client = LLMClient(make_provider(stub.url), log)
    client.chat("answer", [{"role": "user", "content": "hi"}], max_tokens=10, temperature=0.7)
    line = json.loads(log.read_text(encoding="utf-8").splitlines()[0])
    assert line["output"] == "x" * 2000


def test_r19_no_log_when_log_path_none(stub):
    client = LLMClient(make_provider(stub.url), None)
    content, _ = client.chat("answer", [{"role": "user", "content": "hi"}], max_tokens=10, temperature=0.7)
    assert content == "ok answer"


def test_r19_unwritable_log_path_does_not_raise(stub, tmp_path):
    client = LLMClient(make_provider(stub.url), tmp_path / "no_such_dir" / "llm.jsonl")
    content, _ = client.chat("answer", [{"role": "user", "content": "hi"}], max_tokens=10, temperature=0.7)
    assert content == "ok answer"


def test_ping_true_and_false(stub):
    client = LLMClient(make_provider(stub.url), None)
    assert client.ping() is True
    stub.queue.append((500, {"error": "boom"}))
    assert client.ping() is False


def test_fakellm_replies_calls_and_ping():
    fake = FakeLLM(["hello", ValueError("boom"), lambda role, messages: f"got {role}"])
    assert fake.model_name() == "fake-model"
    assert FakeLLM([], model="m2").model_name() == "m2"
    assert fake.ping() is True
    content, ms = fake.chat("classify", [{"role": "user", "content": "q"}], max_tokens=60, temperature=0.0)
    assert (content, ms) == ("hello", 5)
    with pytest.raises(ValueError):
        fake.chat("classify", [], max_tokens=60, temperature=0.0)
    content, ms = fake.chat(
        "answer", [{"role": "user", "content": "q"}], max_tokens=350, temperature=0.7, schema={"s": 1}
    )
    assert (content, ms) == ("got answer", 5)
    with pytest.raises(AssertionError):
        fake.chat("answer", [], max_tokens=350, temperature=0.7)
    assert fake.calls[0] == {
        "role": "classify",
        "messages": [{"role": "user", "content": "q"}],
        "schema": None,
        "max_tokens": 60,
        "temperature": 0.0,
    }
    assert fake.calls[2]["schema"] == {"s": 1}
    assert fake.calls[2]["temperature"] == 0.7
