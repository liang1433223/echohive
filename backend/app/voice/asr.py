from __future__ import annotations

import logging
from typing import Optional

import numpy as np

from ..models import AsrConfig
from ..models_manager import ModelManager

logger = logging.getLogger(__name__)


class OfflineAsrEngine:
    """Pure-offline ASR powered by Sherpa-ONNX SenseVoice."""

    def __init__(self, model_manager: ModelManager):
        self.model_manager = model_manager
        self._recognizer = None
        self._ready: bool = False
        self._status_message: str = "未加载离线语音识别模型"
        self._language: str = "auto"

    @property
    def is_ready(self) -> bool:
        return self._ready

    @property
    def status_message(self) -> str:
        return self._status_message

    def configure(self, asr_cfg: AsrConfig) -> bool:
        self._language = asr_cfg.language
        self._recognizer = None
        self._ready = False

        model_dir = self.model_manager.get_model_dir("asr-sensevoice")
        if not model_dir:
            self._status_message = "请先在语音设置中下载离线语音识别模型 (asr-sensevoice)"
            return False

        try:
            import sherpa_onnx
        except ImportError:
            self._status_message = "未安装 sherpa-onnx 库"
            return False

        try:
            self._recognizer = sherpa_onnx.OfflineRecognizer.from_sense_voice(
                model=str(model_dir / "model.int8.onnx"),
                tokens=str(model_dir / "tokens.txt"),
                num_threads=4,
                use_itn=True,
                language=asr_cfg.language if asr_cfg.language != "auto" else "",
                provider="cpu",
            )
            self._ready = True
            self._status_message = "SenseVoice 离线语音识别就绪"
            logger.info("OfflineAsrEngine ready (SenseVoice)")
            return True
        except Exception as exc:
            logger.exception("Failed to initialize OfflineAsrEngine")
            self._status_message = f"离线语音识别初始化失败: {exc}"
            self._ready = False
            return False

    def transcribe(self, samples: np.ndarray, sample_rate: int = 16000) -> str:
        if not self._ready or self._recognizer is None:
            return ""
        if samples.size == 0:
            return ""
        stream = self._recognizer.create_stream()
        stream.accept_waveform(sample_rate, samples.astype(np.float32).tolist())
        self._recognizer.decode_stream(stream)
        text = (stream.result.text or "").strip()
        return text
