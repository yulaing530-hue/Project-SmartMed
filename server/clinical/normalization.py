from __future__ import annotations

import re
import unicodedata
from typing import Iterable

SUFFIX = {
    "HYDROCHLORIDE",
    "DIHYDROCHLORIDE",
    "HCL",
    "2HCL",
    "HBR",
    "HYDROBROMIDE",
    "MALEATE",
    "SULFATE",
    "SULPHATE",
    "BISULFATE",
    "BISULPHATE",
    "HYDROGEN",
    "PHOSPHATE",
    "CITRATE",
    "TARTRATE",
    "MESYLATE",
    "BESYLATE",
    "BESILATE",
    "FUMARATE",
    "SUCCINATE",
    "ACETATE",
    "NITRATE",
    "TOSYLATE",
    "OXALATE",
    "TROMETHAMINE",
    "SODIUM",
    "DISODIUM",
    "MONOSODIUM",
    "POTASSIUM",
    "CALCIUM",
    "MAGNESIUM",
    "TRIHYDRATE",
    "DIHYDRATE",
    "MONOHYDRATE",
    "HEMIHYDRATE",
    "SESQUIHYDRATE",
    "HYDRATE",
    "ANHYDROUS",
    "DRIED",
    "GEL",
    "USP",
    "BP",
    "EP",
    "JP",
}

CATIONS = {"SODIUM", "POTASSIUM", "CALCIUM", "MAGNESIUM"}
NO_MERGE = {"ASPARTATE", "ALUMINUM"}

SYNONYMS: dict[str, str] = {
    "ACETAMINOPHEN": "PARACETAMOL",
    "ACETYLSALICYLIC ACID": "ASPIRIN",
    "GLYBURIDE": "GLIBENCLAMIDE",
    "FRUSEMIDE": "FUROSEMIDE",
    "ALBUTEROL": "SALBUTAMOL",
    "CEFALEXIN": "CEPHALEXIN",
    "CEFRADINE": "CEPHRADINE",
    "PENTOXYVERINE": "CARBETAPENTANE",
    "PSEUDOEPHEDRIN": "PSEUDOEPHEDRINE",
    "ALUMINUM HYDROXIDE DRIED GEL": "ALUMINUM HYDROXIDE",
}

# Common Taiwan clinic abbreviations, brand shorthand, and frequent receipt typos
BRAND_ALIASES: dict[str, list[str]] = {
    "ZYTEC": ["CETIRIZINE"],
    "ZYRTEC": ["CETIRIZINE"],
    "DEALLERGY": ["CETIRIZINE"],
    "PANADOL": ["PARACETAMOL"],
    "SCANO": ["PARACETAMOL"],
    "SCANOL": ["PARACETAMOL"],
    "TINTIN": ["PARACETAMOL"],
    "VOREN": ["DICLOFENAC"],
    "CATAFLAM": ["DICLOFENAC"],
    "ULCERIN": ["FAMOTIDINE"],
    "GASTER": ["FAMOTIDINE"],
    "OFLOCIN": ["OFLOXACIN"],
    "TARIVID": ["OFLOXACIN"],
    "CIPROCIN": ["CIPROFLOXACIN"],
    "SUFOLIN": ["PSEUDOEPHEDRINE"],
    "VENA": ["DIPHENHYDRAMINE"],
    "MYLANTA": ["ALUMINUM HYDROXIDE"],
    "COSTENE": ["CARBETAPENTANE"],
    "PRIMALAN": ["MEQUITAZINE"],
    "MEQUITAZ": ["MEQUITAZINE"],
    "MEDICON": ["DEXTROMETHORPHAN"],
    "PSEUDOEPHEDRIN": ["PSEUDOEPHEDRINE"],
    "SUDAFED": ["PSEUDOEPHEDRINE"],
    "ADALAT": ["NIFEDIPINE"],
    "NORVASC": ["AMLODIPINE"],
    "COZAAR": ["LOSARTAN"],
    "DIOVAN": ["VALSARTAN"],
    "PLAVIX": ["CLOPIDOGREL"],
    "GLUCOPHAGE": ["METFORMIN"],
    "LIPITOR": ["ATORVASTATIN"],
    "CRESTOR": ["ROSUVASTATIN"],
    "STILNOX": ["ZOLPIDEM"],
    "ATIVAN": ["LORAZEPAM"],
    "XANAX": ["ALPRAZOLAM"],
    "CELEBREX": ["CELECOXIB"],
    "MOBIC": ["MELOXICAM"],
    "BOKEY": ["ASPIRIN"],
    "AUGMENTIN": ["AMOXICILLIN", "CLAVULANIC ACID"],
    "AMOXIL": ["AMOXICILLIN"],
    "PRIMPERAN": ["METOCLOPRAMIDE"],
    "COUMADIN": ["WARFARIN"],
    "ELIQUIS": ["APIXABAN"],
    "XARELTO": ["RIVAROXABAN"],
    "LASIX": ["FUROSEMIDE"],
    "ALDACTONE": ["SPIRONOLACTONE"],
    "TONEC": ["OXOLAMINE"],
    "BREDON": ["OXOLAMINE"],
    "ZYLORIC": ["ALLOPURINOL"],
    "CORDARONE": ["AMIODARONE"],
    "NEXIUM": ["ESOMEPRAZOLE"],
    "LOSEC": ["OMEPRAZOLE"],
    "KLACID": ["CLARITHROMYCIN"],
    "ZITHROMAX": ["AZITHROMYCIN"],
    "CIPROXIN": ["CIPROFLOXACIN"],
    "CRAVIT": ["LEVOFLOXACIN"],
    "ULTRACET": ["TRAMADOL", "PARACETAMOL"],
}

STOP_TOKENS = {
    "TABLET",
    "TABLETS",
    "TAB",
    "TABS",
    "CAPSULE",
    "CAPSULES",
    "CAP",
    "CAPS",
    "INJECTION",
    "INJ",
    "SYRUP",
    "SOLUTION",
    "CREAM",
    "OINTMENT",
    "GEL",
    "DROPS",
    "FILM",
    "COATED",
    "GRANULES",
    "POWDER",
    "SUSPENSION",
    "ORAL",
    "INTERNAL",
    "FORTE",
    "EXTRA",
    "PLUS",
    "STRONG",
    "ENTERIC",
    "SUSTAINED",
    "EXTENDED",
    "RELEASE",
    "RETARD",
    "CHRONO",
    "DEPOT",
    "SLOW",
    "SOFT",
    "HARD",
    "ACID",
    "PRN",
    "MG",
    "MCG",
    "ML",
    "CC",
    "PO",
    "QD",
    "BID",
    "TID",
    "QID",
    "HS",
    "AC",
    "PC",
    "SC",
    "IV",
    "IM",
    "SUGAR",
    "PATCH",
    "SUPP",
    "SUPPOSITORY",
    "OROS",
}

ALLERGY_SYNONYMS: dict[str, str] = {
    "盤尼西林": "PENICILLIN",
    "青黴素": "PENICILLIN",
    "盤尼西林類": "PENICILLIN",
    "PENICILLIN": "PENICILLIN",
    "PENICILLINS": "PENICILLIN",
    "NSAID": "NSAID",
    "NSAIDS": "NSAID",
    "消炎止痛藥": "NSAID",
    "非類固醇消炎止痛藥": "NSAID",
    "非類固醇抗發炎藥": "NSAID",
    "阿斯匹靈": "ASPIRIN",
    "阿司匹林": "ASPIRIN",
    "ASPIRIN": "ASPIRIN",
    "ASA": "ASPIRIN",
    "磺胺": "SULFA",
    "磺胺類": "SULFA",
    "SULFA": "SULFA",
    "SULFONAMIDE": "SULFA",
    "SULFONAMIDES": "SULFA",
}

SR_MARKERS = ("SR", "XR", "CR", "ER", "OROS", "RETARD", "SLOW", "CHRONO", "DEPOT", "持續性", "緩釋", "長效")

UNIT_TO_FORMS: dict[str, tuple[str, ...]] = {
    "錠": ("錠",),
    "片": ("錠", "口溶片", "口溶錠"),
    "膠囊": ("膠囊",),
    "粒": ("錠", "膠囊"),
    "顆": ("錠", "膠囊"),
    "包": ("散", "顆粒", "粉"),
    "粉": ("散", "顆粒", "粉"),
}

_STRENGTH_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(MCG|UG|ΜG|MG|GM|G)(?![A-Z])", re.IGNORECASE)
_BARE_MG_RE = re.compile(r"(?<![A-Z\d])(5|10|12\.5|15|20|25|30|40|50|60|75|80|100|120|150|160|200|250|300|325|400|500|600|625|650|750|800|850|1000)(?![A-Z\d.])")


def norm(s: str | None) -> str:
    text = unicodedata.normalize("NFKC", s or "").upper()
    return re.sub(r"\s+", " ", text).strip()


_TRAILING_DOSE_RE = re.compile(
    r"\s+\d+(?:\.\d+)?\s*(?:MCG|UG|ΜG|MG|GM|G|ML|CC|IU|UNIT|UNITS|%)?(?:/\s*[A-Z0-9]+)?$",
    re.IGNORECASE,
)


def base_name(name: str) -> str:
    """Strip strength numbers and pharmaceutical salt/hydrate suffixes while preserving essential cations."""
    n = norm(name)
    n = re.sub(r"\(.*?\)", "", n)
    n = re.sub(r"\s+", " ", n).strip(" ;,)/+")
    # Repeatedly strip trailing strength specs like "25MG", "10MG/G", "500 MG"
    while True:
        stripped = _TRAILING_DOSE_RE.sub("", n).strip(" ;,)/+")
        if stripped == n:
            break
        n = stripped
    if not n:
        return ""
    if n in SYNONYMS:
        return SYNONYMS[n]

    tokens = n.split()
    while len(tokens) > 1 and tokens[-1] in SUFFIX:
        rest = tokens[:-1]
        if len(rest) == 1 and rest[0] in CATIONS:
            break
        tokens = rest
    b = " ".join(tokens)
    if b in SYNONYMS:
        return SYNONYMS[b]
    if b in NO_MERGE:
        return n
    return b


def normalize_ingredient(raw: str | None) -> str:
    return base_name(raw or "")


def split_ingredients(raw: str | None) -> list[str]:
    out: list[str] = []
    for part in norm(raw).split(";;"):
        cleaned = re.sub(r"\(.*?\)", "", part)
        cleaned = re.sub(r"\s+", " ", cleaned).strip(" ;,)")
        if not cleaned:
            continue
        b = normalize_ingredient(cleaned)
        if b:
            out.append(b)
    return list(dict.fromkeys(out))


def extract_tokens(raw_name: str) -> list[str]:
    cleaned = norm(raw_name)
    tokens = re.findall(r"[A-Z]{3,}", cleaned)
    return [t for t in tokens if t not in STOP_TOKENS]


def extract_strength_mg(raw_name: str | None) -> float | None:
    """Extract medication strength in mg; strictly converts mcg/ug to mg (÷1000)."""
    text = norm(raw_name)
    if not text:
        return None
    m = _STRENGTH_RE.search(text)
    if m:
        val = float(m.group(1))
        unit = m.group(2).upper()
        if unit in ("MCG", "UG", "ΜG"):
            return round(val / 1000.0, 6)
        if unit in ("G", "GM"):
            return round(val * 1000.0, 3)
        return val
    m2 = _BARE_MG_RE.search(text)
    if m2:
        # Avoid mistaking leading item index or pure year numbers when surrounded by spaces only
        val = float(m2.group(1))
        if val in (5, 10, 12.5, 15, 20, 25, 30, 40, 50, 60, 75, 80, 100, 120, 150, 160, 200, 250, 300, 325, 400, 500, 600, 625, 650, 750, 800, 850, 1000):
            return val
    return None


def is_sr_formulation(text: str | None) -> bool:
    t = norm(text)
    return any(re.search(rf"(?<![A-Z]){re.escape(mk)}(?![A-Z])", t) if mk.isascii() else (mk in t) for mk in SR_MARKERS)


def infer_oral_constraints(
    dose_per_time: float,
    times_per_day: int,
    total: float,
    days: int,
    explicit_unit: str | None = None,
) -> tuple[tuple[str, ...], bool]:
    """Infer valid dosage forms and whether SR/XR long-acting products should be excluded."""
    if explicit_unit and explicit_unit in UNIT_TO_FORMS:
        allowed_forms = UNIT_TO_FORMS[explicit_unit]
    else:
        is_fractional = abs(dose_per_time - round(dose_per_time)) > 1e-3
        is_countable = days > 0 and times_per_day > 0 and abs(total - (dose_per_time * times_per_day * days)) < 0.6
        if is_fractional:
            # Capsules cannot be split in half -> strictly tablets
            allowed_forms = ("錠", "口溶片")
        elif is_countable:
            allowed_forms = ("錠", "膠囊", "散", "顆粒")
        else:
            allowed_forms = ()
    exclude_sr = times_per_day >= 3
    return allowed_forms, exclude_sr


def normalize_allergy_tag(raw: str) -> str:
    text = norm(raw)
    if not text:
        return ""
    if text in ALLERGY_SYNONYMS:
        return ALLERGY_SYNONYMS[text]
    for key, canonical in ALLERGY_SYNONYMS.items():
        if key in text:
            return canonical
    return normalize_ingredient(text) or text


def format_number(value: float | int | None) -> str:
    if value is None:
        return "0"
    v = float(value)
    if abs(v - round(v)) < 1e-6:
        return str(int(round(v)))
    return f"{v:.2f}".rstrip("0").rstrip(".")


def unique_preserve(items: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            out.append(item)
    return out
