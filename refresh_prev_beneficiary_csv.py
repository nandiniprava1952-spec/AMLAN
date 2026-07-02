#!/usr/bin/env python3
"""
refresh_prev_beneficiary_csv.py

Pulls all submissions from a KoboToolbox form and writes out a CSV of
previous beneficiary IDs. That CSV is hosted on GitHub (raw URL) and
pulled into the Kobo form itself (via "Add files using a URL"), so the
form can check new registrations against people already registered
(e.g. to power a "select from previous beneficiaries" / duplicate check).

Required environment variables (set as GitHub repo secrets):
    KOBO_SERVER      e.g. "kf.kobotoolbox.org" or "eu.kobotoolbox.org"
                     (no https://, no trailing slash)
    KOBO_TOKEN       Kobo -> Account Settings -> API Token
    KOBO_ASSET_UID   The form's asset UID (visible in the project URL)

Optional environment variables:
    BENEFICIARY_ID_FIELD   Name of the question/column in your form that
                            holds the unique beneficiary ID.
                            Defaults to "SEARCH_PREV" -- CHANGE THIS
                            to match your actual form's field name.
    OUTPUT_CSV              Output file path. Defaults to "prev_beneficiary.csv"
"""

import csv
import os
import sys
import requests

KOBO_SERVER = os.environ.get("KOBO_SERVER", "").strip().rstrip("/")
KOBO_TOKEN = os.environ.get("KOBO_TOKEN", "").strip()
KOBO_ASSET_UID = os.environ.get("KOBO_ASSET_UID", "").strip()

# EDIT ME: this must match the actual field/question name in your form
# that stores the beneficiary's unique ID. Check your form's XLSForm
# "name" column for the relevant question.
BENEFICIARY_ID_FIELD = os.environ.get("BENEFICIARY_ID_FIELD", "beneficiary_id")

OUTPUT_CSV = os.environ.get("OUTPUT_CSV", "prev_beneficiary.csv")

PAGE_SIZE = 1000


def fail(msg: str) -> None:
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(1)


def fetch_all_submissions() -> list[dict]:
    if not KOBO_SERVER:
        fail("KOBO_SERVER is not set")
    if not KOBO_TOKEN:
        fail("KOBO_TOKEN is not set")
    if not KOBO_ASSET_UID:
        fail("KOBO_ASSET_UID is not set")

    base_url = f"https://{KOBO_SERVER}/api/v2/assets/{KOBO_ASSET_UID}/data.json"
    headers = {"Authorization": f"Token {KOBO_TOKEN}"}

    all_results = []
    start = 0

    while True:
        params = {"limit": PAGE_SIZE, "start": start}
        resp = requests.get(base_url, headers=headers, params=params, timeout=60)

        if resp.status_code != 200:
            fail(
                f"Kobo API request failed ({resp.status_code}): {resp.text[:500]}"
            )

        payload = resp.json()
        results = payload.get("results", [])
        all_results.extend(results)

        if len(results) < PAGE_SIZE:
            break
        start += PAGE_SIZE

    return all_results


def extract_beneficiary_ids(submissions: list[dict]) -> list[str]:
    ids = []
    missing_field_count = 0

    for row in submissions:
        value = row.get(BENEFICIARY_ID_FIELD)
        if value is None or str(value).strip() == "":
            missing_field_count += 1
            continue
        ids.append(str(value).strip())

    if missing_field_count:
        print(
            f"WARNING: {missing_field_count} submission(s) had no value for "
            f"'{BENEFICIARY_ID_FIELD}'. Confirm BENEFICIARY_ID_FIELD matches "
            f"your form's actual question name.",
            file=sys.stderr,
        )

    # de-duplicate while preserving order
    seen = set()
    unique_ids = []
    for i in ids:
        if i not in seen:
            seen.add(i)
            unique_ids.append(i)

    return unique_ids


def write_csv(ids: list[str]) -> None:
    with open(OUTPUT_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([BENEFICIARY_ID_FIELD])
        for i in ids:
            writer.writerow([i])


def main() -> None:
    submissions = fetch_all_submissions()
    print(f"Fetched {len(submissions)} submission(s) from Kobo.")

    ids = extract_beneficiary_ids(submissions)
    print(f"Extracted {len(ids)} unique beneficiary ID(s).")

    write_csv(ids)
    print(f"Wrote {OUTPUT_CSV}")


if __name__ == "__main__":
    main()
