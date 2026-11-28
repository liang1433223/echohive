from __future__ import annotations

import asyncio
import shutil
import tarfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Optional

import httpx

from .config import MODELS_DIR
from .models import ModelArtifactStatus


@dataclass
class ModelSpec:
    id: str
    name: str
    category: str  # kws | asr | tts
    dir_name: str
    url: str
    size_mb: int
    description: str
    required_files: List[str]


MODEL_CATALOG: Dict[str, ModelSpec] = {
    "kws-zh": ModelSpec(
        id="kws-zh",
        name="Sherpa-ONNX 中文自定义唤醒词 (WenetSpeech 3.3M)",
        category="kws",
        dir_name="sherpa-onnx-kws-zipformer-wenetspeech-3.3M-2024-01-01",
        url="https://github.com/k2-fsa/sherpa-onnx/releases/download/kws-models/sherpa-onnx-kws-zipformer-wenetspeech-3.3M-2024-01-01.tar.bz2",
        size_mb=12,
        description="超轻量纯离线自定义唤醒词模型，支持任意中文唤醒词即时生效，无需重新训练。",
        required_files=[
            "encoder-epoch-12-avg-2-chunk-16-left-64.int8.onnx",
            "decoder-epoch-12-avg-2-chunk-16-left-64.onnx",
            "joiner-epoch-12-avg-2-chunk-16-left-64.int8.onnx",
            "tokens.txt",
        ],
    ),
    "asr-sensevoice": ModelSpec(
        id="asr-sensevoice",
        name="Sherpa-ONNX SenseVoice 多语种离线语音识别",
        category="asr",
        dir_name="sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17",
        url="https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17.tar.bz2",
        size_mb=228,
        description="高精度纯离线语音识别模型，支持中文、英文、粤语、日韩语，CPU 极速推理。",
        required_files=["model.int8.onnx", "tokens.txt"],
    ),
    "tts-aishell3": ModelSpec(
        id="tts-aishell3",
        name="Sherpa-ONNX AISHELL3 中文多音色离线合成 (174种音色)",
        category="tts",
        dir_name="vits-icefall-zh-aishell3",
        url="https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/vits-icefall-zh-aishell3.tar.bz2",
        size_mb=35,
        description="轻量级纯离线中文神经网络语音合成模型，内置 174 种不同男女音色。",
        required_files=["model.onnx", "tokens.txt", "lexicon.txt"],
    ),
}


class ModelManager:
    def __init__(self, models_dir: Path = MODELS_DIR):
        self.models_dir = models_dir
        self.models_dir.mkdir(parents=True, exist_ok=True)
        self._downloading: Dict[str, float] = {}
        self._errors: Dict[str, str] = {}
        self._tasks: Dict[str, asyncio.Task] = {}

    def get_model_dir(self, model_id: str) -> Optional[Path]:
        spec = MODEL_CATALOG.get(model_id)
        if not spec:
            return None
        path = self.models_dir / spec.dir_name
        if self._is_installed(spec, path):
            return path
        return None

    def _is_installed(self, spec: ModelSpec, path: Path) -> bool:
        if not path.is_dir():
            return False
        return all((path / f).exists() for f in spec.required_files)

    def list_status(self) -> List[ModelArtifactStatus]:
        items: List[ModelArtifactStatus] = []
        for spec in MODEL_CATALOG.values():
            target = self.models_dir / spec.dir_name
            installed = self._is_installed(spec, target)
            items.append(
                ModelArtifactStatus(
                    id=spec.id,
                    name=spec.name,
                    category=spec.category,
                    installed=installed,
                    downloading=spec.id in self._downloading,
                    progress=self._downloading.get(spec.id, 1.0 if installed else 0.0),
                    size_mb=spec.size_mb,
                    description=spec.description,
                    local_path=str(target) if installed else "",
                    error=self._errors.get(spec.id, ""),
                )
            )
        return items

    async def start_download(
        self,
        model_id: str,
        on_progress: Optional[Callable[[ModelArtifactStatus], None]] = None,
        on_complete: Optional[Callable[[str], None]] = None,
    ) -> ModelArtifactStatus:
        spec = MODEL_CATALOG.get(model_id)
        if not spec:
            raise ValueError(f"Unknown model id: {model_id}")

        if model_id in self._tasks and not self._tasks[model_id].done():
            return self._status_for(spec)

        self._errors.pop(model_id, None)
        self._downloading[model_id] = 0.0
        task = asyncio.create_task(self._download_worker(spec, on_progress, on_complete))
        self._tasks[model_id] = task
        return self._status_for(spec)

    def _status_for(self, spec: ModelSpec) -> ModelArtifactStatus:
        target = self.models_dir / spec.dir_name
        installed = self._is_installed(spec, target)
        return ModelArtifactStatus(
            id=spec.id,
            name=spec.name,
            category=spec.category,
            installed=installed,
            downloading=spec.id in self._downloading,
            progress=self._downloading.get(spec.id, 1.0 if installed else 0.0),
            size_mb=spec.size_mb,
            description=spec.description,
            local_path=str(target) if installed else "",
            error=self._errors.get(spec.id, ""),
        )

    async def _download_worker(
        self,
        spec: ModelSpec,
        on_progress: Optional[Callable[[ModelArtifactStatus], None]],
        on_complete: Optional[Callable[[str], None]],
    ) -> None:
        archive_path = self.models_dir / f"{spec.dir_name}.tar.bz2"
        try:
            async with httpx.AsyncClient(follow_redirects=True, timeout=None) as client:
                async with client.stream("GET", spec.url) as resp:
                    resp.raise_for_status()
                    total = int(resp.headers.get("content-length") or 0)
                    downloaded = 0
                    last_reported = -1.0
                    with archive_path.open("wb") as f:
                        async for chunk in resp.aiter_bytes(chunk_size=131072):
                            f.write(chunk)
                            downloaded += len(chunk)
                            if total > 0:
                                pct = min(0.95, downloaded / total * 0.95)
                                self._downloading[spec.id] = pct
                                if on_progress and pct - last_reported >= 0.03:
                                    last_reported = pct
                                    on_progress(self._status_for(spec))

            self._downloading[spec.id] = 0.97
            if on_progress:
                on_progress(self._status_for(spec))

            await asyncio.to_thread(self._extract_archive, archive_path, self.models_dir)
            if archive_path.exists():
                archive_path.unlink(missing_ok=True)
            self._downloading.pop(spec.id, None)
            if on_progress:
                on_progress(self._status_for(spec))
            if on_complete:
                on_complete(spec.id)
        except Exception as exc:
            self._downloading.pop(spec.id, None)
            self._errors[spec.id] = str(exc)
            if archive_path.exists():
                archive_path.unlink(missing_ok=True)
            if on_progress:
                on_progress(self._status_for(spec))

    @staticmethod
    def _extract_archive(archive_path: Path, dest_dir: Path) -> None:
        with tarfile.open(archive_path, "r:bz2") as tar:
            tar.extractall(path=dest_dir)

    def delete_model(self, model_id: str) -> bool:
        spec = MODEL_CATALOG.get(model_id)
        if not spec:
            return False
        target = self.models_dir / spec.dir_name
        if target.exists():
            shutil.rmtree(target, ignore_errors=True)
            return True
        return False
