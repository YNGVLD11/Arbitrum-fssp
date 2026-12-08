"""Semi-automated Playwright scraper for fssp.gov.ru (modeled on Arbitrum's kad_parser).

Automatically opens the FSSP Bank of Enforcement Proceedings, fills the debtor's
region, FIO, and birth date from Arbitrum's DB, clicks Search, and waits for the
user to solve the captcha in the visible browser window. Once results load,
automatically extracts all rows across pagination pages and closes the browser.
"""

from __future__ import annotations

import os
import re
import tempfile
import time
from typing import Any, Callable, Dict, List, Optional

from core.fssp_parser import parse_fssp_table_rows
from core.logging_setup import get_logger

logger = get_logger(__name__)

FSSP_SEARCH_URL = "https://fssp.gov.ru/iss/ip"


def _get_fssp_profile_dir() -> str:
    local_app = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    profile_dir = os.path.join(local_app, "ArbitrumFSSP", "cache", "fssp_profile")
    try:
        os.makedirs(profile_dir, exist_ok=True)
        return profile_dir
    except OSError:
        fallback = os.path.join(tempfile.gettempdir(), "arbitrum_fssp_profile")
        os.makedirs(fallback, exist_ok=True)
        return fallback


def _launch_visible_browser(p, profile_dir: str):
    args = [
        "--disable-blink-features=AutomationControlled",
        "--window-size=1240,860",
        "--window-position=100,60",
    ]
    for channel in ("msedge", "chrome", None):
        try:
            kwargs: Dict[str, Any] = {
                "user_data_dir": profile_dir,
                "headless": False,
                "locale": "ru-RU",
                "viewport": {"width": 1220, "height": 800},
                "args": args,
            }
            if channel:
                kwargs["channel"] = channel
            return p.chromium.launch_persistent_context(**kwargs)
        except Exception:
            continue
    raise RuntimeError(
        "Не удалось запустить браузер (Edge/Chrome) через Playwright. "
        "Убедитесь, что установлен Microsoft Edge или Google Chrome."
    )


def _split_fio(full_name: str) -> tuple[str, str, str]:
    parts = [p.strip() for p in (full_name or "").split() if p.strip()]
    last = parts[0] if len(parts) >= 1 else ""
    first = parts[1] if len(parts) >= 2 else ""
    patr = " ".join(parts[2:]) if len(parts) >= 3 else ""
    return last, first, patr


def _extract_table_rows_from_frame(frame) -> List[List[str]]:
    """Extract 8-column rows from the FSSP results table inside page or iframe."""
    try:
        rows = frame.evaluate(
            """() => {
                const tables = Array.from(document.querySelectorAll('table.list, table'));
                const out = [];
                for (const tbl of tables) {
                    const trs = Array.from(tbl.querySelectorAll('tr'));
                    for (const tr of trs) {
                        const tds = Array.from(tr.querySelectorAll('td'));
                        if (tds.length >= 6) {
                            out.push(tds.map(td => (td.innerText || td.textContent || '').trim()));
                        }
                    }
                }
                return out;
            }"""
        )
        return rows if isinstance(rows, list) else []
    except Exception:
        return []


def _find_results_frame(page):
    """Return the frame (main page or iframe) that currently contains FSSP results or empty notice."""
    for frame in [page.main_frame] + [f for f in page.frames if f != page.main_frame]:
        try:
            has_content = frame.evaluate(
                """() => {
                    const txt = (document.body && document.body.innerText) || '';
                    if (/по вашему запросу ничего не найдено/i.test(txt)) return 'empty';
                    if (/найдено записей/i.test(txt)) return 'table';
                    const tds = document.querySelectorAll('table.list tr td, table tr td');
                    for (const td of tds) {
                        if (/\\d+\\/\\d{2}\\/\\d{5}-(?:ИП|СД|ИД)/i.test(td.innerText || '')) {
                            return 'table';
                        }
                    }
                    return '';
                }"""
            )
            if has_content:
                return frame, has_content
        except Exception:
            continue
    return None, ""


def _select_region(page, region_name: str) -> None:
    """Select Territorial Organ in FSSP's #region_id <select>."""
    if not region_name:
        return
    clean = region_name.replace("г. ", "").replace("Республика ", "").strip()
    first_word = clean.split()[0] if clean else ""
    stem = first_word[:7] if len(first_word) > 7 else first_word
    if not stem:
        return

    try:
        val = page.evaluate(
            """(kw) => {
                const low = kw.toLowerCase();
                const sel = document.querySelector('#region_id') || document.querySelector("select[name='is[region_id][0]']");
                if (!sel) return '';
                for (const opt of sel.options) {
                    if ((opt.text || '').toLowerCase().includes(low)) {
                        return opt.value;
                    }
                }
                return '';
            }""",
            stem,
        )
        if val:
            page.select_option("#region_id", value=str(val), force=True)
            page.wait_for_timeout(150)
    except Exception:
        logger.debug("Регион не выбран автоматически: %s", region_name)


def _fill_search_form(page, last_name: str, first_name: str, patronymic: str, birth_date: str, region_name: str) -> None:
    """Autofill FSSP physical person search form (#ip_form) using exact live selectors."""
    # Dismiss cookie / popup banners if present
    try:
        page.evaluate(
            """() => {
                document.querySelectorAll('.tingle-modal__close, .cookie-close, .close-modal').forEach(b => {
                    try { b.click(); } catch (e) {}
                });
            }"""
        )
    except Exception:
        pass

    # 1. Select Territorial Organs (#region_id)
    _select_region(page, region_name)

    # 2. Fill FIO fields (#input01, #input02, #input05)
    fio_fields = [
        ("#input01", last_name),
        ("#input02", first_name),
        ("#input05", patronymic),
    ]
    for selector, value in fio_fields:
        if not value:
            continue
        try:
            loc = page.locator(selector).first
            if loc.count() > 0:
                loc.fill(value, timeout=2000)
        except Exception:
            logger.debug("Не удалось заполнить поле %s", selector)

    # 3. Fill birth date (#input06) and hide popup calendar cleanly
    if birth_date:
        try:
            date_loc = page.locator("#input06").first
            if date_loc.count() > 0:
                date_loc.fill(birth_date, timeout=2000)
                page.evaluate(
                    """(val) => {
                        const el = document.querySelector('#input06');
                        if (el) {
                            el.value = val;
                            el.dispatchEvent(new Event('input', {bubbles: true}));
                            el.dispatchEvent(new Event('change', {bubbles: true}));
                            el.blur();
                        }
                        document.querySelectorAll('.ui-datepicker, .datepicker, .air-datepicker, [class*="calendar"]').forEach(c => {
                            c.style.display = 'none';
                        });
                    }""",
                    birth_date,
                )
        except Exception:
            logger.debug("Не удалось заполнить дату рождения")

    page.wait_for_timeout(200)

    # 4. Click exact submit button inside #ip_form (#btn-sbm), NOT the top header search button!
    try:
        btn = page.locator("#btn-sbm, form#ip_form input[type='submit']").first
        if btn.count() > 0:
            btn.click(timeout=2500)
    except Exception:
        pass


def fetch_fssp_proceedings(
    *,
    full_name: str,
    birth_date: str = "",
    region_name: str = "",
    petition_date: str = "",
    status_callback: Optional[Callable[[str], None]] = None,
    timeout_sec: int = 180,
) -> List[Dict[str, Any]]:
    """Open fssp.gov.ru, autofill search, wait for user captcha, scrape all pages."""
    from playwright.sync_api import sync_playwright

    def _emit(msg: str) -> None:
        logger.info("FSSP scraper: %s", msg)
        if status_callback:
            status_callback(msg)

    last_name, first_name, patronymic = _split_fio(full_name)
    profile_dir = _get_fssp_profile_dir()

    with sync_playwright() as p:
        _emit("Запускаем браузер и открываем сайт ФССП...")
        ctx = _launch_visible_browser(p, profile_dir)
        try:
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.goto(FSSP_SEARCH_URL, wait_until="domcontentloaded", timeout=35000)
            page.wait_for_timeout(1200)

            _emit("Заполняем данные должника...")
            _fill_search_form(page, last_name, first_name, patronymic, birth_date, region_name)

            _emit("Введите капчу в открывшемся окне браузера (и выберите регион, если не выбрался)...")

            deadline = time.monotonic() + timeout_sec
            target_frame = None
            result_kind = ""

            while time.monotonic() < deadline:
                if page.is_closed():
                    raise RuntimeError("Окно браузера было закрыто пользователем.")
                target_frame, result_kind = _find_results_frame(page)
                if result_kind:
                    break
                time.sleep(0.7)

            if not result_kind or target_frame is None:
                raise RuntimeError("Превышено время ожидания загрузки таблицы ФССП.")

            if result_kind == "empty":
                _emit("По данным ФССП исполнительные производства не найдены.")
                return []

            # Collect rows across pagination pages
            all_raw_rows: List[List[str]] = []
            seen_row_sigs: set[str] = set()
            max_pages = 15

            for page_idx in range(1, max_pages + 1):
                _emit(f"Считываем страницу {page_idx} результатов ФССП...")
                page.wait_for_timeout(500)
                rows = _extract_table_rows_from_frame(target_frame)
                added = 0
                for r in rows:
                    sig = "|".join(r[:3])
                    if sig not in seen_row_sigs:
                        seen_row_sigs.add(sig)
                        all_raw_rows.append(r)
                        added += 1

                # Try clicking "Следующая" pagination link if present
                try:
                    next_link = target_frame.locator(
                        "a:has-text('Следующая'), a.pagination-next, li.next a"
                    ).first
                    if next_link.count() == 0 or not next_link.is_visible():
                        break
                    next_link.click(timeout=3000)
                    page.wait_for_timeout(1200)
                    # Re-acquire frame in case iframe reloaded
                    nf, rk = _find_results_frame(page)
                    if nf is not None:
                        target_frame = nf
                    if added == 0:
                        break
                except Exception:
                    break

            parsed = parse_fssp_table_rows(all_raw_rows, petition_date=petition_date)
            _emit(f"Загружено записей ИП: {len(parsed)}")
            return parsed
        finally:
            try:
                ctx.close()
            except Exception:
                pass
