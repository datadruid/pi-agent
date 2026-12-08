"""Run the agent.

    python -m pi_agent --text     # type to chat (laptop or Pi, mock hardware ok)
    python -m pi_agent            # voice: hold the centre button to talk (Pi)
"""

from __future__ import annotations

import argparse
import logging
import signal
import subprocess
import threading

import anthropic

from .agent import Agent
from .config import Config
from .hardware import Pattern, build_devices
from .tools import DeviceTools

log = logging.getLogger("pi_agent")

BATTERY_CHECK_S = 60
SHUTDOWN_PERCENT = 5


def ask_safely(agent: Agent, text: str) -> tuple[str, bool]:
    """Returns (reply, ok). Network trouble becomes a spoken message, not a crash."""
    try:
        return agent.ask(text), True
    except anthropic.APIConnectionError:
        return "I can't reach the internet right now.", False
    except anthropic.AuthenticationError:
        return "My API credentials aren't set up.", False
    except TypeError as exc:
        # The SDK raises TypeError (not AuthenticationError) when no credentials exist at all.
        if "authentication method" not in str(exc):
            raise
        return "My API credentials aren't set up.", False
    except anthropic.RateLimitError:
        return "I'm being rate limited. Try again in a minute.", False
    except anthropic.APIStatusError as exc:
        log.error("API error %s: %s", exc.status_code, exc.message)
        return "Something went wrong talking to the server.", False


def run_text(agent: Agent) -> None:
    print("Type a message (Ctrl-D to quit, /reset for a new conversation).")
    while True:
        try:
            text = input("> ").strip()
        except EOFError:
            print()
            return
        if not text:
            continue
        if text == "/reset":
            agent.reset()
            print("(new conversation)")
            continue
        reply, _ = ask_safely(agent, text)
        print(reply)


def watch_battery(cfg: Config, agent: Agent, stop: threading.Event) -> None:
    devices = agent.tools.devices
    warned = False
    while not stop.wait(BATTERY_CHECK_S):
        try:
            status = devices.battery.status()
        except OSError as exc:
            log.warning("fuel gauge read failed: %s", exc)
            continue
        if status.low and not warned:
            devices.haptics.play(Pattern.LOW_BATTERY)
            warned = True
        if status.percent < SHUTDOWN_PERCENT and cfg.hardware == "pi":
            devices.audio.speak("Battery is empty. Shutting down.")
            subprocess.run(["sudo", "shutdown", "-h", "now"], check=False)
            return


def run_voice(cfg: Config, agent: Agent) -> None:
    from .hardware.audio import SpeechToText
    from .hardware.buttons import Buttons

    if not cfg.vosk_model:
        raise SystemExit("Set PI_AGENT_VOSK_MODEL to an unpacked Vosk model for voice mode.")
    stt = SpeechToText(cfg.vosk_model)
    devices = agent.tools.devices
    buttons = Buttons()
    busy = threading.Lock()

    def pressed() -> None:
        if busy.locked():
            return
        devices.haptics.play(Pattern.TICK)
        devices.audio.start_recording()

    def released() -> None:
        if not busy.acquire(blocking=False):
            return
        try:
            pcm = devices.audio.stop_recording()
            text = stt.transcribe(pcm)
            log.info("heard: %r", text)
            if not text:
                devices.haptics.play(Pattern.BUZZ)
                return
            reply, ok = ask_safely(agent, text)
            devices.haptics.play(Pattern.DOUBLE if ok else Pattern.BUZZ)
            log.info("reply: %r", reply)
            devices.audio.speak(reply)
        finally:
            busy.release()

    buttons.on_talk(pressed, released)
    buttons.on("menu", lambda: (agent.reset(), devices.haptics.play(Pattern.CONFIRM)))
    log.info("ready: hold the centre button to talk")
    signal.pause()


def main() -> None:
    parser = argparse.ArgumentParser(prog="pi-agent")
    parser.add_argument("--text", action="store_true", help="chat by typing instead of voice")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(asctime)s %(name)s %(message)s")

    cfg = Config.from_env()
    devices = build_devices(cfg.hardware, cfg.audio_device, cfg.piper_voice)
    agent = Agent(
        DeviceTools(devices), model=cfg.model, effort=cfg.effort, idle_reset_s=cfg.idle_reset_s,
        provider=cfg.provider, api_key=cfg.openrouter_api_key,
    )
    log.info("provider %s, model %s", cfg.provider, cfg.model)

    stop = threading.Event()
    threading.Thread(target=watch_battery, args=(cfg, agent, stop), daemon=True).start()
    try:
        if args.text:
            run_text(agent)
        else:
            run_voice(cfg, agent)
    finally:
        stop.set()


if __name__ == "__main__":
    main()
