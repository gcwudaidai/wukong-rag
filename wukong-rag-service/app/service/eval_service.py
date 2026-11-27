"""评测集与评测运行：MongoDB 存储，逐题调用 RAG 问答图打分。"""
from __future__ import annotations
"""
【建评测集】create_dataset → 空集子
【加题】    add_case（问题 + 期望答案）→ 一道道塞进 cases 数组
【跑】      start_run：
              ① 存一条 running 记录
              ② 后台线程抢锁 → 逐题 rag_graph.run → 每题打分
              ③ 汇总：通过数/平均分/召回率/引用率/耗时 → 写回 completed
【看】      get_run / list_runs → 前端轮询展示

打分公式：score = 0.60×关键词覆盖率 + 0.25×答案命中率 + 0.15×文字相似度，≥0.6 通过
"""

from datetime import datetime, timezone
from difflib import SequenceMatcher
import logging
import re
import threading
import time
import unicodedata
import uuid

from pymongo.errors import DuplicateKeyError

from app.core.config import settings
from app.datas.mongo import get_eval_runs, get_eval_sets
from app.service import retrieval

logger = logging.getLogger(__name__)

PASS_SCORE = 0.6 # 通过线：≥0.6 算过
# 三项权重：关键词覆盖保要点、答案命中奖励整句命中、文字相似只做辅助
WEIGHT_KEYWORD = 0.60
WEIGHT_ANSWER_MATCH = 0.25
WEIGHT_SIMILARITY = 0.15
_RUN_LOCK = threading.Lock()# 全局锁：同一时刻只许一套评测在跑
_STOP_EVENTS: dict[str, threading.Event] = {}# 运行中的取消信号
_STOP_LOCK = threading.Lock()
_UTC = timezone.utc # 统一用 UTC 时间


class EvalNotFoundError(LookupError):
    """评测集/用例/运行记录不存在。"""


class EvalValidationError(ValueError):
    """评测参数不合法。"""


def _now() -> datetime:
    return datetime.now(_UTC)


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=_UTC)
    return value.astimezone(_UTC).isoformat().replace("+00:00", "Z")


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"

# 评测集 → 前端格式
def _public_dataset(row: dict) -> dict:
    return {
        "id": str(row["_id"]),
        "name": str(row.get("name") or ""),
        "description": str(row.get("description") or ""),
        "cases": [
            {
                "id": str(case.get("id") or ""),
                "question": str(case.get("question") or ""),
                "expected": str(case.get("expected") or ""),
            }
            for case in row.get("cases") or []
        ],
        "updatedAt": _iso(row.get("updated_at")) or "",
    }

 # 运行记录 → 前端格式
def _public_run(row: dict) -> dict:
    results = list(row.get("results") or [])
    total = int(row.get("total") or 0)
    processed = int(row.get("processed") or len(results))
    return {
        "id": str(row["_id"]),
        "datasetId": str(row.get("dataset_id") or ""),
        "datasetName": str(row.get("dataset_name") or ""),
        "status": str(row.get("status") or "running"),
        "startedAt": _iso(row.get("started_at")) or "",
        "finishedAt": _iso(row.get("finished_at")),
        "total": total,
        "processed": processed,
        "passed": int(row.get("passed") or 0),
        "avgScore": float(row.get("avg_score") or 0.0),
        "recallRate": float(row.get("recall_rate") or 0.0),
        "citationRate": float(row.get("citation_rate") or 0.0),
        "avgLatencyMs": float(row.get("avg_latency_ms") or 0.0),
        "results": results,
        "error": row.get("error"),
    }


# ---------------------------------------------------------------- 评测集

#按更新时间倒序列出所有评测集；
def list_datasets() -> list[dict]:
    cursor = get_eval_sets().find({}).sort("updated_at", -1)
    return [_public_dataset(row) for row in cursor]

#按 ID 取一个，取不到就抛 EvalNotFoundError（后面很多函数都靠它先验明正身）。
def get_dataset(dataset_id: str) -> dict:
    row = get_eval_sets().find_one({"_id": dataset_id})
    if row is None:
        raise EvalNotFoundError("评测集不存在")
    return row

#报名处审核：名字必填、≤50 字；描述 ≤200 字。不合格就喊"参数不对"。
def _normalize_set(name: str, description: str) -> tuple[str, str]:
    clean_name = name.strip()
    clean_description = (description or "").strip()
    if not clean_name:
        raise EvalValidationError("请输入评测集名称")
    if len(clean_name) > 50:
        raise EvalValidationError("评测集名称最多 50 个字符")
    if len(clean_description) > 200:
        raise EvalValidationError("评测集描述最多 200 个字符")
    return clean_name, clean_description


def create_dataset(name: str, description: str = "") -> dict:
    clean_name, clean_description = _normalize_set(name, description)
    now = _now()
    document = {
        "_id": _new_id("ds"),
        "name": clean_name,
        "name_key": clean_name.casefold(),
        "description": clean_description,
        "cases": [],
        "created_at": now,
        "updated_at": now,
    }
    try:
        get_eval_sets().insert_one(document)
    except DuplicateKeyError as exc:
        raise EvalValidationError("评测集名称已存在") from exc
    return _public_dataset(document)


def update_dataset(dataset_id: str, name: str, description: str = "") -> dict:
    get_dataset(dataset_id)
    clean_name, clean_description = _normalize_set(name, description)
    try:
        result = get_eval_sets().update_one(
            {"_id": dataset_id},
            {
                "$set": {
                    "name": clean_name,
                    "name_key": clean_name.casefold(),
                    "description": clean_description,
                    "updated_at": _now(),
                }
            },
        )
    except DuplicateKeyError as exc:
        raise EvalValidationError("评测集名称已存在") from exc
    if result.matched_count == 0:
        raise EvalNotFoundError("评测集不存在")
    return _public_dataset(get_dataset(dataset_id))


def delete_dataset(dataset_id: str) -> bool:
    result = get_eval_sets().delete_one({"_id": dataset_id})
    if result.deleted_count == 0:
        raise EvalNotFoundError("评测集不存在")
    return True


def add_case(dataset_id: str, question: str, expected: str) -> dict:
    dataset = get_dataset(dataset_id)
    clean_question = question.strip()
    clean_expected = expected.strip()
    if not clean_question:
        raise EvalValidationError("请输入问题")
    if not clean_expected:
        raise EvalValidationError("请输入期望答案")
    if len(clean_question) > 200:
        raise EvalValidationError("问题最多 200 个字符")
    if len(clean_expected) > 500:
        raise EvalValidationError("期望答案最多 500 个字符")
    case = {
        "id": _new_id("case"),
        "question": clean_question,
        "expected": clean_expected,
    }
    get_eval_sets().update_one(
        {"_id": dataset_id},
        {"$push": {"cases": case}, "$set": {"updated_at": _now()}},
    )
    return _public_dataset(get_dataset(dataset_id))


def remove_case(dataset_id: str, case_id: str) -> dict:
    dataset = get_dataset(dataset_id)
    if not any(str(item.get("id")) == case_id for item in dataset.get("cases") or []):
        raise EvalNotFoundError("用例不存在")
    get_eval_sets().update_one(
        {"_id": dataset_id},
        {"$pull": {"cases": {"id": case_id}}, "$set": {"updated_at": _now()}},
    )
    return _public_dataset(get_dataset(dataset_id))


# ---------------------------------------------------------------- 运行


def _keywords(text: str) -> list[str]:
    tokens = [token for token in retrieval.tokenize(text) if len(token) >= 2]
    # 去重并限制数量，避免长答案关键词过多导致覆盖率被稀释
    seen: set[str] = set()
    result: list[str] = []
    for token in tokens:
        if token not in seen:
            seen.add(token)
            result.append(token)
    return result[:24]


_MATCH_NOISE_RE = re.compile(r"[^\w\u4e00-\u9fff%.]+", re.UNICODE)


def _normalize_for_match(text: str) -> str:
    """去掉空白、Markdown 和标点，保留中文/数字/字母/百分号/小数点，便于判断整句命中。"""
    normalized = unicodedata.normalize("NFKC", text or "").lower()
    return _MATCH_NOISE_RE.sub("", normalized)


def _score_components(expected: str, answer: str) -> tuple[float, float, float, float, list[str]]:
    """返回关键词覆盖、答案命中、文字相似、综合分、期望答案关键词。"""
    keywords = _keywords(expected)
    normalized_answer = answer.lower()
    matched = [word for word in keywords if word.lower() in normalized_answer]
    coverage = len(matched) / len(keywords) if keywords else 0.0
    # 答案命中：期望答案（去掉空白/标点/Markdown 后）完整出现在实际回答里。
    # 单独给分，避免带引用、解释的长回答被 SequenceMatcher 误判为低分。
    expected_normalized = _normalize_for_match(expected)
    answer_normalized = _normalize_for_match(answer)
    answer_match = 1.0 if expected_normalized and expected_normalized in answer_normalized else 0.0
    similarity = SequenceMatcher(None, answer.strip(), expected.strip()).ratio()
    score = round(
        WEIGHT_KEYWORD * coverage
        + WEIGHT_ANSWER_MATCH * answer_match
        + WEIGHT_SIMILARITY * similarity,
        4,
    )
    return coverage, answer_match, similarity, score, keywords


def _score_case(case: dict, result: dict, latency_ms: int) -> dict:
    expected = str(case.get("expected") or "")
    answer = str(result.get("answer") or "")
    coverage, answer_match, similarity, score, keywords = _score_components(expected, answer)
    documents = result.get("documents") or []
    document_text = " ".join(str(item.get("content") or "") for item in documents)
    recall = any(word.lower() in document_text.lower() for word in keywords) if keywords else False
    citations = result.get("citations") or []
    return {
        "id": _new_id("res"),
        "question": str(case.get("question") or ""),
        "expected": expected,
        "answer": answer,
        "score": score,
        "passed": score >= PASS_SCORE,
        "keywordCoverage": round(coverage, 4),
        "answerMatch": answer_match,
        "textSimilarity": round(similarity, 4),
        "recall": recall,
        "citationOk": bool(citations),
        "latencyMs": latency_ms,
    }


def _metrics(results: list[dict]) -> dict:
    """按已完成题目实时计算运行指标，运行中和结束时共用。"""
    total = len(results)
    passed = sum(1 for item in results if item["passed"])
    avg_score = sum(float(item["score"]) for item in results) / total if total else 0.0
    avg_latency = sum(int(item["latencyMs"]) for item in results) / total if total else 0.0
    recall_rate = sum(1 for item in results if item["recall"]) / total if total else 0.0
    citation_rate = sum(1 for item in results if item["citationOk"]) / total if total else 0.0
    return {
        "processed": total,
        "passed": passed,
        "avg_score": round(avg_score, 4),
        "recall_rate": round(recall_rate, 4),
        "citation_rate": round(citation_rate, 4),
        "avg_latency_ms": round(avg_latency, 1),
    }


def _finish_run(
    run_id: str,
    results: list[dict],
    error: str = "",
    *,
    stopped: bool = False,
) -> None:
    status = "stopped" if stopped else ("failed" if error else "completed")
    row = get_eval_runs().find_one({"_id": run_id}) or {}
    planned_total = int(row.get("total") or len(results))
    get_eval_runs().update_one(
        {"_id": run_id},
        {
            "$set": {
                "status": status,
                "finished_at": _now(),
                "total": planned_total,
                "results": results,
                "error": error or ("用户手动停止评测" if stopped else None),
                **_metrics(results),
            }
        },
    )


def _execute_run(
    run_id: str,
    dataset: dict,
    department_id: str,
    roles: list[str],
    clearance: str,
    stop_event: threading.Event,
) -> None:
    from app.models.baseGraph import rag_graph# 延迟导入，避免循环依赖

    results: list[dict] = []
    stopped = False
    try:
        with _RUN_LOCK:
            for case in dataset.get("cases") or []:
                if stop_event.is_set():
                    stopped = True
                    break
                started = time.perf_counter()
                try:
                    # 跑完整 RAG
                    result = rag_graph.run(
                        str(case.get("question") or ""),
                        department_id,
                        top_k=settings.rag_top_k,
                        roles=roles,
                        clearance=clearance,
                    )
                except Exception as exc:  # noqa: BLE001 - 单题失败不阻断整套
                    logger.warning("评测单题失败：%s", exc)
                    result = {"answer": "", "documents": [], "citations": []}
                latency = int((time.perf_counter() - started) * 1000)
                # 单题失败 → 用空答案继续，不阻断整套
                item = _score_case(case, result, latency)
                results.append(item)
                # 每题完成立刻落库：前端轮询可以同步进度、指标和逐题结果
                get_eval_runs().update_one(
                    {"_id": run_id},
                    {
                        "$push": {"results": item},
                        "$set": _metrics(results),
                    },
                )
                if stop_event.is_set():
                    stopped = True
                    break
        _finish_run(run_id, results, stopped=stopped)
    except Exception as exc:  # noqa: BLE001
        logger.exception("评测运行失败：%s", exc)
        _finish_run(run_id, results, error=str(exc), stopped=stop_event.is_set())
    finally:
        with _STOP_LOCK:
            _STOP_EVENTS.pop(run_id, None)


def start_run(
    dataset_id: str,
    department_id: str,
    *,
    roles: list[str] | None = None,
    clearance: str | None = None,
) -> dict:
    dataset = get_dataset(dataset_id)
    cases = list(dataset.get("cases") or [])
    if not cases:
        raise EvalValidationError("该评测集还没有用例，请先补充问题与期望答案")
    department = (department_id or "").strip()
    if not department:
        raise EvalValidationError("当前用户未分配部门，无法运行评测")
    run_id = _new_id("run")
    now = _now()
    stop_event = threading.Event()
    document = {
        "_id": run_id,
        "dataset_id": dataset_id,
        "dataset_name": str(dataset.get("name") or ""),
        "department_id": department,
        "roles": list(roles or []),
        "clearance": str(clearance or ""),
        "status": "running",
        "started_at": now,
        "finished_at": None,
        "total": len(cases),
        "processed": 0,
        "passed": 0,
        "avg_score": 0.0,
        "recall_rate": 0.0,
        "citation_rate": 0.0,
        "avg_latency_ms": 0.0,
        "results": [],
        "error": None,
    }
    get_eval_runs().insert_one(document)
    with _STOP_LOCK:
        _STOP_EVENTS[run_id] = stop_event
    thread = threading.Thread(
        target=_execute_run,
        args=(
            run_id,
            dataset,
            department,
            list(roles or []),
            str(clearance or ""),
            stop_event,
        ),
        name=f"eval-{run_id}",
        daemon=True,
    )
    thread.start()
    return _public_run(document)


def stop_run(run_id: str) -> dict:
    """请求停止运行；当前题目结束后保存已完成结果并标记 stopped。"""
    row = get_eval_runs().find_one({"_id": run_id})
    if row is None:
        raise EvalNotFoundError("运行记录不存在")
    current = str(row.get("status") or "")
    if current in {"completed", "failed", "stopped"}:
        raise EvalValidationError("评测已结束，无法停止")
    with _STOP_LOCK:
        event = _STOP_EVENTS.get(run_id)
    if event is None:
        # 服务重启或线程已丢失：不再让它永久显示「运行中」
        results = list(row.get("results") or [])
        get_eval_runs().update_one(
            {"_id": run_id},
            {
                "$set": {
                    "status": "stopped",
                    "finished_at": _now(),
                    "processed": len(results),
                    "error": "运行线程不存在，已标记为停止",
                }
            },
        )
    else:
        event.set()
        if current != "stopping":
            get_eval_runs().update_one(
                {"_id": run_id}, {"$set": {"status": "stopping"}}
            )
    return _public_run(get_eval_runs().find_one({"_id": run_id}) or row)


def list_runs(
    *,
    dataset_id: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> dict:
    query = {"dataset_id": dataset_id} if dataset_id else {}
    collection = get_eval_runs()
    total = collection.count_documents(query)
    cursor = (
        collection.find(query)
        .sort("started_at", -1)
        .skip(max(0, (page - 1) * page_size))
        .limit(page_size)
    )
    return {"total": total, "items": [_public_run(row) for row in cursor]}


def get_run(run_id: str) -> dict:
    row = get_eval_runs().find_one({"_id": run_id})
    if row is None:
        raise EvalNotFoundError("运行记录不存在")
    return _public_run(row)
