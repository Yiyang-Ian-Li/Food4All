from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INPUT = ROOT / "data/processed/food_resources.csv"
DEFAULT_OUTPUT = ROOT / "data/benchmark/food_resources_tagged.csv"
DEFAULT_SUMMARY = ROOT / "data/benchmark/food_resources_summary.json"

BENCHMARK_FIELDS = [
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
]

BAD_DOCUMENT_VALUES = {"unknown", "varies"}
BENCHMARK_FOOD_SERVICE_TYPES = {
    "food_pantry_groceries",
    "prepared_meal",
    "home_delivered_meals",
    "baby_food_formula",
}


def main() -> None:
    args = parse_args()
    rows = load_rows(args.input)
    filtered = filter_benchmark_resources(rows)
    filtered = [benchmark_row(row) for row in filtered]
    write_csv(args.output, filtered)
    write_summary(args.summary, rows, filtered)
    print(f"wrote {args.output}")
    print(f"wrote {args.summary}")


def filter_benchmark_resources(rows: list[dict], verbose: bool = True) -> list[dict]:
    current = list(rows)
    if verbose:
        print(f"[food-resource-filter] start={len(current)}")
    for name, predicate in (
        ("structured_schedule", has_structured_schedule),
        ("known_food_service_type", has_known_food_service_type),
        ("benchmark_food_service_type", has_benchmark_food_service_type),
        ("known_eligibility_tags", has_known_eligibility_tags),
        ("parseable_intake_methods", has_parseable_intake_methods),
        ("parseable_documents", has_parseable_documents),
        ("benchmark_metadata", has_benchmark_metadata),
    ):
        before = len(current)
        current = [row for row in current if predicate(row)]
        if verbose:
            print(f"[food-resource-filter] {name}: kept={len(current)} removed={before - len(current)}")
    return current


def has_structured_schedule(row: dict) -> bool:
    return row.get("schedule_status") == "structured" and bool(row.get("schedule_windows"))


def has_known_food_service_type(row: dict) -> bool:
    return "food_other" not in split_pipe(row.get("food_service_types", ""))


def has_benchmark_food_service_type(row: dict) -> bool:
    return bool(BENCHMARK_FOOD_SERVICE_TYPES & set(split_pipe(row.get("food_service_types", ""))))


def benchmark_row(row: dict) -> dict:
    trimmed = dict(row)
    trimmed["food_service_types"] = "|".join(
        food_type
        for food_type in split_pipe(row.get("food_service_types", ""))
        if food_type in BENCHMARK_FOOD_SERVICE_TYPES
    )
    return trimmed


def has_known_eligibility_tags(row: dict) -> bool:
    return "eligibility_other" not in split_pipe(row.get("eligibility_tags", ""))


def has_parseable_intake_methods(row: dict) -> bool:
    return "unknown" not in split_pipe(row.get("intake_methods", ""))


def has_parseable_documents(row: dict) -> bool:
    return not (BAD_DOCUMENT_VALUES & set(split_pipe(row.get("document_requirements", ""))))


def has_benchmark_metadata(row: dict) -> bool:
    return (
        bool(row.get("resource_id"))
        and bool(row.get("agency_name"))
        and bool(row.get("service_name"))
        and bool(row.get("service_area"))
        and bool(row.get("city"))
        and bool(row.get("zipcode"))
        and bool(row.get("phone") or row.get("website") or row.get("email"))
    )


def load_rows(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=BENCHMARK_FIELDS)
        writer.writeheader()
        writer.writerows([{field: row.get(field, "") for field in BENCHMARK_FIELDS} for row in rows])


def write_summary(path: Path, original: list[dict], filtered: list[dict]) -> None:
    payload = {
        "source_resource_count": len(original),
        "benchmark_resource_count": len(filtered),
        "county_count": len({county for row in filtered for county in split_pipe(row.get("service_area", ""))}),
        "service_track_counts": dict(Counter(row["service_track"] for row in filtered)),
        "food_service_type_counts": dict(Counter(tag for row in filtered for tag in split_pipe(row["food_service_types"]))),
        "eligibility_tag_counts": dict(Counter(tag for row in filtered for tag in split_pipe(row["eligibility_tags"]))),
        "schedule_status_counts": dict(Counter(row["schedule_status"] for row in filtered)),
        "intake_method_counts": dict(Counter(tag for row in filtered for tag in split_pipe(row["intake_methods"]))),
        "document_requirement_counts": dict(Counter(tag for row in filtered for tag in split_pipe(row["document_requirements"]))),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def split_pipe(value: object) -> tuple[str, ...]:
    return tuple(part.strip() for part in str(value or "").split("|") if part.strip())


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Filter food4all resources for benchmark-safe evals.")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--summary", type=Path, default=DEFAULT_SUMMARY)
    return parser.parse_args()


if __name__ == "__main__":
    main()
