"""Generate configs/demand_kaggle_sample.json from Kaggle's Traffic Prediction Dataset.

Source dataset: fedesoriano/traffic-prediction-dataset (traffic.csv)
Reference peak hour: 2017-06-13 18:00:00
Observed raw hourly counts: Junction 1 = 119, Junction 2 = 41, Junction 3 = 112, Junction 4 = 19.
Because raw sensor counts reflect single-detector volume (~7-120 vph), arterial flows are
scaled by 7x (833, 784, 287, 133 vph) to test saturation while preserving empirical ratios.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

DEFAULT_RAW_COUNTS = {1: 119, 2: 41, 3: 112, 4: 19}
DEFAULT_TIMESTAMP = "2017-06-13 18:00:00"
SCALE_FACTOR = 7


def build_demand(counts: dict[int, int], scale: int = SCALE_FACTOR) -> dict:
    return {
        "od": [
            {"origin": "L:W0-I00", "destination": "L:I01-E0", "rate_vph": counts[1] * scale},
            {"origin": "L:E0-I01", "destination": "L:I00-W0", "rate_vph": counts[3] * scale},
            {"origin": "L:W1-I10", "destination": "L:I11-E1", "rate_vph": counts[2] * scale},
            {"origin": "L:E1-I11", "destination": "L:I10-W1", "rate_vph": counts[4] * scale},
            {"origin": "L:W0-I00", "destination": "L:I11-E1", "rate_vph": 210},
            {"origin": "L:N0-I00", "destination": "L:I10-S0", "rate_vph": 140},
            {"origin": "L:N1-I01", "destination": "L:I11-S1", "rate_vph": 140},
            {"origin": "L:S0-I10", "destination": "L:I00-N0", "rate_vph": 140},
            {"origin": "L:S1-I11", "destination": "L:I01-N1", "rate_vph": 140},
        ]
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Build demand_kaggle_sample.json.")
    parser.add_argument("--traffic-csv", default=None, help="Optional path to Kaggle traffic.csv")
    parser.add_argument("--timestamp", default=DEFAULT_TIMESTAMP)
    parser.add_argument("--scale", type=int, default=SCALE_FACTOR)
    parser.add_argument("--out", default="configs/demand_kaggle_sample.json")
    args = parser.parse_args()

    counts = dict(DEFAULT_RAW_COUNTS)
    if args.traffic_csv:
        counts = {}
        with Path(args.traffic_csv).open("r", encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                if row["DateTime"] == args.timestamp:
                    counts[int(row["Junction"])] = int(row["Vehicles"])
        if len(counts) != 4:
            raise ValueError(f"Expected 4 junctions at {args.timestamp}, found {counts}")

    payload = build_demand(counts, scale=args.scale)
    Path(args.out).write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
