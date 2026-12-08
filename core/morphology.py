"""Russian morphology, FIO declension, and FSSP text normalization helpers."""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Optional

try:
    import pymorphy3
except ImportError:
    pymorphy3 = None


@lru_cache(maxsize=1)
def _get_morph():
    if pymorphy3 is None:
        return None
    return pymorphy3.MorphAnalyzer()


def detect_gender(fio: str) -> str:
    """Detect 'female' or 'male' from FIO (patronymic -> surname -> pymorphy3)."""
    parts = [p.strip(".,") for p in (fio or "").split() if p.strip(".,")]
    if not parts:
        return "male"
    if len(parts) >= 3:
        patr = parts[2].lower()
        if patr.endswith(("вна", "чна", "шна", "ична", "инична", "овна", "евна")):
            return "female"
        if patr.endswith(("вич", "мич", "ьич", "ович", "евич")):
            return "male"

    surname = parts[0].lower()
    if surname.endswith(("ова", "ева", "ёва", "ина", "ына", "ая", "яя")):
        return "female"
    if surname.endswith(("ов", "ев", "ёв", "ин", "ын", "ский", "цкий", "ой")):
        return "male"

    morph = _get_morph()
    if morph is not None:
        for token in parts:
            if len(token) <= 2:
                continue
            p = morph.parse(token)[0]
            if "femn" in p.tag:
                return "female"
            if "masc" in p.tag:
                return "male"
    return "male"


def _restore_case(original: str, inflected: str) -> str:
    if not original or not inflected:
        return inflected or original
    if original.isupper() and len(original) > 1:
        return inflected.upper()
    if original[0].isupper():
        return inflected[0].upper() + inflected[1:]
    return inflected


def _inflect_word(word: str, target_case: str, gender: Optional[str] = None, is_surname: bool = False) -> str:
    morph = _get_morph()
    if not word or morph is None:
        return word

    # Initial like "А." or "А.А."
    if len(word.rstrip(".")) <= 1 or "." in word:
        return word

    # Hyphenated surnames
    if "-" in word:
        return "-".join(_inflect_word(p, target_case, gender, is_surname) for p in word.split("-"))

    # Indeclinable female surnames ending in consonant / -о / -е / -и / -у / -ю / -ко / -их / -ых
    low = word.lower()
    if is_surname:
        if low.endswith(("ко", "енко", "их", "ых", "ово", "аго", "яго", "е", "и", "о", "у", "ю")):
            return word
        if gender == "female" and not low.endswith(("а", "я")):
            return word

    parses = morph.parse(word)
    chosen = None
    for p in parses:
        if is_surname and "Surn" in p.tag:
            if not gender or (gender == "female" and "femn" in p.tag) or (gender == "male" and "masc" in p.tag):
                chosen = p
                break
    if chosen is None:
        for p in parses:
            if "Name" in p.tag or "Patr" in p.tag or "Surn" in p.tag:
                if not gender or (gender == "female" and "femn" in p.tag) or (gender == "male" and "masc" in p.tag):
                    chosen = p
                    break
    if chosen is None:
        chosen = parses[0]

    grammemes = {target_case}
    if gender == "female" and "femn" in chosen.tag:
        grammemes.add("femn")
    elif gender == "male" and "masc" in chosen.tag:
        grammemes.add("masc")

    res = chosen.inflect(grammemes) or chosen.inflect({target_case})
    if not res:
        return word
    return _restore_case(word, res.word)


def inflect_fio(fio: str, target_case: str = "gent", gender: Optional[str] = None) -> str:
    """Inflect full or short FIO into Russian grammatical case ('gent', 'datv', 'ablt')."""
    text = (fio or "").strip()
    if not text:
        return ""
    g = gender or detect_gender(text)
    parts = text.split()
    out = []
    for idx, token in enumerate(parts):
        out.append(_inflect_word(token, target_case, gender=g, is_surname=(idx == 0)))
    return " ".join(out)


def format_short_fio(fio: str) -> str:
    """'Гусарова Ксения Андреевна' -> 'Гусарова К. А.'."""
    parts = [p.strip() for p in (fio or "").split() if p.strip()]
    if not parts:
        return ""
    surname = parts[0]
    if len(parts) >= 3:
        n1 = parts[1].rstrip(".")
        n2 = parts[2].rstrip(".")
        return f"{surname} {n1[0].upper()}. {n2[0].upper()}."
    if len(parts) == 2:
        # Handle already-short "Новикова А.А."
        rest = parts[1].replace(" ", "")
        m = re.match(r"^([А-ЯЁA-Z])\.([А-ЯЁA-Z])\.?$", rest, re.IGNORECASE)
        if m:
            return f"{surname} {m.group(1).upper()}. {m.group(2).upper()}."
        return f"{surname} {parts[1][0].upper()}."
    return surname


def normalize_bailiff_fio(raw_fio: str) -> str:
    """'НОВИКОВА А. А.' -> 'Новикова А. А.'."""
    text = re.sub(r"\s+", " ", (raw_fio or "").strip())
    if not text:
        return ""
    # Split attached initials like "А.А." -> "А. А."
    text = re.sub(r"([А-ЯЁA-Z])\.([А-ЯЁA-Z])\.", r"\1. \2.", text)
    parts = text.split()
    result = []
    for i, part in enumerate(parts):
        if "." in part or len(part) == 1:
            p = part.upper()
            if not p.endswith("."):
                p += "."
            result.append(p)
        else:
            if "-" in part:
                result.append("-".join(seg.capitalize() for seg in part.split("-")))
            else:
                result.append(part.capitalize())
    return " ".join(result)


def inflect_court_name_gen(court_name: str) -> str:
    """'Арбитражный суд Новосибирской области' -> 'Арбитражного суда Новосибирской области'."""
    text = (court_name or "").strip()
    if not text:
        return "арбитражного суда"
    # Common exact pattern
    replaced = re.sub(
        r"^Арбитражный\s+суд\b",
        "Арбитражного суда",
        text,
        flags=re.IGNORECASE,
    )
    if replaced != text:
        return replaced
    return text


def clean_osp_address(raw_address: str) -> str:
    """Clean raw FSSP address like '630079, Россия, Новосибирская область, , Новосибирск, , Титова, 41/1, ,'."""
    text = (raw_address or "").strip()
    if not text:
        return ""
    parts = [p.strip() for p in text.split(",")]
    cleaned = []
    for p in parts:
        if not p:
            continue
        if p.lower() in ("россия", "российская федерация", "рф"):
            continue
        cleaned.append(p)
    result = ", ".join(cleaned)
    result = re.sub(r"\s+", " ", result).strip(" ,")
    return result


def normalize_issuer_name(raw_issuer: str) -> str:
    """Normalize ALL-CAPS FSSP court/issuer strings into readable Russian text."""
    text = re.sub(r"\s+", " ", (raw_issuer or "").strip())
    if not text:
        return ""
    # Remove trailing INN (10 or 12 digits at end)
    text = re.sub(r"\s+\d{10,12}\s*$", "", text).strip(" ,.;")
    if not text:
        return ""

    # If mostly uppercase, gently normalize while keeping abbreviations
    letters = [c for c in text if c.isalpha()]
    if letters and sum(1 for c in letters if c.isupper()) / len(letters) > 0.7:
        words = text.split()
        out = []
        keep_upper = {
            "ОСП", "МОСП", "РОСП", "ГОСП", "СОСП", "УФССП", "ГУФССП", "ФССП",
            "РФ", "ГП", "ГИБДД", "МВД", "ФНС", "ИФНС", "МИФНС", "СФР", "ПФР",
            "ВАШ", "ИП", "АС",
        }
        keep_lower = {"по", "в", "во", "на", "при", "и", "от", "об", "о", "г.", "с.", "п.", "ул.", "д.", "р-на", "р-ну", "обл."}
        for i, w in enumerate(words):
            w_clean = w.strip(".,()«»\"'")
            if w_clean.upper() in keep_upper:
                out.append(w.upper())
            elif w.lower() in keep_lower and i > 0:
                out.append(w.lower())
            elif w.lower() in ("г.", "г"):
                out.append("г.")
            elif i == 0:
                out.append(w.capitalize())
            else:
                # Keep capitalized proper nouns after "г." or district names, lowercase common words
                prev = words[i - 1].lower() if i > 0 else ""
                if prev in ("г.", "г", "по", "№") or w.lower().endswith(("ского", "цкого", "ного", "ской", "цкой", "новосибирска", "москвы", "россии")):
                    out.append(w.capitalize())
                else:
                    out.append(w.lower())
        text = " ".join(out)
        # Polish common phrases
        text = re.sub(r"\bсудебный участок\b", "Судебный участок", text, flags=re.IGNORECASE)
        text = re.sub(r"\bрайонный суд\b", "районный суд", text, flags=re.IGNORECASE)
        text = re.sub(r"\bг\.\s+([а-яё])", lambda m: f"г. {m.group(1).upper()}", text)
    return text


def inflect_issuer_instrumental(issuer: str) -> str:
    """Convert 'Судебный участок № 5 Ленинского...' -> 'Судебным участком № 5 Ленинского...' for 'выданного ...'."""
    norm = normalize_issuer_name(issuer)
    if not norm:
        return ""
    replacements = [
        (r"^Судебный\s+участок\b", "Судебным участком"),
        (r"^Мировой\s+судья\b", "Мировым судьёй"),
        (r"^Арбитражный\s+суд\b", "Арбитражным судом"),
        (r"^Районный\s+суд\b", "Районным судом"),
        (r"^Городской\s+суд\b", "Городским судом"),
    ]
    for pattern, repl in replacements:
        res = re.sub(pattern, repl, norm, flags=re.IGNORECASE)
        if res != norm:
            return res
    return norm
