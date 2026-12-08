"""Placeholder rendering, paragraph cloning, and inline signature insertion for .docx."""

from __future__ import annotations

import copy
import os
import re
from typing import Dict, Iterable, List, Optional, Set

from docx.document import Document as DocumentType
from docx.shared import Cm
from docx.text.paragraph import Paragraph

PLACEHOLDER_RE = re.compile(r"\{\{\s*([A-Za-z0-9_]+)\s*\}\}")


def _iter_paragraphs(container) -> Iterable[Paragraph]:
    for paragraph in getattr(container, "paragraphs", []):
        yield paragraph
    for table in getattr(container, "tables", []):
        for row in table.rows:
            for cell in row.cells:
                yield from _iter_paragraphs(cell)


def iter_document_paragraphs(doc: DocumentType) -> Iterable[Paragraph]:
    yield from _iter_paragraphs(doc)
    for section in doc.sections:
        for part in (
            section.header,
            section.footer,
            section.first_page_header,
            section.first_page_footer,
            section.even_page_header,
            section.even_page_footer,
        ):
            if part is not None:
                yield from _iter_paragraphs(part)


def set_paragraph_text_preserve_format(paragraph: Paragraph, text: str) -> None:
    """Replace paragraph text while preserving the first run's formatting."""
    runs = paragraph.runs
    if not runs:
        paragraph.add_run(text)
        return
    runs[0].text = text
    for run in runs[1:]:
        run.text = ""


def remove_paragraph(paragraph: Paragraph) -> None:
    el = paragraph._element
    parent = el.getparent()
    if parent is not None:
        parent.remove(el)


def expand_list_placeholder(
    doc: DocumentType,
    placeholder_token: str,
    items: List[str],
) -> None:
    """Find the prototype paragraph containing ``placeholder_token`` and clone it for each item.

    If ``items`` is empty, removes the prototype paragraph cleanly.
    """
    target: Optional[Paragraph] = None
    for p in list(doc.paragraphs):
        if placeholder_token in p.text:
            target = p
            break
    if target is None:
        return

    if not items:
        remove_paragraph(target)
        return

    # Set first item on the prototype paragraph itself
    set_paragraph_text_preserve_format(target, items[0])
    anchor_el = target._element

    # Deep-copy the XML element for remaining items to preserve exact indents/spacing/fonts
    for item_text in items[1:]:
        new_el = copy.deepcopy(anchor_el)
        anchor_el.addnext(new_el)
        new_p = Paragraph(new_el, target._parent)
        set_paragraph_text_preserve_format(new_p, item_text)
        anchor_el = new_el


def replace_placeholders(doc: DocumentType, mapping: Dict[str, str]) -> Set[str]:
    """Replace {{KEY}} placeholders across body, tables, headers, preserving multi-run formatting."""
    normalized = {str(k).upper(): "" if v is None else str(v) for k, v in mapping.items()}

    def _sub(match: re.Match) -> str:
        return normalized.get(match.group(1).upper(), match.group(0))

    for paragraph in list(iter_document_paragraphs(doc)):
        text = paragraph.text
        if "{{" not in text:
            continue

        # Try replacing inside individual runs first so mixed bold/regular runs (like P18) survive!
        replaced_in_runs = False
        for run in paragraph.runs:
            if "{{" in run.text:
                new_r = PLACEHOLDER_RE.sub(_sub, run.text)
                if new_r != run.text:
                    run.text = new_r
                    replaced_in_runs = True

        # If a placeholder was split across multiple runs, fall back to whole-paragraph replacement
        if "{{" in paragraph.text:
            new_text = PLACEHOLDER_RE.sub(_sub, paragraph.text)
            if new_text != paragraph.text:
                set_paragraph_text_preserve_format(paragraph, new_text)
        elif not replaced_in_runs:
            new_text = PLACEHOLDER_RE.sub(_sub, text)
            if new_text != text:
                set_paragraph_text_preserve_format(paragraph, new_text)

    return collect_placeholders(doc)


def collect_placeholders(doc: DocumentType) -> Set[str]:
    found: Set[str] = set()
    for paragraph in iter_document_paragraphs(doc):
        for match in PLACEHOLDER_RE.finditer(paragraph.text):
            found.add(match.group(1).upper())
    return found


def apply_signature_slot(
    doc: DocumentType,
    signature_path: Optional[str],
    slot_token: str = "{{SIGNATURE_SLOT}}",
) -> bool:
    """Replace ``{{SIGNATURE_SLOT}}`` with an inline facsimile image or an underline fallback.

    Returns True if facsimile image was inserted, False if underline fallback was used.
    """
    has_sig = bool(signature_path and os.path.isfile(signature_path))

    for paragraph in list(iter_document_paragraphs(doc)):
        if slot_token not in paragraph.text:
            continue

        full_text = paragraph.text
        before, after = full_text.split(slot_token, 1)

        # Capture basic font properties from the first run
        font_name = None
        font_size = None
        if paragraph.runs:
            font_name = paragraph.runs[0].font.name
            font_size = paragraph.runs[0].font.size

        # Clear existing runs
        for r in list(paragraph.runs):
            r.text = ""

        r_before = paragraph.runs[0] if paragraph.runs else paragraph.add_run()
        r_before.text = before
        if font_name:
            r_before.font.name = font_name
        if font_size:
            r_before.font.size = font_size

        inserted_img = False
        if has_sig and signature_path:
            try:
                from PIL import Image

                with Image.open(signature_path) as im:
                    w, h = im.size
                aspect = (w / h) if h else 1.5
                target_h_cm = 1.25
                target_w_cm = min(2.6, target_h_cm * aspect)
                if target_w_cm == 2.6 and aspect > 0:
                    target_h_cm = target_w_cm / aspect

                r_img = paragraph.add_run()
                r_img.add_picture(signature_path, width=Cm(target_w_cm), height=Cm(target_h_cm))
                inserted_img = True
            except Exception:
                inserted_img = False

        if not inserted_img:
            r_line = paragraph.add_run("_______________")
            if font_name:
                r_line.font.name = font_name
            if font_size:
                r_line.font.size = font_size

        r_after = paragraph.add_run(after)
        if font_name:
            r_after.font.name = font_name
        if font_size:
            r_after.font.size = font_size

        return inserted_img

    return False
