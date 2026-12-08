"""Persistent settings with seamless fallback to Arbitrum's QSettings."""

from __future__ import annotations

import os
from PySide6.QtCore import QSettings, QStandardPaths

from core.paths import discover_arbitrum_db, discover_signature_png


def get_default_downloads_dir() -> str:
    path = QStandardPaths.writableLocation(QStandardPaths.DownloadLocation)
    if not path:
        path = os.path.join(os.path.expanduser("~"), "Downloads")
    return os.path.normpath(path)


class FsspSettings:
    """Manages Arbitrum: Приставы settings.

    Reads own values from ``QSettings("ArbitrTools", "ArbitrumFSSP")``, and when
    unset falls back read-only to Arbitrum's ``QSettings("ArbitrTools",
    "ArbitrReportBuilder")`` (and legacy ``("ArbitrReportBuilder", "Settings")``).
    """

    def __init__(self) -> None:
        self.own = QSettings("ArbitrTools", "ArbitrumFSSP")
        self._arbitrum = QSettings("ArbitrTools", "ArbitrReportBuilder")
        self._arbitrum_legacy = QSettings("ArbitrReportBuilder", "Settings")

    def _get_str(self, key: str, default: str = "", fallback_arbitrum: bool = True) -> str:
        val = str(self.own.value(key, "", type=str) or "").strip()
        if val:
            return val
        if fallback_arbitrum:
            arb_val = str(self._arbitrum.value(key, "", type=str) or "").strip()
            if arb_val:
                return arb_val
            leg_val = str(self._arbitrum_legacy.value(key, "", type=str) or "").strip()
            if leg_val:
                return leg_val
        return default

    def _set_str(self, key: str, value: str) -> None:
        self.own.setValue(key, (value or "").strip())
        self.own.sync()

    # -- Paths & App Preferences ---------------------------------------------

    @property
    def arbitrum_db_override(self) -> str:
        return self._get_str("arbitrum_db_path", "", fallback_arbitrum=False)

    @arbitrum_db_override.setter
    def arbitrum_db_override(self, val: str) -> None:
        self._set_str("arbitrum_db_path", val)

    def resolved_arbitrum_db(self) -> str | None:
        return discover_arbitrum_db(self.arbitrum_db_override)

    @property
    def signature_override(self) -> str:
        return self._get_str("signature_path", "", fallback_arbitrum=False)

    @signature_override.setter
    def signature_override(self, val: str) -> None:
        self._set_str("signature_path", val)

    def resolved_signature_path(self) -> str | None:
        return discover_signature_png(self.signature_override)

    @property
    def output_dir(self) -> str:
        val = self._get_str("output_dir", "", fallback_arbitrum=True)
        if val and os.path.isdir(val):
            return os.path.normpath(val)
        return get_default_downloads_dir()

    @output_dir.setter
    def output_dir(self, val: str) -> None:
        self._set_str("output_dir", val)

    @property
    def theme(self) -> str:
        return self._get_str("theme", "lavender", fallback_arbitrum=True)

    @theme.setter
    def theme(self, val: str) -> None:
        self._set_str("theme", val)

    @property
    def save_docx(self) -> bool:
        return bool(self.own.value("save_docx", True, type=bool))

    @save_docx.setter
    def save_docx(self, val: bool) -> None:
        self.own.setValue("save_docx", bool(val))
        self.own.sync()

    @property
    def merge_pdf(self) -> bool:
        return bool(self.own.value("merge_pdf", True, type=bool))

    @merge_pdf.setter
    def merge_pdf(self, val: bool) -> None:
        self.own.setValue("merge_pdf", bool(val))
        self.own.sync()

    # -- Financial Manager (АУ) Requisites -----------------------------------

    @property
    def manager_fio(self) -> str:
        return self._get_str("manager_fio")

    @manager_fio.setter
    def manager_fio(self, val: str) -> None:
        self._set_str("manager_fio", val)

    @property
    def manager_fio_gen(self) -> str:
        return self._get_str("manager_fio_gen")

    @manager_fio_gen.setter
    def manager_fio_gen(self, val: str) -> None:
        self._set_str("manager_fio_gen", val)

    @property
    def manager_gender(self) -> str:
        saved = self._get_str("manager_gender").lower()
        if saved in ("male", "female"):
            return saved
        parts = self.manager_fio.split()
        if len(parts) >= 3 and parts[2].lower().endswith(("вна", "чна", "шна", "ична", "инична")):
            return "female"
        return "male"

    @manager_gender.setter
    def manager_gender(self, val: str) -> None:
        self._set_str("manager_gender", "female" if val == "female" else "male")

    @property
    def manager_phone(self) -> str:
        return self._get_str("manager_phone")

    @manager_phone.setter
    def manager_phone(self, val: str) -> None:
        self._set_str("manager_phone", val)

    @property
    def manager_email(self) -> str:
        return self._get_str("manager_email")

    @manager_email.setter
    def manager_email(self, val: str) -> None:
        self._set_str("manager_email", val)

    @property
    def manager_inn(self) -> str:
        return self._get_str("manager_inn")

    @manager_inn.setter
    def manager_inn(self, val: str) -> None:
        self._set_str("manager_inn", val)

    @property
    def manager_snils(self) -> str:
        return self._get_str("manager_snils")

    @manager_snils.setter
    def manager_snils(self, val: str) -> None:
        self._set_str("manager_snils", val)

    @property
    def manager_corr_address(self) -> str:
        return self._get_str("manager_corr_address")

    @manager_corr_address.setter
    def manager_corr_address(self, val: str) -> None:
        self._set_str("manager_corr_address", val)

    def has_manager_basics(self) -> bool:
        return bool(self.manager_fio and (self.manager_corr_address or self.manager_email))
