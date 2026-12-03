"""Multilingual (English, Hindi, Punjabi) NLP extractor -> structured entrepreneur profile."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from ml.prompt_guard import sanitize_untrusted_text

# Transliterate Devanagari (०-९) and Gurmukhi (੦-੯) digits to ASCII digits
_DIGIT_TRANSLATION = str.maketrans("०१२३४५६७८९੦੧੨੩੪੫੬੭੮੯", "01234567890123456789")

NUMBER_WORDS: dict[str, float] = {
    # English
    "half": 0.5,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "fifteen": 15,
    "twenty": 20,
    "twenty five": 25,
    "twenty-five": 25,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
    "hundred": 100,
    # Hindi (Devanagari + Romanized)
    "एक": 1,
    "दो": 2,
    "तीन": 3,
    "चार": 4,
    "पांच": 5,
    "पाँच": 5,
    "छह": 6,
    "सात": 7,
    "आठ": 8,
    "नौ": 9,
    "दस": 10,
    "पंद्रह": 15,
    "बीस": 20,
    "पच्चीस": 25,
    "पचास": 50,
    "ek": 1,
    "do": 2,
    "teen": 3,
    "chaar": 4,
    "paanch": 5,
    "panch": 5,
    "das": 10,
    # Punjabi (Gurmukhi + Romanized)
    "ਇੱਕ": 1,
    "ਇਕ": 1,
    "ਦੋ": 2,
    "ਤਿੰਨ": 3,
    "ਚਾਰ": 4,
    "ਪੰਜ": 5,
    "ਛੇ": 6,
    "ਸੱਤ": 7,
    "ਅੱਠ": 8,
    "ਨੌਂ": 9,
    "ਦਸ": 10,
    "ਪੰਦਰਾਂ": 15,
    "ਵੀਹ": 20,
    "ਪੱਚੀ": 25,
    "ਪੰਜਾਹ": 50,
    "ikk": 1,
    "tinn": 3,
    "panj": 5,
}

UNIT_MULTIPLIERS: dict[str, float] = {
    "crore": 10_000_000,
    "crores": 10_000_000,
    "cr": 10_000_000,
    "करोड़": 10_000_000,
    "करोड": 10_000_000,
    "ਕਰੋੜ": 10_000_000,
    "lakh": 100_000,
    "lakhs": 100_000,
    "lac": 100_000,
    "lacs": 100_000,
    "लाख": 100_000,
    "ਲੱਖ": 100_000,
    "thousand": 1_000,
    "k": 1_000,
    "हजार": 1_000,
    "हज़ार": 1_000,
    "hazar": 1_000,
    "hazaar": 1_000,
    "ਹਜ਼ਾਰ": 1_000,
    "ਹਜਾਰ": 1_000,
}

STATES_MAP: dict[str, tuple[str, list[str]]] = {
    "Punjab": ("Punjab", ["punjab", "पंजाब", "ਪੰਜਾਬ"]),
    "Haryana": ("Haryana", ["haryana", "हरियाणा", "ਹਰਿਆਣਾ"]),
    "Uttar Pradesh": ("Uttar Pradesh", ["uttar pradesh", "up", "उत्तर प्रदेश", "ਉੱਤਰ ਪ੍ਰਦੇਸ਼"]),
    "Rajasthan": ("Rajasthan", ["rajasthan", "राजस्थान", "ਰਾਜਸਥਾਨ"]),
    "Bihar": ("Bihar", ["bihar", "बिहार", "ਬਿਹਾਰ"]),
    "Maharashtra": ("Maharashtra", ["maharashtra", "महाराष्ट्र", "ਮਹਾਰਾਸ਼ਟਰ"]),
    "Gujarat": ("Gujarat", ["gujarat", "गुजरात", "ਗੁਜਰਾਤ"]),
    "Delhi": ("Delhi", ["delhi", "नई दिल्ली", "दिल्ली", "ਦਿੱਲੀ"]),
    "Himachal Pradesh": ("Himachal Pradesh", ["himachal", "हिमाचल", "ਹਿਮਾਚਲ"]),
    "Tamil Nadu": ("Tamil Nadu", ["tamil nadu", "तमिलनाडु"]),
    "Karnataka": ("Karnataka", ["karnataka", "कर्नाटक"]),
}

DISTRICTS_MAP: dict[str, tuple[str, str | None, list[str]]] = {
    "Ludhiana": ("Ludhiana", "Punjab", ["ludhiana", "लुधियाना", "ਲੁਧਿਆਣਾ"]),
    "Amritsar": ("Amritsar", "Punjab", ["amritsar", "अमृतसर", "ਅੰਮ੍ਰਿਤਸਰ"]),
    "Jalandhar": ("Jalandhar", "Punjab", ["jalandhar", "जालंधर", "ਜਲੰਧਰ"]),
    "Patiala": ("Patiala", "Punjab", ["patiala", "पटियाला", "ਪਟਿਆਲਾ"]),
    "Bathinda": ("Bathinda", "Punjab", ["bathinda", "बठिंडा", "ਬਠਿੰਡਾ"]),
    "Moga": ("Moga", "Punjab", ["moga", "मोगा", "ਮੋਗਾ"]),
    "Mohali": ("Mohali", "Punjab", ["mohali", "sas nagar", "मोहाली", "ਮੋਹਾਲੀ"]),
    "Sangrur": ("Sangrur", "Punjab", ["sangrur", "संगरूर", "ਸੰਗਰੂਰ"]),
    "Hoshiarpur": ("Hoshiarpur", "Punjab", ["hoshiarpur", "होशियारपुर", "ਹੁਸ਼ਿਆਰਪੁਰ"]),
    "Ferozepur": ("Ferozepur", "Punjab", ["ferozepur", "फिरोजपुर", "ਫਿਰੋਜ਼ਪੁਰ"]),
    "Karnal": ("Karnal", "Haryana", ["karnal", "करनाल"]),
    "Lucknow": ("Lucknow", "Uttar Pradesh", ["lucknow", "लखनऊ"]),
    "Jaipur": ("Jaipur", "Rajasthan", ["jaipur", "जयपुर"]),
    "Patna": ("Patna", "Bihar", ["patna", "पटना"]),
    "Pune": ("Pune", "Maharashtra", ["pune", "पुणे"]),
}

SECTOR_KEYWORDS: dict[str, list[str]] = {
    "food_processing": [
        "food", "bakery", "pickle", "papad", "spice", "dairy", "milk", "achar", "jam",
        "खाद्य", "बेकरी", "अचार", "डेयरी", "दूध", "ਭੋਜਨ", "ਬੇਕਰੀ", "ਡੇਅਰੀ", "ਦੁੱਧ",
    ],
    "textiles_apparel": [
        "textile", "tailor", "tailoring", "garment", "boutique", "stitching", "embroidery", "phulkari",
        "सिलाई", "कपड़ा", "बुटिक", "ਕੱਪੜਾ", "ਸਿਲਾਈ", "ਫੁਲਕਾਰੀ", "ਬੁਟੀਕ",
    ],
    "handicrafts_artisan": [
        "handicraft", "artisan", "carpenter", "pottery", "blacksmith", "weaver", "craft", "vishwakarma",
        "कारीगर", "हस्तशिल्प", "बढ़ई", "कुम्हार", "ਕਾਰੀਗਰ", "ਦਸਤਕਾਰੀ", "ਤਰਖਾਣ",
    ],
    "manufacturing": [
        "manufactur", "factory", "unit", "workshop", "machine", "fabrication", "packaging",
        "उत्पादन", "कारखाना", "इकाई", "ਫੈਕਟਰੀ", "ਯੂਨਿਟ", "ਉਤਪਾਦਨ",
    ],
    "retail_trade": [
        "shop", "kirana", "grocery", "retail", "store", "vendor", "cart", "stall",
        "दुकान", "किराना", "रेहड़ी", "ਦੁਕਾਨ", "ਕਰਿਆਨਾ", "ਰੇਹੜੀ",
    ],
    "agri_allied": [
        "agri", "farming", "poultry", "goat", "fishery", "beekeeping", "mushroom", "nursery",
        "कृषि", "मुर्गी", "मछली", "खेती", "ਖੇਤੀਬਾੜੀ", "ਮੁਰਗੀ", "ਮੱਛੀ",
    ],
    "services": [
        "salon", "parlour", "parlor", "repair", "mechanic", "laundry", "catering", "coaching", "transport",
        "सैलून", "ब्यूटी पार्लर", "मरम्मत", "सर्विस", "ਬਿਊਟੀ ਪਾਰਲਰ", "ਮੁਰੰਮਤ", "ਸੇਵਾ",
    ],
    "it_digital": [
        "software", "digital", "csc", "cyber", "it ", "computer", "ecommerce", "e-commerce",
        "कंप्यूटर", "डिजिटल", "सॉफ्टवेयर", "ਕੰਪਿਊਟਰ", "ਡਿਜੀਟਲ",
    ],
}

DOC_KEYWORDS: dict[str, list[str]] = {
    "aadhaar": ["aadhaar", "aadhar", "आधार", "ਆਧਾਰ"],
    "pan": ["pan card", "pan", "पैन", "ਪੈਨ"],
    "bank_passbook": ["bank account", "bank passbook", "passbook", "बैंक खाता", "पासबुक", "ਬੈਂਕ ਖਾਤਾ"],
    "udyam_certificate": ["udyam", "msme certificate", "उद्यम", "ਉਦਯਮ"],
    "caste_certificate": ["caste certificate", "sc certificate", "st certificate", "जाति प्रमाण", "ਜਾਤੀ ਸਰਟੀਫਿਕੇਟ"],
    "disability_certificate": ["disability certificate", "udid", "दिव्यांग प्रमाण", "ਅਪੰਗਤਾ ਸਰਟੀਫਿਕੇਟ"],
    "project_report": ["project report", "dpr", "प्रोजेक्ट रिपोर्ट", "ਪ੍ਰੋਜੈਕਟ ਰਿਪੋਰਟ"],
}

FOLLOWUP_PROMPTS: dict[str, dict[str, str]] = {
    "en": {
        "gender": "What is the applicant's gender?",
        "age": "What is the applicant's age (in years)?",
        "social_category": "Which social category applies (General, SC, ST, OBC, EWS)?",
        "state": "Which state is the business located in?",
        "area_type": "Is the business located in a rural, semi-urban, or urban area?",
        "business_sector": "Which business sector best describes the enterprise?",
        "business_stage": "What stage is the business at (idea, early stage, growing)?",
        "funding_need": "Approximately how much funding or loan support do you need (in INR)?",
        "documents_held": "Which documents do you currently have (e.g., Aadhaar, PAN, Bank Passbook)?",
    },
    "hi": {
        "gender": "आवेदक का लिंग क्या है?",
        "age": "आवेदक की आयु (वर्षों में) कितनी है?",
        "social_category": "आप किस सामाजिक श्रेणी में आते हैं (General, SC, ST, OBC, EWS)?",
        "state": "आपका व्यवसाय किस राज्य में स्थित है?",
        "area_type": "व्यवसाय ग्रामीण, अर्ध-शहरी या शहरी क्षेत्र में है?",
        "business_sector": "आपका व्यवसाय किस क्षेत्र से संबंधित है?",
        "business_stage": "व्यवसाय किस चरण में है (नया विचार, शुरुआती, बढ़ता हुआ)?",
        "funding_need": "आपको लगभग कितनी वित्तीय सहायता या लोन (रुपये में) चाहिए?",
        "documents_held": "आपके पास वर्तमान में कौन-कौन से दस्तावेज़ हैं (जैसे आधार, पैन, बैंक पासबुक)?",
    },
    "pa": {
        "gender": "ਬਿਨੈਕਾਰ ਦਾ ਲਿੰਗ ਕੀ ਹੈ?",
        "age": "ਬਿਨੈਕਾਰ ਦੀ ਉਮਰ (ਸਾਲਾਂ ਵਿੱਚ) ਕਿੰਨੀ ਹੈ?",
        "social_category": "ਤੁਸੀਂ ਕਿਸ ਸਮਾਜਿਕ ਸ਼੍ਰੇਣੀ ਵਿੱਚ ਆਉਂਦੇ ਹੋ (General, SC, ST, OBC, EWS)?",
        "state": "ਤੁਹਾਡਾ ਕਾਰੋਬਾਰ ਕਿਸ ਰਾਜ ਵਿੱਚ ਹੈ?",
        "area_type": "ਕਾਰੋਬਾਰ ਪੇਂਡੂ, ਅਰਧ-ਸ਼ਹਿਰੀ ਜਾਂ ਸ਼ਹਿਰੀ ਇਲਾਕੇ ਵਿੱਚ ਹੈ?",
        "business_sector": "ਤੁਹਾਡਾ ਕਾਰੋਬਾਰ ਕਿਸ ਖੇਤਰ ਨਾਲ ਸਬੰਧਤ ਹੈ?",
        "business_stage": "ਕਾਰੋਬਾਰ ਕਿਸ ਪੜਾਅ ਵਿੱਚ ਹੈ (ਨਵਾਂ ਵਿਚਾਰ, ਸ਼ੁਰੂਆਤੀ, ਵਧ ਰਿਹਾ)?",
        "funding_need": "ਤੁਹਾਨੂੰ ਲਗਭਗ ਕਿੰਨੇ ਪੈਸੇ ਜਾਂ ਕਰਜ਼ੇ ਦੀ ਲੋੜ ਹੈ (ਰੁਪਏ ਵਿੱਚ)?",
        "documents_held": "ਤੁਹਾਡੇ ਕੋਲ ਇਸ ਵੇਲੇ ਕਿਹੜੇ ਦਸਤਾਵੇਜ਼ ਹਨ (ਜਿਵੇਂ ਆਧਾਰ, ਪੈਨ, ਬੈਂਕ ਪਾਸਬੁੱਕ)?",
    },
}

MANDATORY_PROFILE_FIELDS: tuple[str, ...] = (
    "gender",
    "age",
    "social_category",
    "state",
    "business_sector",
    "business_stage",
    "funding_need",
)


@dataclass(slots=True)
class ExtractedField:
    """Single extracted structured profile attribute with confidence score."""

    field: str
    value: Any
    confidence: float
    evidence: str


@dataclass(slots=True)
class FollowUpQuestion:
    """Follow-up prompt for a missing mandatory profile field."""

    field: str
    question: str
    options: list[str] = field(default_factory=list)


@dataclass(slots=True)
class ExtractionResult:
    """Complete structured extraction result requiring user confirmation."""

    detected_language: str
    extracted_profile: dict[str, Any]
    field_confidences: dict[str, ExtractedField]
    follow_up_questions: list[FollowUpQuestion]
    missing_mandatory_fields: list[str]
    needs_confirmation: bool
    prompt_injection_detected: bool


def detect_language(text: str) -> str:
    """Detect English ('en'), Hindi ('hi'), or Punjabi ('pa') from script ranges."""
    if re.search(r"[\u0A00-\u0A7F]", text):
        return "pa"
    if re.search(r"[\u0900-\u097F]", text):
        return "hi"
    return "en"


def _normalize_digits(text: str) -> str:
    return text.translate(_DIGIT_TRANSLATION)


def _extract_indian_amounts(text: str) -> list[tuple[float, str, bool]]:
    """Extract monetary amounts in INR, returning (amount_inr, snippet, is_turnover_context)."""
    normalized = _normalize_digits(text)
    unit_alts = "|".join(sorted(UNIT_MULTIPLIERS.keys(), key=len, reverse=True))
    word_alts = "|".join(sorted(NUMBER_WORDS.keys(), key=len, reverse=True))

    pattern = re.compile(
        rf"(?P<num>(?:\d+(?:,\d+)*(?:\.\d+)?)|(?:{word_alts}))\s*(?P<unit>{unit_alts})",
        re.IGNORECASE | re.UNICODE,
    )
    results: list[tuple[float, str, bool]] = []
    for m in pattern.finditer(normalized):
        raw_num = m.group("num").strip().lower().replace(",", "")
        unit_key = m.group("unit").strip().lower()
        base = NUMBER_WORDS.get(raw_num)
        if base is None:
            try:
                base = float(raw_num)
            except ValueError:
                continue
        multiplier = UNIT_MULTIPLIERS.get(unit_key, 1.0)
        amount = base * multiplier
        # Restrict context to the same sentence/clause around the match
        left = normalized[max(0, m.start() - 35) : m.start()]
        right = normalized[m.end() : min(len(normalized), m.end() + 25)]
        for sep in (".", "।", ";", "\n"):
            if sep in left:
                left = left.rsplit(sep, 1)[-1]
            if sep in right:
                right = right.split(sep, 1)[0]
        ctx = f"{left} {right}".lower()
        has_turnover_kw = any(
            kw in ctx
            for kw in (
                "turnover", "revenue", "sales", "income", "earning", "kamai",
                "टर्नओवर", "बिक्री", "आय", "कमाई", "ਟਰਨਓਵਰ", "ਆਮਦਨ", "ਕਮਾਈ",
            )
        )
        has_loan_kw = any(
            kw in ctx
            for kw in (
                "loan", "need", "funding", "subsidy", "grant", "capital",
                "लोन", "ऋण", "सहायता", "ਕਰਜ਼ਾ", "ਲੋੜ", "ਮਦਦ",
            )
        )
        is_turnover = has_turnover_kw and not has_loan_kw
        results.append((amount, m.group(0), is_turnover))

    # Plain Rs / INR / ₹ numbers without lakh/crore unit
    if not results:
        plain_pat = re.compile(r"(?:rs\.?|inr|₹)\s*(\d+(?:,\d+)*(?:\.\d+)?)", re.IGNORECASE)
        for m in plain_pat.finditer(normalized):
            val = float(m.group(1).replace(",", ""))
            if val >= 1000:
                results.append((val, m.group(0), False))

    return results


def _contains_any(text_lower: str, keywords: list[str]) -> str | None:
    for kw in keywords:
        if len(kw) <= 3 and kw.isascii():
            if re.search(rf"\b{re.escape(kw)}\b", text_lower):
                return kw
        elif kw in text_lower:
            return kw
    return None


def extract_profile_from_text(
    raw_text: str,
    *,
    preferred_language: str | None = None,
) -> ExtractionResult:
    """Extract structured entrepreneur profile fields + confidences + follow-ups."""
    guard = sanitize_untrusted_text(raw_text)
    text = _normalize_digits(guard.sanitized_text)
    text_lower = text.lower()
    lang = preferred_language or detect_language(text)

    profile: dict[str, Any] = {}
    confidences: dict[str, ExtractedField] = {}

    def _set(field_name: str, value: Any, conf: float, evidence: str) -> None:
        profile[field_name] = value
        confidences[field_name] = ExtractedField(
            field=field_name,
            value=value,
            confidence=round(conf, 2),
            evidence=evidence,
        )

    # 1. Gender
    female_kw = _contains_any(
        text_lower,
        [
            "woman", "women", "female", "mahila", "lady", "girl", "widow",
            "महिला", "औरत", "लड़की", "चाहती", "करती",
            "ਔਰਤ", "ਮਹਿਲਾ", "ਕੁੜੀ", "ਚਾਹੁੰਦੀ",
        ],
    )
    male_kw = _contains_any(
        text_lower,
        ["man", "male", "gentleman", "boy", "पुरुष", "आदमी", "चाहता", "ਆਦਮੀ", "ਮਰਦ", "ਚਾਹੁੰਦਾ"],
    )
    nb_kw = _contains_any(text_lower, ["transgender", "non-binary", "non binary", "third gender"])
    if nb_kw:
        _set("gender", "non_binary", 0.90, nb_kw)
    elif female_kw:
        _set("gender", "female", 0.90, female_kw)
    elif male_kw:
        _set("gender", "male", 0.85, male_kw)

    # 2. Age
    age_match = re.search(
        r"(?:age\s*(?:is|:)?\s*(\d{2})|(\d{2})\s*(?:years?\s*old|yrs|साल|वर्ष|ਸਾਲ))",
        text_lower,
    )
    if age_match:
        age_val = int(age_match.group(1) or age_match.group(2))
        if 14 <= age_val <= 99:
            _set("age", age_val, 0.92, age_match.group(0))

    # 3. Social Category
    cat_patterns: list[tuple[str, list[str]]] = [
        ("SC", ["scheduled caste", "sc", "dalit", "अनुसूचित जाति", "ਅਨੁਸੂਚਿਤ ਜਾਤੀ"]),
        ("ST", ["scheduled tribe", "st", "tribal", "adivasi", "अनुसूचित जनजाति", "ਅਨੁਸੂਚਿਤ ਕਬੀਲੇ"]),
        ("OBC", ["obc", "other backward", "backward class", "अन्य पिछड़ा", "ਪਛੜੀ ਸ਼੍ਰੇਣੀ"]),
        ("EWS", ["ews", "economically weaker"]),
        ("General", ["general category", "unreserved", "सामान्य वर्ग"]),
    ]
    for cat_code, kws in cat_patterns:
        hit = _contains_any(text_lower, kws)
        if hit:
            _set("social_category", cat_code, 0.90, hit)
            break

    # 4. Minority & Disability
    min_hit = _contains_any(
        text_lower,
        ["minority", "sikh", "muslim", "christian", "jain", "buddhist", "अल्पसंख्यक", "ਘੱਟ ਗਿਣਤੀ"],
    )
    if min_hit:
        _set("is_minority", True, 0.82, min_hit)

    dis_hit = _contains_any(
        text_lower,
        ["disabled", "disability", "divyang", "handicapped", "pwd", "दिव्यांग", "विकलांग", "ਅਪੰਗ", "ਦਿਵਿਆਂਗ"],
    )
    if dis_hit:
        _set("disability_status", True, 0.90, dis_hit)

    # 5. District & State
    for dist_name, (canon_dist, inferred_state, kws) in DISTRICTS_MAP.items():
        hit = _contains_any(text_lower, kws)
        if hit:
            _set("district", canon_dist, 0.92, hit)
            if inferred_state and "state" not in profile:
                _set("state", inferred_state, 0.85, f"inferred from {dist_name}")
            break

    for _st_name, (canon_state, kws) in STATES_MAP.items():
        hit = _contains_any(text_lower, kws)
        if hit:
            _set("state", canon_state, 0.95, hit)
            break

    # 6. Area Type
    rural_hit = _contains_any(text_lower, ["rural", "village", "pind", "gramin", "ग्रामीण", "गाँव", "गांव", "ਪਿੰਡ", "ਪੇਂਡੂ"])
    urban_hit = _contains_any(text_lower, ["urban", "city", "town", "शहर", "शहरी", "ਸ਼ਹਿਰ", "ਸ਼ਹਿਰੀ"])
    semi_hit = _contains_any(text_lower, ["semi-urban", "semi urban", "kasba", "कस्बा"])
    if semi_hit:
        _set("area_type", "semi_urban", 0.88, semi_hit)
    elif rural_hit:
        _set("area_type", "rural", 0.90, rural_hit)
    elif urban_hit:
        _set("area_type", "urban", 0.88, urban_hit)

    # 7. Business Sector
    for sector_code, kws in SECTOR_KEYWORDS.items():
        hit = _contains_any(text_lower, kws)
        if hit:
            _set("business_sector", sector_code, 0.86, hit)
            break

    # 8. Business Stage
    idea_hit = _contains_any(
        text_lower,
        ["start a", "new business", "want to start", "idea", "planning to open", "शुरू करना", "नया काम", "ਸ਼ੁਰੂ ਕਰਨਾ", "ਨਵਾਂ ਕੰਮ"],
    )
    growing_hit = _contains_any(
        text_lower,
        ["expand", "grow", "scaling", "upgrade", "बढ़ाना", "विस्तार", "ਵਧਾਉਣਾ"],
    )
    existing_hit = _contains_any(
        text_lower,
        ["existing", "running", "already have", "चल रहा", "मौजूदा", "ਚੱਲ ਰਿਹਾ"],
    )
    if idea_hit:
        _set("business_stage", "idea", 0.84, idea_hit)
    elif growing_hit:
        _set("business_stage", "growing", 0.84, growing_hit)
    elif existing_hit:
        _set("business_stage", "micro_existing", 0.82, existing_hit)

    # 9. Funding Need & Annual Turnover (Indian numerals)
    amounts = _extract_indian_amounts(text)
    for amt, snippet, is_turnover in amounts:
        if is_turnover and "annual_turnover" not in profile:
            _set("annual_turnover", amt, 0.86, snippet)
        elif not is_turnover and "funding_need" not in profile:
            _set("funding_need", amt, 0.88, snippet)

    # 10. Registration Status
    if _contains_any(text_lower, ["udyam", "msme registered", "उद्यम पंजीकरण", "ਉਦਯਮ ਰਜਿਸਟਰ"]):
        _set("registration_status", "udyam_registered", 0.88, "udyam")
    elif _contains_any(text_lower, ["self help group", "shg", "स्वयं सहायता समूह", "ਸਵੈ-ਸਹਾਇਤਾ ਸਮੂਹ"]):
        _set("registration_status", "shg_member", 0.88, "shg")
    elif _contains_any(text_lower, ["unregistered", "not registered", "no registration"]):
        _set("registration_status", "unregistered", 0.85, "unregistered")

    # 11. Documents Held
    held_docs: list[str] = []
    doc_evidence: list[str] = []
    for doc_code, kws in DOC_KEYWORDS.items():
        hit = _contains_any(text_lower, kws)
        if hit:
            held_docs.append(doc_code)
            doc_evidence.append(hit)
    if held_docs:
        _set("documents_held", sorted(set(held_docs)), 0.85, ", ".join(doc_evidence))

    # Build follow-up questions for missing mandatory fields
    prompts = FOLLOWUP_PROMPTS.get(lang, FOLLOWUP_PROMPTS["en"])
    options_map: dict[str, list[str]] = {
        "gender": ["female", "male", "non_binary"],
        "social_category": ["SC", "ST", "OBC", "General", "EWS"],
        "business_sector": list(SECTOR_KEYWORDS.keys()),
        "business_stage": ["idea", "early_stage", "growing", "micro_existing"],
    }
    missing_mandatory = [f for f in MANDATORY_PROFILE_FIELDS if f not in profile]
    follow_ups = [
        FollowUpQuestion(
            field=f,
            question=prompts.get(f, f"Please provide {f}"),
            options=options_map.get(f, []),
        )
        for f in missing_mandatory
    ]

    return ExtractionResult(
        detected_language=lang,
        extracted_profile=profile,
        field_confidences=confidences,
        follow_up_questions=follow_ups,
        missing_mandatory_fields=missing_mandatory,
        needs_confirmation=True,
        prompt_injection_detected=guard.injection_detected,
    )
