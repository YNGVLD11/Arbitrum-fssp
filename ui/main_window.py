"""Main window for Arbitrum: Приставы matching the approved 3-column concept."""

from __future__ import annotations

import os
from collections import defaultdict
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from PySide6.QtCore import QSize, Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

try:
    import qtawesome as qta
except ImportError:
    qta = None

from core.arbitrum_reader import (
    DebtorRecord,
    import_arbitrum_backup_zip,
    read_arbitrum_debtors,
    resolve_region_and_ufssp,
)
from core.doc_generator import GeneratedBundle, generate_motion_end_ip
from core.fssp_database import FsspDatabase
from core.fssp_parser import reclassify_all
from core.logging_setup import get_logger
from core.settings import FsspSettings
from ui.dialogs import (
    DebtorQuickEditDialog,
    IpEditDialog,
    OspEditDialog,
    ScrapeProgressDialog,
)
from ui.journal_page import JournalPage
from ui.osp_directory_page import OspDirectoryPage
from ui.settings_dialog import SettingsDialog
from ui.themes import apply_theme, get_app_icon, repolish
from ui.widgets import DocTypeCard, OspGroupCard

logger = get_logger(__name__)


def _qicon(name: str, color: str = "#6D28D9"):
    if qta is not None:
        try:
            return qta.icon(name, color=color)
        except Exception:
            pass
    return None


class _GenerateWorker(QThread):
    finished_bundles = Signal(list)
    failed = Signal(str)

    def __init__(
        self,
        *,
        debtor: DebtorRecord,
        settings: FsspSettings,
        osp_groups: List[Dict[str, Any]],
        doc_date: str,
        attachment_pdfs: List[Tuple[str, str]],
        save_docx: bool,
        merge_pdf: bool,
    ) -> None:
        super().__init__()
        self.debtor = debtor
        self.settings = settings
        self.osp_groups = osp_groups
        self.doc_date = doc_date
        self.attachment_pdfs = attachment_pdfs
        self.save_docx = save_docx
        self.merge_pdf = merge_pdf

    def run(self) -> None:
        try:
            bundles: List[GeneratedBundle] = []
            for grp in self.osp_groups:
                b = generate_motion_end_ip(
                    debtor=self.debtor,
                    settings=self.settings,
                    osp_code=grp["osp_code"],
                    osp_name=grp["osp_name"],
                    osp_address=grp["osp_address"],
                    ufssp_name=grp["ufssp_name"],
                    bailiff_fio=grp["bailiff_fio"],
                    ips=grp["ips"],
                    doc_date=self.doc_date,
                    attachment_pdfs=self.attachment_pdfs,
                    save_docx=self.save_docx,
                    merge_pdf=self.merge_pdf,
                )
                bundles.append(b)
            self.finished_bundles.emit(bundles)
        except Exception as exc:
            logger.exception("Ошибка генерации документов")
            self.failed.emit(str(exc))


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.settings = FsspSettings()
        self.db = FsspDatabase()

        self.debtors: List[DebtorRecord] = []
        self.current_debtor: Optional[DebtorRecord] = None
        self.current_ips: List[Dict[str, Any]] = []
        self.osp_cards: List[OspGroupCard] = []
        self.extra_attachments: List[str] = []
        self.selected_doc_kind = "end_ip"
        self.last_generated_bundles: List[GeneratedBundle] = []
        self._gen_worker: Optional[_GenerateWorker] = None
        self._db_error: Optional[str] = None
        self._last_arb_mtime: tuple[int, int] = (0, 0)

        self.setWindowTitle("Arbitrum: Приставы")
        self.setWindowIcon(get_app_icon())
        self.resize(1340, 820)
        self.setMinimumSize(1080, 680)

        apply_theme(self.settings.theme)
        self._build_ui()
        self._reload_debtors()

        # Auto-refresh when Arbitrum modifies arbitrum.db (or its -wal file)
        self._db_watch_timer = QTimer(self)
        self._db_watch_timer.setInterval(2500)
        self._db_watch_timer.timeout.connect(self._check_arbitrum_db_changed)
        self._db_watch_timer.start()

    # ------------------------------------------------------------------ #
    # UI Construction
    # ------------------------------------------------------------------ #

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        outer.addWidget(self._build_header())

        body_wrap = QWidget()
        body_lay = QVBoxLayout(body_wrap)
        body_lay.setContentsMargins(16, 14, 16, 16)
        body_lay.setSpacing(12)

        # Missing DB fallback banner (hidden when arbitrum.db is found)
        self.db_banner = self._build_db_banner()
        self.db_banner.hide()
        body_lay.addWidget(self.db_banner)

        # 3 pages
        self.stack = QStackedWidget()
        self.generator_page = self._build_generator_page()
        self.journal_page = JournalPage(self.db)
        self.osp_page = OspDirectoryPage(self.db)
        self.stack.addWidget(self.generator_page)
        self.stack.addWidget(self.journal_page)
        self.stack.addWidget(self.osp_page)
        body_lay.addWidget(self.stack, 1)

        outer.addWidget(body_wrap, 1)

    def _build_header(self) -> QFrame:
        hdr = QFrame()
        hdr.setObjectName("appHeader")
        hdr.setFixedHeight(58)
        lay = QHBoxLayout(hdr)
        lay.setContentsMargins(18, 8, 18, 8)
        lay.setSpacing(12)

        # Left spacer to keep center nav balanced
        lay.addStretch()

        # Center segmented nav
        nav = QFrame()
        nav.setObjectName("navContainer")
        n_lay = QHBoxLayout(nav)
        n_lay.setContentsMargins(3, 3, 3, 3)
        n_lay.setSpacing(4)

        self.nav_buttons: List[QPushButton] = []
        for idx, title in enumerate(("Генератор документов", "Журнал отправок", "Справочник ОСП")):
            btn = QPushButton(title)
            btn.setObjectName("navTab")
            btn.setProperty("active", idx == 0)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _c=False, i=idx: self._switch_tab(i))
            n_lay.addWidget(btn)
            self.nav_buttons.append(btn)

        lay.addWidget(nav)
        lay.addStretch()

        # Right icons: Status profile indicator + Settings gear (compact 30x30)
        self.btn_status = QPushButton()
        self.btn_status.setObjectName("headerIconBtn")
        self.btn_status.setIconSize(QSize(15, 15))
        self.btn_status.setCursor(Qt.PointingHandCursor)
        self.btn_status.clicked.connect(self._open_settings)
        lay.addWidget(self.btn_status)

        btn_settings = QPushButton()
        btn_settings.setObjectName("headerIconBtn")
        btn_settings.setIconSize(QSize(15, 15))
        btn_settings.setToolTip("Настройки")
        btn_settings.setCursor(Qt.PointingHandCursor)
        ic_s = _qicon("fa5s.cog", "#61548B")
        if ic_s:
            btn_settings.setIcon(ic_s)
        else:
            btn_settings.setText("⚙")
        btn_settings.clicked.connect(self._open_settings)
        lay.addWidget(btn_settings)

        return hdr

    def _build_db_banner(self) -> QFrame:
        banner = QFrame()
        banner.setObjectName("dbBanner")
        lay = QHBoxLayout(banner)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(10)

        self.lbl_banner = QLabel("База Arbitrum (arbitrum.db) не найдена по стандартному пути.")
        self.lbl_banner.setObjectName("dbBannerText")
        self.lbl_banner.setWordWrap(True)
        lay.addWidget(self.lbl_banner, 1)

        btn_pick = QPushButton("Указать arbitrum.db")
        btn_pick.setObjectName("secondaryBtn")
        btn_pick.clicked.connect(self._pick_arbitrum_db)
        lay.addWidget(btn_pick)

        btn_zip = QPushButton("Импорт бэкапа .zip")
        btn_zip.setObjectName("secondaryBtn")
        btn_zip.clicked.connect(self._import_backup_zip)
        lay.addWidget(btn_zip)

        btn_manual = QPushButton("+ Добавить должника вручную")
        btn_manual.setObjectName("primaryBtn")
        btn_manual.clicked.connect(self._add_manual_debtor)
        lay.addWidget(btn_manual)

        return banner

    def _build_generator_page(self) -> QWidget:
        page = QWidget()
        lay = QHBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)

        lay.addWidget(self._build_col1_debtor(), 26)
        lay.addWidget(self._build_col2_ips(), 46)
        lay.addWidget(self._build_col3_output(), 28)
        return page

    # -- Column 1: Debtor & Case Info ----------------------------------------

    def _build_col1_debtor(self) -> QFrame:
        card = QFrame()
        card.setObjectName("columnCard")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(12)

        top = QHBoxLayout()
        lbl = QLabel("1. Должник и дело")
        lbl.setObjectName("columnTitle")
        top.addWidget(lbl)
        top.addStretch()

        self.btn_refresh_debtors = QPushButton()
        self.btn_refresh_debtors.setObjectName("ghostIconBtn")
        self.btn_refresh_debtors.setFixedSize(26, 26)
        self.btn_refresh_debtors.setToolTip("Обновить список должников из базы Arbitrum")
        ic_r = _qicon("fa5s.sync-alt", "#61548B")
        if ic_r:
            self.btn_refresh_debtors.setIcon(ic_r)
        else:
            self.btn_refresh_debtors.setText("↻")
        self.btn_refresh_debtors.clicked.connect(lambda: self._reload_debtors())
        top.addWidget(self.btn_refresh_debtors)
        lay.addLayout(top)

        self.combo_debtor = QComboBox()
        self.combo_debtor.setEditable(False)
        self.combo_debtor.view().setAutoFillBackground(True)
        self.combo_debtor.currentIndexChanged.connect(self._on_debtor_changed)
        lay.addWidget(self.combo_debtor)

        # Info summary box
        info = QFrame()
        info.setObjectName("infoBox")
        i_lay = QVBoxLayout(info)
        i_lay.setContentsMargins(12, 12, 12, 12)
        i_lay.setSpacing(8)

        self.lbl_case_no = QLabel("Должник не выбран")
        self.lbl_case_no.setObjectName("caseHeadline")
        self.lbl_case_no.setWordWrap(True)
        i_lay.addWidget(self.lbl_case_no)

        def _add_kv(k_text: str):
            box = QVBoxLayout()
            box.setSpacing(1)
            k = QLabel(k_text)
            k.setObjectName("fieldKey")
            v = QLabel("—")
            v.setObjectName("fieldVal")
            v.setWordWrap(True)
            box.addWidget(k)
            box.addWidget(v)
            i_lay.addLayout(box)
            return v

        self.val_court = _add_kv("Суд:")
        self.val_pet_date = _add_kv("Дата принятия заявления:")
        self.val_dec_date = _add_kv("Дата признания банкротом:")
        self.val_ids = _add_kv("ИНН / СНИЛС:")
        self.val_contacts = _add_kv("Контакты должника:")
        lay.addWidget(info)

        lay.addStretch()

        # Bottom text buttons: Add & Edit debtor
        d_btns = QHBoxLayout()
        d_btns.setSpacing(8)

        btn_add_d = QPushButton("+ Добавить должника")
        btn_add_d.setObjectName("secondaryBtn")
        btn_add_d.clicked.connect(self._add_manual_debtor)
        d_btns.addWidget(btn_add_d)

        self.btn_edit_d = QPushButton("Изменить данные")
        self.btn_edit_d.setObjectName("secondaryBtn")
        self.btn_edit_d.clicked.connect(self._edit_current_debtor)
        d_btns.addWidget(self.btn_edit_d)
        lay.addLayout(d_btns)

        return card

    # -- Column 2: Enforcement Proceedings -----------------------------------

    def _build_col2_ips(self) -> QFrame:
        card = QFrame()
        card.setObjectName("columnCard")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(12)

        lbl = QLabel("2. Исполнительные производства (ИП)")
        lbl.setObjectName("columnTitle")
        lay.addWidget(lbl)

        # Action toolbar (only Scrape + Manual)
        bar = QHBoxLayout()
        bar.setSpacing(8)

        self.btn_scrape = QPushButton("Найти на сайте ФССП")
        self.btn_scrape.setObjectName("primaryBtn")
        ic_web = _qicon("fa5s.globe", "#FFFFFF")
        if ic_web:
            self.btn_scrape.setIcon(ic_web)
        self.btn_scrape.clicked.connect(self._scrape_from_fssp)
        bar.addWidget(self.btn_scrape)

        btn_manual_ip = QPushButton("+ Вручную")
        btn_manual_ip.setObjectName("secondaryBtn")
        btn_manual_ip.clicked.connect(self._add_manual_ip)
        bar.addWidget(btn_manual_ip)

        bar.addStretch()
        lay.addLayout(bar)

        # Scrollable OSP accordion container
        self.ip_scroll = QScrollArea()
        self.ip_scroll.setWidgetResizable(True)
        self.ip_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.ip_container = QWidget()
        self.ip_container.setObjectName("scrollContainer")
        self.ip_list_layout = QVBoxLayout(self.ip_container)
        self.ip_list_layout.setContentsMargins(0, 0, 4, 0)
        self.ip_list_layout.setSpacing(10)
        self.ip_list_layout.addStretch()
        self.ip_scroll.setWidget(self.ip_container)
        lay.addWidget(self.ip_scroll, 1)

        return card

    # -- Column 3: Document Type, Options & Generate -------------------------

    def _build_col3_output(self) -> QFrame:
        card = QFrame()
        card.setObjectName("columnCard")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(12)

        lbl = QLabel("3. Документ и результат")
        lbl.setObjectName("columnTitle")
        lay.addWidget(lbl)

        # Exactly 2 document types: End IP + Complaint stub
        self.card_end_ip = DocTypeCard(
            "end_ip",
            "Ходатайство об окончании ИП и отмене мер",
            "При реализации имущества гражданина (ст. 47, 96 ФЗ-229)",
            soon=False,
        )
        self.card_end_ip.clicked.connect(self._select_doc_kind)
        lay.addWidget(self.card_end_ip)

        self.card_complaint = DocTypeCard(
            "complaint",
            "Жалоба на бездействие пристава",
            "Шаблон жалобы будет добавлен в ближайшем обновлении",
            soon=True,
        )
        self.card_complaint.clicked.connect(self._select_doc_kind)
        lay.addWidget(self.card_complaint)

        self.card_end_ip.set_selected(True)

        # Build options (NO signature checkbox — automatic facsimile or underline!)
        lbl_opt = QLabel("Параметры сборки")
        lbl_opt.setObjectName("sectionLabel")
        lay.addWidget(lbl_opt)

        self.cb_save_docx = QCheckBox("Сохранить Word (.docx)")
        self.cb_save_docx.setChecked(self.settings.save_docx)
        self.cb_save_docx.toggled.connect(self._on_format_toggled)
        lay.addWidget(self.cb_save_docx)

        self.cb_merge_pdf = QCheckBox("Сохранить PDF (.pdf)")
        self.cb_merge_pdf.setChecked(self.settings.merge_pdf)
        self.cb_merge_pdf.toggled.connect(self._on_format_toggled)
        lay.addWidget(self.cb_merge_pdf)

        date_row = QHBoxLayout()
        lbl_dt = QLabel("Дата документа:")
        date_row.addWidget(lbl_dt)
        self.ed_doc_date = QLineEdit(datetime.now().strftime("%d.%m.%Y"))
        self.ed_doc_date.setMaximumWidth(120)
        date_row.addWidget(self.ed_doc_date)
        date_row.addStretch()
        lay.addLayout(date_row)

        # Summary box
        summary = QFrame()
        summary.setObjectName("infoBox")
        s_lay = QVBoxLayout(summary)
        s_lay.setContentsMargins(12, 12, 12, 12)
        s_lay.setSpacing(6)

        lbl_sum_h = QLabel("Итог")
        lbl_sum_h.setObjectName("sectionLabel")
        s_lay.addWidget(lbl_sum_h)

        self.lbl_sum_ips = QLabel("Выбрано дел: 0")
        self.lbl_sum_ips.setWordWrap(True)
        s_lay.addWidget(self.lbl_sum_ips)

        self.lbl_sum_bundles = QLabel("Будет сформировано комплектов: 0")
        self.lbl_sum_bundles.setWordWrap(True)
        s_lay.addWidget(self.lbl_sum_bundles)

        self.lbl_sum_sig = QLabel("")
        self.lbl_sum_sig.setObjectName("mutedLabel")
        self.lbl_sum_sig.setWordWrap(True)
        s_lay.addWidget(self.lbl_sum_sig)

        lay.addWidget(summary)
        lay.addStretch()

        # Action buttons
        self.btn_generate = QPushButton("Сформировать документы")
        self.btn_generate.setObjectName("primaryBtn")
        self.btn_generate.clicked.connect(self._generate_documents)
        lay.addWidget(self.btn_generate)

        self.btn_open_dir = QPushButton("Открыть папку")
        self.btn_open_dir.setObjectName("secondaryBtn")
        self.btn_open_dir.clicked.connect(self._open_output_dir)
        lay.addWidget(self.btn_open_dir)

        return card

    # ------------------------------------------------------------------ #
    # Navigation & Status
    # ------------------------------------------------------------------ #

    def _switch_tab(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        for i, btn in enumerate(self.nav_buttons):
            btn.setProperty("active", i == index)
            repolish(btn)
        if index == 1:
            self.journal_page.refresh()
        elif index == 2:
            self.osp_page.refresh()

    def _update_status_indicator(self) -> None:
        db_path = self.settings.resolved_arbitrum_db()
        sig_path = self.settings.resolved_signature_path()
        has_mgr = self.settings.has_manager_basics()

        arb_cnt = sum(1 for d in self.debtors if d.source == "arbitrum")
        loc_cnt = sum(1 for d in self.debtors if d.source == "local")

        if db_path and not self._db_error:
            self.db_banner.hide()
            ok = has_mgr
            color = "#15803D" if ok else "#B45309"
            ic = _qicon("fa5s.user-check" if ok else "fa5s.user-clock", color)
            if ic:
                self.btn_status.setIcon(ic)
            else:
                self.btn_status.setText("✓")
            tip = (
                f"База Arbitrum подключена ({arb_cnt} должн., локальных: {loc_cnt})\n"
                f"АУ: {self.settings.manager_fio or 'не заполнен'}\n"
                f"Подпись: {'факсимиле найдено' if sig_path else 'не найдена (будет прочерк)'}"
            )
            self.btn_status.setToolTip(tip)
        else:
            self.db_banner.show()
            if self._db_error:
                self.lbl_banner.setText(self._db_error)
            ic = _qicon("fa5s.exclamation-triangle", "#B45309")
            if ic:
                self.btn_status.setIcon(ic)
            else:
                self.btn_status.setText("!")
            self.btn_status.setToolTip("База Arbitrum не подключена. Нажмите для настройки.")

        if sig_path:
            self.lbl_sum_sig.setText("Подпись АУ: факсимиле (ставится автоматически)")
        else:
            self.lbl_sum_sig.setText("Подпись АУ: прочерк (факсимиле не загружено)")

    # ------------------------------------------------------------------ #
    # Debtors Loading & Selection
    # ------------------------------------------------------------------ #

    def _get_arb_db_mtime(self, db_path: Optional[str]) -> tuple[int, int]:
        if not db_path:
            return (0, 0)
        t_main = 0
        t_wal = 0
        try:
            if os.path.isfile(db_path):
                t_main = os.stat(db_path).st_mtime_ns
            wal = db_path + "-wal"
            if os.path.isfile(wal):
                t_wal = os.stat(wal).st_mtime_ns
        except OSError:
            pass
        return (t_main, t_wal)

    def _check_arbitrum_db_changed(self) -> None:
        db_path = self.settings.resolved_arbitrum_db()
        cur = self._get_arb_db_mtime(db_path)
        if cur != self._last_arb_mtime and cur != (0, 0):
            self._reload_debtors()

    def _reload_debtors(self, keep_key: str = "") -> None:
        prev_key = keep_key or (self.current_debtor.key if self.current_debtor else "")
        db_path = self.settings.resolved_arbitrum_db()
        self._last_arb_mtime = self._get_arb_db_mtime(db_path)
        arb_debtors: List[DebtorRecord] = []
        self._db_error = None

        if db_path:
            arb_debtors, self._db_error = read_arbitrum_debtors(db_path)
        else:
            self._db_error = "База Arbitrum (arbitrum.db) не найдена по стандартному пути."

        local_debtors = self.db.list_local_debtors()
        seen_keys = {d.key for d in arb_debtors}
        combined = [self.db.apply_profile_overrides(d) for d in arb_debtors]
        for ld in local_debtors:
            if ld.key not in seen_keys:
                combined.append(ld)

        combined.sort(key=lambda d: d.full_name.lower())
        self.debtors = combined

        self.combo_debtor.blockSignals(True)
        self.combo_debtor.clear()
        for d in self.debtors:
            self.combo_debtor.addItem(d.display_label, d.key)

        target_idx = 0 if self.debtors else -1
        if prev_key:
            for i, d in enumerate(self.debtors):
                if d.key == prev_key:
                    target_idx = i
                    break
        self.combo_debtor.setCurrentIndex(target_idx)
        self.combo_debtor.blockSignals(False)

        self._update_status_indicator()
        self._on_debtor_changed(target_idx)

    def _on_debtor_changed(self, index: int) -> None:
        if index < 0 or index >= len(self.debtors):
            self.current_debtor = None
            self.current_ips = []
            self._render_debtor_card()
            self._render_ip_groups()
            return

        self.current_debtor = self.debtors[index]
        self._render_debtor_card()
        self._load_ips_for_debtor()

    def _render_debtor_card(self) -> None:
        d = self.current_debtor
        self.btn_edit_d.setEnabled(d is not None)
        self.btn_scrape.setEnabled(d is not None)
        if not d:
            self.lbl_case_no.setText("Должник не выбран")
            for lbl in (self.val_court, self.val_pet_date, self.val_dec_date, self.val_ids, self.val_contacts):
                lbl.setText("—")
            return

        self.lbl_case_no.setText(f"Дело № {d.case_number}" if d.case_number else d.full_name)
        self.val_court.setText(d.court_name or "Не указан")

        self.val_pet_date.setText(d.petition_date or 'Не указана (нажмите «Изменить данные»)')
        self.val_pet_date.setObjectName("fieldVal" if d.petition_date else "fieldMissing")
        repolish(self.val_pet_date)

        self.val_dec_date.setText(d.decision_date or 'Не указана (нажмите «Изменить данные»)')
        self.val_dec_date.setObjectName("fieldVal" if d.decision_date else "fieldMissing")
        repolish(self.val_dec_date)

        ids_str = " / ".join(x for x in (d.inn, d.snils) if x) or "—"
        self.val_ids.setText(ids_str)

        contacts_str = " • ".join(x for x in (d.email, d.phone) if x) or "Не указаны (опционально)"
        self.val_contacts.setText(contacts_str)

    # ------------------------------------------------------------------ #
    # Enforcement Proceedings (Column 2)
    # ------------------------------------------------------------------ #

    def _load_ips_for_debtor(self) -> None:
        if not self.current_debtor:
            self.current_ips = []
            self._render_ip_groups()
            return
        ips = self.db.list_ips(self.current_debtor.key)
        # Re-evaluate current payment flag against current petition_date (preserving user's manual selection)
        for ip in ips:
            ip["_auto_select"] = False
        reclassify_all(ips, petition_date=self.current_debtor.petition_date)
        self.current_ips = ips
        self._render_ip_groups()

    def _render_ip_groups(self) -> None:
        self._clear_layout(self.ip_list_layout)
        self.osp_cards.clear()

        if not self.current_debtor:
            lbl = QLabel("Выберите должника слева или добавьте его вручную.")
            lbl.setObjectName("mutedLabel")
            lbl.setAlignment(Qt.AlignCenter)
            self.ip_list_layout.addWidget(lbl)
            self.ip_list_layout.addStretch()
            self._update_summary()
            return

        if not self.current_ips:
            empty = QFrame()
            empty.setObjectName("infoBox")
            e_lay = QVBoxLayout(empty)
            e_lay.setContentsMargins(20, 28, 20, 28)
            e_lay.setSpacing(6)
            t1 = QLabel("Исполнительные производства пока не добавлены")
            t1.setObjectName("sectionLabel")
            t1.setAlignment(Qt.AlignCenter)
            t2 = QLabel(
                "Нажмите «Найти на сайте ФССП» (автозаполнение + ввод капчи) или «+ Вручную»."
            )
            t2.setObjectName("mutedLabel")
            t2.setWordWrap(True)
            t2.setAlignment(Qt.AlignCenter)
            e_lay.addWidget(t1)
            e_lay.addWidget(t2)
            self.ip_list_layout.addWidget(empty)
            self.ip_list_layout.addStretch()
            self._update_summary()
            return

        grouped: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for ip in self.current_ips:
            code = ip.get("osp_code") or "00000"
            grouped[code].append(ip)

        for idx, (osp_code, ips) in enumerate(grouped.items()):
            saved_osp = self.db.get_osp(osp_code) or {}
            osp_name = saved_osp.get("name") or ips[0].get("osp_name") or f"ОСП (код {osp_code})"
            osp_addr = saved_osp.get("address") or ips[0].get("osp_address") or ""
            bailiff_fio = next((x.get("bailiff_fio") for x in ips if x.get("bailiff_fio")), "")
            known_b = [b["fio"] for b in self.db.list_bailiffs(osp_code)]

            card = OspGroupCard(
                osp_code=osp_code,
                osp_name=osp_name,
                osp_address=osp_addr,
                bailiff_fio=bailiff_fio,
                known_bailiffs=known_b,
                ips=ips,
                collapsed=(idx > 0),
            )
            card.ip_toggled.connect(self._on_ip_toggled)
            card.group_toggled.connect(self._on_group_toggled)
            card.bailiff_changed.connect(self._on_bailiff_changed)
            card.osp_edit_requested.connect(self._edit_osp_group)
            card.ip_edit_requested.connect(self._edit_ip)
            card.ip_delete_requested.connect(self._delete_ip)
            self.osp_cards.append(card)
            self.ip_list_layout.addWidget(card)

        self.ip_list_layout.addStretch()
        self._update_summary()

    def _on_ip_toggled(self, ip_id: int, checked: bool) -> None:
        self.db.set_ip_selected(ip_id, checked)
        for ip in self.current_ips:
            if int(ip.get("id") or 0) == ip_id:
                ip["selected"] = checked
        self._update_summary()

    def _on_group_toggled(self, osp_code: str, checked: bool) -> None:
        for ip in self.current_ips:
            if (ip.get("osp_code") or "00000") == osp_code:
                ip["selected"] = checked
                self.db.set_ip_selected(int(ip["id"]), checked)
        self._update_summary()

    def _on_bailiff_changed(self, osp_code: str, bailiff_fio: str) -> None:
        if not self.current_debtor:
            return
        self.db.update_osp_group_fields(
            self.current_debtor.key, osp_code, bailiff_fio=bailiff_fio
        )
        for ip in self.current_ips:
            if (ip.get("osp_code") or "00000") == osp_code:
                ip["bailiff_fio"] = bailiff_fio
        self._update_summary()

    def _edit_osp_group(self, osp_code: str, osp_name: str, osp_addr: str) -> None:
        saved = self.db.get_osp(osp_code) or {}
        dlg = OspEditDialog(osp_code, osp_name, osp_addr, saved.get("ufssp_name", ""), self)
        if dlg.exec() == OspEditDialog.Accepted and self.current_debtor:
            new_name = dlg.ed_name.text().strip()
            new_addr = dlg.ed_addr.text().strip()
            new_ufssp = dlg.ed_ufssp.text().strip()
            self.db.upsert_osp(osp_code, new_name, new_addr, ufssp_name=new_ufssp)
            self.db.update_osp_group_fields(
                self.current_debtor.key, osp_code, osp_name=new_name, osp_address=new_addr
            )
            self._load_ips_for_debtor()

    def _edit_ip(self, ip: Dict[str, Any]) -> None:
        if not self.current_debtor:
            return
        dlg = IpEditDialog(ip, petition_date=self.current_debtor.petition_date, parent=self)
        if dlg.exec() == IpEditDialog.Accepted:
            self.db.upsert_ip(self.current_debtor.key, dlg.ip)
            self._load_ips_for_debtor()

    def _delete_ip(self, ip_id: int) -> None:
        self.db.delete_ip(ip_id)
        self._load_ips_for_debtor()

    def _add_manual_ip(self) -> None:
        if not self.current_debtor:
            QMessageBox.information(self, "Выберите должника", "Сначала выберите должника в левой колонке.")
            return
        dlg = IpEditDialog(None, petition_date=self.current_debtor.petition_date, parent=self)
        if dlg.exec() == IpEditDialog.Accepted:
            self.db.upsert_ip(self.current_debtor.key, dlg.ip)
            self._load_ips_for_debtor()

    def _open_import_dialog(self) -> None:
        if not self.current_debtor:
            QMessageBox.information(self, "Выберите должника", "Сначала выберите должника в левой колонке.")
            return
        dlg = ImportFsspDialog(petition_date=self.current_debtor.petition_date, parent=self)
        if dlg.exec() == ImportFsspDialog.Accepted and dlg.parsed_items:
            for item in dlg.parsed_items:
                self.db.upsert_ip(self.current_debtor.key, item)
            self._load_ips_for_debtor()

    def _scrape_from_fssp(self) -> None:
        d = self.current_debtor
        if not d:
            return
        region_name, _ = resolve_region_and_ufssp(
            address=d.address, court_name=d.court_name, inn=d.inn
        )
        dlg = ScrapeProgressDialog(
            full_name=d.full_name,
            birth_date=d.birth_date,
            region_name=region_name,
            petition_date=d.petition_date,
            parent=self,
        )
        if dlg.exec() == ScrapeProgressDialog.Accepted:
            if not dlg.scraped_items:
                QMessageBox.information(
                    self, "ФССП", "По данному должнику исполнительные производства не найдены."
                )
                return
            for item in dlg.scraped_items:
                self.db.upsert_ip(d.key, item)
            self._load_ips_for_debtor()
            QMessageBox.information(
                self, "Готово", f"Загружено исполнительных производств: {len(dlg.scraped_items)}"
            )

    # ------------------------------------------------------------------ #
    # Column 3: Document Selection, Summary & Generation
    # ------------------------------------------------------------------ #

    def _on_format_toggled(self) -> None:
        self.settings.save_docx = self.cb_save_docx.isChecked()
        self.settings.merge_pdf = self.cb_merge_pdf.isChecked()
        self._update_summary()

    def _select_doc_kind(self, kind: str) -> None:
        self.selected_doc_kind = kind
        self.card_end_ip.set_selected(kind == "end_ip")
        self.card_complaint.set_selected(kind == "complaint")
        self._update_summary()

    def _collect_selected_osp_groups(self) -> List[Dict[str, Any]]:
        selected_ips = [ip for ip in self.current_ips if ip.get("selected")]
        by_osp: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for ip in selected_ips:
            by_osp[ip.get("osp_code") or "00000"].append(ip)

        groups: List[Dict[str, Any]] = []
        for osp_code, ips in by_osp.items():
            saved = self.db.get_osp(osp_code) or {}
            osp_name = saved.get("name") or ips[0].get("osp_name") or f"ОСП (код {osp_code})"
            osp_addr = saved.get("address") or ips[0].get("osp_address") or ""
            ufssp = saved.get("ufssp_name") or ""
            bailiff = next((x.get("bailiff_fio") for x in ips if x.get("bailiff_fio")), "")
            groups.append({
                "osp_code": osp_code,
                "osp_name": osp_name,
                "osp_address": osp_addr,
                "ufssp_name": ufssp,
                "bailiff_fio": bailiff,
                "ips": ips,
            })
        return groups

    def _update_summary(self) -> None:
        if self.selected_doc_kind == "complaint":
            self.lbl_sum_ips.setText("Шаблон жалобы на бездействие пока в разработке.")
            self.lbl_sum_bundles.setText("Станет доступен в следующем обновлении.")
            self.btn_generate.setEnabled(False)
            self.btn_generate.setText("Скоро будет доступно")
            return

        groups = self._collect_selected_osp_groups()
        sel_ips = [ip for g in groups for ip in g["ips"]]
        active_cnt = sum(1 for ip in sel_ips if ip.get("status") != "ended_prior")
        prior_cnt = sum(1 for ip in sel_ips if ip.get("status") == "ended_prior")

        self.lbl_sum_ips.setText(f"Выбрано дел: {active_cnt} действующих, {prior_cnt} ранее оконченных")

        if not (self.cb_save_docx.isChecked() or self.cb_merge_pdf.isChecked()):
            self.lbl_sum_bundles.setText("Выберите хотя бы один формат: Word (.docx) или PDF (.pdf)")
            self.btn_generate.setEnabled(False)
            self.btn_generate.setText("Сформировать документы")
        elif not groups:
            self.lbl_sum_bundles.setText("Будет сформировано комплектов: 0")
            self.btn_generate.setEnabled(False)
            self.btn_generate.setText("Сформировать документы")
        else:
            names = [g["bailiff_fio"] or g["osp_name"] for g in groups]
            names_str = ", ".join(names[:2]) + (f" и ещё {len(names) - 2}" if len(names) > 2 else "")
            self.lbl_sum_bundles.setText(f"Будет сформировано комплектов: {len(groups)} ({names_str})")
            self.btn_generate.setEnabled(self.current_debtor is not None)
            self.btn_generate.setText("Сформировать документы")

    def _generate_documents(self) -> None:
        if not self.current_debtor or self.selected_doc_kind != "end_ip":
            return
        groups = self._collect_selected_osp_groups()
        if not groups:
            QMessageBox.warning(self, "Нет выбранных дел", "Отметьте хотя бы одно исполнительное производство.")
            return

        if not self.settings.manager_fio:
            res = QMessageBox.question(
                self,
                "Не заполнены реквизиты АУ",
                "ФИО финансового управляющего не заполнено. Открыть настройки сейчас?",
            )
            if res == QMessageBox.Yes:
                self._open_settings()
                return

        self.btn_generate.setEnabled(False)
        self.btn_generate.setText("Формирование...")

        self._gen_worker = _GenerateWorker(
            debtor=self.current_debtor,
            settings=self.settings,
            osp_groups=groups,
            doc_date=self.ed_doc_date.text().strip() or datetime.now().strftime("%d.%m.%Y"),
            attachment_pdfs=[],
            save_docx=self.cb_save_docx.isChecked(),
            merge_pdf=self.cb_merge_pdf.isChecked(),
        )
        self._gen_worker.finished_bundles.connect(self._on_generation_done)
        self._gen_worker.failed.connect(self._on_generation_failed)
        self._gen_worker.start()

    def _on_generation_done(self, bundles: List[GeneratedBundle]) -> None:
        self.last_generated_bundles = bundles
        self._update_summary()

        d = self.current_debtor
        doc_date = self.ed_doc_date.text().strip() or datetime.now().strftime("%d.%m.%Y")
        all_warnings: List[str] = []
        files_created: List[str] = []

        for b in bundles:
            if d:
                self.db.log_sent_document(
                    debtor_key=d.key,
                    debtor_fio=d.full_name,
                    case_number=d.case_number,
                    doc_kind="end_ip",
                    osp_code=b.osp_code,
                    osp_name=b.osp_name,
                    bailiff_fio=b.bailiff_fio,
                    doc_date=doc_date,
                    ip_numbers=b.ip_numbers,
                    docx_path=b.docx_path,
                    pdf_path=b.pdf_path,
                )
            if b.docx_path:
                files_created.append(os.path.basename(b.docx_path))
            if b.pdf_path:
                files_created.append(os.path.basename(b.pdf_path))
            all_warnings.extend(b.warnings)

        msg = f"Готово! Сформировано комплектов: {len(bundles)}\n\n" + "\n".join(f"• {f}" for f in files_created)
        if all_warnings:
            msg += "\n\nЗамечания:\n" + "\n".join(f"⚠ {w}" for w in dict.fromkeys(all_warnings))

        QMessageBox.information(self, "Документы сформированы", msg)

    def _on_generation_failed(self, err: str) -> None:
        self._update_summary()
        QMessageBox.critical(self, "Ошибка формирования", err)

    def _open_output_dir(self) -> None:
        if self.last_generated_bundles:
            p = self.last_generated_bundles[0].pdf_path or self.last_generated_bundles[0].docx_path
            if p and os.path.isdir(os.path.dirname(p)):
                os.startfile(os.path.dirname(p))
                return
        out = self.settings.output_dir
        if os.path.isdir(out):
            os.startfile(out)

    # ------------------------------------------------------------------ #
    # Fallback DB & Debtor Actions
    # ------------------------------------------------------------------ #

    def _pick_arbitrum_db(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Укажите arbitrum.db", "", "SQLite DB (*.db);;Все файлы (*.*)")
        if path:
            self.settings.arbitrum_db_override = path
            self._reload_debtors()

    def _import_backup_zip(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Выберите бэкап Arbitrum (.zip)", "", "ZIP архивы (*.zip)")
        if not path:
            return
        db_path, err = import_arbitrum_backup_zip(path)
        if err:
            QMessageBox.warning(self, "Импорт бэкапа", err)
            return
        if db_path:
            self.settings.arbitrum_db_override = db_path
            self._reload_debtors()

    def _add_manual_debtor(self) -> None:
        dlg = DebtorQuickEditDialog(None, self)
        if dlg.exec() == DebtorQuickEditDialog.Accepted and dlg.result_record:
            key = self.db.save_debtor_profile(dlg.result_record, is_local_only=True)
            self._reload_debtors(keep_key=key)

    def _edit_current_debtor(self) -> None:
        if not self.current_debtor:
            return
        dlg = DebtorQuickEditDialog(self.current_debtor, self)
        if dlg.exec() == DebtorQuickEditDialog.Accepted and dlg.result_record:
            is_local = self.current_debtor.source == "local"
            key = self.db.save_debtor_profile(dlg.result_record, is_local_only=is_local)
            self._reload_debtors(keep_key=key)

    def _open_settings(self) -> None:
        dlg = SettingsDialog(self.settings, self)
        dlg.settings_changed.connect(self._reload_debtors)
        dlg.exec()

    @staticmethod
    def _clear_layout(layout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
