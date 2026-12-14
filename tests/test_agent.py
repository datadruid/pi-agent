from types import SimpleNamespace as NS

from pi_agent.agent import Agent
from pi_agent.hardware import Pattern, build_devices
from pi_agent.hardware.battery import _swap16
from pi_agent.tools import DeviceTools


class FakeMessages:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return self.responses.pop(0)


def fake_client(*responses):
    return NS(beta=NS(messages=FakeMessages(responses)))


def text(t):
    return NS(type="text", text=t)


def tool_use(id_, name, input_):
    return NS(type="tool_use", id=id_, name=name, input=input_)


def make_agent(client):
    devices = build_devices("mock")
    return Agent(DeviceTools(devices), client=client), devices


def test_plain_reply():
    client = fake_client(NS(stop_reason="end_turn", content=[text("Hello there.")]))
    agent, _ = make_agent(client)
    assert agent.ask("hi") == "Hello there."
    call = client.beta.messages.calls[0]
    assert call["model"] == "claude-haiku-5-5"
    assert call["thinking"] == {"type": "adaptive"}
    assert call["fallbacks"] == "default"


def test_tool_round_trip_runs_on_device():
    client = fake_client(
        NS(stop_reason="tool_use", content=[
            tool_use("t1", "get_battery", {}),
            tool_use("t2", "vibrate", {"pattern": "confirm"}),
        ]),
        NS(stop_reason="end_turn", content=[text("You're at 76 percent.")]),
    )
    agent, devices = make_agent(client)
    assert agent.ask("battery?") == "You're at 76 percent."
    assert devices.haptics.played == [Pattern.CONFIRM]
    # Both results go back together in one user message.
    results = agent.messages[2]["content"]
    assert [r["tool_use_id"] for r in results] == ["t1", "t2"]
    assert results[0]["content"].startswith("76%")
    assert not any(r["is_error"] for r in results)


def test_unknown_tool_is_reported_as_error():
    client = fake_client(
        NS(stop_reason="tool_use", content=[tool_use("t1", "launch_rocket", {})]),
        NS(stop_reason="end_turn", content=[text("I can't do that.")]),
    )
    agent, _ = make_agent(client)
    agent.ask("launch")
    assert agent.messages[2]["content"][0]["is_error"] is True


def test_refusal():
    client = fake_client(NS(stop_reason="refusal", content=[]))
    agent, _ = make_agent(client)
    assert "can't help" in agent.ask("x")


def test_idle_reset(monkeypatch):
    client = fake_client(
        NS(stop_reason="end_turn", content=[text("one")]),
        NS(stop_reason="end_turn", content=[text("two")]),
    )
    agent, _ = make_agent(client)
    agent.idle_reset_s = 0
    agent.ask("a")
    import time
    monkeypatch.setattr(time, "monotonic", lambda: 1e12)
    agent.ask("b")
    assert len(client.beta.messages.calls[1]["messages"]) <= 2


def test_max17048_byte_order():
    assert _swap16(0x3412) == 0x1234


def test_openrouter_uses_plain_messages_api():
    client = NS(messages=FakeMessages([NS(stop_reason="end_turn", content=[text("Hi.")])]))
    devices = build_devices("mock")
    agent = Agent(DeviceTools(devices), client=client, provider="openrouter",
                  model="anthropic/claude-haiku-5.5")
    assert agent.ask("hi") == "Hi."
    call = client.messages.calls[0]
    assert call["model"] == "anthropic/claude-haiku-5.5"
    assert "betas" not in call and "fallbacks" not in call


def test_openrouter_config(monkeypatch, tmp_path):
    from pi_agent.config import Config, openrouter_model_id
    assert openrouter_model_id("claude-haiku-5-5") == "anthropic/claude-haiku-5.5"
    assert openrouter_model_id("claude-haiku-5") == "anthropic/claude-haiku-5"
    assert openrouter_model_id("openai/gpt-x") == "openai/gpt-x"
    for k in ("OPENROUTER_API_KEY", "PI_AGENT_PROVIDER", "PI_AGENT_MODEL"):
        monkeypatch.delenv(k, raising=False)
    env = tmp_path / "user.env"
    env.write_text("OPENROUTER_API_KEY=sk-or-test\n")
    cfg = Config.from_env(dotenv=None, user_env=env)
    assert cfg.provider == "openrouter"
    assert cfg.model == "anthropic/claude-haiku-5.5"
    assert "sk-or-test" not in repr(cfg)


def test_on_tool_callback_sees_each_tool_before_it_runs():
    client = fake_client(
        NS(stop_reason="tool_use", content=[tool_use("t1", "get_time", {})]),
        NS(stop_reason="end_turn", content=[text("It's noon.")]),
    )
    agent, _ = make_agent(client)
    seen = []
    assert agent.ask("time?", on_tool=lambda name, args: seen.append(name)) == "It's noon."
    assert seen == ["get_time"]


def test_menu_select_on_screen():
    from pi_agent.__main__ import select
    from pi_agent.ui.display import Display

    client = fake_client(NS(stop_reason="end_turn", content=[text("hi")]))
    agent, devices = make_agent(client)
    agent.ask("hello")
    d = Display(None)
    try:
        d.toggle_menu()
        d.step(+1)  # New conversation
        select(d, agent)
        assert agent.messages == [] and d.screen == "home"
        d.toggle_menu()
        d.step(+1)
        select(d, agent)  # Status
        assert d.screen == "status"
        select(d, agent)
        assert d.screen == "menu"
    finally:
        d.close()


def test_cloud_stt_posts_wav_and_falls_back():
    from pi_agent.hardware.audio import RATE, CloudSpeechToText

    seen = {}

    def post(body, content_type):
        seen["body"], seen["type"] = body, content_type
        return {"text": " set a timer "}

    stt = CloudSpeechToText("k123")
    stt._post = post
    pcm = b"\x00\x00" * RATE  # one second of silence
    assert stt.transcribe(pcm) == "set a timer"
    assert seen["type"].startswith("multipart/form-data; boundary=")
    assert b"whisper-large-v3-turbo" in seen["body"] and b"RIFF" in seen["body"]
    assert b'name="language"' in seen["body"]
    seen.clear()
    assert stt.transcribe(b"\x00\x00" * 100) == "" and not seen  # a tap, no request

    class Vosk:
        def transcribe(self, pcm):
            return "offline"

    def down(body, content_type):
        raise OSError("no network")

    stt = CloudSpeechToText("k", fallback=Vosk())
    stt._post = down
    assert stt.transcribe(pcm) == "offline"


def test_openrouter_provider_pinned_without_fallbacks():
    msgs = FakeMessages([NS(stop_reason="end_turn", content=[text("ok")])])
    agent = Agent(DeviceTools(build_devices("mock")), client=NS(messages=msgs), provider="openrouter",
                  openrouter_provider="amazon-bedrock/eu-west-1")
    agent.ask("hi")
    assert msgs.calls[0]["extra_body"] == {
        "provider": {"order": ["amazon-bedrock/eu-west-1"], "allow_fallbacks": False}
    }


def test_vosk_fallback_loads_only_when_needed_and_unloads():
    import time

    from pi_agent.hardware.audio import LazySpeechToText

    loads = []

    class FakeVosk:
        def __init__(self, path):
            loads.append(path)

        def transcribe(self, pcm):
            return "hello"

    lazy = LazySpeechToText("/models/vosk", idle_s=0.05, loader=FakeVosk)
    assert not lazy.loaded and loads == []
    assert lazy.transcribe(b"\0" * 10) == "hello"
    assert lazy.loaded and loads == ["/models/vosk"]
    time.sleep(0.2)
    assert not lazy.loaded


def test_hardware_profile_wins_over_dotenv(tmp_path, monkeypatch):
    import os

    from pi_agent import config

    for k in ("PI_AGENT_PROFILE", "PI_AGENT_SCREEN", "PI_AGENT_TOUCH", "PI_AGENT_AUDIO_DEVICE",
              "PI_AGENT_SCREEN_PINS"):
        monkeypatch.delenv(k, raising=False)
    env = tmp_path / ".env"
    env.write_text("PI_AGENT_SCREEN=st7789\nPI_AGENT_PROFILE=touch\n")
    cfg = config.Config.from_env(dotenv=env, user_env=None)
    assert cfg.screen == "st7796" and os.environ["PI_AGENT_TOUCH"] == "gt911"
    for k in ("PI_AGENT_PROFILE", "PI_AGENT_SCREEN", "PI_AGENT_TOUCH", "PI_AGENT_AUDIO_DEVICE",
              "PI_AGENT_SCREEN_PINS"):
        monkeypatch.delenv(k, raising=False)


def test_cloud_tts_request_and_fallback(tmp_path, monkeypatch):
    import json as _json

    from pi_agent.hardware import audio

    sent = {}

    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b"\0\0" * 2400

    def fake_urlopen(req, timeout):
        sent["url"], sent["body"] = req.full_url, _json.loads(req.data)
        sent["auth"] = req.headers["Authorization"]
        return Resp()

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    tts = audio.CloudTextToSpeech("k", "qwen/qwen-audio-3.1-tts-flash", voice="Luca_v3.1", response_format="pcm")
    wav = tmp_path / "o.wav"
    assert tts.synthesize("today it will be sunny and warm", str(wav))
    assert sent["url"] == audio.OPENROUTER_TTS_URL and sent["auth"] == "Bearer k"
    assert sent["body"] == {"model": "qwen/qwen-audio-3.1-tts-flash", "input": "today it will be sunny and warm",
                            "response_format": "pcm", "voice": "Luca_v3.1"}
    assert wav.read_bytes()[:4] == b"RIFF"

    # a failing cloud voice falls back to the local one
    a = audio.Audio(mock=False)

    class Broken:
        def synthesize(self, text, wav):
            raise RuntimeError("offline")

    a.cloud_tts = Broken()
    calls = []
    monkeypatch.setattr(audio.shutil, "which", lambda name: "/usr/bin/espeak-ng" if name == "espeak-ng" else None)
    monkeypatch.setattr(audio.subprocess, "run", lambda cmd, **kw: calls.append(cmd))
    assert a._synthesize("hi", str(wav)) and calls[0][0] == "espeak-ng"


def test_auto_profile_picks_zero_on_a_zero(tmp_path, monkeypatch):
    import os

    import pi_agent.config as c

    monkeypatch.setattr(os, "environ", os.environ.copy())  # the loader writes to os.environ
    for k in ("PI_AGENT_PROFILE", "PI_AGENT_AUDIO_DEVICE", "PI_AGENT_SCREEN_FPS", "PI_AGENT_VOSK_MODEL",
              "PI_AGENT_BUTTONS", "PI_AGENT_SCREEN", "PI_AGENT_SCREEN_PINS", "PI_AGENT_TOUCH",
              "PI_AGENT_MIC_DEVICE", "PI_AGENT_PROFILE_CHOSEN"):
        monkeypatch.delenv(k, raising=False)
    env = tmp_path / ".env"
    env.write_text("PI_AGENT_PROFILE=auto\nPI_AGENT_AUDIO_DEVICE=plughw:CARD=Headphones,DEV=0\n")
    monkeypatch.setattr(c, "board_model", lambda: "Raspberry Pi Zero 2 W Rev 1.0")
    cfg = c.Config.from_env(dotenv=env, user_env=None)
    assert cfg.audio_device == "pipewire" and cfg.vosk_model == ""
    assert os.environ["PI_AGENT_PROFILE_CHOSEN"] == "zero" and os.environ["PI_AGENT_BUTTONS"] == "off"
    # The Zero's screen is on the 13-pin cable (DC 25, RST 24, backlight 12), not the header pins
    assert "PI_AGENT_SCREEN_PINS" not in os.environ
    monkeypatch.setattr(c, "board_model", lambda: "Raspberry Pi 4 Model B Rev 1.4")
    assert c.auto_profile() == "touch"


def test_mic_missing_message_names_the_mic():
    from pi_agent.__main__ import mic_missing_message

    assert "Codec Zero" in mic_missing_message("plughw:CARD=Zero,DEV=0")
    assert "USB mic" in mic_missing_message("plughw:CARD=Device,DEV=0")
    assert "USB" not in mic_missing_message("pipewire")


def test_zero_profile_uses_codec_zero_mic():
    from pathlib import Path

    env = (Path(__file__).resolve().parent.parent / "profiles" / "zero.env").read_text()
    assert "PI_AGENT_MIC_DEVICE=plughw:CARD=Zero,DEV=0" in env
