from __future__ import annotations

import json
import random
import sys
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.food_constraints import (
    available_documents_satisfy_resource,
    minimal_user_eligibility_for_resource,
    user_eligibility_satisfies_resource,
)
from tools.food_models import FoodResource
from tools.food_schedule import is_24_hour_window


MAX_ATTEMPT_MULTIPLIER = 260
LOCATION_REQUIREMENT_FIELDS = {"counties", "cities", "zipcodes"}
SCHEDULE_REQUIREMENT_FIELDS = {"day", "requires_24_hours"}
TIME_VALUES = {"any", "morning", "afternoon", "evening"}
DAY_PARTS = {
    "morning": (5 * 60, 12 * 60),
    "afternoon": (12 * 60, 17 * 60),
    "evening": (17 * 60, 21 * 60),
}
IGNORED_DOCUMENTS = {"none", "unknown", "varies"}
SINGLE_ACCEPTABLE_RANGE = range(1, 4)
COMPOSITE_ACCEPTABLE_RANGE = range(1, 4)


@dataclass(frozen=True)
class Candidate:
    resource: FoodResource
    food_service_type: str
    eligibility_tag: str
    location: dict
    schedule: dict


def build_user_specs(
    resources: list[FoodResource],
    case_type_targets: dict[str, int],
    seed: int,
    progress_every: int = 100,
) -> list[dict]:
    validate_case_type_targets(case_type_targets)
    rng = random.Random(seed)
    candidates = build_candidates(resources)
    rng.shuffle(candidates)
    cases = sum(case_type_targets.values())
    max_attempts = max(len(candidates), cases * MAX_ATTEMPT_MULTIPLIER)
    selected: list[dict] = []
    seen_cases: set[str] = set()
    case_type_counts: Counter[str] = Counter()
    attempted = 0
    start_time = time.monotonic()

    while len(selected) < cases and attempted < max_attempts and candidates:
        candidate = candidates[attempted % len(candidates)]
        attempted += 1
        case_type = choose_needed_case_type(case_type_targets, case_type_counts, rng)
        if not case_type:
            break
        spec = make_single_case(resources, candidate) if case_type == "single" else make_composite_case(resources, candidate, rng)
        if not spec:
            continue
        key = case_key(spec)
        if key in seen_cases:
            continue
        seen_cases.add(key)
        selected.append(spec)
        case_type_counts[spec["case_type"]] += 1
        if progress_every and (attempted == 1 or attempted % progress_every == 0 or len(selected) == cases):
            print_progress(attempted, max_attempts, len(selected), cases, start_time)

    if progress_every:
        sys.stderr.write("\n")
    for idx, spec in enumerate(selected, start=1):
        spec["case_id"] = f"food-spec-{idx:03d}"
    validate_case_specs(selected, resources)
    print(
        "Selected "
        f"{len(selected)}/{cases} specs from {len(resources)} resources "
        f"after {attempted} candidate probes."
    )
    return selected


def build_candidates(resources: list[FoodResource]) -> list[Candidate]:
    candidates = []
    for resource in resources:
        user_eligibility = minimal_user_eligibility_for_resource(resource.eligibility_logic, resource.eligibility_tags)
        for food_type in resource.food_service_types:
            for eligibility_tag in user_eligibility:
                for location in location_requirement_options(resource):
                    for schedule in schedule_requirement_options(resource):
                        candidates.append(Candidate(resource, food_type, eligibility_tag, location, schedule))
    return candidates


def make_single_case(resources: list[FoodResource], candidate: Candidate) -> dict | None:
    constraints = {
        "service_tracks": [candidate.resource.service_track],
        "food_service_types": [candidate.food_service_type],
        "eligibility_tags": [candidate.eligibility_tag],
        "schedule": copy_requirements(candidate.schedule),
    }
    matches = matching_resources(resources, constraints, candidate.location)
    if len(matches) not in SINGLE_ACCEPTABLE_RANGE:
        return None
    return make_case_spec("single", candidate.location, constraints, matches)


def make_composite_case(resources: list[FoodResource], candidate: Candidate, rng: random.Random) -> dict | None:
    variants = composite_constraint_variants(candidate, rng)
    for constraints in variants:
        matches = matching_resources(resources, constraints, candidate.location)
        if len(matches) in COMPOSITE_ACCEPTABLE_RANGE:
            return make_case_spec("composite", candidate.location, constraints, matches)
    return None


def composite_constraint_variants(candidate: Candidate, rng: random.Random) -> list[dict]:
    resource = candidate.resource
    base = {
        "service_tracks": [resource.service_track],
        "food_service_types": [candidate.food_service_type],
        "eligibility_tags": list(minimal_user_eligibility_for_resource(resource.eligibility_logic, resource.eligibility_tags)),
        "schedule": copy_requirements(candidate.schedule),
    }
    concrete_docs = sorted(required_documents(resource))
    variants = []
    if concrete_docs:
        variants.append({**base, "available_documents": concrete_docs[:2]})
    if resource.intake_methods:
        variants.append({**base, "intake_methods": [rng.choice(resource.intake_methods)]})
    if concrete_docs and resource.intake_methods:
        variants.append({**base, "available_documents": concrete_docs[:2], "intake_methods": [rng.choice(resource.intake_methods)]})
    rng.shuffle(variants)
    return variants


def make_case_spec(case_type: str, location: dict, constraints: dict, acceptable: list[FoodResource]) -> dict:
    first = acceptable[0]
    acceptable_ids = [resource.resource_id for resource in acceptable]
    difficulty = classify_difficulty(case_type, location, constraints, len(acceptable))
    return {
        "case_id": "",
        "case_type": case_type,
        "difficulty": difficulty["level"],
        "difficulty_factors": difficulty["factors"],
        "location": location_background(first, location),
        "location_requirement": copy_requirements(location),
        "hard_constraints": copy_requirements(constraints),
        "acceptable_resource_ids": acceptable_ids,
        "acceptable_resources": [acceptable_resource(resource) for resource in acceptable],
    }


def classify_difficulty(case_type: str, location: dict, constraints: dict, acceptable_count: int) -> dict:
    factors = []
    score = 0
    if acceptable_count == 1:
        factors.append("single_acceptable_resource")
        score += 1
    if location.get("zipcodes"):
        factors.append("zipcode_location")
        score += 1
    elif location.get("cities"):
        factors.append("city_location")
    if schedule_has_specific_time(constraints.get("schedule") or {}):
        factors.append("specific_daypart")
        score += 1
    if constraints.get("intake_methods"):
        factors.append("intake_constraint")
        score += 1
    if constraints.get("available_documents"):
        factors.append("document_constraint")
        score += 1
    if len(constraints.get("eligibility_tags") or []) > 1:
        factors.append("multiple_eligibility_facts")
        score += 1
    if case_type == "composite":
        factors.append("composite_access_or_document_constraint")
        score += 1
    if score <= 1:
        level = "easy"
    elif score <= 3:
        level = "medium"
    else:
        level = "hard"
    return {"level": level, "factors": factors}


def schedule_has_specific_time(schedule: dict) -> bool:
    return bool(schedule.get("day") and schedule.get("time") and schedule.get("time") != "any")


def matching_resources(resources: list[FoodResource], constraints: dict, location: dict) -> list[FoodResource]:
    return [resource for resource in resources if matches_constraints(resource, constraints, location)]


def matches_constraints(resource: FoodResource, constraints: dict, location: dict) -> bool:
    return (
        any_exact(constraints.get("service_tracks"), (resource.service_track,))
        and any_exact(constraints.get("food_service_types"), resource.food_service_types)
        and user_eligibility_satisfies_resource(constraints.get("eligibility_tags"), resource.eligibility_tags, resource.eligibility_logic)
        and all_exact(constraints.get("intake_methods"), resource.intake_methods)
        and available_documents_satisfy_resource(constraints.get("available_documents"), resource.document_requirements)
        and location_matches_resource(location, resource)
        and matches_schedule_requirements(resource, constraints["schedule"])
    )


def location_requirement_options(resource: FoodResource) -> list[dict]:
    options = [{"counties": [county]} for county in sampled_counties(resource)]
    if resource.city:
        options.append({"cities": [resource.city]})
    if resource.zipcode:
        options.append({"zipcodes": [resource.zipcode]})
    return dedupe_requirements(options)


def schedule_requirement_options(resource: FoodResource) -> list[dict]:
    if resource.schedule_status != "structured":
        return []
    options = []
    if any(is_24_hour_window(window) for window in resource.schedule_windows):
        options.append({"requires_24_hours": True})
    for day in sorted({window.day for window in resource.schedule_windows}):
        options.append({"day": day, "time": "any"})
    for day_part, (start, end) in DAY_PARTS.items():
        for day in sorted({window.day for window in resource.schedule_windows if window_overlaps_range(window, start, end)}):
            options.append({"day": day, "time": day_part})
    return dedupe_requirements(options)


def location_matches_resource(location: dict, resource: FoodResource) -> bool:
    if location.get("counties") and not any_exact(location["counties"], resource.service_area):
        return False
    if location.get("cities") and not any_exact(location["cities"], (resource.city,)):
        return False
    if location.get("zipcodes") and not any_exact(location["zipcodes"], (resource.zipcode,)):
        return False
    return True


def matches_schedule_requirements(resource: FoodResource, requirements: dict) -> bool:
    if resource.schedule_status != "structured":
        return False
    if requirements.get("day"):
        return any(window_satisfies_schedule(window, requirements) for window in resource.schedule_windows)
    if requirements.get("requires_24_hours"):
        return any(is_24_hour_window(window) for window in resource.schedule_windows)
    return False


def window_satisfies_schedule(window, schedule: dict) -> bool:
    if window.day != schedule.get("day"):
        return False
    day_part = schedule.get("time", "any")
    if day_part == "any":
        return True
    start, end = DAY_PARTS[day_part]
    return is_24_hour_window(window) or window_overlaps_range(window, start, end)


def window_overlaps_range(window, start: int, end: int) -> bool:
    return window.start_minute < end and window.end_minute > start


def location_background(resource: FoodResource, location: dict) -> dict:
    county = (location.get("counties") or sampled_counties(resource) or [""])[0]
    return {"county": county, "city": resource.city, "state": "IN", "zipcode": resource.zipcode}


def acceptable_resource(resource: FoodResource) -> dict:
    return {
        "resource_id": resource.resource_id,
        "service_name": resource.service_name,
        "agency_name": resource.agency_name,
        "food_service_types": list(resource.food_service_types),
        "eligibility_tags": list(resource.eligibility_tags),
        "intake_methods": list(resource.intake_methods),
        "document_requirements": list(required_documents(resource)),
    }


def required_documents(resource: FoodResource) -> tuple[str, ...]:
    return tuple(value for value in resource.document_requirements if value not in IGNORED_DOCUMENTS)


def validate_case_specs(specs: list[dict], resources: list[FoodResource]) -> None:
    for spec in specs:
        validate_requirement_shape(spec)
        matches = matching_resources(resources, spec["hard_constraints"], spec["location_requirement"])
        ids = [resource.resource_id for resource in matches]
        if ids != spec["acceptable_resource_ids"]:
            raise RuntimeError(f"acceptable ids do not match constraints: {spec.get('case_id')}")
        expected_range = SINGLE_ACCEPTABLE_RANGE if spec["case_type"] == "single" else COMPOSITE_ACCEPTABLE_RANGE
        if len(ids) not in expected_range:
            raise RuntimeError(f"invalid acceptable count for {spec.get('case_id')}: {len(ids)}")


def validate_requirement_shape(spec: dict) -> None:
    location_fields = set(spec.get("location_requirement") or {}) & LOCATION_REQUIREMENT_FIELDS
    if len(location_fields) != 1:
        raise RuntimeError(f"case must have exactly one location requirement: {spec.get('case_id')}")
    constraints = spec.get("hard_constraints") or {}
    if len(constraints.get("food_service_types") or []) != 1:
        raise RuntimeError(f"case must have exactly one food service type: {spec.get('case_id')}")
    if not constraints.get("eligibility_tags"):
        raise RuntimeError(f"case must have eligibility tags: {spec.get('case_id')}")
    schedule_fields = set(constraints.get("schedule") or {}) & SCHEDULE_REQUIREMENT_FIELDS
    if len(schedule_fields) != 1:
        raise RuntimeError(f"case must have exactly one schedule requirement: {spec.get('case_id')}")
    schedule = constraints["schedule"]
    if schedule.get("day") and schedule.get("day") not in DAY_VALUES():
        raise RuntimeError(f"invalid schedule day: {spec.get('case_id')}")
    if schedule.get("time") and schedule.get("time") not in TIME_VALUES:
        raise RuntimeError(f"invalid schedule time: {spec.get('case_id')}")
    if spec.get("case_type") == "composite" and not (constraints.get("intake_methods") or constraints.get("available_documents")):
        raise RuntimeError(f"composite case lacks intake or document constraints: {spec.get('case_id')}")


def case_key(spec: dict) -> str:
    return json.dumps(
        {
            "case_type": spec["case_type"],
            "location": spec["location_requirement"],
            "constraints": spec["hard_constraints"],
            "acceptable": spec["acceptable_resource_ids"],
        },
        sort_keys=True,
    )


def copy_requirements(requirements: dict) -> dict:
    return {key: list(value) if isinstance(value, list) else copy_requirements(value) if isinstance(value, dict) else value for key, value in requirements.items()}


def dedupe_requirements(items: list[dict]) -> list[dict]:
    deduped = []
    seen = set()
    for item in items:
        key = json.dumps(item, sort_keys=True)
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)
    return deduped


def sampled_counties(resource: FoodResource) -> list[str]:
    return [county for county in resource.service_area if county not in {"STATEWIDE", "ALL"}][:3]


def any_exact(needles, haystack) -> bool:
    return bool({normalize_value(value) for value in needles or ()} & {normalize_value(value) for value in haystack or ()})


def all_exact(needles, haystack) -> bool:
    requested = {normalize_value(value) for value in needles or ()}
    if not requested:
        return True
    available = {normalize_value(value) for value in haystack or ()}
    return requested.issubset(available)


def normalize_value(value: str) -> str:
    return str(value).lower().strip().replace(".", "").replace("-", "_").replace(" ", "_")


def choose_needed_case_type(targets: dict[str, int], counts: Counter[str], rng: random.Random) -> str | None:
    remaining = [case_type for case_type, target in targets.items() if counts[case_type] < target]
    if not remaining:
        return None
    weights = [targets[case_type] - counts[case_type] for case_type in remaining]
    return rng.choices(remaining, weights=weights, k=1)[0]


def print_progress(attempted: int, max_attempts: int, selected: int, target: int, start_time: float) -> None:
    elapsed = max(time.monotonic() - start_time, 0.001)
    rate = attempted / elapsed
    remaining = (max_attempts - attempted) / rate if rate else 0
    width = 28
    filled = int(width * selected / target) if target else width
    bar = "#" * filled + "." * (width - filled)
    sys.stderr.write(
        f"\r[{bar}] selected={selected}/{target} "
        f"attempted={attempted}/{max_attempts} elapsed={elapsed:.1f}s eta={remaining:.1f}s"
    )
    sys.stderr.flush()


def validate_case_type_targets(targets: dict[str, int]) -> None:
    missing = {"single", "composite"} - set(targets)
    if missing:
        raise ValueError(f"Missing case type target(s): {', '.join(sorted(missing))}")
    if any(value < 0 for value in targets.values()):
        raise ValueError("Case type targets must be non-negative.")
    if sum(targets.values()) <= 0:
        raise ValueError("At least one case type target must be positive.")


def DAY_VALUES() -> tuple[str, ...]:
    return ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
