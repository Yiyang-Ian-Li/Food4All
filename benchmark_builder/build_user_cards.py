from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agent.llm import create_response_with_retries, make_openai_client


USER_SPECS_PATH = Path("data/benchmark/case_specs.json")
USER_CARDS_PATH = Path("data/benchmark/user_cards.json")
CARD_MAX_OUTPUT_TOKENS = 700

CARD_INSTRUCTIONS = """
You create thin simulated-user cards for a food-focused Indiana 211 resource-search benchmark.

Return strict JSON only.

Rules:
- `opening` must be one natural first message from the user. It must mention
  only the food need and the geographic requirement.
- The geographic requirement in `opening` must match `geographic_requirement`.
  If it is a ZIP code, include that ZIP code.
- In `opening`, do not mention time, urgency, eligibility, documents,
  intake method, access method, transportation, or resource preferences.
- `need_summary` should describe the food need in plain language. Do not copy
  benchmark labels such as food_pantry_groceries, prepared_meal,
  home_delivered_meals, or baby_food_formula.
- `persona` must be one short sentence that gives a realistic voice or household
  role without adding service constraints.
- The input includes the full hidden benchmark constraints. Use them only to
  keep the persona globally consistent with the case. If an eligibility fact is
  present, the persona may naturally reflect it. If an eligibility fact is not
  present, do not imply it in the persona.
- In particular, do not mention being low-income, a senior/older adult, a
  student/child household, pregnant/WIC-related, homebound/disabled, medically
  restricted, or a veteran unless that fact is present in
  `hidden_constraints.eligibility_facts`.
- Do not mention resource IDs, agency names, site names, or specific resource names.

Return exactly this JSON shape:
{
  "opening": "one natural first message",
  "persona": "one short sentence about voice or household role without adding constraints",
  "needs": [
    {
      "need_id": "need_1",
      "need_summary": "plain-language description of this need"
    }
  ]
}
""".strip()


def main() -> None:
    args = parse_args()
    specs = json.loads(args.case_specs.read_text(encoding="utf-8"))
    if args.limit:
        specs = specs[: args.limit]
    cards = build_user_cards(specs, args)
    write_json(args.users_out, cards)
    print(f"Wrote {args.users_out}")


def build_user_cards(specs: list[dict], args: argparse.Namespace) -> list[dict]:
    if args.jobs == 1:
        return [
            build_user_card_for_spec(args.provider, args.model, spec)
            for spec in print_specs(specs)
        ]

    cards_by_case = {}
    with ThreadPoolExecutor(max_workers=args.jobs) as executor:
        futures = {
            executor.submit(build_user_card_for_spec, args.provider, args.model, spec): (
                idx,
                spec,
            )
            for idx, spec in enumerate(specs, start=1)
        }
        for future in as_completed(futures):
            idx, spec = futures[future]
            card = future.result()
            cards_by_case[spec["case_id"]] = card
            print(f"[{idx}/{len(specs)}] done {spec['case_id']}", flush=True)
    return [cards_by_case[spec["case_id"]] for spec in specs]


def print_specs(specs: list[dict]):
    total = len(specs)
    for idx, spec in enumerate(specs, start=1):
        print(f"[{idx}/{total}] {spec['case_id']}", flush=True)
        yield spec


def build_user_card(client, model: str, spec: dict) -> dict:
    generated = generate_thin_card(client, model, spec)
    return {
        "case_id": spec["case_id"],
        "user_id": spec["case_id"],
        "case_type": spec["case_type"],
        "difficulty": spec.get("difficulty"),
        "difficulty_factors": list(spec.get("difficulty_factors") or []),
        "traits": [],
        "opening": generated["opening"],
        "persona": generated["persona"],
        "location": spec["location"],
        "location_requirement": spec["location_requirement"],
        "needs": user_visible_needs(spec, generated),
        "acceptable_resource_ids": spec["acceptable_resource_ids"],
        "acceptable_resources": spec["acceptable_resources"],
    }


def build_user_card_for_spec(provider: str, model: str, spec: dict) -> dict:
    return build_user_card(make_openai_client(provider), model, spec)


def generate_thin_card(client, model: str, spec: dict) -> dict:
    response = create_response_with_retries(
        client,
        model=model,
        instructions=CARD_INSTRUCTIONS,
        input=[{"role": "user", "content": json.dumps(llm_visible_spec(spec), ensure_ascii=False)}],
        max_output_tokens=CARD_MAX_OUTPUT_TOKENS,
    )
    generated = validated_generated_card(getattr(response, "output_text", "") or "")
    validate_generated_needs(spec, generated)
    return generated


def llm_visible_spec(spec: dict) -> dict:
    constraints = spec["hard_constraints"]
    return {
        "case_id": spec["case_id"],
        "case_type": spec["case_type"],
        "location": spec["location"],
        "location_requirement": spec["location_requirement"],
        "geographic_requirement": geographic_requirement_phrase(spec["location_requirement"]),
        "need": {
            "need_id": "need_1",
            "benchmark_food_service_types_do_not_copy": constraints["food_service_types"],
        },
        "hidden_constraints": {
            "service_tracks": constraints.get("service_tracks", []),
            "food_service_types": constraints.get("food_service_types", []),
            "eligibility_facts": eligibility_fact_phrases(constraints.get("eligibility_tags", [])),
            "schedule": constraints.get("schedule", {}),
            "intake_methods": constraints.get("intake_methods", []),
            "available_documents": constraints.get("available_documents", []),
        },
    }


ELIGIBILITY_FACT_PHRASES = {
    "resident_area": "lives in the requested service area",
    "low_income": "has limited income",
    "senior": "is a senior or older adult",
    "child_or_student": "the help is for a child or student",
    "pregnant_or_wic": "is pregnant, postpartum, or seeking WIC-related help",
    "homebound_or_disabled": "is homebound or has a disability-related access need",
    "medical_condition": "has a relevant medical condition",
    "veteran": "is a veteran",
    "open": "no special personal eligibility fact beyond the food need",
}


def eligibility_fact_phrases(tags: list[str]) -> list[str]:
    return [ELIGIBILITY_FACT_PHRASES.get(tag, tag) for tag in tags]


def geographic_requirement_phrase(location_requirement: dict) -> str:
    if location_requirement.get("zipcodes"):
        return f"ZIP code {location_requirement['zipcodes'][0]}"
    if location_requirement.get("cities"):
        return f"{location_requirement['cities'][0]}, Indiana"
    if location_requirement.get("counties"):
        return f"{location_requirement['counties'][0].title()} County, Indiana"
    raise RuntimeError(f"Unsupported location requirement: {location_requirement}")


def user_visible_needs(spec: dict, generated: dict) -> list[dict]:
    summary_by_id = {need["need_id"]: need["need_summary"] for need in generated["needs"]}
    constraints = spec["hard_constraints"]
    need = {
        "need_id": "need_1",
        "need_summary": summary_by_id["need_1"],
        "service_tracks": list(constraints["service_tracks"]),
        "food_service_types": list(constraints["food_service_types"]),
        "eligibility_tags": list(constraints["eligibility_tags"]),
        "schedule": copy_requirement(constraints["schedule"]),
    }
    for key in ("intake_methods", "available_documents"):
        if constraints.get(key):
            need[key] = list(constraints[key])
    return [need]


def copy_requirement(value):
    if isinstance(value, dict):
        return {key: copy_requirement(item) for key, item in value.items()}
    if isinstance(value, list):
        return [copy_requirement(item) for item in value]
    return value


def json_object(value: str) -> dict:
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"LLM did not return valid JSON: {value[:500]}") from exc
    if not isinstance(parsed, dict):
        raise RuntimeError("LLM JSON output must be an object.")
    return parsed


def validated_generated_card(value: str) -> dict:
    parsed = json_object(value)
    for key in ("opening", "persona"):
        if not isinstance(parsed.get(key), str) or not parsed[key].strip():
            raise RuntimeError(f"LLM JSON output missing non-empty `{key}`.")
        parsed[key] = parsed[key].strip()
    needs = parsed.get("needs")
    if not isinstance(needs, list) or not needs:
        raise RuntimeError("LLM JSON output missing non-empty `needs` list.")
    normalized_needs = []
    for item in needs:
        if not isinstance(item, dict):
            raise RuntimeError("LLM `needs` entries must be objects.")
        need_id = item.get("need_id")
        summary = item.get("need_summary")
        if not isinstance(need_id, str) or not need_id.strip():
            raise RuntimeError("LLM `needs` entry missing non-empty `need_id`.")
        if not isinstance(summary, str) or not summary.strip():
            raise RuntimeError("LLM `needs` entry missing non-empty `need_summary`.")
        normalized_needs.append({"need_id": need_id.strip(), "need_summary": summary.strip()})
    return {
        "opening": parsed["opening"],
        "persona": parsed["persona"],
        "needs": normalized_needs,
    }


def validate_generated_needs(spec: dict, generated: dict) -> None:
    expected = ["need_1"]
    actual = [need["need_id"] for need in generated["needs"]]
    if actual != expected:
        raise RuntimeError(f"LLM need ids must match spec need ids exactly: expected={expected} actual={actual}")


def write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build food4all LLM simulated-user cards from case specs.")
    parser.add_argument("--case-specs", type=Path, default=USER_SPECS_PATH)
    parser.add_argument("--users-out", type=Path, default=USER_CARDS_PATH)
    parser.add_argument("--provider", default="openrouter")
    parser.add_argument("--model", default="openai/gpt-4.1")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--jobs", type=int, default=8)
    args = parser.parse_args()
    args.jobs = max(1, args.jobs)
    return args


if __name__ == "__main__":
    main()
