"""Auto-updater for Arbitrum: Приставы (identical GitHub Releases + SHA-256 architecture to Arbitrum)."""

from __future__ import annotations

import hashlib
import html
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import QApplication

from core.logging_setup import get_logger

logger = get_logger(__name__)

CURRENT_VERSION = "v1.0.1"
GITHUB_REPO = "YNGVLD11/Arbitrum-fssp"
LATEST_RELEASE_WEB_URL = f"https://github.com/{GITHUB_REPO}/releases/latest"
API_URL = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
INSTALLER_ASSET_NAME = "ArbitrumFSSPSetup.exe"


class UpdateVerificationError(RuntimeError):
    """Downloaded installer failed SHA-256 verification."""


def _sha256_of_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _normalize_digest(value: str) -> str:
    if not value:
        return ""
    text = value.strip().lower()
    if text.startswith("sha256:"):
        text = text[len("sha256:") :]
    return text.strip()


def _parse_version_tuple(tag: str) -> tuple[int, ...]:
    nums = re.findall(r"\d+", tag or "")
    return tuple(int(n) for n in nums) if nums else (0,)


def is_newer_version(remote_tag: str, current_tag: str = CURRENT_VERSION) -> bool:
    return _parse_version_tuple(remote_tag) > _parse_version_tuple(current_tag)


class CheckUpdateThread(QThread):
    """Checks GitHub Releases (web redirect first to avoid API rate limits, then REST API for SHA-256)."""

    check_finished = Signal(bool, str, str, str, str)  # has_update, version, notes, url, sha256
    check_failed = Signal(str)

    def run(self) -> None:
        try:
            tag_name = ""
            body = ""
            download_url = ""
            expected_sha = ""

            try:
                req = urllib.request.Request(
                    LATEST_RELEASE_WEB_URL,
                    headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"},
                )
                with urllib.request.urlopen(req, timeout=8) as response:
                    final_url = response.geturl()
                    tag_candidate = final_url.rstrip("/").split("/")[-1].strip()
                    if tag_candidate and tag_candidate not in ("releases", "latest"):
                        tag_name = tag_candidate
                        download_url = (
                            f"https://github.com/{GITHUB_REPO}/releases/download/"
                            f"{tag_name}/{INSTALLER_ASSET_NAME}"
                        )
                        page_html = response.read().decode("utf-8", errors="ignore")
                        m = re.search(r'class="markdown-body[^>]*>(.*?)</div>', page_html, re.DOTALL)
                        if m:
                            clean = re.sub(r"<[^>]+>", "", m.group(1))
                            body = html.unescape(clean).strip()
            except Exception:
                logger.info("Не удалось получить тег релиза через веб-страницу", exc_info=True)

            api_data = {}
            try:
                api_req = urllib.request.Request(API_URL, headers={"User-Agent": "ArbitrumFSSP-App"})
                with urllib.request.urlopen(api_req, timeout=8) as response:
                    if response.status == 200:
                        api_data = json.loads(response.read().decode("utf-8"))
            except Exception:
                logger.info("GitHub API недоступен", exc_info=True)

            if api_data:
                tag_name = (api_data.get("tag_name") or tag_name).strip()
                body = api_data.get("body") or body or "Доступна новая версия программы."
                for asset in api_data.get("assets", []):
                    if (asset.get("name") or "").lower() == INSTALLER_ASSET_NAME.lower():
                        download_url = asset.get("browser_download_url") or download_url
                        expected_sha = _normalize_digest(asset.get("digest") or "")
                        break

            if not tag_name:
                self.check_failed.emit("Не удалось проверить обновления на GitHub.")
                return

            has_update = is_newer_version(tag_name, CURRENT_VERSION)
            self.check_finished.emit(has_update, tag_name, body or "", download_url, expected_sha)
        except Exception as exc:
            self.check_failed.emit(str(exc))


class DownloadUpdateThread(QThread):
    progress = Signal(int)
    download_finished = Signal(str)
    download_failed = Signal(str)

    def __init__(self, url: str, expected_sha256: str = "", parent=None) -> None:
        super().__init__(parent)
        self.url = url
        self.expected_sha256 = _normalize_digest(expected_sha256)

    def run(self) -> None:
        target_path = os.path.join(tempfile.gettempdir(), INSTALLER_ASSET_NAME)
        try:
            req = urllib.request.Request(self.url, headers={"User-Agent": "ArbitrumFSSP-App"})
            with urllib.request.urlopen(req, timeout=60) as resp:
                total = int(resp.headers.get("Content-Length") or 0)
                downloaded = 0
                with open(target_path, "wb") as fh:
                    while True:
                        chunk = resp.read(65536)
                        if not chunk:
                            break
                        fh.write(chunk)
                        downloaded += len(chunk)
                        if total > 0:
                            self.progress.emit(min(100, int(downloaded * 100 / total)))

            if self.expected_sha256:
                actual = _sha256_of_file(target_path)
                if actual != self.expected_sha256:
                    try:
                        os.remove(target_path)
                    except OSError:
                        pass
                    raise UpdateVerificationError(
                        "Контрольная сумма SHA-256 установщика не совпала. Установка отменена."
                    )

            self.progress.emit(100)
            self.download_finished.emit(target_path)
        except Exception as exc:
            self.download_failed.emit(str(exc))


def launch_installer_and_quit(installer_path: str) -> None:
    """Launch Inno Setup installer silently/cleanly and close current app so mutex releases."""
    if not installer_path or not os.path.isfile(installer_path):
        raise FileNotFoundError(installer_path)
    subprocess.Popen([installer_path, "/CLOSEAPPLICATIONS", "/RESTARTAPPLICATIONS"])
    app = QApplication.instance()
    if app is not None:
        app.quit()
    else:
        sys.exit(0)
