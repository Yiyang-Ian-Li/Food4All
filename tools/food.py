from __future__ import annotations

import csv
import json
from pathlib import Path

from .food_constraints import available_documents_satisfy_resource, normalize_value, user_eligibility_satisfies_resource
from .food_models import FoodResource, FoodResourceIndex, SearchRequest, SearchResult
from .food_schedule import DAY_VALUES, ScheduleWindow, is_24_hour_window, schedule_windows_from_json


DEFAULT_INDEX = Path(__file__).resolve().parents[1] / "data/processed/food_resources.csv"
DEFAULT_RESOURCE_INDEX = Path("data/benchmark/food_resources_tagged.csv")

DAY_PART_RANGES = {
    "morning": (5 * 60, 12 * 60),
    "afternoon": (12 * 60, 17 * 60),
    "evening": (17 * 60, 21 * 60),
}


def load_food_index(path: Path | str = DEFAULT_INDEX) -> FoodResourceIndex:
    resources = []
    with Path(path).open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            resources.append(resource_from_row(row))
    return FoodResourceIndex(resources)


def load_resource_index(path: Path | str = DEFAULT_RESOURCE_INDEX) -> FoodResourceIndex:
    return load_food_index(path)


def search_food_resources(index: FoodResourceIndex, request: SearchRequest) -> list[SearchResult]:
    results = []
    for resource in index.resources:
        match = match_resource(resource, request)
        if match is None:
            continue
        matched, score = match
        results.append(SearchResult(resource=resource, score=score, matched_filters=tuple(matched)))
    results.sort(
        key=lambda result: (
            -result.score,
            result.resource.service_track,
            result.resource.service_name.lower(),
            result.resource.agency_name.lower(),
            result.resource.resource_id,
        )
    )
    return results[: request.limit]


def search_food_tool_schema(index: FoodResourceIndex) -> dict:
    return {
        "type": "function",
        "name": "search_food_resources",
        "description": (
            "Search food-focused Indiana 211 resources. A resource must satisfy every non-empty "
            "filter field. Array values within one field are alternatives: a resource may satisfy "
            "any one value in that field. For location fields, valid ZIP codes take precedence "
            "over cities and counties; cities take precedence over counties."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "counties": array_schema("County service-area filter. Values are county names in uppercase, such as MARION or ALLEN."),
                "cities": array_schema("City filter. If this field is non-empty, county filters are ignored by the search parser."),
                "zipcodes": array_schema("Five-digit ZIP code filter. If this field contains a valid ZIP, city and county filters are ignored by the search parser."),
                "service_tracks": enum_array_schema(index.service_tracks, "Broad food track."),
                "food_service_types": enum_array_schema(
                    index.food_service_types,
                    "Specific food help type filter. A resource matches this field if any listed value is present on the resource.",
                ),
                "eligibility_tags": enum_array_schema(
                    index.eligibility_tags,
                    "User eligibility fact filter. Specific user facts can satisfy resources with fewer or more general eligibility requirements.",
                ),
                "intake_methods": enum_array_schema(
                    index.intake_methods,
                    "Access/intake method filter. A resource matches this field if any listed method is present on the resource.",
                ),
                "available_documents": enum_array_schema(
                    [document for document in index.document_requirements if document not in NON_USER_DOCUMENT_VALUES],
                    "Available user document filter. A resource matches this field when its document requirements are a subset of the listed documents.",
                ),
                "schedule": {
                    "type": "object",
                    "description": (
                        "Schedule filter. day+time matches structured windows overlapping that daypart; "
                        "requires_24_hours=true matches 24-hour structured windows; "
                        "appointment_only=true matches appointment-only resources."
                    ),
                    "properties": {
                        "day": {"type": "string", "enum": list(DAY_VALUES)},
                        "time": {"type": "string", "enum": ["any", "morning", "afternoon", "evening"]},
                        "requires_24_hours": {"type": "boolean"},
                        "appointment_only": {"type": "boolean"},
                    },
                    "additionalProperties": False,
                },
                "include_appointment_only": {
                    "type": "boolean",
                    "description": "When schedule has no day, no requires_24_hours, and no appointment_only=true, this controls whether appointment-only resources are included.",
                },
                "limit": {"type": "integer", "minimum": 1, "maximum": 20},
            },
            "required": ["limit"],
            "additionalProperties": False,
        },
    }


def search_resources_tool_schema(index: FoodResourceIndex) -> dict:
    return search_food_tool_schema(index)


def execute_search_food_resources(index: FoodResourceIndex, args: dict, limit: int | None = None) -> dict:
    request = request_from_args(args, limit=limit)
    return search_food_tool_result(search_food_resources(index, request))


def execute_search_resources(index: FoodResourceIndex, args: dict, limit: int | None = None) -> dict:
    return execute_search_food_resources(index, args, limit=limit)


def request_from_args(args: dict, limit: int | None = None) -> SearchRequest:
    args = args if isinstance(args, dict) else {}
    counties, cities, zipcodes = location_args(args)
    return SearchRequest(
        counties=counties,
        cities=cities,
        zipcodes=zipcodes,
        food_service_types=string_tuple(args.get("food_service_types")),
        eligibility_tags=string_tuple(args.get("eligibility_tags")),
        intake_methods=string_tuple(args.get("intake_methods")),
        available_documents=user_document_tuple(args.get("available_documents")),
        service_tracks=string_tuple(args.get("service_tracks")),
        schedule=schedule_arg(args.get("schedule")),
        include_appointment_only=bool(args.get("include_appointment_only", True)),
        limit=bounded_limit(args.get("limit"), fallback=limit),
    )


def schedule_arg(value: object) -> dict:
    if not isinstance(value, dict):
        return {}
    return dict(value)


def location_args(args: dict) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    zipcodes = tuple(value for value in string_tuple(args.get("zipcodes")) if value.isdigit() and len(value) == 5)
    cities = string_tuple(args.get("cities"))
    counties = string_tuple(args.get("counties"))
    if zipcodes:
        return (), (), zipcodes
    if cities:
        return (), cities, ()
    return counties, (), ()


DOCUMENT_ALIASES = {
    "id": "photo_id",
    "photo_identification": "photo_id",
    "proof_of_residence": "proof_of_address",
    "proof_of_residency": "proof_of_address",
    "residency": "proof_of_address",
}

NON_USER_DOCUMENT_VALUES = {"none", "unknown", "varies", "no", "n/a"}


def user_document_tuple(value: object) -> tuple[str, ...]:
    documents = []
    for item in string_tuple(value):
        normalized = DOCUMENT_ALIASES.get(item, item)
        if normalized in NON_USER_DOCUMENT_VALUES:
            continue
        if normalized not in documents:
            documents.append(normalized)
    return tuple(documents)


def search_food_tool_result(results: list[SearchResult]) -> dict:
    return {
        "resources": [
            {
                "resource_id": result.resource.resource_id,
                "resource_name": result.resource.service_name,
                "agency_name": result.resource.agency_name,
                "service_track": result.resource.service_track,
                "food_service_types": result.resource.food_service_types,
                "eligibility_tags": result.resource.eligibility_tags,
                "city": result.resource.city,
                "zipcode": result.resource.zipcode,
                "phone": result.resource.phone,
                "website": result.resource.website,
                "schedule_status": result.resource.schedule_status,
                "intake_methods": result.resource.intake_methods,
                "document_requirements": concrete_documents(result.resource.document_requirements),
                "eligibility_text": result.resource.eligibility_text,
            }
            for result in results
        ]
    }


def match_resource(resource: FoodResource, request: SearchRequest) -> tuple[list[str], float] | None:
    matched = []
    score = 0.0
    if request.counties:
        if exact_any(request.counties, resource.service_area):
            matched.append("counties")
            score += 2.0
        else:
            return None
    if request.cities:
        if exact_any(request.cities, (resource.city,)):
            matched.append("cities")
            score += 1.0
        else:
            return None
    if request.zipcodes:
        if exact_any(request.zipcodes, (resource.zipcode,)):
            matched.append("zipcodes")
            score += 1.0
        else:
            return None
    if request.service_tracks:
        if exact_any(request.service_tracks, (resource.service_track,)):
            matched.append("service_tracks")
            score += 1.0
        else:
            return None
    if request.food_service_types:
        if exact_any(request.food_service_types, resource.food_service_types):
            matched.append("food_service_types")
            score += 2.0
        else:
            return None
    if request.eligibility_tags:
        if user_eligibility_satisfies_resource(request.eligibility_tags, resource.eligibility_tags, resource.eligibility_logic):
            matched.append("eligibility_tags")
            score += 1.5
        else:
            return None
    if request.intake_methods:
        if exact_any(request.intake_methods, resource.intake_methods):
            matched.append("intake_methods")
            score += 1.0
        else:
            return None
    if request.available_documents:
        if available_documents_satisfy_resource(request.available_documents, resource.document_requirements):
            matched.append("available_documents")
            score += 1.0
        else:
            return None
    schedule_check = match_schedule(resource, request)
    if schedule_check is None:
        return None
    if schedule_check:
        matched.append("schedule")
        score += 1.0
    return matched, score


def match_schedule(resource: FoodResource, request: SearchRequest) -> bool | None:
    schedule = request.schedule or {}
    if schedule.get("appointment_only"):
        return True if resource.schedule_status == "appointment_only" else None
    if schedule.get("requires_24_hours"):
        if resource.schedule_status != "structured":
            return None
        return True if any(is_24_hour_window(window) for window in resource.schedule_windows) else None
    if schedule.get("day"):
        if resource.schedule_status != "structured":
            return None
        return True if any(window_satisfies_schedule(window, schedule) for window in resource.schedule_windows) else None
    if resource.schedule_status == "appointment_only" and not request.include_appointment_only:
        return None
    return False


def window_satisfies_schedule(window: ScheduleWindow, schedule: dict) -> bool:
    if window.day != schedule.get("day"):
        return False
    time = schedule.get("time", "any")
    if time == "any":
        return True
    if is_24_hour_window(window):
        return True
    start, end = DAY_PART_RANGES[time]
    return window.start_minute < end and window.end_minute > start


def resource_from_row(row: dict) -> FoodResource:
    return FoodResource(
        resource_id=clean(row.get("resource_id", "")),
        agency_name=clean(row.get("agency_name", "")),
        site_name=clean(row.get("site_name", "")),
        service_name=clean(row.get("service_name", "")),
        service_track=clean(row.get("service_track", "")),
        food_service_types=split_pipe(row.get("food_service_types", "")),
        eligibility_tags=split_pipe(row.get("eligibility_tags", "")),
        eligibility_logic=json_object(row.get("eligibility_logic", "")),
        service_area=split_pipe(row.get("service_area", "")),
        city=clean(row.get("city", "")),
        state=clean(row.get("state", "")),
        zipcode=clean(row.get("zipcode", "")),
        address_1=clean(row.get("address_1", "")),
        phone=clean(row.get("phone", "")),
        website=clean(row.get("website", "")),
        email=clean(row.get("email", "")),
        schedule_status=clean(row.get("schedule_status", "")),
        schedule_windows=schedule_windows_from_json(row.get("schedule_windows", "")),
        intake_methods=split_pipe(row.get("intake_methods", "")),
        document_requirements=split_pipe(row.get("document_requirements", "")),
        eligibility_text=clean(row.get("eligibility_text", "")),
        access_text=clean(row.get("access_text", "")),
    )


def concrete_documents(values: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(value for value in values if norm(value) not in {"none", "unknown", "varies"})


def array_schema(description: str) -> dict:
    return {"type": "array", "items": {"type": "string"}, "description": description}


def enum_array_schema(values: list[str], description: str) -> dict:
    return {"type": "array", "items": {"type": "string", "enum": values}, "description": description}


def bounded_limit(value: object, fallback: int | None = None) -> int:
    if fallback is None:
        fallback = 10
    try:
        limit = int(value)
    except (TypeError, ValueError):
        limit = int(fallback)
    return max(1, min(20, limit))


def string_tuple(value: object) -> tuple[str, ...]:
    if not isinstance(value, list):
        return ()
    return tuple(clean(item) for item in value if clean(item))


def split_pipe(value: object) -> tuple[str, ...]:
    return tuple(part.strip() for part in str(value or "").split("|") if part.strip())


def json_object(value: object) -> dict:
    if not isinstance(value, str) or not value.strip():
        return {}
    try:
        parsed = json.loads(value)
    except ValueError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def exact_any(requested: tuple[str, ...], available: tuple[str, ...]) -> bool:
    return bool({norm(item) for item in requested} & {norm(item) for item in available})


def clean(value: object) -> str:
    if value is None:
        return ""
    return " ".join(str(value).split())


def norm(value: str) -> str:
    return normalize_value(value)
