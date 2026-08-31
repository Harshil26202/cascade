from __future__ import annotations

import math
import random

from simulator.models import ServiceSpec

BUCKET_S = 10


def _lognormal_params(p50: float, p99: float) -> tuple[float, float]:
    mu = math.log(max(p50, 1.0))
    sigma = max((math.log(max(p99, p50 + 1.0)) - mu) / 2.326, 0.05)
    return mu, sigma


def _fault_strength(t_s: int, fault: dict, rng: random.Random, mask_cache: dict) -> float:
    t0 = fault["t0_s"]
    if t_s < t0:
        return 0.0
    recover_s = fault.get("recover_s")
    if recover_s is not None and t_s > t0 + recover_s:
        return 0.0

    mode = fault["mode"]
    if mode == "step":
        return 1.0
    if mode == "ramp":
        ramp_s = fault.get("ramp_s", 0)
        return 1.0 if ramp_s <= 0 else min(1.0, (t_s - t0) / ramp_s)
    if mode == "intermittent":
        key = t_s
        if key not in mask_cache:
            mask_cache[key] = 1.0 if rng.random() < 0.55 else 0.0
        return mask_cache[key]
    return 1.0


def simulate_window(
    services: dict[str, ServiceSpec],
    order: list[str],
    fault: dict,
    seed: int,
    window_s: int,
) -> dict[str, list[dict]]:
    """Bucketed per service metrics. `order` must list callees before callers."""
    rng = random.Random(seed)
    targets = set(fault.get("targets") or [fault["target"]])
    buckets = list(range(0, window_s, BUCKET_S))
    results: dict[str, list[dict]] = {name: [] for name in services}
    intermittent_masks: dict[str, dict] = {name: {} for name in targets}

    for t in buckets:
        for name in order:
            svc = services[name]
            strength = 0.0
            if name in targets:
                strength = _fault_strength(t, fault, rng, intermittent_masks[name])

            own_error = svc.error_rate + strength * (
                fault.get("error_rate_target", svc.error_rate) - svc.error_rate
            )
            own_error = max(0.0, min(0.98, own_error + rng.uniform(-0.0005, 0.0005)))

            lat_mult = 1.0 + strength * (fault.get("latency_mult", 1.0) - 1.0)
            mu, sigma = _lognormal_params(svc.p50_ms * lat_mult, svc.p99_ms * lat_mult)
            own_p50 = math.exp(mu)
            own_p99 = math.exp(mu + 2.326 * sigma)

            child_worst_p50 = 0.0
            child_worst_p99 = 0.0
            child_fail_total = 0.0
            for child in svc.calls:
                child_now = results[child][-1]
                child_p50 = child_now["latency_p50_ms"]
                child_p99 = child_now["latency_p99_ms"]
                child_err = child_now["error_rate"]

                if child_p99 > svc.timeout_ms:
                    timeout_prob = 1.0
                elif child_p50 > svc.timeout_ms * 0.6:
                    timeout_prob = 0.15
                else:
                    timeout_prob = 0.0
                fail_prob = max(0.0, min(0.99, child_err + timeout_prob - child_err * timeout_prob))

                call_p50, call_p99 = child_p50, child_p99
                if fail_prob > 0.02 and svc.max_retries > 0:
                    expected_retries = fail_prob * svc.max_retries
                    call_p50 += expected_retries * (child_p50 + svc.backoff_ms)
                    call_p99 += expected_retries * (child_p99 + svc.backoff_ms)

                final_fail_prob = fail_prob ** (svc.max_retries + 1)
                child_worst_p50 = max(child_worst_p50, call_p50)
                child_worst_p99 = max(child_worst_p99, call_p99)
                child_fail_total += final_fail_prob

            latency_p50 = own_p50 + child_worst_p50
            latency_p99 = own_p99 + child_worst_p99
            error_rate = max(0.0, min(0.98, own_error + child_fail_total))
            rps = max(1.0, svc.rps * (1.0 - 0.4 * strength) + rng.uniform(-3, 3))

            results[name].append(
                {
                    "t_s": t,
                    "latency_p50_ms": round(latency_p50, 1),
                    "latency_p99_ms": round(latency_p99, 1),
                    "error_rate": round(error_rate, 4),
                    "rps": round(rps, 1),
                    "fault_active": round(strength, 3),
                }
            )

    return results
