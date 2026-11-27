"""把历史评测运行按当前评分公式重算，并回填分项字段。

用途：
- 旧版本只存了 score（0.6×覆盖 + 0.4×相似），没有 keywordCoverage/answerMatch/textSimilarity；
- 本脚本保留原答案、召回、引用、耗时，只重算分数、通过状态和运行汇总；
- 可重复执行，结果幂等。

运行：
    E:\\miniconda3\\envs\\wukong-rag20\\python.exe scripts\\recalc_eval_scores.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.datas.mongo import get_eval_runs  # noqa: E402
from app.service.eval_service import (  # noqa: E402
    PASS_SCORE,
    _metrics,
    _score_components,
)


def main() -> None:
    runs = get_eval_runs()
    changed = 0
    skipped = 0
    for row in runs.find({}):
        run_id = str(row.get("_id"))
        status = str(row.get("status") or "")
        if status in {"running", "stopping"}:
            print(f"SKIP {run_id} status={status}（运行中的记录不覆盖）")
            skipped += 1
            continue
        old_results = list(row.get("results") or [])
        if not old_results:
            print(f"SKIP {run_id} 没有逐题结果")
            skipped += 1
            continue

        new_results = []
        for item in old_results:
            updated = dict(item)
            expected = str(updated.get("expected") or "")
            answer = str(updated.get("answer") or "")
            coverage, answer_match, similarity, score, _ = _score_components(expected, answer)
            updated["score"] = score
            updated["passed"] = score >= PASS_SCORE
            updated["keywordCoverage"] = round(coverage, 4)
            updated["answerMatch"] = answer_match
            updated["textSimilarity"] = round(similarity, 4)
            updated.setdefault("latencyMs", 0)
            updated.setdefault("recall", False)
            updated.setdefault("citationOk", False)
            new_results.append(updated)

        metrics = _metrics(new_results)
        runs.update_one(
            {"_id": row["_id"]},
            {
                "$set": {
                    "results": new_results,
                    "passed": metrics["passed"],
                    "avg_score": metrics["avg_score"],
                    "recall_rate": metrics["recall_rate"],
                    "citation_rate": metrics["citation_rate"],
                    "avg_latency_ms": metrics["avg_latency_ms"],
                    "processed": len(new_results),
                    "score_version": "v2",
                }
            },
        )
        changed += 1
        print(
            f"OK {run_id} {status} {len(new_results)} 题 "
            f"avg {float(row.get('avg_score') or 0):.4f} -> {metrics['avg_score']:.4f}"
        )

    print(f"done: changed={changed}, skipped={skipped}, total={changed + skipped}")


if __name__ == "__main__":
    main()
