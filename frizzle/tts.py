"""Text-to-speech: send an answer to an OpenAI-compatible TTS service (Kokoro)
and get WAV bytes back. Standard library only, like llm.py and voice.py."""

import hashlib
import json
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from frizzle.voice import VoiceBadReply, VoiceUnavailable


def cache_name(text: str, voice: str) -> str:
    digest = hashlib.sha1((voice + "\n" + text).encode("utf-8")).hexdigest()
    return digest[:24] + ".wav"


class Speaker:
    def __init__(self, base_url: str, voice: str = "af_heart", speed: float = 1.0, timeout_s: float = 30.0, log_path=None):
        base = base_url.rstrip("/")
        if base.endswith("/v1"):
            base = base[: -len("/v1")]
        self.base = base
        self.voice = voice
        self.speed = speed
        self.timeout_s = timeout_s
        self.log_path = log_path

    def ping(self) -> bool:
        try:
            req = urllib.request.Request(self.base + "/health", method="GET")
            with urllib.request.urlopen(req, timeout=3.0) as resp:
                return resp.status == 200
        except Exception:
            return False

    def synthesize(self, text: str) -> bytes:
        start = time.monotonic()
        body = json.dumps(
            {"model": "kokoro", "input": text, "voice": self.voice, "response_format": "wav", "speed": self.speed}
        ).encode("utf-8")
        req = urllib.request.Request(
            self.base + "/v1/audio/speech",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                audio = resp.read()
        except urllib.error.HTTPError as e:
            self._log(int((time.monotonic() - start) * 1000), False, f"HTTP {e.code}", len(text))
            raise VoiceUnavailable(f"speech service returned HTTP {e.code}") from e
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            self._log(int((time.monotonic() - start) * 1000), False, type(e).__name__, len(text))
            raise VoiceUnavailable(f"speech service unreachable: {e}") from e
        if not audio:
            self._log(int((time.monotonic() - start) * 1000), False, "empty audio", len(text))
            raise VoiceBadReply("speech service returned no audio")
        self._log(int((time.monotonic() - start) * 1000), True, None, len(text))
        return audio

    def _log(self, ms: int, ok: bool, error, chars) -> None:
        if self.log_path is None:
            return
        line = {
            "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "role": "speak",
            "provider": "kokoro",
            "model": self.voice,
            "ms": ms,
            "ok": ok,
            "error": error,
            "prompt_chars": chars,
        }
        try:
            with open(self.log_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(line) + "\n")
        except OSError:
            pass


def prune_audio(audio_dir: Path, keep: int = 200) -> int:
    """Keep the newest `keep` cached clips; a kid's day of questions should not grow forever."""
    if not audio_dir.is_dir():
        return 0
    files = sorted(audio_dir.glob("*.wav"), key=lambda p: p.stat().st_mtime_ns, reverse=True)
    removed = 0
    for path in files[keep:]:
        try:
            path.unlink()
            removed += 1
        except OSError:
            pass
    return removed