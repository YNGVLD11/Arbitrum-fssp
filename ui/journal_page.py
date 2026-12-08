"""Sent documents journal screen (Журнал отправок) with deadline tracking."""

from __future__ import annotations

import os
from datetime import datetime
from typing import Any, Dict

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.fssp_database import FsspDatabase
from core.fssp_parser import parse_ru_date


STATUS_LABELS = {
    "created": "Сформировано",
    "sent": "Отправлено",
    "completed": "ИП окончены",
}


class JournalPage(QWidget):
    def __init__(self, db: FsspDatabase, parent=None) -> None:
        super().__init__(parent)
        self.db = db

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(12)

        card = QFrame()
        card.setObjectName("columnCard")
        c_lay = QVBoxLayout(card)
        c_lay.setContentsMargins(16, 14, 16, 16)
        c_lay.setSpacing(12)

        top = QHBoxLayout()
        title = QLabel("Журнал сформированных документов")
        title.setObjectName("columnTitle")
        top.addWidget(title)
        top.addStretch()

        lbl_hint = QLabel("Если прошло ≥ 10 дней со дня отправки, а ИП не окончены — строка подсвечивается.")
        lbl_hint.setObjectName("mutedLabel")
        top.addWidget(lbl_hint)

        btn_refresh = QPushButton("Обновить")
        btn_refresh.setObjectName("secondaryBtn")
        btn_refresh.clicked.connect(self.refresh)
        top.addWidget(btn_refresh)
        c_lay.addLayout(top)

        self.table = QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels([
            "Дата",
            "Должник / Дело",
            "Документ",
            "ОСП / Пристав",
            "ИП",
            "Прошло",
            "Статус",
            "Действия",
        ])
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.Stretch)
        hdr.setSectionResizeMode(4, QHeaderView.Fixed)
        hdr.setSectionResizeMode(5, QHeaderView.Fixed)
        hdr.setSectionResizeMode(6, QHeaderView.Fixed)
        hdr.setSectionResizeMode(7, QHeaderView.Fixed)
        self.table.setColumnWidth(4, 46)
        self.table.setColumnWidth(5, 72)
        self.table.setColumnWidth(6, 155)
        self.table.setColumnWidth(7, 190)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(48)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        c_lay.addWidget(self.table, 1)

        root.addWidget(card)
        self.refresh()

    def refresh(self) -> None:
        rows = self.db.list_sent_documents()
        self.table.setRowCount(len(rows))
        today = datetime.now().date()

        for r, doc in enumerate(rows):
            doc_id = int(doc["id"])
            doc_date = doc.get("doc_date") or ""
            dt = parse_ru_date(doc_date)
            days = (today - dt.date()).days if dt else 0
            status = doc.get("status") or "created"
            overdue = days >= 10 and status != "completed"

            debtor_str = doc.get("debtor_fio") or ""
            if doc.get("case_number"):
                debtor_str += f"\n{doc['case_number']}"

            osp_str = doc.get("osp_name") or ""
            if doc.get("bailiff_fio"):
                osp_str += f"\n{doc['bailiff_fio']}"

            kind_lbl = "Окончание ИП" if doc.get("doc_kind") == "end_ip" else doc.get("doc_kind", "")
            days_lbl = f"{days} дн." + (" ⚠" if overdue else "")

            items = [
                QTableWidgetItem(doc_date),
                QTableWidgetItem(debtor_str),
                QTableWidgetItem(kind_lbl),
                QTableWidgetItem(osp_str),
                QTableWidgetItem(str(doc.get("ip_count") or 0)),
                QTableWidgetItem(days_lbl),
            ]
            for c, it in enumerate(items):
                if overdue and c == 5:
                    it.setForeground(QColor("#B45309"))
                self.table.setItem(r, c, it)

            # Status dropdown
            cb_st = QComboBox()
            for code, lbl in STATUS_LABELS.items():
                cb_st.addItem(lbl, code)
            idx = cb_st.findData(status)
            if idx >= 0:
                cb_st.setCurrentIndex(idx)
            cb_st.currentIndexChanged.connect(
                lambda _i, did=doc_id, combo=cb_st: self._change_status(did, combo.currentData())
            )
            self.table.setCellWidget(r, 6, cb_st)

            # Actions
            act_w = QWidget()
            a_lay = QHBoxLayout(act_w)
            a_lay.setContentsMargins(4, 2, 4, 2)
            a_lay.setSpacing(4)

            target_file = doc.get("pdf_path") or doc.get("docx_path") or ""
            btn_open = QPushButton("Открыть")
            btn_open.setObjectName("tableBtn")
            btn_open.setEnabled(bool(target_file and os.path.isfile(target_file)))
            btn_open.clicked.connect(lambda _c=False, p=target_file: self._open_path(p))
            a_lay.addWidget(btn_open)

            folder = os.path.dirname(target_file) if target_file else ""
            btn_dir = QPushButton("Папка")
            btn_dir.setObjectName("tableBtn")
            btn_dir.setEnabled(bool(folder and os.path.isdir(folder)))
            btn_dir.clicked.connect(lambda _c=False, p=folder: self._open_path(p))
            a_lay.addWidget(btn_dir)

            btn_del = QPushButton("✕")
            btn_del.setObjectName("ghostIconBtn")
            btn_del.setToolTip("Удалить запись из журнала")
            btn_del.clicked.connect(lambda _c=False, did=doc_id: self._delete_row(did))
            a_lay.addWidget(btn_del)

            self.table.setCellWidget(r, 7, act_w)

    def _change_status(self, doc_id: int, new_status: str) -> None:
        self.db.update_sent_status(doc_id, new_status)

    def _open_path(self, path: str) -> None:
        if path and os.path.exists(path):
            os.startfile(path)

    def _delete_row(self, doc_id: int) -> None:
        res = QMessageBox.question(self, "Удалить запись", "Удалить запись из журнала отправок?")
        if res == QMessageBox.Yes:
            self.db.delete_sent_document(doc_id)
            self.refresh()
