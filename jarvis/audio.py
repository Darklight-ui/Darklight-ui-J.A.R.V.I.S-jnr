"""Microphone capture with simple silence detection, plus WAV playback."""

from __future__ import annotations

import collections
import io
import sys
import tempfile
import time
import wave
from pathlib import Path

import numpy as np

try:
    import sounddevice as sd
except (ImportError, OSError) as exc:  # OSError = PortAudio library missing
    sd = None
    _SD_ERROR: Exception | None = exc
else:
    _SD_ERROR = None

from .config import Config


def _rms(block: np.ndarray) -> float:
    if block.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(np.square(block, dtype=np.float64))))


def resample(audio: np.ndarray, orig_sr: int, target_sr: int) -> np.ndarray:
    """Simple linear resampling (good enough for speech)."""
    audio = np.asarray(audio, dtype=np.float32).flatten()
    if audio.size == 0 or orig_sr == target_sr:
        return audio
    n_out = max(1, int(round(audio.size * target_sr / orig_sr)))
    x_old = np.linspace(0.0, 1.0, audio.size, endpoint=False)
    x_new = np.linspace(0.0, 1.0, n_out, endpoint=False)
    return np.interp(x_new, x_old, audio).astype(np.float32)


def list_input_devices() -> None:
    """Print all available audio input devices."""
    if sd is None:
        print(f"Audio support is unavailable: {_SD_ERROR}")
        return
    try:
        default_input = sd.default.device[0]
    except Exception:
        default_input = None
    print("Input devices (use the index as INPUT_DEVICE in .env):\n")
    for idx, dev in enumerate(sd.query_devices()):
        if dev["max_input_channels"] > 0:
            marker = "  <- default" if idx == default_input else ""
            print(f"  [{idx}] {dev['name']}  ({int(dev['default_samplerate'])} Hz, {dev['max_input_channels']} ch){marker}")


def play_wav_bytes(data: bytes) -> None:
    """Play a WAV file from memory, blocking until playback finishes."""
    if sys.platform == "win32":
        import winsound

        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            tmp.write(data)
            path = tmp.name
        try:
            winsound.PlaySound(path, winsound.SND_FILENAME)
        finally:
            Path(path).unlink(missing_ok=True)
        return

    # Cross-platform fallback via sounddevice
    if sd is None:
        return
    with wave.open(io.BytesIO(data), "rb") as wf:
        rate = wf.getframerate()
        pcm = wf.readframes(wf.getnframes())
    audio = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
    sd.play(audio, rate)
    sd.wait()


class MicRecorder:
    """Records one spoken utterance at a time, stopping on silence."""

    def __init__(self, cfg: Config):
        if sd is None:
            raise RuntimeError(
                f"Microphone support is unavailable ({_SD_ERROR}). "
                "Run: pip install -r requirements.txt (or try --text mode)."
            )
        self.device = cfg.input_device
        self.target_rate = cfg.sample_rate
        self.silence_seconds = cfg.silence_seconds
        self.max_seconds = cfg.max_utterance_seconds

        try:
            info = sd.query_devices(self.device, kind="input")
            self.samplerate = int(info["default_samplerate"]) or 16000
        except Exception as exc:
            raise RuntimeError(
                f"Could not open an input device: {exc}. "
                "Check your microphone or run --list-mics."
            ) from exc

        self.block_size = max(160, int(self.samplerate * 0.03))  # ~30 ms blocks
        self.pre_roll_blocks = 10  # 0.3 s kept before speech starts
        self.noise_floor = 0.008

    def _open_stream(self):
        return sd.InputStream(
            samplerate=self.samplerate,
            channels=1,
            dtype="float32",
            blocksize=self.block_size,
            device=self.device,
        )

    def calibrate(self) -> float:
        """Measure ambient noise so the speech threshold adapts to your room."""
        blocks: list[float] = []
        count = max(4, int(0.8 * self.samplerate / self.block_size))
        try:
            with self._open_stream() as stream:
                for _ in range(count):
                    data, _ = stream.read(self.block_size)
                    blocks.append(_rms(data[:, 0]))
        except Exception as exc:
            raise RuntimeError(
                f"Could not access the microphone: {exc}. "
                "Check Windows microphone privacy settings, or run --list-mics."
            ) from exc
        self.noise_floor = float(np.median(blocks)) if blocks else 0.0
        return self.noise_floor

    def record_utterance(self, timeout: float | None = None) -> np.ndarray | None:
        """Block until a spoken utterance ends. Returns 16 kHz float32 mono audio, or None.

        If `timeout` is given and no speech starts within that many seconds, returns None.
        """
        threshold = max(self.noise_floor * 3.5, 0.006)
        blocks_per_second = self.samplerate / self.block_size
        silence_limit = max(1, int(self.silence_seconds * blocks_per_second))
        max_blocks = max(1, int(self.max_seconds * blocks_per_second))

        pre_roll: collections.deque[np.ndarray] = collections.deque(maxlen=self.pre_roll_blocks)
        frames: list[np.ndarray] = []
        speaking = False
        silence_blocks = 0
        started = time.monotonic()

        with self._open_stream() as stream:
            while True:
                data, _overflow = stream.read(self.block_size)
                block = data[:, 0].copy()
                level = _rms(block)

                if not speaking:
                    if timeout is not None and time.monotonic() - started >= timeout:
                        return None
                    pre_roll.append(block)
                    if level > threshold:
                        speaking = True
                        frames = list(pre_roll)
                        silence_blocks = 0
                else:
                    frames.append(block)
                    if level > threshold:
                        silence_blocks = 0
                    else:
                        silence_blocks += 1
                    if silence_blocks >= silence_limit or len(frames) >= max_blocks:
                        break

        if not frames:
            return None
        audio = np.concatenate(frames).astype(np.float32)
        if audio.size < int(0.2 * self.samplerate):
            return None
        return resample(audio, self.samplerate, self.target_rate)
