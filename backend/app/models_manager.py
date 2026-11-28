from __future__ import annotations

import asyncio
import shutil
import tarfile
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Optional

import httpx

from .config import APP_ROOT, MODELS_DIR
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
        self._fallback_dirs: List[Path] = [
            APP_ROOT / "data" / "models",
        ]
        self._downloading: Dict[str, float] = {}
        self._errors: Dict[str, str] = {}
        self._tasks: Dict[str, asyncio.Task] = {}

    def get_model_dir(self, model_id: str) -> Optional[Path]:
        spec = MODEL_CATALOG.get(model_id)
        if not spec:
            return None
        for root in [self.models_dir, *self._fallback_dirs]:
            path = root / spec.dir_name
            if self._is_installed(spec, path):
                return path
        return None

    def _is_installed(self, spec: ModelSpec, path: Path) -> bool:
        if not path.is_dir():
            return False
        return all((path / f).exists() for f in spec.required_files)

    def list_status(self) -> List[ModelArtifactStatus]:
        return [self._status_for(spec) for spec in MODEL_CATALOG.values()]

    def _status_for(self, spec: ModelSpec) -> ModelArtifactStatus:
        found_dir = self.get_model_dir(spec.id)
        installed = found_dir is not None
        return ModelArtifactStatus(
            id=spec.id,
            name=spec.name,
            category=spec.category,
            installed=installed,
            downloading=spec.id in self._downloading,
            progress=self._downloading.get(spec.id, 1.0 if installed else 0.0),
            size_mb=spec.size_mb,
            description=spec.description,
            local_path=str(found_dir) if found_dir else "",
            error=self._errors.get(spec.id, ""),
        )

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

            await asyncio.to_thread(self.import_from_path, spec.id, archive_path)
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

    def import_from_path(self, model_id: str, source_path: Path) -> ModelArtifactStatus:
        """Import a model from a local folder or archive (.tar.bz2 / .tar.gz / .tgz / .zip)."""
        spec = MODEL_CATALOG.get(model_id)
        if not spec:
            raise ValueError(f"未知模型 ID: {model_id}")

        src = Path(source_path).expanduser().resolve()
        if not src.exists():
            raise FileNotFoundError(f"找不到路径: {src}")

        target = self.models_dir / spec.dir_name
        self._errors.pop(model_id, None)

        with tempfile.TemporaryDirectory(prefix="echohive_import_") as tmp:
            tmp_dir = Path(tmp)
            if src.is_dir():
                candidate = self._locate_model_root(spec, src)
                if not candidate:
                    missing = [f for f in spec.required_files if not (src / f).exists()]
                    raise ValueError(f"目录缺少必要模型文件: {', '.join(missing)}")
                if candidate.resolve() != target.resolve():
                    if target.exists():
                        shutil.rmtree(target, ignore_errors=True)
                    shutil.copytree(candidate, target)
            else:
                self._extract_any_archive(src, tmp_dir)
                candidate = self._locate_model_root(spec, tmp_dir)
                if not candidate:
                    raise ValueError(
                        f"压缩包中未找到完整的 {spec.id} 模型文件（需要: {', '.join(spec.required_files)}）"
                    )
                if target.exists():
                    shutil.rmtree(target, ignore_errors=True)
                shutil.copytree(candidate, target)

        return self._status_for(spec)

    def _locate_model_root(self, spec: ModelSpec, search_root: Path) -> Optional[Path]:
        if self._is_installed(spec, search_root):
            return search_root
        for sub in search_root.rglob("*"):
            if sub.is_dir() and self._is_installed(spec, sub):
                return sub
        return None

    @staticmethod
    def _extract_any_archive(archive_path: Path, dest_dir: Path) -> None:
        name = archive_path.name.lower()
        if name.endswith(".zip"):
            with zipfile.ZipFile(archive_path, "r") as zf:
                zf.extractall(path=dest_dir)
        elif name.endswith((".tar.bz2", ".tbz2", ".tar.gz", ".tgz", ".tar.xz", ".tar")):
            with tarfile.open(archive_path, "r:*") as tar:
                tar.extractall(path=dest_dir)
        else:
            raise ValueError("仅支持 .tar.bz2 / .tar.gz / .tgz / .zip 压缩包或已解压的模型文件夹")

    def delete_model(self, model_id: str) -> bool:
        spec = MODEL_CATALOG.get(model_id)
        if not spec:
            return False
        removed = False
        for root in [self.models_dir, *self._fallback_dirs]:
            target = root / spec.dir_name
            if target.exists():
                shutil.rmtree(target, ignore_errors=True)
                removed = True
        return removed
