"""Reusable UI cards for Arbitrum: Приставы matching the approved concept mockup."""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QRadioButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

try:
    import qtawesome as qta
except ImportError:
    qta = None

from ui.themes import repolish


def _icon(name: str, color: str = "#61548B"):
    if qta is not None:
        try:
            return qta.icon(name, color=color)
        except Exception:
            pass
    return None


def _fmt_size(path: str) -> str:
    try:
        sz = os.path.getsize(path)
    except OSError:
        return ""
    if sz >= 1024 * 1024:
        return f"{sz / (1024 * 1024):.1f} МБ"
    return f"{max(1, sz // 1024)} КБ"


class AttachmentDropCard(QFrame):
    """Drag&Drop PDF attachment card (Определение / Решение / Доп. файл)."""

    file_changed = Signal(str, str)  # slot, new_path ("" if cleared)

    def __init__(self, slot: str, title: str, parent=None) -> None:
        super().__init__(parent)
        self.slot = slot
        self.default_title = title
        self.file_path = ""
        self.setObjectName("attachCard")
        self.setProperty("loaded", False)
        self.setAcceptDrops(True)
        self.setCursor(Qt.PointingHandCursor)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 9, 10, 9)
        lay.setSpacing(8)

        self.lbl_icon = QLabel()
        self.lbl_icon.setFixedSize(26, 26)
        self.lbl_icon.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.lbl_icon)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(2)

        self.lbl_title = QLabel(title)
        self.lbl_title.setObjectName("attachTitle")
        self.lbl_title.setWordWrap(False)
        text_col.addWidget(self.lbl_title)

        self.lbl_sub = QLabel("Нажмите или перетащите PDF")
        self.lbl_sub.setObjectName("attachSub")
        self.lbl_sub.setProperty("loaded", False)
        text_col.addWidget(self.lbl_sub)
        lay.addLayout(text_col, 1)

        self.btn_clear = QPushButton("×")
        self.btn_clear.setObjectName("ghostIconBtn")
        self.btn_clear.setFixedSize(24, 24)
        self.btn_clear.setToolTip("Убрать файл")
        self.btn_clear.clicked.connect(self.clear_file)
        self.btn_clear.hide()
        lay.addWidget(self.btn_clear)

        self._refresh_visuals()

    def set_file(self, path: str, emit: bool = False) -> None:
        self.file_path = os.path.normpath(path) if path and os.path.isfile(path) else ""
        self._refresh_visuals()
        if emit:
            self.file_changed.emit(self.slot, self.file_path)

    def clear_file(self) -> None:
        self.set_file("", emit=True)

    def _refresh_visuals(self) -> None:
        loaded = bool(self.file_path and os.path.isfile(self.file_path))
        self.setProperty("loaded", loaded)
        self.lbl_sub.setProperty("loaded", loaded)
        if loaded:
            fname = os.path.basename(self.file_path)
            if len(fname) > 32:
                fname = fname[:29] + "..."
            self.lbl_title.setText(fname)
            self.lbl_title.setToolTip(self.file_path)
            self.lbl_sub.setText(f"Загружено, {_fmt_size(self.file_path)}")
            self.btn_clear.show()
            ic = _icon("fa5s.check-circle", "#15803D")
            if ic:
                self.lbl_icon.setPixmap(ic.pixmap(20, 20))
            else:
                self.lbl_icon.setText("✓")
        else:
            self.lbl_title.setText(self.default_title)
            self.lbl_title.setToolTip("Нажмите или перетащите PDF-файл сюда")
            self.lbl_sub.setText("Нажмите или перетащите PDF")
            self.btn_clear.hide()
            ic = _icon("fa5r.file-pdf", "#887CB0")
            if ic:
                self.lbl_icon.setPixmap(ic.pixmap(20, 20))
            else:
                self.lbl_icon.setText("📄")

        repolish(self)
        repolish(self.lbl_sub)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            path, _ = QFileDialog.getOpenFileName(
                self, f"Выберите PDF: {self.default_title}", "", "PDF файлы (*.pdf)"
            )
            if path:
                self.set_file(path, emit=True)
        super().mousePressEvent(event)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            for u in event.mimeData().urls():
                if u.isLocalFile() and u.toLocalFile().lower().endswith(".pdf"):
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        for u in event.mimeData().urls():
            if u.isLocalFile() and u.toLocalFile().lower().endswith(".pdf"):
                self.set_file(u.toLocalFile(), emit=True)
                event.acceptProposedAction()
                return


class IpRowWidget(QFrame):
    """Single enforcement proceeding row inside an OSP accordion."""

    toggled = Signal(int, bool)
    edit_requested = Signal(dict)
    delete_requested = Signal(int)

    def __init__(self, ip: Dict[str, Any], parent=None) -> None:
        super().__init__(parent)
        self.ip = dict(ip)
        self.setObjectName("ipRow")
        has_warn = bool(ip.get("is_current_payment") or ip.get("is_excluded"))
        self.setFixedHeight(78 if has_warn else 64)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 8, 10, 8)
        lay.setSpacing(10)

        self.cb = QCheckBox()
        self.cb.setChecked(bool(ip.get("selected", True)))
        self.cb.toggled.connect(self._on_toggled)
        lay.addWidget(self.cb, 0, Qt.AlignVCenter)

        # Middle text block
        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(2)

        ip_num = ip.get("ip_number") or ""
        ip_date = ip.get("ip_date") or ""
        title_str = f"{ip_num} от {ip_date}" if ip_date else ip_num
        self.lbl_title = QLabel(title_str)
        self.lbl_title.setObjectName("ipTitle")
        self.lbl_title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.lbl_title.setTextInteractionFlags(Qt.TextSelectableByMouse)
        text_col.addWidget(self.lbl_title)

        sub_parts = []
        if ip.get("status") == "ended_prior" and ip.get("end_reason"):
            sub_parts.append(f"Окончено: {ip['end_reason']}")
        else:
            dt = ip.get("doc_type") or ""
            dn = ip.get("doc_number") or ""
            dd = ip.get("doc_date") or ""
            basis = " ".join(x for x in (dt, f"№ {dn}" if dn else "", f"от {dd}" if dd else "") if x)
            if basis:
                sub_parts.append(basis)
            if ip.get("consolidated_ip"):
                sub_parts.append(f"сводное {ip['consolidated_ip']}")
            elif ip.get("has_fee"):
                sub_parts.append("исп. сбор")
        sub_text = " — ".join(sub_parts) if sub_parts else (ip.get("subject") or "Без описания")
        if len(sub_text) > 74:
            sub_text = sub_text[:71] + "..."

        self.lbl_sub = QLabel(sub_text)
        self.lbl_sub.setObjectName("ipSub")
        self.lbl_sub.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.lbl_sub.setWordWrap(False)
        self.lbl_sub.setToolTip(" — ".join(sub_parts) if sub_parts else (ip.get("subject") or ""))
        text_col.addWidget(self.lbl_sub)

        if ip.get("is_current_payment"):
            hint = QLabel("⚠ Дата после принятия заявления — проверьте, не текущий ли платёж")
            hint.setObjectName("ipWarnHint")
            text_col.addWidget(hint)
        elif ip.get("is_excluded"):
            hint = QLabel("⚠ Категория-исключение (алименты/имущество) — не оканчивается по ст. 96")
            hint.setObjectName("ipWarnHint")
            text_col.addWidget(hint)

        lay.addLayout(text_col, 1)

        # Right side: status badge + action icons
        right_col = QHBoxLayout()
        right_col.setContentsMargins(0, 0, 0, 0)
        right_col.setSpacing(4)

        badge_text, badge_kind = self._badge_info(ip)
        self.badge = QLabel(badge_text)
        self.badge.setObjectName("statusBadge")
        self.badge.setProperty("kind", badge_kind)
        self.badge.setFixedHeight(22)
        self.badge.setAlignment(Qt.AlignCenter)
        right_col.addWidget(self.badge, 0, Qt.AlignVCenter)

        btn_edit = QPushButton()
        btn_edit.setObjectName("ghostIconBtn")
        btn_edit.setFixedSize(26, 26)
        btn_edit.setToolTip("Редактировать ИП")
        ic_e = _icon("fa5s.pen", "#61548B")
        if ic_e:
            btn_edit.setIcon(ic_e)
        else:
            btn_edit.setText("✎")
        btn_edit.clicked.connect(lambda: self.edit_requested.emit(self.ip))
        right_col.addWidget(btn_edit)

        btn_del = QPushButton()
        btn_del.setObjectName("ghostIconBtn")
        btn_del.setFixedSize(26, 26)
        btn_del.setToolTip("Удалить ИП")
        ic_d = _icon("fa5s.trash-alt", "#DC2626")
        if ic_d:
            btn_del.setIcon(ic_d)
        else:
            btn_del.setText("✕")
        btn_del.clicked.connect(lambda: self.delete_requested.emit(int(self.ip.get("id") or 0)))
        right_col.addWidget(btn_del)

        lay.addLayout(right_col)

    @staticmethod
    def _badge_info(ip: Dict[str, Any]) -> tuple[str, str]:
        if ip.get("is_current_payment"):
            return "Текущий платёж?", "danger"
        if ip.get("is_excluded"):
            return "Исключение", "danger"
        st = ip.get("status") or "active"
        if st == "ended_prior":
            return "Ранее окончено", "ended"
        if st == "fee_or_consolidated":
            return "Сбор / Сводное", "fee"
        return "Действующее", "active"

    def _on_toggled(self, checked: bool) -> None:
        self.ip["selected"] = checked
        self.toggled.emit(int(self.ip.get("id") or 0), checked)

    def set_checked_silent(self, checked: bool) -> None:
        self.cb.blockSignals(True)
        self.cb.setChecked(checked)
        self.ip["selected"] = checked
        self.cb.blockSignals(False)


class OspGroupCard(QFrame):
    """Collapsible accordion card for a single OSP (Отдел судебных приставов)."""

    ip_toggled = Signal(int, bool)
    group_toggled = Signal(str, bool)  # osp_code, checked
    bailiff_changed = Signal(str, str)  # osp_code, bailiff_fio
    osp_edit_requested = Signal(str, str, str)  # osp_code, osp_name, osp_address
    ip_edit_requested = Signal(dict)
    ip_delete_requested = Signal(int)

    def __init__(
        self,
        osp_code: str,
        osp_name: str,
        osp_address: str,
        bailiff_fio: str,
        known_bailiffs: List[str],
        ips: List[Dict[str, Any]],
        collapsed: bool = False,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.osp_code = osp_code
        self.osp_name = osp_name
        self.osp_address = osp_address
        self._collapsed = collapsed
        self.row_widgets: List[IpRowWidget] = []

        self.setObjectName("ospCard")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Header
        self.header = QFrame()
        self.header.setObjectName("ospHeader")
        self.header.setProperty("collapsed", collapsed)
        h_lay = QHBoxLayout(self.header)
        h_lay.setContentsMargins(10, 9, 10, 9)
        h_lay.setSpacing(8)

        self.btn_toggle = QPushButton("▶" if collapsed else "▼")
        self.btn_toggle.setObjectName("ospToggleBtn")
        self.btn_toggle.setFixedSize(24, 24)
        self.btn_toggle.clicked.connect(self.toggle_collapse)
        h_lay.addWidget(self.btn_toggle)

        self.cb_group = QCheckBox()
        self.cb_group.setToolTip("Выбрать / снять все ИП этого ОСП")
        all_checked = bool(ips) and all(bool(x.get("selected", True)) for x in ips)
        self.cb_group.setChecked(all_checked)
        self.cb_group.clicked.connect(self._on_group_checkbox_clicked)
        h_lay.addWidget(self.cb_group)

        title_col = QVBoxLayout()
        title_col.setContentsMargins(0, 0, 0, 0)
        title_col.setSpacing(1)

        self.lbl_name = QLabel(osp_name or f"ОСП (код {osp_code})")
        self.lbl_name.setObjectName("ospName")
        self.lbl_name.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.lbl_name.setWordWrap(True)
        title_col.addWidget(self.lbl_name)

        sub = osp_address or f"Код отдела: {osp_code} • дел: {len(ips)}"
        self.lbl_addr = QLabel(sub)
        self.lbl_addr.setObjectName("ospAddr")
        self.lbl_addr.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.lbl_addr.setWordWrap(True)
        title_col.addWidget(self.lbl_addr)
        h_lay.addLayout(title_col, 1)

        # Right column in OSP header: Edit button on top, full-width Bailiff selector below
        right_hdr = QVBoxLayout()
        right_hdr.setContentsMargins(0, 0, 0, 0)
        right_hdr.setSpacing(4)

        top_right = QHBoxLayout()
        top_right.setContentsMargins(0, 0, 0, 0)
        top_right.addStretch()

        btn_edit_osp = QPushButton()
        btn_edit_osp.setObjectName("ghostIconBtn")
        btn_edit_osp.setFixedSize(24, 24)
        btn_edit_osp.setToolTip("Редактировать название и адрес ОСП")
        ic_e = _icon("fa5s.pen", "#61548B")
        if ic_e:
            btn_edit_osp.setIcon(ic_e)
        else:
            btn_edit_osp.setText("✎")
        btn_edit_osp.clicked.connect(
            lambda: self.osp_edit_requested.emit(self.osp_code, self.osp_name, self.osp_address)
        )
        top_right.addWidget(btn_edit_osp)
        right_hdr.addLayout(top_right)

        # Bailiff selector (editable ComboBox)
        self.combo_bailiff = QComboBox()
        self.combo_bailiff.setEditable(True)
        self.combo_bailiff.view().setAutoFillBackground(True)
        self.combo_bailiff.setMinimumWidth(155)
        self.combo_bailiff.setMaximumWidth(185)
        self.combo_bailiff.lineEdit().setPlaceholderText("Пристав (ФИО)...")
        items_b = []
        if bailiff_fio:
            items_b.append(bailiff_fio)
        for b in known_bailiffs:
            if b and b not in items_b:
                items_b.append(b)
        self.combo_bailiff.addItems(items_b)
        if bailiff_fio:
            self.combo_bailiff.setCurrentText(bailiff_fio)
        else:
            self.combo_bailiff.setCurrentIndex(-1)
            self.combo_bailiff.setEditText("")
        self.combo_bailiff.currentTextChanged.connect(
            lambda txt: self.bailiff_changed.emit(self.osp_code, txt.strip())
        )
        right_hdr.addWidget(self.combo_bailiff)
        h_lay.addLayout(right_hdr)

        outer.addWidget(self.header)

        # Body
        self.body = QWidget()
        b_lay = QVBoxLayout(self.body)
        b_lay.setContentsMargins(0, 0, 0, 0)
        b_lay.setSpacing(0)

        for ip in ips:
            row_w = IpRowWidget(ip)
            row_w.toggled.connect(self._on_row_toggled)
            row_w.edit_requested.connect(self.ip_edit_requested.emit)
            row_w.delete_requested.connect(self.ip_delete_requested.emit)
            self.row_widgets.append(row_w)
            b_lay.addWidget(row_w)

        self.body.setVisible(not collapsed)
        outer.addWidget(self.body)

    def toggle_collapse(self) -> None:
        self._collapsed = not self._collapsed
        self.body.setVisible(not self._collapsed)
        self.btn_toggle.setText("▶" if self._collapsed else "▼")
        self.header.setProperty("collapsed", self._collapsed)
        repolish(self.header)

    def _on_group_checkbox_clicked(self, checked: bool) -> None:
        for rw in self.row_widgets:
            rw.set_checked_silent(checked)
        self.group_toggled.emit(self.osp_code, checked)

    def _on_row_toggled(self, ip_id: int, checked: bool) -> None:
        all_checked = bool(self.row_widgets) and all(rw.cb.isChecked() for rw in self.row_widgets)
        self.cb_group.blockSignals(True)
        self.cb_group.setChecked(all_checked)
        self.cb_group.blockSignals(False)
        self.ip_toggled.emit(ip_id, checked)


class DocTypeCard(QFrame):
    """Radio card for document type selection (with optional 'Скоро' badge)."""

    clicked = Signal(str)

    def __init__(self, key: str, title: str, subtitle: str = "", soon: bool = False, parent=None) -> None:
        super().__init__(parent)
        self.key = key
        self.soon = soon
        self.setObjectName("docTypeCard")
        self.setProperty("selected", False)
        self.setCursor(Qt.PointingHandCursor)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(8)

        self.radio = QRadioButton()
        self.radio.setFocusPolicy(Qt.NoFocus)
        self.radio.clicked.connect(lambda: self.clicked.emit(self.key))
        lay.addWidget(self.radio, 0, Qt.AlignTop)

        col = QVBoxLayout()
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(2)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(6)

        lbl = QLabel(title)
        lbl.setWordWrap(True)
        lbl.setStyleSheet("font-weight: 600;")
        top.addWidget(lbl, 1)

        if soon:
            badge = QLabel("Скоро")
            badge.setObjectName("soonBadge")
            top.addWidget(badge, 0, Qt.AlignTop)

        col.addLayout(top)
        if subtitle:
            sub = QLabel(subtitle)
            sub.setObjectName("mutedLabel")
            sub.setWordWrap(True)
            col.addWidget(sub)

        lay.addLayout(col, 1)

    def set_selected(self, selected: bool) -> None:
        self.radio.setChecked(selected)
        self.setProperty("selected", selected)
        repolish(self)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self.key)
        super().mousePressEvent(event)
