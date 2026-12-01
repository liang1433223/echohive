from __future__ import annotations

import asyncio
import json
import logging
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable, Coroutine, Dict, Optional, Tuple

import httpx

from .config import APP_ROOT

logger = logging.getLogger(__name__)

GITHUB_REPO = os.environ.get("ECHOHIVE_GITHUB_REPO", "liang1433223/echohive")
ProgressCb = Callable[[Dict[str, Any]], Coroutine[Any, Any, None]]


def _parse_version(v: str) -> Tuple[int, ...]:
    clean = v.strip().lstrip("vV")
    nums = []
    for part in clean.split("."):
        digits = "".join(ch for ch in part if ch.isdigit())
        nums.append(int(digits) if digits else 0)
    return tuple(nums)


def get_current_version() -> str:
    env_ver = os.environ.get("ECHOHIVE_VERSION", "").strip()
    if env_ver:
        return env_ver
    pkg = APP_ROOT.parent / "desktop" / "package.json"
    if pkg.exists():
        try:
            data = json.loads(pkg.read_text(encoding="utf-8"))
            if data.get("version"):
                return str(data["version"])
        except Exception:
            pass
    return "1.3.0"


def is_git_workspace() -> bool:
    return (APP_ROOT.parent / ".git").exists()


class AppUpdater:
    def __init__(self, on_progress: Optional[ProgressCb] = None):
        self.on_progress = on_progress
        self._busy = False
        self._last_check: Optional[Dict[str, Any]] = None

    async def _emit(self, status: str, message: str, progress: float = 0.0, done: bool = False, error: str = "") -> None:
        if self.on_progress:
            await self.on_progress(
                {
                    "status": status,
                    "message": message,
                    "progress": round(progress, 3),
                    "done": done,
                    "error": error,
                }
            )

    async def check_for_updates(self) -> Dict[str, Any]:
        current = get_current_version()
        git_mode = is_git_workspace()
        commits_behind = 0

        if git_mode:
            try:
                proc = await asyncio.create_subprocess_exec(
                    "git",
                    "fetch",
                    "origin",
                    "main",
                    cwd=str(APP_ROOT.parent),
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )
                await asyncio.wait_for(proc.communicate(), timeout=15.0)
                p2 = await asyncio.create_subprocess_exec(
                    "git",
                    "rev-list",
                    "--count",
                    "HEAD..origin/main",
                    cwd=str(APP_ROOT.parent),
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )
                out, _ = await asyncio.wait_for(p2.communicate(), timeout=8.0)
                commits_behind = int((out.decode("utf-8", errors="ignore").strip() or "0"))
            except Exception as exc:
                logger.warning("git fetch check failed: %s", exc)

        latest_version = current
        release_notes = ""
        release_url = f"https://github.com/{GITHUB_REPO}/releases"
        asset_name = ""
        asset_url = ""
        asset_size_mb = 0.0

        try:
            async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
                resp = await client.get(
                    f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest",
                    headers={"Accept": "application/vnd.github+json", "User-Agent": "EchoHive-Updater"},
                )
                if resp.status_code == 200:
                    data = resp.json()
                    latest_version = str(data.get("tag_name") or current).lstrip("vV")
                    release_notes = str(data.get("body") or "")[:600]
                    release_url = str(data.get("html_url") or release_url)
                    assets = data.get("assets") or []
                    chosen = self._pick_platform_asset(assets)
                    if chosen:
                        asset_name = str(chosen.get("name") or "")
                        asset_url = str(chosen.get("browser_download_url") or "")
                        asset_size_mb = round(float(chosen.get("size") or 0) / (1024 * 1024), 1)
        except Exception as exc:
            logger.warning("GitHub latest release check failed: %s", exc)
            if not git_mode:
                return {
                    "ok": False,
                    "current_version": current,
                    "latest_version": current,
                    "has_update": False,
                    "mode": "release",
                    "error": f"连接 GitHub 检查更新失败: {exc}",
                }

        has_release_update = _parse_version(latest_version) > _parse_version(current)
        has_update = (commits_behind > 0) or has_release_update

        result = {
            "ok": True,
            "current_version": current,
            "latest_version": latest_version,
            "has_update": has_update,
            "mode": "git" if git_mode else "release",
            "commits_behind": commits_behind,
            "release_notes": release_notes,
            "release_url": release_url,
            "asset_name": asset_name,
            "asset_url": asset_url,
            "asset_size_mb": asset_size_mb,
            "error": "",
        }
        self._last_check = result
        return result

    @staticmethod
    def _pick_platform_asset(assets: list) -> Optional[dict]:
        if sys.platform == "win32":
            # Prefer NSIS Setup installer, fallback to portable exe
            for a in assets:
                name = str(a.get("name") or "").lower()
                if name.endswith(".exe") and "setup" in name:
                    return a
            for a in assets:
                name = str(a.get("name") or "").lower()
                if name.endswith(".exe"):
                    return a
        elif sys.platform == "darwin":
            for a in assets:
                name = str(a.get("name") or "").lower()
                if name.endswith(".dmg"):
                    return a
            for a in assets:
                name = str(a.get("name") or "").lower()
                if name.endswith(".zip"):
                    return a
        return assets[0] if assets else None

    async def apply_update(self) -> Dict[str, Any]:
        if self._busy:
            return {"ok": False, "error": "正在执行更新，请稍候..."}
        self._busy = True
        try:
            info = self._last_check or await self.check_for_updates()
            if info.get("mode") == "git":
                return await self._apply_git_update()
            return await self._apply_release_update(info)
        finally:
            self._busy = False

    async def _apply_git_update(self) -> Dict[str, Any]:
        root = str(APP_ROOT.parent)
        await self._emit("pulling", "正在从 GitHub 拉取最新代码 (git pull)...", 0.25)
        proc = await asyncio.create_subprocess_exec(
            "git",
            "pull",
            "--ff-only",
            "origin",
            "main",
            cwd=root,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        out, _ = await proc.communicate()
        text = out.decode("utf-8", errors="replace").strip()
        if proc.returncode != 0:
            await self._emit("error", f"拉取失败: {text[:160]}", 0.0, done=True, error=text[:200])
            return {"ok": False, "error": text[:200]}

        await self._emit("building", "代码已更新，正在重新构建桌面前端...", 0.65)
        desktop_dir = str(APP_ROOT.parent / "desktop")
        npm_cmd = "npm.cmd" if sys.platform == "win32" else "npm"
        bproc = await asyncio.create_subprocess_exec(
            npm_cmd,
            "run",
            "build",
            cwd=desktop_dir,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        bout, _ = await bproc.communicate()
        if bproc.returncode != 0:
            btext = bout.decode("utf-8", errors="replace")[-200:]
            await self._emit("error", f"前端构建失败: {btext}", 0.0, done=True, error=btext)
            return {"ok": False, "error": btext}

        await self._emit("done", "GitHub 源码更新并构建完成！请重启应用生效。", 1.0, done=True)
        return {"ok": True, "message": "更新并构建完成，请重启应用生效。", "restart_required": True}

    async def _apply_release_update(self, info: Dict[str, Any]) -> Dict[str, Any]:
        url = info.get("asset_url", "")
        name = info.get("asset_name", "EchoHive-Update.exe")
        if not url:
            msg = "未在最新 Release 中找到适合当前系统的安装包。"
            await self._emit("error", msg, 0.0, done=True, error=msg)
            return {"ok": False, "error": msg}

        dest = Path(tempfile.gettempdir()) / name
        await self._emit("downloading", f"正在从 GitHub 下载 {name}...", 0.05)
        try:
            async with httpx.AsyncClient(follow_redirects=True, timeout=None) as client:
                async with client.stream("GET", url) as resp:
                    resp.raise_for_status()
                    total = int(resp.headers.get("content-length") or 0)
                    got = 0
                    last_pct = 0.0
                    with dest.open("wb") as f:
                        async for chunk in resp.aiter_bytes(chunk_size=131072):
                            f.write(chunk)
                            got += len(chunk)
                            if total > 0:
                                pct = min(0.95, got / total * 0.95)
                                if pct - last_pct >= 0.04:
                                    last_pct = pct
                                    await self._emit(
                                        "downloading",
                                        f"正在下载 {name} ({int(pct * 100)}%)...",
                                        pct,
                                    )

            await self._emit("launching", "下载完成，正在启动新版安装程序...", 0.98)
            if sys.platform == "win32":
                os.startfile(str(dest))  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(dest)])
            else:
                subprocess.Popen(["xdg-open", str(dest)])

            await self._emit("done", f"已启动新版安装程序 ({name})，按提示完成覆盖安装即可！", 1.0, done=True)
            return {"ok": True, "message": f"已启动 {name}", "installer_path": str(dest)}
        except Exception as exc:
            await self._emit("error", f"下载更新失败: {exc}", 0.0, done=True, error=str(exc))
            return {"ok": False, "error": str(exc)}
