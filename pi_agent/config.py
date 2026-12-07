"""Settings, read from environment variables (and a .env file if present)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _load_dotenv(path: Path) -> None:
    """Minimal .env loader so the Pi needs no extra package. Real env wins."""
    if not path.is_file():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip())


@dataclass(frozen=True)
class Config:
    model: str = "claude-opus-5-5"
    effort: str = "low"
    hardware: str = "mock"  # "mock" or "pi"
    audio_device: str = "default"
    vosk_model: str = ""
    piper_voice: str = ""
    idle_reset_s: int = 300

    @classmethod
    def from_env(cls, dotenv: Path | None = Path(".env")) -> "Config":
        if dotenv is not None:
            _load_dotenv(dotenv)
        e = os.environ.get
        return cls(
            model=e("PI_AGENT_MODEL", cls.model),
            effort=e("PI_AGENT_EFFORT", cls.effort),
            hardware=e("PI_AGENT_HARDWARE", cls.hardware),
            audio_device=e("PI_AGENT_AUDIO_DEVICE", cls.audio_device),
            vosk_model=e("PI_AGENT_VOSK_MODEL", cls.vosk_model),
            piper_voice=e("PI_AGENT_PIPER_VOICE", cls.piper_voice),
            idle_reset_s=int(e("PI_AGENT_IDLE_RESET_S", str(cls.idle_reset_s))),
        )
