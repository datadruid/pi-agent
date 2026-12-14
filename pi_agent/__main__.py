"""Run the agent.

    python -m pi_agent --text     # type to chat (laptop or Pi, mock hardware ok)
    python -m pi_agent            # voice: hold the centre button to talk (Pi)
    add --screen to drive the SPI screen (or set PI_AGENT_SCREEN=st7789)
"""

from __future__ import annotations

import argparse
import logging
import os
import signal
import subprocess
import threading
import time
from typing import Any

import anthropic

from .agent import Agent
from .config import Config
from .hardware import Pattern, build_devices
from .tools import DeviceTools

log = logging.getLogger("pi_agent")

BATTERY_CHECK_S = 60
SHUTDOWN_PERCENT = 5


def ask_safely(agent: Agent, text: str, display: Any = None) -> tuple[str, bool]:
    """Returns (reply, ok). Network trouble becomes a spoken message, not a crash."""
    try:
        return agent.ask(text, on_tool=display.tool if display is not None else None), True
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
    except TimeoutError:
        return "That took too long. Try again.", False
    except (RuntimeError, OSError) as exc:  # PicoClaw brain: no answer or not runnable
        log.error("brain failed: %s", exc)
        return "I couldn't get an answer just now.", False


def run_text(agent: Agent, display: Any = None) -> None:
    if display is not None:
        def ask(text: str) -> None:
            def run() -> None:
                display.thinking(text)
                reply, ok = ask_safely(agent, text, display)
                display.answer(reply) if ok else display.error(reply)
                print(f"\n[touch] {text}\n{reply}\n> ", end="", flush=True)

            threading.Thread(target=run, daemon=True).start()

        attach_touch(display, agent, {"cancel": False}, ask=ask)
    if display is not None:
        try:
            from .hardware.buttons import Buttons

            attach_screen_keys(Buttons(only=("menu", "back", "forward", "centre")), display, agent, talk=False)
        except Exception as exc:  # keys not wired, or not on a Pi
            log.info("screen keys unavailable: %s", exc)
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
        if display is not None:
            display.thinking(text)
        reply, ok = ask_safely(agent, text, display)
        if display is not None:
            display.answer(reply) if ok else display.error(reply)
        print(reply)


def status_rows(cfg: Config, agent: Agent) -> list[tuple[str, str]]:
    """What the Status screen shows."""
    from .ui.display import wifi_name, wifi_up

    try:
        battery = agent.tools.devices.battery.status().describe()
    except OSError:
        battery = "no fuel gauge"
    from .hardware.battery import MockBattery

    if isinstance(agent.tools.devices.battery, MockBattery):
        battery += " (mock)"
    ssid = wifi_name() if wifi_up() else ""
    model = cfg.model.split("/")[-1].replace("claude-", "").replace("-", " ").title()
    if cfg.brain == "picoclaw":
        model = "PicoClaw"
    turns = sum(1 for m in getattr(agent, "messages", []) if m["role"] == "user" and isinstance(m["content"], str))
    return [
        ("Battery", battery),
        ("Wi-Fi", ssid or ("Connected" if wifi_up() else "Offline")),
        ("Model", model),
        ("Provider", "OpenRouter" if cfg.provider == "openrouter" else "Anthropic"),
        ("Conversation", f"{turns} question{'s' if turns != 1 else ''}"),
        ("Hardware", cfg.hardware),
    ]


def attach_screen_keys(buttons: Any, display: Any, agent: Agent, talk: bool) -> dict[str, bool]:
    """Menu / back / forward drive the screen. Without talk, centre selects too.

    Returns a shared flag dict the voice loop uses to cancel a turn from the menu key."""
    flags = {"cancel": False}
    haptics = agent.tools.devices.haptics

    def menu() -> None:
        if display.screen == "approval":
            display.resolve_approval(False)
            haptics.play(Pattern.BUZZ)
            return
        if display.screen in ("listening", "thinking"):
            flags["cancel"] = True
            display.home()
            haptics.play(Pattern.BUZZ)
            return
        display.toggle_menu()

    buttons.on("menu", menu)
    buttons.on("back", lambda: display.step(-1))
    buttons.on("forward", lambda: display.step(+1))
    if not talk:
        buttons.on("centre", lambda: select(display, agent))
    return flags


def music_tap(agent: Agent, display: Any, kind: str) -> None:
    """Transport buttons on the touchscreen; runs off the touch thread."""
    music = agent.tools.devices.music
    if music is None:
        return

    def run() -> None:
        try:
            if kind == "toggle":
                music.toggle()
            else:
                music.do(kind)
            now = music.now()
            display.music(now.title, now.artist, now.playing)
        except Exception:
            log.exception("music %s failed", kind)

    threading.Thread(target=run, daemon=True).start()


class BluetoothScreen:
    """Controls > Bluetooth: keeps searching while open; a tap pairs, connects or disconnects."""

    def __init__(self, display: Any) -> None:
        from .hardware.bluetooth import Bluetooth

        self.display = display
        self.bt = Bluetooth()
        self._scanning = threading.Lock()
        self._busy = threading.Lock()

    def _rows(self) -> list[tuple[str, str, str]]:
        return [(d.name, d.mac, d.state) for d in self.bt.devices()]

    def open(self) -> None:
        if not self.bt.available():
            self.display.show_bluetooth([], "Bluetooth isn't installed on this device")
            return
        self.display.show_bluetooth(None, "Searching…")
        threading.Thread(target=self._scan_loop, daemon=True).start()

    def _scan_loop(self) -> None:
        if not self._scanning.acquire(blocking=False):
            return
        try:
            if not self.bt.power_on():
                self.display.show_bluetooth([], "Bluetooth is off or blocked")
                return
            self.display.show_bluetooth(self._rows(), None)
            for _ in range(15):  # about two minutes, then stop to save power
                if self.display.screen != "bluetooth":
                    return
                self.bt.scan(8)
                if self.display.screen != "bluetooth":
                    return
                note = None if self._busy.locked() else "Tap a device to connect"
                self.display.show_bluetooth(self._rows(), note)
        except Exception:
            log.exception("bluetooth scan failed")
            self.display.show_bluetooth(None, "Bluetooth isn't responding")
        finally:
            self._scanning.release()

    def tap(self, mac: str, state: str, name: str) -> None:
        if not self._busy.acquire(blocking=False):
            return

        def run() -> None:
            try:
                if state == "connected":
                    self.display.show_bluetooth(None, f"Disconnecting {name}…")
                    note = self.bt.disconnect(mac)
                else:
                    self.display.show_bluetooth(None, f"{'Pairing with' if state == 'new' else 'Connecting to'} {name}…")
                    note = self.bt.connect(mac)
                if self.display.screen == "bluetooth":
                    self.display.show_bluetooth(self._rows(), note)
            except Exception:
                log.exception("bluetooth %s failed", mac)
                self.display.show_bluetooth(None, "That didn't work. Try again.")
            finally:
                self._busy.release()

        threading.Thread(target=run, daemon=True).start()


def show_library(agent: Agent, display: Any) -> None:
    """Controls > Playlists: list the person's Spotify playlists to tap."""
    music = agent.tools.devices.music
    if music is None:
        return
    display.show_library(None)

    def run() -> None:
        try:
            items = [(p.name, p.uri) for p in music.web.my_playlists()]
        except Exception:
            log.exception("loading playlists failed")
            items = []
        if display.screen == "library":
            display.show_library(items)

    threading.Thread(target=run, daemon=True).start()


def play_from_library(agent: Agent, display: Any, uri: str, name: str) -> None:
    music = agent.tools.devices.music

    def run() -> None:
        try:
            music.play_uri(uri, name)
        except Exception:
            log.exception("playing %s failed", name)
            display.error("Couldn't start that playlist.")
            return
        time.sleep(1.5)
        now = music.now()
        display.music(now.title, now.artist, now.playing)

    display.home()
    threading.Thread(target=run, daemon=True).start()


def attach_touch(display: Any, agent: Agent, flags: dict[str, bool], talk_pressed=None, talk_released=None,
                 ask=None) -> Any:
    """Touchscreen (PI_AGENT_TOUCH=gt911, portrait layout): hold to talk, tap, swipe."""
    if getattr(display, "layout", "") != "portrait":
        return None
    from .hardware.touch import build_touch

    haptics = agent.tools.devices.haptics
    talking = {"now": False}
    bt_screen = BluetoothScreen(display)

    def hold_start(x: int, y: int) -> None:
        if not display.on:
            display.wake()  # and carry on: hold from sleep = wake and talk
        if display.screen in ("menu", "status", "approval") or talk_pressed is None:
            return
        talking["now"] = True
        talk_pressed()

    def hold_end() -> None:
        if talking["now"]:
            talking["now"] = False
            threading.Thread(target=talk_released, daemon=True).start()

    def tap(x: int, y: int) -> None:
        if not display.on:
            display.wake()
            return
        action = display.hit(x, y)
        if not action:
            return
        name = action[0]
        haptics.play(Pattern.TICK)
        if name == "ask" and ask is not None:
            ask(action[1])
        elif name == "cancel":
            flags["cancel"] = True
            display.home()
        elif name == "approve":
            display.resolve_approval(action[1])
        elif name == "reset":
            agent.reset()
            haptics.play(Pattern.CONFIRM)
            display.home()
        elif name == "status":
            display.show_status()
        elif name == "sleep":
            display.home()
            display.sleep()
        elif name == "close":
            display.toggle_menu() if display.screen == "status" else display.home()
        elif name == "brightness":
            display.set_level(brightness=action[1])
        elif name == "music":
            music_tap(agent, display, action[1])
        elif name == "library":
            show_library(agent, display)
        elif name == "bluetooth":
            bt_screen.open()
        elif name == "bt":
            bt_screen.tap(*action[1:])
        elif name == "play_uri":
            play_from_library(agent, display, action[1], action[2])
        elif name == "volume":
            percent = round(action[1] * 100)
            agent.tools.run("set_volume", {"percent": percent})
            display.set_level(volume=percent)

    def swipe(direction: str, x: int, y: int) -> None:
        if not display.on:
            display.wake()
            return
        screen = display.screen
        if screen in ("menu", "status", "library", "bluetooth"):
            if direction == "up":
                display.home()
            return
        if direction == "down" and (y < 60 or screen == "home"):
            display.toggle_menu()
        elif screen == "answer" and direction in ("up", "down"):
            display.step(+1 if direction == "up" else -1)

    def point(p) -> None:
        display.touch_marks.point(p)
        if p is not None:
            display.activity()

    touch = build_touch(320, 480, point=point, slow=lambda: not display.on,
                        tap=tap, hold_start=hold_start, hold_end=hold_end, swipe=swipe)
    if touch is not None:
        log.info("touchscreen ready: hold to talk, swipe down for controls")
    return touch


def select(display: Any, agent: Agent) -> None:
    """Centre key on the menu or status screen."""
    haptics = agent.tools.devices.haptics
    if not display.on:
        display.wake()
        return
    if display.screen == "approval":
        display.resolve_approval(True)
        haptics.play(Pattern.CONFIRM)
        return
    if display.screen == "status":
        display.toggle_menu()
        return
    if display.screen != "menu":
        return
    choice = display.state.menu_sel
    haptics.play(Pattern.TICK)
    if choice == 0:  # Ask Claude
        display.home()
    elif choice == 1:  # New conversation
        agent.reset()
        haptics.play(Pattern.CONFIRM)
        display.home()
    elif choice == 2:  # Status
        display.show_status()
    elif choice == 3:  # Screen off
        display.home()
        display.sleep()


def watch_battery(cfg: Config, agent: Agent, stop: threading.Event, display: Any = None) -> None:
    devices = agent.tools.devices
    warned = False
    while True:
        if display is not None:
            from .ui.display import wifi_up

            display.wifi(wifi_up())
            try:
                display.battery(round(devices.battery.status().percent))
            except OSError:
                pass
        if stop.wait(BATTERY_CHECK_S):
            return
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


def build_stt(cfg: Config) -> Any:
    """Cloud Whisper (FreeFlow-style, Groq by default) with Vosk as the offline fallback."""
    from .hardware.audio import GROQ_STT_URL, CloudSpeechToText, LazySpeechToText, SpeechToText

    if cfg.stt == "vosk":
        if not cfg.vosk_model:
            raise SystemExit("Set PI_AGENT_VOSK_MODEL, or GROQ_API_KEY for cloud speech-to-text.")
        return SpeechToText(cfg.vosk_model)
    # as the fallback, Vosk loads only if the cloud fails (saves memory for other apps)
    vosk = LazySpeechToText(cfg.vosk_model) if cfg.vosk_model else None
    if cfg.stt not in ("groq", "cloud"):
        raise SystemExit(f"Unknown PI_AGENT_STT {cfg.stt!r}: use groq or vosk")
    if not cfg.stt_api_key and not cfg.stt_url:
        raise SystemExit("PI_AGENT_STT=groq needs GROQ_API_KEY (free at console.groq.com).")
    log.info("speech-to-text: %s via %s%s", cfg.stt_model, cfg.stt_url or "Groq",
             ", Vosk fallback" if vosk else "")
    return CloudSpeechToText(
        cfg.stt_api_key, url=cfg.stt_url or GROQ_STT_URL, model=cfg.stt_model,
        language=cfg.stt_language, fallback=vosk,
    )


def mic_missing_message(mic_device: str) -> str:
    """What the screen says when recording found no microphone, named after the mic in use."""
    if "CARD=Zero" in mic_device:
        return "No microphone found. Check the Codec Zero's wires, then restart."
    if "CARD=Device" in mic_device:
        return "No microphone found. Plug in the USB mic and try again."
    return "No microphone found. Check the mic is connected and try again."


def run_voice(cfg: Config, agent: Agent, display: Any = None) -> None:
    from .hardware.buttons import Buttons

    stt = build_stt(cfg)
    devices = agent.tools.devices
    buttons = Buttons()
    busy = threading.Lock()
    flags = {"cancel": False}
    selecting = {"now": False}  # centre pressed on a menu: its release isn't a turn

    def pressed() -> None:
        if display is not None and not display.on:
            display.wake()  # the talk key wakes the screen and starts listening in one press
        if display is not None and display.screen in ("menu", "status", "approval"):
            selecting["now"] = True
            select(display, agent)
            return
        if busy.locked():
            return
        flags["cancel"] = False
        if devices.music is not None:
            devices.music.hold()  # quiet for the mic, back after the reply
        log.info("talk key down: recording")
        devices.haptics.play(Pattern.TICK)
        if display is not None:
            display.listening()
        devices.audio.start_recording()

    def released() -> None:
        if selecting["now"]:
            selecting["now"] = False
            return
        if not busy.acquire(blocking=False):
            return
        try:
            pcm = devices.audio.stop_recording()
            log.info("talk key up: %.1f s of audio", len(pcm) / 32000)
            if flags["cancel"]:
                return
            text = stt.transcribe(pcm)
            log.info("heard: %r", text)
            if not text:
                devices.haptics.play(Pattern.BUZZ)
                if display is not None:
                    if devices.audio.mic_missing:
                        display.error(mic_missing_message(cfg.mic_device))
                    else:
                        display.home()
                return
            answer_turn(text)
        finally:
            if devices.music is not None:
                devices.music.release()
            busy.release()

    def answer_turn(text: str) -> None:
        if display is not None:
            display.thinking(text)
        reply, ok = ask_safely(agent, text, display)
        if flags["cancel"]:
            return
        devices.haptics.play(Pattern.DOUBLE if ok else Pattern.BUZZ)
        log.info("reply: %r", reply)
        if display is not None:
            display.answer(reply, speaking=True) if ok else display.error(reply)
        devices.audio.speak(reply)
        if display is not None and ok:
            display.done_speaking()

    def ask_typed(text: str) -> None:
        """A suggestion tapped on the touchscreen: a turn without the mic."""
        def run() -> None:
            if not busy.acquire(blocking=False):
                return
            try:
                flags["cancel"] = False
                if devices.music is not None:
                    devices.music.hold()
                answer_turn(text)
            finally:
                if devices.music is not None:
                    devices.music.release()
                busy.release()

        threading.Thread(target=run, daemon=True).start()

    buttons.on_talk(pressed, released)
    if display is not None:
        display.level_source = lambda: devices.audio.level
        flags = attach_screen_keys(buttons, display, agent, talk=True)
        attach_touch(display, agent, flags, talk_pressed=pressed, talk_released=released, ask=ask_typed)
    else:
        buttons.on("menu", lambda: (agent.reset(), devices.haptics.play(Pattern.CONFIRM)))
    log.info("ready: hold the centre button to talk")
    signal.pause()


def main() -> None:
    parser = argparse.ArgumentParser(prog="pi-agent")
    parser.add_argument("--text", action="store_true", help="chat by typing instead of voice")
    parser.add_argument("--screen", action="store_true", help="drive the SPI screen (PI_AGENT_SCREEN=st7789)")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(asctime)s %(name)s %(message)s")

    cfg = Config.from_env()
    chosen = os.environ.get("PI_AGENT_PROFILE_CHOSEN")
    log.warning("hardware profile: %s", f"{chosen} (auto)" if chosen else os.environ.get("PI_AGENT_PROFILE") or "none")
    devices = build_devices(cfg.hardware, cfg.audio_device, cfg.piper_voice, cfg.mic_device)
    if cfg.brain == "picoclaw":
        from .picoclaw import PicoClawBrain

        agent = PicoClawBrain(DeviceTools(devices))
        if not agent.available():
            raise SystemExit(f"PI_AGENT_BRAIN=picoclaw but {agent.binary} isn't there")
        agent.prepare_workspace()
        log.info("brain: PicoClaw (%s), session %s", agent.binary, agent.session)
    else:
        agent = Agent(
            DeviceTools(devices), model=cfg.model, effort=cfg.effort, idle_reset_s=cfg.idle_reset_s,
            provider=cfg.provider, api_key=cfg.openrouter_api_key,
            openrouter_provider=cfg.openrouter_provider,
        )
        log.info("provider %s, model %s", cfg.provider, cfg.model)
    if cfg.music == "ncspot":
        from .hardware.music import Music, Ncspot

        devices.music = Music(Ncspot(cfg.ncspot_socket or None))
        log.info("music: ncspot at %s%s", devices.music.player.path,
                 "" if devices.music.available() else " (not running yet)")
    if cfg.tts == "openrouter" and cfg.openrouter_api_key:
        from .hardware.audio import CloudTextToSpeech

        devices.audio.cloud_tts = CloudTextToSpeech(
            cfg.openrouter_api_key, cfg.tts_model, voice=cfg.tts_voice, response_format=cfg.tts_format)
        log.info("voice: %s (%s) via OpenRouter, espeak fallback", cfg.tts_model, cfg.tts_voice)

    from .ui.display import build_display

    kind = cfg.screen if args.screen and cfg.screen.startswith("st77") else ("st7789" if args.screen else cfg.screen)
    display = build_display(kind, lambda: status_rows(cfg, agent))

    if devices.music is not None and display is not None:
        from .hardware.music import watch

        watch(devices.music, display.music)

    stop = threading.Event()
    threading.Thread(target=watch_battery, args=(cfg, agent, stop, display), daemon=True).start()
    try:
        if args.text:
            run_text(agent, display)
        else:
            run_voice(cfg, agent, display)
    finally:
        stop.set()
        if display is not None:
            display.close()
            if hasattr(display.panel, "sleep"):
                display.panel.sleep()


if __name__ == "__main__":
    main()
