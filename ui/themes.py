"""Theme palettes and QSS builder matching ArbitrReportBuilder's exact visual identity."""

from __future__ import annotations

import os
import re
from typing import Dict

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QWidget

from core.paths import get_asset_path

THEME_LIGHT = "light"
THEME_LIME = "lime"
THEME_LAVENDER = "lavender"
THEME_SUNSET = "sunset"
THEME_DARK = "dark"

THEME_LABELS = {
    THEME_LAVENDER: "Лаванда (по умолчанию)",
    THEME_LIGHT: "Небо (светлая синяя)",
    THEME_LIME: "Природа (зелёная)",
    THEME_SUNSET: "Закат (тёплая)",
    THEME_DARK: "Ночь (тёмная)",
}

PALETTES: Dict[str, Dict[str, str]] = {
    THEME_LAVENDER: {
        "window_bg": "#F3EFFE",
        "header_bg": "#FFFFFF",
        "card_bg": "#FFFFFF",
        "card_alt": "#F8F5FF",
        "input_bg": "#FAF8FF",
        "hover_bg": "#EAE2FE",
        "border": "#D8CCF8",
        "border_soft": "#E9E1FC",
        "border_strong": "#B69FF0",
        "text": "#1E1B4B",
        "text_muted": "#61548B",
        "text_subtle": "#887CB0",
        "accent": "#7C3AED",
        "accent_hover": "#6D28D9",
        "accent_pressed": "#5B21B6",
        "accent_soft": "#EDE6FF",
        "accent_text": "#6D28D9",
        "text_on_accent": "#FFFFFF",
        "btn_bg": "#EFE9FE",
        "btn_hover": "#E2D6FD",
        "btn_border": "#CBB9F6",
        "success": "#15803D",
        "success_bg": "#E7F8EE",
        "success_border": "#B7E9CA",
        "warning": "#B45309",
        "warning_bg": "#FEF3C7",
        "warning_border": "#FDE68A",
        "danger": "#DC2626",
        "danger_bg": "#FEE2E2",
        "danger_border": "#FECACA",
        "neutral": "#475569",
        "neutral_bg": "#F1F5F9",
        "neutral_border": "#E2E8F0",
        "scrollbar_track": "#F3EFFE",
        "scrollbar_handle": "#C4B2F2",
    },
    THEME_LIGHT: {
        "window_bg": "#EAF2FC",
        "header_bg": "#FFFFFF",
        "card_bg": "#FFFFFF",
        "card_alt": "#F7FAFF",
        "input_bg": "#F8FAFD",
        "hover_bg": "#E6F0FF",
        "border": "#C4D6EE",
        "border_soft": "#DCE9F9",
        "border_strong": "#96B5E2",
        "text": "#17243A",
        "text_muted": "#5C6E86",
        "text_subtle": "#8394AB",
        "accent": "#2864E8",
        "accent_hover": "#1F55CC",
        "accent_pressed": "#1948B5",
        "accent_soft": "#E3EDFF",
        "accent_text": "#1F55CC",
        "text_on_accent": "#FFFFFF",
        "btn_bg": "#E5EFFD",
        "btn_hover": "#D4E4FC",
        "btn_border": "#B2CCF0",
        "success": "#15803D",
        "success_bg": "#E7F8EE",
        "success_border": "#B7E9CA",
        "warning": "#B45309",
        "warning_bg": "#FEF3C7",
        "warning_border": "#FDE68A",
        "danger": "#DC2626",
        "danger_bg": "#FEE2E2",
        "danger_border": "#FECACA",
        "neutral": "#475569",
        "neutral_bg": "#F1F5F9",
        "neutral_border": "#E2E8F0",
        "scrollbar_track": "#EAF2FC",
        "scrollbar_handle": "#B5C7DF",
    },
    THEME_LIME: {
        "window_bg": "#EAF1E8",
        "header_bg": "#FFFFFF",
        "card_bg": "#FFFFFF",
        "card_alt": "#F6FAF5",
        "input_bg": "#F8FAF6",
        "hover_bg": "#E3F0E7",
        "border": "#BDD6C5",
        "border_soft": "#DCEBE0",
        "border_strong": "#8EB89D",
        "text": "#1C3029",
        "text_muted": "#5E7469",
        "text_subtle": "#849A8E",
        "accent": "#27875C",
        "accent_hover": "#20744E",
        "accent_pressed": "#195F40",
        "accent_soft": "#DFF2E8",
        "accent_text": "#20744E",
        "text_on_accent": "#FFFFFF",
        "btn_bg": "#E2F0E6",
        "btn_hover": "#CFE6D7",
        "btn_border": "#ABD0B8",
        "success": "#15803D",
        "success_bg": "#E7F8EE",
        "success_border": "#B7E9CA",
        "warning": "#B45309",
        "warning_bg": "#FEF3C7",
        "warning_border": "#FDE68A",
        "danger": "#DC2626",
        "danger_bg": "#FEE2E2",
        "danger_border": "#FECACA",
        "neutral": "#475569",
        "neutral_bg": "#F1F5F9",
        "neutral_border": "#E2E8F0",
        "scrollbar_track": "#EAF1E8",
        "scrollbar_handle": "#B1C9B9",
    },
    THEME_SUNSET: {
        "window_bg": "#F8EFE6",
        "header_bg": "#FFFFFF",
        "card_bg": "#FFFFFF",
        "card_alt": "#FCF6F0",
        "input_bg": "#FBF7F2",
        "hover_bg": "#F3E4D5",
        "border": "#E2CBB6",
        "border_soft": "#EFE2D5",
        "border_strong": "#CDA98A",
        "text": "#3A2318",
        "text_muted": "#7C5E4D",
        "text_subtle": "#A38574",
        "accent": "#D96B43",
        "accent_hover": "#C25933",
        "accent_pressed": "#A64927",
        "accent_soft": "#FCE9DF",
        "accent_text": "#B9502A",
        "text_on_accent": "#FFFFFF",
        "btn_bg": "#F6E7DC",
        "btn_hover": "#EDD5C4",
        "btn_border": "#DFC0AA",
        "success": "#15803D",
        "success_bg": "#E7F8EE",
        "success_border": "#B7E9CA",
        "warning": "#B45309",
        "warning_bg": "#FEF3C7",
        "warning_border": "#FDE68A",
        "danger": "#DC2626",
        "danger_bg": "#FEE2E2",
        "danger_border": "#FECACA",
        "neutral": "#57534E",
        "neutral_bg": "#F5F5F4",
        "neutral_border": "#E7E5E4",
        "scrollbar_track": "#F8EFE6",
        "scrollbar_handle": "#D6BCA6",
    },
    THEME_DARK: {
        "window_bg": "#151A2B",
        "header_bg": "#1B2136",
        "card_bg": "#1E243B",
        "card_alt": "#242B45",
        "input_bg": "#242B45",
        "hover_bg": "#2D3554",
        "border": "#3A4264",
        "border_soft": "#2A314F",
        "border_strong": "#576291",
        "text": "#EDF0FA",
        "text_muted": "#A0A8C4",
        "text_subtle": "#7881A0",
        "accent": "#7C5CEB",
        "accent_hover": "#6D4BD8",
        "accent_pressed": "#5B3CC0",
        "accent_soft": "#2E2754",
        "accent_text": "#B29BF8",
        "text_on_accent": "#FFFFFF",
        "btn_bg": "#2B3252",
        "btn_hover": "#363F66",
        "btn_border": "#46507D",
        "success": "#34D399",
        "success_bg": "#152E28",
        "success_border": "#225445",
        "warning": "#FBBF24",
        "warning_bg": "#2E2514",
        "warning_border": "#59441D",
        "danger": "#F87171",
        "danger_bg": "#361C24",
        "danger_border": "#6B2E3E",
        "neutral": "#CBD5E1",
        "neutral_bg": "#273049",
        "neutral_border": "#394466",
        "scrollbar_track": "#151A2B",
        "scrollbar_handle": "#394163",
    },
}


def get_palette(theme_id: str) -> Dict[str, str]:
    return PALETTES.get(theme_id, PALETTES[THEME_LAVENDER])


def build_qss(theme_id: str) -> str:
    palette = dict(get_palette(theme_id))
    palette["arrow_down_icon"] = get_asset_path("icons", "arrow_down_dark.png").replace("\\", "/")
    qss_path = get_asset_path("styles", "app.qss")
    with open(qss_path, "r", encoding="utf-8") as fh:
        template = fh.read()
    return re.sub(r"\{\{(\w+)\}\}", lambda m: palette.get(m.group(1), m.group(0)), template)


def apply_theme(theme_id: str) -> None:
    app = QApplication.instance()
    if app is not None:
        app.setStyleSheet(build_qss(theme_id))


def get_app_icon() -> QIcon:
    for fname in ("app_icon.ico", "app_icon.png"):
        p = get_asset_path(fname)
        if os.path.isfile(p):
            return QIcon(p)
    return QIcon()


def repolish(widget: QWidget) -> None:
    style = widget.style()
    if style is not None:
        style.unpolish(widget)
        style.polish(widget)
    widget.update()
