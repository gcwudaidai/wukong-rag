"""本地质量门禁（对 CI 友好，不依赖 Git）。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

METRICS = ("faithfulness", "answer_relevancy", "context_precision", "context_recall")
RECALLS = ("dense_recall8", "lexical_recall8", "fused_recall8", "final_recall8", "context_recall8")


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def check(baseline: dict, candidate: dict, tolerance: float) -> list[str]:
    failures: list[str] = []
    if baseline.get("dataset_sha256") != candidate.get("dataset_sha256"):
        failures.append("dataset sha256 changed; rerun baseline or pass --allow-data-change")
    if candidate.get("n", 0) < baseline.get("n", 0):
        failures.append(f"candidate n={candidate.get('n')} < baseline n={baseline.get('n')}")
    for key in RECALLS:
        old = float((baseline.get("recall") or {}).get(key, 0))
        new = float((candidate.get("recall") or {}).get(key, 0))
        if new < old - tolerance:
            failures.append(f"{key}: {new:.4f} < {old:.4f} - {tolerance:.4f}")
    for key in METRICS:
        old_value = (baseline.get("ragas") or {}).get(key)
        new_value = (candidate.get("ragas") or {}).get(key)
        if old_value is None or new_value is None:
            continue
        if float(new_value) < float(old_value) - tolerance:
            failures.append(f"ragas.{key}: {float(new_value):.4f} < {float(old_value):.4f} - {tolerance:.4f}")
    return failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--tolerance", type=float, default=0.02)
    parser.add_argument("--allow-data-change", action="store_true")
    args = parser.parse_args(argv)

    baseline = _load(args.baseline)
    candidate = _load(args.candidate)
    if args.allow_data_change:
        baseline["dataset_sha256"] = candidate.get("dataset_sha256")
    failures = check(baseline, candidate, args.tolerance)
    if failures:
        print("QUALITY GATE FAILED")
        for item in failures:
            print(f"- {item}")
        return 1
    print("QUALITY GATE PASSED")
    print(json.dumps({"baseline": baseline.get("run"), "candidate": candidate.get("run"), "tolerance": args.tolerance}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
