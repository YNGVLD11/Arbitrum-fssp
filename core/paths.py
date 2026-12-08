"""Path resolution, safe filenames, and Arbitrum data discovery."""

from __future__ import annotations

import os
import re
import sys
from typing import Optional

_ILLEGAL = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_WHITESPACE = re.compile(r"\s+")
_VALID_EXT = re.compile(r"^\.[A-Za-z0-9]{1,10}$")
_RESERVED = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


def get_bundle_root() -> str:
    """Root directory containing bundled assets (works in dev and PyInstaller)."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return os.path.normpath(sys._MEIPASS)
    return os.path.normpath(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def get_asset_path(*parts: str) -> str:
    return os.path.normpath(os.path.join(get_bundle_root(), "assets", *parts))


def get_fssp_user_dir() -> str:
    """Persistent user data directory for Arbitrum: Приставы."""
    if getattr(sys, "frozen", False):
        candidates = []
        appdata = os.environ.get("APPDATA")
        if appdata:
            candidates.append(os.path.join(appdata, "ArbitrumFSSP"))
        local_appdata = os.environ.get("LOCALAPPDATA")
        if local_appdata:
            candidates.append(os.path.join(local_appdata, "ArbitrumFSSP"))
        candidates.append(os.path.join(os.path.expanduser("~"), "ArbitrumFSSP"))
        candidates.append(os.path.join(os.path.dirname(os.path.abspath(sys.executable)), "data"))
        for base_dir in candidates:
            try:
                os.makedirs(base_dir, exist_ok=True)
                return os.path.normpath(base_dir)
            except OSError:
                continue
        raise PermissionError(f"Не удалось создать каталог данных: {candidates[0]}")
    else:
        base_dir = os.path.join(get_bundle_root(), "data")
        os.makedirs(base_dir, exist_ok=True)
        return os.path.normpath(base_dir)


def get_fssp_db_path() -> str:
    if getattr(sys, "frozen", False):
        data_dir = os.path.join(get_fssp_user_dir(), "data")
    else:
        data_dir = get_fssp_user_dir()
    os.makedirs(data_dir, exist_ok=True)
    return os.path.normpath(os.path.join(data_dir, "fssp.db"))


def get_local_signature_path() -> str:
    """Fallback signature stored specifically inside ArbitrumFSSP."""
    return os.path.normpath(os.path.join(get_fssp_user_dir(), "signature.png"))


def get_arbitrum_appdata_dir() -> str:
    appdata = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.normpath(os.path.join(appdata, "Arbitrum"))


def discover_arbitrum_db(custom_path: str = "") -> Optional[str]:
    """Find Arbitrum's arbitrum.db without modifying it."""
    candidates = []
    if custom_path and custom_path.strip():
        candidates.append(custom_path.strip())

    # 1. Standard installed Arbitrum path (%APPDATA%\Arbitrum\data\arbitrum.db)
    candidates.append(os.path.join(get_arbitrum_appdata_dir(), "data", "arbitrum.db"))

    # 2. Local backup copy imported via ZIP inside ArbitrumFSSP
    candidates.append(os.path.join(get_fssp_user_dir(), "imported_arbitrum.db"))

    # 3. Sibling development project (e.g. E:\Arbitrum\ArbitrReportBuilder\data\arbitrum.db)
    parent_dir = os.path.dirname(get_bundle_root())
    candidates.append(os.path.join(parent_dir, "ArbitrReportBuilder", "data", "arbitrum.db"))

    # 4. LocalAppData legacy install folder
    local_app = os.environ.get("LOCALAPPDATA") or ""
    if local_app:
        candidates.append(os.path.join(local_app, "Programs", "Arbitrum", "data", "arbitrum.db"))

    for path in candidates:
        norm = os.path.normpath(path)
        if os.path.isfile(norm) and os.path.getsize(norm) > 0:
            return norm
    return None


def discover_regions_json() -> str:
    """Prefer Arbitrum's user-edited regions.json, falling back to bundled regions.json."""
    candidates = [
        os.path.join(get_arbitrum_appdata_dir(), "data", "regions.json"),
        os.path.join(get_fssp_user_dir(), "regions.json"),
        os.path.join(os.path.dirname(get_bundle_root()), "ArbitrReportBuilder", "assets", "regions.json"),
        get_asset_path("regions.json"),
    ]
    for path in candidates:
        norm = os.path.normpath(path)
        if os.path.isfile(norm):
            return norm
    return get_asset_path("regions.json")


def discover_signature_png(custom_path: str = "") -> Optional[str]:
    """Find user's facsimile signature (custom -> ArbitrumFSSP -> Arbitrum)."""
    candidates = []
    if custom_path and custom_path.strip():
        candidates.append(custom_path.strip())
    candidates.extend([
        get_local_signature_path(),
        os.path.join(get_arbitrum_appdata_dir(), "signature.png"),
        os.path.join(os.path.dirname(get_bundle_root()), "ArbitrReportBuilder", "signature.png"),
    ])
    for path in candidates:
        norm = os.path.normpath(path)
        if os.path.isfile(norm) and os.path.getsize(norm) > 0:
            return norm
    return None


def safe_filename(name: str, *, max_len: int = 120, default: str = "Документ") -> str:
    raw = (name or "").strip()
    if not raw:
        return default
    base, ext = os.path.splitext(raw)
    if not _VALID_EXT.match(ext):
        base, ext = raw, ""
    base = _ILLEGAL.sub("_", base)
    base = _WHITESPACE.sub(" ", base).strip(" .")
    if not base:
        base = default
    stem = base.split(".")[0].upper()
    if stem in _RESERVED:
        base = f"_{base}"
    limit = max(8, max_len - len(ext))
    if len(base) > limit:
        base = base[:limit].rstrip(" .")
    return f"{base}{ext}"


def safe_dir_name(name: str, *, max_len: int = 100, default: str = "Папка") -> str:
    raw = (name or "").strip()
    if not raw:
        return default
    cleaned = _ILLEGAL.sub("_", raw)
    cleaned = _WHITESPACE.sub(" ", cleaned).strip(" .")
    if not cleaned:
        return default
    stem = cleaned.split(".")[0].upper()
    if stem in _RESERVED:
        cleaned = f"_{cleaned}"
    return cleaned[:max_len].rstrip(" .") or default


def unique_filepath(path: str) -> str:
    """Append (2), (3)... if file already exists."""
    norm = os.path.normpath(path)
    if not os.path.exists(norm):
        return norm
    base, ext = os.path.splitext(norm)
    idx = 2
    while True:
        cand = f"{base} ({idx}){ext}"
        if not os.path.exists(cand):
            return cand
        idx += 1


def get_debtor_output_dir(base_dir: str, debtor_fio: str, case_number: str = "") -> str:
    parts = [p for p in (debtor_fio or "Должник").strip().split() if p]
    if len(parts) >= 3:
        short = f"{parts[0]} {parts[1][0].upper()}.{parts[2][0].upper()}."
    elif len(parts) == 2:
        short = f"{parts[0]} {parts[1][0].upper()}."
    else:
        short = parts[0] if parts else "Должник"
    folder = f"{short} ({case_number.strip()})" if case_number and case_number.strip() else short
    target = os.path.join(base_dir, safe_dir_name(folder), "Приставы")
    os.makedirs(target, exist_ok=True)
    return os.path.normpath(target)
