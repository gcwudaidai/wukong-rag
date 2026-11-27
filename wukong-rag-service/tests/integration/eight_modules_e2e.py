"""八模块前后端联调测试。

通过 Vite 代理 http://localhost:5173/api 调用真实后端，使用隔离测试用户/知识库；
结束后清理测试数据。运行：

    E:\\miniconda3\\envs\\wukong-rag20\\python.exe tests/integration/eight_modules_e2e.py
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from app.core.security import create_access_token  # noqa: E402
from app.datas import es_store, mymilvus  # noqa: E402
from app.datas.mongo import (  # noqa: E402
    get_audit_logs,
    get_eval_sets,
    get_users,
)
from app.datas.metadata_store import metadata_store  # noqa: E402
from app.intent.config import IntentConfig  # noqa: E402
from app.intent.models import IntentPrediction  # noqa: E402
from app.intent.router import classify_intent, route_prediction  # noqa: E402

BASE = "http://localhost:5173/api"
SUFFIX = uuid.uuid4().hex[:8]
RESULTS: list[dict] = []
TEST_USERS: list[str] = []
TEST_KBS: list[str] = []
TEST_DOC_IDS: list[str] = []
TEST_TOKENS: dict[str, str] = {}
TEST_USER_IDS: dict[str, str] = {}


def check(case: str, module: str, ok: bool, detail: str = "") -> None:
    RESULTS.append({"case": case, "module": module, "ok": bool(ok), "detail": detail})
    print(("PASS " if ok else "FAIL ") + f"[{module}/{case}] {detail}", flush=True)


def api(method: str, path: str, body=None, token: str | None = None) -> tuple[int, dict, dict]:
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=180) as resp:
            raw = resp.read()
            return resp.status, (json.loads(raw) if raw else {}), {str(k).lower(): v for k, v in resp.headers.items()}
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        try:
            payload = json.loads(raw)
        except Exception:
            payload = {"detail": raw.decode("utf-8", "replace")}
        return exc.code, payload, {str(k).lower(): v for k, v in exc.headers.items()}


def register(username: str, department_id: str = "dept_wukong") -> tuple[int, dict]:
    return api(
        "POST",
        "/auth/register",
        {"username": username, "password": "Test123456", "display_name": username, "department_id": department_id},
    )[:2]


def login(username: str) -> tuple[int, dict]:
    return api("POST", "/auth/login", {"username": username, "password": "Test123456"})[:2]


def set_user_acl(username: str, department_id: str, roles: list[str], clearance: str) -> None:
    role_map = {"admin": "管理员", "legal": "法务", "hr": "人事", "user": "普通用户"}
    clearance_map = {"public": "公开", "internal": "内部", "confidential": "机密", "regulation": "法规"}
    get_users().update_one(
        {"username_lower": username.lower()},
        {
            "$set": {
                "department_id": department_id,
                "roles": roles,
                "role": "、".join(role_map[r] for r in roles if r in role_map),
                "clearance": clearance,
                "clearance_name": clearance_map[clearance],
            }
        },
    )


def upload(token: str, kb_id: str, name: str, content: str, security_level: str) -> dict:
    boundary = "----m8" + uuid.uuid4().hex
    parts: list[str] = []
    for field, value in {
        "knowledge_base": kb_id,
        "department_id": "dept_wukong" if security_level == "confidential" else "",
        "security_level": security_level,
    }.items():
        parts.append(
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"{field}\"\r\n\r\n{value}\r\n"
        )
    parts.append(
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"files\"; filename=\"{name}\"\r\n"
        "Content-Type: text/plain; charset=utf-8\r\n\r\n"
        f"{content}\r\n--{boundary}--\r\n"
    )
    data = "".join(parts).encode("utf-8")
    req = urllib.request.Request(
        BASE + "/upload",
        data=data,
        headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "Authorization": f"Bearer {token}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=180) as resp:
        return json.loads(resp.read())


def poll_index(expected: int, timeout: float = 180) -> tuple[int, int]:
    deadline = time.time() + timeout
    while time.time() < deadline:
        es_store.get_client().indices.refresh(index=es_store.settings.es_index)
        es = int(es_store.index_stats().get("count") or 0)
        mv = int(mymilvus.collection_stats().get("row_count") or 0)
        if es >= expected and mv >= expected:
            return es, mv
        time.sleep(2)
    es_store.get_client().indices.refresh(index=es_store.settings.es_index)
    return int(es_store.index_stats().get("count") or 0), int(mymilvus.collection_stats().get("row_count") or 0)


def sse_chart(token: str, question: str) -> tuple[int, dict, list[dict], dict]:
    data = json.dumps({"question": question, "session_id": None}).encode()
    req = urllib.request.Request(
        BASE + "/chart",
        data=data,
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
        method="POST",
    )
    events: list[dict] = []
    with urllib.request.urlopen(req, timeout=240) as resp:
        headers = {str(k).lower(): v for k, v in resp.headers.items()}
        for raw in resp:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data: "):
                continue
            payload = line[6:]
            if payload == "[DONE]":
                break
            try:
                events.append(json.loads(payload))
            except json.JSONDecodeError:
                continue
    return resp.status, headers, events, {"events": len(events)}


def cleanup() -> None:
    for kb_id in TEST_KBS:
        try:
            api("DELETE", f"/knowledge-bases/{kb_id}", token=TEST_TOKENS.get("admin"))
        except Exception:
            pass
    for username in TEST_USERS:
        try:
            get_users().delete_one({"username_lower": username.lower()})
        except Exception:
            pass
    # chat / eval / audit / observability test rows
    try:
        from app.datas.mongo import get_chat_messages, get_chat_sessions

        ids = [u.get("_id") for u in get_users().find({"username_lower": {"$regex": f"^{SUFFIX}"}})]
        get_chat_messages().delete_many({"user_id": {"$in": ids}})
        get_chat_sessions().delete_many({"user_id": {"$in": ids}})
        get_audit_logs().delete_many({"actor": {"$in": TEST_USERS}})
        from app.datas.mongo import get_db

        get_db().observability_events.delete_many({"user_id": {"$in": ids}})
    except Exception as exc:
        print(f"cleanup warning: {exc}")
    try:
        es_store.get_client().indices.refresh(index=es_store.settings.es_index)
    except Exception:
        pass


def main() -> int:
    admin = get_users().find_one({"username": "admin"})
    if not admin:
        print("admin user missing")
        return 2
    admin_token = create_access_token(
        admin["_id"],
        dept_id=admin.get("department_id"),
        roles=admin.get("roles"),
        clearance=admin.get("clearance"),
    )
    TEST_TOKENS["admin"] = admin_token

    # ---------- 1. auth / ACL ----------
    status, kb_anon, _ = api("GET", "/knowledge-bases")
    check("ACL-01", "auth", status == 401, f"anonymous KB status={status}")

    username = f"m8_{SUFFIX}"
    TEST_USERS.append(username)
    status, reg = register(username)
    TEST_USER_IDS[username] = reg.get("user", {}).get("id", "") if isinstance(reg, dict) else ""
    check(
        "ACL-02",
        "auth",
        status == 201 and reg.get("user", {}).get("roles") == ["user"] and reg.get("user", {}).get("clearance") == "public",
        f"register={status} roles={reg.get('user', {}).get('roles')} clearance={reg.get('user', {}).get('clearance')}",
    )
    status, login_data = login(username)
    TEST_TOKENS["public"] = login_data.get("token")
    check("ACL-02b", "auth", status == 200 and bool(TEST_TOKENS["public"]), f"login={status}")

    status, me, _ = api("GET", "/auth/me", token=TEST_TOKENS["public"])
    check("ACL-02c", "auth", status == 200 and me.get("username") == username, f"me={status}")

    # regulation user
    reg_user = f"m8reg_{SUFFIX}"
    TEST_USERS.append(reg_user)
    register(reg_user)
    set_user_acl(reg_user, "dept_wukong", ["user"], "regulation")
    status, reg_login = login(reg_user)
    TEST_TOKENS["reg"] = reg_login.get("token")
    check("ACL-04a", "auth", status == 200 and reg_login.get("user", {}).get("clearance") == "regulation", f"reg login={status}")

    # dept_cs admin
    cs_admin = f"m8cs_{SUFFIX}"
    TEST_USERS.append(cs_admin)
    register(cs_admin, "dept_cs")
    set_user_acl(cs_admin, "dept_cs", ["admin", "user"], "regulation")
    status, cs_login = login(cs_admin)
    TEST_TOKENS["cs_admin"] = cs_login.get("token")
    check("ACL-05a", "auth", status == 200 and cs_login.get("user", {}).get("departmentId") == "dept_cs", f"cs admin login={status}")

    status, cs_users, _ = api("GET", "/admin/users", token=TEST_TOKENS["cs_admin"])
    names = [u.get("username") for u in cs_users.get("items", [])] if isinstance(cs_users, dict) else []
    check("ACL-05", "auth", status == 200 and cs_admin in names and username not in names, f"cs users status={status} count={len(names)}")
    status, _, _ = api("PATCH", f"/admin/users/{TEST_USER_IDS.get(username, 'x')}", {"roles": ["user"]}, token=TEST_TOKENS["cs_admin"])
    check("ACL-05b", "auth", status == 404, f"cs edit other dept status={status}")
    status, meta, _ = api("GET", "/admin/access-meta", token=TEST_TOKENS["cs_admin"])
    deps = [d.get("id") for d in meta.get("departments", [])] if isinstance(meta, dict) else []
    check("ACL-05c", "auth", status == 200 and deps == ["dept_cs"], f"cs meta departments={deps}")

    # ---------- seed data as super admin ----------
    status, kb, _ = api("POST", "/knowledge-bases", {"name": f"M8_{SUFFIX}", "department_id": "dept_wukong"}, admin_token)
    if status != 201:
        check("SETUP-KB", "setup", False, f"create KB status={status} body={kb}")
        cleanup()
        return 1
    kb_id = kb["id"]
    TEST_KBS.append(kb_id)

    docs: dict[str, str] = {}
    markers = {
        "public": "M8_PUBLIC_MARKER",
        "internal": "M8_INTERNAL_MARKER",
        "confidential": "M8_CONF_MARKER",
        "regulation": "M8_REG_MARKER",
    }
    expected = 0
    for level, marker in markers.items():
        up = upload(admin_token, kb_id, f"m8-{level}-{SUFFIX}.txt", f"{marker} 这是八模块联调测试文档，包含工作时间和资料。", level)
        if up.get("succeeded") == 1:
            doc_id = up["results"][0].get("doc_id")
            docs[level] = doc_id
            TEST_DOC_IDS.append(doc_id)
            expected += 1
        else:
            check(f"SETUP-UPLOAD-{level}", "setup", False, str(up))
    check("SETUP-UPLOAD", "setup", expected == 4, f"uploaded={expected}")
    es_count, mv_count = poll_index(4)
    check("HYB-02", "hybrid", es_count >= 4 and mv_count >= 4, f"ES={es_count} Milvus={mv_count}")

    # ACL file checks
    status, _, _ = api("GET", f"/files/{docs.get('confidential', 'x')}", token=TEST_TOKENS["public"])
    check("ACL-03", "auth", status == 404, f"public->confidential status={status}")
    status, _, _ = api("GET", f"/files/{docs.get('regulation', 'x')}", token=TEST_TOKENS["reg"])
    check("ACL-04", "auth", status == 200, f"regulation->regulation status={status}")
    status, _, _ = api("GET", f"/files/{docs.get('internal', 'x')}", token=TEST_TOKENS["public"])
    check("ACL-03b", "auth", status == 404, f"public->internal status={status}")

    # dept isolation
    status, cs_kb, _ = api("POST", "/knowledge-bases", {"name": f"M8CS_{SUFFIX}", "department_id": "dept_cs"}, admin_token)
    cs_kb_id = cs_kb.get("id") if status == 201 else None
    if cs_kb_id:
        TEST_KBS.append(cs_kb_id)
        cs_up = upload(admin_token, cs_kb_id, f"m8-cs-{SUFFIX}.txt", "M8_CS_MARKER 部门隔离文档。", "internal")
        cs_doc = cs_up.get("results", [{}])[0].get("doc_id")
        if cs_doc:
            TEST_DOC_IDS.append(cs_doc)
            status, _, _ = api("GET", f"/files/{cs_doc}", token=TEST_TOKENS["public"])
            check("ACL-06a", "auth", status == 404, f"wukong user->cs file status={status}")
            status, _, _ = api("GET", f"/files/{cs_doc}", token=TEST_TOKENS["cs_admin"])
            check("ACL-06b", "auth", status == 200, f"cs admin->own file status={status}")
            status, _, _ = api("GET", f"/files/{cs_doc}", token=admin_token)
            check("ACL-06", "auth", status == 200, f"super admin->cs file status={status}")

    # ---------- 3. hybrid search ----------
    status, search, _ = api(
        "POST",
        "/search",
        {"query": "M8_CONF_MARKER", "top_k": 10, "use_rerank": False},
        TEST_TOKENS["reg"],
    )
    items = search.get("items", []) if isinstance(search, dict) else []
    hit = any("M8_CONF_MARKER" in (x.get("content") or "") for x in items)
    check(
        "HYB-03",
        "hybrid",
        status == 200 and search.get("dense_count", 0) >= 1 and search.get("lexical_count", 0) >= 1 and hit,
        f"search={status} dense={search.get('dense_count')} lexical={search.get('lexical_count')} hit={hit}",
    )
    status, pub_search, _ = api(
        "POST",
        "/search",
        {"query": "M8_CONF_MARKER", "top_k": 10, "use_rerank": False},
        TEST_TOKENS["public"],
    )
    pub_items = pub_search.get("items", []) if isinstance(pub_search, dict) else []
    leaked = any("M8_CONF_MARKER" in (x.get("content") or "") for x in pub_items)
    check("HYB-04", "hybrid", status == 200 and not leaked, f"public leaked={leaked} items={len(pub_items)}")

    # ---------- 2/6. intent + HITL ----------
    cfg = replace(IntentConfig.from_env(), enabled=True)
    d = classify_intent("我要退款", cfg)
    check("INT-01", "intent", d.source == "l1" and d.action == "execute", f"intent={d.intent} source={d.source} action={d.action}")
    d2 = classify_intent("", cfg)
    check("HITL-01", "hitl", d2.action == "handoff", f"empty intent action={d2.action}")

    cfg_off = replace(IntentConfig.from_env(), enabled=False)
    d_off = classify_intent("我要退款", cfg_off)
    check("INT-03", "intent", d_off.bypassed and d_off.source == "disabled", f"bypassed={d_off.bypassed} source={d_off.source}")

    pred = IntentPrediction(
        intent="other",
        confidence=0.92,
        top2=[("other", 0.92), ("product_consult", 0.90)],
        source="l2",
    )
    clarify = route_prediction(pred, config=cfg, elapsed_ms=1.0, model_available=True)
    check("HITL-02", "hitl", clarify.action == "clarify", f"clarify action={clarify.action} reason={clarify.reason}")

    # ---------- 4. Ragas harness ----------
    data_path = ROOT / "quality/data/annotations/v1/qa_500.jsonl"
    rows = [json.loads(line) for line in data_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    dev = [r for r in rows if r.get("split") == "dev"]
    test = [r for r in rows if r.get("split") == "test"]
    gold_ok = all(r.get("gold_chunk_ids") for r in rows if r.get("intent") != "unanswerable")
    check("RAGAS-01", "ragas", len(rows) == 500 and len(dev) == 300 and len(test) == 200, f"rows={len(rows)} dev={len(dev)} test={len(test)}")
    check("RAGAS-02", "ragas", gold_ok, f"gold_missing={sum(1 for r in rows if not r.get('gold_chunk_ids'))}")
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "quality/tests", "-q"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=180,
    )
    check("RAGAS-03", "ragas", proc.returncode == 0, (proc.stdout or proc.stderr).strip().splitlines()[-1])
    check("RAGAS-04", "ragas", (ROOT / "docs/quality_closure_report.md").exists(), "quality report exists")

    # ---------- 5/7. orchestration + routing ----------
    status, q, _ = api(
        "POST",
        "/query",
        {"question": "根据 M8_PUBLIC_MARKER，请详细分析工作时间、休息规定和合规风险，并列出依据。", "top_k": 5},
        TEST_TOKENS["reg"],
    )
    check("ORC-01", "orchestration", status == 200 and bool(q.get("answer")) and bool(q.get("citations")), f"query={status} answer_len={len(q.get('answer') or '')} cites={len(q.get('citations') or [])}")
    check("ORC-02", "orchestration", bool(q.get("trace_id")) and any(s.get("name") == "retrieve" for s in q.get("spans") or []), f"trace={q.get('trace_id')} spans={[s.get('name') for s in q.get('spans') or []]}")
    check("LLM-03", "routing", bool(q.get("degradations")) or q.get("model") in ("dllm", "qllm", "extractive"), f"model={q.get('model')} requested={q.get('requested_model')} degradations={q.get('degradations')}")

    empty_user = f"m8empty_{SUFFIX}"
    TEST_USERS.append(empty_user)
    register(empty_user, "dept_cs")
    status, empty_login = login(empty_user)
    empty_token = empty_login.get("token")
    status, eq, _ = api(
        "POST",
        "/query",
        {"question": "请分析合同违约、赔偿、诉讼和合规风险，并给出步骤。", "top_k": 5},
        empty_token,
    )
    check(
        "ORC-03",
        "routing",
        status == 200 and eq.get("model") == "extractive" and "no_documents" in (eq.get("degradations") or []),
        f"empty query={status} model={eq.get('model')} requested={eq.get('requested_model')} degradations={eq.get('degradations')}",
    )
    check("LLM-05", "routing", isinstance(eq.get("token_usage"), dict) and "total_tokens" in eq.get("token_usage", {}), f"token_usage={eq.get('token_usage')}")

    # ---------- 8. cache + observability ----------
    # 清空本次测试前的缓存，避免上一轮同模板问题被语义缓存命中。
    try:
        import redis as _redis

        from app.core.config import settings as _settings

        _redis.Redis.from_url(_settings.redis_url).flushdb()
    except Exception:
        pass

    cache_q = f"M8_CACHE_MARKER_{SUFFIX} 是什么？"
    status, headers, events, meta = sse_chart(TEST_TOKENS["public"], cache_q)
    done = next((e for e in events if e.get("type") == "done"), {})
    check("CACHE-01a", "cache", status == 200 and done.get("cache") == "l1_miss", f"chart={status} cache={done.get('cache')} deltas={meta.get('events')}")
    check("CACHE-05", "cache", bool(headers.get("x-trace-id")) and bool(done.get("trace_id")), f"header={headers.get('x-trace-id')} done={done.get('trace_id')}")
    status2, headers2, events2, _ = sse_chart(TEST_TOKENS["public"], cache_q)
    done2 = next((e for e in events2 if e.get("type") == "done"), {})
    check("CACHE-01", "cache", status2 == 200 and done2.get("cache") == "l1_exact", f"second cache={done2.get('cache')} layer={headers2.get('x-cache-layer')}")

    status, _, h_headers = api("GET", "/health")
    check("CACHE-04", "cache", "public" in (h_headers.get("cache-control") or ""), f"health cache={h_headers.get('cache-control')}")
    status, summary, _ = api("GET", "/observability/summary?hours=24", token=admin_token)
    check("CACHE-06", "cache", status == 200 and "requests" in summary and "latency_ms" in summary, f"obs={status} keys={list(summary)[:8]}")

    # frontend proxy smoke: index HTML
    try:
        with urllib.request.urlopen("http://localhost:5173/", timeout=10) as resp:
            html = resp.read(2000).decode("utf-8", "replace")
        check("FE-01", "frontend", resp.status == 200 and "wukong" in html.lower(), f"vite={resp.status}")
    except Exception as exc:
        check("FE-01", "frontend", False, str(exc))

    cleanup()

    passed = sum(1 for r in RESULTS if r["ok"])
    failed = len(RESULTS) - passed
    print(f"\nRESULT passed={passed} failed={failed} total={len(RESULTS)}")
    report = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "base": BASE,
        "passed": passed,
        "failed": failed,
        "results": RESULTS,
    }
    out = ROOT / "tests/integration/eight_modules_results.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"report: {out}")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"FATAL: {exc}")
        cleanup()
        raise
