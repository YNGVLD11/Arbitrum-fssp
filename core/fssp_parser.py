"""Universal FSSP parser: table rows, HTML, clipboard paste, PDF, DOCX, CSV, TXT."""

from __future__ import annotations

import csv
import html as html_lib
import os
import re
from datetime import datetime
from html.parser import HTMLParser
from typing import Any, Dict, List, Optional, Tuple

from core.arbitrum_reader import resolve_region_and_ufssp
from core.logging_setup import get_logger
from core.morphology import (
    clean_osp_address,
    normalize_bailiff_fio,
    normalize_issuer_name,
)

logger = get_logger(__name__)

# Core Russian IP number pattern: e.g. 189421/22/54006-ИП or 377235/22/54006-СД
IP_NUMBER_RE = re.compile(r"(\d+/\d{2}/(\d{5})-(?:ИП|СД|ИД))", re.IGNORECASE)
CONSOLIDATED_RE = re.compile(r"(\d+/\d{2}/\d{5}-СД)", re.IGNORECASE)
DATE_RE = re.compile(r"\b(\d{2}\.\d{2}\.\d{4})\b")
PHONE_RE = re.compile(r"(\+7[\d\s()\-\u00a0]{7,18}|8[\s(-]\d{3}[\s)-]\d{3}[\s-]?\d{2}[\s-]?\d{2})")

EXCLUDED_SUBJECT_RE = re.compile(
    r"(алимент|истребовани\w*\s+имуществ|признани\w*\s+прав\w*\s+собствен|"
    r"возмещени\w*\s+вред\w*\s+жизни|возмещени\w*\s+вред\w*\s+здоров|моральн\w*\s+вред)",
    re.IGNORECASE,
)

FEE_RE = re.compile(r"исполнительск\w*\s+сбор", re.IGNORECASE)
END_REASON_RE = re.compile(r"(ст\.?\s*4[67]\b|ч\.?\s*\d+\s*п\.?\s*\d+|п\.?\s*\d+\s*ч\.?\s*\d+|окончен|прекращен)", re.IGNORECASE)


def parse_ru_date(date_str: str) -> Optional[datetime]:
    m = DATE_RE.search(date_str or "")
    if not m:
        return None
    try:
        return datetime.strptime(m.group(1), "%d.%m.%Y")
    except ValueError:
        return None


def extract_osp_code(ip_number: str) -> str:
    m = IP_NUMBER_RE.search(ip_number or "")
    return m.group(2) if m else ""


def _parse_doc_requisites(text: str) -> Dict[str, Any]:
    """Parse Column 3 (Реквизиты исполнительного документа) from FSSP."""
    raw = re.sub(r"\r\n?", "\n", (text or "").strip())
    has_fee = bool(FEE_RE.search(raw))
    consolidated = ""
    m_sd = CONSOLIDATED_RE.search(raw)
    if m_sd:
        consolidated = m_sd.group(1).upper()

    # Remove trailing "Постановление о взыскании исполнительского сбора" suffix if it's a secondary line
    lines = [ln.strip() for ln in raw.split("\n") if ln.strip()]
    main_block = raw
    is_pure_fee = False
    if lines:
        first_low = lines[0].lower()
        if "постановление" in first_low and ("сбор" in raw.lower() or "пристав" in first_low):
            is_pure_fee = True
        else:
            # Strip separate "Постановление о взыскании исполнительского сбора" block at bottom
            cleaned_lines = []
            for ln in lines:
                if re.match(r"^постановление\s+о\s+взыскании\s+исполнительского\s+сбора", ln, re.IGNORECASE):
                    break
                cleaned_lines.append(ln)
            main_block = "\n".join(cleaned_lines)

    doc_type = ""
    doc_date = ""
    doc_number = ""
    doc_issuer = ""

    # Identify document type
    type_patterns = [
        (r"Судебный\s+приказ", "Судебный приказ"),
        (r"Исполнительный\s+лист", "Исполнительный лист"),
        (r"Постановление\s+судебного\s+пристава(?:-исполнителя)?", "Постановление судебного пристава-исполнителя"),
        (r"Постановление\s+о\s+взыскании\s+исполнительского\s+сбора", "Постановление судебного пристава-исполнителя"),
        (r"Акт\s+органа", "Акт органа"),
        (r"Исполнительная\s+надпись\s+нотариуса", "Исполнительная надпись нотариуса"),
        (r"Постановление\s+ГИБДД|Акт\s+по\s+делу\s+об\s+АП", "Постановление по делу об АП"),
        (r"Постановление", "Постановление"),
    ]
    for pat, label in type_patterns:
        if re.search(pat, main_block, re.IGNORECASE):
            doc_type = label
            break

    if is_pure_fee and not doc_type:
        doc_type = "Постановление судебного пристава-исполнителя"

    # Extract doc date and number from first 1-2 lines
    head_lines = [ln.strip() for ln in main_block.split("\n") if ln.strip()]
    first_chunk = head_lines[0] if head_lines else main_block
    # Sometimes number wraps onto second line (e.g. "Судебный приказ от 16.08.2022 № 2-\n2430/2022-6-5")
    if len(head_lines) >= 2 and re.match(r"^[\d\-/]+$", head_lines[1]):
        first_chunk = first_chunk.rstrip() + head_lines[1]
        issuer_lines = head_lines[2:]
    elif len(head_lines) >= 2 and first_chunk.rstrip().endswith(("№", "от")):
        first_chunk = first_chunk + " " + head_lines[1]
        issuer_lines = head_lines[2:]
    else:
        issuer_lines = head_lines[1:]

    m_date = DATE_RE.search(first_chunk)
    if m_date:
        doc_date = m_date.group(1)

    m_num = re.search(r"№\s*([A-Za-zА-Яа-я0-9\-/._]+)", first_chunk)
    if m_num:
        doc_number = m_num.group(1).strip(" ,.;")

    # Join remaining lines as issuer, dropping standalone 10/12-digit INN
    issuer_parts = []
    for ln in issuer_lines:
        if re.fullmatch(r"\d{10,12}", ln):
            continue
        if FEE_RE.search(ln) and not is_pure_fee:
            continue
        issuer_parts.append(ln)
    raw_issuer = " ".join(issuer_parts)
    doc_issuer = normalize_issuer_name(raw_issuer)

    return {
        "doc_type": doc_type,
        "doc_date": doc_date,
        "doc_number": doc_number,
        "doc_issuer": doc_issuer,
        "has_fee": has_fee or is_pure_fee,
        "is_pure_fee": is_pure_fee,
        "consolidated_ip": consolidated,
    }


def _parse_osp_cell(text: str, osp_code: str = "") -> Tuple[str, str]:
    """Split Column 7 into (osp_name, clean_osp_address)."""
    raw = re.sub(r"\r\n?", "\n", (text or "").strip())
    if not raw:
        return "", ""
    # Usually starts with "ОСП по ..." and then 6-digit postal index "630079, Россия, ..."
    m_zip = re.search(r"\b(\d{6})\s*,", raw)
    if m_zip:
        name = re.sub(r"\s+", " ", raw[: m_zip.start()]).strip(" ,;\n")
        addr = clean_osp_address(raw[m_zip.start() :])
        return name, addr
    lines = [ln.strip() for ln in raw.split("\n") if ln.strip()]
    if len(lines) >= 2:
        # Find line where address starts
        for idx, ln in enumerate(lines):
            if re.search(r"\b(\d{6}|Россия|обл\.|область|край|ул\.|пр-кт|пер\.)\b", ln, re.IGNORECASE) and idx > 0:
                name = " ".join(lines[:idx]).strip()
                addr = clean_osp_address(" ".join(lines[idx:]))
                return name, addr
        return lines[0], clean_osp_address(" ".join(lines[1:]))
    return raw, ""


def _parse_bailiff_cell(text: str) -> Tuple[str, str]:
    """Split Column 8 into (bailiff_fio, phone)."""
    raw = (text or "").strip()
    if not raw:
        return "", ""
    phone = ""
    m_ph = PHONE_RE.search(raw)
    if m_ph:
        phone = re.sub(r"\s+", "", m_ph.group(1)).strip()
        raw_fio = raw[: m_ph.start()].strip(" ,;\n")
    else:
        raw_fio = raw
    # Strip extra labels if present
    raw_fio = re.sub(r"^(Судебный\s+пристав(?:-исполнитель)?|СПИ)\s*[:\-]?\s*", "", raw_fio, flags=re.IGNORECASE)
    # Take first line / name tokens
    fio_line = " ".join(ln.strip() for ln in raw_fio.splitlines() if ln.strip())
    return normalize_bailiff_fio(fio_line), phone


def classify_proceeding(item: Dict[str, Any], petition_date: str = "") -> Dict[str, Any]:
    """Apply legal classification (active / fee_or_consolidated / ended_prior / current / excluded)."""
    end_reason = (item.get("end_reason") or "").strip()
    subject = (item.get("subject") or "").strip()
    ip_num = (item.get("ip_number") or "").upper()
    has_fee = bool(item.get("has_fee")) or bool(FEE_RE.search(subject))
    consolidated = (item.get("consolidated_ip") or "").strip()

    is_excluded = bool(EXCLUDED_SUBJECT_RE.search(subject))

    # Determine status
    if end_reason and END_REASON_RE.search(end_reason):
        status = "ended_prior"
    elif end_reason and DATE_RE.search(end_reason) and ("ст." in end_reason.lower() or "46" in end_reason or "47" in end_reason):
        status = "ended_prior"
    elif consolidated or ip_num.endswith("-СД") or (has_fee and "сбор" in (item.get("doc_type") or "").lower() + " " + subject.lower()):
        # If it is a pure fee or consolidated IP -> mark fee_or_consolidated
        if consolidated or ip_num.endswith("-СД") or item.get("is_pure_fee"):
            status = "fee_or_consolidated"
        else:
            status = "active"
    else:
        status = "active"

    # Check current payment: compare doc_date (fallback ip_date) against petition_date
    is_current = False
    pet_dt = parse_ru_date(petition_date)
    if pet_dt and status != "ended_prior":
        doc_dt = parse_ru_date(item.get("doc_date") or "") or parse_ru_date(item.get("ip_date") or "")
        if doc_dt and doc_dt > pet_dt:
            is_current = True

    item["has_fee"] = has_fee
    item["status"] = status
    item["is_excluded"] = is_excluded
    item["is_current_payment"] = is_current

    # Default selection: select active/fee/prior, UNSELECT potential current payments or excluded
    if "selected" not in item or item.get("_auto_select", True):
        item["selected"] = not (is_current or is_excluded)

    return item


def reclassify_all(items: List[Dict[str, Any]], petition_date: str = "") -> List[Dict[str, Any]]:
    for it in items:
        classify_proceeding(it, petition_date=petition_date)
    return items


def parse_fssp_table_rows(
    rows: List[List[str]],
    petition_date: str = "",
) -> List[Dict[str, Any]]:
    """Parse structured rows from FSSP Bank of Enforcement Proceedings (8 columns)."""
    results: List[Dict[str, Any]] = []
    for cols in rows:
        if len(cols) < 2:
            continue
        # Find which column holds the IP number (normally col 1)
        ip_col_idx = -1
        ip_match = None
        for idx, c in enumerate(cols):
            m = IP_NUMBER_RE.search(c or "")
            if m:
                ip_col_idx = idx
                ip_match = m
                break
        if ip_match is None:
            continue

        ip_cell = cols[ip_col_idx]
        ip_number = ip_match.group(1).upper()
        osp_code = ip_match.group(2)
        m_ip_date = DATE_RE.search(ip_cell)
        ip_date = m_ip_date.group(1) if m_ip_date else ""

        m_sd_ip = CONSOLIDATED_RE.search(ip_cell)
        consolidated_ip = m_sd_ip.group(1).upper() if m_sd_ip and m_sd_ip.group(1).upper() != ip_number else ""

        req_cell = cols[ip_col_idx + 1] if len(cols) > ip_col_idx + 1 else ""
        end_cell = cols[ip_col_idx + 2] if len(cols) > ip_col_idx + 2 else ""
        # Col 4 is Service ("ОПЛАТИТЬ"), Col 5 is Subject, Col 6 is OSP, Col 7 is Bailiff
        if len(cols) >= 8:
            subj_cell = cols[5]
            osp_cell = cols[6]
            bailiff_cell = cols[7]
        elif len(cols) == 7:
            subj_cell = cols[4]
            osp_cell = cols[5]
            bailiff_cell = cols[6]
        else:
            subj_cell = cols[4] if len(cols) > 4 else ""
            osp_cell = cols[5] if len(cols) > 5 else ""
            bailiff_cell = cols[6] if len(cols) > 6 else ""

        req = _parse_doc_requisites(req_cell)
        if not consolidated_ip and req.get("consolidated_ip"):
            consolidated_ip = req["consolidated_ip"]

        osp_name, osp_address = _parse_osp_cell(osp_cell, osp_code)
        bailiff_fio, bailiff_phone = _parse_bailiff_cell(bailiff_cell)
        region_name, ufssp_name = resolve_region_and_ufssp(osp_code=osp_code, address=osp_address)

        # Clean subject & extract fee amount
        subj_clean = re.sub(r"\s+", " ", (subj_cell or "").strip())
        fee_amount = ""
        m_fee = re.search(r"Исполнительский\s+сбор\s*:\s*([\d\s.,]+\s*руб\.?)", subj_clean, re.IGNORECASE)
        if m_fee:
            fee_amount = m_fee.group(1).strip()

        end_clean = re.sub(r"\s+", " ", (end_cell or "").strip())

        item: Dict[str, Any] = {
            "ip_number": ip_number,
            "ip_date": ip_date,
            "osp_code": osp_code,
            "osp_name": osp_name or f"ОСП (код {osp_code})",
            "osp_address": osp_address,
            "ufssp_name": ufssp_name,
            "region_name": region_name,
            "bailiff_fio": bailiff_fio,
            "bailiff_phone": bailiff_phone,
            "doc_type": req["doc_type"],
            "doc_number": req["doc_number"],
            "doc_date": req["doc_date"],
            "doc_issuer": req["doc_issuer"],
            "subject": subj_clean,
            "amount_text": "",
            "has_fee": bool(req["has_fee"] or fee_amount),
            "is_pure_fee": bool(req.get("is_pure_fee")),
            "fee_amount": fee_amount,
            "consolidated_ip": consolidated_ip,
            "end_reason": end_clean,
            "raw_text": " | ".join(c.strip() for c in cols if c and c.strip()),
            "_auto_select": True,
        }
        classify_proceeding(item, petition_date=petition_date)
        results.append(item)

    return results


class _TableExtractor(HTMLParser):
    """Lightweight stdlib HTML table extractor (no bs4 dependency required)."""

    def __init__(self) -> None:
        super().__init__()
        self.rows: List[List[str]] = []
        self._in_tr = False
        self._in_cell = False
        self._cur_row: List[str] = []
        self._cur_cell: List[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        t = tag.lower()
        if t == "tr":
            self._in_tr = True
            self._cur_row = []
        elif t in ("td", "th") and self._in_tr:
            self._in_cell = True
            self._cur_cell = []
        elif t in ("br", "p", "div") and self._in_cell:
            self._cur_cell.append("\n")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in ("td", "th") and self._in_cell:
            self._in_cell = False
            txt = html_lib.unescape("".join(self._cur_cell))
            txt = re.sub(r"\n{3,}", "\n\n", txt).strip()
            self._cur_row.append(txt)
        elif t == "tr" and self._in_tr:
            self._in_tr = False
            if self._cur_row:
                self.rows.append(self._cur_row)

    def handle_data(self, data: str) -> None:
        if self._in_cell:
            self._cur_cell.append(data)


def parse_html_content(html_text: str, petition_date: str = "") -> List[Dict[str, Any]]:
    parser = _TableExtractor()
    parser.feed(html_text or "")
    rows = parse_fssp_table_rows(parser.rows, petition_date=petition_date)
    if rows:
        return rows
    # Fallback to plain text if HTML wasn't a standard table
    plain = re.sub(r"<[^>]+>", "\n", html_text or "")
    return parse_free_text(html_lib.unescape(plain), petition_date=petition_date)


def parse_free_text(raw_text: str, petition_date: str = "") -> List[Dict[str, Any]]:
    """Parse pasted text from FSSP website (tab-separated or plain text) or Gosuslugi PDF."""
    text = (raw_text or "").strip()
    if not text:
        return []

    # 1. Try tab-separated table paste first (typical Ctrl+C from Chrome/Edge on fssp.gov.ru)
    tab_rows: List[List[str]] = []
    # Reconstruct multi-line cells if lines contain tabs
    lines = text.splitlines()
    if any("\t" in ln for ln in lines):
        cur_row: List[str] = []
        for ln in lines:
            if "\t" in ln:
                parts = ln.split("\t")
                if len(parts) >= 4:
                    if cur_row:
                        tab_rows.append(cur_row)
                    cur_row = parts
                elif cur_row:
                    cur_row[-1] = (cur_row[-1] + "\n" + parts[0]).strip()
                    cur_row.extend(parts[1:])
                else:
                    cur_row = parts
            elif cur_row:
                cur_row[-1] = (cur_row[-1] + "\n" + ln).strip()
        if cur_row:
            tab_rows.append(cur_row)
        parsed_tabs = parse_fssp_table_rows(tab_rows, petition_date=petition_date)
        if parsed_tabs:
            return parsed_tabs

    # 2. Universal anchor-based block splitter around IP numbers (\d+/\d{2}/\d{5}-ИП)
    matches = list(IP_NUMBER_RE.finditer(text))
    if not matches:
        return []

    items: List[Dict[str, Any]] = []
    seen: set[str] = set()

    for idx, m in enumerate(matches):
        ip_number = m.group(1).upper()
        # Skip if this match is actually just a "(объединено в сводное ИП № ...-СД)" reference inside previous block
        prefix_window = text[max(0, m.start() - 35) : m.start()].lower()
        if ip_number.endswith("-СД") and ("сводн" in prefix_window or "объединен" in prefix_window):
            continue
        if ip_number in seen:
            continue
        seen.add(ip_number)

        osp_code = m.group(2)
        block_start = m.start()
        block_end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        block = text[block_start:block_end]

        # Extract IP date right after IP number
        after_ip = block[len(m.group(0)) : len(m.group(0)) + 40]
        m_ip_date = DATE_RE.search(after_ip)
        ip_date = m_ip_date.group(1) if m_ip_date else ""

        # Extract consolidated IP if referenced inside this block
        consolidated_ip = ""
        m_sd = CONSOLIDATED_RE.search(block[len(m.group(0)) :])
        if m_sd and m_sd.group(1).upper() != ip_number:
            consolidated_ip = m_sd.group(1).upper()

        # Extract OSP name & address
        osp_name = ""
        osp_address = ""
        m_osp = re.search(
            r"((?:ОСП|МОСП|РОСП|ГОСП|СОСП|Отдел(?:ение)?\s+судебных\s+приставов)[^\n\t]{3,140})",
            block,
            re.IGNORECASE,
        )
        if m_osp:
            osp_tail = block[m_osp.start() : m_osp.start() + 320]
            osp_name, osp_address = _parse_osp_cell(osp_tail, osp_code)

        # Extract bailiff FIO & phone
        bailiff_fio = ""
        bailiff_phone = ""
        m_b = re.search(
            r"([А-ЯЁ]{2,}[а-яё\-]*\s+[А-ЯЁ]\.\s*[А-ЯЁ]\.)\s*(" + PHONE_RE.pattern + r")?",
            block,
        )
        if m_b:
            bailiff_fio = normalize_bailiff_fio(m_b.group(1))
            if m_b.group(2):
                bailiff_phone = re.sub(r"\s+", "", m_b.group(2))

        # Extract document requisites
        req_match = re.search(
            r"((?:Судебный\s+приказ|Исполнительный\s+лист|Постановление[^\n]{0,60}|Акт\s+органа|Исполнительная\s+надпись)[\s\S]{0,260})",
            block,
            re.IGNORECASE,
        )
        req_text = req_match.group(1) if req_match else ""
        # Trim req_text before OSP or ОПЛАТИТЬ or Задолженность
        req_text = re.split(r"(?:ОПЛАТИТЬ|Задолженность|ОСП\s+по|ст\.\s*46|Сумма\s+долга)", req_text, maxsplit=1, flags=re.IGNORECASE)[0]
        req = _parse_doc_requisites(req_text)

        # Extract end reason
        end_reason = ""
        m_end = re.search(
            r"((?:\d{2}\.\d{2}\.\d{4}\s+)?(?:ст\.?\s*4[67]\s*ч\.?\s*\d+\s*п\.?\s*\d+|п\.?\s*\d+\s*ч\.?\s*\d+\s*ст\.?\s*4[67][^\n;.]*))",
            block,
            re.IGNORECASE,
        )
        if m_end:
            end_reason = re.sub(r"\s+", " ", m_end.group(1)).strip()

        # Extract subject
        subject = ""
        m_subj = re.search(r"(Задолженность[^\n]+|Исполнительский\s+сбор[^\n]+|Алименты[^\n]+|Взыскание[^\n]+|Штраф[^\n]+)", block, re.IGNORECASE)
        if m_subj:
            subject = m_subj.group(1).strip()

        region_name, ufssp_name = resolve_region_and_ufssp(osp_code=osp_code, address=osp_address)

        item: Dict[str, Any] = {
            "ip_number": ip_number,
            "ip_date": ip_date,
            "osp_code": osp_code,
            "osp_name": osp_name or f"ОСП (код {osp_code})",
            "osp_address": osp_address,
            "ufssp_name": ufssp_name,
            "region_name": region_name,
            "bailiff_fio": bailiff_fio,
            "bailiff_phone": bailiff_phone,
            "doc_type": req["doc_type"],
            "doc_number": req["doc_number"],
            "doc_date": req["doc_date"],
            "doc_issuer": req["doc_issuer"],
            "subject": subject,
            "amount_text": "",
            "has_fee": bool(req["has_fee"] or FEE_RE.search(block)),
            "is_pure_fee": bool(req.get("is_pure_fee")),
            "fee_amount": "",
            "consolidated_ip": consolidated_ip or req.get("consolidated_ip", ""),
            "end_reason": end_reason,
            "raw_text": block.strip()[:600],
            "_auto_select": True,
        }
        classify_proceeding(item, petition_date=petition_date)
        items.append(item)

    return items


def parse_file(file_path: str, petition_date: str = "") -> Tuple[List[Dict[str, Any]], Optional[str]]:
    """Auto-detect file format (.html, .pdf, .docx, .csv, .txt) and parse FSSP entries."""
    if not file_path or not os.path.isfile(file_path):
        return [], "Файл не найден."

    ext = os.path.splitext(file_path)[1].lower()
    try:
        if ext in (".html", ".htm", ".mhtml"):
            with open(file_path, "r", encoding="utf-8", errors="ignore") as fh:
                content = fh.read()
            return parse_html_content(content, petition_date=petition_date), None

        if ext == ".pdf":
            import pypdf
            reader = pypdf.PdfReader(file_path)
            pages_text = [p.extract_text() or "" for p in reader.pages]
            return parse_free_text("\n".join(pages_text), petition_date=petition_date), None

        if ext == ".docx":
            import docx
            doc = docx.Document(file_path)
            rows: List[List[str]] = []
            for table in doc.tables:
                for r in table.rows:
                    rows.append([c.text.strip() for c in r.cells])
            parsed = parse_fssp_table_rows(rows, petition_date=petition_date)
            if parsed:
                return parsed, None
            body = "\n".join(p.text for p in doc.paragraphs)
            return parse_free_text(body, petition_date=petition_date), None

        if ext == ".csv":
            with open(file_path, "r", encoding="utf-8-sig", errors="ignore", newline="") as fh:
                sample = fh.read(2048)
                fh.seek(0)
                delim = ";" if sample.count(";") > sample.count(",") else ","
                rows = list(csv.reader(fh, delimiter=delim))
            parsed = parse_fssp_table_rows(rows, petition_date=petition_date)
            if parsed:
                return parsed, None
            with open(file_path, "r", encoding="utf-8-sig", errors="ignore") as fh:
                return parse_free_text(fh.read(), petition_date=petition_date), None

        # Default: plain text
        with open(file_path, "r", encoding="utf-8", errors="ignore") as fh:
            return parse_free_text(fh.read(), petition_date=petition_date), None

    except Exception as exc:
        logger.warning("Ошибка парсинга файла %s", file_path, exc_info=True)
        return [], f"Не удалось прочитать файл: {exc}"
