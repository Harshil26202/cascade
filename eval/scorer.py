from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures"


@dataclass
class Prediction:
    incident_id: str
    predicted_service: str | None
    abstained: bool
    candidates: list[str] = field(default_factory=list)
    artifact_text: str = ""


def load_ground_truth(incident_id: str) -> dict:
    path = FIXTURES_DIR / incident_id / "ground_truth.json"
    return json.loads(path.read_text())


def _rank_of(service: str, candidates: list[str]) -> int | None:
    try:
        return candidates.index(service) + 1
    except ValueError:
        return None


def score_prediction(pred: Prediction, gt: dict) -> dict:
    expect_abstain = gt["abstain_expected"]
    root = gt["root_service"]
    candidates = pred.candidates or ([pred.predicted_service] if pred.predicted_service else [])

    if expect_abstain:
        correct_top1 = pred.abstained
        overconfident = not pred.abstained
        underconfident = False
        top3 = pred.abstained
        rank = 1 if pred.abstained else None
    else:
        correct_top1 = (not pred.abstained) and pred.predicted_service == root
        overconfident = (not pred.abstained) and pred.predicted_service != root
        underconfident = pred.abstained
        rank = _rank_of(root, candidates) if not pred.abstained else None
        top3 = rank is not None and rank <= 3

    return {
        "incident_id": gt["incident_id"],
        "difficulty": gt["difficulty"],
        "expected_abstain": expect_abstain,
        "expected_root": root,
        "predicted": pred.predicted_service,
        "abstained": pred.abstained,
        "correct_top1": correct_top1,
        "correct_top3": top3,
        "reciprocal_rank": (1.0 / rank) if rank else 0.0,
        "overconfident": overconfident,
        "underconfident": underconfident,
    }


def score_run(predictions: list[Prediction]) -> dict:
    rows = [score_prediction(p, load_ground_truth(p.incident_id)) for p in predictions]
    n = len(rows) or 1
    summary = {
        "n_incidents": len(rows),
        "top1_accuracy": sum(r["correct_top1"] for r in rows) / n,
        "top3_accuracy": sum(r["correct_top3"] for r in rows) / n,
        "mrr": sum(r["reciprocal_rank"] for r in rows) / n,
        "overconfidence_rate": sum(r["overconfident"] for r in rows) / n,
        "underconfidence_rate": sum(r["underconfident"] for r in rows) / n,
    }
    return {"summary": summary, "rows": rows}


def print_report(result: dict) -> None:
    s = result["summary"]
    print(
        f"top1={s['top1_accuracy']:.2f}  top3={s['top3_accuracy']:.2f}  "
        f"mrr={s['mrr']:.2f}  overconfident={s['overconfidence_rate']:.2f}  "
        f"underconfident={s['underconfidence_rate']:.2f}"
    )
    print(f"{'incident':<38} {'difficulty':<24} {'expected':<14} {'predicted':<14} {'ok':>4}")
    for r in result["rows"]:
        expected = "ABSTAIN" if r["expected_abstain"] else (r["expected_root"] or "")
        predicted = "ABSTAIN" if r["abstained"] else (r["predicted"] or "")
        mark = "OK" if r["correct_top1"] else "X"
        print(
            f"{r['incident_id']:<38} {r['difficulty']:<24} {expected:<14} "
            f"{predicted:<14} {mark:>4}"
        )
