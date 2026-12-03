from __future__ import annotations

import logging
import threading
from typing import List, Tuple

import numpy as np

logger = logging.getLogger(__name__)

CHIME_SR = 24000


def _synth_tone(freq: float, duration_sec: float, volume: float = 0.28) -> np.ndarray:
    n = max(1, int(CHIME_SR * duration_sec))
    t = np.linspace(0.0, duration_sec, n, endpoint=False, dtype=np.float32)
    # Warm bell-like tone: fundamental + subtle 2nd harmonic
    wave = np.sin(2.0 * np.pi * freq * t) + 0.22 * np.sin(4.0 * np.pi * freq * t)
    # Smooth attack (8ms) and exponential release to avoid any audio click
    attack_n = max(1, int(CHIME_SR * 0.008))
    env = np.exp(-t * (5.5 / max(duration_sec, 0.05))).astype(np.float32)
    env[:attack_n] *= np.linspace(0.0, 1.0, attack_n, dtype=np.float32)
    tail_n = max(1, int(CHIME_SR * 0.012))
    if tail_n < n:
        env[-tail_n:] *= np.linspace(1.0, 0.0, tail_n, dtype=np.float32)
    return (wave * env * volume).astype(np.float32)


def build_chime_waveform(kind: str, volume: float = 0.28) -> np.ndarray:
    """Synthesize a clean offline assistant chime waveform (zero external files)."""
    presets: dict[str, List[Tuple[float, float, float]]] = {
        # (freq_hz, duration_sec, gap_after_sec)
        "wake": [(783.99, 0.075, 0.015), (1046.50, 0.115, 0.0)],
        "listen_end": [(659.25, 0.075, 0.0)],
        "call_start": [(523.25, 0.07, 0.01), (659.25, 0.07, 0.01), (783.99, 0.11, 0.0)],
        "call_end": [(659.25, 0.085, 0.015), (440.00, 0.125, 0.0)],
        "dismiss": [(587.33, 0.08, 0.015), (440.00, 0.12, 0.0)],
        "task_done": [(587.33, 0.075, 0.01), (880.00, 0.075, 0.01), (1174.66, 0.13, 0.0)],
    }
    notes = presets.get(kind, presets["wake"])
    parts: List[np.ndarray] = []
    vol = max(0.05, min(0.6, float(volume)))
    for freq, dur, gap in notes:
        parts.append(_synth_tone(freq, dur, volume=vol))
        if gap > 0:
            parts.append(np.zeros(int(CHIME_SR * gap), dtype=np.float32))
    return np.clip(np.concatenate(parts, axis=0), -0.95, 0.95).astype(np.float32)


def play_chime_async(kind: str, enabled: bool = True, volume: float = 0.28) -> None:
    """Play a non-blocking offline cue chime in a daemon thread."""
    if not enabled:
        return

    def _run() -> None:
        try:
            import sounddevice as sd

            wave = build_chime_waveform(kind, volume=volume)
            sd.play(wave, samplerate=CHIME_SR, blocking=True)
        except Exception as exc:
            logger.debug("Chime playback (%s) skipped: %s", kind, exc)

    threading.Thread(target=_run, daemon=True, name=f"chime-{kind}").start()
