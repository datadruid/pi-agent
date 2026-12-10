"""Settings, read from environment variables (and a .env file if present)."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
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


PROFILES_DIR = Path(__file__).resolve().parent.parent / "profiles"


def board_model() -> str:
    try:
        return Path("/proc/device-tree/model").read_text(errors="replace").strip("\x00 \n")
    except OSError:
        return ""


def auto_profile() -> str:
    """PI_AGENT_PROFILE=auto: the same card works on the Pi 4 bench and the Zero 2 W."""
    return "zero" if "Zero 2" in board_model() else "touch"


def _peek(path: Path | None, key: str) -> str:
    """One key's value from a .env file, without loading it."""
    if path is None or not path.is_file():
        return ""
    for line in path.read_text().splitlines():
        k, sep, v = line.strip().partition("=")
        if sep and k.strip() == key:
            return v.strip()
    return ""


@dataclass(frozen=True)
class Config:
    model: str = "claude-haiku-5-5"
    effort: str = "low"
    hardware: str = "mock"  # "mock" or "pi"
    audio_device: str = "default"
    mic_device: str = ""  # empty = same as audio_device
    vosk_model: str = ""
    piper_voice: str = ""
    tts: str = "local"  # "openrouter" (cloud voice) or "local" (piper / espeak-ng)
    tts_model: str = "qwen/qwen-audio-3.1-tts-flash"
    tts_voice: str = "Luca_v3.1"
    tts_format: str = "pcm"  # 24 kHz 16-bit mono; "mp3" needs mpg123 or ffmpeg
    brain: str = "claude"  # "picoclaw": hand each request to PicoClaw (web, weather, reminders, skills)
    music: str = "off"  # "ncspot": Spotify via a running ncspot
    ncspot_socket: str = ""  # default $XDG_RUNTIME_DIR/ncspot/ncspot.sock
    idle_reset_s: int = 300
    provider: str = "anthropic"  # "anthropic" or "openrouter"
    openrouter_api_key: str = field(default="", repr=False)
    openrouter_provider: str = ""  # pin OpenRouter's upstream, e.g. amazon-bedrock/eu-west-1
    screen: str = "off"  # "off", "st7789" or "png:<file>"
    stt: str = "vosk"  # "groq" (cloud Whisper, like FreeFlow) or "vosk" (offline)
    stt_api_key: str = field(default="", repr=False)
    stt_url: str = ""
    stt_model: str = "whisper-large-v3-turbo"
    stt_language: str = "en"

    @classmethod
    def from_env(
        cls,
        dotenv: Path | None = Path(".env"),
        user_env: Path | None = Path.home() / ".pi-agent.env",
    ) -> "Config":
        # A hardware profile (profiles/<name>.env, picked by PI_AGENT_PROFILE in the
        # environment or .env) loads first, so its screen/audio settings win over .env.
        profile = os.environ.get("PI_AGENT_PROFILE") or _peek(dotenv, "PI_AGENT_PROFILE")
        if profile == "auto":
            profile = auto_profile()
            os.environ["PI_AGENT_PROFILE_CHOSEN"] = profile
        if profile:
            path = PROFILES_DIR / f"{profile}.env"
            if not path.is_file():
                raise SystemExit(f"Unknown PI_AGENT_PROFILE {profile!r}: no {path}")
            _load_dotenv(path)
        for path in (dotenv, user_env):
            if path is not None:
                _load_dotenv(path)
        e = os.environ.get
        or_key = e("OPENROUTER_API_KEY", "")
        provider = e("PI_AGENT_PROVIDER", "openrouter" if or_key else "anthropic")
        model = e("PI_AGENT_MODEL", cls.model)
        if provider == "openrouter":
            model = openrouter_model_id(model)
        return cls(
            provider=provider,
            openrouter_api_key=or_key,
            openrouter_provider=e("PI_AGENT_OPENROUTER_PROVIDER", ""),
            model=model,
            effort=e("PI_AGENT_EFFORT", cls.effort),
            hardware=e("PI_AGENT_HARDWARE", cls.hardware),
            audio_device=e("PI_AGENT_AUDIO_DEVICE", cls.audio_device),
            mic_device=e("PI_AGENT_MIC_DEVICE", ""),
            vosk_model=e("PI_AGENT_VOSK_MODEL", cls.vosk_model),
            piper_voice=e("PI_AGENT_PIPER_VOICE", cls.piper_voice),
            tts=e("PI_AGENT_TTS", "openrouter" if or_key else "local"),
            tts_model=e("PI_AGENT_TTS_MODEL", cls.tts_model),
            tts_voice=e("PI_AGENT_TTS_VOICE", cls.tts_voice),
            tts_format=e("PI_AGENT_TTS_FORMAT", cls.tts_format),
            brain=e("PI_AGENT_BRAIN", cls.brain),
            music=e("PI_AGENT_MUSIC", cls.music),
            ncspot_socket=e("PI_AGENT_NCSPOT_SOCKET", cls.ncspot_socket),
            idle_reset_s=int(e("PI_AGENT_IDLE_RESET_S", str(cls.idle_reset_s))),
            screen=e("PI_AGENT_SCREEN", cls.screen),
            stt=e("PI_AGENT_STT", "groq" if e("GROQ_API_KEY") else cls.stt),
            stt_api_key=e("PI_AGENT_STT_API_KEY", e("GROQ_API_KEY", "")),
            stt_url=e("PI_AGENT_STT_URL", ""),
            stt_model=e("PI_AGENT_STT_MODEL", cls.stt_model),
            stt_language=e("PI_AGENT_STT_LANGUAGE", cls.stt_language),
        )


def openrouter_model_id(model: str) -> str:
    """claude-haiku-5-5 -> anthropic/claude-haiku-5.5; ids with a slash pass through."""
    if "/" in model:
        return model
    return "anthropic/" + re.sub(r"-(\d+)-(\d+)$", r"-\1.\2", model)
