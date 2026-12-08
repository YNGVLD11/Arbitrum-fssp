"""Local SQLite database (fssp.db) for Arbitrum: Приставы.

Never writes to Arbitrum's arbitrum.db. Stores OSP directory, bailiffs,
per-debtor enforcement proceedings (ИП), attachments, local debtor overrides,
and sent documents history.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime
from typing import Any, Dict, Iterator, List, Optional

from core.arbitrum_reader import DebtorRecord, make_debtor_key
from core.logging_setup import get_logger
from core.paths import get_fssp_db_path

logger = get_logger(__name__)


class FsspDatabase:
    def __init__(self, db_path: Optional[str] = None) -> None:
        self.db_path = os.path.normpath(db_path or get_fssp_db_path())
        parent = os.path.dirname(self.db_path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        self._lock = threading.Lock()
        self._init_tables()

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path, check_same_thread=False, timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            conn.execute("PRAGMA journal_mode = WAL;")
            conn.execute("PRAGMA busy_timeout = 5000;")
        except sqlite3.Error:
            pass
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_tables(self) -> None:
        with self._lock, self._conn() as conn:
            cur = conn.cursor()

            cur.execute("""
                CREATE TABLE IF NOT EXISTS osp_directory (
                    code TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    address TEXT DEFAULT '',
                    ufssp_name TEXT DEFAULT '',
                    region_name TEXT DEFAULT '',
                    updated_at TEXT DEFAULT ''
                );
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS bailiffs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    osp_code TEXT NOT NULL,
                    fio TEXT NOT NULL,
                    phone TEXT DEFAULT '',
                    updated_at TEXT DEFAULT '',
                    UNIQUE(osp_code, fio)
                );
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS debtor_profiles (
                    debtor_key TEXT PRIMARY KEY,
                    is_local_only INTEGER DEFAULT 0,
                    full_name TEXT DEFAULT '',
                    full_name_gen TEXT DEFAULT '',
                    case_number TEXT DEFAULT '',
                    court_name TEXT DEFAULT '',
                    petition_date TEXT DEFAULT '',
                    decision_date TEXT DEFAULT '',
                    birth_date TEXT DEFAULT '',
                    birth_place TEXT DEFAULT '',
                    address TEXT DEFAULT '',
                    snils TEXT DEFAULT '',
                    inn TEXT DEFAULT '',
                    phone TEXT DEFAULT '',
                    email TEXT DEFAULT '',
                    updated_at TEXT DEFAULT ''
                );
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS debtor_attachments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    debtor_key TEXT NOT NULL,
                    slot TEXT NOT NULL,
                    file_path TEXT NOT NULL,
                    label TEXT DEFAULT '',
                    UNIQUE(debtor_key, slot, file_path)
                );
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS enforcement_proceedings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    debtor_key TEXT NOT NULL,
                    ip_number TEXT NOT NULL,
                    ip_date TEXT DEFAULT '',
                    osp_code TEXT DEFAULT '',
                    osp_name TEXT DEFAULT '',
                    osp_address TEXT DEFAULT '',
                    bailiff_fio TEXT DEFAULT '',
                    bailiff_phone TEXT DEFAULT '',
                    doc_type TEXT DEFAULT '',
                    doc_number TEXT DEFAULT '',
                    doc_date TEXT DEFAULT '',
                    doc_issuer TEXT DEFAULT '',
                    subject TEXT DEFAULT '',
                    amount_text TEXT DEFAULT '',
                    has_fee INTEGER DEFAULT 0,
                    fee_amount TEXT DEFAULT '',
                    consolidated_ip TEXT DEFAULT '',
                    end_reason TEXT DEFAULT '',
                    status TEXT DEFAULT 'active',
                    is_current_payment INTEGER DEFAULT 0,
                    is_excluded INTEGER DEFAULT 0,
                    selected INTEGER DEFAULT 1,
                    raw_text TEXT DEFAULT '',
                    created_at TEXT DEFAULT '',
                    UNIQUE(debtor_key, ip_number)
                );
            """)
            cur.execute(
                "CREATE INDEX IF NOT EXISTS idx_ep_debtor ON enforcement_proceedings(debtor_key);"
            )

            cur.execute("""
                CREATE TABLE IF NOT EXISTS sent_documents (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    debtor_key TEXT NOT NULL,
                    debtor_fio TEXT NOT NULL,
                    case_number TEXT DEFAULT '',
                    doc_kind TEXT NOT NULL,
                    osp_code TEXT DEFAULT '',
                    osp_name TEXT DEFAULT '',
                    bailiff_fio TEXT DEFAULT '',
                    doc_date TEXT DEFAULT '',
                    ip_count INTEGER DEFAULT 0,
                    ip_numbers_json TEXT DEFAULT '[]',
                    docx_path TEXT DEFAULT '',
                    pdf_path TEXT DEFAULT '',
                    status TEXT DEFAULT 'created',
                    created_at TEXT DEFAULT ''
                );
            """)

    # ------------------------------------------------------------------ #
    # OSP Directory & Bailiffs
    # ------------------------------------------------------------------ #

    def upsert_osp(
        self,
        code: str,
        name: str,
        address: str = "",
        ufssp_name: str = "",
        region_name: str = "",
    ) -> None:
        code = (code or "").strip()
        name = (name or "").strip()
        if not code or not name:
            return
        now = datetime.now().isoformat(timespec="seconds")
        with self._lock, self._conn() as conn:
            conn.execute(
                """
                INSERT INTO osp_directory (code, name, address, ufssp_name, region_name, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(code) DO UPDATE SET
                    name = CASE WHEN excluded.name != '' THEN excluded.name ELSE osp_directory.name END,
                    address = CASE WHEN excluded.address != '' THEN excluded.address ELSE osp_directory.address END,
                    ufssp_name = CASE WHEN excluded.ufssp_name != '' THEN excluded.ufssp_name ELSE osp_directory.ufssp_name END,
                    region_name = CASE WHEN excluded.region_name != '' THEN excluded.region_name ELSE osp_directory.region_name END,
                    updated_at = excluded.updated_at;
                """,
                (code, name, address.strip(), ufssp_name.strip(), region_name.strip(), now),
            )

    def get_osp(self, code: str) -> Optional[Dict[str, Any]]:
        if not code:
            return None
        with self._lock, self._conn() as conn:
            row = conn.execute("SELECT * FROM osp_directory WHERE code = ?", (code.strip(),)).fetchone()
            return dict(row) if row else None

    def list_osps(self) -> List[Dict[str, Any]]:
        with self._lock, self._conn() as conn:
            rows = conn.execute("SELECT * FROM osp_directory ORDER BY code ASC").fetchall()
            return [dict(r) for r in rows]

    def delete_osp(self, code: str) -> None:
        with self._lock, self._conn() as conn:
            conn.execute("DELETE FROM bailiffs WHERE osp_code = ?", (code,))
            conn.execute("DELETE FROM osp_directory WHERE code = ?", (code,))

    def upsert_bailiff(self, osp_code: str, fio: str, phone: str = "") -> None:
        osp_code = (osp_code or "").strip()
        fio = (fio or "").strip()
        if not osp_code or not fio:
            return
        now = datetime.now().isoformat(timespec="seconds")
        with self._lock, self._conn() as conn:
            conn.execute(
                """
                INSERT INTO bailiffs (osp_code, fio, phone, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(osp_code, fio) DO UPDATE SET
                    phone = CASE WHEN excluded.phone != '' THEN excluded.phone ELSE bailiffs.phone END,
                    updated_at = excluded.updated_at;
                """,
                (osp_code, fio, phone.strip(), now),
            )

    def list_bailiffs(self, osp_code: str = "") -> List[Dict[str, Any]]:
        with self._lock, self._conn() as conn:
            if osp_code:
                rows = conn.execute(
                    "SELECT * FROM bailiffs WHERE osp_code = ? ORDER BY fio COLLATE NOCASE ASC",
                    (osp_code.strip(),),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM bailiffs ORDER BY osp_code, fio COLLATE NOCASE").fetchall()
            return [dict(r) for r in rows]

    def delete_bailiff(self, bailiff_id: int) -> None:
        with self._lock, self._conn() as conn:
            conn.execute("DELETE FROM bailiffs WHERE id = ?", (bailiff_id,))

    # ------------------------------------------------------------------ #
    # Local Debtor Profiles & Overrides
    # ------------------------------------------------------------------ #

    def save_debtor_profile(self, record: DebtorRecord, is_local_only: bool = False) -> str:
        now = datetime.now().isoformat(timespec="seconds")
        key = record.key or make_debtor_key(record.inn, record.case_number, record.full_name)
        with self._lock, self._conn() as conn:
            conn.execute(
                """
                INSERT INTO debtor_profiles (
                    debtor_key, is_local_only, full_name, full_name_gen, case_number,
                    court_name, petition_date, decision_date, birth_date, birth_place,
                    address, snils, inn, phone, email, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(debtor_key) DO UPDATE SET
                    is_local_only = MAX(debtor_profiles.is_local_only, excluded.is_local_only),
                    full_name = excluded.full_name,
                    full_name_gen = excluded.full_name_gen,
                    case_number = excluded.case_number,
                    court_name = excluded.court_name,
                    petition_date = excluded.petition_date,
                    decision_date = excluded.decision_date,
                    birth_date = excluded.birth_date,
                    birth_place = excluded.birth_place,
                    address = excluded.address,
                    snils = excluded.snils,
                    inn = excluded.inn,
                    phone = excluded.phone,
                    email = excluded.email,
                    updated_at = excluded.updated_at;
                """,
                (
                    key, int(is_local_only), record.full_name, record.full_name_gen,
                    record.case_number, record.court_name, record.petition_date,
                    record.decision_date, record.birth_date, record.birth_place,
                    record.address, record.snils, record.inn, record.phone, record.email, now,
                ),
            )
        return key

    def get_debtor_profile(self, debtor_key: str) -> Optional[Dict[str, Any]]:
        with self._lock, self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM debtor_profiles WHERE debtor_key = ?", (debtor_key,)
            ).fetchone()
            return dict(row) if row else None

    def list_local_debtors(self) -> List[DebtorRecord]:
        with self._lock, self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM debtor_profiles WHERE is_local_only = 1 ORDER BY full_name COLLATE NOCASE"
            ).fetchall()
        out: List[DebtorRecord] = []
        for r in rows:
            out.append(
                DebtorRecord(
                    key=r["debtor_key"],
                    full_name=r["full_name"],
                    source="local",
                    full_name_gen=r["full_name_gen"],
                    case_number=r["case_number"],
                    court_name=r["court_name"],
                    petition_date=r["petition_date"],
                    decision_date=r["decision_date"],
                    birth_date=r["birth_date"],
                    birth_place=r["birth_place"],
                    address=r["address"],
                    snils=r["snils"],
                    inn=r["inn"],
                    phone=r["phone"],
                    email=r["email"],
                )
            )
        return out

    def apply_profile_overrides(self, rec: DebtorRecord) -> DebtorRecord:
        """Overlay local edits (phone, email, dates) onto an Arbitrum read-only debtor."""
        prof = self.get_debtor_profile(rec.key)
        if not prof:
            return rec
        for field_name in (
            "full_name_gen", "court_name", "petition_date", "decision_date",
            "birth_date", "birth_place", "address", "snils", "inn", "phone", "email",
        ):
            val = (prof.get(field_name) or "").strip()
            if val:
                setattr(rec, field_name, val)
        return rec

    # ------------------------------------------------------------------ #
    # Attachments
    # ------------------------------------------------------------------ #

    def set_attachment(self, debtor_key: str, slot: str, file_path: str, label: str = "") -> None:
        with self._lock, self._conn() as conn:
            if slot in ("petition_pdf", "decision_pdf"):
                conn.execute(
                    "DELETE FROM debtor_attachments WHERE debtor_key = ? AND slot = ?",
                    (debtor_key, slot),
                )
            if file_path:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO debtor_attachments (debtor_key, slot, file_path, label)
                    VALUES (?, ?, ?, ?);
                    """,
                    (debtor_key, slot, os.path.normpath(file_path), label),
                )

    def remove_attachment(self, debtor_key: str, slot: str, file_path: str = "") -> None:
        with self._lock, self._conn() as conn:
            if file_path:
                conn.execute(
                    "DELETE FROM debtor_attachments WHERE debtor_key = ? AND slot = ? AND file_path = ?",
                    (debtor_key, slot, os.path.normpath(file_path)),
                )
            else:
                conn.execute(
                    "DELETE FROM debtor_attachments WHERE debtor_key = ? AND slot = ?",
                    (debtor_key, slot),
                )

    def get_attachments(self, debtor_key: str) -> List[Dict[str, Any]]:
        with self._lock, self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM debtor_attachments WHERE debtor_key = ? ORDER BY id ASC",
                (debtor_key,),
            ).fetchall()
            return [dict(r) for r in rows]

    # ------------------------------------------------------------------ #
    # Enforcement Proceedings (ИП)
    # ------------------------------------------------------------------ #

    def upsert_ip(self, debtor_key: str, ip: Dict[str, Any]) -> int:
        now = datetime.now().isoformat(timespec="seconds")
        osp_code = str(ip.get("osp_code") or "").strip()
        osp_name = str(ip.get("osp_name") or "").strip()
        osp_addr = str(ip.get("osp_address") or "").strip()
        bailiff = str(ip.get("bailiff_fio") or "").strip()
        b_phone = str(ip.get("bailiff_phone") or "").strip()

        if osp_code and osp_name:
            self.upsert_osp(
                code=osp_code,
                name=osp_name,
                address=osp_addr,
                ufssp_name=str(ip.get("ufssp_name") or ""),
                region_name=str(ip.get("region_name") or ""),
            )
        if osp_code and bailiff:
            self.upsert_bailiff(osp_code, bailiff, b_phone)

        with self._lock, self._conn() as conn:
            cur = conn.cursor()
            if ip.get("id"):
                cur.execute(
                    """
                    UPDATE enforcement_proceedings SET
                        ip_number = ?, ip_date = ?, osp_code = ?, osp_name = ?, osp_address = ?,
                        bailiff_fio = ?, bailiff_phone = ?, doc_type = ?, doc_number = ?,
                        doc_date = ?, doc_issuer = ?, subject = ?, amount_text = ?,
                        has_fee = ?, fee_amount = ?, consolidated_ip = ?, end_reason = ?,
                        status = ?, is_current_payment = ?, is_excluded = ?, selected = ?, raw_text = ?
                    WHERE id = ? AND debtor_key = ?;
                    """,
                    (
                        str(ip.get("ip_number") or "").strip(),
                        str(ip.get("ip_date") or "").strip(),
                        osp_code, osp_name, osp_addr, bailiff, b_phone,
                        str(ip.get("doc_type") or "").strip(),
                        str(ip.get("doc_number") or "").strip(),
                        str(ip.get("doc_date") or "").strip(),
                        str(ip.get("doc_issuer") or "").strip(),
                        str(ip.get("subject") or "").strip(),
                        str(ip.get("amount_text") or "").strip(),
                        int(bool(ip.get("has_fee", False))),
                        str(ip.get("fee_amount") or "").strip(),
                        str(ip.get("consolidated_ip") or "").strip(),
                        str(ip.get("end_reason") or "").strip(),
                        str(ip.get("status") or "active").strip(),
                        int(bool(ip.get("is_current_payment", False))),
                        int(bool(ip.get("is_excluded", False))),
                        int(bool(ip.get("selected", True))),
                        str(ip.get("raw_text") or ""),
                        int(ip["id"]),
                        debtor_key,
                    ),
                )
                return int(ip["id"])

            cur.execute(
                """
                INSERT INTO enforcement_proceedings (
                    debtor_key, ip_number, ip_date, osp_code, osp_name, osp_address,
                    bailiff_fio, bailiff_phone, doc_type, doc_number, doc_date, doc_issuer,
                    subject, amount_text, has_fee, fee_amount, consolidated_ip, end_reason,
                    status, is_current_payment, is_excluded, selected, raw_text, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(debtor_key, ip_number) DO UPDATE SET
                    ip_date = COALESCE(NULLIF(excluded.ip_date, ''), enforcement_proceedings.ip_date),
                    osp_code = COALESCE(NULLIF(excluded.osp_code, ''), enforcement_proceedings.osp_code),
                    osp_name = COALESCE(NULLIF(excluded.osp_name, ''), enforcement_proceedings.osp_name),
                    osp_address = COALESCE(NULLIF(excluded.osp_address, ''), enforcement_proceedings.osp_address),
                    bailiff_fio = COALESCE(NULLIF(excluded.bailiff_fio, ''), enforcement_proceedings.bailiff_fio),
                    bailiff_phone = COALESCE(NULLIF(excluded.bailiff_phone, ''), enforcement_proceedings.bailiff_phone),
                    doc_type = COALESCE(NULLIF(excluded.doc_type, ''), enforcement_proceedings.doc_type),
                    doc_number = COALESCE(NULLIF(excluded.doc_number, ''), enforcement_proceedings.doc_number),
                    doc_date = COALESCE(NULLIF(excluded.doc_date, ''), enforcement_proceedings.doc_date),
                    doc_issuer = COALESCE(NULLIF(excluded.doc_issuer, ''), enforcement_proceedings.doc_issuer),
                    subject = COALESCE(NULLIF(excluded.subject, ''), enforcement_proceedings.subject),
                    amount_text = COALESCE(NULLIF(excluded.amount_text, ''), enforcement_proceedings.amount_text),
                    has_fee = MAX(enforcement_proceedings.has_fee, excluded.has_fee),
                    fee_amount = COALESCE(NULLIF(excluded.fee_amount, ''), enforcement_proceedings.fee_amount),
                    consolidated_ip = COALESCE(NULLIF(excluded.consolidated_ip, ''), enforcement_proceedings.consolidated_ip),
                    end_reason = COALESCE(NULLIF(excluded.end_reason, ''), enforcement_proceedings.end_reason),
                    status = excluded.status,
                    is_current_payment = excluded.is_current_payment,
                    is_excluded = excluded.is_excluded,
                    raw_text = CASE WHEN excluded.raw_text != '' THEN excluded.raw_text ELSE enforcement_proceedings.raw_text END;
                """,
                (
                    debtor_key,
                    str(ip.get("ip_number") or "").strip(),
                    str(ip.get("ip_date") or "").strip(),
                    osp_code, osp_name, osp_addr, bailiff, b_phone,
                    str(ip.get("doc_type") or "").strip(),
                    str(ip.get("doc_number") or "").strip(),
                    str(ip.get("doc_date") or "").strip(),
                    str(ip.get("doc_issuer") or "").strip(),
                    str(ip.get("subject") or "").strip(),
                    str(ip.get("amount_text") or "").strip(),
                    int(bool(ip.get("has_fee", False))),
                    str(ip.get("fee_amount") or "").strip(),
                    str(ip.get("consolidated_ip") or "").strip(),
                    str(ip.get("end_reason") or "").strip(),
                    str(ip.get("status") or "active").strip(),
                    int(bool(ip.get("is_current_payment", False))),
                    int(bool(ip.get("is_excluded", False))),
                    int(bool(ip.get("selected", True))),
                    str(ip.get("raw_text") or ""),
                    now,
                ),
            )
            row = cur.execute(
                "SELECT id FROM enforcement_proceedings WHERE debtor_key = ? AND ip_number = ?",
                (debtor_key, str(ip.get("ip_number") or "").strip()),
            ).fetchone()
            return int(row["id"]) if row else 0

    def list_ips(self, debtor_key: str) -> List[Dict[str, Any]]:
        with self._lock, self._conn() as conn:
            rows = conn.execute(
                """
                SELECT * FROM enforcement_proceedings
                WHERE debtor_key = ?
                ORDER BY osp_code ASC, status ASC, id ASC;
                """,
                (debtor_key,),
            ).fetchall()
            return [dict(r) for r in rows]

    def set_ip_selected(self, ip_id: int, selected: bool) -> None:
        with self._lock, self._conn() as conn:
            conn.execute(
                "UPDATE enforcement_proceedings SET selected = ? WHERE id = ?",
                (int(bool(selected)), ip_id),
            )

    def update_osp_group_fields(
        self,
        debtor_key: str,
        osp_code: str,
        *,
        osp_name: Optional[str] = None,
        osp_address: Optional[str] = None,
        bailiff_fio: Optional[str] = None,
    ) -> None:
        updates = []
        params: List[Any] = []
        if osp_name is not None:
            updates.append("osp_name = ?")
            params.append(osp_name.strip())
        if osp_address is not None:
            updates.append("osp_address = ?")
            params.append(osp_address.strip())
        if bailiff_fio is not None:
            updates.append("bailiff_fio = ?")
            params.append(bailiff_fio.strip())
        if not updates:
            return
        params.extend([debtor_key, osp_code])
        with self._lock, self._conn() as conn:
            conn.execute(
                f"UPDATE enforcement_proceedings SET {', '.join(updates)} "
                f"WHERE debtor_key = ? AND osp_code = ?",
                params,
            )
        if osp_code and osp_name:
            self.upsert_osp(osp_code, osp_name, osp_address or "")
        if osp_code and bailiff_fio:
            self.upsert_bailiff(osp_code, bailiff_fio)

    def delete_ip(self, ip_id: int) -> None:
        with self._lock, self._conn() as conn:
            conn.execute("DELETE FROM enforcement_proceedings WHERE id = ?", (ip_id,))

    def clear_debtor_ips(self, debtor_key: str) -> None:
        with self._lock, self._conn() as conn:
            conn.execute("DELETE FROM enforcement_proceedings WHERE debtor_key = ?", (debtor_key,))

    # ------------------------------------------------------------------ #
    # Sent Documents Log
    # ------------------------------------------------------------------ #

    def log_sent_document(
        self,
        *,
        debtor_key: str,
        debtor_fio: str,
        case_number: str,
        doc_kind: str,
        osp_code: str,
        osp_name: str,
        bailiff_fio: str,
        doc_date: str,
        ip_numbers: List[str],
        docx_path: str = "",
        pdf_path: str = "",
    ) -> int:
        now = datetime.now().isoformat(timespec="seconds")
        with self._lock, self._conn() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                INSERT INTO sent_documents (
                    debtor_key, debtor_fio, case_number, doc_kind, osp_code, osp_name,
                    bailiff_fio, doc_date, ip_count, ip_numbers_json, docx_path, pdf_path,
                    status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'created', ?);
                """,
                (
                    debtor_key, debtor_fio, case_number, doc_kind, osp_code, osp_name,
                    bailiff_fio, doc_date, len(ip_numbers),
                    json.dumps(ip_numbers, ensure_ascii=False),
                    docx_path, pdf_path, now,
                ),
            )
            return int(cur.lastrowid)

    def list_sent_documents(self) -> List[Dict[str, Any]]:
        with self._lock, self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM sent_documents ORDER BY id DESC"
            ).fetchall()
            return [dict(r) for r in rows]

    def update_sent_status(self, doc_id: int, status: str) -> None:
        with self._lock, self._conn() as conn:
            conn.execute("UPDATE sent_documents SET status = ? WHERE id = ?", (status, doc_id))

    def delete_sent_document(self, doc_id: int) -> None:
        with self._lock, self._conn() as conn:
            conn.execute("DELETE FROM sent_documents WHERE id = ?", (doc_id,))
