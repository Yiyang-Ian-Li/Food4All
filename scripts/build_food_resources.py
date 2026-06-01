from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.food_schedule import format_minutes, schedule_status, schedule_windows
from tools.food_tags import (
    clean,
    document_requirements,
    eligibility_tags,
    eligibility_logic_json,
    food_service_types,
    intake_methods,
    pipe_join,
    service_track,
    slugify,
    split_semicolon,
)


DEFAULT_INPUT = ROOT / "data/source/indiana211_resources_deduped.csv"
DEFAULT_OUTPUT = ROOT / "data/processed/food_resources.csv"
DEFAULT_SUMMARY = ROOT / "data/processed/food_resources_summary.json"

FIELDS = [
    "resource_id",
    "agency_name",
    "site_name",
    "service_name",
    "service_track",
    "food_service_types",
    "eligibility_tags",
    "eligibility_logic",
    "service_area",
    "city",
    "state",
    "zipcode",
    "address_1",
    "phone",
    "website",
    "email",
    "schedule_status",
    "schedule_windows",
    "intake_methods",
    "document_requirements",
    "eligibility_text",
    "access_text",
    "source_subcategories",
    "source_taxonomy_categories",
]


def main() -> None:
    args = parse_args()
    rows = load_food_rows(args.input)
    write_csv(args.output, [processed_row(row) for row in rows])
    write_summary(args.summary, rows)
    print(f"wrote {args.output}")
    print(f"wrote {args.summary}")


def load_food_rows(path: Path) -> list[dict]:
    kept = []
    with path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            if "Food" not in split_semicolon(row.get("subcategories", "")):
                continue
            if clean(row.get("state_province", "")).upper() != "IN":
                continue
            counties = set(split_semicolon(row.get("counties_served", "")))
            if not counties or counties & {"STATEWIDE", "ALL"}:
                continue
            kept.append(row)
    return kept


def processed_row(row: dict) -> dict:
    service_name = clean(row.get("service_name", ""))
    resource_id = f"in211-{row['agency_id']}-{row['site_id']}-{slugify(service_name)}"
    types = food_service_types(row)
    windows = schedule_windows(row.get("site_schedule", ""))
    return {
        "resource_id": resource_id,
        "agency_name": clean(row.get("agency_name", "")),
        "site_name": clean(row.get("site_name", "")),
        "service_name": service_name,
        "service_track": service_track(types),
        "food_service_types": pipe_join(types),
        "eligibility_tags": pipe_join(eligibility_tags(row)),
        "eligibility_logic": eligibility_logic_json(row),
        "service_area": pipe_join(split_semicolon(row.get("counties_served", ""))),
        "city": clean(row.get("city", "")),
        "state": clean(row.get("state_province", "")),
        "zipcode": clean(row.get("zipcode", "")),
        "address_1": clean(row.get("address_1", "")),
        "phone": clean(row.get("site_number", "")),
        "website": clean(row.get("service_website", "")),
        "email": clean(row.get("service_email", "")),
        "schedule_status": schedule_status(row.get("site_schedule", "")),
        "schedule_windows": json.dumps(
            [
                {"day": window.day, "start": format_minutes(window.start_minute), "end": format_minutes(window.end_minute)}
                for window in windows
            ],
            ensure_ascii=False,
        ),
        "intake_methods": pipe_join(intake_methods(row.get("site_details", ""))),
        "document_requirements": pipe_join(document_requirements(row.get("documents_required", ""))),
        "eligibility_text": clean(row.get("site_eligibility", "")),
        "access_text": clean(row.get("site_details", "")),
        "source_subcategories": pipe_join(split_semicolon(row.get("subcategories", ""))),
        "source_taxonomy_categories": pipe_join(split_semicolon(row.get("taxonomy_categories", ""))),
    }


def write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def write_summary(path: Path, raw_rows: list[dict]) -> None:
    processed = [processed_row(row) for row in raw_rows]
    payload = {
        "resource_count": len(processed),
        "service_track_counts": dict(Counter(row["service_track"] for row in processed)),
        "food_service_type_counts": dict(Counter(tag for row in processed for tag in row["food_service_types"].split("|") if tag)),
        "eligibility_tag_counts": dict(Counter(tag for row in processed for tag in row["eligibility_tags"].split("|") if tag)),
        "schedule_status_counts": dict(Counter(row["schedule_status"] for row in processed)),
        "county_count": len({county for row in processed for county in row["service_area"].split("|") if county}),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build food-focused Indiana 211 resources.")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--summary", type=Path, default=DEFAULT_SUMMARY)
    return parser.parse_args()


if __name__ == "__main__":
    main()
