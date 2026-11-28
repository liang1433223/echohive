from __future__ import annotations

import asyncio
import logging
import queue
import threading
import time
from typing import Any, Callable, Coroutine, Dict, List, Optional

import numpy as np

from ..config import ConfigManager
from ..models import VoiceState
from ..models_manager import ModelManager
from .asr import OfflineAsrEngine
from .tts import OfflineTtsEngine
from .wakeword import WakeWordEngine

logger = logging.getLogger(__name__)


class VoicePipeline:
    """Manages local microphone stream, wake-word spotting, VAD utterance capture, ASR, and TTS."""

    SAMPLE_RATE = 16000
    BLOCK_SIZE = 1600  # 100ms chunks

    def __init__(
        self,
        config_manager: ConfigManager,
        model_manager: ModelManager,
        on_state_change: Callable[[VoiceState, Dict[str, Any]], Coroutine[Any, Any, None]],
        on_audio_level: Callable[[float], Coroutine[Any, Any, None]],
        on_transcript: Callable[[str], Coroutine[Any, Any, None]],
        on_wake_detected: Callable[[str], Coroutine[Any, Any, None]],
    ):
        self.config_manager = config_manager
        self.model_manager = model_manager
        self.on_state_change = on_state_change
        self.on_audio_level = on_audio_level
        self.on_transcript = on_transcript
        self.on_wake_detected = on_wake_detected

        self.wake_engine = WakeWordEngine(model_manager)
        self.asr_engine = OfflineAsrEngine(model_manager)
        self.tts_engine = OfflineTtsEngine(model_manager)

        self._state: VoiceState = VoiceState.IDLE
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._audio_queue: "queue.Queue[np.ndarray]" = queue.Queue(maxsize=100)
        self._stream = None
        self._worker_thread: Optional[threading.Thread] = None
        self._running = False
        self._manual_recording = False
        self._recording_chunks: List[np.ndarray] = []
        self._record_start_ts: float = 0.0
        self._last_speech_ts: float = 0.0
        self._has_speech: bool = False
        self._mic_error: str = ""

    @property
    def state(self) -> VoiceState:
        return self._state

    def status_snapshot(self) -> Dict[str, Any]:
        return {
            "state": self._state.value,
            "wake_ready": self.wake_engine.is_ready,
            "wake_status": self.wake_engine.status_message,
            "asr_ready": self.asr_engine.is_ready,
            "asr_status": self.asr_engine.status_message,
            "tts_sherpa_ready": self.tts_engine.sherpa_ready,
            "mic_running": self._running and self._stream is not None,
            "mic_error": self._mic_error,
        }

    def list_input_devices(self) -> List[Dict[str, Any]]:
        devices: List[Dict[str, Any]] = []
        try:
            import sounddevice as sd

            for idx, dev in enumerate(sd.query_devices()):
                if dev.get("max_input_channels", 0) > 0:
                    devices.append(
                        {
                            "index": idx,
                            "name": dev.get("name", f"Mic {idx}"),
                            "channels": dev.get("max_input_channels", 1),
                            "sample_rate": dev.get("default_samplerate", 16000),
                        }
                    )
        except Exception as exc:
            logger.warning("Failed to list input devices: %s", exc)
        return devices

    def start(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop
        self.reload_engines()
        self._running = True
        self._start_mic_stream()
        self._worker_thread = threading.Thread(target=self._audio_loop, daemon=True, name="voice-pipeline")
        self._worker_thread.start()

    def stop(self) -> None:
        self._running = False
        self.tts_engine.stop()
        self._stop_mic_stream()
        if self._worker_thread and self._worker_thread.is_alive():
            self._worker_thread.join(timeout=2.0)

    def reload_engines(self) -> Dict[str, Any]:
        cfg = self.config_manager.get()
        self.wake_engine.configure(cfg.wake)
        self.asr_engine.configure(cfg.asr)
        self.tts_engine.configure(cfg.tts)
        if cfg.wake.enabled and self.wake_engine.is_ready:
            self._set_state(VoiceState.LISTENING_WAKE)
        else:
            self._set_state(VoiceState.IDLE)
        return self.status_snapshot()

    def _start_mic_stream(self) -> None:
        self._stop_mic_stream()
        cfg = self.config_manager.get()
        try:
            import sounddevice as sd

            def callback(indata, frames, time_info, status):
                if not self._running:
                    return
                chunk = indata[:, 0].copy().astype(np.float32)
                try:
                    self._audio_queue.put_nowait(chunk)
                except queue.Full:
                    pass

            self._stream = sd.InputStream(
                samplerate=self.SAMPLE_RATE,
                channels=1,
                dtype="float32",
                blocksize=self.BLOCK_SIZE,
                device=cfg.wake.mic_device_index,
                callback=callback,
            )
            self._stream.start()
            self._mic_error = ""
            logger.info("Microphone stream started at %dHz", self.SAMPLE_RATE)
        except Exception as exc:
            self._mic_error = str(exc)
            self._stream = None
            logger.warning("Microphone stream unavailable: %s", exc)

    def _stop_mic_stream(self) -> None:
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None

    def trigger_wake(self, phrase: str = "手动唤醒") -> None:
        """Manually trigger wake state (e.g. from global hotkey or floating orb click)."""
        self.tts_engine.stop()
        self._manual_recording = False
        self._recording_chunks = []
        self._record_start_ts = time.monotonic()
        self._last_speech_ts = self._record_start_ts
        self._has_speech = False
        self._set_state(VoiceState.WAKE_DETECTED, {"phrase": phrase})
        self._schedule(self.on_wake_detected(phrase))
        self._set_state(VoiceState.RECORDING)

    def start_push_to_talk(self) -> None:
        self.tts_engine.stop()
        self._manual_recording = True
        self._recording_chunks = []
        self._record_start_ts = time.monotonic()
        self._last_speech_ts = self._record_start_ts
        self._has_speech = True
        self._set_state(VoiceState.RECORDING, {"mode": "push_to_talk"})

    def stop_push_to_talk(self) -> None:
        if self._state == VoiceState.RECORDING:
            self._manual_recording = False
            self._finish_recording()

    async def speak_async(self, text: str, voice_id: Optional[str] = None, speed: Optional[float] = None) -> None:
        cfg = self.config_manager.get()
        prev_state = VoiceState.LISTENING_WAKE if (cfg.wake.enabled and self.wake_engine.is_ready) else VoiceState.IDLE
        self._set_state(VoiceState.SPEAKING, {"text": text[:120]})
        try:
            await asyncio.to_thread(self.tts_engine.speak, text, cfg.tts, voice_id, speed)
        finally:
            if self._state == VoiceState.SPEAKING:
                self._set_state(prev_state)

    def _set_state(self, new_state: VoiceState, extra: Optional[Dict[str, Any]] = None) -> None:
        self._state = new_state
        self._schedule(self.on_state_change(new_state, extra or {}))

    def _schedule(self, coro: Coroutine[Any, Any, Any]) -> None:
        if self._loop and self._loop.is_running():
            asyncio.run_coroutine_threadsafe(coro, self._loop)

    def _audio_loop(self) -> None:
        last_level_emit = 0.0
        while self._running:
            try:
                chunk = self._audio_queue.get(timeout=0.2)
            except queue.Empty:
                continue

            rms = float(np.sqrt(np.mean(chunk * chunk)))
            now = time.monotonic()
            if now - last_level_emit >= 0.08:
                last_level_emit = now
                self._schedule(self.on_audio_level(min(1.0, rms * 10.0)))

            cfg = self.config_manager.get()

            if self._state in (VoiceState.LISTENING_WAKE, VoiceState.IDLE) and cfg.wake.enabled and self.wake_engine.is_ready:
                matched = self.wake_engine.accept_audio(chunk, self.SAMPLE_RATE)
                if matched:
                    logger.info("Wake word detected: %s", matched)
                    self.trigger_wake(matched)
                continue

            if self._state == VoiceState.RECORDING:
                self._recording_chunks.append(chunk)
                if rms >= cfg.asr.vad_energy_threshold:
                    self._has_speech = True
                    self._last_speech_ts = now

                elapsed = now - self._record_start_ts
                silence = now - self._last_speech_ts

                if not self._manual_recording:
                    if (self._has_speech and silence >= cfg.asr.silence_duration_sec) or elapsed >= cfg.asr.max_record_sec:
                        self._finish_recording()
                    elif not self._has_speech and elapsed >= 6.0:
                        # No speech after wake word -> return to wake listening
                        self._recording_chunks = []
                        next_state = VoiceState.LISTENING_WAKE if (cfg.wake.enabled and self.wake_engine.is_ready) else VoiceState.IDLE
                        self._set_state(next_state)

    def _finish_recording(self) -> None:
        chunks = self._recording_chunks
        self._recording_chunks = []
        if not chunks:
            cfg = self.config_manager.get()
            self._set_state(VoiceState.LISTENING_WAKE if (cfg.wake.enabled and self.wake_engine.is_ready) else VoiceState.IDLE)
            return

        audio = np.concatenate(chunks, axis=0)
        self._set_state(VoiceState.TRANSCRIBING)
        text = self.asr_engine.transcribe(audio, self.SAMPLE_RATE)
        if text:
            self._set_state(VoiceState.THINKING, {"transcript": text})
            self._schedule(self.on_transcript(text))
        else:
            cfg = self.config_manager.get()
            self._set_state(VoiceState.LISTENING_WAKE if (cfg.wake.enabled and self.wake_engine.is_ready) else VoiceState.IDLE)
