from __future__ import annotations

import re
import unicodedata

# Common Taiwan pharmaceutical manufacturer prefixes (space-separated or glued without quotes)
_TW_MFG_PREFIX_RE = re.compile(
    r"^(?:"
    r"台灣田邊|台灣武田|台灣大塚|台灣東洋|台灣諾華|台灣輝瑞|台灣禮來|"
    r"永信|生達|十全|優良|健喬|優生|信東|中化|杏輝|強生|南光|濟生|聯亞|"
    r"東洋|景德|培力|瑞安|大豐|瑞士|中美|衛達|皇佳|國嘉|華興|五洲|榮民|"
    r"意欣|台灣|臺灣|成大|井田|世紀|元宙|聯邦|政德|明大|得生|健亞|晟德|"
    r"安星|美時|溫士頓|壽元|應元|正和|寶齡|順生|新喜|福元|人人|居禮|"
    r"羅得|瑪科隆|科進|宏昌|大塚|聯華|汎生|派頓|德山"
    r")\s*"
)

_QUOTED_PREFIX_RE = re.compile(r'^\s*["\'“”‘’「『(][^"\'“”‘’」』)]{1,16}["\'“”‘’」』)]\s*')
_PAREN_NOTE_RE = re.compile(r"\([^)]*\)")
_DOSE_RE = re.compile(
    r"\s*\d+(?:\.\d+)?\s*(?:毫克|公絲|微克|公克|毫升|公撮|mg|mcg|ug|ml|g|iu|%)"
    r"(?:\s*/\s*(?:\d+(?:\.\d+)?\s*)?(?:毫升|公撮|ml|錠|顆|粒|克|g))?",
    re.IGNORECASE,
)

# Priority-ordered keyword rules -> concise Traditional Chinese purpose (<= 10 chars)
_INDICATION_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"心肌梗塞|血栓|缺血性發作|抗血小板|預防中風"), "預防血栓・護心"),
    (re.compile(r"心房顫動|抗凝血|靜脈栓塞|肺栓塞"), "抗凝血・防中風"),
    (re.compile(r"高血壓|心絞痛|狹心症|降血壓"), "降血壓・護心"),
    (re.compile(r"糖尿病|降血糖"), "降血糖"),
    (re.compile(r"高血脂|高膽固醇|膽固醇|三酸甘油酯"), "降血脂"),
    (re.compile(r"葡萄球菌|鏈球菌|肺炎雙球菌|腦膜炎球菌|細菌.*感染|抗生素|抗菌"), "抗生素・抗感染"),
    (re.compile(r"過敏性鼻炎|蕁麻疹|枯草熱|血管神經性水腫|結膜炎.*過敏|搔癢|過敏"), "抗過敏・止癢"),
    (re.compile(r"胃潰瘍|十二指腸潰瘍|胃酸|逆流性食道炎|制酸|胃炎|消化性潰瘍"), "胃藥・護胃"),
    (re.compile(r"消炎.*鎮痛|緩解發炎|發炎.*疼痛|風濕.*關節炎|關節炎|肌腱炎|滑囊炎"), "消炎止痛"),
    (re.compile(r"解熱.*鎮痛|退燒|頭痛|牙痛|經痛|鎮痛"), "止痛退燒"),
    (re.compile(r"鎮咳|止咳|化痰|祛痰|支氣管|黏膜分泌"), "止咳化痰"),
    (re.compile(r"失眠|入睡困難|安眠"), "助眠用藥"),
    (re.compile(r"痛風|高尿酸"), "降尿酸・痛風"),
    (re.compile(r"青光眼|眼壓"), "降眼壓"),
    (re.compile(r"暈眩|眩暈|止吐|噁心"), "止吐・防暈"),
    (re.compile(r"腹瀉|止瀉"), "止瀉藥"),
    (re.compile(r"便祕|便秘|軟便|通便"), "軟便・助排便"),
]

# Fallback dictionary keyed by normalized active ingredient base name
_INGREDIENT_PURPOSE_MAP: dict[str, str] = {
    "ASPIRIN": "預防血栓・護心",
    "ACETYLSALICYLIC ACID": "預防血栓・護心",
    "CLOPIDOGREL": "預防血栓・護心",
    "WARFARIN": "抗凝血・防中風",
    "APIXABAN": "抗凝血・防中風",
    "RIVAROXABAN": "抗凝血・防中風",
    "EDOXABAN": "抗凝血・防中風",
    "DABIGATRAN": "抗凝血・防中風",
    "AMLODIPINE": "降血壓",
    "VALSARTAN": "降血壓",
    "LOSARTAN": "降血壓",
    "IRBESARTAN": "降血壓",
    "TELMISARTAN": "降血壓",
    "NIFEDIPINE": "降血壓",
    "BISOPROLOL": "降血壓・護心",
    "ATENOLOL": "降血壓・護心",
    "METFORMIN": "降血糖",
    "GLIMEPIRIDE": "降血糖",
    "GLIPIZIDE": "降血糖",
    "SITAGLIPTIN": "降血糖",
    "EMPAGLIFLOZIN": "降血糖",
    "ATORVASTATIN": "降血脂",
    "ROSUVASTATIN": "降血脂",
    "SIMVASTATIN": "降血脂",
    "DICLOFENAC": "消炎止痛",
    "IBUPROFEN": "消炎止痛",
    "NAPROXEN": "消炎止痛",
    "CELECOXIB": "消炎止痛",
    "MELOXICAM": "消炎止痛",
    "MEFENAMIC ACID": "消炎止痛",
    "PARACETAMOL": "止痛退燒",
    "ACETAMINOPHEN": "止痛退燒",
    "AMOXICILLIN": "抗生素・抗感染",
    "CEPHALEXIN": "抗生素・抗感染",
    "CIPROFLOXACIN": "抗生素・抗感染",
    "LEVOFLOXACIN": "抗生素・抗感染",
    "AZITHROMYCIN": "抗生素・抗感染",
    "MEQUITAZINE": "抗過敏・止癢",
    "CHLORPHENIRAMINE": "抗過敏・止癢",
    "CETIRIZINE": "抗過敏・止癢",
    "LORATADINE": "抗過敏・止癢",
    "FEXOFENADINE": "抗過敏・止癢",
    "FAMOTIDINE": "胃藥・護胃",
    "OMEPRAZOLE": "胃藥・護胃",
    "ESOMEPRAZOLE": "胃藥・護胃",
    "PANTOPRAZOLE": "胃藥・護胃",
    "ALUMINUM HYDROXIDE": "胃藥・護胃",
    "MAGNESIUM OXIDE": "胃藥・軟便",
    "ZOLPIDEM": "助眠用藥",
    "BROTIZOLAM": "助眠用藥",
    "ALPRAZOLAM": "抗焦慮・鎮靜",
    "LORAZEPAM": "抗焦慮・鎮靜",
    "ALLOPURINOL": "降尿酸・痛風",
    "FEBUXOSTAT": "降尿酸・痛風",
    "COLCHICINE": "痛風止痛",
}

_IND_LEADING_JUNK_RE = re.compile(r"^[「『\"'（(]*(?:說明[:：]?|用於緩解|暫時緩解|用於|適用[:：]?|適應症[:：]?|治療|緩解)\s*")
_IND_SPLIT_RE = re.compile(r"[。；;、，,\n]+")


def clean_chinese_drug_name(raw_name_zh: str | None) -> str:
    """Clean TFDA Chinese drug name into a short, readable label for elders and families."""
    if not raw_name_zh:
        return ""
    original = str(raw_name_zh).strip()
    if not original:
        return ""

    s = unicodedata.normalize("NFKC", original)
    # Remove leading quoted brand prefixes repeatedly (e.g. "永信"、'生達'、“健喬”)
    while True:
        nxt = _QUOTED_PREFIX_RE.sub("", s).strip()
        if nxt == s:
            break
        s = nxt
    # Remove unquoted Taiwan manufacturer prefixes (only if it leaves >= 2 CJK chars)
    candidate = _TW_MFG_PREFIX_RE.sub("", s).strip()
    if candidate and len(re.findall(r"[\u4e00-\u9fff]", candidate)) >= 2:
        s = candidate
    # Strip parenthetical chemical names and dosage specs
    s = _PAREN_NOTE_RE.sub("", s)
    s = _DOSE_RE.sub("", s)
    # Clean stray quotes, punctuation, and whitespace
    s = re.sub(r'["\'“”‘’「」『』()\[\]<>]+', "", s)
    s = re.sub(r"[\s·・]+", "", s).strip()
    # Collapse awkward trailing standalone numbers or dots
    s = re.sub(r"[\d.]+$", "", s).strip()
    return s if s else original


_NAME_QUALIFIER_RE = re.compile(
    r"鉀|鈉|錠|膠囊|糖衣|膜衣|腸溶|持續|緩釋|長效|微粒|軟膠|硬膠|咀嚼|口溶|口含|發泡|散|顆粒"
)


def shared_chinese_drug_name(raw_names: list[str]) -> str:
    """Chinese name that is true for every candidate license, or "" when they are different brands.

    Example: 非炎鉀糖衣錠 + 非炎腸溶錠 -> 非炎. The part cut off must be a salt or dosage form,
    so two brands that only share their first characters are never merged.
    """
    names = [clean_chinese_drug_name(n) for n in raw_names]
    if not names or not all(names):
        return ""
    shortest = min(names, key=len)
    for size in range(len(shortest), 1, -1):
        stem = shortest[:size]
        if all(n.startswith(stem) and (n == stem or _NAME_QUALIFIER_RE.match(n[size:])) for n in names):
            return stem
    return ""


def summarize_purpose_zh(indication: str | None = "", ingredients: list[str] | None = None) -> str:
    """Summarize TFDA indication text (or active ingredients fallback) into <=10-char plain zh-TW."""
    ind = unicodedata.normalize("NFKC", str(indication or "")).strip()
    if ind:
        for pat, label in _INDICATION_RULES:
            if pat.search(ind):
                return label

    if ingredients:
        for raw_ing in ingredients:
            key = str(raw_ing or "").strip().upper()
            if key in _INGREDIENT_PURPOSE_MAP:
                return _INGREDIENT_PURPOSE_MAP[key]

    if ind:
        cleaned = _IND_LEADING_JUNK_RE.sub("", ind)
        cleaned = re.sub(r"[「」『』\"'()]", "", cleaned).strip()
        parts = [p.strip() for p in _IND_SPLIT_RE.split(cleaned) if p.strip()]
        if parts:
            first = parts[0]
            if len(first) <= 12:
                return first
            return first[:10]
    return ""


def resolve_display_name(raw_name: str | None, name_zh: str | None = "", nickname: str | None = "") -> str:
    """Resolve user-facing drug display name: custom nickname > cleaned Chinese name > original name."""
    for candidate in (nickname, name_zh, raw_name):
        txt = str(candidate or "").strip()
        if txt:
            return txt
    return "未命名藥品"
