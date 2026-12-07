"""Record from the I2S mic and speak through the I2S amp, using ALSA tools.

Speech-to-text uses Vosk (offline, small enough for the Zero 2 W). Text-to-speech
uses Piper if a voice is configured, otherwise espeak-ng.
"""

from __future__ import annotations

import json
import logging
import shutil
import subprocess

log = logging.getLogger(__name__)

RATE = 16000


class Audio:
    def __init__(self, device: str = "default", piper_voice: str = "", mock: bool = False) -> None:
        self.device = device
        self.piper_voice = piper_voice
        self.mock = mock
        self._rec: subprocess.Popen | None = None

    # -- recording (push-to-talk) -------------------------------------------
    def start_recording(self) -> None:
        if self.mock:
            return
        self._rec = subprocess.Popen(
            ["arecord", "-q", "-D", self.device, "-f", "S16_LE", "-r", str(RATE), "-c", "1", "-t", "raw"],
            stdout=subprocess.PIPE,
        )

    def stop_recording(self) -> bytes:
        if self.mock or self._rec is None:
            return b""
        self._rec.terminate()
        pcm, _ = self._rec.communicate()
        self._rec = None
        return pcm

    # -- playback ------------------------------------------------------------
    def speak(self, text: str) -> None:
        if self.mock or not text.strip():
            return
        if self.piper_voice and shutil.which("piper"):
            piper = subprocess.Popen(
                ["piper", "--model", self.piper_voice, "--output-raw"],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            )
            aplay = subprocess.Popen(
                ["aplay", "-q", "-D", self.device, "-f", "S16_LE", "-r", "22050", "-c", "1", "-t", "raw"],
                stdin=piper.stdout,
            )
            piper.stdin.write(text.encode())
            piper.stdin.close()
            aplay.wait()
        elif shutil.which("espeak-ng"):
            subprocess.run(["espeak-ng", "-d", self.device, text], check=False)
        else:
            log.warning("no TTS engine installed (piper or espeak-ng)")


class SpeechToText:
    def __init__(self, model_path: str) -> None:
        from vosk import KaldiRecognizer, Model

        self._model = Model(model_path)
        self._recognizer_cls = KaldiRecognizer

    def transcribe(self, pcm: bytes) -> str:
        rec = self._recognizer_cls(self._model, RATE)
        rec.AcceptWaveform(pcm)
        return json.loads(rec.FinalResult()).get("text", "").strip()
