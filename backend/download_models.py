from __future__ import annotations

import os
import shutil
import sys
import tarfile
from pathlib import Path

import httpx

from app.models_manager import MODEL_CATALOG

DEST_DIRS = [
    Path(__file__).resolve().parent / "data" / "models",
]
appdata = os.environ.get("APPDATA")
if appdata:
    DEST_DIRS.append(Path(appdata) / "echohive-desktop" / "data" / "models")
    DEST_DIRS.append(Path(appdata) / "EchoHive" / "data" / "models")
elif sys.platform == "darwin":
    app_support = Path.home() / "Library" / "Application Support"
    DEST_DIRS.append(app_support / "echohive-desktop" / "data" / "models")
    DEST_DIRS.append(app_support / "EchoHive" / "data" / "models")


def download_all() -> None:
    primary = DEST_DIRS[0]
    primary.mkdir(parents=True, exist_ok=True)

    for mid in ("kws-zh", "tts-aishell3", "asr-sensevoice"):
        spec = MODEL_CATALOG[mid]
        target = primary / spec.dir_name
        if target.is_dir() and all((target / f).exists() for f in spec.required_files):
            print(f"[SKIP] {mid} already ready at {target}", flush=True)
        else:
            archive = primary / f"{spec.dir_name}.tar.bz2"
            print(f"[DOWNLOAD] {mid} ({spec.size_mb} MB) ...", flush=True)
            with httpx.Client(follow_redirects=True, timeout=None) as client:
                with client.stream("GET", spec.url) as resp:
                    resp.raise_for_status()
                    with archive.open("wb") as f:
                        for chunk in resp.iter_bytes(chunk_size=262144):
                            f.write(chunk)
            print(f"[EXTRACT] {mid} ...", flush=True)
            with tarfile.open(archive, "r:bz2") as tar:
                tar.extractall(primary)
            archive.unlink(missing_ok=True)
            print(f"[DONE] {mid} -> {target}", flush=True)

        # Sync to packaged Electron userData directories so EchoHive.exe detects them immediately
        for extra_root in DEST_DIRS[1:]:
            extra_root.mkdir(parents=True, exist_ok=True)
            extra_target = extra_root / spec.dir_name
            if not (extra_target.is_dir() and all((extra_target / f).exists() for f in spec.required_files)):
                if extra_target.exists():
                    shutil.rmtree(extra_target, ignore_errors=True)
                shutil.copytree(target, extra_target)
                print(f"[SYNC] {mid} -> {extra_target}", flush=True)


if __name__ == "__main__":
    download_all()
