from __future__ import annotations

import argparse
import json
from pathlib import Path

from baselines.heuristic import run_heuristic
from eval.scorer import score_run
from eval.tools import list_incidents

RESULTS_DIR = Path(__file__).resolve().parent.parent / "results"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="baseline_b1.json")
    args = parser.parse_args()

    predictions = [run_heuristic(incident_id) for incident_id in list_incidents()]
    result = score_run(predictions)

    RESULTS_DIR.mkdir(exist_ok=True)
    out_path = RESULTS_DIR / args.out
    out_path.write_text(json.dumps(result, indent=2))

    s = result["summary"]
    print("B1 deploy correlation heuristic")
    print(f"top1={s['top1_accuracy']:.2f}  top3={s['top3_accuracy']:.2f}  mrr={s['mrr']:.2f}")
    print(f"overconfident={s['overconfidence_rate']:.2f}  underconfident={s['underconfidence_rate']:.2f}")
    print()
    print(f"{'incident':<38} {'difficulty':<24} {'expected':<14} {'predicted':<14} {'ok':>4}")
    for r in result["rows"]:
        expected = "ABSTAIN" if r["expected_abstain"] else (r["expected_root"] or "")
        predicted = "ABSTAIN" if r["abstained"] else (r["predicted"] or "")
        mark = "OK" if r["correct_top1"] else "X"
        print(f"{r['incident_id']:<38} {r['difficulty']:<24} {expected:<14} {predicted:<14} {mark:>4}")
    print(f"\nwritten to {out_path}")


if __name__ == "__main__":
    main()
