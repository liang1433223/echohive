from __future__ import annotations

import asyncio
import logging
import queue
import threading
import time
from typing import Any, Callable, Coroutine, Dict, List, Optional, Tuple

import numpy as np

from ..config import ConfigManager
from ..models import VoiceState
from ..models_manager import ModelManager
from .asr import OfflineAsrEngine
from .chimes import play_chime_async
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
        self._active_device_index: Optional[int] = None
        self._active_device_name: str = ""
        self._active_sample_rate: int = self.SAMPLE_RATE
        self._test_capture_active: bool = False
        self._test_capture_chunks: List[np.ndarray] = []
        self._last_test_audio: Optional[np.ndarray] = None
        # Full-duplex Call Mode & Barge-in + Streaming TTS Queue
        self._call_mode: bool = False
        self._barge_in_frames: List[np.ndarray] = []
        self._speak_start_ts: float = 0.0
        self._ignore_mic_until: float = 0.0
        self._speech_gen: int = 0
        self._tts_queue: Optional["asyncio.Queue[Tuple[int, Optional[str], Optional[str], Optional[float]]]"] = None
        self._tts_consumer_task: Optional[asyncio.Task] = None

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
            "mic_device_name": self._active_device_name,
            "mic_sample_rate": self._active_sample_rate,
            "call_mode": self._call_mode,
        }

    def list_input_devices(self) -> List[Dict[str, Any]]:
        devices: List[Dict[str, Any]] = []
        try:
            import sounddevice as sd

            hostapis = sd.query_hostapis()
            default_in = sd.default.device[0] if sd.default.device else None
            for idx, dev in enumerate(sd.query_devices()):
                if dev.get("max_input_channels", 0) > 0:
                    name = str(dev.get("name", f"Mic {idx}"))
                    h_idx = dev.get("hostapi", 0)
                    h_name = hostapis[h_idx]["name"] if 0 <= h_idx < len(hostapis) else ""
                    low = name.lower()
                    is_virtual = any(k in low for k in ["todes", "virtual", "sunlogin", "vb-cable", "steam", "oray"])
                    devices.append(
                        {
                            "index": idx,
                            "name": f"{name} [{h_name}]" if h_name else name,
                            "raw_name": name,
                            "channels": dev.get("max_input_channels", 1),
                            "sample_rate": dev.get("default_samplerate", 16000),
                            "is_default": idx == default_in,
                            "is_virtual": is_virtual,
                        }
                    )
        except Exception as exc:
            logger.warning("Failed to list input devices: %s", exc)
        return devices

    def start(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop
        self._tts_queue = asyncio.Queue()
        self._tts_consumer_task = loop.create_task(self._tts_consumer_loop(), name="tts-stream-consumer")
        self.reload_engines()
        self._running = True
        self._start_mic_stream()
        self._worker_thread = threading.Thread(target=self._audio_loop, daemon=True, name="voice-pipeline")
        self._worker_thread.start()

    def stop(self) -> None:
        self._running = False
        self._call_mode = False
        self.interrupt_speaking()
        if self._tts_consumer_task and not self._tts_consumer_task.done():
            self._tts_consumer_task.cancel()
        self._stop_mic_stream()
        if self._worker_thread and self._worker_thread.is_alive():
            self._worker_thread.join(timeout=2.0)

    def play_cue(self, kind: str) -> None:
        """Play a gentle offline assistant cue chime if enabled in config."""
        cfg = self.config_manager.get()
        if not getattr(cfg.tts, "sound_effects_enabled", True):
            return
        vol = max(0.08, min(0.45, float(cfg.tts.volume) * 0.32))
        play_chime_async(kind, enabled=True, volume=vol)

    def start_call_mode(self) -> Dict[str, Any]:
        """Enter continuous full-duplex call mode (auto-listen after speaking + barge-in interruption)."""
        self._call_mode = True
        self.interrupt_speaking()
        self.play_cue("call_start")
        self._ignore_mic_until = time.monotonic() + 0.28
        self._begin_recording_unlocked(initial_chunks=[], mode="call_mode")
        return self.status_snapshot()

    def stop_call_mode(self) -> Dict[str, Any]:
        """Hang up call mode and return to wake-word standby."""
        was_in_call = self._call_mode
        self._call_mode = False
        self.interrupt_speaking()
        self._recording_chunks = []
        self._barge_in_frames = []
        self._manual_recording = False
        if was_in_call:
            self.play_cue("call_end")
        cfg = self.config_manager.get()
        next_state = VoiceState.LISTENING_WAKE if (cfg.wake.enabled and self.wake_engine.is_ready) else VoiceState.IDLE
        self._set_state(next_state, {"call_mode": False})
        return self.status_snapshot()

    def dismiss_to_standby(self, play_sound: bool = True) -> Dict[str, Any]:
        """Immediately stop listening/speaking/calling and return strictly to wake-word standby."""
        self._call_mode = False
        self._manual_recording = False
        self.interrupt_speaking()
        self._recording_chunks = []
        self._barge_in_frames = []
        if play_sound:
            self.play_cue("dismiss")
        cfg = self.config_manager.get()
        next_state = VoiceState.LISTENING_WAKE if (cfg.wake.enabled and self.wake_engine.is_ready) else VoiceState.IDLE
        self._set_state(next_state, {"call_mode": False, "dismissed": True})
        return self.status_snapshot()

    def interrupt_speaking(self) -> int:
        """Thread-safely stop TTS playback and discard any queued sentences (Barge-in)."""
        self._speech_gen += 1
        self.tts_engine.stop()
        if self._tts_queue is not None and self._loop is not None and self._loop.is_running():
            def _drain():
                assert self._tts_queue is not None
                while not self._tts_queue.empty():
                    try:
                        self._tts_queue.get_nowait()
                    except asyncio.QueueEmpty:
                        break
            try:
                self._loop.call_soon_threadsafe(_drain)
            except Exception:
                pass
        return self._speech_gen

    def current_speech_generation(self) -> int:
        return self._speech_gen

    async def enqueue_speech_sentence(
        self,
        text: str,
        gen: Optional[int] = None,
        voice_id: Optional[str] = None,
        speed: Optional[float] = None,
    ) -> None:
        clean = text.strip()
        if not clean or self._tts_queue is None:
            return
        use_gen = self._speech_gen if gen is None else gen
        if use_gen != self._speech_gen:
            return
        await self._tts_queue.put((use_gen, clean, voice_id, speed))

    async def finish_streaming_speech(self, gen: int) -> None:
        if self._tts_queue is None or gen != self._speech_gen:
            return
        await self._tts_queue.put((gen, None, None, None))

    def _begin_recording_unlocked(self, initial_chunks: List[np.ndarray], mode: str = "wake") -> None:
        self._manual_recording = False
        self._recording_chunks = list(initial_chunks)
        self._record_start_ts = time.monotonic()
        self._last_speech_ts = self._record_start_ts
        self._has_speech = len(initial_chunks) > 0
        self._barge_in_frames = []
        self._set_state(VoiceState.RECORDING, {"mode": mode, "call_mode": self._call_mode})

    async def _tts_consumer_loop(self) -> None:
        assert self._tts_queue is not None
        while True:
            try:
                gen, text, voice_id, speed = await self._tts_queue.get()
                if gen != self._speech_gen:
                    continue
                if text is None:
                    # End-of-turn marker: transition smoothly back to listening
                    if self._state == VoiceState.SPEAKING and gen == self._speech_gen:
                        if self._call_mode:
                            self._begin_recording_unlocked(initial_chunks=[], mode="call_mode")
                        else:
                            cfg = self.config_manager.get()
                            prev = (
                                VoiceState.LISTENING_WAKE
                                if (cfg.wake.enabled and self.wake_engine.is_ready)
                                else VoiceState.IDLE
                            )
                            self._set_state(prev, {"call_mode": False})
                    continue

                cfg = self.config_manager.get()
                if self._state != VoiceState.SPEAKING:
                    self._speak_start_ts = time.monotonic()
                    self._barge_in_frames = []
                    self._set_state(VoiceState.SPEAKING, {"text": text[:120], "call_mode": self._call_mode})
                await asyncio.to_thread(self.tts_engine.speak, text, cfg.tts, voice_id, speed)
            except asyncio.CancelledError:
                break
            except Exception:
                logger.exception("TTS stream consumer error")

    def reload_engines(self) -> Dict[str, Any]:
        cfg = self.config_manager.get()
        self.wake_engine.configure(cfg.wake)
        self.asr_engine.configure(cfg.asr)
        self.tts_engine.configure(cfg.tts)
        if self._running and (self._stream is None or self._active_device_index != cfg.wake.mic_device_index):
            self._start_mic_stream()
        if cfg.wake.enabled and self.wake_engine.is_ready:
            self._set_state(VoiceState.LISTENING_WAKE)
        else:
            self._set_state(VoiceState.IDLE)
        return self.status_snapshot()

    @staticmethod
    def _resample_to_16k(chunk: np.ndarray, src_rate: int) -> np.ndarray:
        if src_rate == 16000 or chunk.size == 0:
            return chunk.astype(np.float32)
        target_len = max(1, int(round(chunk.size * 16000.0 / float(src_rate))))
        x_old = np.linspace(0.0, 1.0, num=chunk.size, endpoint=False)
        x_new = np.linspace(0.0, 1.0, num=target_len, endpoint=False)
        return np.interp(x_new, x_old, chunk).astype(np.float32)

    def _start_mic_stream(self) -> None:
        self._stop_mic_stream()
        cfg = self.config_manager.get()
        try:
            import sounddevice as sd

            dev_idx = cfg.wake.mic_device_index
            try:
                dev_info = sd.query_devices(dev_idx, "input") if dev_idx is not None else sd.query_devices(kind="input")
                native_sr = int(dev_info.get("default_samplerate") or 48000)
                max_ch = int(dev_info.get("max_input_channels") or 1)
                dev_name = str(dev_info.get("name") or "")
            except Exception:
                native_sr = 48000
                max_ch = 1
                dev_name = ""

            def make_callback(sr: int):
                def callback(indata, frames, time_info, status):
                    if not self._running:
                        return
                    if indata.ndim == 2 and indata.shape[1] > 1:
                        # Mix stereo/array mic channels down to mono
                        chunk = np.mean(indata, axis=1).astype(np.float32)
                    else:
                        chunk = indata[:, 0].copy().astype(np.float32)
                    if sr != self.SAMPLE_RATE:
                        chunk = self._resample_to_16k(chunk, sr)
                    try:
                        self._audio_queue.put_nowait(chunk)
                    except queue.Full:
                        pass
                return callback

            # Try native rate first on laptops (48kHz/44.1kHz array mics often return silence or fail at 16kHz)
            attempts = [
                (native_sr, min(2, max(1, max_ch))),
                (native_sr, 1),
                (self.SAMPLE_RATE, 1),
                (44100, 1),
                (48000, 1),
            ]
            # Deduplicate attempts while preserving order
            seen = set()
            unique_attempts = []
            for pair in attempts:
                if pair not in seen:
                    seen.add(pair)
                    unique_attempts.append(pair)

            last_err: Optional[Exception] = None
            opened_sr = self.SAMPLE_RATE
            for try_sr, try_ch in unique_attempts:
                try:
                    block_size = max(512, int(try_sr * 0.1))
                    stream = sd.InputStream(
                        samplerate=try_sr,
                        channels=try_ch,
                        dtype="float32",
                        blocksize=block_size,
                        device=dev_idx,
                        callback=make_callback(try_sr),
                    )
                    stream.start()
                    self._stream = stream
                    opened_sr = try_sr
                    last_err = None
                    break
                except Exception as exc:
                    last_err = exc

            if self._stream is None:
                raise last_err or RuntimeError("无法以任何采样率打开麦克风流")

            self._active_device_index = dev_idx
            self._active_device_name = dev_name
            self._active_sample_rate = opened_sr
            self._mic_error = ""
            logger.info("Microphone stream started at %dHz (device=%s %s)", opened_sr, dev_idx, dev_name)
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
        self.interrupt_speaking()
        self.play_cue("wake")
        self._manual_recording = False
        self._recording_chunks = []
        now = time.monotonic()
        self._ignore_mic_until = now + 0.25
        self._record_start_ts = now
        self._last_speech_ts = now
        self._has_speech = False
        self._set_state(VoiceState.WAKE_DETECTED, {"phrase": phrase, "call_mode": self._call_mode})
        self._schedule(self.on_wake_detected(phrase))
        self._set_state(VoiceState.RECORDING, {"mode": "wake", "call_mode": self._call_mode})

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

    async def run_mic_test(self, duration_sec: float = 3.0) -> Dict[str, Any]:
        """Record a short clip from the active mic stream, measure audio levels, and run offline ASR."""
        duration = max(1.0, min(8.0, float(duration_sec)))
        cfg = self.config_manager.get()

        if self._stream is None:
            self._start_mic_stream()
        if self._stream is None:
            return {
                "ok": False,
                "mic_ok": False,
                "peak_level": 0.0,
                "avg_level": 0.0,
                "transcript": "",
                "matched_wake_word": "",
                "has_playback": False,
                "diagnosis": f"无法打开麦克风设备：{self._mic_error or '未检测到可用麦克风'}",
            }

        self.tts_engine.stop()
        self._test_capture_chunks = []
        self._test_capture_active = True
        try:
            await asyncio.sleep(duration)
        finally:
            self._test_capture_active = False

        chunks = list(self._test_capture_chunks)
        self._test_capture_chunks = []
        if not chunks:
            return {
                "ok": False,
                "mic_ok": False,
                "peak_level": 0.0,
                "avg_level": 0.0,
                "transcript": "",
                "matched_wake_word": "",
                "has_playback": False,
                "diagnosis": "未采集到任何音频帧，请检查系统麦克风权限或切换其他输入设备。",
            }

        audio = np.concatenate(chunks, axis=0).astype(np.float32)
        self._last_test_audio = audio

        rms_values = [float(np.sqrt(np.mean(c * c))) for c in chunks if c.size > 0]
        peak_rms = max(rms_values) if rms_values else 0.0
        avg_rms = float(np.mean(rms_values)) if rms_values else 0.0
        mic_ok = peak_rms >= 0.008

        transcript = ""
        if self.asr_engine.is_ready and mic_ok:
            transcript = await asyncio.to_thread(self.asr_engine.transcribe, audio, self.SAMPLE_RATE)

        matched_wake = self.wake_engine.match_text_fallback(transcript) or ""

        active_dev_name = ""
        try:
            import sounddevice as sd

            info = sd.query_devices(cfg.wake.mic_device_index, "input") if cfg.wake.mic_device_index is not None else sd.query_devices(kind="input")
            active_dev_name = str(info.get("name") or "")
        except Exception:
            pass

        is_virtual_mic = any(k in active_dev_name.lower() for k in ["todes", "virtual", "sunlogin", "vb-cable", "oray"])

        if not mic_ok:
            if is_virtual_mic:
                diagnosis = (
                    f"检测到当前使用的是虚拟麦克风「{active_dev_name}」且无声音输入（峰值 {peak_rms:.4f}）。"
                    "如果你正在用 ToDesk/向日葵远程控制，请在远控顶部工具栏开启「麦克风/语音传声」；"
                    "如果你在本机操作，请插入物理麦克风并在上方切换输入设备。"
                )
            else:
                diagnosis = (
                    f"麦克风「{active_dev_name or '默认设备'}」音量过低或静音（峰值 {peak_rms:.4f}）。"
                    "请检查麦克风是否静音、Windows 麦克风隐私权限，或在上方切换其他输入设备。"
                )
        elif not self.asr_engine.is_ready:
            diagnosis = "麦克风收音正常！但尚未加载离线语音识别模型（asr-sensevoice），请先下载或导入模型。"
        elif not transcript:
            diagnosis = (
                f"麦克风收音正常（峰值 {peak_rms:.3f}），但未识别出清晰语音，请靠近麦克风并吐字清晰重试。"
            )
        else:
            diagnosis = f"麦克风与离线语音识别均正常！（峰值 {peak_rms:.3f}）"

        return {
            "ok": mic_ok,
            "mic_ok": mic_ok,
            "peak_level": round(min(1.0, peak_rms * 10.0), 3),
            "avg_level": round(min(1.0, avg_rms * 10.0), 3),
            "peak_rms": round(peak_rms, 4),
            "vad_threshold": cfg.asr.vad_energy_threshold,
            "transcript": transcript,
            "matched_wake_word": matched_wake,
            "has_playback": True,
            "diagnosis": diagnosis,
        }

    async def playback_last_test_audio(self) -> bool:
        if self._last_test_audio is None or self._last_test_audio.size == 0:
            return False
        audio = self._last_test_audio.copy()

        def _play():
            import sounddevice as sd

            sd.play(audio, samplerate=self.SAMPLE_RATE)
            sd.wait()

        await asyncio.to_thread(_play)
        return True

    async def speak_async(self, text: str, voice_id: Optional[str] = None, speed: Optional[float] = None) -> None:
        if self._tts_queue is not None:
            gen = self._speech_gen
            await self.enqueue_speech_sentence(text, gen=gen, voice_id=voice_id, speed=speed)
            await self.finish_streaming_speech(gen)
            return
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

    @staticmethod
    def _apply_far_field_gain(chunk: np.ndarray, manual_gain: float, agc_enabled: bool) -> Tuple[np.ndarray, np.ndarray]:
        """Return (pre_agc_chunk, agc_chunk).

        - pre_agc_chunk: manual gain only, used for level meter / VAD / Call-Mode barge-in
          so AGC never inflates quiet room noise above VAD or barge-in thresholds.
        - agc_chunk: gentle far-field AGC applied for KWS wake-word spotting & ASR accuracy.
        """
        if chunk.size == 0:
            return chunk, chunk
        pre_agc = np.clip(chunk * float(max(0.5, min(5.0, manual_gain))), -0.98, 0.98).astype(np.float32)
        if not agc_enabled:
            return pre_agc, pre_agc
        rms = float(np.sqrt(np.mean(pre_agc * pre_agc)))
        # Boost quiet distant speech (above noise floor 0.004, below normal speech 0.065)
        if 0.004 <= rms < 0.065:
            dynamic_gain = min(3.5, 0.075 / max(rms, 1e-5))
            agc_chunk = np.clip(pre_agc * dynamic_gain, -0.98, 0.98).astype(np.float32)
            return pre_agc, agc_chunk
        return pre_agc, pre_agc

    def _audio_loop(self) -> None:
        last_level_emit = 0.0
        while self._running:
            try:
                chunk = self._audio_queue.get(timeout=0.2)
            except queue.Empty:
                continue

            cfg = self.config_manager.get()
            pre_agc_chunk, agc_chunk = self._apply_far_field_gain(
                chunk, cfg.wake.mic_gain, cfg.wake.auto_gain_control
            )

            # Use pre-AGC RMS for UI meter, VAD silence detection, and Call-Mode barge-in
            rms = float(np.sqrt(np.mean(pre_agc_chunk * pre_agc_chunk)))
            now = time.monotonic()
            if now - last_level_emit >= 0.08:
                last_level_emit = now
                self._schedule(self.on_audio_level(min(1.0, rms * 10.0)))

            if self._test_capture_active:
                self._test_capture_chunks.append(agc_chunk)
                continue

            if self._state == VoiceState.SPEAKING:
                # 1) Wake word ALWAYS interrupts speech immediately and enters listening
                if cfg.wake.enabled and self.wake_engine.is_ready:
                    matched_while_speaking = self.wake_engine.accept_audio(agc_chunk, self.SAMPLE_RATE)
                    if matched_while_speaking:
                        logger.info("Wake word '%s' interrupted speaking!", matched_while_speaking)
                        self.interrupt_speaking()
                        self.play_cue("wake")
                        self._ignore_mic_until = now + 0.25
                        self._begin_recording_unlocked(initial_chunks=[], mode="wake_barge_in")
                        self._schedule(self.on_wake_detected(matched_while_speaking))
                        continue

                # 2) Energy-based Voice Barge-in ONLY runs in active Call Mode!
                # In normal standby mode, the assistant stays strictly in standby until woken by wake-word.
                if (
                    self._call_mode
                    and cfg.asr.barge_in_enabled
                    and (now - self._speak_start_ts >= 0.4)
                    and rms >= cfg.asr.barge_in_energy_threshold
                ):
                    self._barge_in_frames.append(agc_chunk)
                    if len(self._barge_in_frames) >= 2:  # ~200ms sustained voice
                        logger.info(
                            "Call-mode barge-in detected (rms=%.4f >= %.4f), interrupting TTS",
                            rms,
                            cfg.asr.barge_in_energy_threshold,
                        )
                        captured = list(self._barge_in_frames)
                        self.interrupt_speaking()
                        self._begin_recording_unlocked(initial_chunks=captured, mode="barge_in")
                else:
                    self._barge_in_frames.clear()
                continue

            if self._state in (VoiceState.LISTENING_WAKE, VoiceState.IDLE) and cfg.wake.enabled and self.wake_engine.is_ready:
                matched = self.wake_engine.accept_audio(agc_chunk, self.SAMPLE_RATE)
                if matched:
                    logger.info("Wake word detected: %s", matched)
                    self.trigger_wake(matched)
                continue

            if self._state == VoiceState.RECORDING:
                # Skip brief acoustic window right after wake/call chime so the chime isn't recorded
                if now < self._ignore_mic_until:
                    continue
                self._recording_chunks.append(agc_chunk)
                if rms >= cfg.asr.vad_energy_threshold:
                    self._has_speech = True
                    self._last_speech_ts = now

                elapsed = now - self._record_start_ts
                silence = now - self._last_speech_ts

                if not self._manual_recording:
                    if (self._has_speech and silence >= cfg.asr.silence_duration_sec) or elapsed >= cfg.asr.max_record_sec:
                        self._finish_recording()
                    elif not self._has_speech and elapsed >= (12.0 if self._call_mode else 6.0):
                        # In call mode keep listening gently; outside call mode return to wake standby
                        self._recording_chunks = []
                        if self._call_mode:
                            self._record_start_ts = now
                            self._last_speech_ts = now
                        else:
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
        self.play_cue("listen_end")
        self._set_state(VoiceState.TRANSCRIBING, {"call_mode": self._call_mode})
        text = self.asr_engine.transcribe(audio, self.SAMPLE_RATE)
        if text:
            self._set_state(VoiceState.THINKING, {"transcript": text, "call_mode": self._call_mode})
            self._schedule(self.on_transcript(text))
        else:
            if self._call_mode:
                self._begin_recording_unlocked(initial_chunks=[], mode="call_mode")
            else:
                cfg = self.config_manager.get()
                self._set_state(VoiceState.LISTENING_WAKE if (cfg.wake.enabled and self.wake_engine.is_ready) else VoiceState.IDLE)
