"""Record from the I2S mic and speak through the I2S amp, using ALSA tools.

Speech-to-text uses Whisper in the cloud the way FreeFlow does (Groq's
OpenAI-compatible transcription endpoint by default, any compatible server works),
or Vosk offline (small enough for the Zero 2 W), which is also the fallback. Text-to-speech
uses Piper if a voice is configured, otherwise espeak-ng.
"""

from __future__ import annotations

import array
import json
import logging
import math
import shutil
import subprocess
import threading

log = logging.getLogger(__name__)

RATE = 16000


class Audio:
    def __init__(
        self, device: str = "default", piper_voice: str = "", mock: bool = False, mic_device: str = ""
    ) -> None:
        self.device = device
        self.mic_missing = False  # the last recording found no microphone
        self.mic_device = mic_device or device  # e.g. a USB mic while the speaker is the I2S amp
        self.piper_voice = piper_voice
        self.mock = mock
        self._rec: subprocess.Popen | None = None
        self.cloud_tts: "CloudTextToSpeech | None" = None  # set by the app; espeak/piper if it fails
        self._pcm = bytearray()
        self._reader: threading.Thread | None = None
        self.level = 0.0  # mic loudness 0..1 while recording, for the screen

    # -- recording (push-to-talk) -------------------------------------------
    def start_recording(self) -> None:
        if self.mock:
            return
        self.mic_missing = False
        self._rec = subprocess.Popen(
            ["arecord", "-q", "-D", self.mic_device, "-f", "S16_LE", "-r", str(RATE), "-c", "1", "-t", "raw"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        self._pcm = bytearray()
        self._reader = threading.Thread(target=self._read, args=(self._rec,), daemon=True)
        self._reader.start()

    def _read(self, rec: subprocess.Popen) -> None:
        """Collect the audio and keep a loudness reading for the screen's entity."""
        while True:
            chunk = rec.stdout.read(1600)  # 50 ms at 16 kHz mono 16-bit
            if not chunk:
                break
            self._pcm += chunk
            self.level = mic_level(chunk)
        self.level = 0.0

    def stop_recording(self) -> bytes:
        if self.mock or self._rec is None:
            return b""
        rec = self._rec
        failed_early = rec.poll() is not None and rec.returncode not in (0, None)
        rec.terminate()
        rec.wait()
        if failed_early or (not self._pcm and rec.returncode not in (0, -15)):
            err = (rec.stderr.read() if rec.stderr else b"").decode(errors="replace").strip()
            log.warning("microphone %s failed: %s", self.mic_device, err[-200:])
            self.mic_missing = True
        if self._reader is not None:
            self._reader.join(timeout=2)
        self._rec = self._reader = None
        return bytes(self._pcm)

    # -- playback ------------------------------------------------------------
    def speak(self, text: str) -> None:
        """Say text through Bluetooth earbuds if they're connected, else the ALSA device."""
        if self.mock or not text.strip():
            return
        import os
        import tempfile

        fd, wav = tempfile.mkstemp(suffix=".wav")
        os.close(fd)
        try:
            if not self._synthesize(text, wav):
                return
            if self.device == "pipewire" and shutil.which("pw-play"):
                subprocess.run(["pw-play", wav], check=False)  # PipeWire's default output: Bluetooth or USB
            elif bluetooth_sink_active():
                log.info("speaking through Bluetooth")
                subprocess.run(["pw-play", wav], check=False)
            else:
                subprocess.run(["aplay", "-q", "-D", self.device, wav], check=False)
        finally:
            os.unlink(wav)

    def _synthesize(self, text: str, wav: str) -> bool:
        if self.cloud_tts is not None:
            try:
                if self.cloud_tts.synthesize(text, wav):
                    return True
            except Exception as exc:
                log.warning("cloud text-to-speech failed (%s); using the local voice", exc)
        if self.piper_voice and shutil.which("piper"):
            subprocess.run(["piper", "--model", self.piper_voice, "--output_file", wav],
                           input=text.encode(), check=False)
            return True
        if shutil.which("espeak-ng"):
            subprocess.run(["espeak-ng", "-w", wav, text], check=False)
            return True
        log.warning("no TTS engine installed (piper or espeak-ng)")
        return False


OPENROUTER_TTS_URL = "https://openrouter.ai/api/v1/audio/speech"


class CloudTextToSpeech:
    """OpenRouter's speech endpoint (POST /api/v1/audio/speech): text in, audio out.

    mp3 replies are decoded to WAV with mpg123 or ffmpeg; pcm replies are 16-bit mono."""

    def __init__(self, api_key: str, model: str, voice: str = "", url: str = OPENROUTER_TTS_URL,
                 response_format: str = "mp3", pcm_rate: int = 24000, timeout: float = 30) -> None:
        self.api_key, self.model, self.voice, self.url = api_key, model, voice, url
        self.response_format, self.pcm_rate, self.timeout = response_format, pcm_rate, timeout

    def _request(self, text: str) -> bytes:
        import urllib.error
        import urllib.request

        body = {"model": self.model, "input": text, "response_format": self.response_format}
        if self.voice:
            body["voice"] = self.voice
        req = urllib.request.Request(
            self.url, data=json.dumps(body).encode(), method="POST",
            headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as exc:
            detail = exc.read()[:300].decode(errors="replace")
            raise RuntimeError(f"HTTP {exc.code}: {detail}") from None

    def synthesize(self, text: str, wav: str) -> bool:
        audio = self._request(text)
        if not audio:
            return False
        if self.response_format == "pcm":
            with open(wav, "wb") as f:
                f.write(pcm_to_wav(audio, self.pcm_rate))
            return True
        return decode_mp3(audio, wav)


def decode_mp3(mp3: bytes, wav: str) -> bool:
    """mp3 bytes -> WAV file, with whichever decoder the Pi has."""
    if shutil.which("mpg123"):
        cmd = ["mpg123", "-q", "-w", wav, "-"]
    elif shutil.which("ffmpeg"):
        cmd = ["ffmpeg", "-loglevel", "error", "-y", "-i", "pipe:0", wav]
    else:
        raise RuntimeError("no mp3 decoder: sudo apt install mpg123")
    subprocess.run(cmd, input=mp3, check=True, timeout=30)
    return True


def mic_level(chunk: bytes) -> float:
    """Rough loudness of 16-bit PCM, 0 (silence) .. 1 (loud speech)."""
    n = len(chunk) // 2
    if not n:
        return 0.0
    samples = array.array("h", chunk[: n * 2])
    rms = math.sqrt(sum(x * x for x in samples) / n)
    # speech at arm's length is roughly 500..5000 RMS; log scale feels natural
    return max(0.0, min(1.0, math.log10(max(rms, 1.0) / 150) / math.log10(40)))


def bluetooth_sink_active() -> bool:
    """True when PipeWire's default output is a Bluetooth device (earbuds connected)."""
    if not (shutil.which("wpctl") and shutil.which("pw-play")):
        return False
    try:
        out = subprocess.run(["wpctl", "inspect", "@DEFAULT_AUDIO_SINK@"],
                             capture_output=True, text=True, timeout=2).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return "bluez" in out


class SpeechToText:
    def __init__(self, model_path: str) -> None:
        from vosk import KaldiRecognizer, Model

        self._model = Model(model_path)
        self._recognizer_cls = KaldiRecognizer

    def transcribe(self, pcm: bytes) -> str:
        rec = self._recognizer_cls(self._model, RATE)
        rec.AcceptWaveform(pcm)
        return json.loads(rec.FinalResult()).get("text", "").strip()


class LazySpeechToText:
    """Vosk that loads only when it's needed and lets go of the model after a while.

    As the cloud fallback it usually never loads, which keeps ~150-200 MB free on the
    Zero 2 W. After `idle_s` without use the model is released again."""

    def __init__(self, model_path: str, idle_s: float = 300.0, loader=None) -> None:
        self.model_path = model_path
        self.idle_s = idle_s
        self._loader = loader or SpeechToText
        self._stt = None
        self._lock = threading.Lock()
        self._timer: threading.Timer | None = None

    @property
    def loaded(self) -> bool:
        return self._stt is not None

    def transcribe(self, pcm: bytes) -> str:
        with self._lock:
            if self._stt is None:
                log.info("loading Vosk model %s", self.model_path)
                self._stt = self._loader(self.model_path)
            if self._timer is not None:
                self._timer.cancel()
            stt = self._stt
        try:
            return stt.transcribe(pcm)
        finally:
            if self.idle_s > 0:
                with self._lock:
                    self._timer = threading.Timer(self.idle_s, self.unload)
                    self._timer.daemon = True
                    self._timer.start()

    def unload(self) -> None:
        with self._lock:
            if self._stt is not None:
                log.info("releasing Vosk model")
            self._stt = None
            self._timer = None
        import gc

        gc.collect()


def pcm_to_wav(pcm: bytes, rate: int = RATE) -> bytes:
    import io
    import wave

    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


GROQ_STT_URL = "https://api.groq.com/openai/v1/audio/transcriptions"


class CloudSpeechToText:
    """Whisper over an OpenAI-compatible /audio/transcriptions endpoint (Groq by default),
    the same speech-to-text path FreeFlow uses. Falls back to `fallback` when offline.
    Standard library only, so nothing extra to install on the Pi."""

    def __init__(
        self,
        api_key: str,
        url: str = GROQ_STT_URL,
        model: str = "whisper-large-v3-turbo",
        language: str = "en",
        prompt: str = "",
        fallback: "SpeechToText | None" = None,
        timeout_s: float = 15.0,
    ) -> None:
        self.url, self.model, self.language, self.prompt = url, model, language, prompt
        self._api_key = api_key
        self.fallback = fallback
        self.timeout_s = timeout_s

    def _post(self, body: bytes, content_type: str) -> dict:
        import urllib.request

        headers = {"Content-Type": content_type, "User-Agent": "pi-agent"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        req = urllib.request.Request(self.url, data=body, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
            return json.loads(resp.read())

    def _form(self, wav: bytes) -> tuple[bytes, str]:
        import uuid

        boundary = uuid.uuid4().hex
        fields = {"model": self.model, "response_format": "json", "temperature": "0"}
        if self.language:
            fields["language"] = self.language
        if self.prompt:
            fields["prompt"] = self.prompt
        parts = []
        for k, v in fields.items():
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
        parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="speech.wav"\r\n'
            f"Content-Type: audio/wav\r\n\r\n".encode() + wav + b"\r\n"
        )
        parts.append(f"--{boundary}--\r\n".encode())
        return b"".join(parts), f"multipart/form-data; boundary={boundary}"

    def transcribe(self, pcm: bytes) -> str:
        if len(pcm) < RATE * 2 // 5:  # under 0.2 s: a tap, not speech
            return ""
        try:
            return self._post(*self._form(pcm_to_wav(pcm))).get("text", "").strip()
        except Exception as exc:
            if self.fallback is None:
                raise
            log.warning("cloud speech-to-text failed (%s); using Vosk", exc)
            return self.fallback.transcribe(pcm)
