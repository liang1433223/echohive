from __future__ import annotations

import logging
import re
import subprocess
import sys
import threading
from typing import List, Optional

import numpy as np

from ..models import TtsConfig, VoiceProfile
from ..models_manager import ModelManager

logger = logging.getLogger(__name__)


def split_sentences_for_streaming(text: str) -> List[str]:
    """Split long replies into natural short sentences for low-latency streaming TTS playback."""
    clean = re.sub(r"[#*`]+", "", text).strip()
    if not clean:
        return []
    parts = re.split(r"(?<=[。！？；!?.\n])", clean)
    merged: List[str] = []
    buf = ""
    for p in parts:
        seg = p.strip()
        if not seg:
            continue
        if len(buf) + len(seg) <= 18:
            buf = f"{buf}{seg}"
        else:
            if buf:
                merged.append(buf)
            buf = seg
    if buf:
        merged.append(buf)
    return merged or [clean]

# Curated multi-speaker presets for Sherpa-ONNX vits-icefall-zh-aishell3 (174 speakers)
AISHELL3_PRESETS: List[VoiceProfile] = [
    VoiceProfile(id="sherpa:aishell3:0", name="清甜女声 · 灵儿", engine="sherpa_tts", language="zh-CN", gender="female", speaker_id=0, description="离线神经网络女声，柔和自然"),
    VoiceProfile(id="sherpa:aishell3:12", name="知性女声 · 瑾瑜", engine="sherpa_tts", language="zh-CN", gender="female", speaker_id=12, description="离线神经网络女声，清晰干练"),
    VoiceProfile(id="sherpa:aishell3:35", name="温柔女声 · 沐雪", engine="sherpa_tts", language="zh-CN", gender="female", speaker_id=35, description="离线神经网络女声，温和亲切"),
    VoiceProfile(id="sherpa:aishell3:66", name="沉稳男声 · 景行", engine="sherpa_tts", language="zh-CN", gender="male", speaker_id=66, description="离线神经网络男声，沉稳可靠"),
    VoiceProfile(id="sherpa:aishell3:99", name="磁性男声 · 朗轩", engine="sherpa_tts", language="zh-CN", gender="male", speaker_id=99, description="离线神经网络男声，播音质感"),
    VoiceProfile(id="sherpa:aishell3:128", name="元气少女 · 乐瑶", engine="sherpa_tts", language="zh-CN", gender="female", speaker_id=128, description="离线神经网络女声，活泼明快"),
    VoiceProfile(id="sherpa:aishell3:150", name="温润男声 · 清和", engine="sherpa_tts", language="zh-CN", gender="male", speaker_id=150, description="离线神经网络男声，娓娓道来"),
]


class OfflineTtsEngine:
    """Pure-offline multi-voice TTS supporting Sherpa-ONNX VITS and Windows SAPI5."""

    def __init__(self, model_manager: ModelManager):
        self.model_manager = model_manager
        self._sherpa_tts = None
        self._sherpa_ready = False
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._sapi_voices_cache: Optional[List[VoiceProfile]] = None
        self._say_proc: Optional[subprocess.Popen] = None

    @property
    def sherpa_ready(self) -> bool:
        return self._sherpa_ready

    def configure(self, tts_cfg: TtsConfig) -> None:
        self._init_sherpa_if_available()

    def _init_sherpa_if_available(self) -> bool:
        model_dir = self.model_manager.get_model_dir("tts-aishell3")
        if not model_dir:
            self._sherpa_tts = None
            self._sherpa_ready = False
            return False

        try:
            import sherpa_onnx

            tts_config = sherpa_onnx.OfflineTtsConfig(
                model=sherpa_onnx.OfflineTtsModelConfig(
                    vits=sherpa_onnx.OfflineTtsVitsModelConfig(
                        model=str(model_dir / "model.onnx"),
                        lexicon=str(model_dir / "lexicon.txt"),
                        tokens=str(model_dir / "tokens.txt"),
                    ),
                    provider="cpu",
                    num_threads=2,
                ),
                rule_fsts="",
                max_num_sentences=2,
            )
            if tts_config.validate():
                self._sherpa_tts = sherpa_onnx.OfflineTts(tts_config)
                self._sherpa_ready = True
                logger.info("Sherpa-ONNX AISHELL3 multi-voice TTS ready")
                return True
        except Exception as exc:
            logger.warning("Could not load Sherpa-ONNX TTS: %s", exc)
        self._sherpa_tts = None
        self._sherpa_ready = False
        return False

    def list_voices(self) -> List[VoiceProfile]:
        voices: List[VoiceProfile] = []
        if self._sherpa_ready:
            voices.extend(AISHELL3_PRESETS)

        if sys.platform == "darwin":
            voices.extend(self._discover_macos_voices())
        else:
            voices.extend(self._discover_sapi_voices())

        if not voices:
            voices.append(
                VoiceProfile(
                    id="macos:default" if sys.platform == "darwin" else "sapi:default",
                    name="macOS 系统默认离线音色" if sys.platform == "darwin" else "Windows 系统默认离线音色",
                    engine="macos_say" if sys.platform == "darwin" else "windows_sapi",
                    language="zh-CN",
                    gender="unknown",
                    description="系统自带本地离线语音",
                )
            )
        return voices

    def _discover_macos_voices(self) -> List[VoiceProfile]:
        if self._sapi_voices_cache is not None:
            return self._sapi_voices_cache
        found: List[VoiceProfile] = []
        try:
            out = subprocess.check_output(["say", "-v", "?"], text=True, timeout=5)
            for line in out.splitlines():
                parts = line.split()
                if len(parts) < 2:
                    continue
                name = parts[0]
                locale = ""
                for tok in parts[1:4]:
                    if "_" in tok and len(tok) <= 8:
                        locale = tok
                        break
                if locale and not (locale.startswith("zh") or locale.startswith("en")):
                    continue
                found.append(
                    VoiceProfile(
                        id=f"macos:{name}",
                        name=f"macOS 离线 · {name} ({locale or 'system'})",
                        engine="macos_say",
                        language=locale.replace("_", "-") if locale else "zh-CN",
                        gender="unknown",
                        description="macOS 原生离线语音，零下载即开即用",
                    )
                )
        except Exception as exc:
            logger.warning("Failed to enumerate macOS say voices: %s", exc)
        self._sapi_voices_cache = found[:24]
        return self._sapi_voices_cache

    def _discover_sapi_voices(self) -> List[VoiceProfile]:
        if self._sapi_voices_cache is not None:
            return self._sapi_voices_cache
        found: List[VoiceProfile] = []
        try:
            import pyttsx3

            engine = pyttsx3.init()
            raw_voices = engine.getProperty("voices") or []
            for idx, v in enumerate(raw_voices):
                v_name = getattr(v, "name", f"System Voice {idx}")
                v_id = getattr(v, "id", str(idx))
                lower = v_name.lower()
                lang = "zh-CN" if ("chinese" in lower or "huihui" in lower or "yaoyao" in lower or "kangkang" in lower or "zh" in lower) else "en-US"
                gender = "female" if any(k in lower for k in ["huihui", "yaoyao", "zira", "female", "xiaoxiao"]) else ("male" if any(k in lower for k in ["kangkang", "david", "male", "yunxi"]) else "unknown")
                found.append(
                    VoiceProfile(
                        id=f"sapi:{v_id}",
                        name=f"Windows 离线 · {v_name}",
                        engine="windows_sapi",
                        language=lang,
                        gender=gender,
                        description="Windows 本地 SAPI5 离线音色，零下载即开即用",
                    )
                )
            try:
                engine.stop()
            except Exception:
                pass
        except Exception as exc:
            logger.warning("Failed to enumerate Windows SAPI voices: %s", exc)

        self._sapi_voices_cache = found
        return found

    def stop(self) -> None:
        self._stop_event.set()
        if self._say_proc is not None and self._say_proc.poll() is None:
            try:
                self._say_proc.terminate()
            except Exception:
                pass
        try:
            import sounddevice as sd

            sd.stop()
        except Exception:
            pass

    def speak(self, text: str, tts_cfg: TtsConfig, voice_id_override: Optional[str] = None, speed_override: Optional[float] = None) -> None:
        clean = text.strip()
        if not clean:
            return

        voice_id = voice_id_override or tts_cfg.voice_id
        speed = speed_override if speed_override is not None else tts_cfg.speed

        with self._lock:
            self._stop_event.clear()
            sentences = split_sentences_for_streaming(clean)
            for sent in sentences:
                if self._stop_event.is_set():
                    break
                if voice_id.startswith("sherpa:aishell3:") and self._sherpa_ready and self._sherpa_tts is not None:
                    try:
                        sid = int(voice_id.split(":")[-1])
                    except ValueError:
                        sid = 0
                    self._speak_sherpa(sent, sid, speed, tts_cfg.volume)
                elif sys.platform == "darwin":
                    self._speak_macos(sent, voice_id, speed)
                else:
                    self._speak_sapi(sent, voice_id, speed, tts_cfg.volume)

    def _speak_macos(self, text: str, voice_id: str, speed: float) -> None:
        try:
            cmd = ["say", "-r", str(max(100, min(320, int(190 * speed))))]
            if voice_id.startswith("macos:") and voice_id != "macos:default":
                cmd.extend(["-v", voice_id[len("macos:"):]])
            cmd.append(text)
            self._say_proc = subprocess.Popen(cmd)
            self._say_proc.wait()
        except Exception as exc:
            logger.error("macOS say TTS failed: %s", exc)
        finally:
            self._say_proc = None

    def _speak_sherpa(self, text: str, speaker_id: int, speed: float, volume: float) -> None:
        try:
            import sounddevice as sd

            audio = self._sherpa_tts.generate(text, sid=speaker_id, speed=speed)
            if self._stop_event.is_set():
                return
            samples = np.array(audio.samples, dtype=np.float32) * float(volume)
            sd.play(samples, samplerate=audio.sample_rate)
            sd.wait()
        except Exception as exc:
            logger.warning("Sherpa-ONNX TTS playback failed, falling back to SAPI: %s", exc)
            self._speak_sapi(text, "sapi:default", speed, volume)

    def _speak_sapi(self, text: str, voice_id: str, speed: float, volume: float) -> None:
        # Use native Windows SAPI5 SpVoice with SVSFlagsAsync + 50ms stop_event polling
        # so Barge-in / stop() silences speech within ~50ms instead of blocking until sentence end.
        if sys.platform == "win32":
            try:
                import pythoncom
                import win32com.client

                pythoncom.CoInitialize()
                try:
                    speaker = win32com.client.Dispatch("SAPI.SpVoice")
                    if voice_id.startswith("sapi:") and voice_id != "sapi:default":
                        raw_id = voice_id[len("sapi:"):]
                        voices = speaker.GetVoices()
                        for i in range(voices.Count):
                            v = voices.Item(i)
                            if v.Id == raw_id:
                                speaker.Voice = v
                                break
                    # SAPI Rate is -10..10 (0 is default)
                    sapi_rate = max(-6, min(6, int(round((speed - 1.0) * 8))))
                    speaker.Rate = sapi_rate
                    speaker.Volume = max(10, min(100, int(volume * 100)))

                    # SVSFlagsAsync = 1, SVSFPurgeBeforeSpeak = 2
                    speaker.Speak(text, 1 | 2)
                    while not speaker.WaitUntilDone(50):
                        if self._stop_event.is_set():
                            speaker.Speak("", 1 | 2)  # Instant purge & silence
                            break
                    return
                finally:
                    pythoncom.CoUninitialize()
            except Exception as exc:
                logger.warning("Direct SAPI5 async speak failed, falling back to pyttsx3: %s", exc)

        try:
            import pyttsx3

            engine = pyttsx3.init()
            if voice_id.startswith("sapi:") and voice_id != "sapi:default":
                raw_id = voice_id[len("sapi:"):]
                try:
                    engine.setProperty("voice", raw_id)
                except Exception:
                    pass
            base_rate = 185
            engine.setProperty("rate", max(90, min(320, int(base_rate * speed))))
            engine.setProperty("volume", max(0.1, min(1.0, float(volume))))
            engine.say(text)
            engine.runAndWait()
            engine.stop()
        except Exception as exc:
            logger.error("Windows SAPI TTS failed: %s", exc)
