"""法律领域解决方案 · 监控指标、验证清单与管理看板数据。

这个模块只做「读」：只读 PostgreSQL（良律工作台 / 域质量 / 合同起草评测）与
少量 HTTP/TCP 探针，不写库、不触发模型调用。返回一份可被页面直接渲染、也可被
脚本校验的 JSON 快照（``GET /api/solution/legal/metrics``）。

设计口径：

- **不编造**：未实探的指标（如 judge 健康、没有事项的 workbench）显式标
  ``unknown`` / ``warn``，不折算成通过。
- **不藏问题**：阈值判定沿用 ``src.bench.quality`` 的同一份策略；检索评测按
  5% 相对降幅门对照 baseline，快照过期（>30 天）单独标 warn。
- **验证清单可复跑**：每项 check 都带 status / detail / evidence；对应的命令行
  复跑入口是 ``scripts/verify_legal_solution.py``。
"""

from __future__ import annotations

import json
import os
import socket
import ssl
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import Any

CST = timezone(timedelta(hours=8))
DEFAULT_RETRIEVAL_REPORT_URL = (
    "https://bench.finddatatech.cloud/reports/legal-retrieval/data.json"
)
RETRIEVAL_REPORT_PAGE_URL = (
    "https://bench.finddatatech.cloud/reports/legal-retrieval/"
)
RETRIEVAL_DROP_THRESHOLD = 0.05
RETRIEVAL_STALE_DAYS = 30

DEFAULT_K8S_NAMESPACE = "law-bench"
K8S_SA_TOKEN_PATH = "/var/run/secrets/kubernetes.io/serviceaccount/token"
K8S_SA_CA_PATH = "/var/run/secrets/kubernetes.io/serviceaccount/ca.crt"

LEGAL_WORKBENCH_URL = "/workspace"
LEGAL_DOMAIN_TEAM_URL = "/d/legal/team"
PIPELINE_DASHBOARD_URL = "/dashboard"

#: 探针清单。``group=核心服务`` 计入核心服务健康 KPI；``group=依赖`` 单列（例如
#: 统一模型网关 503 会让真实 LLM 验证被阻塞，但不能说良律工作台自身不可用）。
SERVICE_PROBES: tuple[dict[str, Any], ...] = (
    {
        "id": "law-workbench",
        "label": "良律工作台",
        "group": "核心服务",
        "kind": "http",
        "url": "http://law-bench:8010/healthz",
        "ok_status": (200,),
    },
    {
        "id": "law-workbench-mcp",
        "label": "良律 MCP",
        "group": "核心服务",
        "kind": "tcp",
        "url": "tcp://law-bench-mcp:80",
        "target": "law-bench-mcp:80",
    },
    {
        "id": "legal-search-mcp",
        "label": "法律检索 MCP",
        "group": "核心服务",
        "kind": "http",
        "url": "https://mcp.finddatatech.cloud/fd-legal-search-mcp/mcp",
        # 网关入口没有匿名健康页：401 代表路由与服务鉴权面可达（不是业务健康证明）。
        "ok_status": (200, 401, 405),
        "ok_note": "网关鉴权面可达（401）；未绕过鉴权调业务工具",
    },
    {
        "id": "lex-web",
        "label": "识律站点",
        "group": "核心服务",
        "kind": "http",
        "url": "https://lex.finddatatech.cloud/healthz",
        "ok_status": (200,),
    },
    {
        "id": "law-rag-query",
        "label": "法条检索 RAG",
        "group": "核心服务",
        "kind": "http",
        "url": "http://law-query-api.law-rag.svc.cluster.local:6200/healthz",
        "ok_status": (200,),
    },
    {
        "id": "token-gateway",
        "label": "统一模型网关",
        "group": "依赖",
        "kind": "http",
        "url": "https://token.finddatatech.cloud/health",
        "ok_status": (200,),
    },
)

QUALITY_LABELS: dict[str, str] = {
    "grounding": "本体锚定率",
    "evidence": "依据覆盖率",
    "referential": "引用完整性",
    "review_lag": "待确认时滞",
    "key_hygiene": "键归名卫生",
    "judge": "裁判健康探针",
    "crosswalk": "映射覆盖率",
    "template": "模板可评性",
}

QUALITY_TARGETS: dict[str, str] = {
    "grounding": "≥ 50%",
    "evidence": "≥ 90%",
    "referential": "= 100%",
    "review_lag": "≤ 24 小时",
    "key_hygiene": "= 0%",
    "judge": "实探健康",
    "crosswalk": "≥ 50%",
    "template": "= 100%",
}

QUALITY_ORDER: tuple[str, ...] = (
    "grounding",
    "evidence",
    "referential",
    "review_lag",
    "key_hygiene",
    "judge",
    "crosswalk",
    "template",
)


# ── 远程探针 ---------------------------------------------------------------


def _probe_http(spec: dict[str, Any], timeout: float) -> dict[str, Any]:
    url = spec["url"]
    ok_status = tuple(spec.get("ok_status") or (200,))
    started = time.monotonic()
    code: int | None = None
    note = ""
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:  # noqa: S310 - 受控内网/公网地址
            code = int(getattr(resp, "status", 0) or 0)
            resp.read(256)
        ok = code in ok_status
        if ok and code not in (200,):
            note = str(spec.get("ok_note") or "")
    except urllib.error.HTTPError as exc:
        code = int(exc.code)
        ok = code in ok_status
        if ok:
            note = str(spec.get("ok_note") or "") or f"HTTP {code} 按要求放行"
        else:
            note = f"HTTP {code}"
    except Exception as exc:  # noqa: BLE001 - 探针失败要落成状态，不让看板 500
        ok = False
        note = f"{type(exc).__name__}: {str(exc)[:160]}"
    latency_ms = int((time.monotonic() - started) * 1000)
    return {
        "id": spec["id"],
        "label": spec["label"],
        "group": spec["group"],
        "url": url,
        "http_status": code,
        "latency_ms": latency_ms,
        "status": "ok" if ok else "fail",
        "note": note,
    }


def _probe_tcp(spec: dict[str, Any], timeout: float) -> dict[str, Any]:
    host, _, port_s = str(spec.get("target") or "").rpartition(":")
    started = time.monotonic()
    ok = False
    note = ""
    try:
        port = int(port_s)
        with socket.create_connection((host, port), timeout=timeout):
            ok = True
    except Exception as exc:  # noqa: BLE001
        note = f"{type(exc).__name__}: {str(exc)[:160]}"
    latency_ms = int((time.monotonic() - started) * 1000)
    return {
        "id": spec["id"],
        "label": spec["label"],
        "group": spec["group"],
        "url": spec.get("url") or f"tcp://{spec.get('target')}",
        "http_status": None,
        "latency_ms": latency_ms,
        "status": "ok" if ok else "fail",
        "note": note or "TCP 连接成功",
    }


def probe_service(spec: dict[str, Any], timeout: float = 2.5) -> dict[str, Any]:
    if spec.get("kind") == "tcp":
        return _probe_tcp(spec, timeout)
    return _probe_http(spec, timeout)


def _fetch_json(url: str, timeout: float) -> dict[str, Any]:
    with urllib.request.urlopen(url, timeout=timeout) as resp:  # noqa: S310
        raw = resp.read()
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("JSON 顶层不是对象")
    return data


def _k8s_get_json(path: str, timeout: float) -> dict[str, Any]:
    """In-cluster GET against the Kubernetes API (read-only SA token)."""
    host = os.environ.get("KUBERNETES_SERVICE_HOST")
    if not host:
        raise RuntimeError("不在 K8s 集群内（未设置 KUBERNETES_SERVICE_HOST）")
    port = os.environ.get("KUBERNETES_SERVICE_PORT") or os.environ.get(
        "KUBERNETES_SERVICE_PORT_HTTPS"
    ) or "443"
    with open(K8S_SA_TOKEN_PATH, encoding="utf-8") as fh:
        token = fh.read().strip()
    ctx = (
        ssl.create_default_context(cafile=K8S_SA_CA_PATH)
        if os.path.exists(K8S_SA_CA_PATH)
        else ssl.create_default_context()
    )
    req = urllib.request.Request(
        f"https://{host}:{port}{path}",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:  # noqa: S310
        data = json.loads(resp.read().decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("K8s API 顶层不是对象")
    return data


def fetch_k8s_cronjobs(
    timeout: float = 3.0, namespace: str | None = None
) -> dict[str, Any]:
    """Read batch/v1 CronJobs + Jobs in the namespace for dashboard aggregation."""
    ns = (
        namespace
        or os.environ.get("LEGAL_SOLUTION_K8S_NAMESPACE")
        or DEFAULT_K8S_NAMESPACE
    )
    cronjobs = _k8s_get_json(f"/apis/batch/v1/namespaces/{ns}/cronjobs", timeout)
    jobs = _k8s_get_json(f"/apis/batch/v1/namespaces/{ns}/jobs", timeout)
    return {
        "namespace": ns,
        "cronjobs": cronjobs.get("items") or [],
        "jobs": jobs.get("items") or [],
    }


def probe_judge_health(timeout: float | None = None) -> dict[str, Any] | None:
    """One real chat/completions call to the configured judge gateway.

    Returns ``None`` when judge env is not configured (caller reports
    ``unknown`` / 未实探 rather than pretending a result). Any HTTP or
    transport failure is a real probe result (``ok=False``) and is shown as
    ``fail`` on the dashboard.
    """
    base = os.environ.get("OPENAI_API_BASE") or os.environ.get("OPENROUTER_API_BASE")
    key = os.environ.get("OPENAI_API_KEY") or os.environ.get("OPENROUTER_API_KEY")
    model = os.environ.get("EVAL_MODEL") or os.environ.get("EXTRACT_MODEL")
    if not (base and key and model):
        return None
    if timeout is None:
        try:
            timeout = float(os.environ.get("LEGAL_JUDGE_PROBE_TIMEOUT", "6"))
        except ValueError:
            timeout = 6.0
    model_name = model.split("/", 1)[1] if model.startswith("openai/") else model
    url = base.rstrip("/") + "/chat/completions"
    payload = json.dumps(
        {
            "model": model_name,
            "messages": [{"role": "user", "content": "ping"}],
            "max_tokens": 1,
            "temperature": 0,
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {key}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
            code = int(getattr(resp, "status", 0) or 0)
            raw = resp.read()
        try:
            data = json.loads(raw.decode("utf-8"))
        except ValueError:
            return {"ok": False, "status": code, "detail": "响应不是 JSON"}
        ok = bool(isinstance(data, dict) and data.get("choices"))
        return {
            "ok": ok,
            "status": code,
            "detail": "chat/completions 200，返回 choices" if ok else "200 响应缺少 choices",
        }
    except urllib.error.HTTPError as exc:
        code = int(exc.code)
        try:
            body = exc.read(240).decode("utf-8", "replace").strip()
        except Exception:  # noqa: BLE001
            body = ""
        detail = f"HTTP {code}" + (f": {body}" if body else "")
        return {"ok": False, "status": code, "detail": detail[:240]}
    except Exception as exc:  # noqa: BLE001
        return {
            "ok": False,
            "status": None,
            "detail": f"{type(exc).__name__}: {str(exc)[:200]}",
        }


def summarize_cronjobs(
    raw: dict[str, Any] | None,
    error: str = "",
    *,
    namespace: str | None = None,
) -> dict[str, Any]:
    """Compress CronJobs + owned Jobs into a dashboard-friendly health list.

    A CronJob's failed Jobs stay in history after a later manual/instantiated
    Job succeeds (and the controller updates ``lastSuccessfulTime``), so status
    is judged by the **latest job owned by the CronJob**, not by stale failures.
    """
    ns = namespace or (raw or {}).get("namespace") or os.environ.get(
        "LEGAL_SOLUTION_K8S_NAMESPACE"
    ) or DEFAULT_K8S_NAMESPACE
    base = {
        "available": False,
        "namespace": ns,
        "status": "unknown",
        "counts": {"ok": 0, "warn": 0, "fail": 0},
        "items": [],
        "note": error or "未取得 K8s CronJob 状态",
    }
    if not isinstance(raw, dict) or not raw.get("cronjobs"):
        if error:
            base["note"] = f"K8s CronJob 读取失败：{error}"
        return base

    def _job_time(job: dict[str, Any]) -> datetime:
        st = job.get("status") or {}
        for key in ("completionTime", "startTime"):
            dt = _parse_dt(st.get(key))
            if dt:
                return dt
        return _parse_dt((job.get("metadata") or {}).get("creationTimestamp")) or datetime.min.replace(tzinfo=timezone.utc)

    jobs_by_owner: dict[str, list[dict[str, Any]]] = {}
    for job in raw.get("jobs") or []:
        owners = (job.get("metadata") or {}).get("ownerReferences") or []
        for owner in owners:
            if owner.get("kind") == "CronJob" and owner.get("name"):
                jobs_by_owner.setdefault(str(owner["name"]), []).append(job)

    items: list[dict[str, Any]] = []
    counts = {"ok": 0, "warn": 0, "fail": 0}
    for cj in raw.get("cronjobs") or []:
        meta = cj.get("metadata") or {}
        spec = cj.get("spec") or {}
        st = cj.get("status") or {}
        name = str(meta.get("name") or "")
        owned = sorted(jobs_by_owner.get(name, []), key=_job_time, reverse=True)
        latest = owned[0] if owned else None
        latest_obj: dict[str, Any] | None = None
        job_state = "none"
        if latest is not None:
            lmeta = latest.get("metadata") or {}
            lst = latest.get("status") or {}
            if int(lst.get("active") or 0) > 0:
                job_state = "running"
            elif int(lst.get("succeeded") or 0) > 0:
                job_state = "succeeded"
            elif int(lst.get("failed") or 0) > 0:
                job_state = "failed"
            else:
                job_state = "unknown"
            latest_obj = {
                "name": lmeta.get("name"),
                "state": job_state,
                "started_at": lst.get("startTime"),
                "completed_at": lst.get("completionTime"),
                "succeeded": int(lst.get("succeeded") or 0),
                "failed": int(lst.get("failed") or 0),
                "active": int(lst.get("active") or 0),
            }
        last_success = st.get("lastSuccessfulTime")
        last_success_dt = _parse_dt(last_success)
        latest_time = _job_time(latest) if latest is not None else None
        if spec.get("suspend"):
            cj_status = "warn"
            note = "CronJob 已挂起（spec.suspend=true）"
        elif job_state == "failed" and (
            last_success_dt is None or (latest_time and latest_time >= last_success_dt)
        ):
            cj_status = "fail"
            note = "最近一次由 CronJob 派生的 Job 失败"
        elif job_state in ("succeeded", "running"):
            cj_status = "ok"
            note = "最近一次 Job 运行中" if job_state == "running" else "最近一次 Job 成功"
        elif last_success_dt is not None:
            cj_status = "ok"
            note = "无保留 Job 历史，但 CronJob 有成功记录"
        else:
            cj_status = "warn"
            note = "尚无成功运行记录"
        counts[cj_status] = counts.get(cj_status, 0) + 1
        items.append(
            {
                "name": name,
                "schedule": spec.get("schedule"),
                "timezone": spec.get("timeZone") or "UTC",
                "suspended": bool(spec.get("suspend")),
                "status": cj_status,
                "note": note,
                "last_schedule_time": st.get("lastScheduleTime"),
                "last_successful_time": last_success,
                "latest_job": latest_obj,
            }
        )
    items.sort(key=lambda i: i["name"])
    overall = "fail" if counts["fail"] else ("warn" if counts["warn"] else "ok")
    note_parts = [f"{len(items)} 个 CronJob（ok {counts['ok']} / warn {counts['warn']} / fail {counts['fail']}）"]
    if counts["fail"]:
        note_parts.append("失败：" + "、".join(i["name"] for i in items if i["status"] == "fail"))
    if counts["warn"]:
        note_parts.append("需关注：" + "、".join(i["name"] for i in items if i["status"] == "warn"))
    return {
        "available": True,
        "namespace": ns,
        "status": overall,
        "counts": counts,
        "items": items,
        "note": "；".join(note_parts),
    }


def fetch_observations(
    timeout: float = 2.5, report_url: str | None = None
) -> dict[str, Any]:
    """并发执行服务探针、公开检索评测 JSON 拉取与 K8s CronJob 读取。

    失败不抛异常：每一项都落成带 error/status 的结果，由
    :func:`collect_legal_metrics` 统一标成看板上的 fail / unavailable。
    """
    url = report_url or os.environ.get(
        "LEGAL_RETRIEVAL_REPORT_URL", DEFAULT_RETRIEVAL_REPORT_URL
    )
    with ThreadPoolExecutor(max_workers=len(SERVICE_PROBES) + 2) as pool:
        futures = [pool.submit(probe_service, spec, timeout) for spec in SERVICE_PROBES]
        report_future = pool.submit(_fetch_json, url, timeout)
        cron_future = pool.submit(fetch_k8s_cronjobs, 3.0)
        health = [f.result() for f in futures]
        retrieval_raw: dict[str, Any] | None = None
        retrieval_error = ""
        try:
            retrieval_raw = report_future.result()
        except Exception as exc:  # noqa: BLE001
            retrieval_error = f"{type(exc).__name__}: {str(exc)[:200]}"
        cronjobs_raw: dict[str, Any] | None = None
        cronjobs_error = ""
        try:
            cronjobs_raw = cron_future.result()
        except Exception as exc:  # noqa: BLE001
            cronjobs_error = f"{type(exc).__name__}: {str(exc)[:200]}"
    return {
        "health": health,
        "retrieval_raw": retrieval_raw,
        "retrieval_error": retrieval_error,
        "retrieval_url": url,
        "cronjobs_raw": cronjobs_raw,
        "cronjobs_error": cronjobs_error,
    }


# ── 检索评测聚合 -----------------------------------------------------------


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return None


def summarize_retrieval(
    raw: dict[str, Any] | None,
    error: str = "",
    *,
    url: str = DEFAULT_RETRIEVAL_REPORT_URL,
    now: datetime | None = None,
) -> dict[str, Any]:
    """把 bench-web 的公开 report JSON 压成看板/验证用的检索评测摘要。

    降幅门：任一域 nDCG@10 低于 baseline 对应值 * (1 - 5%) 即 fail；快照
    生成超过 30 天在无 fail 时标 warn（旧但仍可用的事实，不是新结论）。
    """
    base_payload: dict[str, Any] = {
        "available": False,
        "url": url,
        "page_url": RETRIEVAL_REPORT_PAGE_URL,
        "status": "unavailable",
        "note": error or "未取得评测快照",
    }
    if not isinstance(raw, dict):
        return base_payload

    core = raw.get("core") or {}
    per_domain = core.get("per_domain") or {}
    baseline = raw.get("baseline") or {}
    baseline_domains = baseline.get("domains") or {}
    metric = str(core.get("metric") or "ndcg@10")
    macro = core.get("macro")
    generated_at = raw.get("generated_at") or ""
    source_sha = raw.get("source_sha") or ""
    golden = raw.get("golden") or {}

    now = now or datetime.now(timezone.utc)
    generated_dt = _parse_dt(generated_at)
    age_days: float | None = None
    if generated_dt is not None:
        age_days = round((now - generated_dt).total_seconds() / 86400.0, 1)
    stale = age_days is None or age_days > RETRIEVAL_STALE_DAYS

    deltas: dict[str, dict[str, Any]] = {}
    violations: list[str] = []
    for domain, value in per_domain.items():
        if not isinstance(value, (int, float)):
            continue
        base_val = (baseline_domains.get(domain) or {}).get(metric) if metric else None
        if base_val is None:
            base_val = (baseline_domains.get(domain) or {}).get("ndcg10")
        delta = None
        rel_delta = None
        if isinstance(base_val, (int, float)) and base_val > 0:
            delta = round(float(value) - float(base_val), 4)
            rel_delta = round((float(value) - float(base_val)) / float(base_val), 4)
            if float(value) < float(base_val) * (1.0 - RETRIEVAL_DROP_THRESHOLD) - 1e-12:
                violations.append(
                    f"{domain} {metric} {float(value):.4f} < baseline {float(base_val):.4f} 的 95%"
                )
        deltas[domain] = {
            "current": value,
            "baseline": base_val,
            "delta": delta,
            "relative_delta": rel_delta,
        }

    baseline_macro = None
    base_values = [
        d["ndcg10"]
        for d in baseline_domains.values()
        if isinstance(d, dict) and isinstance(d.get("ndcg10"), (int, float))
    ]
    if base_values and metric == "ndcg@10":
        baseline_macro = round(sum(base_values) / len(base_values), 4)

    status = "fail" if violations else ("warn" if stale else "ok")
    note_parts: list[str] = []
    if violations:
        note_parts.append("低于 5% 相对降幅门：" + "；".join(violations))
    if stale:
        note_parts.append(
            f"评测快照生成于 {generated_at[:10] or '未知日期'}（已 {age_days} 天），不是当前发布版本的实时复跑"
        )
    if not note_parts:
        note_parts.append("金集评测在 5% 降幅门内且快照未过期")

    return {
        "available": True,
        "url": url,
        "page_url": RETRIEVAL_REPORT_PAGE_URL,
        "status": status,
        "metric": metric,
        "macro": macro,
        "baseline_macro": baseline_macro,
        "per_domain": per_domain,
        "deltas": deltas,
        "golden": golden,
        "generated_at": generated_at,
        "source_sha": source_sha,
        "age_days": age_days,
        "stale": stale,
        "violations": violations,
        "note": "；".join(note_parts),
    }


# ── 数据库聚合 -------------------------------------------------------------


def _iso(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(CST).isoformat(timespec="seconds")
    return str(value)


def _as_json(v: Any, fallback: Any) -> Any:
    if v is None:
        return fallback
    if isinstance(v, str):
        try:
            return json.loads(v)
        except ValueError:
            return fallback
    return v


def _fmt_pct(value: Any) -> str:
    if isinstance(value, (int, float)):
        return f"{float(value) * 100:.2f}%"
    return "—"


def _quality_status(name: str, metric: dict[str, Any], quality_mod: Any) -> str:
    value = metric.get("value")
    if name == "review_lag":
        pending = metric.get("pending")
        if pending == 0:
            return "ok"
        if value is None:
            return "ok" if not metric.get("over_threshold") else "warn"
        return "warn" if metric.get("over_threshold") else "ok"
    if name == "judge":
        if metric.get("probed") is False or value is None:
            return "unknown"
        return "ok" if value == 1 else "fail"
    if name == "template":
        if value is None:
            return "unknown"
        return "ok" if value >= 1 else "fail"
    if value is None:
        return "unknown"
    below = quality_mod.below_threshold(name, metric)
    return "fail" if below else "ok"


def _quality_display(name: str, metric: dict[str, Any]) -> str:
    value = metric.get("value")
    if name == "review_lag":
        pending = metric.get("pending")
        if pending == 0:
            return "0 条待确认"
        return f"{float(value):.1f} 小时" if isinstance(value, (int, float)) else "—"
    if name == "judge":
        if metric.get("probed") is False or value is None:
            return "未实探"
        return "健康" if value == 1 else "异常"
    if value is None:
        return "—"
    return _fmt_pct(value)


def collect_domain_quality(
    conn: Any,
    domain_key: str = "legal",
    probed: dict[str, Any] | None = None,
) -> dict[str, Any]:
    from ..bench import quality, template_readiness

    domain = conn.execute(
        "SELECT id, key, name, path, template_id FROM domains "
        "WHERE key = %s AND archived_at IS NULL",
        (domain_key,),
    ).fetchone()
    if not domain:
        return {
            "domain": None,
            "status": "unavailable",
            "metrics": [],
            "note": f"域 {domain_key!r} 不存在或已归档",
        }
    anchored = conn.execute(
        "SELECT schema FROM ontology_templates WHERE id = %s",
        (domain["template_id"],),
    ).fetchone()
    schema = _as_json((anchored or {}).get("schema"), {})
    if not isinstance(schema, dict):
        schema = {}
    metrics_raw = quality.all_metrics(
        conn,
        domain_key=domain_key,
        namespace=domain["path"],
        probed=probed,
        template_readiness=template_readiness.readiness(
            conn, domain_path=domain["path"], schema=schema
        ),
    )

    items: list[dict[str, Any]] = []
    counts = {"ok": 0, "warn": 0, "fail": 0, "unknown": 0, "na": 0}
    for name in QUALITY_ORDER:
        metric = metrics_raw.get(name) or {}
        status = _quality_status(name, metric, quality)
        how = metric.get("how") or ""
        target = QUALITY_TARGETS.get(name, "")
        display = _quality_display(name, metric)
        if name == "crosswalk" and domain_key == "legal":
            # Legal domain aligns externally via standard-alignment (91 rows)
            # and corpus.doc_id, not via crosswalk rows. Keep the measured
            # number visible but do not fail the domain on an inapplicable gate.
            status = "na"
            display = f"{_fmt_pct(metric.get('value'))}（不适用）"
            target = "不适用"
            how = (
                "法律域外部对齐走 standard-alignment（91 条）与 corpus.doc_id；"
                "crosswalk 覆盖率不适用于本域，不按 50% 门判定"
            )
        counts[status] = counts.get(status, 0) + 1
        items.append(
            {
                "id": name,
                "label": QUALITY_LABELS.get(name, name),
                "value": metric.get("value"),
                "display": display,
                "target": target,
                "status": status,
                "how": how,
                "numerator": metric.get("numerator"),
                "denominator": metric.get("denominator"),
            }
        )
    status = "fail" if counts["fail"] else ("warn" if counts["warn"] else "ok")
    return {
        "domain": {
            "key": domain["key"],
            "name": domain["name"],
            "path": domain["path"],
        },
        "status": status,
        "counts": counts,
        "metrics": items,
        "note": "",
    }


def collect_workbench(conn: Any) -> dict[str, Any]:
    """良律工作台四表（事项/材料/运行/技能）的只读汇总。"""
    try:
        matters = conn.execute(
            "SELECT count(*) AS total, "
            "count(*) FILTER (WHERE status = 'open') AS open, "
            "count(*) FILTER (WHERE status = 'archived') AS archived "
            "FROM ws_matters"
        ).fetchone()
        materials = conn.execute(
            "SELECT count(*) AS total, "
            "count(*) FILTER (WHERE text_status = 'extracted') AS extracted, "
            "count(*) FILTER (WHERE text_status = 'unavailable') AS unavailable, "
            "count(*) FILTER (WHERE text_status = 'empty') AS empty "
            "FROM ws_materials"
        ).fetchone()
        runs = conn.execute(
            "SELECT count(*) AS total, "
            "count(*) FILTER (WHERE status = 'done') AS done, "
            "count(*) FILTER (WHERE status = 'failed') AS failed, "
            "count(*) FILTER (WHERE status IN ('pending', 'running')) AS active "
            "FROM ws_runs"
        ).fetchone()
        by_kind = conn.execute(
            "SELECT kind, status, count(*) AS n FROM ws_runs "
            "GROUP BY kind, status ORDER BY kind, status"
        ).fetchall()
        skills = conn.execute(
            "SELECT count(*) AS total, count(*) FILTER (WHERE shared) AS shared "
            "FROM ws_skills"
        ).fetchone()
        citation_rows = conn.execute("SELECT citations FROM ws_runs").fetchall()
    except Exception as exc:  # noqa: BLE001 - 表缺失/库异常要显示为不可用，不 500
        return {
            "available": False,
            "note": f"{type(exc).__name__}: {str(exc)[:160]}",
            "matters": {"total": 0, "open": 0, "archived": 0},
            "materials": {"total": 0, "extracted": 0, "unavailable": 0, "empty": 0},
            "runs": {"total": 0, "done": 0, "failed": 0, "active": 0, "by_kind": []},
            "citations": {"total": 0, "ok": 0, "warn": 0, "fail": 0, "unverified": 0},
            "skills": {"total": 0, "shared": 0},
        }

    citation_counts = {"total": 0, "ok": 0, "warn": 0, "fail": 0, "unverified": 0}
    for row in citation_rows:
        items = _as_json(row.get("citations"), [])
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            citation_counts["total"] += 1
            verdict = str(item.get("verdict") or "unverified")
            citation_counts[verdict if verdict in citation_counts else "unverified"] += 1

    return {
        "available": True,
        "note": "",
        "matters": dict(matters) if matters else {"total": 0, "open": 0, "archived": 0},
        "materials": dict(materials) if materials else {},
        "runs": {
            **(dict(runs) if runs else {"total": 0, "done": 0, "failed": 0, "active": 0}),
            "by_kind": [dict(r) for r in by_kind],
        },
        "citations": citation_counts,
        "skills": dict(skills) if skills else {"total": 0, "shared": 0},
    }


def collect_pipeline(conn: Any) -> dict[str, Any]:
    try:
        row = conn.execute(
            "SELECT count(*) AS total_runs, "
            "count(*) FILTER (WHERE all_pass = 1) AS all_pass_count, "
            "COALESCE(AVG(n_passed::float / NULLIF(n_criteria, 0)), 0) AS avg_pass_rate, "
            "count(DISTINCT contract_type) AS distinct_types, "
            "max(created_at) AS last_run_at "
            "FROM pipeline_runs"
        ).fetchone()
    except Exception as exc:  # noqa: BLE001
        return {
            "available": False,
            "note": f"{type(exc).__name__}: {str(exc)[:160]}",
            "total_runs": 0,
            "all_pass_count": 0,
            "avg_pass_rate": 0.0,
            "distinct_types": 0,
            "last_run_at": None,
        }
    data = dict(row) if row else {}
    data["avg_pass_rate"] = float(data.get("avg_pass_rate") or 0.0)
    data["last_run_at"] = _iso(data.get("last_run_at"))
    data["available"] = True
    return data


# ── 指标与验证清单 ---------------------------------------------------------


def _status_counts(checks: list[dict[str, Any]]) -> dict[str, int]:
    out: dict[str, int] = {}
    for c in checks:
        out[c["status"]] = out.get(c["status"], 0) + 1
    return out


def _build_kpis(
    health: list[dict[str, Any]],
    workbench: dict[str, Any],
    pipeline: dict[str, Any],
    domain_quality: dict[str, Any],
    retrieval: dict[str, Any],
    cronjobs: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    core = [h for h in health if h.get("group") == "核心服务"]
    core_fail = [h for h in core if h["status"] != "ok"]
    workbench_runs = int((workbench.get("runs") or {}).get("total") or 0)
    citations_total = int((workbench.get("citations") or {}).get("total") or 0)
    dq_counts = domain_quality.get("counts") or {}
    dq_ok = int(dq_counts.get("ok") or 0)
    dq_bad = int(dq_counts.get("fail") or 0) + int(dq_counts.get("warn") or 0)
    dq_na = int(dq_counts.get("na") or 0)
    dq_status = "fail" if int(dq_counts.get("fail") or 0) else (
        "warn" if int(dq_counts.get("warn") or 0) else ("ok" if dq_ok else "unknown")
    )
    retrieval_ok = bool(retrieval.get("available"))
    retrieval_status = retrieval.get("status") if retrieval_ok else "unknown"
    pipeline_total = int(pipeline.get("total_runs") or 0)
    cronjobs = cronjobs or {}
    cj_items = cronjobs.get("items") or []
    cj_counts = cronjobs.get("counts") or {}
    cj_ok = int(cj_counts.get("ok") or 0)
    if not cronjobs.get("available"):
        cj_kpi_status, cj_value = "unknown", "—"
    else:
        cj_kpi_status = "fail" if cj_counts.get("fail") else ("warn" if cj_counts.get("warn") else "ok")
        cj_value = f"{cj_ok}/{len(cj_items)}"

    return [
        {
            "id": "services",
            "label": "核心服务健康",
            "value": f"{len(core) - len(core_fail)}/{len(core)}",
            "status": "ok" if core and not core_fail else ("fail" if core else "unknown"),
            "hint": "良律工作台 · MCP · 法律检索 · 识律 · 法条 RAG",
        },
        {
            "id": "workbench_matters",
            "label": "事项数",
            "value": int((workbench.get("matters") or {}).get("total") or 0),
            "status": "ok" if int((workbench.get("matters") or {}).get("total") or 0) > 0 else "unknown",
            "hint": "ws_matters 当前存量",
        },
        {
            "id": "workbench_runs",
            "label": "工作台运行",
            "value": workbench_runs,
            "status": "ok" if workbench_runs > 0 else "unknown",
            "hint": "ws_runs（审查 / 批量 / 研究 / 核验）",
        },
        {
            "id": "citations",
            "label": "引证核验条目",
            "value": citations_total,
            "status": "ok" if citations_total > 0 else "unknown",
            "hint": "去重后的 ok / warn / fail / unverified",
        },
        {
            "id": "legal_quality",
            "label": "法律域质量达标",
            "value": f"{dq_ok}/{dq_ok + dq_bad + int(dq_counts.get('unknown') or 0)}",
            "status": dq_status,
            "hint": (
                f"可判定质量比（阈值同 /d/legal/team）"
                + (f"；{dq_na} 项不适用" if dq_na else "")
            ),
        },
        {
            "id": "cronjobs",
            "label": "CronJob 健康",
            "value": cj_value,
            "status": cj_kpi_status,
            "hint": (
                f"{cronjobs.get('namespace') or DEFAULT_K8S_NAMESPACE} 最近一次执行状态"
                if cronjobs.get("available")
                else "未取得 K8s CronJob 状态"
            ),
        },
        {
            "id": "retrieval",
            "label": "检索 nDCG@10 宏平均",
            "value": f"{float(retrieval['macro']):.4f}" if retrieval_ok and isinstance(retrieval.get("macro"), (int, float)) else "—",
            "status": retrieval_status,
            "hint": (
                f"金集 {((retrieval.get('golden') or {}).get('total') or '—')} 条；"
                f"快照 {str(retrieval.get('generated_at') or '')[:10] or '未知'}"
                if retrieval_ok else "公开评测快照不可用"
            ),
        },
        {
            "id": "pipeline",
            "label": "合同起草评测均通过率",
            "value": f"{float(pipeline.get('avg_pass_rate') or 0) * 100:.1f}%" if pipeline_total else "—",
            "status": "ok" if pipeline_total else "unknown",
            "hint": f"{int(pipeline.get('all_pass_count') or 0)}/{pipeline_total} 全过",
        },
    ]


def _build_checks(
    health: list[dict[str, Any]],
    workbench: dict[str, Any],
    domain_quality: dict[str, Any],
    retrieval: dict[str, Any],
    cronjobs: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = []

    core = [h for h in health if h.get("group") == "核心服务"]
    core_fail = [h["label"] for h in core if h["status"] != "ok"]
    checks.append(
        {
            "id": "service_health",
            "label": "核心服务探针",
            "status": "pass" if core and not core_fail else "fail",
            "detail": (
                f"{len(core)} 个核心服务全部可达"
                if core and not core_fail
                else "不可达：" + "、".join(core_fail or ["未配置探针"])
            ),
            "evidence": "GET /api/solution/legal/metrics → health[]",
        }
    )

    dq_counts = domain_quality.get("counts") or {}
    bad_items = [
        f"{m['label']} {m['display']}（目标 {m['target']}）"
        for m in domain_quality.get("metrics") or []
        if m["status"] in ("fail", "warn")
    ]
    if not domain_quality.get("domain"):
        dq_status, dq_detail = "unknown", domain_quality.get("note") or "法律域不存在"
    elif dq_counts.get("fail"):
        dq_status = "fail"
        dq_detail = "不达标 / 超阈值：" + "；".join(bad_items)
    elif dq_counts.get("warn"):
        dq_status = "warn"
        dq_detail = "需关注：" + "；".join(bad_items)
    else:
        dq_status = "pass"
        dq_detail = "质量比均在阈值内"
    unknown_quality = int(dq_counts.get("unknown") or 0)
    if unknown_quality and dq_status in ("pass", "warn"):
        dq_detail += f"；另有 {unknown_quality} 项未实探/无物可算"
    na_quality = int(dq_counts.get("na") or 0)
    if na_quality:
        dq_detail += f"；{na_quality} 项不适用（见质量表口径）"
    checks.append(
        {
            "id": "legal_domain_quality",
            "label": "法律域质量指标",
            "status": dq_status,
            "detail": dq_detail,
            "evidence": "/d/legal/team 同源 quality.all_metrics（域=legal）",
        }
    )

    matters_total = int((workbench.get("matters") or {}).get("total") or 0)
    runs_total = int((workbench.get("runs") or {}).get("total") or 0)
    if workbench.get("available") is False:
        wb_status, wb_detail = "fail", workbench.get("note") or "工作台库表不可读"
    elif matters_total == 0 and runs_total == 0:
        wb_status = "warn"
        wb_detail = "线上尚无真实事项/运行数据（ws_matters=0, ws_runs=0），全链路只能靠离线/临时数据验证"
    elif matters_total > 0 and runs_total > 0:
        wb_status = "pass"
        wb_detail = f"事项 {matters_total} 个、运行 {runs_total} 次"
    else:
        wb_status = "warn"
        wb_detail = f"事项 {matters_total} 个、运行 {runs_total} 次（一侧为空）"
    checks.append(
        {
            "id": "workbench_usage",
            "label": "良律工作台线上使用/验收样本",
            "status": wb_status,
            "detail": wb_detail,
            "evidence": "ws_matters / ws_runs 实时计数",
        }
    )

    if not retrieval.get("available"):
        ret_status = "fail"
        ret_detail = f"公开评测快照不可读：{retrieval.get('note') or 'unknown'}"
    elif retrieval.get("violations"):
        ret_status = "fail"
        ret_detail = "低于 5% 相对降幅门：" + "；".join(retrieval["violations"])
    elif retrieval.get("stale"):
        ret_status = "warn"
        ret_detail = str(retrieval.get("note") or "评测快照已过期")
    else:
        ret_status = "pass"
        ret_detail = str(retrieval.get("note") or "检索评测在阈值内")
    if retrieval.get("available"):
        ret_detail = (
            f"nDCG@10 宏平均 {float(retrieval.get('macro') or 0):.4f}（"
            f"{((retrieval.get('golden') or {}).get('total') or '?')} 条金集，"
            f"source {retrieval.get('source_sha') or '?'}）；" + ret_detail
        )
    checks.append(
        {
            "id": "retrieval_eval",
            "label": "检索评测快照",
            "status": ret_status,
            "detail": ret_detail,
            "evidence": retrieval.get("page_url") or RETRIEVAL_REPORT_PAGE_URL,
        }
    )

    cronjobs = cronjobs or {}
    cj_items = cronjobs.get("items") or []
    cj_counts = cronjobs.get("counts") or {}
    if not cronjobs.get("available"):
        cj_status = "warn"
        cj_detail = str(cronjobs.get("note") or "未取得 K8s CronJob 状态")
    elif cj_counts.get("fail"):
        bad_cj = [i for i in cj_items if i.get("status") == "fail"]
        cj_status = "fail"
        cj_detail = "失败：" + "；".join(
            f"{i['name']}（{i.get('note')}）" for i in bad_cj
        )
    elif cj_counts.get("warn"):
        cj_status = "warn"
        cj_detail = "需关注：" + "、".join(
            f"{i['name']}（{i.get('note')}）" for i in cj_items if i.get("status") == "warn"
        )
    else:
        cj_status = "pass"
        cj_detail = f"{len(cj_items)} 个 CronJob 最近一次执行均正常"
    if cronjobs.get("available") and cj_counts.get("ok") and cj_counts.get("fail"):
        cj_detail += f"；{cj_counts.get('ok')} 个正常"
    checks.append(
        {
            "id": "cronjobs_health",
            "label": "K8s CronJob 健康",
            "status": cj_status,
            "detail": cj_detail,
            "evidence": f"batch/v1 cronjobs+jobs（{cronjobs.get('namespace') or DEFAULT_K8S_NAMESPACE} namespace）",
        }
    )

    token = next((h for h in health if h.get("id") == "token-gateway"), None)
    if token is None:
        llm_status, llm_detail = "unknown", "未配置统一模型网关探针"
    elif token["status"] == "ok":
        llm_status, llm_detail = "pass", "token.finddatatech.cloud/health 200"
    elif token.get("http_status") == 503:
        llm_status = "blocked"
        llm_detail = (
            "token.finddatatech.cloud/health HTTP 503，真实 LLM 的 "
            "review_table / batch_review 端到端验证暂不可跑"
        )
    else:
        llm_status, llm_detail = "fail", f"统一模型网关不可用：{token.get('note') or token.get('http_status')}"
    checks.append(
        {
            "id": "llm_upstream",
            "label": "真实 LLM 端到端验证前置",
            "status": llm_status,
            "detail": llm_detail,
            "evidence": token.get("url") if token else "未配置探针",
        }
    )

    return checks


def collect_legal_metrics(
    conn: Any, observations: dict[str, Any] | None = None
) -> dict[str, Any]:
    """组装法律领域解决方案的管理快照。"""
    obs = observations if observations is not None else fetch_observations()
    health = list(obs.get("health") or [])
    retrieval = summarize_retrieval(
        obs.get("retrieval_raw"),
        str(obs.get("retrieval_error") or ""),
        url=str(obs.get("retrieval_url") or DEFAULT_RETRIEVAL_REPORT_URL),
    )
    if "judge_probed" in obs:
        judge_probed = obs.get("judge_probed")
    else:
        judge_probed = probe_judge_health()
    domain_quality = collect_domain_quality(conn, "legal", probed=judge_probed)
    cronjobs = summarize_cronjobs(
        obs.get("cronjobs_raw"), str(obs.get("cronjobs_error") or "")
    )
    workbench = collect_workbench(conn)
    pipeline = collect_pipeline(conn)
    kpis = _build_kpis(health, workbench, pipeline, domain_quality, retrieval, cronjobs)
    checks = _build_checks(health, workbench, domain_quality, retrieval, cronjobs)
    counts = _status_counts(checks)
    if counts.get("fail"):
        overall = "attention"
    elif counts.get("warn") or counts.get("blocked") or counts.get("unknown"):
        overall = "attention"
    else:
        overall = "healthy"
    return {
        "schema": "legal-solution-metrics/v1",
        "solution": "legal",
        "title": "法律领域解决方案",
        "as_of": datetime.now(CST).isoformat(timespec="seconds"),
        "overall": {"status": overall, "checks": counts},
        "health": health,
        "kpis": kpis,
        "workbench": workbench,
        "pipeline": pipeline,
        "domain_quality": domain_quality,
        "cronjobs": cronjobs,
        "retrieval": retrieval,
        "verification": {"checks": checks},
        "links": {
            "workbench": LEGAL_WORKBENCH_URL,
            "domain_team": LEGAL_DOMAIN_TEAM_URL,
            "pipeline_dashboard": PIPELINE_DASHBOARD_URL,
            "retrieval_report": RETRIEVAL_REPORT_PAGE_URL,
        },
        "caveats": [
            "K8s CronJob 状态读自集群 batch/v1 API（law-bench namespace，只读 RBAC）；本地/集群外无 SA token 时显示 unknown",
            "judge 健康通过一次真实 chat/completions（max_tokens=1）实探；未配置 judge 环境变量时显示 unknown，接口失败显示 fail",
            "法律域 crosswalk 覆盖率标记为不适用：法律实体外部对齐走 standard-alignment 与 corpus.doc_id，不按 50% 门判定",
            "检索评测来自 bench 公开报告快照，不替代发布前复跑；快照超过 30 天标 warn",
        ],
    }