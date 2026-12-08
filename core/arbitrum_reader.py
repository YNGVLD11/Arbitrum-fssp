"""Read-only connector to Arbitrum's arbitrum.db and regions.json."""

from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import zipfile
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from core.logging_setup import get_logger
from core.paths import discover_regions_json, get_fssp_user_dir

logger = get_logger(__name__)

# Region code (first 2 digits of 5-digit OSP code, e.g. '54' in '54006') -> (region name, default UFSSP name)
REGION_CODE_MAP: Dict[str, Tuple[str, str]] = {
    "01": ("Республика Адыгея", "УФССП России по Республике Адыгея"),
    "02": ("Республика Башкортостан", "ГУФССП России по Республике Башкортостан"),
    "03": ("Республика Бурятия", "УФССП России по Республике Бурятия"),
    "04": ("Республика Алтай", "УФССП России по Республике Алтай"),
    "05": ("Республика Дагестан", "УФССП России по Республике Дагестан"),
    "06": ("Республика Ингушетия", "УФССП России по Республике Ингушетия"),
    "07": ("Кабардино-Балкарская Республика", "УФССП России по Кабардино-Балкарской Республике"),
    "08": ("Республика Калмыкия", "УФССП России по Республике Калмыкия"),
    "09": ("Карачаево-Черкесская Республика", "УФССП России по Карачаево-Черкесской Республике"),
    "10": ("Республика Карелия", "УФССП России по Республике Карелия"),
    "11": ("Республика Коми", "УФССП России по Республике Коми"),
    "12": ("Республика Марий Эл", "УФССП России по Республике Марий Эл"),
    "13": ("Республика Мордовия", "УФССП России по Республике Мордовия"),
    "14": ("Республика Саха (Якутия)", "УФССП России по Республике Саха (Якутия)"),
    "15": ("Республика Северная Осетия — Алания", "УФССП России по Республике Северная Осетия — Алания"),
    "16": ("Республика Татарстан", "ГУФССП России по Республике Татарстан"),
    "17": ("Республика Тыва", "УФССП России по Республике Тыва"),
    "18": ("Удмуртская Республика", "УФССП России по Удмуртской Республике"),
    "19": ("Республика Хакасия", "УФССП России по Республике Хакасия"),
    "20": ("Чеченская Республика", "УФССП России по Чеченской Республике"),
    "21": ("Чувашская Республика", "УФССП России по Чувашской Республике"),
    "22": ("Алтайский край", "ГУФССП России по Алтайскому краю"),
    "23": ("Краснодарский край", "ГУФССП России по Краснодарскому краю"),
    "24": ("Красноярский край", "ГУФССП России по Красноярскому краю"),
    "25": ("Приморский край", "ГУФССП России по Приморскому краю"),
    "26": ("Ставропольский край", "ГУФССП России по Ставропольскому краю"),
    "27": ("Хабаровский край", "ГУФССП России по Хабаровскому краю и Еврейской автономной области"),
    "28": ("Амурская область", "УФССП России по Амурской области"),
    "29": ("Архангельская область", "УФССП России по Архангельской области и Ненецкому автономному округу"),
    "30": ("Астраханская область", "УФССП России по Астраханской области"),
    "31": ("Белгородская область", "УФССП России по Белгородской области"),
    "32": ("Брянская область", "УФССП России по Брянской области"),
    "33": ("Владимирская область", "УФССП России по Владимирской области"),
    "34": ("Волгоградская область", "ГУФССП России по Волгоградской области"),
    "35": ("Вологодская область", "УФССП России по Вологодской области"),
    "36": ("Воронежская область", "УФССП России по Воронежской области"),
    "37": ("Ивановская область", "УФССП России по Ивановской области"),
    "38": ("Иркутская область", "ГУФССП России по Иркутской области"),
    "39": ("Калининградская область", "УФССП России по Калининградской области"),
    "40": ("Калужская область", "УФССП России по Калужской области"),
    "41": ("Камчатский край", "УФССП России по Камчатскому краю"),
    "42": ("Кемеровская область — Кузбасс", "ГУФССП России по Кемеровской области — Кузбассу"),
    "43": ("Кировская область", "УФССП России по Кировской области"),
    "44": ("Костромская область", "УФССП России по Костромской области"),
    "45": ("Курганская область", "УФССП России по Курганской области"),
    "46": ("Курская область", "УФССП России по Курской области"),
    "47": ("Ленинградская область", "УФССП России по Ленинградской области"),
    "48": ("Липецкая область", "УФССП России по Липецкой области"),
    "49": ("Магаданская область", "УФССП России по Магаданской области"),
    "50": ("Московская область", "ГУФССП России по Московской области"),
    "51": ("Мурманская область", "УФССП России по Мурманской области"),
    "52": ("Нижегородская область", "ГУФССП России по Нижегородской области"),
    "53": ("Новгородская область", "УФССП России по Новгородской области"),
    "54": ("Новосибирская область", "ГУФССП России по Новосибирской области"),
    "55": ("Омская область", "ГУФССП России по Омской области"),
    "56": ("Оренбургская область", "ГУФССП России по Оренбургской области"),
    "57": ("Орловская область", "УФССП России по Орловской области"),
    "58": ("Пензенская область", "УФССП России по Пензенской области"),
    "59": ("Пермский край", "ГУФССП России по Пермскому краю"),
    "60": ("Псковская область", "УФССП России по Псковской области"),
    "61": ("Ростовская область", "ГУФССП России по Ростовской области"),
    "62": ("Рязанская область", "УФССП России по Рязанской области"),
    "63": ("Самарская область", "ГУФССП России по Самарской области"),
    "64": ("Саратовская область", "ГУФССП России по Саратовской области"),
    "65": ("Сахалинская область", "УФССП России по Сахалинской области"),
    "66": ("Свердловская область", "ГУФССП России по Свердловской области"),
    "67": ("Смоленская область", "УФССП России по Смоленской области"),
    "68": ("Тамбовская область", "УФССП России по Тамбовской области"),
    "69": ("Тверская область", "УФССП России по Тверской области"),
    "70": ("Томская область", "УФССП России по Томской области"),
    "71": ("Тульская область", "УФССП России по Тульской области"),
    "72": ("Тюменская область", "УФССП России по Тюменской области"),
    "73": ("Ульяновская область", "УФССП России по Ульяновской области"),
    "74": ("Челябинская область", "ГУФССП России по Челябинской области"),
    "75": ("Забайкальский край", "УФССП России по Забайкальскому краю"),
    "76": ("Ярославская область", "УФССП России по Ярославской области"),
    "77": ("г. Москва", "ГУФССП России по г. Москве"),
    "78": ("г. Санкт-Петербург", "ГУФССП России по г. Санкт-Петербургу"),
    "79": ("Еврейская автономная область", "ГУФССП России по Хабаровскому краю и Еврейской автономной области"),
    "83": ("Ненецкий автономный округ", "УФССП России по Архангельской области и Ненецкому автономному округу"),
    "86": ("Ханты-Мансийский автономный округ — Югра", "УФССП России по Ханты-Мансийскому автономному округу — Югре"),
    "87": ("Чукотский автономный округ", "УФССП России по Чукотскому автономному округу"),
    "89": ("Ямало-Ненецкий автономный округ", "УФССП России по Ямало-Ненецкому автономному округу"),
    "91": ("Республика Крым", "ГУФССП России по Республике Крым и г. Севастополю"),
    "92": ("г. Севастополь", "ГУФССП России по Республике Крым и г. Севастополю"),
    "98": ("г. Санкт-Петербург", "ГУФССП России по г. Санкт-Петербургу"),
    "99": ("г. Москва", "ГУФССП России по г. Москве"),
}


@dataclass
class DebtorRecord:
    """Unified debtor model (from Arbitrum read-only DB or local manual profile)."""
    key: str
    full_name: str
    source: str = "arbitrum"  # "arbitrum" | "local"
    arbitrum_id: Optional[int] = None
    full_name_gen: str = ""
    case_number: str = ""
    court_name: str = ""
    petition_date: str = ""   # Дата определения о принятии заявления
    decision_date: str = ""   # Дата решения о признании банкротом
    birth_date: str = ""
    birth_place: str = ""
    address: str = ""
    snils: str = ""
    inn: str = ""
    phone: str = ""
    email: str = ""
    raw_data: Dict[str, Any] = field(default_factory=dict)

    @property
    def display_label(self) -> str:
        if self.case_number:
            return f"{self.full_name}  —  {self.case_number}"
        return self.full_name


def make_debtor_key(inn: str, case_number: str, full_name: str) -> str:
    """Stable identifier independent of Arbitrum SQLite autoincrement ID."""
    c = re.sub(r"\s+", "", (case_number or "").upper())
    i = re.sub(r"\D+", "", inn or "")
    if c:
        return f"case:{c}"
    if i:
        return f"inn:{i}"
    n = re.sub(r"\s+", " ", (full_name or "").strip().lower())
    return f"name:{n}"


def _connect_readonly(db_path: str) -> sqlite3.Connection:
    """Open SQLite strictly in Read-Only mode so Arbitrum's DB can NEVER be modified."""
    norm = os.path.abspath(db_path).replace("\\", "/")
    uri = f"file:{norm}?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=5.0)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA query_only = ON;")
    except sqlite3.Error:
        pass
    return conn


def read_arbitrum_debtors(db_path: str) -> Tuple[List[DebtorRecord], Optional[str]]:
    """Read all debtors from Arbitrum's arbitrum.db in strict Read-Only mode.

    Returns ``(records, error_message)``. Never raises on missing/corrupt DB.
    """
    if not db_path or not os.path.isfile(db_path):
        return [], "Файл базы данных Arbitrum не найден."

    try:
        conn = _connect_readonly(db_path)
    except sqlite3.Error as exc:
        logger.warning("Не удалось открыть arbitrum.db (%s): %s", db_path, exc)
        return [], f"Не удалось открыть базу Arbitrum: {exc}"

    try:
        cur = conn.cursor()
        tables = {r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "Debtors" not in tables:
            return [], "В выбранном файле базы данных отсутствует таблица Debtors."

        rows = cur.execute(
            "SELECT id, full_name, case_number, snils, inn, address, raw_data "
            "FROM Debtors ORDER BY full_name COLLATE NOCASE ASC"
        ).fetchall()
    except sqlite3.Error as exc:
        logger.warning("Ошибка чтения таблицы Debtors из %s: %s", db_path, exc)
        return [], f"Ошибка чтения базы Arbitrum: {exc}"
    finally:
        conn.close()

    records: List[DebtorRecord] = []
    for row in rows:
        raw: Dict[str, Any] = {}
        raw_str = row["raw_data"]
        if raw_str:
            try:
                parsed = json.loads(raw_str)
                if isinstance(parsed, dict):
                    raw = parsed
            except (ValueError, TypeError):
                raw = {}

        def _pick(*keys: str, col_val: str = "") -> str:
            for k in keys:
                v = raw.get(k)
                if v is not None and str(v).strip():
                    return str(v).strip()
            return (col_val or "").strip()

        full_name = _pick("debtor_fio", "full_name", col_val=row["full_name"] or "")
        if not full_name:
            continue
        case_number = _pick("case_number", col_val=row["case_number"] or "")
        inn = _pick("debtor_inn", "inn", col_val=row["inn"] or "")
        snils = _pick("debtor_snils", "snils", col_val=row["snils"] or "")
        address = _pick("debtor_address", "address", col_val=row["address"] or "")

        records.append(
            DebtorRecord(
                key=make_debtor_key(inn, case_number, full_name),
                full_name=full_name,
                source="arbitrum",
                arbitrum_id=int(row["id"]),
                full_name_gen=_pick("debtor_fio_gen"),
                case_number=case_number,
                court_name=_pick("court_name"),
                petition_date=_pick("petition_date"),
                decision_date=_pick("decision_date"),
                birth_date=_pick("debtor_birth_date"),
                birth_place=_pick("debtor_birth_place"),
                address=address,
                snils=snils,
                inn=inn,
                phone=_pick("debtor_phone", "phone"),
                email=_pick("debtor_email", "email"),
                raw_data=raw,
            )
        )

    return records, None


def import_arbitrum_backup_zip(zip_path: str) -> Tuple[Optional[str], Optional[str]]:
    """Extract arbitrum.db (and optionally regions.json/signature.png) from an Arbitrum backup .zip.

    Returns ``(extracted_db_path, error_message)``.
    """
    if not zip_path or not os.path.isfile(zip_path):
        return None, "Файл архива не найден."

    target_dir = get_fssp_user_dir()
    extracted_db: Optional[str] = None
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            names = zf.namelist()
            db_member = next((n for n in names if n.lower().endswith("arbitrum.db")), None)
            if not db_member:
                return None, "В архиве не найден файл arbitrum.db."

            extracted_db = os.path.join(target_dir, "imported_arbitrum.db")
            with zf.open(db_member) as src, open(extracted_db, "wb") as dst:
                shutil.copyfileobj(src, dst)

            reg_member = next((n for n in names if n.lower().endswith("regions.json")), None)
            if reg_member:
                with zf.open(reg_member) as src, open(os.path.join(target_dir, "regions.json"), "wb") as dst:
                    shutil.copyfileobj(src, dst)

            sig_member = next((n for n in names if n.lower().endswith("signature.png")), None)
            if sig_member:
                sig_dst = os.path.join(target_dir, "signature.png")
                if not os.path.exists(sig_dst):
                    with zf.open(sig_member) as src, open(sig_dst, "wb") as dst:
                        shutil.copyfileobj(src, dst)
    except (zipfile.BadZipFile, OSError) as exc:
        return None, f"Не удалось распаковать архив: {exc}"

    return extracted_db, None


def load_regions_data() -> Dict[str, Any]:
    path = discover_regions_json()
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
            if isinstance(data, dict):
                return data
    except (OSError, ValueError):
        logger.warning("Не удалось загрузить regions.json из %s", path, exc_info=True)
    return {}


def resolve_region_and_ufssp(
    osp_code: str = "",
    address: str = "",
    court_name: str = "",
    inn: str = "",
) -> Tuple[str, str]:
    """Return ``(region_name, ufssp_name)`` using OSP code, INN prefix, regions.json, or debtor address."""
    # 1. Try regions.json first (has exact ГУФССП/УФССП header line)
    regions = load_regions_data()
    search_blob = f"{address} {court_name}".lower()

    # Check OSP code first, or fallback to first 2 digits of INN
    code_digits = re.sub(r"\D+", "", osp_code or "")
    inn_digits = re.sub(r"\D+", "", inn or "")
    reg_code = code_digits[:2] if len(code_digits) >= 2 else (inn_digits[:2] if len(inn_digits) >= 10 else "")

    if reg_code in REGION_CODE_MAP:
        reg_name, default_ufssp = REGION_CODE_MAP[reg_code]
        # Prefer exact title from regions.json if present for this region
        for rinfo in regions.values():
            rname = str(rinfo.get("name") or "")
            if rname and rname.lower().split()[0] in reg_name.lower():
                fssp_val = str((rinfo.get("agencies") or {}).get("fssp") or "")
                first_line = fssp_val.splitlines()[0].strip() if fssp_val else ""
                if first_line:
                    return rname, first_line
        return reg_name, default_ufssp

    # 2. Match by address / court keywords in regions.json
    if search_blob.strip():
        for rinfo in regions.values():
            keywords = rinfo.get("keywords") or []
            rname = str(rinfo.get("name") or "")
            if any(str(kw).lower() in search_blob for kw in keywords if kw) or (
                rname and rname.lower().split()[0] in search_blob
            ):
                fssp_val = str((rinfo.get("agencies") or {}).get("fssp") or "")
                first_line = fssp_val.splitlines()[0].strip() if fssp_val else ""
                return rname, first_line

        # Fallback: scan REGION_CODE_MAP names against search_blob
        for rname, ufssp in REGION_CODE_MAP.values():
            key_word = rname.replace("г. ", "").replace("Республика ", "").split()[0].lower()
            if len(key_word) >= 4 and key_word[:5] in search_blob:
                return rname, ufssp

    return "", ""
