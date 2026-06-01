# Food4All

Food4All is a food-resource referral benchmark and evaluation harness built
from an Indiana 211 resource snapshot. It constructs a structured food resource
index, generates benchmark user cases, expands them into non-ideal interaction
traits, and runs LLM-agent evaluations with simulated users.

The released code is intentionally minimal: it includes the data-processing
pipeline, benchmark construction scripts, agent/tool code, and experiment
runner. It does not include paper sources, completed experiment logs, or the
real Indiana 211-derived data files.

## Repository Layout

```text
agent/              Function-calling LLM agent wrapper
benchmark_builder/  Resource filtering and benchmark case/user generation
data/               Data notes and synthetic format examples
eval/               Simulated-user evaluation runner and metrics
scripts/            Data processing scripts
tools/              Food search tool, tags, constraints, and schedule parsing
```

## Setup

Use Python 3.9 or newer.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Create `.env` from `.env.example` and set the provider keys you plan to use.

```bash
cp .env.example .env
```

For OpenRouter runs, set:

```text
OPENROUTER_API_KEY=...
```

For direct OpenAI runs, set:

```text
OPENAI_API_KEY=...
```

## Benchmark Data

The paper benchmark snapshot contains:

- 686 evaluation-ready food resources
- 50 seed cases: 25 single and 25 composite
- 300 evaluation samples: 50 seed cases x 6 interaction traits
- 1-3 acceptable resources per case

Composite cases are still one food problem. They add a firm intake/access or
document constraint on top of the core food, location, schedule, and eligibility
facts.

The public repository does not redistribute the real Indiana 211 source snapshot
or the derived benchmark files, because the records contain provider names,
locations, phone numbers, email addresses, and service details. For access to
the data used in the paper, contact Yiyang Li at `yli62@nd.edu`.

Synthetic examples of the expected formats are provided in `data/sample/`.

## Build the Benchmark

Run the full benchmark construction pipeline from the repository root:

```bash
mkdir -p data/source
# Place the source CSV at data/source/indiana211_resources_deduped.csv first.
python3 scripts/build_food_resources.py
python3 benchmark_builder/resource_filter.py
python3 benchmark_builder/build_user_specs.py --single 25 --composite 25
python3 benchmark_builder/build_user_cards.py \
  --provider openrouter \
  --model openai/gpt-4.1-mini \
  --jobs 4
python3 benchmark_builder/build_sample_specs.py
```

This writes:

```text
data/processed/food_resources.csv
data/processed/food_resources_summary.json
data/benchmark/food_resources_tagged.csv
data/benchmark/food_resources_summary.json
data/benchmark/case_specs.json
data/benchmark/user_cards.json
data/benchmark/sample_specs.json
```

`build_user_cards.py` uses an LLM to create thin simulated-user cards, so it
requires the relevant API key in `.env`.

## Run Experiments

Run a full 300-sample evaluation:

```bash
python3 eval/run_eval.py \
  --provider openrouter \
  --agent-model deepseek/deepseek-v4-flash \
  --user-model openai/gpt-4.1-mini \
  --jobs 4
```

Outputs are written to `experiments/<run-id>/`. The directory contains
conversation logs, `run.json`, and `summary.json`; it is ignored by git.

You can change `--agent-model`, `--user-model`, `--provider`, `--jobs`, and
`--case-type` for different runs.

## Data Note

Food4All was built from a point-in-time Indiana 211 resource snapshot retrieved
from the Indiana 211 resource search site. The code release documents the source
and expected formats, but does not claim redistribution rights over the full
snapshot.
