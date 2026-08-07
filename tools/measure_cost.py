"""Measure one run's token cost without spending anything.

Every LLM call in this codebase funnels through OpenAIClient._structured_response.
This tool replaces that funnel: it counts the tokens of the prompt the pipeline
actually assembled, then returns a stand-in response built from cached model
output so the following stages keep assembling realistic prompts. No API request
is ever made, and cache writes are disabled so the real cache is never touched.

Usage:
    python tools/measure_cost.py                       # 3 companies, standard depth
    python tools/measure_cost.py --rounds 5 --competitors 4 --clusters 3
    python tools/measure_cost.py --companies "NVIDIA,TSMC" --json calls.json

Input-token counts are exact (real assembled prompts). Output-token counts come
from cached model output of the same schema, so they are representative in size
rather than identical to a fresh generation. Re-run after editing a prompt to see
the cost delta immediately.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
os.chdir(REPO)
os.environ.setdefault("ROUND_SIM_PARALLEL", "0")
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

try:
    import tiktoken
except ImportError:
    raise SystemExit("pip install tiktoken")

from app.core.schemas import AgentRoundMove, RoundFinalSynthesis, RoundMarketAssessment
from app.services.openai_client import OpenAIClient
from app.utils.file_utils import model_to_dict

ENC = tiktoken.get_encoding("o200k_base")
CACHE = REPO / "cache"
CALLS: list[dict] = []

# Web search billing (verify against your invoice — these are list rates):
# a per-call fee, plus retrieved search content billed as input tokens.
SEARCH_CONTENT_TOKENS = 8_000
SEARCH_FEE_LOW = 0.010   # $10 / 1K calls (standard)
SEARCH_FEE_HIGH = 0.025  # $25 / 1K calls (preview, non-reasoning)

# Where a stand-in response of each schema can be found in the cache.
CACHE_SOURCE = {
    "macro_context": ("macro_contexts", None),
    "behavior_framework": ("behavior_frameworks", None),
    "company_profile": ("company_profiles", None),
    "event_context": ("event_contexts", None),
    "simulation_response": ("simulations", None),
    "consensus_simulation": ("consensus_simulations", None),
    "multi_company_comparison": ("comparisons", None),
    "interaction_graph": ("interaction_graphs", "nodes"),
    "scenario_branches": ("scenario_branches", "base_case"),
    "company_categorization": ("classifications", "classifications"),
    "competitor_links": ("classifications", "competitors"),
    "ecosystem_clusters": ("classifications", "clusters"),
}
# Layers whose own cache may be empty still exist inside a saved run's bundle.
BUNDLE_FALLBACK = {
    "macro_context": "macro_context",
    "behavior_framework": "behavior_framework",
    "company_profile": "company_profile",
    "event_context": "event_context",
}


def count(text: str) -> int:
    return len(ENC.encode(text))


def newest_payload(folder: str, must_have: str | None = None) -> dict | None:
    directory = CACHE / folder
    if not directory.exists():
        return None
    for path in sorted(directory.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        payload = data.get("payload", data)
        if isinstance(payload, dict) and (not must_have or must_have in payload):
            return payload
    return None


def bundle_layer(name: str) -> dict | None:
    sessions = sorted(
        (REPO / "outputs" / "sessions").glob("*/t*.json"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    for path in sessions:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for entry in data.get("company_results") or []:
            layer = (entry.get("context_bundle") or {}).get(name)
            if isinstance(layer, dict):
                return layer
    return None


_ROUND_SIM = newest_payload("round_simulations", must_have="rounds") or {}
_ROUNDS = _ROUND_SIM.get("rounds") or []


def sample_move() -> AgentRoundMove:
    for rnd in _ROUNDS:
        for action in rnd.get("actions") or []:
            return AgentRoundMove(
                actor=action.get("actor", "Actor"),
                action=action.get("action", "move"),
                rationale=action.get("rationale", "reason"),
                public_signal=action.get("public_signal", "signal"),
                affects=action.get("affects", []),
                internal_moves=action.get("internal_moves", []),
                public_messages=action.get("public_messages", []),
                confidence=0.6,
            )
    raise SystemExit("No cached round actions available; run a simulation first.")


def sample_assessment() -> RoundMarketAssessment:
    for rnd in _ROUNDS:
        if rnd.get("market_effects"):
            return RoundMarketAssessment(
                title=rnd.get("title", "round"),
                market_effects=rnd.get("market_effects", []),
                updated_bottlenecks=rnd.get("updated_bottlenecks", []),
            )
    raise SystemExit("No cached market effects available.")


def sample_final() -> RoundFinalSynthesis:
    return RoundFinalSynthesis(
        headline=_ROUND_SIM.get("headline", "done"),
        final_market_state=_ROUND_SIM.get("final_market_state", "state"),
        actor_outlooks=_ROUND_SIM.get("actor_outlooks", []),
        winners=_ROUND_SIM.get("winners", []),
        losers_or_pressured_parties=_ROUND_SIM.get("losers_or_pressured_parties", []),
        watch_items=_ROUND_SIM.get("watch_items", []),
        unknowns=_ROUND_SIM.get("unknowns", []),
        confidence=_ROUND_SIM.get("confidence", 0.6),
    )


def fake_structured_response(
    self,
    model,
    schema_model,
    schema_name,
    messages,
    tools,
    monitor_callback=None,
    stream_api_output=True,
    completion_label=None,
    cancel_event=None,
):
    prompt_tokens = count("\n".join(str(m.get("content", "")) for m in messages))

    if schema_name == "agent_round_move":
        result = sample_move()
    elif schema_name in {"round_market_assessment", "round_shock_assessment"}:
        result = sample_assessment()
    elif schema_name == "round_final_synthesis":
        result = sample_final()
    else:
        folder, key = CACHE_SOURCE.get(schema_name, (None, None))
        payload = newest_payload(folder, key) if folder else None
        if payload is None and schema_name in BUNDLE_FALLBACK:
            payload = bundle_layer(BUNDLE_FALLBACK[schema_name])
        if payload is None:
            raise SystemExit(f"No cached sample for schema '{schema_name}'.")
        result = schema_model.model_validate(payload)

    CALLS.append(
        {
            "stage": schema_name,
            "model": model,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": count(json.dumps(model_to_dict(result), ensure_ascii=False)),
            "websearch": bool(tools),
        }
    )
    return result


def install_patches() -> None:
    import app.core.controller as controller
    import app.utils.file_utils as file_utils

    OpenAIClient._structured_response = fake_structured_response
    # Stand-in payloads must never land in the real cache under a wrong key.
    file_utils.write_cache = lambda *a, **k: None
    controller.write_cache = lambda *a, **k: None


def report(calls: list[dict], tiers: list[tuple[str, float, float]]) -> None:
    total_in = sum(c["prompt_tokens"] for c in calls)
    total_out = sum(c["completion_tokens"] for c in calls)
    searches = sum(1 for c in calls if c["websearch"])
    print(
        f"calls {len(calls)} | input {total_in:,} | output {total_out:,} | "
        f"total {total_in + total_out:,} tokens | web searches {searches}"
    )
    print(f"input:output = {total_in / max(1, total_out):.1f} : 1\n")

    agg: dict[str, dict[str, int]] = {}
    for call in calls:
        row = agg.setdefault(call["stage"], {"n": 0, "in": 0, "out": 0})
        row["n"] += 1
        row["in"] += call["prompt_tokens"]
        row["out"] += call["completion_tokens"]
    print(f"{'stage':<26}{'calls':>6}{'input':>10}{'output':>9}{'share':>8}")
    for stage, row in sorted(agg.items(), key=lambda kv: -(kv[1]["in"] + kv[1]["out"])):
        share = (row["in"] + row["out"]) / max(1, total_in + total_out) * 100
        print(f"{stage:<26}{row['n']:>6}{row['in']:>10,}{row['out']:>9,}{share:>7.1f}%")

    # A web search is billed twice: a per-call fee AND the retrieved content,
    # which OpenAI bills as a fixed 8k input-token block per search. Leaving the
    # content out understates a research-heavy run badly.
    search_tokens = searches * SEARCH_CONTENT_TOKENS
    print(
        f"\nweb search adds {search_tokens:,} billed input tokens "
        f"({SEARCH_CONTENT_TOKENS:,}/search) plus "
        f"${searches * SEARCH_FEE_LOW:.2f}-${searches * SEARCH_FEE_HIGH:.2f} in call fees"
    )
    print(f"\n{'tier':<16}{'$/1M in':>9}{'$/1M out':>10}{'tokens':>10}{'+search':>17}")
    for name, price_in, price_out in tiers:
        token_cost = (total_in + search_tokens) / 1e6 * price_in + total_out / 1e6 * price_out
        low = token_cost + searches * SEARCH_FEE_LOW
        high = token_cost + searches * SEARCH_FEE_HIGH
        span = f"${low:.2f} - ${high:.2f}"
        print(f"{name:<16}{price_in:>9.2f}{price_out:>10.2f}{'$' + format(token_cost, '.3f'):>10}{span:>17}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--companies", default="NVIDIA,SK hynix,Samsung Electronics")
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--competitors", type=int, default=2)
    parser.add_argument("--clusters", type=int, default=1)
    parser.add_argument("--event", default=(
        "HBM supply shortage worsens while AI GPU demand from cloud providers remains strong."
    ))
    parser.add_argument("--json", default="", help="also write the raw per-call log here")
    args = parser.parse_args()

    install_patches()
    from app.core.controller import AppController

    AppController().run_multi_company_comparison(
        company_names=[name.strip() for name in args.companies.split(",") if name.strip()],
        event=args.event,
        mode="fast",
        language="default",
        bypass_cache=True,  # force every stage to assemble its prompt
        round_count=args.rounds,
        competitor_link_max=args.competitors,
        ecosystem_cluster_max=args.clusters,
        stream_api_output=False,
    )
    tiers = [("low (mini)", 0.15, 0.60), ("mid", 1.25, 10.00), ("high", 3.00, 15.00)]
    report(CALLS, tiers)
    if args.json:
        Path(args.json).write_text(json.dumps(CALLS, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"\nper-call log -> {args.json}")


if __name__ == "__main__":
    main()
