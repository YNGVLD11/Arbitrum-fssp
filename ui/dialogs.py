"""Dialogs for importing FSSP data, editing IPs/debtors/OSPs, PDF preview, and Playwright scraping."""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.arbitrum_reader import DebtorRecord, make_debtor_key, resolve_region_and_ufssp
from core.fssp_parser import classify_proceeding, extract_osp_code, parse_file, parse_free_text
from core.fssp_scraper import fetch_fssp_proceedings
from ui.themes import get_app_icon


class ImportFsspDialog(QDialog):
    """Universal importer: paste raw text from fssp.gov.ru OR load .html/.pdf/.docx/.csv/.txt."""

    def __init__(self, petition_date: str = "", parent=None) -> None:
        super().__init__(parent)
        self.petition_date = petition_date
        self.parsed_items: List[Dict[str, Any]] = []

        self.setWindowTitle("Импорт исполнительных производств (ФССП / Госуслуги)")
        self.setWindowIcon(get_app_icon())
        self.resize(860, 620)
        self.setAcceptDrops(True)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(10)

        hint = QLabel(
            "Вставьте скопированную таблицу со страницы ФССП (Ctrl+A → Ctrl+C → Ctrl+V) "
            "или загрузите файл (.pdf с Госуслуг, .html, .docx, .csv, .txt):"
        )
        hint.setWordWrap(True)
        lay.addWidget(hint)

        bar = QHBoxLayout()
        btn_file = QPushButton("Загрузить файл (.pdf / .html / .docx / .csv / .txt)")
        btn_file.setObjectName("secondaryBtn")
        btn_file.clicked.connect(self._choose_file)
        bar.addWidget(btn_file)

        btn_parse = QPushButton("Распознать текст")
        btn_parse.setObjectName("primaryBtn")
        btn_parse.clicked.connect(self._parse_text_box)
        bar.addWidget(btn_parse)

        bar.addStretch()
        self.lbl_count = QLabel("Распознано: 0")
        self.lbl_count.setObjectName("sectionLabel")
        bar.addWidget(self.lbl_count)
        lay.addLayout(bar)

        self.text_edit = QPlainTextEdit()
        self.text_edit.setPlaceholderText(
            "Вставьте сюда текст с сайта fssp.gov.ru или перетащите файл в это окно..."
        )
        self.text_edit.setMaximumHeight(165)
        lay.addWidget(self.text_edit)

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(
            ["Номер ИП", "Дата ИП", "Основание", "Статус", "ОСП", "Пристав"]
        )
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        lay.addWidget(self.table, 1)

        btns = QHBoxLayout()
        btns.addStretch()
        btn_cancel = QPushButton("Отмена")
        btn_cancel.setObjectName("secondaryBtn")
        btn_cancel.clicked.connect(self.reject)
        btns.addWidget(btn_cancel)

        self.btn_add = QPushButton("Добавить в список")
        self.btn_add.setObjectName("primaryBtn")
        self.btn_add.setEnabled(False)
        self.btn_add.clicked.connect(self.accept)
        btns.addWidget(self.btn_add)
        lay.addLayout(btns)

    def _choose_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Выберите файл с данными ИП",
            "",
            "Все поддерживаемые (*.pdf *.html *.htm *.docx *.csv *.txt);;Все файлы (*.*)",
        )
        if path:
            self._load_file(path)

    def _load_file(self, path: str) -> None:
        items, err = parse_file(path, petition_date=self.petition_date)
        if err:
            QMessageBox.warning(self, "Ошибка чтения файла", err)
            return
        self._populate_preview(items)

    def _parse_text_box(self) -> None:
        txt = self.text_edit.toPlainText().strip()
        if not txt:
            QMessageBox.information(self, "Нет текста", "Вставьте текст с сайта ФССП или выберите файл.")
            return
        items = parse_free_text(txt, petition_date=self.petition_date)
        self._populate_preview(items)
        if not items:
            QMessageBox.information(
                self,
                "ИП не найдены",
                "В тексте не найдено номеров исполнительных производств (формата 123456/22/54006-ИП).",
            )

    def _populate_preview(self, items: List[Dict[str, Any]]) -> None:
        self.parsed_items = items
        self.table.setRowCount(len(items))
        for r, ip in enumerate(items):
            basis = " ".join(x for x in (ip.get("doc_type"), f"№ {ip['doc_number']}" if ip.get("doc_number") else "") if x)
            status_map = {
                "active": "Действующее",
                "fee_or_consolidated": "Сбор / Сводное",
                "ended_prior": "Ранее окончено",
            }
            st_lbl = status_map.get(ip.get("status", "active"), "Действующее")
            if ip.get("is_current_payment"):
                st_lbl = "⚠ Текущий платёж?"
            elif ip.get("is_excluded"):
                st_lbl = "⚠ Исключение"

            vals = [
                ip.get("ip_number", ""),
                ip.get("ip_date", ""),
                basis,
                st_lbl,
                ip.get("osp_name", ""),
                ip.get("bailiff_fio", ""),
            ]
            for c, val in enumerate(vals):
                self.table.setItem(r, c, QTableWidgetItem(str(val)))

        self.lbl_count.setText(f"Распознано: {len(items)}")
        self.btn_add.setEnabled(len(items) > 0)

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            return
        event.ignore()

    def dropEvent(self, event) -> None:
        for u in event.mimeData().urls():
            if u.isLocalFile():
                self._load_file(u.toLocalFile())
                event.acceptProposedAction()
                return


class IpEditDialog(QDialog):
    """Add or edit a single Enforcement Proceeding (ИП)."""

    def __init__(self, ip: Optional[Dict[str, Any]] = None, petition_date: str = "", parent=None) -> None:
        super().__init__(parent)
        self.ip = dict(ip or {})
        self.petition_date = petition_date
        self.setWindowTitle("Редактирование ИП" if ip else "Добавить исполнительное производство")
        self.setWindowIcon(get_app_icon())
        self.resize(540, 520)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(10)

        form = QFormLayout()
        form.setSpacing(8)

        self.ed_ip_num = QLineEdit(self.ip.get("ip_number", ""))
        self.ed_ip_num.setPlaceholderText("189421/22/54006-ИП")
        form.addRow("Номер ИП *:", self.ed_ip_num)

        self.ed_ip_date = QLineEdit(self.ip.get("ip_date", ""))
        self.ed_ip_date.setPlaceholderText("ДД.ММ.ГГГГ")
        form.addRow("Дата возбуждения:", self.ed_ip_date)

        self.ed_osp_name = QLineEdit(self.ip.get("osp_name", ""))
        self.ed_osp_name.setPlaceholderText("ОСП по Ленинскому району г. Новосибирска")
        form.addRow("Отдел приставов (ОСП):", self.ed_osp_name)

        self.ed_osp_addr = QLineEdit(self.ip.get("osp_address", ""))
        self.ed_osp_addr.setPlaceholderText("630079, Новосибирская обл., г. Новосибирск, ул. Титова, д. 41/1")
        form.addRow("Адрес ОСП:", self.ed_osp_addr)

        self.ed_bailiff = QLineEdit(self.ip.get("bailiff_fio", ""))
        self.ed_bailiff.setPlaceholderText("Новикова А. А.")
        form.addRow("Пристав-исполнитель:", self.ed_bailiff)

        self.ed_doc_type = QComboBox()
        self.ed_doc_type.setEditable(True)
        self.ed_doc_type.addItems([
            "Судебный приказ",
            "Исполнительный лист",
            "Постановление судебного пристава-исполнителя",
            "Исполнительная надпись нотариуса",
            "Акт органа",
        ])
        self.ed_doc_type.setCurrentText(self.ip.get("doc_type") or "Судебный приказ")
        form.addRow("Вид документа:", self.ed_doc_type)

        self.ed_doc_date = QLineEdit(self.ip.get("doc_date", ""))
        self.ed_doc_date.setPlaceholderText("ДД.ММ.ГГГГ")
        form.addRow("Дата исп. документа:", self.ed_doc_date)

        self.ed_doc_num = QLineEdit(self.ip.get("doc_number", ""))
        self.ed_doc_num.setPlaceholderText("2-1243/2022-6-5")
        form.addRow("Номер исп. документа:", self.ed_doc_num)

        self.ed_doc_issuer = QLineEdit(self.ip.get("doc_issuer", ""))
        self.ed_doc_issuer.setPlaceholderText("Судебный участок № 5 Ленинского судебного района г. Новосибирска")
        form.addRow("Кем выдан:", self.ed_doc_issuer)

        self.ed_consolidated = QLineEdit(self.ip.get("consolidated_ip", ""))
        self.ed_consolidated.setPlaceholderText("Например: 377235/22/54006-СД (если сводное)")
        form.addRow("Сводное ИП:", self.ed_consolidated)

        self.ed_end_reason = QLineEdit(self.ip.get("end_reason", ""))
        self.ed_end_reason.setPlaceholderText("Например: ст. 46 ч. 1 п. 3 (если ранее окончено)")
        form.addRow("Причина окончания:", self.ed_end_reason)

        self.combo_status = QComboBox()
        self.combo_status.addItem("Действующее", "active")
        self.combo_status.addItem("Сбор / Сводное (действующее)", "fee_or_consolidated")
        self.combo_status.addItem("Ранее окончено (ст. 46 и др.)", "ended_prior")
        cur_st = self.ip.get("status") or "active"
        idx = self.combo_status.findData(cur_st)
        if idx >= 0:
            self.combo_status.setCurrentIndex(idx)
        form.addRow("Статус:", self.combo_status)

        self.cb_fee = QCheckBox("Включает исполнительский сбор")
        self.cb_fee.setChecked(bool(self.ip.get("has_fee", False)))
        form.addRow("", self.cb_fee)

        self.cb_current = QCheckBox("Пометить как «Текущий платёж» (не оканчивается)")
        self.cb_current.setChecked(bool(self.ip.get("is_current_payment", False)))
        form.addRow("", self.cb_current)

        lay.addLayout(form)

        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Save).setText("Сохранить")
        bb.button(QDialogButtonBox.Cancel).setText("Отмена")
        bb.accepted.connect(self._on_save)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _on_save(self) -> None:
        num = self.ed_ip_num.text().strip()
        if not num:
            QMessageBox.warning(self, "Не заполнено поле", "Укажите номер исполнительного производства.")
            return
        osp_code = extract_osp_code(num) or self.ip.get("osp_code") or "00000"
        osp_name = self.ed_osp_name.text().strip() or f"ОСП (код {osp_code})"
        osp_addr = self.ed_osp_addr.text().strip()
        region_name, ufssp_name = resolve_region_and_ufssp(osp_code=osp_code, address=osp_addr)

        self.ip.update({
            "ip_number": num.upper(),
            "ip_date": self.ed_ip_date.text().strip(),
            "osp_code": osp_code,
            "osp_name": osp_name,
            "osp_address": osp_addr,
            "region_name": region_name,
            "ufssp_name": ufssp_name,
            "bailiff_fio": self.ed_bailiff.text().strip(),
            "doc_type": self.ed_doc_type.currentText().strip(),
            "doc_date": self.ed_doc_date.text().strip(),
            "doc_number": self.ed_doc_num.text().strip(),
            "doc_issuer": self.ed_doc_issuer.text().strip(),
            "consolidated_ip": self.ed_consolidated.text().strip().upper(),
            "end_reason": self.ed_end_reason.text().strip(),
            "status": self.combo_status.currentData(),
            "has_fee": self.cb_fee.isChecked(),
            "is_current_payment": self.cb_current.isChecked(),
            "is_excluded": False,
            "selected": not self.cb_current.isChecked(),
        })
        self.accept()


class DebtorQuickEditDialog(QDialog):
    """Add a local debtor (when Arbitrum DB is absent) or edit local overrides (dates/phone/email)."""

    def __init__(self, debtor: Optional[DebtorRecord] = None, parent=None) -> None:
        super().__init__(parent)
        self.debtor = debtor
        self.result_record: Optional[DebtorRecord] = None

        is_edit = debtor is not None
        self.setWindowTitle("Данные должника (локально в Приставах)" if is_edit else "Добавить должника вручную")
        self.setWindowIcon(get_app_icon())
        self.resize(500, 480)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(10)

        if is_edit and debtor.source == "arbitrum":
            note = QLabel(
                "Изменения сохраняются только в локальной базе fssp.db — основная база Арбитрума не затрагивается."
            )
            note.setObjectName("mutedLabel")
            note.setWordWrap(True)
            lay.addWidget(note)

        form = QFormLayout()
        form.setSpacing(8)
        d = debtor

        self.ed_fio = QLineEdit(d.full_name if d else "")
        self.ed_case = QLineEdit(d.case_number if d else "")
        self.ed_court = QLineEdit(d.court_name if d else "")
        self.ed_pet_date = QLineEdit(d.petition_date if d else "")
        self.ed_pet_date.setPlaceholderText("ДД.ММ.ГГГГ")
        self.ed_dec_date = QLineEdit(d.decision_date if d else "")
        self.ed_dec_date.setPlaceholderText("ДД.ММ.ГГГГ")
        self.ed_birth_date = QLineEdit(d.birth_date if d else "")
        self.ed_birth_date.setPlaceholderText("ДД.ММ.ГГГГ")
        self.ed_birth_place = QLineEdit(d.birth_place if d else "")
        self.ed_address = QLineEdit(d.address if d else "")
        self.ed_inn = QLineEdit(d.inn if d else "")
        self.ed_snils = QLineEdit(d.snils if d else "")
        self.ed_phone = QLineEdit(d.phone if d else "")
        self.ed_phone.setPlaceholderText("+7 (999) 000-00-00")
        self.ed_email = QLineEdit(d.email if d else "")
        self.ed_email.setPlaceholderText("debtor@mail.ru")

        form.addRow("ФИО должника *:", self.ed_fio)
        form.addRow("Номер дела:", self.ed_case)
        form.addRow("Арбитражный суд:", self.ed_court)
        form.addRow("Дата принятия заявления:", self.ed_pet_date)
        form.addRow("Дата признания банкротом:", self.ed_dec_date)
        form.addRow("Дата рождения:", self.ed_birth_date)
        form.addRow("Место рождения:", self.ed_birth_place)
        form.addRow("Адрес регистрации:", self.ed_address)
        form.addRow("ИНН:", self.ed_inn)
        form.addRow("СНИЛС:", self.ed_snils)
        form.addRow("Телефон должника:", self.ed_phone)
        form.addRow("Email должника:", self.ed_email)
        lay.addLayout(form)

        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Save).setText("Сохранить")
        bb.button(QDialogButtonBox.Cancel).setText("Отмена")
        bb.accepted.connect(self._on_save)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _on_save(self) -> None:
        fio = self.ed_fio.text().strip()
        if not fio:
            QMessageBox.warning(self, "Не заполнено поле", "Укажите ФИО должника.")
            return
        inn = self.ed_inn.text().strip()
        case_num = self.ed_case.text().strip()
        key = self.debtor.key if self.debtor else make_debtor_key(inn, case_num, fio)
        self.result_record = DebtorRecord(
            key=key,
            full_name=fio,
            source=self.debtor.source if self.debtor else "local",
            arbitrum_id=self.debtor.arbitrum_id if self.debtor else None,
            full_name_gen=self.debtor.full_name_gen if self.debtor else "",
            case_number=case_num,
            court_name=self.ed_court.text().strip(),
            petition_date=self.ed_pet_date.text().strip(),
            decision_date=self.ed_dec_date.text().strip(),
            birth_date=self.ed_birth_date.text().strip(),
            birth_place=self.ed_birth_place.text().strip(),
            address=self.ed_address.text().strip(),
            snils=self.ed_snils.text().strip(),
            inn=inn,
            phone=self.ed_phone.text().strip(),
            email=self.ed_email.text().strip(),
        )
        self.accept()


class OspEditDialog(QDialog):
    """Edit OSP name, postal address, and regional UFSSP title."""

    def __init__(self, code: str, name: str, address: str, ufssp: str = "", parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Редактирование ОСП (код {code})")
        self.setWindowIcon(get_app_icon())
        self.resize(500, 230)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        form = QFormLayout()
        form.setSpacing(8)

        self.ed_code = QLineEdit(code)
        self.ed_code.setReadOnly(bool(code))
        self.ed_name = QLineEdit(name)
        self.ed_addr = QLineEdit(address)
        self.ed_ufssp = QLineEdit(ufssp)
        self.ed_ufssp.setPlaceholderText("ГУФССП России по Новосибирской области")

        form.addRow("Код ОСП (5 цифр):", self.ed_code)
        form.addRow("Наименование ОСП *:", self.ed_name)
        form.addRow("Почтовый адрес:", self.ed_addr)
        form.addRow("ГУФССП / УФССП:", self.ed_ufssp)
        lay.addLayout(form)

        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Save).setText("Сохранить")
        bb.button(QDialogButtonBox.Cancel).setText("Отмена")
        bb.accepted.connect(self._on_save)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _on_save(self) -> None:
        if not self.ed_name.text().strip() or not self.ed_code.text().strip():
            QMessageBox.warning(self, "Не заполнено", "Укажите код и наименование ОСП.")
            return
        self.accept()


class _FsspScrapeWorker(QThread):
    status = Signal(str)
    finished_ok = Signal(list)
    failed = Signal(str)

    def __init__(self, full_name: str, birth_date: str, region_name: str, petition_date: str) -> None:
        super().__init__()
        self.full_name = full_name
        self.birth_date = birth_date
        self.region_name = region_name
        self.petition_date = petition_date

    def run(self) -> None:
        try:
            items = fetch_fssp_proceedings(
                full_name=self.full_name,
                birth_date=self.birth_date,
                region_name=self.region_name,
                petition_date=self.petition_date,
                status_callback=self.status.emit,
            )
            self.finished_ok.emit(items)
        except Exception as exc:
            self.failed.emit(str(exc))


class ScrapeProgressDialog(QDialog):
    """Modal progress dialog while Playwright opens fssp.gov.ru and waits for user captcha."""

    def __init__(self, full_name: str, birth_date: str, region_name: str, petition_date: str, parent=None) -> None:
        super().__init__(parent)
        self.scraped_items: List[Dict[str, Any]] = []
        self.setWindowTitle("Загрузка данных с сайта ФССП")
        self.setWindowIcon(get_app_icon())
        self.setFixedSize(460, 170)
        self.setModal(True)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 18, 18, 18)
        lay.setSpacing(12)

        self.lbl_status = QLabel("Подготовка браузера...")
        self.lbl_status.setWordWrap(True)
        lay.addWidget(self.lbl_status)

        pb = QProgressBar()
        pb.setRange(0, 0)
        lay.addWidget(pb)

        hint = QLabel("Если открылось окно с капчей — введите символы в браузере. Закройте браузер для отмены.")
        hint.setObjectName("mutedLabel")
        hint.setWordWrap(True)
        lay.addWidget(hint)

        self.worker = _FsspScrapeWorker(full_name, birth_date, region_name, petition_date)
        self.worker.status.connect(self.lbl_status.setText)
        self.worker.finished_ok.connect(self._on_ok)
        self.worker.failed.connect(self._on_fail)
        self.worker.start()

    def _on_ok(self, items: list) -> None:
        self.scraped_items = items
        self.accept()

    def _on_fail(self, err: str) -> None:
        QMessageBox.warning(self, "Загрузка ФССП", err)
        self.reject()


class PdfPreviewDialog(QDialog):
    """Built-in multi-page PDF preview with white paper rendering and vertical scrolling."""

    def __init__(self, pdf_path: str, parent=None) -> None:
        super().__init__(parent)
        self.pdf_path = pdf_path
        self.zoom = 1.1
        self.setWindowTitle(f"Предпросмотр — {os.path.basename(pdf_path)}")
        self.setWindowIcon(get_app_icon())
        self.resize(860, 780)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)

        bar = QHBoxLayout()
        self.btn_zoom_out = QPushButton("−")
        self.btn_zoom_out.setObjectName("secondaryBtn")
        self.btn_zoom_out.setFixedWidth(36)
        self.btn_zoom_out.clicked.connect(lambda: self._change_zoom(-0.15))
        bar.addWidget(self.btn_zoom_out)

        self.lbl_zoom = QLabel("110%")
        self.lbl_zoom.setMinimumWidth(46)
        self.lbl_zoom.setAlignment(Qt.AlignCenter)
        bar.addWidget(self.lbl_zoom)

        self.btn_zoom_in = QPushButton("+")
        self.btn_zoom_in.setObjectName("secondaryBtn")
        self.btn_zoom_in.setFixedWidth(36)
        self.btn_zoom_in.clicked.connect(lambda: self._change_zoom(0.15))
        bar.addWidget(self.btn_zoom_in)

        self.lbl_pages = QLabel("Страниц: 0")
        self.lbl_pages.setObjectName("mutedLabel")
        bar.addWidget(self.lbl_pages)

        bar.addStretch()

        btn_open = QPushButton("Открыть в системной программе")
        btn_open.setObjectName("primaryBtn")
        btn_open.clicked.connect(lambda: os.startfile(self.pdf_path))
        bar.addWidget(btn_open)
        lay.addLayout(bar)

        self.scroll = QScrollArea()
        self.scroll.setObjectName("previewScroll")
        self.scroll.setWidgetResizable(True)

        self.container = QWidget()
        self.container.setObjectName("previewContainer")
        self.pages_lay = QVBoxLayout(self.container)
        self.pages_lay.setContentsMargins(16, 16, 16, 16)
        self.pages_lay.setSpacing(14)
        self.pages_lay.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        self.scroll.setWidget(self.container)
        lay.addWidget(self.scroll, 1)

        from PySide6.QtPdf import QPdfDocument
        self.pdf_doc = QPdfDocument(self)
        self.pdf_doc.load(pdf_path)
        self._render_all_pages()

    def _change_zoom(self, delta: float) -> None:
        self.zoom = max(0.5, min(2.2, self.zoom + delta))
        self.lbl_zoom.setText(f"{int(round(self.zoom * 100))}%")
        self._render_all_pages()

    def _render_all_pages(self) -> None:
        while self.pages_lay.count():
            item = self.pages_lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()

        cnt = self.pdf_doc.pageCount()
        self.lbl_pages.setText(f"Страниц: {cnt}")
        if cnt <= 0:
            lbl = QLabel("Не удалось отобразить PDF.")
            lbl.setAlignment(Qt.AlignCenter)
            self.pages_lay.addWidget(lbl)
            return

        from PySide6.QtCore import QSize
        from PySide6.QtGui import QImage, QPainter, QPixmap

        for i in range(cnt):
            pt_size = self.pdf_doc.pagePointSize(i)
            target_sz = QSize(
                max(100, int(pt_size.width() * self.zoom)),
                max(100, int(pt_size.height() * self.zoom)),
            )
            rendered = self.pdf_doc.render(i, target_sz)
            # Composite onto solid white paper so black text is crisp (never dark/transparent)
            sheet = QImage(rendered.size(), QImage.Format_RGB32)
            sheet.fill(Qt.white)
            painter = QPainter(sheet)
            painter.drawImage(0, 0, rendered)
            painter.end()

            page_lbl = QLabel()
            page_lbl.setPixmap(QPixmap.fromImage(sheet))
            page_lbl.setStyleSheet("background-color: #FFFFFF; border: 1px solid #CBD5E1; padding: 0px;")
            page_lbl.setAlignment(Qt.AlignCenter)
            self.pages_lay.addWidget(page_lbl)
