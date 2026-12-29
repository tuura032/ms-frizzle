"""Voice input: send a recorded clip to an OpenAI-compatible transcription
service and get the question text back. Standard library only, like llm.py."""

import json
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone


class VoiceUnavailable(Exception):
    pass


class VoiceBadReply(Exception):
    pass


def _multipart(fields: dict[str, str], filename: str, data: bytes) -> tuple[bytes, str]:
    """Build a multipart/form-data body by hand (no external deps)."""
    boundary = "----frizzle" + format(int(time.monotonic_ns()), "x")[-12:]
    parts = []
    for key, value in fields.items():
        parts.append(
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{key}"\r\n\r\n'
            f"{value}\r\n".encode("utf-8")
        )
    parts.append(
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        f"Content-Type: application/octet-stream\r\n\r\n".encode("utf-8")
    )
    parts.append(data)
    parts.append(f"\r\n--{boundary}--\r\n".encode("utf-8"))
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


class Transcriber:
    def __init__(self, base_url: str, model: str = "whisper-1", timeout_s: float = 30.0, log_path=None):
        # Accept "http://host:8000" or "http://host:8000/v1"; store the root.
        base = base_url.rstrip("/")
        if base.endswith("/v1"):
            base = base[: -len("/v1")]
        self.base = base
        self.model = model
        self.timeout_s = timeout_s
        self.log_path = log_path

    def ping(self) -> bool:
        try:
            req = urllib.request.Request(self.base + "/health", method="GET")
            with urllib.request.urlopen(req, timeout=3.0) as resp:
                return resp.status == 200
        except Exception:
            return False

    def transcribe(self, data: bytes, filename: str = "clip.webm") -> str:
        start = time.monotonic()
        body, content_type = _multipart(
            {"model": self.model, "response_format": "text", "language": "en"},
            filename,
            data,
        )
        req = urllib.request.Request(
            self.base + "/v1/audio/transcriptions",
            data=body,
            headers={"Content-Type": content_type},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                raw = resp.read()
        except urllib.error.HTTPError as e:
            self._log(int((time.monotonic() - start) * 1000), False, f"HTTP {e.code}", None)
            raise VoiceUnavailable(f"transcription returned HTTP {e.code}") from e
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            self._log(int((time.monotonic() - start) * 1000), False, type(e).__name__, None)
            raise VoiceUnavailable(f"transcription service unreachable: {e}") from e

        text = raw.decode("utf-8", errors="replace").strip()
        if not text:
            self._log(int((time.monotonic() - start) * 1000), False, "empty reply", None)
            raise VoiceBadReply("service returned an empty transcript")
        self._log(int((time.monotonic() - start) * 1000), True, None, text)
        return text

    def _log(self, ms: int, ok: bool, error, text) -> None:
        if self.log_path is None:
            return
        line = {
            "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "role": "transcribe",
            "provider": "whisper",
            "model": self.model,
            "ms": ms,
            "ok": ok,
            "error": error,
            "output": text[:500] if isinstance(text, str) else None,
        }
        try:
            with open(self.log_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(line) + "\n")
        except OSError:
            pass