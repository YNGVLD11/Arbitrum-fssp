"""OSP & Bailiffs directory management screen (Справочник ОСП)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.fssp_database import FsspDatabase
from ui.dialogs import OspEditDialog


class OspDirectoryPage(QWidget):
    def __init__(self, db: FsspDatabase, parent=None) -> None:
        super().__init__(parent)
        self.db = db
        self._current_osp_code = ""

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)

        splitter = QSplitter(Qt.Horizontal)
        splitter.setHandleWidth(12)

        # Left card: OSP table
        left = QFrame()
        left.setObjectName("columnCard")
        l_lay = QVBoxLayout(left)
        l_lay.setContentsMargins(16, 14, 16, 16)
        l_lay.setSpacing(10)

        l_top = QHBoxLayout()
        lbl_l = QLabel("Отделы судебных приставов (ОСП)")
        lbl_l.setObjectName("columnTitle")
        l_top.addWidget(lbl_l)
        l_top.addStretch()

        btn_add_osp = QPushButton("+ Добавить ОСП")
        btn_add_osp.setObjectName("primaryBtn")
        btn_add_osp.clicked.connect(self._add_osp)
        l_top.addWidget(btn_add_osp)

        btn_edit_osp = QPushButton("Редактировать")
        btn_edit_osp.setObjectName("secondaryBtn")
        btn_edit_osp.clicked.connect(self._edit_selected_osp)
        l_top.addWidget(btn_edit_osp)

        btn_del_osp = QPushButton("Удалить")
        btn_del_osp.setObjectName("dangerBtn")
        btn_del_osp.clicked.connect(self._delete_selected_osp)
        l_top.addWidget(btn_del_osp)
        l_lay.addLayout(l_top)

        self.tbl_osp = QTableWidget(0, 4)
        self.tbl_osp.setHorizontalHeaderLabels(["Код", "Наименование ОСП", "Адрес", "ГУФССП / УФССП"])
        hdr = self.tbl_osp.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.Stretch)
        hdr.setSectionResizeMode(3, QHeaderView.Stretch)
        self.tbl_osp.verticalHeader().setVisible(False)
        self.tbl_osp.setSelectionBehavior(QTableWidget.SelectRows)
        self.tbl_osp.setSelectionMode(QTableWidget.SingleSelection)
        self.tbl_osp.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tbl_osp.itemSelectionChanged.connect(self._on_osp_selected)
        l_lay.addWidget(self.tbl_osp, 1)

        # Right card: Bailiffs for selected OSP
        right = QFrame()
        right.setObjectName("columnCard")
        r_lay = QVBoxLayout(right)
        r_lay.setContentsMargins(16, 14, 16, 16)
        r_lay.setSpacing(10)

        r_top = QHBoxLayout()
        self.lbl_r = QLabel("Приставы-исполнители")
        self.lbl_r.setObjectName("columnTitle")
        r_top.addWidget(self.lbl_r)
        r_top.addStretch()
        r_lay.addLayout(r_top)

        self.list_bailiffs = QListWidget()
        r_lay.addWidget(self.list_bailiffs, 1)

        r_btns = QHBoxLayout()
        self.btn_add_b = QPushButton("+ Добавить пристава")
        self.btn_add_b.setObjectName("secondaryBtn")
        self.btn_add_b.setEnabled(False)
        self.btn_add_b.clicked.connect(self._add_bailiff)
        r_btns.addWidget(self.btn_add_b)

        self.btn_del_b = QPushButton("Удалить")
        self.btn_del_b.setObjectName("dangerBtn")
        self.btn_del_b.setEnabled(False)
        self.btn_del_b.clicked.connect(self._delete_bailiff)
        r_btns.addWidget(self.btn_del_b)
        r_lay.addLayout(r_btns)

        splitter.addWidget(left)
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 7)
        splitter.setStretchFactor(1, 3)
        root.addWidget(splitter)

        self.refresh()

    def refresh(self) -> None:
        osps = self.db.list_osps()
        self.tbl_osp.setRowCount(len(osps))
        for r, o in enumerate(osps):
            self.tbl_osp.setItem(r, 0, QTableWidgetItem(o.get("code", "")))
            self.tbl_osp.setItem(r, 1, QTableWidgetItem(o.get("name", "")))
            self.tbl_osp.setItem(r, 2, QTableWidgetItem(o.get("address", "")))
            self.tbl_osp.setItem(r, 3, QTableWidgetItem(o.get("ufssp_name", "")))
        self._load_bailiffs()

    def _on_osp_selected(self) -> None:
        sel = self.tbl_osp.selectedItems()
        if not sel:
            self._current_osp_code = ""
            self.btn_add_b.setEnabled(False)
            self.btn_del_b.setEnabled(False)
            self.list_bailiffs.clear()
            return
        row = self.tbl_osp.currentRow()
        self._current_osp_code = self.tbl_osp.item(row, 0).text()
        self.btn_add_b.setEnabled(True)
        self._load_bailiffs()

    def _load_bailiffs(self) -> None:
        self.list_bailiffs.clear()
        if not self._current_osp_code:
            self.btn_del_b.setEnabled(False)
            return
        items = self.db.list_bailiffs(self._current_osp_code)
        for b in items:
            txt = b["fio"]
            if b.get("phone"):
                txt += f"  ({b['phone']})"
            it = QListWidgetItem(txt)
            it.setData(Qt.UserRole, int(b["id"]))
            self.list_bailiffs.addItem(it)
        self.btn_del_b.setEnabled(len(items) > 0)

    def _add_osp(self) -> None:
        dlg = OspEditDialog("", "", "", "", self)
        if dlg.exec() == OspEditDialog.Accepted:
            self.db.upsert_osp(
                code=dlg.ed_code.text().strip(),
                name=dlg.ed_name.text().strip(),
                address=dlg.ed_addr.text().strip(),
                ufssp_name=dlg.ed_ufssp.text().strip(),
            )
            self.refresh()

    def _edit_selected_osp(self) -> None:
        row = self.tbl_osp.currentRow()
        if row < 0:
            return
        code = self.tbl_osp.item(row, 0).text()
        name = self.tbl_osp.item(row, 1).text()
        addr = self.tbl_osp.item(row, 2).text()
        ufssp = self.tbl_osp.item(row, 3).text()
        dlg = OspEditDialog(code, name, addr, ufssp, self)
        if dlg.exec() == OspEditDialog.Accepted:
            self.db.upsert_osp(
                code=code,
                name=dlg.ed_name.text().strip(),
                address=dlg.ed_addr.text().strip(),
                ufssp_name=dlg.ed_ufssp.text().strip(),
            )
            self.refresh()

    def _delete_selected_osp(self) -> None:
        row = self.tbl_osp.currentRow()
        if row < 0:
            return
        code = self.tbl_osp.item(row, 0).text()
        if QMessageBox.question(self, "Удалить ОСП", f"Удалить отдел {code} и его приставов из справочника?") == QMessageBox.Yes:
            self.db.delete_osp(code)
            self._current_osp_code = ""
            self.refresh()

    def _add_bailiff(self) -> None:
        if not self._current_osp_code:
            return
        fio, ok = QInputDialog.getText(self, "Добавить пристава", "ФИО пристава (например: Новикова А. А.):")
        if ok and fio.strip():
            self.db.upsert_bailiff(self._current_osp_code, fio.strip())
            self._load_bailiffs()

    def _delete_bailiff(self) -> None:
        it = self.list_bailiffs.currentItem()
        if not it:
            return
        bid = int(it.data(Qt.UserRole))
        self.db.delete_bailiff(bid)
        self._load_bailiffs()
