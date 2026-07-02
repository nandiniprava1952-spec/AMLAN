#!/usr/bin/env python3
"""
Regenerates prev_beneficiary.csv from live KoboToolbox submissions so the
"Search Previous Beneficiary" field always reflects real, up-to-date records.

Required environment variables:
  KOBO_SERVER     e.g. "kf.kobotoolbox.org" or "eu.kobotoolbox.org"
  KOBO_TOKEN      your KoboToolbox API token (Account Settings > API Token)
  KOBO_ASSET_UID  the form's asset UID (found in the project URL, e.g. aXXXXXXXXXXXX)

Output: prev_beneficiary.csv (two columns: name, label)
  - "name" is the pipe/tilde-encoded string this form's calculate fields parse
    with substring-before/substring-after on '~'.
  - "label" is what enumerators see in the autocomplete dropdown (English only,
    since select_one_from_file does not support translated choice lists).

Run this on a schedule (cron / GitHub Action). It's safe to re-run repeatedly.
"""
import os
import sys
import csv
import json
import urllib.request

KOBO_SERVER = os.environ["KOBO_SERVER"]
KOBO_TOKEN = os.environ["KOBO_TOKEN"]
KOBO_ASSET_UID = os.environ["KOBO_ASSET_UID"]
OUTPUT_PATH = os.environ.get("OUTPUT_PATH", "prev_beneficiary.csv")

BASE_URL = f"https://{KOBO_SERVER}/api/v2/assets/{KOBO_ASSET_UID}/data/?format=json"

# Age-category group index -> (round1 Hb field, [(DoT field, Hb field), ...] for rounds 2-4)
GROUP_ROUND_FIELDS = {
    "6_59_month__6_12":   ("Hb",  [("DoT2_g0", "Hb_g0_r2"), ("DoT3_g0", "Hb_g0_r3"), ("DoT4_g0", "Hb_g0_r4")]),
    "6_59_month__13_36":  ("Hb1", [("DoT2_g1", "Hb_g1_r2"), ("DoT3_g1", "Hb_g1_r3"), ("DoT4_g1", "Hb_g1_r4")]),
    "6_59_month__37_59":  ("Hb2", [("DoT2_g2", "Hb_g2_r2"), ("DoT3_g2", "Hb_g2_r3"), ("DoT4_g2", "Hb_g2_r4")]),
    "5_9yr":               ("Hb3", [("DoT2_g3", "Hb_g3_r2"), ("DoT3_g3", "Hb_g3_r3"), ("DoT4_g3", "Hb_g3_r4")]),
    "option_71":           ("Hb4", [("DoT2_g4", "Hb_g4_r2"), ("DoT3_g4", "Hb_g4_r3"), ("DoT4_g4", "Hb_g4_r4")]),
    "10_19yr":             ("Hb5", [("DoT2_g5", "Hb_g5_r2"), ("DoT3_g5", "Hb_g5_r3"), ("DoT4_g5", "Hb_g5_r4")]),
    "20_24yr_wra":         ("Hb6", [("DoT2_g6", "Hb_g6_r2"), ("DoT3_g6", "Hb_g6_r3"), ("DoT4_g6", "Hb_g6_r4")]),
    "pregnant_ladys":      ("Hb7", [("DoT2_g7", "Hb_g7_r2"), ("DoT3_g7", "Hb_g7_r3"), ("DoT4_g7", "Hb_g7_r4")]),
    "lactating_mothers":   ("Hb8", [("DoT2_g8", "Hb_g8_r2"), ("DoT3_g8", "Hb_g8_r3"), ("DoT4_g8", "Hb_g8_r4")]),
    "mens_15":             ("Hb9", [("DoT2_g9", "Hb_g9_r2"), ("DoT3_g9", "Hb_g9_r3"), ("DoT4_g9", "Hb_g9_r4")]),
}


def group_key(category, sub_category_months, sex):
    if category == "6_59_month":
        return f"6_59_month__{sub_category_months}"
    return category


def find_field(record, field_name):
    """Kobo can flatten group paths as 'group/field' or just 'field' depending
    on export settings, so try a few common shapes."""
    if field_name in record:
        return record[field_name]
    for key in record:
        if key.endswith("/" + field_name) or key.endswith("-" + field_name):
            return record[key]
    return ""


def anemia_type(hb):
    try:
        hb = float(hb)
    except (TypeError, ValueError):
        return ""
    if hb < 7:
        return "Severe Anemia"
    if hb <= 9.9:
        return "Moderate Anemia"
    if hb <= 10.9:
        return "Mild Anemia"
    return "No Anemia"


def last_round(record, category, sub_category_months, sex):
    """Return (last_screening_date, last_hb, last_anemia_type) using the most
    recent non-empty round for this beneficiary's age-category group."""
    key = group_key(category, sub_category_months, sex)
    group = GROUP_ROUND_FIELDS.get(key)
    if not group:
        return "", "", ""
    round1_hb_field, later_rounds = group

    # Check rounds 4 -> 2 first (most recent), then fall back to round 1.
    for dot_field, hb_field in reversed(later_rounds):
        dot_val = find_field(record, dot_field)
        if dot_val:
            hb_val = find_field(record, hb_field)
            return dot_val, hb_val, anemia_type(hb_val)

    dot_val = find_field(record, "DoT")
    hb_val = find_field(record, round1_hb_field)
    if dot_val:
        return dot_val, hb_val, anemia_type(hb_val)
    return "", "", ""


def fetch_all_submissions():
    req = urllib.request.Request(BASE_URL, headers={"Authorization": f"Token {KOBO_TOKEN}"})
    with urllib.request.urlopen(req) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    return payload.get("results", [])


def build_row(record):
    ben_id = find_field(record, "BENEFICIARY_ID")
    name = find_field(record, "BENEFICIARY_NAME")
    contact = find_field(record, "CONTACT_NO")
    district = find_field(record, "DISTRICT")
    block = find_field(record, "BLOCK")
    gp = find_field(record, "GP")
    site = find_field(record, "SCREENING_SITE")
    site_name = find_field(record, "SITE_NAME")
    dob_known = find_field(record, "DATE_OF_BIRTH")
    dob = find_field(record, "DoB")
    age = find_field(record, "AGE")
    sex = find_field(record, "Sex")
    category = find_field(record, "CATEGORY")
    sub_cat = find_field(record, "SUB_CATEGORY_MONTHS")

    if not name:
        return None  # skip incomplete/test submissions

    last_date, last_hb, last_type = last_round(record, category, sub_cat, sex)

    fields = [
        ben_id, name, contact, district, block, gp, site, site_name,
        dob_known, dob, age, sex, category, sub_cat,
        last_date, last_hb, last_type,
    ]
    encoded = "~".join(str(f) if f is not None else "" for f in fields)

    label_bits = [name]
    if site_name:
        label_bits.append(f"({site_name})")
    label = " ".join(label_bits)
    return encoded, label


def main():
    records = fetch_all_submissions()

    # Keep only the latest submission per beneficiary ID (or per name if no ID).
    latest_by_key = {}
    for record in records:
        row = build_row(record)
        if not row:
            continue
        ben_id = find_field(record, "BENEFICIARY_ID") or find_field(record, "BENEFICIARY_NAME")
        submission_time = record.get("_submission_time", "")
        existing = latest_by_key.get(ben_id)
        if not existing or submission_time >= existing[0]:
            latest_by_key[ben_id] = (submission_time, row)

    with open(OUTPUT_PATH, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["name", "label"])
        for _, (_, (encoded, label)) in latest_by_key.items():
            writer.writerow([encoded, label])

    print(f"Wrote {len(latest_by_key)} beneficiary records to {OUTPUT_PATH}", file=sys.stderr)


if __name__ == "__main__":
    main()
