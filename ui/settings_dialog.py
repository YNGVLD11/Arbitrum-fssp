"""Settings dialog for Arbitrum: Приставы (DB path, Manager/Signature, Theme, Updates)."""

from __future__ import annotations

import os
import shutil

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from core.arbitrum_reader import import_arbitrum_backup_zip
from core.paths import get_local_signature_path
from core.settings import FsspSettings
from core.updater import (
    CURRENT_VERSION,
    CheckUpdateThread,
    DownloadUpdateThread,
    launch_installer_and_quit,
)
from ui.themes import THEME_LABELS, apply_theme, get_app_icon


class SettingsDialog(QDialog):
    settings_changed = Signal()

    def __init__(self, settings: FsspSettings, parent=None) -> None:
        super().__init__(parent)
        self.settings = settings
        self._check_thread: CheckUpdateThread | None = None
        self._dl_thread: DownloadUpdateThread | None = None
        self._update_url = ""
        self._update_sha = ""

        self.setWindowTitle("Настройки — Arbitrum: Приставы")
        self.setWindowIcon(get_app_icon())
        self.resize(620, 500)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(12)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_general_tab(), "База и интерфейс")
        self.tabs.addTab(self._build_manager_tab(), "Реквизиты АУ и подпись")
        self.tabs.addTab(self._build_updates_tab(), "Обновления")
        lay.addWidget(self.tabs, 1)

        btns = QHBoxLayout()
        btns.addStretch()
        btn_cancel = QPushButton("Закрыть")
        btn_cancel.setObjectName("secondaryBtn")
        btn_cancel.clicked.connect(self.reject)
        btns.addWidget(btn_cancel)

        btn_save = QPushButton("Сохранить")
        btn_save.setObjectName("primaryBtn")
        btn_save.clicked.connect(self._save_all)
        btns.addWidget(btn_save)
        lay.addLayout(btns)

    def _build_general_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(12)

        form = QFormLayout()
        form.setSpacing(10)

        # Arbitrum DB path
        db_row = QHBoxLayout()
        self.ed_db_path = QLineEdit(self.settings.resolved_arbitrum_db() or "")
        self.ed_db_path.setPlaceholderText("Автопоиск (%APPDATA%\\Arbitrum\\data\\arbitrum.db)")
        db_row.addWidget(self.ed_db_path, 1)

        btn_db = QPushButton("Выбрать...")
        btn_db.setObjectName("secondaryBtn")
        btn_db.clicked.connect(self._browse_db)
        db_row.addWidget(btn_db)

        btn_zip = QPushButton("Из бэкапа .zip")
        btn_zip.setObjectName("secondaryBtn")
        btn_zip.clicked.connect(self._import_zip)
        db_row.addWidget(btn_zip)
        form.addRow("База arbitrum.db:", db_row)

        db_hint = QLabel("База Arbitrum открывается строго в режиме «Только чтение» и никогда не перезаписывается.")
        db_hint.setObjectName("mutedLabel")
        db_hint.setWordWrap(True)
        form.addRow("", db_hint)

        # Output dir
        out_row = QHBoxLayout()
        self.ed_out_dir = QLineEdit(self.settings.output_dir)
        out_row.addWidget(self.ed_out_dir, 1)
        btn_out = QPushButton("Обзор...")
        btn_out.setObjectName("secondaryBtn")
        btn_out.clicked.connect(self._browse_out_dir)
        out_row.addWidget(btn_out)
        form.addRow("Папка сохранения:", out_row)

        # Theme
        self.combo_theme = QComboBox()
        for tid, label in THEME_LABELS.items():
            self.combo_theme.addItem(label, tid)
        idx = self.combo_theme.findData(self.settings.theme)
        if idx >= 0:
            self.combo_theme.setCurrentIndex(idx)
        self.combo_theme.currentIndexChanged.connect(
            lambda: apply_theme(self.combo_theme.currentData())
        )
        form.addRow("Тема оформления:", self.combo_theme)

        lay.addLayout(form)
        lay.addStretch()
        return w

    def _build_manager_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(10)

        note = QLabel(
            "Реквизиты автоматически подтягиваются из настроек Арбитрума. "
            "При необходимости вы можете изменить их здесь."
        )
        note.setObjectName("mutedLabel")
        note.setWordWrap(True)
        lay.addWidget(note)

        form = QFormLayout()
        form.setSpacing(8)

        self.ed_mgr_fio = QLineEdit(self.settings.manager_fio)
        self.ed_mgr_gen = QLineEdit(self.settings.manager_fio_gen)
        self.ed_mgr_gen.setPlaceholderText("Автосклонение, если оставить пустым")
        self.combo_gender = QComboBox()
        self.combo_gender.addItem("Женский (утверждена)", "female")
        self.combo_gender.addItem("Мужской (утверждён)", "male")
        self.combo_gender.setCurrentIndex(0 if self.settings.manager_gender == "female" else 1)

        self.ed_mgr_phone = QLineEdit(self.settings.manager_phone)
        self.ed_mgr_email = QLineEdit(self.settings.manager_email)
        self.ed_mgr_inn = QLineEdit(self.settings.manager_inn)
        self.ed_mgr_snils = QLineEdit(self.settings.manager_snils)
        self.ed_mgr_addr = QLineEdit(self.settings.manager_corr_address)

        form.addRow("ФИО АУ:", self.ed_mgr_fio)
        form.addRow("ФИО АУ (род. падеж):", self.ed_mgr_gen)
        form.addRow("Пол АУ:", self.combo_gender)
        form.addRow("Телефон:", self.ed_mgr_phone)
        form.addRow("Email:", self.ed_mgr_email)
        form.addRow("ИНН:", self.ed_mgr_inn)
        form.addRow("СНИЛС:", self.ed_mgr_snils)
        form.addRow("Почтовый адрес:", self.ed_mgr_addr)
        lay.addLayout(form)

        # Signature block
        sig_row = QHBoxLayout()
        self.lbl_sig_preview = QLabel("Подпись не найдена\n(будет прочерк)")
        self.lbl_sig_preview.setAlignment(Qt.AlignCenter)
        self.lbl_sig_preview.setFixedSize(170, 66)
        self.lbl_sig_preview.setObjectName("infoBox")
        sig_row.addWidget(self.lbl_sig_preview)

        sig_btns = QVBoxLayout()
        btn_load_sig = QPushButton("Загрузить подпись (.png)")
        btn_load_sig.setObjectName("secondaryBtn")
        btn_load_sig.clicked.connect(self._upload_signature)
        sig_btns.addWidget(btn_load_sig)

        btn_del_sig = QPushButton("Удалить локальную подпись")
        btn_del_sig.setObjectName("dangerBtn")
        btn_del_sig.clicked.connect(self._remove_signature)
        sig_btns.addWidget(btn_del_sig)
        sig_row.addLayout(sig_btns)
        sig_row.addStretch()
        lay.addLayout(sig_row)

        self._refresh_sig_preview()
        return w

    def _build_updates_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(10)

        lbl_ver = QLabel(f"Текущая версия: {CURRENT_VERSION}")
        lbl_ver.setObjectName("caseHeadline")
        lay.addWidget(lbl_ver)

        self.lbl_upd_status = QLabel("Нажмите «Проверить обновления», чтобы сверить версию с GitHub Releases.")
        self.lbl_upd_status.setWordWrap(True)
        lay.addWidget(self.lbl_upd_status)

        self.txt_notes = QTextEdit()
        self.txt_notes.setReadOnly(True)
        self.txt_notes.setPlaceholderText("Список изменений релиза...")
        lay.addWidget(self.txt_notes, 1)

        self.pb_upd = QProgressBar()
        self.pb_upd.setRange(0, 100)
        self.pb_upd.hide()
        lay.addWidget(self.pb_upd)

        row = QHBoxLayout()
        self.btn_check = QPushButton("Проверить обновления")
        self.btn_check.setObjectName("primaryBtn")
        self.btn_check.clicked.connect(self._check_updates)
        row.addWidget(self.btn_check)

        self.btn_install = QPushButton("Скачать и установить")
        self.btn_install.setObjectName("primaryBtn")
        self.btn_install.hide()
        self.btn_install.clicked.connect(self._download_update)
        row.addWidget(self.btn_install)
        row.addStretch()
        lay.addLayout(row)
        return w

    def _browse_db(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Укажите arbitrum.db", "", "SQLite DB (*.db);;Все файлы (*.*)")
        if path:
            self.ed_db_path.setText(os.path.normpath(path))

    def _import_zip(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Выберите бэкап Arbitrum (.zip)", "", "ZIP архивы (*.zip)")
        if not path:
            return
        db_path, err = import_arbitrum_backup_zip(path)
        if err:
            QMessageBox.warning(self, "Импорт бэкапа", err)
            return
        if db_path:
            self.ed_db_path.setText(db_path)
            self._refresh_sig_preview()
            QMessageBox.information(self, "Готово", "База данных успешно извлечена из резервной копии.")

    def _browse_out_dir(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Выберите папку сохранения", self.ed_out_dir.text())
        if d:
            self.ed_out_dir.setText(os.path.normpath(d))

    def _upload_signature(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Выберите факсимиле подписи", "", "Изображения (*.png *.jpg *.jpeg)")
        if not path:
            return
        dst = get_local_signature_path()
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(path, dst)
        self.settings.signature_override = dst
        self._refresh_sig_preview()

    def _remove_signature(self) -> None:
        dst = get_local_signature_path()
        if os.path.isfile(dst):
            try:
                os.remove(dst)
            except OSError:
                pass
        self.settings.signature_override = ""
        self._refresh_sig_preview()

    def _refresh_sig_preview(self) -> None:
        sig = self.settings.resolved_signature_path()
        if sig and os.path.isfile(sig):
            pm = QPixmap(sig)
            if not pm.isNull():
                self.lbl_sig_preview.setPixmap(
                    pm.scaled(156, 56, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                )
                self.lbl_sig_preview.setToolTip(sig)
                return
        self.lbl_sig_preview.setPixmap(QPixmap())
        self.lbl_sig_preview.setText("Подпись не найдена\n(будет прочерк)")

    def _check_updates(self) -> None:
        self.btn_check.setEnabled(False)
        self.lbl_upd_status.setText("Проверяем обновления...")
        self._check_thread = CheckUpdateThread(self)
        self._check_thread.check_finished.connect(self._on_check_done)
        self._check_thread.check_failed.connect(self._on_check_fail)
        self._check_thread.start()

    def _on_check_done(self, has_update: bool, ver: str, notes: str, url: str, sha: str) -> None:
        self.btn_check.setEnabled(True)
        self.txt_notes.setPlainText(notes)
        if has_update:
            self._update_url = url
            self._update_sha = sha
            self.lbl_upd_status.setText(f"Доступна новая версия: {ver}")
            self.btn_install.show()
        else:
            self.lbl_upd_status.setText(f"У вас установлена актуальная версия ({CURRENT_VERSION}).")
            self.btn_install.hide()

    def _on_check_fail(self, err: str) -> None:
        self.btn_check.setEnabled(True)
        self.lbl_upd_status.setText(f"Ошибка проверки: {err}")

    def _download_update(self) -> None:
        if not self._update_url:
            return
        self.btn_install.setEnabled(False)
        self.pb_upd.setValue(0)
        self.pb_upd.show()
        self.lbl_upd_status.setText("Скачивание и проверка SHA-256...")
        self._dl_thread = DownloadUpdateThread(self._update_url, self._update_sha, self)
        self._dl_thread.progress.connect(self.pb_upd.setValue)
        self._dl_thread.download_finished.connect(self._on_dl_done)
        self._dl_thread.download_failed.connect(self._on_dl_fail)
        self._dl_thread.start()

    def _on_dl_done(self, installer_path: str) -> None:
        self.lbl_upd_status.setText("Запуск установщика...")
        launch_installer_and_quit(installer_path)

    def _on_dl_fail(self, err: str) -> None:
        self.btn_install.setEnabled(True)
        self.pb_upd.hide()
        QMessageBox.warning(self, "Ошибка обновления", err)

    def _save_all(self) -> None:
        self.settings.arbitrum_db_override = self.ed_db_path.text().strip()
        self.settings.output_dir = self.ed_out_dir.text().strip()
        self.settings.theme = self.combo_theme.currentData()
        self.settings.manager_fio = self.ed_mgr_fio.text().strip()
        self.settings.manager_fio_gen = self.ed_mgr_gen.text().strip()
        self.settings.manager_gender = self.combo_gender.currentData()
        self.settings.manager_phone = self.ed_mgr_phone.text().strip()
        self.settings.manager_email = self.ed_mgr_email.text().strip()
        self.settings.manager_inn = self.ed_mgr_inn.text().strip()
        self.settings.manager_snils = self.ed_mgr_snils.text().strip()
        self.settings.manager_corr_address = self.ed_mgr_addr.text().strip()
        apply_theme(self.settings.theme)
        self.settings_changed.emit()
        self.accept()
