import json
import os
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from frizzle.config import Provider


class LLMUnavailable(Exception):
    pass


class LLMBadReply(Exception):
    pass


def _http(
    method: str, url: str, data: bytes | None, headers: dict[str, str], timeout_s: float
) -> tuple[int, bytes]:
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError:
        raise
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise LLMUnavailable(f"request to {url} failed: {e}") from e


class LLMClient:
    def __init__(self, provider: Provider, log_path: str | Path | None):
        self.provider = provider
        self.log_path = Path(log_path) if log_path is not None else None
        self.base = provider.base_url.rstrip("/")
        self._resolved_model: str | None = None

    def model_name(self) -> str:
        m = self.provider.model
        if m != "auto":
            return m
        if self._resolved_model is None:
            self._resolved_model = self._resolve_model()
        return self._resolved_model

    def _resolve_model(self) -> str:
        try:
            status, raw = _http("GET", self.base + "/models", None, {}, 5.0)
        except urllib.error.HTTPError as e:
            raise LLMUnavailable(f"/models returned HTTP {e.code}") from e
        except LLMUnavailable as e:
            raise LLMUnavailable(f"/models failed: {e}") from e
        if status != 200:
            raise LLMUnavailable(f"/models returned HTTP {status}")
        try:
            payload = json.loads(raw)
            return str(payload["data"][0]["id"])
        except (ValueError, KeyError, IndexError, TypeError, UnicodeDecodeError) as e:
            raise LLMUnavailable("/models returned no usable model data") from e

    def ping(self) -> bool:
        try:
            status, _ = _http("GET", self.base + "/models", None, {}, 5.0)
        except (urllib.error.HTTPError, LLMUnavailable):
            return False
        return status == 200

    def chat(
        self,
        role: str,
        messages: list[dict],
        *,
        max_tokens: int,
        temperature: float,
        schema: dict | None = None,
        timeout_s: float = 60,
    ) -> tuple[str, int]:
        start = time.monotonic()
        prompt_chars = sum(len(str(m.get("content") or "")) for m in messages)
        try:
            output, model = self._chat_once(role, messages, max_tokens, temperature, schema, timeout_s)
        except (LLMUnavailable, LLMBadReply) as e:
            known = self.provider.model if self.provider.model != "auto" else None
            self._log(
                role,
                known,
                int((time.monotonic() - start) * 1000),
                False,
                f"{type(e).__name__}: {e}",
                prompt_chars,
                None,
            )
            raise
        ms = int((time.monotonic() - start) * 1000)
        self._log(role, model, ms, True, None, prompt_chars, output)
        return output, ms

    def _chat_once(
        self, role, messages, max_tokens, temperature, schema, timeout_s
    ) -> tuple[str, str]:
        body = {
            "model": self.model_name(),
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "chat_template_kwargs": {"enable_thinking": False},
        }
        if schema is not None:
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": role, "schema": schema},
            }
        headers = {"Content-Type": "application/json"}
        if self.provider.api_key_env:
            headers["Authorization"] = "Bearer " + os.environ.get(self.provider.api_key_env, "")
        url = self.base + "/chat/completions"
        data = json.dumps(body).encode("utf-8")
        retried = False
        while True:
            try:
                status, raw = _http("POST", url, data, headers, timeout_s)
            except urllib.error.HTTPError as e:
                if e.code == 404 and self.provider.model == "auto" and not retried:
                    retried = True
                    self._resolved_model = None
                    body["model"] = self.model_name()
                    data = json.dumps(body).encode("utf-8")
                    continue
                raise LLMUnavailable(f"HTTP {e.code} from /chat/completions") from e
            if status != 200:
                raise LLMUnavailable(f"HTTP {status} from /chat/completions")
            break
        try:
            payload = json.loads(raw)
        except (ValueError, UnicodeDecodeError) as e:
            raise LLMBadReply(f"reply is not JSON: {e}") from e
        try:
            content = payload["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as e:
            raise LLMBadReply("reply has no choices[0].message.content") from e
        if content is None:
            raise LLMBadReply("reply content is null")
        return str(content), str(body["model"])

    def _log(self, role, model, ms, ok, error, prompt_chars, output) -> None:
        if self.log_path is None:
            return
        line = {
            "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "role": role,
            "provider": self.provider.id,
            "model": model,
            "ms": ms,
            "ok": ok,
            "error": error,
            "prompt_chars": prompt_chars,
            "output": output[:2000] if isinstance(output, str) else None,
        }
        try:
            with open(self.log_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(line) + "\n")
        except OSError:
            pass
