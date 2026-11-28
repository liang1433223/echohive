from __future__ import annotations

import logging
import tempfile
import time
from pathlib import Path
from typing import List, Optional

import numpy as np

from ..models import WakeConfig, WakeWordEntry
from ..models_manager import ModelManager

logger = logging.getLogger(__name__)


def phrase_to_sherpa_zh_tokens(phrase: str) -> str:
    """Convert a Chinese phrase into sherpa-onnx wenetspeech KWS token sequence.

    Example: '小灵小灵' -> 'x iǎo l íng x iǎo l íng'
    """
    try:
        from pypinyin import Style, pinyin
    except ImportError:
        return " ".join(list(phrase.strip()))

    tokens: List[str] = []
    for ch in phrase.strip():
        if not ch.strip():
            continue
        if "\u4e00" <= ch <= "\u9fff":
            init_list = pinyin(ch, style=Style.INITIALS, strict=False)
            final_list = pinyin(ch, style=Style.FINALS_TONE, strict=False)
            init = init_list[0][0] if init_list and init_list[0] else ""
            final = final_list[0][0] if final_list and final_list[0] else ""
            if init:
                tokens.append(init)
            if final:
                tokens.append(final)
        else:
            tokens.append(ch.upper())
    return " ".join(tokens)


def _load_valid_tokens(tokens_path: Optional[Path]) -> Optional[set]:
    if not tokens_path or not tokens_path.exists():
        return None
    vocab = set()
    for line in tokens_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        parts = line.strip().split()
        if parts:
            vocab.add(parts[0])
    return vocab


def build_keywords_file_content(
    entries: List[WakeWordEntry],
    tokens_path: Optional[Path] = None,
) -> str:
    vocab = _load_valid_tokens(tokens_path)
    lines: List[str] = []
    for kw in entries:
        if not kw.enabled or not kw.phrase.strip():
            continue
        token_str = kw.tokens.strip() if kw.tokens.strip() else phrase_to_sherpa_zh_tokens(kw.phrase)
        if not token_str:
            continue
        toks = token_str.split()
        if vocab is not None and any(t not in vocab for t in toks):
            logger.warning("Skipping wake word '%s' because some tokens are not in model tokens.txt: %s", kw.phrase, toks)
            continue
        safe_label = kw.phrase.strip().replace(" ", "_")
        line = (
            f"{' '.join(toks)} :{kw.boosting_score:.2f} #{kw.trigger_threshold:.2f} @{safe_label}"
        )
        lines.append(line)
    return "\n".join(lines) + ("\n" if lines else "")


class WakeWordEngine:
    """Pure-offline customizable wake word detector powered by Sherpa-ONNX KWS."""

    def __init__(self, model_manager: ModelManager):
        self.model_manager = model_manager
        self._spotter = None
        self._stream = None
        self._keywords_file: Optional[Path] = None
        self._last_trigger_ts: float = 0.0
        self._cooldown_sec: float = 2.0
        self._active_keywords: List[WakeWordEntry] = []
        self._ready: bool = False
        self._status_message: str = "未加载离线唤醒词模型"

    @property
    def is_ready(self) -> bool:
        return self._ready

    @property
    def status_message(self) -> str:
        return self._status_message

    def configure(self, wake_cfg: WakeConfig) -> bool:
        self._cooldown_sec = wake_cfg.cooldown_sec
        self._active_keywords = [k for k in wake_cfg.keywords if k.enabled]
        self._spotter = None
        self._stream = None
        self._ready = False

        if not wake_cfg.enabled:
            self._status_message = "唤醒词监听已关闭"
            return False

        model_dir = self.model_manager.get_model_dir("kws-zh")
        if not model_dir:
            self._status_message = "请先在语音设置中下载离线唤醒词模型 (kws-zh)，或使用快捷键/按钮唤醒"
            return False

        try:
            import sherpa_onnx
        except ImportError:
            self._status_message = "未安装 sherpa-onnx 库"
            return False

        kw_content = build_keywords_file_content(self._active_keywords, tokens_path=model_dir / "tokens.txt")
        if not kw_content.strip():
            self._status_message = "未配置启用的唤醒词"
            return False

        try:
            kw_path = Path(tempfile.gettempdir()) / "echohive_keywords.txt"
            kw_path.write_text(kw_content, encoding="utf-8")
            self._keywords_file = kw_path

            self._spotter = sherpa_onnx.KeywordSpotter(
                tokens=str(model_dir / "tokens.txt"),
                encoder=str(model_dir / "encoder-epoch-12-avg-2-chunk-16-left-64.int8.onnx"),
                decoder=str(model_dir / "decoder-epoch-12-avg-2-chunk-16-left-64.onnx"),
                joiner=str(model_dir / "joiner-epoch-12-avg-2-chunk-16-left-64.int8.onnx"),
                num_threads=2,
                keywords_file=str(kw_path),
                provider="cpu",
            )
            self._stream = self._spotter.create_stream()
            self._ready = True
            self._status_message = f"离线唤醒就绪（{len(self._active_keywords)} 个唤醒词）"
            logger.info("WakeWordEngine ready with keywords: %s", [k.phrase for k in self._active_keywords])
            return True
        except Exception as exc:
            logger.exception("Failed to initialize Sherpa-ONNX KeywordSpotter")
            self._status_message = f"唤醒词引擎初始化失败: {exc}"
            self._ready = False
            return False

    def accept_audio(self, samples: np.ndarray, sample_rate: int = 16000) -> Optional[str]:
        """Feed 16kHz float32 PCM samples. Returns matched wake word phrase if triggered."""
        if not self._ready or self._spotter is None or self._stream is None:
            return None

        now = time.monotonic()
        if now - self._last_trigger_ts < self._cooldown_sec:
            return None

        self._stream.accept_waveform(sample_rate, samples.tolist())
        while self._spotter.is_ready(self._stream):
            self._spotter.decode_stream(self._stream)
            result = self._spotter.get_result(self._stream)
            if result:
                self._spotter.reset_stream(self._stream)
                self._last_trigger_ts = now
                return str(result).strip()
        return None

    def match_text_fallback(self, transcript: str) -> Optional[str]:
        """Fallback matching when using ASR-based wake detection or testing."""
        clean = transcript.strip().lower()
        for kw in self._active_keywords:
            if kw.phrase.strip().lower() in clean:
                return kw.phrase
        return None
