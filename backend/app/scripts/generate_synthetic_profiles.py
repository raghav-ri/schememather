"""Deterministic generator for 150 diverse synthetic profiles and ground-truth template."""

import csv
import json
import random
from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).resolve().parents[2] / "data"

GENDERS = ["female", "male", "non_binary"]
SOCIAL_CATEGORIES = ["SC", "ST", "OBC", "General", "EWS"]
STATES_AND_DISTRICTS: dict[str, list[str]] = {
    "Punjab": ["Ludhiana", "Amritsar", "Jalandhar", "Patiala", "Bathinda", "Moga"],
    "Haryana": ["Karnal", "Hisar", "Ambala"],
    "Uttar Pradesh": ["Lucknow", "Varanasi", "Agra"],
    "Rajasthan": ["Jaipur", "Jodhpur", "Udaipur"],
    "Bihar": ["Patna", "Gaya", "Muzaffarpur"],
    "Maharashtra": ["Pune", "Nagpur", "Nashik"],
}
AREA_TYPES = ["rural", "urban", "semi_urban"]
SECTORS = [
    "manufacturing",
    "retail_trade",
    "food_processing",
    "handicrafts_artisan",
    "services",
    "agri_allied",
    "textiles_apparel",
    "it_digital",
]
STAGES = ["idea", "early_stage", "growing", "micro_existing"]
REG_STATUSES = ["unregistered", "udyam_registered", "shg_member", "sole_proprietorship"]
DOC_POOL = [
    "aadhaar",
    "pan",
    "bank_passbook",
    "udyam_certificate",
    "caste_certificate",
    "disability_certificate",
    "project_report",
    "shop_act_license",
]
LANGUAGES = ["en", "hi", "pa"]

NEED_TEMPLATES: dict[str, list[str]] = {
    "en": [
        "I want {lakh} lakh loan to start a {sector} unit in {district}, {state}.",
        "Looking for subsidy and working capital around Rs {amount} for my {stage} {sector} business.",
        "Need financial support and training for {sector} enterprise in {area} {state}.",
    ],
    "hi": [
        "मैं {state} के {district} में {sector} व्यवसाय शुरू करने के लिए {lakh} लाख रुपये का ऋण चाहती हूं।",
        "मुझे अपने छोटे {sector} काम के लिए {lakh} लाख की सब्सिडी और लोन सहायता चाहिए।",
        "{area} क्षेत्र में {sector} इकाई लगाने के लिए सरकारी योजना की जानकारी चाहिए।",
    ],
    "pa": [
        "ਮੈਂ {state} ਦੇ {district} ਵਿੱਚ {sector} ਦਾ ਕੰਮ ਸ਼ੁਰੂ ਕਰਨ ਲਈ {lakh} ਲੱਖ ਰੁਪਏ ਦਾ ਕਰਜ਼ਾ ਲੈਣਾ ਚਾਹੁੰਦਾ ਹਾਂ।",
        "ਮੈਨੂੰ ਆਪਣੇ {sector} ਕਾਰੋਬਾਰ ਨੂੰ ਵਧਾਉਣ ਲਈ {lakh} ਲੱਖ ਦੀ ਸਬਸਿਡੀ ਵਾਲੀ ਸਕੀਮ ਚਾਹੀਦੀ ਹੈ।",
        "{area} ਇਲਾਕੇ ਵਿੱਚ {sector} ਯੂਨਿਟ ਲਈ ਸਰਕਾਰੀ ਮਦਦ ਅਤੇ ਸਿਖਲਾਈ ਦੀ ਲੋੜ ਹੈ।",
    ],
}


def generate_synthetic_profiles(count: int = 150, seed: int = 42) -> list[dict[str, Any]]:
    """Generate deterministic, diverse synthetic entrepreneur profiles marked is_synthetic=True."""
    rng = random.Random(seed)
    profiles: list[dict[str, Any]] = []

    for idx in range(1, count + 1):
        # Ensure strong Punjab representation (~45%) plus multi-state diversity
        if idx % 2 == 0 or idx % 5 == 0:
            state = "Punjab"
        else:
            state = rng.choice([s for s in STATES_AND_DISTRICTS if s != "Punjab"])
        district = rng.choice(STATES_AND_DISTRICTS[state])

        gender = GENDERS[idx % 2] if idx % 15 != 0 else "non_binary"
        social_category = SOCIAL_CATEGORIES[idx % len(SOCIAL_CATEGORIES)]
        is_minority = (idx % 4 == 0)
        disability_status = (idx % 10 == 0)
        area_type = AREA_TYPES[idx % len(AREA_TYPES)]
        sector = SECTORS[idx % len(SECTORS)]
        stage = STAGES[idx % len(STAGES)]
        lang = LANGUAGES[idx % len(LANGUAGES)]
        age = rng.randint(19, 62)

        funding_lakhs = rng.choice([0.5, 1, 2, 3, 5, 8, 10, 15, 25])
        funding_need = float(funding_lakhs * 100_000)
        annual_turnover = 0.0 if stage == "idea" else float(rng.choice([1.5, 3, 6, 12, 24]) * 100_000)

        docs = ["aadhaar", "bank_passbook"]
        if rng.random() > 0.25:
            docs.append("pan")
        if social_category in {"SC", "ST", "OBC"} and rng.random() > 0.3:
            docs.append("caste_certificate")
        if disability_status:
            docs.append("disability_certificate")
        if stage != "idea" and rng.random() > 0.4:
            docs.append("udyam_certificate")

        template = rng.choice(NEED_TEMPLATES[lang])
        need_text = template.format(
            lakh=int(funding_lakhs) if funding_lakhs >= 1 else funding_lakhs,
            amount=int(funding_need),
            sector=sector.replace("_", " "),
            stage=stage.replace("_", " "),
            district=district,
            state=state,
            area=area_type,
        )

        profiles.append(
            {
                "synthetic_id": f"SYNTH-{idx:03d}",
                "is_synthetic": True,
                "gender": gender,
                "age": age,
                "social_category": social_category,
                "is_minority": is_minority,
                "disability_status": disability_status,
                "state": state,
                "district": district,
                "area_type": area_type,
                "business_sector": sector,
                "business_stage": stage,
                "annual_turnover": annual_turnover,
                "funding_need": funding_need,
                "registration_status": REG_STATUSES[idx % len(REG_STATUSES)],
                "documents_held": sorted(set(docs)),
                "preferred_language": lang,
                "need_text": need_text,
            }
        )

    return profiles


def write_synthetic_artifacts(
    output_dir: Path = DATA_DIR,
    template_path: Path | None = None,
) -> tuple[Path, Path]:
    """Write 150 synthetic profiles JSON and manual ground-truth CSV labelling template."""
    output_dir.mkdir(parents=True, exist_ok=True)
    profiles = generate_synthetic_profiles(count=150, seed=42)

    profiles_path = output_dir / "synthetic_profiles.json"
    profiles_payload = {
        "metadata": {
            "is_synthetic": True,
            "description": "150 synthetic test entrepreneur profiles for evaluation and fairness checks.",
            "count": len(profiles),
        },
        "profiles": profiles,
    }
    profiles_path.write_text(json.dumps(profiles_payload, indent=2, ensure_ascii=False), encoding="utf-8")

    scheme_codes: list[str] = ["PMEGP", "PM_MUDRA", "STAND_UP_INDIA", "PUNJAB_IBDP"]
    src_template = template_path or (output_dir / "pilot_schemes_template.json")
    if src_template.exists():
        raw = json.loads(src_template.read_text(encoding="utf-8"))
        scheme_codes = [s["code"] for s in raw.get("schemes", [])]

    gt_path = output_dir / "ground_truth_template.csv"
    with gt_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "synthetic_id",
                "gender",
                "social_category",
                "state",
                "preferred_language",
                "scheme_code",
                "expected_eligibility_label",
                "expected_relevant",
                "annotator_notes",
                "verified_by",
            ]
        )
        # Include starter candidate pairs (first 30 profiles x first 5 schemes = 150 rows)
        for profile in profiles[:30]:
            for code in scheme_codes[:5]:
                writer.writerow(
                    [
                        profile["synthetic_id"],
                        profile["gender"],
                        profile["social_category"],
                        profile["state"],
                        profile["preferred_language"],
                        code,
                        "TO_LABEL",
                        "TO_LABEL",
                        "",
                        "",
                    ]
                )

    return profiles_path, gt_path


if __name__ == "__main__":
    p_path, g_path = write_synthetic_artifacts()
    print(f"Generated {p_path} and {g_path}")
