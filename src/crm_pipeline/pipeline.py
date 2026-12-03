"""End-to-end pipeline: generate → ingest → transform → report."""

from __future__ import annotations

import argparse
import shutil
import time

from . import DATA_DIR, RAW_DIR, WAREHOUSE_PATH
from .generate import write_batches
from .ingest import ingest_all
from .transform import transform
from .anomalies import run_anomaly_detection, anomaly_summary


def run(seed: int = 7, skip_generate: bool = False) -> None:
    t0 = time.time()

    if not skip_generate:
        print("Step 1/3  Generating synthetic CRM data …")
        write_batches(seed=seed)
    else:
        print("Step 1/3  Skipped generation (using existing data)")

    # remove stale warehouse so transforms are clean
    if WAREHOUSE_PATH.exists():
        WAREHOUSE_PATH.unlink()

    print("Step 2/3  Ingesting raw batches …")
    for batch, counts in ingest_all().items():
        total = sum(counts.values())
        print(f"          {batch}: {total} rows loaded")

    print("Step 3/4  Transforming → staging → marts …")
    dq = transform()
    print()
    for r in dq:
        mark = "✓" if r["status"] == "PASS" else ("⚠" if r["status"] == "WARN" else "✗")
        print(f"  {mark} [{r['status']:4s}] {r['check']}: {r['detail']}")

    fails = sum(1 for r in dq if r["status"] == "FAIL")

    print("\nStep 4/4  Running anomaly detection …")
    anomalies = run_anomaly_detection()
    summary = anomaly_summary(anomalies)
    print(f"  Found {summary['total']} anomalies: "
          f"{summary['CRITICAL']} critical, {summary['WARNING']} warnings, {summary['INFO']} info")

    elapsed = round(time.time() - t0, 1)
    print(f"\nPipeline finished in {elapsed}s — {'ALL CHECKS PASSED' if fails == 0 else f'{fails} CHECK(S) FAILED'}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--skip-generate", action="store_true")
    args = ap.parse_args()
    run(seed=args.seed, skip_generate=args.skip_generate)


if __name__ == "__main__":
    main()
