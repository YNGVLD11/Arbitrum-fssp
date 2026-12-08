"""Entry point for Arbitrum: Приставы (ArbitrumFSSP)."""

from __future__ import annotations

import ctypes
import glob
import os
import sys

from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QApplication, QMessageBox

from core.logging_setup import get_logger, install_excepthook, setup_logging
from core.paths import get_asset_path
from ui.main_window import MainWindow
from ui.themes import get_app_icon

MUTEX_NAME = "ArbitrumFSSPSingleInstanceMutex"
APP_USER_MODEL_ID = "arbitr.fssp.builder.1.0"


def _acquire_single_instance_mutex():
    if sys.platform != "win32":
        return None
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.CreateMutexW(None, False, MUTEX_NAME)
    ERROR_ALREADY_EXISTS = 183
    if kernel32.GetLastError() == ERROR_ALREADY_EXISTS:
        return False
    return handle


def _load_fonts() -> None:
    fonts_dir = get_asset_path("fonts")
    if not os.path.isdir(fonts_dir):
        return
    for ttf in glob.glob(os.path.join(fonts_dir, "*.ttf")):
        QFontDatabase.addApplicationFont(ttf)


def main() -> int:
    setup_logging()
    install_excepthook()
    logger = get_logger("main")

    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
        except Exception:
            pass

    mutex = _acquire_single_instance_mutex()
    app = QApplication(sys.argv)
    app.setApplicationName("Arbitrum: Приставы")
    app.setOrganizationName("ArbitrTools")
    app.setWindowIcon(get_app_icon())

    if mutex is False:
        QMessageBox.information(
            None,
            "Arbitrum: Приставы",
            "Приложение «Arbitrum: Приставы» уже запущено.",
        )
        return 0

    _load_fonts()
    app.setFont(QFont("Inter", 10))

    logger.info("Запуск Arbitrum: Приставы")
    win = MainWindow()
    win.showMaximized()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
