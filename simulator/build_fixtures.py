from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from simulator.generator import generate_incident  # noqa: E402

INCIDENTS_DIR = Path(__file__).parent / "incidents"
FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures"


def main() -> None:
    spec_paths = sorted(INCIDENTS_DIR.glob("*.yaml"))
    if not spec_paths:
        raise SystemExit(f"no incident specs found in {INCIDENTS_DIR}")

    print(f"{'incident':<40} {'logs':>7} {'alerts':>7} {'traces':>7} {'metrics':>8}")
    for spec_path in spec_paths:
        incident_id = spec_path.stem
        out_dir = FIXTURES_DIR / incident_id
        stats = generate_incident(spec_path, out_dir)
        print(
            f"{stats['incident_id']:<40} {stats['log_lines']:>7} "
            f"{stats['alerts']:>7} {stats['traces']:>7} {stats['metrics_rows']:>8}"
        )


if __name__ == "__main__":
    main()
