from __future__ import annotations

import argparse
import json
from pathlib import Path

from agent import llm_client
from agent.orchestrator import diagnose, to_prediction
from baselines.naive_prompt import run_naive
from eval.scorer import score_run
from eval.tools import list_incidents

RESULTS_DIR = Path(__file__).resolve().parent.parent / "results"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--system", choices=["b0", "cascade"], required=True)
    parser.add_argument("--out", default=None)
    parser.add_argument("--model-heavy", default=llm_client.MODEL_HEAVY)
    parser.add_argument("--model-light", default=llm_client.MODEL_LIGHT)
    parser.add_argument(
        "--incidents",
        nargs="+",
        default=None,
        help="run only these incident ids instead of the full corpus, useful to score "
        "a partial, honestly labeled subset when a full sweep is not yet available",
    )
    args = parser.parse_args()

    incidents = args.incidents or list_incidents()
    predictions = []
    decisions = {}

    for incident_id in incidents:
        print(f"running {args.system} on {incident_id}", flush=True)
        if args.system == "b0":
            predictions.append(run_naive(incident_id, args.model_heavy))
        else:
            decision = diagnose(incident_id, args.model_heavy, args.model_light)
            decisions[incident_id] = decision
            predictions.append(to_prediction(decision))

    result = score_run(predictions)

    RESULTS_DIR.mkdir(exist_ok=True)
    out_name = args.out or f"{args.system}.json"
    (RESULTS_DIR / out_name).write_text(json.dumps(result, indent=2))
    if decisions:
        (RESULTS_DIR / f"{args.system}_decisions.json").write_text(json.dumps(decisions, indent=2, default=str))

    s = result["summary"]
    print(f"\n{args.system}")
    print(f"top1={s['top1_accuracy']:.2f}  top3={s['top3_accuracy']:.2f}  mrr={s['mrr']:.2f}")
    print(f"overconfident={s['overconfidence_rate']:.2f}  underconfident={s['underconfidence_rate']:.2f}")
    for r in result["rows"]:
        expected = "ABSTAIN" if r["expected_abstain"] else (r["expected_root"] or "")
        predicted = "ABSTAIN" if r["abstained"] else (r["predicted"] or "")
        mark = "OK" if r["correct_top1"] else "X"
        print(f"{r['incident_id']:<38} {expected:<18} {predicted:<18} {mark:>4}")


if __name__ == "__main__":
    main()
