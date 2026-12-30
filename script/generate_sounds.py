"""Synthesize the extra drop sounds (WAV, 44.1 kHz 16-bit mono) into dzx_filter/soundeffect/type-01/.

Run: python script/generate_sounds.py
"""
import wave
from pathlib import Path
from typing import Callable, Dict, Sequence

import numpy as np

RATE = 44100
PEAK = 0.8
OUT_DIR = Path(__file__).resolve().parent.parent / "dzx_filter" / "soundeffect" / "type-01"


def _t(seconds: float) -> np.ndarray:
    return np.arange(int(RATE * seconds)) / RATE


def _bell(freq: float, seconds: float, decay: float) -> np.ndarray:
    """Inharmonic partials give a struck-metal / crystal timbre."""
    t = _t(seconds)
    partials = ((1.0, 1.0), (2.76, 0.5), (5.40, 0.25), (8.93, 0.12))
    tone = sum(a * np.sin(2 * np.pi * freq * r * t) * np.exp(-t * decay * r ** 0.5) for r, a in partials)
    attack = np.minimum(1.0, t / 0.004)
    return tone * attack


def _mix(parts: Sequence[tuple], seconds: float) -> np.ndarray:
    """parts: (start_seconds, samples)."""
    out = np.zeros(int(RATE * seconds))
    for start, samples in parts:
        i = int(RATE * start)
        n = min(len(samples), len(out) - i)
        out[i:i + n] += samples[:n]
    return out


def rune() -> np.ndarray:
    notes = (1318.5, 1661.2, 1975.5, 2637.0)  # E6 G#6 B6 E7 arpeggio
    return _mix([(i * 0.07, _bell(f, 0.9, 6.0) * (0.9 - i * 0.12)) for i, f in enumerate(notes)], 1.1)


def key() -> np.ndarray:
    t = _t(0.25)
    thunk = np.sin(2 * np.pi * 140 * t) * np.exp(-t * 30)
    return _mix([(0.0, thunk * 0.6), (0.0, _bell(2093.0, 0.5, 14.0) * 0.6),
                 (0.13, _bell(2489.0, 0.6, 12.0) * 0.7)], 0.75)


def gem() -> np.ndarray:
    pings = [(i * 0.045, _bell(1200 * (1.12 ** i), 0.45, 10.0) * (0.5 + 0.06 * i)) for i in range(8)]
    return _mix(pings, 0.85)


def unique_top() -> np.ndarray:
    def brass(freq: float, seconds: float) -> np.ndarray:
        t = _t(seconds)
        vib = 1 + 0.004 * np.sin(2 * np.pi * 5.5 * t)
        tone = sum(np.sin(2 * np.pi * freq * k * vib * t) / k ** 1.3 for k in range(1, 9))
        env = np.minimum(1.0, t / 0.03) * np.exp(-t * 2.2)
        return tone * env
    notes = ((0.0, 523.3, 0.5), (0.12, 659.3, 0.5), (0.24, 784.0, 0.5), (0.36, 1046.5, 1.1))
    return _mix([(s, brass(f, d)) for s, f, d in notes] + [(0.36, _bell(2093.0, 1.0, 4.0) * 0.4)], 1.5)


SOUNDS: Dict[str, Callable[[], np.ndarray]] = {
    "rune.wav": rune,
    "key.wav": key,
    "gem.wav": gem,
    "unique_top.wav": unique_top,
}


def write_wav(path: Path, samples: np.ndarray) -> None:
    fade = min(len(samples), int(RATE * 0.02))
    samples = samples.copy()
    samples[-fade:] *= np.linspace(1.0, 0.0, fade)
    pcm = (samples / np.max(np.abs(samples)) * PEAK * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm.tobytes())


def main() -> None:
    for name, make in SOUNDS.items():
        samples = make()
        assert samples.size and np.all(np.isfinite(samples)), name
        write_wav(OUT_DIR / name, samples)
        print("wrote", OUT_DIR / name, "%.2fs" % (samples.size / RATE))


if __name__ == "__main__":
    main()
