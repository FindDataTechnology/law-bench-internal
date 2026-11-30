"""External benchmark adoption: import a suite, run it, land one verdict.

An external suite is a task set + gold. We do NOT re-implement the suite's own
scoring framework; we run a small, closed set of deterministic scorers over
*predictions someone else produced* and write exactly one verdict row through the
existing ledger (``channel='external-suite'``). That keeps the runner offline and
reproducible — no model call lives here, so the same predictions always yield the
same verdict.

Rules the spec pins, enforced here:

* a suite must carry ``license`` / ``provenance`` / ``upstream_pin`` — an asset of
  unknown origin is refused, and those fields enter the content digest so two
  "same name, different upstream" suites never share a digest;
* a task the scorer could not evaluate (error/timeout/unknown scorer) is
  ``inconclusive``, never ``fail``;
* gold must be isolated from the generation side: if any gold text appears in the
  generation inputs handed to the runner, the run is refused (the check exists so
  the isolation is a tested predicate, not an assumption).

Pure: no DB, no network, no clock. The script ``scripts/run_external_suite.py``
does the one write.
"""

from __future__ import annotations

import re
from typing import Any, Mapping, Optional, Sequence

#: Scorers, closed. Each takes (gold, prediction) -> bool.
SCORERS = ("exact", "contains")

#: Fields a suite manifest must carry. ``tasks`` holds the task list.
SUITE_REQUIRED = ("name", "version", "license", "provenance", "upstream_pin")

#: License values that mean "not cleared for a commercial claim".
_UNCLEARED = ("UNVERIFIED", "UNKNOWN", "UNLICENSED")


class ExternalSuiteError(ValueError):
    """A suite manifest, task, or prediction set is malformed."""


def _blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


_WS = re.compile(r"\s+")


def _norm(text: Any) -> str:
    return _WS.sub(" ", str(text or "").strip().lower())


def validate_external_suite(manifest: Any) -> list[str]:
    """Every problem with a suite manifest; empty list means valid."""
    if not isinstance(manifest, dict):
        return ["suite manifest must be a JSON object"]
    problems: list[str] = []
    for field in SUITE_REQUIRED:
        if _blank(manifest.get(field)):
            problems.append(f"suite requires a non-empty {field!r}")

    tasks = manifest.get("tasks")
    if not isinstance(tasks, list) or not tasks:
        problems.append("suite requires a non-empty 'tasks' list")
        return problems
    seen: set[str] = set()
    for i, task in enumerate(tasks):
        if not isinstance(task, dict):
            problems.append(f"task[{i}] must be an object")
            continue
        tid = task.get("id")
        if _blank(tid):
            problems.append(f"task[{i}] requires a non-empty 'id'")
        elif str(tid) in seen:
            problems.append(f"task id {tid!r} is duplicated")
        else:
            seen.add(str(tid))
        if task.get("scorer") not in SCORERS:
            problems.append(
                f"task {tid!r} scorer {task.get('scorer')!r} is not one of {list(SCORERS)}"
            )
        if _blank(task.get("gold")):
            problems.append(f"task {tid!r} requires a non-empty 'gold'")
    return problems


def license_problem(manifest: Mapping[str, Any], *, commercial: bool) -> Optional[str]:
    """Why this suite's license blocks the requested use, or ``None``.

    A non-commercial run only needs a declared license (validated elsewhere); a
    commercial claim additionally refuses an explicitly uncleared one.
    """
    license_ = str(manifest.get("license") or "").strip()
    if commercial and license_.upper() in _UNCLEARED:
        return f"license {license_!r} is not cleared for commercial use"
    return None


def score_task(task: Mapping[str, Any], prediction: Any) -> str:
    """``pass`` / ``fail`` for one task, or raise ``ExternalSuiteError``.

    A malformed task or unknown scorer is an error (the caller turns it into
    ``inconclusive``), never a silent ``fail``.
    """
    scorer = task.get("scorer")
    if scorer not in SCORERS:
        raise ExternalSuiteError(
            f"task {task.get('id')!r} scorer {scorer!r} is not one of {list(SCORERS)}"
        )
    gold = task.get("gold")
    if _blank(gold):
        raise ExternalSuiteError(f"task {task.get('id')!r} has no gold")
    g = _norm(gold)
    p = _norm(prediction)
    if scorer == "exact":
        return "pass" if p == g else "fail"
    # contains: the gold answer must appear in the prediction.
    return "pass" if g and g in p else "fail"


def aggregate_outcome(task_outcomes: Sequence[str]) -> str:
    """Fold per-task outcomes into one verdict outcome.

    Any ``fail`` dominates → ``fail``; else any ``inconclusive`` → ``inconclusive``;
    else ``pass``. An empty run is ``inconclusive`` (nothing was judged), never
    ``pass``.
    """
    outcomes = list(task_outcomes)
    if not outcomes:
        return "inconclusive"
    if "fail" in outcomes:
        return "fail"
    if "inconclusive" in outcomes:
        return "inconclusive"
    return "pass"


def gold_isolation_problem(
    manifest: Mapping[str, Any], generation_inputs: Sequence[str]
) -> Optional[str]:
    """Refuse the run if any gold text leaks into the generation inputs.

    ``generation_inputs`` are the prompts/inputs the predictions were produced
    from. If a task's gold string appears in any of them, evaluation is
    contaminated (the answer was in the prompt) and the run must not count.
    """
    golds = [
        _norm(t.get("gold"))
        for t in manifest.get("tasks", [])
        if isinstance(t, dict) and not _blank(t.get("gold"))
    ]
    for gi in generation_inputs:
        needle = _norm(gi)
        for g in golds:
            if g and g in needle:
                return (
                    "金标隔离被破坏：某任务 gold 出现在生成输入里，"
                    "该运行不能计入（评测被污染）"
                )
    return None


def validate_predictions(
    manifest: Mapping[str, Any], predictions: Mapping[str, Any]
) -> list[str]:
    """Every problem with a predictions map (task id -> model output)."""
    problems: list[str] = []
    ids = {str(t.get("id")) for t in manifest.get("tasks", []) if isinstance(t, dict)}
    missing = sorted(ids - set(map(str, predictions)))
    extra = sorted(set(map(str, predictions)) - ids)
    if missing:
        problems.append(f"predictions missing task id(s): {missing}")
    if extra:
        problems.append(f"predictions has unknown task id(s): {extra}")
    return problems


def suite_digest(manifest: Mapping[str, Any]) -> str:
    """Content-only digest of a suite, via the shared canonical-digest recipe.

    License / provenance / upstream_pin are included on purpose: two suites with
    the same name and tasks but a different upstream are not the same ruler.
    Tasks are ordered by id so row order in the file cannot flip the digest.
    """
    from .distribution import canonical_digest

    tasks = sorted(
        [t for t in manifest.get("tasks", []) if isinstance(t, dict)],
        key=lambda t: str(t.get("id")),
    )
    payload = {
        "name": manifest.get("name"),
        "version": manifest.get("version"),
        "license": manifest.get("license"),
        "provenance": manifest.get("provenance"),
        "upstream_pin": manifest.get("upstream_pin"),
        "tasks": tasks,
    }
    return canonical_digest(payload)


def subject_of_predictions(predictions: Mapping[str, Any]) -> dict:
    """The evaluated object is the prediction set; key/version are its digest."""
    import hashlib
    import json

    body = json.dumps(predictions, sort_keys=True, ensure_ascii=False).encode("utf-8")
    digest = hashlib.sha256(body).hexdigest()
    return {
        "subject_kind": "predictions",
        "subject_key": f"sha256:{digest[:16]}",
        "subject_version": f"sha256:{digest}",
    }


def run_suite(
    manifest: Mapping[str, Any],
    predictions: Mapping[str, Any],
    *,
    generation_inputs: Sequence[str] = (),
    commercial: bool = False,
) -> dict:
    """Validate, score every task, and fold into one outcome.

    Returns ``{"tasks": [...], "outcome", "n_pass", "n_total"}``. Raises
    ``ExternalSuiteError`` when the manifest, predictions, license, or gold
    isolation is bad — a malformed run is refused, not scored as ``fail``.
    """
    problems = validate_external_suite(manifest) + validate_predictions(
        manifest, predictions
    )
    lp = license_problem(manifest, commercial=commercial)
    if lp:
        problems.append(lp)
    iso = gold_isolation_problem(manifest, generation_inputs)
    if iso:
        problems.append(iso)
    if problems:
        raise ExternalSuiteError("; ".join(problems))

    results: list[dict] = []
    for task in manifest.get("tasks", []):
        tid = str(task.get("id"))
        try:
            v = score_task(task, predictions.get(tid))
            results.append(
                {
                    "id": tid,
                    "scorer": task.get("scorer"),
                    "verdict": "PASS" if v == "pass" else "FAIL",
                    "reasoning": f"scorer={task.get('scorer')}",
                }
            )
        except ExternalSuiteError as exc:
            results.append(
                {
                    "id": tid,
                    "scorer": task.get("scorer"),
                    "verdict": "INCONCLUSIVE",
                    "reasoning": str(exc),
                }
            )
    outcomes = [
        "pass"
        if r["verdict"] == "PASS"
        else "inconclusive"
        if r["verdict"] == "INCONCLUSIVE"
        else "fail"
        for r in results
    ]
    return {
        "tasks": results,
        "outcome": aggregate_outcome(outcomes),
        "n_pass": sum(1 for r in results if r["verdict"] == "PASS"),
        "n_total": len(results),
    }
