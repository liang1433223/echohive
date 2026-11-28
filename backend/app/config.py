from __future__ import annotations

import json
import os
from pathlib import Path
from threading import RLock

from .models import AppConfig

APP_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("ECHOHIVE_DATA_DIR", str(APP_ROOT / "data")))
MODELS_DIR = DATA_DIR / "models"
CONFIG_PATH = DATA_DIR / "config.json"
DB_PATH = DATA_DIR / "memory.db"


class ConfigManager:
    def __init__(self, path: Path = CONFIG_PATH):
        self.path = path
        self._lock = RLock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        MODELS_DIR.mkdir(parents=True, exist_ok=True)
        self._config = self._load()

    def _load(self) -> AppConfig:
        if self.path.exists():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                cfg = AppConfig.model_validate(raw)
                return cfg
            except Exception:
                pass
        cfg = AppConfig()
        if not cfg.workers.default_workspace:
            cfg.workers.default_workspace = str(APP_ROOT.parent)
        self._save_unlocked(cfg)
        return cfg

    def _save_unlocked(self, cfg: AppConfig) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            cfg.model_dump_json(indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    def get(self) -> AppConfig:
        with self._lock:
            return self._config.model_copy(deep=True)

    def update(self, new_cfg: AppConfig) -> AppConfig:
        with self._lock:
            self._config = new_cfg.model_copy(deep=True)
            self._save_unlocked(self._config)
            return self._config.model_copy(deep=True)

    def patch(self, partial: dict) -> AppConfig:
        with self._lock:
            merged = self._config.model_dump()
            _deep_merge(merged, partial)
            self._config = AppConfig.model_validate(merged)
            self._save_unlocked(self._config)
            return self._config.model_copy(deep=True)


def _deep_merge(base: dict, updates: dict) -> None:
    for k, v in updates.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _deep_merge(base[k], v)
        else:
            base[k] = v
