from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from benchmark_builder.traits import TRAIT_GROUPS


CASE_SPECS_PATH = Path("data/benchmark/case_specs.json")
SAMPLE_SPECS_PATH = Path("data/benchmark/sample_specs.json")


def main() -> None:
    args = parse_args()
    case_specs = json.loads(args.case_specs.read_text(encoding="utf-8"))
    samples = build_sample_specs(case_specs)
    write_json(args.samples_out, samples)
    print(f"Wrote {args.samples_out}")


def build_sample_specs(case_specs: list[dict]) -> list[dict]:
    samples = []
    for spec in case_specs:
        for trait in TRAIT_GROUPS:
            samples.append(
                {
                    "sample_id": f"{spec['case_id']}__{trait}",
                    "case_id": spec["case_id"],
                    "case_type": spec.get("case_type"),
                    "difficulty": spec.get("difficulty"),
                    "difficulty_factors": list(spec.get("difficulty_factors") or []),
                    "trait": trait,
                    "traits": [trait],
                }
            )
    return samples


def write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Expand food4all seed cases into trait-specific eval samples.")
    parser.add_argument("--case-specs", type=Path, default=CASE_SPECS_PATH)
    parser.add_argument("--samples-out", type=Path, default=SAMPLE_SPECS_PATH)
    return parser.parse_args()


if __name__ == "__main__":
    main()
