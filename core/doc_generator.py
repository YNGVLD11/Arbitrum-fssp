"""Document generator for FSSP motions (.docx) and bundled PDF packages."""

from __future__ import annotations

import os
import re
import tempfile
import threading
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import docx

from core.arbitrum_reader import DebtorRecord, resolve_region_and_ufssp
from core.docx_render import (
    apply_signature_slot,
    expand_list_placeholder,
    remove_paragraph,
    replace_placeholders,
)
from core.fssp_parser import parse_ru_date
from core.logging_setup import get_logger
from core.morphology import (
    detect_gender,
    format_short_fio,
    inflect_court_name_gen,
    inflect_fio,
    inflect_issuer_instrumental,
)
from core.paths import get_asset_path, get_debtor_output_dir, safe_filename, unique_filepath
from core.settings import FsspSettings

logger = get_logger(__name__)

WORD_LOCK = threading.RLock()


@dataclass
class GeneratedBundle:
    osp_code: str
    osp_name: str
    bailiff_fio: str
    ip_numbers: List[str]
    active_count: int
    prior_count: int
    docx_path: str = ""
    pdf_path: str = ""
    signature_inserted: bool = False
    warnings: List[str] = None

    def __post_init__(self) -> None:
        if self.warnings is None:
            self.warnings = []


def convert_word_to_pdf(doc_path: str, output_pdf_path: str) -> None:
    """Convert .docx to .pdf via Microsoft Word COM (thread-safe, identical to Arbitrum)."""
    import pythoncom
    import win32com.client

    with WORD_LOCK:
        pythoncom.CoInitialize()
        word = None
        wdoc = None
        try:
            word = win32com.client.DispatchEx("Word.Application")
            word.Visible = False
            word.DisplayAlerts = 0
            try:
                word.ScreenUpdating = False
            except Exception:
                pass

            wdoc = word.Documents.Open(
                os.path.abspath(doc_path),
                ReadOnly=True,
                ConfirmConversions=False,
                Visible=False,
                AddToRecentFiles=False,
            )
            wdoc.SaveAs2(os.path.abspath(output_pdf_path), FileFormat=17)
        finally:
            if wdoc is not None:
                try:
                    wdoc.Close(SaveChanges=0)
                except Exception:
                    pass
                del wdoc
            if word is not None:
                try:
                    word.Quit(SaveChanges=0)
                except Exception:
                    pass
                del word
            try:
                pythoncom.CoUninitialize()
            except Exception:
                pass


def merge_pdfs(pdf_paths: List[str], output_path: str) -> str:
    """Merge motion PDF + court decision/petition PDFs into one PDF file."""
    import pypdf

    writer = pypdf.PdfWriter()
    for p in pdf_paths:
        if not p or not os.path.isfile(p):
            continue
        reader = pypdf.PdfReader(p)
        for page in reader.pages:
            writer.add_page(page)
    with open(output_path, "wb") as fh:
        writer.write(fh)
    return output_path


def _format_doc_type_genitive(doc_type: str) -> str:
    low = (doc_type or "").strip().lower()
    if "судебный приказ" in low:
        return "судебного приказа"
    if "исполнительный лист" in low:
        return "исполнительного листа"
    if "постановление судебного пристава" in low or "исполнительского сбора" in low:
        return "постановления судебного пристава-исполнителя"
    if "исполнительная надпись" in low:
        return "исполнительной надписи нотариуса"
    if "акт" in low:
        return "акта органа"
    if "постановление" in low:
        return "постановления"
    return "исполнительного документа"


def _format_active_ip_bullet(ip: Dict[str, Any], is_last: bool) -> str:
    ip_num = (ip.get("ip_number") or "").strip()
    ip_date = (ip.get("ip_date") or "").strip()
    head = f"– № {ip_num}"
    if ip_date:
        head += f" от {ip_date} г."

    doc_type = (ip.get("doc_type") or "").strip()
    doc_date = (ip.get("doc_date") or "").strip()
    doc_num = (ip.get("doc_number") or "").strip()
    doc_issuer = (ip.get("doc_issuer") or "").strip()
    is_fee_doc = bool(ip.get("has_fee")) and ("постановление" in doc_type.lower() or "сбор" in (ip.get("subject") or "").lower())
    consolidated = (ip.get("consolidated_ip") or "").strip()

    basis_parts = []
    if doc_type or doc_num or doc_date:
        dt_gen = _format_doc_type_genitive(doc_type)
        chunk = f"возбуждённое на основании {dt_gen}"
        if doc_date:
            chunk += f" от {doc_date} г."
        if doc_num:
            chunk += f" № {doc_num}"
        if is_fee_doc and "сбор" in (doc_type.lower() + " " + (ip.get("subject") or "").lower()):
            chunk += " (взыскание исполнительского сбора)"
        basis_parts.append(chunk)

    if doc_issuer:
        issuer_inst = inflect_issuer_instrumental(doc_issuer)
        basis_parts.append(f"выданного {issuer_inst}")

    text = head
    if basis_parts:
        text += ", " + ", ".join(basis_parts)

    if consolidated:
        text += f" (объединено в сводное ИП № {consolidated})"

    return text + ("." if is_last else ";")


def _format_prior_ended_paragraph(
    prior_ips: List[Dict[str, Any]],
    bailiff_fio_gen: str,
    osp_name: str,
) -> str:
    if not prior_ips:
        return ""
    parts = []
    reasons = set()
    for ip in prior_ips:
        s = f"№ {ip.get('ip_number', '').strip()}"
        if ip.get("ip_date"):
            s += f" от {ip['ip_date'].strip()} г."
        parts.append(s)
        er = (ip.get("end_reason") or "").strip()
        if er:
            # Normalize "ст. 46 ч. 1 п. 3" -> "п. 3 ч. 1 ст. 46"
            m = re.search(r"ст\.?\s*(4[67])\s*ч\.?\s*(\d+)\s*п\.?\s*(\d+)", er, re.IGNORECASE)
            if m:
                reasons.add(f"п. {m.group(3)} ч. {m.group(2)} ст. {m.group(1)}")
            else:
                reasons.add(er)

    if len(parts) == 1:
        ip_list_str = parts[0]
        noun = "исполнительное производство"
        verb = "находилось"
        participle = "оконченное"
    else:
        ip_list_str = ", ".join(parts[:-1]) + " и " + parts[-1]
        noun = "исполнительные производства"
        verb = "находились"
        participle = "оконченные"

    where_str = (
        f"судебного пристава-исполнителя {bailiff_fio_gen}"
        if bailiff_fio_gen
        else osp_name
    )

    reason_str = ", ".join(sorted(reasons)) if reasons else "п. 3 ч. 1 ст. 46"
    return (
        f"Кроме того, в производстве {where_str} ранее {verb} {noun} {ip_list_str}, "
        f"{participle} на основании {reason_str} ФЗ «Об исполнительном производстве»."
    )


def _compute_years_span(ips: List[Dict[str, Any]]) -> str:
    years = set()
    for ip in ips:
        for k in ("doc_date", "ip_date"):
            dt = parse_ru_date(ip.get(k) or "")
            if dt:
                years.add(dt.year)
    if not years:
        return ""
    lo, hi = min(years), max(years)
    if lo == hi:
        return f" (в {lo} г.)"
    return f" (в период {lo}–{hi} гг.)"


def _build_attachments_list(
    court_name_gen: str,
    case_number: str,
    petition_date: str,
    decision_date: str,
    extra_labels: List[str],
) -> List[str]:
    items: List[str] = []
    if petition_date:
        items.append(
            f"Копия определения {court_name_gen} от {petition_date} г. по делу № {case_number}"
        )
    if decision_date:
        items.append(
            f"Копия решения {court_name_gen} от {decision_date} г. по делу № {case_number}"
        )
    for lbl in extra_labels:
        clean = (lbl or "").strip().rstrip(";.")
        if clean:
            items.append(clean)

    if not items:
        items.append(f"Копия решения {court_name_gen} по делу № {case_number}")

    formatted = []
    for idx, text in enumerate(items, start=1):
        end = "." if idx == len(items) else ";"
        formatted.append(f"{idx}. {text}{end}")
    return formatted


def generate_motion_end_ip(
    *,
    debtor: DebtorRecord,
    settings: FsspSettings,
    osp_code: str,
    osp_name: str,
    osp_address: str,
    ufssp_name: str,
    bailiff_fio: str,
    ips: List[Dict[str, Any]],
    doc_date: str,
    attachment_pdfs: List[Tuple[str, str]],  # list of (slot, path)
    save_docx: bool = True,
    merge_pdf: bool = True,
    output_base_dir: Optional[str] = None,
) -> GeneratedBundle:
    """Generate motion_end_ip (.docx and/or merged .pdf) for a single OSP/bailiff group."""
    template_path = get_asset_path("templates", "motion_end_ip.docx")
    if not os.path.isfile(template_path):
        raise FileNotFoundError(f"Не найден шаблон ходатайства: {template_path}")

    active_ips = [ip for ip in ips if ip.get("status") != "ended_prior"]
    prior_ips = [ip for ip in ips if ip.get("status") == "ended_prior"]

    if not active_ips and not prior_ips:
        raise ValueError("Не выбрано ни одного исполнительного производства для данного ОСП.")

    warnings: List[str] = []

    # Gender & declensions
    debtor_gender = detect_gender(debtor.full_name)
    debtor_fio_gen = debtor.full_name_gen or inflect_fio(debtor.full_name, "gent", gender=debtor_gender)
    debtor_fio_dat = inflect_fio(debtor.full_name, "datv", gender=debtor_gender)
    debtor_short_gen = format_short_fio(debtor_fio_gen)
    debtor_bankrupt_phrase = (
        "признана несостоятельной (банкротом)"
        if debtor_gender == "female"
        else "признан несостоятельным (банкротом)"
    )

    mgr_fio = settings.manager_fio or "Финансовый управляющий"
    mgr_gender = settings.manager_gender or detect_gender(mgr_fio)
    mgr_fio_gen = settings.manager_fio_gen or inflect_fio(mgr_fio, "gent", gender=mgr_gender)
    mgr_fio_dat = inflect_fio(mgr_fio, "datv", gender=mgr_gender)
    mgr_short_fio = format_short_fio(mgr_fio)
    mgr_approved_verb = "утверждена" if mgr_gender == "female" else "утверждён"

    bailiff_clean = (bailiff_fio or "").strip()
    bailiff_gender = detect_gender(bailiff_clean) if bailiff_clean else "male"
    bailiff_dat = inflect_fio(bailiff_clean, "datv", gender=bailiff_gender) if bailiff_clean else ""
    bailiff_gen = inflect_fio(bailiff_clean, "gent", gender=bailiff_gender) if bailiff_clean else ""

    if not ufssp_name:
        _, ufssp_name = resolve_region_and_ufssp(
            osp_code=osp_code,
            address=osp_address or debtor.address,
            court_name=debtor.court_name,
        )

    osp_header_block = f"{osp_name}\n{ufssp_name}".strip() if ufssp_name else osp_name
    bailiff_header_block = (
        f"Судебному приставу-исполнителю\n{bailiff_dat}"
        if bailiff_dat
        else "Судебному приставу-исполнителю"
    )
    bailiff_at_clause = f" у судебного пристава-исполнителя {bailiff_gen}" if bailiff_gen else ""

    # Manager contacts
    mgr_contacts = [x for x in (settings.manager_phone, settings.manager_email, settings.manager_corr_address) if x]
    mgr_contacts_block = "\n".join(mgr_contacts)

    # Debtor contacts
    debtor_contact_lines = []
    if debtor.email:
        debtor_contact_lines.append(debtor.email)
    if debtor.phone:
        ph = debtor.phone if debtor.phone.lower().startswith("тел") else f"Тел.: {debtor.phone}"
        debtor_contact_lines.append(ph)
    debtor_contacts_block = "\n".join(debtor_contact_lines)

    # Debtor details
    birth_bits = []
    if debtor.birth_date:
        birth_bits.append(f"дата рождения: {debtor.birth_date} г.")
    if debtor.birth_place:
        birth_bits.append(f"место рождения: {debtor.birth_place}")
    debtor_birth_paren = f" ({', '.join(birth_bits)})" if birth_bits else ""
    debtor_birth_date_paren = f" (дата рождения: {debtor.birth_date} г.)" if debtor.birth_date else ""

    full_details_bits = list(birth_bits)
    if debtor.address:
        full_details_bits.append(f"адрес регистрации: {debtor.address}")
    if debtor.snils:
        full_details_bits.append(f"СНИЛС: {debtor.snils}")
    if debtor.inn:
        full_details_bits.append(f"ИНН: {debtor.inn}")
    debtor_full_details = ", ".join(full_details_bits)

    mgr_details_bits = []
    if settings.manager_inn:
        mgr_details_bits.append(f"ИНН {settings.manager_inn}")
    if settings.manager_snils:
        mgr_details_bits.append(f"СНИЛС {settings.manager_snils}")
    if settings.manager_phone:
        mgr_details_bits.append(f"телефон: {settings.manager_phone}")
    if settings.manager_email:
        mgr_details_bits.append(f"эл. почта: {settings.manager_email}")
    if settings.manager_corr_address:
        mgr_details_bits.append(f"почтовый адрес: {settings.manager_corr_address}")
    mgr_full_details = ", ".join(mgr_details_bits)

    court_name_gen = inflect_court_name_gen(debtor.court_name)
    case_num = debtor.case_number or "________"
    pet_date = (debtor.petition_date or "").strip()
    dec_date = (debtor.decision_date or "").strip()

    if not dec_date:
        warnings.append("Не указана дата решения о признании банкротом.")
    if not pet_date:
        warnings.append("Не указана дата определения о принятии заявления о банкротстве.")

    years_span = _compute_years_span(active_ips)
    if pet_date:
        petition_sentence = (
            f"Заявление о признании {debtor_short_gen} банкротом принято к производству "
            f"определением {court_name_gen} по делу № {case_num} от {pet_date} г. "
        )
        non_current_prefix = (
            f"Все исполнительные документы и постановления по указанным выше исполнительным "
            f"производствам вынесены до {pet_date} г.{years_span}, следовательно, "
            f"задолженность возникла до принятия заявления о признании должника банкротом "
            f"и данные требования "
        )
    else:
        petition_sentence = ""
        non_current_prefix = (
            f"Все исполнительные документы и постановления по указанным выше исполнительным "
            f"производствам вынесены до принятия заявления о признании должника банкротом{years_span}, "
            f"следовательно, данные требования "
        )

    # Bullets & short list
    bullets = [
        _format_active_ip_bullet(ip, is_last=(i == len(active_ips) - 1))
        for i, ip in enumerate(active_ips)
    ]
    short_ip_parts = []
    consolidated_set = []
    any_fee = False
    for ip in active_ips:
        s = f"№ {ip.get('ip_number', '').strip()}"
        if ip.get("ip_date"):
            s += f" от {ip['ip_date'].strip()} г."
        short_ip_parts.append(s)
        if ip.get("consolidated_ip") and ip["consolidated_ip"] not in consolidated_set:
            consolidated_set.append(ip["consolidated_ip"])
        if ip.get("has_fee"):
            any_fee = True

    active_short_list = ", ".join(short_ip_parts) if short_ip_parts else "указанные выше исполнительные производства"

    note_bits = []
    if consolidated_set:
        sd_str = ", ".join(f"№ {sd}" for sd in consolidated_set)
        note_bits.append(f"сводное ИП {sd_str}")
    if any_fee:
        note_bits.append("все постановления о взыскании исполнительского сбора")
    consolidated_and_fee_note = f" (включая {' и '.join(note_bits)})" if note_bits else ""

    prior_paragraph = _format_prior_ended_paragraph(prior_ips, bailiff_gen, osp_name)

    extra_labels = [
        os.path.splitext(os.path.basename(p))[0]
        for slot, p in attachment_pdfs
        if slot == "extra" and p and os.path.isfile(p)
    ]
    attachments_text_list = _build_attachments_list(
        court_name_gen=court_name_gen,
        case_number=case_num,
        petition_date=pet_date,
        decision_date=dec_date,
        extra_labels=extra_labels,
    )

    doc = docx.Document(template_path)

    # Expand dynamic lists first
    expand_list_placeholder(doc, "{{ACTIVE_IP_ITEM}}", bullets)
    expand_list_placeholder(doc, "{{ATTACHMENT_ITEM}}", attachments_text_list)

    # Remove optional prior-ended paragraph if empty
    if not prior_paragraph:
        for p in list(doc.paragraphs):
            if "{{PRIOR_ENDED_PARAGRAPH}}" in p.text:
                remove_paragraph(p)
                break

    # Remove empty debtor contacts paragraph in header table if no email/phone
    if not debtor_contacts_block and doc.tables:
        cell = doc.tables[0].rows[0].cells[1]
        for p in list(cell.paragraphs):
            if "{{DEBTOR_CONTACTS_BLOCK}}" in p.text:
                remove_paragraph(p)
                break

    mapping = {
        "OSP_HEADER_BLOCK": osp_header_block,
        "OSP_NAME": osp_name,
        "OSP_ADDRESS": osp_address or "",
        "BAILIFF_HEADER_BLOCK": bailiff_header_block,
        "BAILIFF_AT_CLAUSE": bailiff_at_clause,
        "MANAGER_FIO": mgr_fio,
        "MANAGER_FIO_GEN": mgr_fio_gen,
        "MANAGER_FIO_DAT": mgr_fio_dat,
        "MANAGER_SHORT_FIO": mgr_short_fio,
        "MANAGER_APPROVED_VERB": mgr_approved_verb,
        "MANAGER_CONTACTS_BLOCK": mgr_contacts_block,
        "MANAGER_FULL_DETAILS": mgr_full_details,
        "MANAGER_CORR_ADDRESS": settings.manager_corr_address or "________",
        "MANAGER_EMAIL": settings.manager_email or "________",
        "DEBTOR_FIO": debtor.full_name,
        "DEBTOR_FIO_GEN": debtor_fio_gen,
        "DEBTOR_FIO_DAT": debtor_fio_dat,
        "DEBTOR_CONTACTS_BLOCK": debtor_contacts_block,
        "DEBTOR_BIRTH_PAREN": debtor_birth_paren,
        "DEBTOR_BIRTH_DATE_PAREN": debtor_birth_date_paren,
        "DEBTOR_FULL_DETAILS": debtor_full_details,
        "DEBTOR_BANKRUPT_PHRASE": debtor_bankrupt_phrase,
        "COURT_NAME_GEN": court_name_gen,
        "CASE_NUMBER": case_num,
        "DECISION_DATE": dec_date or "________",
        "PETITION_SENTENCE": petition_sentence,
        "NON_CURRENT_SENTENCE_PREFIX": non_current_prefix,
        "PRIOR_ENDED_PARAGRAPH": prior_paragraph,
        "ACTIVE_IP_SHORT_LIST": active_short_list,
        "CONSOLIDATED_AND_FEE_NOTE": consolidated_and_fee_note,
        "DOC_DATE": doc_date or datetime.now().strftime("%d.%m.%Y"),
    }

    leftover = replace_placeholders(doc, mapping)
    # SIGNATURE_SLOT is handled separately right below
    leftover.discard("SIGNATURE_SLOT")
    if leftover:
        warnings.append(f"Остались незаполненные поля: {', '.join(sorted(leftover))}")

    sig_path = settings.resolved_signature_path()
    sig_inserted = apply_signature_slot(doc, sig_path)

    # Determine output file paths
    base_dir = output_base_dir or settings.output_dir
    out_dir = get_debtor_output_dir(base_dir, debtor.full_name, debtor.case_number)

    short_osp = re.sub(r"\s+", " ", osp_name).strip()
    if len(short_osp) > 45:
        short_osp = short_osp[:45].rstrip(" ,.")
    debtor_surname = (debtor.full_name.split() or ["Должник"])[0]
    base_name = safe_filename(f"Ходатайство об окончании ИП — {short_osp} ({debtor_surname})")

    final_docx_path = ""
    final_pdf_path = ""

    if save_docx:
        final_docx_path = unique_filepath(os.path.join(out_dir, f"{base_name}.docx"))
        doc.save(final_docx_path)
        work_docx = final_docx_path
        tmp_dir = None
    else:
        tmp_dir = tempfile.mkdtemp(prefix="arbitrum_fssp_")
        work_docx = os.path.join(tmp_dir, f"{base_name}.docx")
        doc.save(work_docx)

    try:
        if merge_pdf or not save_docx:
            motion_pdf_tmp = os.path.join(
                tempfile.gettempdir(), f"fssp_motion_{os.getpid()}_{id(doc)}.pdf"
            )
            try:
                convert_word_to_pdf(work_docx, motion_pdf_tmp)
                final_pdf_path = unique_filepath(os.path.join(out_dir, f"{base_name}.pdf"))

                valid_attachments = [
                    p for _, p in attachment_pdfs
                    if p and os.path.isfile(p) and p.lower().endswith(".pdf")
                ]
                if merge_pdf and valid_attachments:
                    merge_pdfs([motion_pdf_tmp] + valid_attachments, final_pdf_path)
                else:
                    import shutil
                    shutil.copy2(motion_pdf_tmp, final_pdf_path)
            except Exception as exc:
                logger.warning("Ошибка конвертации в PDF: %s", exc, exc_info=True)
                warnings.append(f"PDF не создан (проверьте Microsoft Word): {exc}")
                if not final_docx_path:
                    # Fallback: save docx so user still gets their document
                    final_docx_path = unique_filepath(os.path.join(out_dir, f"{base_name}.docx"))
                    doc.save(final_docx_path)
            finally:
                if os.path.exists(motion_pdf_tmp):
                    try:
                        os.remove(motion_pdf_tmp)
                    except OSError:
                        pass
    finally:
        if tmp_dir and os.path.isdir(tmp_dir):
            import shutil
            shutil.rmtree(tmp_dir, ignore_errors=True)

    return GeneratedBundle(
        osp_code=osp_code,
        osp_name=osp_name,
        bailiff_fio=bailiff_clean,
        ip_numbers=[str(ip.get("ip_number") or "") for ip in active_ips],
        active_count=len(active_ips),
        prior_count=len(prior_ips),
        docx_path=final_docx_path,
        pdf_path=final_pdf_path,
        signature_inserted=sig_inserted,
        warnings=warnings,
    )
