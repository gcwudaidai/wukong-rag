"""在冻结的质量评测划分上运行生产环境的 RAG 图。

这是一个刻意保持*薄*的封装：导入生产图并记录轨迹，
不改变检索或生成逻辑。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import time
import traceback
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from quality import env

env.activate()

from app.core.config import settings  # noqa: E402
from app.models.baseGraph import rag_graph  # noqa: E402
from app.service import retrieval  # noqa: E402
from quality.corpus import INTENT_NAMES  # noqa: E402

RUNS = env.QUALITY_RUNS
ANNOTATIONS = env.QUALITY_ANNOTATIONS / "qa_500.jsonl"
ROLES = ["user"]


def load_rows(split: str, limit: int | None, *, stratify_departments: bool = False) -> list[dict]:
    rows = [json.loads(line) for line in ANNOTATIONS.read_text(encoding="utf-8").splitlines() if line]
    rows = [row for row in rows if row["split"] == split]
    if limit is not None and limit < len(rows):
        buckets: dict[str, list[dict]] = defaultdict(list)
        for row in rows:
            key = (
                f"{row['intent']}|{row['department_id']}"
                if stratify_departments
                else row["intent"]
            )
            buckets[key].append(row)
        # 确定性的交叉轮询；对给定标注文件保持稳定。
        order = sorted(buckets)
        rows = []
        index = 0
        while len(rows) < limit:
            for key in order:
                bucket = buckets[key]
                if index < len(bucket) and len(rows) < limit:
                    rows.append(bucket[index])
            index += 1
            if all(index >= len(bucket) for bucket in buckets.values()):
                break
    if not rows:
        raise SystemExit(f"no rows for split={split}")
    return rows


def _ids(items: Iterable[dict], key: str = "chunk_id") -> list[str]:
    out: list[str] = []
    for item in items:
        value = item.get(key) or item.get("id")
        if value:
            out.append(str(value))
    return out


def _recall_at(gold: list[str], ids: list[str], k: int) -> float:
    if not gold:
        return 0.0
    return len(set(gold) & set(ids[:k])) / len(gold)


def _run_one(row: dict) -> dict:
    question = row["question"]
    department = row["department_id"]
    started = time.perf_counter()
    captured: dict[str, Any] = {}

    def on_context(context: str, documents):
        captured["context"] = context
        captured["documents"] = list(documents)

    result = rag_graph.run(
        question,
        department,
        top_k=settings.rag_top_k,
        roles=ROLES,
        clearance="regulation",
        on_context=on_context,
    )
    elapsed_ms = (time.perf_counter() - started) * 1000

    dense: list[dict] = []
    lexical: list[dict] = []
    try:
        dense = retrieval.dense_search(
            question, department, top_k=30, roles=ROLES, clearance="regulation"
        )
        lexical = retrieval.lexical_search(
            question, department, top_k=30, roles=ROLES, clearance="regulation"
        )
    except Exception as exc:  # 轨迹记录失败不应让该样本中断
        captured["stage_error"] = repr(exc)

    fused = retrieval.rrf_fuse(dense, lexical, limit=30)
    final_docs = result.get("documents") or captured.get("documents") or []
    context_docs = captured.get("documents") or []
    context = captured.get("context") or ""

    answer = result.get("answer") or ""
    citations = result.get("citations") or []
    gold = list(row.get("gold_chunk_ids") or [])

    recall = {}
    for name, items in (("dense", dense), ("lexical", lexical), ("fused", fused), ("final", final_docs), ("context", context_docs)):
        ids = _ids(items)
        recall[f"{name}_recall5"] = _recall_at(gold, ids, 5)
        recall[f"{name}_recall8"] = _recall_at(gold, ids, 8)
        recall[f"{name}_hit8"] = 1.0 if set(gold) & set(ids[:8]) else 0.0

    record = {
        "id": row["id"],
        "question": question,
        "reference_answer": row["reference_answer"],
        "reference_contexts": row["reference_contexts"],
        "gold_chunk_ids": gold,
        "department_id": department,
        "intent": row["intent"],
        "difficulty": row["difficulty"],
        "split": row["split"],
        "knowledge_base_id": row["knowledge_base_id"],
        "answer": answer,
        "citations": citations,
        "context": context,
        "context_documents": list(context_docs),
        "final_documents": list(final_docs),
        "context_chunk_ids": _ids(context_docs),
        "final_chunk_ids": _ids(final_docs),
        "dense_chunk_ids": _ids(dense),
        "lexical_chunk_ids": _ids(lexical),
        "fused_chunk_ids": _ids(fused),
        "recall": recall,
        "latency_ms": round(elapsed_ms, 2),
        "model": result.get("model"),
        "complexity": result.get("complexity"),
        "fallback": result.get("fallback"),
        "rewrite_count": result.get("rewrite_count", 0),
        "error": result.get("error"),
        "stage_error": captured.get("stage_error"),
        "model_available": True,
    }
    record["attribution"] = attribute(record)
    return record


def attribute(record: dict) -> str:
    """保守的首轮归因；仍需人工复核。"""
    gold = set(record["gold_chunk_ids"])
    if not gold:
        return "unanswerable"
    final = set(record["final_chunk_ids"])
    context = set(record["context_chunk_ids"])
    answer = record["answer"] or ""
    if not final:
        return "retrieval_miss"
    if not gold & final:
        return "retrieval_miss"
    if not gold & context:
        return "rank_miss"
    if not context:
        return "retrieval_miss"
    expected = record["reference_answer"]
    key = expected[:20]
    if key and key not in answer:
        return "generation_omission"
    if not record["citations"]:
        return "citation_mismatch"
    return "ok"


def _mean(values: list[float]) -> float:
    return round(sum(values) / len(values), 4) if values else 0.0


def _slice(records: list[dict], key: str) -> dict:
    groups: dict[str, list[dict]] = defaultdict(list)
    for record in records:
        groups[str(record.get(key))].append(record)
    out = {}
    for name, rows in groups.items():
        out[name] = {
            "n": len(rows),
            "recall8": _mean([r["recall"]["final_recall8"] for r in rows if r["gold_chunk_ids"]]),
            "latency_ms": _mean([r["latency_ms"] for r in rows]),
        }
    return out


def _ragas(records: list[dict]) -> tuple[list[dict], dict]:
    """使用固定版本的远程 judge 运行四个 Ragas 指标。"""
    api_key = os.environ.get("OPENAI_API_KEY") or os.environ.get("DLLM_API_KEY") or settings.openai_api_key
    base_url = os.environ.get("OPENAI_BASE_URL") or os.environ.get("DLLM_BASE_URL") or settings.openai_base_url
    if not api_key:
        return [], {"error": "no OPENAI_API_KEY/DLLM_API_KEY"}
    try:
        from langchain_huggingface import HuggingFaceEmbeddings
        from langchain_openai import ChatOpenAI
        from ragas import EvaluationDataset, SingleTurnSample, evaluate
        from ragas.embeddings import LangchainEmbeddingsWrapper
        from ragas.llms import LangchainLLMWrapper
        from ragas.metrics import AnswerRelevancy, ContextPrecision, ContextRecall, Faithfulness
    except Exception as exc:  # pragma: no cover - 环境守卫
        return [], {"error": f"ragas import failed: {exc}"}

    judge_model = os.environ.get("QUALITY_JUDGE_MODEL", settings.dllm_model)
    #运行deepseek  模型
    chat = ChatOpenAI(
        model=judge_model,
        api_key=api_key,
        base_url=base_url,
        temperature=0,
        timeout=120,
        max_retries=2,
    )
    local_embeddings = HuggingFaceEmbeddings(
        model_name=settings.embedding_model_location,
        model_kwargs={"device": "cpu"},
        encode_kwargs={"normalize_embeddings": True},
    )
    samples = []
    for record in records:
        contexts = [c["content"] if isinstance(c, dict) else str(c) for c in (record.get("context_documents") or [])]
        if not contexts:
            contexts = [record["context"]] if record["context"] else []
        samples.append(
            SingleTurnSample(
                user_input=record["question"],#问题
                retrieved_contexts=contexts,#资料
                response=record["answer"] or "（无回答）",#系统写的答案
                reference=record["reference_answer"],#标准答案
                reference_contexts=record["reference_contexts"] or None,#标准答案所在的原文切片
            )
        )
    #ragas 库自带的一个函数  打分流程
    result = evaluate(
        EvaluationDataset(samples=samples),#数据
        metrics=[Faithfulness(), AnswerRelevancy(), ContextPrecision(), ContextRecall()],#4项指标
        llm=LangchainLLMWrapper(chat),# 远程AI判定器（判分动脑用，三项半指标靠它）
        embeddings=LangchainEmbeddingsWrapper(local_embeddings),# 本地向量模型（只给答案相关性算相似度）
        experiment_name="wukong-quality", # 任务标签，方便区分批次，不影响分数
        raise_exceptions=False,# 某题批崩就跳过，不让整批失败
        show_progress=False, # 不显示进度条，纯显示设置
    )
    # 把 evaluate() 返回的结果对象，转成一张表格（pandas 的 DataFrame）。
    # 你可以想象成一张 Excel：每一行是一道題，每一列是一个指标的分数（faithfulness、answer_relevancy……）。
    # 转成表格是为了后面能按行、按列取值。
    frame = result.to_pandas()
    #先列好"我要取哪四个分数"，但加了个保险：只保留表格里真实存在的列（if c in frame.columns）。
    metric_names = [c for c in ("faithfulness", "answer_relevancy", "context_precision", "context_recall") if c in frame.columns]
    per_sample: list[dict] = []
    for index, record in enumerate(records):
        row = {metric: (None if index >= len(frame) else (None if frame.iloc[index].get(metric) is None else float(frame.iloc[index][metric]))) for metric in metric_names}
        per_sample.append({**row, "id": record["id"]})
    aggregate = {
        metric: _mean([row[metric] for row in per_sample if row[metric] is not None])
        for metric in metric_names
    }
    aggregate["judge_model"] = judge_model # 记下用哪个模型批的
    aggregate["judge_base_url"] = os.environ.get("OPENAI_BASE_URL", "") # 记下请求地址
    # per_sample —— 逐题分数 → main() 里写进 ragas_samples.jsonl，并合进 samples.jsonl
    # aggregate —— 全科平均 → main() 里写进 metrics.json 的 ragas 字段
    return per_sample, aggregate# 交回两份东西



def main() -> None:
    #造一个专门听命令行指令的小助手
    parser = argparse.ArgumentParser()
    #选择什么样的数据集
    parser.add_argument("--split", choices=["dev", "test"], default="dev")
    #数量多少
    parser.add_argument("--limit", type=int, default=10)
    #抽题时要不要"撒得均匀点"？勾上就保证每个部门、每种题型都抽到，不会抽出来清一色全是同一类。
    parser.add_argument(
        "--stratify-departments",
        action="store_true",
        help="按意图和部门交叉轮询，而不是仅按意图",
    )
    parser.add_argument("--ragas", action="store_true", help="额外运行四个 Ragas 指标")
    #名称
    parser.add_argument("--run-name", default=None)
    # 就是把这些选项收进来
    args = parser.parse_args()
    #确认安全 隔离
    env.assert_isolated(settings)
    #从题库里按你的要求把题抽出来。
    records = load_rows(
        args.split,
        args.limit,
        stratify_departments=args.stratify_departments,
    )
    run_name = args.run_name or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = RUNS / run_name
    out.mkdir(parents=True, exist_ok=True)

    results: list[dict] = []
    for index, row in enumerate(records, start=1):
        print(f"[{index}/{len(records)}] {row['id']} {row['question'][:36]}")
        try:
            record = _run_one(row)
        except Exception:
            record = {**row, "answer": "", "error": traceback.format_exc(limit=4), "latency_ms": 0, "recall": {}}
        results.append(record)
        with (out / "samples.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")

    metric_rows, ragas_aggregate = ([], {"error": "not requested"})
    if args.ragas:
        metric_rows, ragas_aggregate = _ragas(results)
        #把分数并进每题记录
        for record, metrics in zip(results, metric_rows):
            record["ragas"] = {k: v for k, v in metrics.items() if k != "id"}
    #有标准答案的题
    answerable = [r for r in results if r["gold_chunk_ids"]]
    #一堆统计
    aggregate = {
        "run": run_name,
        "split": args.split,
        "n": len(results),
        "n_answerable": len(answerable),
        "n_unanswerable": len(results) - len(answerable),
        "recall": {
            f"{stage}_recall8": _mean([r["recall"].get(f"{stage}_recall8", 0) for r in answerable])
            for stage in ("dense", "lexical", "fused", "final", "context")
        },
        "recall5": {
            f"{stage}_recall5": _mean([r["recall"].get(f"{stage}_recall5", 0) for r in answerable])
            for stage in ("dense", "lexical", "fused", "final", "context")
        },
        "hit8": {
            f"{stage}_hit8": _mean([r["recall"].get(f"{stage}_hit8", 0) for r in answerable])
            for stage in ("dense", "lexical", "fused", "final", "context")
        },
        "latency_ms": {
            "p50": _percentile([r["latency_ms"] for r in results], 50),
            "p95": _percentile([r["latency_ms"] for r in results], 95),
            "p99": _percentile([r["latency_ms"] for r in results], 99),
        },
        "by_intent": _slice(results, "intent"),
        "by_department": _slice(results, "department_id"),
        "by_difficulty": _slice(results, "difficulty"),
        "attribution": dict(sorted(_count_attribution(results).items())),
        "ragas": ragas_aggregate,
        "dataset_sha256": hashlib.sha256(ANNOTATIONS.read_bytes()).hexdigest(),
        "config": {
            "postgres_db": settings.postgres_db,
            "milvus_collection": settings.milvus_collection,
            "top_k": settings.rag_top_k,
            "rrf_k": settings.retrieval_rrf_k,
            "rerank_enabled": settings.rerank_enabled,
            "rerank_top_n": settings.rerank_top_n,
            "embedding_model": settings.embedding_model,
        },
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    # 总账
    (out / "metrics.json").write_text(json.dumps(aggregate, ensure_ascii=False, indent=2), encoding="utf-8")
    # 每题明细（重写，这次带 ragas）
    (out / "samples.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in results), encoding="utf-8"
    )
    # ragas 逐题分数
    (out / "ragas_samples.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in metric_rows), encoding="utf-8"
    )
    # 配置
    (out / "config.json").write_text(json.dumps(aggregate["config"], ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: aggregate[k] for k in ("n", "recall", "latency_ms", "attribution", "ragas")}, ensure_ascii=False, indent=2))
    print(f"artifacts: {out}")


def _percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round((p / 100) * (len(ordered) - 1)))))
    return round(float(ordered[index]), 2)


def _count_attribution(records: list[dict]) -> dict[str, int]:
    counts: dict[str, int] = defaultdict(int)
    for record in records:
        counts[record.get("attribution") or "unknown"] += 1
    return counts


if __name__ == "__main__":
    main()
