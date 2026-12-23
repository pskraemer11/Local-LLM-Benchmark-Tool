"""Build the A3/A4 study manifests with frozen IDs, routes and prompt hashes.

A3 freezes the CoderEval reference IDs (from ergebnisse/task_manifest.json)
plus a seeded DS1000 subset, and records each task's evaluation route
(sandbox worker vs DS1000 harness). A4 freezes a seeded sample per dataset
contract across all five pipelines.
"""

from __future__ import annotations

import ast
import hashlib
import json
import random
import re
from typing import TYPE_CHECKING, Any, NamedTuple

from comparison_manifest import (
    _package_version,
    canonical_task_id,
    select_agentic_ids,
    select_custom_tasks,
    sha256_file,
)

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

FORMAT = "benchmark-study-manifest-v1"
CUSTOM_SOURCES = {
    "DS1000": "simple_evals/data_science.jsonl",
    "CoderEval": "simple_evals/codereval_selfcontained.jsonl",
}
TASK_MANIFEST_SOURCE = "ergebnisse/task_manifest.json"
AGENTIC_CONFIG_SOURCE = "src/benchmark_config.py"
ROUTE_WORKER = "worker"
ROUTE_DS1000_HARNESS = "ds1000_harness"
MATH500_ENFORCEMENT = (
    "launcher-driven via lm-eval --samples: run_benchmarks.run_lmeval/_build_lmeval_cmd "
    "pass the frozen ordinals as the task's --samples mapping (mutually exclusive with "
    "--limit) and sort them ascending, because lm-eval walks the sampled docs in dataset "
    "order and recovers the logged doc_id via indices[position]; the run then verifies "
    "the logged doc_id values against this entry's docs as a multiset"
)


class LmevalDocs(NamedTuple):
    """lmeval documents plus their doc_to_text callables.

    Tests inject fixture documents; the default build path loads the real
    lm_eval task docs so prompts match what run_lmeval sends.
    """

    math500_docs: list[dict[str, Any]]
    math500_doc_to_text: Callable[[dict[str, Any]], str]
    arc_docs: list[dict[str, Any]]
    arc_doc_to_text: Callable[[dict[str, Any]], str]


def _has_tests(task: dict[str, Any]) -> bool:
    # Boolean mirror of custom_benchmark.parse_tests_field: strings go
    # through ast.literal_eval, so "[ ]" normalizes to an empty list exactly
    # like "[]" and means "no tests"; any other normalization is non-empty.
    field = task.get("tests")
    if isinstance(field, list):
        return bool(field)
    if isinstance(field, str):
        stripped = field.strip()
        if not stripped or stripped == "[]":
            return False
        try:
            parsed = ast.literal_eval(stripped)
        except (ValueError, SyntaxError):
            return True
        if isinstance(parsed, list):
            return bool(parsed)
        return True
    return False


_SOLUTION_MARKERS = ("# SOLUTION START", "BEGIN SOLUTION\n<code>")


def _prompt_setup_addition(task: dict[str, Any]) -> str:
    # Mirror custom_benchmark._extract_setup_code's prompt handling: the code
    # blocks (or the bare text) before the first SOLUTION marker are appended
    # to the run's setup code, so the harness marker may live in the prompt
    # even when code_context does not define it.
    prompt = task.get("prompt")
    if not isinstance(prompt, str):
        return ""
    for marker in _SOLUTION_MARKERS:
        index = prompt.find(marker)
        if index >= 0:
            prefix = prompt[:index]
            code_blocks = re.findall(r"<code>(.*?)</code>", prefix, re.DOTALL)
            if code_blocks:
                return "\n".join(code_blocks)
            return prefix.strip()
    return ""


def _has_harness_marker(task: dict[str, Any]) -> bool:
    for key in ("code_context", "setup_code"):
        value = task.get(key)
        if isinstance(value, str) and "test_execution" in value:
            return True
    addition = _prompt_setup_addition(task)
    return bool(addition) and "test_execution" in addition


def classify_task_route(task: dict[str, Any]) -> str:
    """Mirror custom_benchmark.evaluate_code's dispatch decision statically.

    evaluate_code takes the DS1000 harness path only when the normalized
    tests list is empty and the setup code (run-derived from ``code_context``
    plus the prompt's pre-SOLUTION code blocks for data_science, the
    ``setup_code`` field for codereval) defines ``test_execution``. Every
    other task is executed by the sandbox worker.
    """
    if not _has_tests(task) and _has_harness_marker(task):
        return ROUTE_DS1000_HARNESS
    return ROUTE_WORKER


def prompt_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def build_custom_entries(tasks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Freeze id, route and raw-prompt hash for each selected custom task.

    The hash covers the raw ``prompt`` field; the wrapper the run builds
    around it is versioned code and varies per model (code_only switch).
    """
    entries: list[dict[str, Any]] = []
    for task in tasks:
        entries.append(
            {
                "id": canonical_task_id(task, int(task["_manifest_ordinal"])),
                "route": classify_task_route(task),
                "prompt_sha256": prompt_sha256(str(task["prompt"])),
            }
        )
    return entries


def select_math500_ordinals(docs: list[dict[str, Any]], sample_size: int, seed: int) -> list[int]:
    """Select MATH-500 ordinals as a seeded random sample, stratified by subject.

    Repo sampling rule (user decision, 23.12.2026): never take the first N
    documents; draw a reproducible random sample from the full population
    (seed recorded in the manifest), unless the sample covers the whole
    population. With subject metadata every subject stratum contributes at
    least one draw, so ``sample_size`` must be at least the subject count;
    the remainder is allocated proportionally to stratum size (largest
    remainder, ties in sorted-subject order). Allocations are capped at the
    stratum size; any surplus is redistributed to strata with remaining
    capacity in the same remainder order. One ``Random(seed)`` sequence
    draws within each stratum in sorted-subject order over ascending
    ordinals, which makes the selection byte-reproducible for a given seed.
    Without subject metadata a plain seeded random sample is drawn.
    The frozen ordinals are driven through lm-eval's ``--samples`` (see
    MATH500_ENFORCEMENT); ``--limit`` could only truncate to doc:0..N-1.
    """
    if sample_size < 1:
        raise ValueError("sample_size must be positive")
    if sample_size >= len(docs):
        return list(range(len(docs)))
    rng = random.Random(seed)
    if docs and all(isinstance(doc.get("subject"), str) and doc.get("subject") for doc in docs):
        groups: dict[str, list[int]] = {}
        for ordinal, doc in enumerate(docs):
            groups.setdefault(str(doc["subject"]), []).append(ordinal)
        subjects = sorted(groups)
        if sample_size < len(subjects):
            raise ValueError(
                "sample_size must cover every subject stratum "
                f"({sample_size} < {len(subjects)} subjects); increase sample_size"
            )
        allocation = dict.fromkeys(subjects, 1)
        remainder = sample_size - len(subjects)
        by_remainder: list[str] = list(subjects)
        if remainder:
            total = len(docs)
            quotas = {subject: (remainder * len(groups[subject])) / total for subject in subjects}
            for subject in subjects:
                allocation[subject] += int(quotas[subject])
            leftover = remainder - sum(int(quotas[subject]) for subject in subjects)
            by_remainder = sorted(subjects, key=lambda s: (-(quotas[s] - int(quotas[s])), s))
            for subject in by_remainder[:leftover]:
                allocation[subject] += 1
        # The base draw plus largest-remainder shares can overshoot a tiny
        # stratum near the full population; cap it and hand the surplus to
        # strata with remaining capacity, largest remainders first.
        excess = 0
        for subject in subjects:
            stratum_size = len(groups[subject])
            if allocation[subject] > stratum_size:
                excess += allocation[subject] - stratum_size
                allocation[subject] = stratum_size
        while excess > 0:
            progressed = False
            for subject in by_remainder:
                if excess == 0:
                    break
                if allocation[subject] < len(groups[subject]):
                    allocation[subject] += 1
                    excess -= 1
                    progressed = True
            if not progressed:
                raise ValueError("sample_size exceeds the total stratum capacity")
        selected: list[int] = []
        for subject in subjects:
            selected.extend(rng.sample(groups[subject], allocation[subject]))
        return selected
    return rng.sample(range(len(docs)), sample_size)


def build_math500_entries(
    docs: list[dict[str, Any]],
    ordinals: list[int],
    doc_to_text: Callable[[dict[str, Any]], str],
) -> list[dict[str, Any]]:
    """Freeze doc id, subject and the lm-eval prompt hash for each ordinal."""
    entries: list[dict[str, Any]] = []
    for ordinal in ordinals:
        doc = docs[ordinal]
        entry: dict[str, Any] = {
            "id": f"doc:{ordinal}",
            "prompt_sha256": prompt_sha256(doc_to_text(doc)),
        }
        subject = doc.get("subject")
        if isinstance(subject, str) and subject:
            entry["subject"] = subject
        entries.append(entry)
    return entries


def math500_samples_from_entry(entry: dict[str, Any]) -> dict[str, list[int]]:
    """Derive the lm-eval ``--samples`` mapping from a frozen MATH-500 entry.

    run_lmeval drives exactly these ordinals and verifies them against the
    lm_eval sample log; this binds the A4 manifest selection to a run without
    touching the other A4 data paths. The manifest's frozen selection order
    is preserved; the launcher (run_benchmarks._resolved_task_samples) sorts
    ascending before the indices reach the lm-eval command line.
    """
    task = entry.get("task")
    docs = entry.get("docs")
    if not isinstance(task, str) or not task or not isinstance(docs, list) or not docs:
        raise ValueError("MATH-500 manifest entry has no task/docs selection to drive")
    indices: list[int] = []
    for doc in docs:
        doc_id = doc.get("id") if isinstance(doc, dict) else None
        if not isinstance(doc_id, str) or not doc_id.startswith("doc:"):
            raise ValueError(f"MATH-500 manifest entry has an invalid doc id: {doc_id!r}")
        try:
            ordinal = int(doc_id.removeprefix("doc:"))
        except ValueError as exc:
            raise ValueError(f"MATH-500 manifest entry has a non-numeric doc ordinal: {doc_id}") from exc
        if ordinal < 0:
            raise ValueError(f"MATH-500 manifest entry has a negative doc ordinal: {doc_id}")
        indices.append(ordinal)
    if len(set(indices)) != len(indices):
        raise ValueError("MATH-500 manifest entry has duplicate doc ordinals")
    return {task: indices}


def build_arc_entries(
    docs: list[dict[str, Any]],
    sample_size: int,
    doc_to_text: Callable[[dict[str, Any]], str],
    seed: int = 42,
) -> list[dict[str, Any]]:
    """Freeze a seeded random sample of ARC docs (never the positional first N).

    Repo sampling rule: draw from the full population with a recorded seed;
    only a sample covering the whole population degenerates to all docs.
    Selection order is the Random(seed) draw order over ascending ordinals.
    """
    if sample_size < 1:
        raise ValueError("sample_size must be positive")
    count = min(sample_size, len(docs))
    if count >= len(docs):
        ordinals = list(range(len(docs)))
    else:
        ordinals = random.Random(seed).sample(range(len(docs)), count)
    return [
        {"id": f"doc:{ordinal}", "prompt_sha256": prompt_sha256(doc_to_text(docs[ordinal]))} for ordinal in ordinals
    ]


def _load_lmeval_docs(project_root: Path) -> LmevalDocs:
    """Load the lmeval task docs exactly as run_lmeval sees them.

    minerva_math500 and arc_challenge_chat resolve through the repo task
    dir (the same ``--include_path`` the launcher passes, overriding the
    installed copies; the ARC copy differs only in its extraction filter,
    its doc_to_text is unchanged).
    """
    from lm_eval.tasks import TaskManager

    include_path = str(project_root.resolve() / "lm_eval_tasks")
    math_task = TaskManager(include_path=include_path).load("minerva_math500")["tasks"]["minerva_math500"]
    arc_task = TaskManager(include_path=include_path).load("arc_challenge_chat")["tasks"]["arc_challenge_chat"]
    return LmevalDocs(
        math500_docs=[dict(doc) for doc in math_task.eval_docs],
        math500_doc_to_text=math_task.doc_to_text,
        arc_docs=[dict(doc) for doc in arc_task.eval_docs],
        arc_doc_to_text=arc_task.doc_to_text,
    )


def _load_coder_eval_reference(path: Path) -> tuple[list[str], str]:
    """Read the frozen CoderEval IDs and source hash from task_manifest.json."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"task_manifest.json cannot be read: {path}: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("manifests"), list):
        raise ValueError(f"task_manifest.json has no manifests list: {path}")
    for manifest in data["manifests"]:
        if isinstance(manifest, dict) and manifest.get("benchmark") == "CoderEval":
            ids = [str(task["id"]) for task in manifest.get("tasks", []) if isinstance(task, dict) and "id" in task]
            source_hash = manifest.get("source_sha256")
            if not ids or not isinstance(source_hash, str):
                raise ValueError(f"CoderEval manifest entry is incomplete: {path}")
            if len(set(ids)) != len(ids):
                raise ValueError(f"CoderEval manifest IDs are not unique: {path}")
            return ids, source_hash
    raise ValueError(f"no CoderEval manifest in task_manifest.json: {path}")


def _count_routes(entries: list[dict[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for entry in entries:
        route = str(entry["route"])
        counts[route] = counts.get(route, 0) + 1
    return counts


def build_a3_manifest(project_root: Path, ds1000_sample_size: int = 18, seed: int = 42) -> dict[str, Any]:
    """Freeze the A3 dataset: all CoderEval reference IDs plus a seeded DS1000 subset."""
    if ds1000_sample_size < 1:
        raise ValueError("ds1000_sample_size must be positive")
    root = project_root.resolve()
    ds1000_source = root / CUSTOM_SOURCES["DS1000"]
    codereval_source = root / CUSTOM_SOURCES["CoderEval"]
    task_manifest_source = root / TASK_MANIFEST_SOURCE
    for path in (ds1000_source, codereval_source, task_manifest_source):
        if not path.is_file():
            raise FileNotFoundError(path)
    reference_ids, reference_hash = _load_coder_eval_reference(task_manifest_source)
    if reference_hash != sha256_file(codereval_source):
        raise ValueError(
            "task_manifest.json CoderEval source_sha256 does not match the current codereval "
            "JSONL; regenerate the task manifest before freezing A3"
        )
    # The reference manifest is the ID authority; the JSONL only supplies the
    # prompts. Requesting len(reference_ids) keeps every (filtered) task, and
    # the comparison below fails if the broken-task filter ever drops an ID.
    codereval_selected = select_custom_tasks(codereval_source, len(reference_ids), seed)
    by_id = {canonical_task_id(task, int(task["_manifest_ordinal"])): task for task in codereval_selected}
    if len(by_id) != len(codereval_selected) or set(by_id) != set(reference_ids):
        raise ValueError("CoderEval JSONL task IDs do not match the frozen task_manifest.json IDs")
    codereval_tasks = [by_id[task_id] for task_id in reference_ids]
    ds1000_tasks = select_custom_tasks(ds1000_source, ds1000_sample_size, seed)
    ds1000_entries = build_custom_entries(ds1000_tasks)
    codereval_entries = build_custom_entries(codereval_tasks)
    return {
        "format": FORMAT,
        "variant": "A3",
        "seed": seed,
        "datasets": {
            "DS1000": {
                "benchmark": "DS1000",
                "source": str(ds1000_source),
                "source_sha256": sha256_file(ds1000_source),
                "selection_contract": "select_custom_tasks: broken-task filter, then stratified subsample",
                "tasks": ds1000_entries,
            },
            "CoderEval": {
                "benchmark": "CoderEval",
                "source": str(codereval_source),
                "source_sha256": sha256_file(codereval_source),
                "task_manifest_source": str(task_manifest_source),
                "task_manifest_source_sha256": sha256_file(task_manifest_source),
                "selection_contract": "all IDs frozen from ergebnisse/task_manifest.json",
                "tasks": codereval_entries,
            },
        },
        "route_counts": _count_routes([*ds1000_entries, *codereval_entries]),
    }


def build_a4_manifest(
    project_root: Path,
    sample_size: int = 5,
    seed: int = 42,
    lmeval_docs: LmevalDocs | None = None,
    math_sample_size: int | None = None,
) -> dict[str, Any]:
    """Freeze the A4 dataset: sample_size tasks per dataset contract.

    MATH-500 is stratified by subject with at least one seeded draw per
    subject when every MATH doc carries a subject; with partial subject
    metadata it is a plain seeded random sample instead. Its effective size
    is then ``max(sample_size, subject_count)``
    unless ``math_sample_size`` is given explicitly (real population: 7
    subjects, hence 7 MATH tasks at the default sample_size of 5). ARC is a
    seeded random sample over the full test population. Every selection
    records its seed and population size in the manifest entry.
    """
    if sample_size < 1:
        raise ValueError("sample_size must be positive")
    root = project_root.resolve()
    ds1000_source = root / CUSTOM_SOURCES["DS1000"]
    codereval_source = root / CUSTOM_SOURCES["CoderEval"]
    config_source = root / AGENTIC_CONFIG_SOURCE
    for path in (ds1000_source, codereval_source, config_source):
        if not path.is_file():
            raise FileNotFoundError(path)
    docs = lmeval_docs if lmeval_docs is not None else _load_lmeval_docs(root)
    ds1000_tasks = select_custom_tasks(ds1000_source, sample_size, seed)
    codereval_tasks = select_custom_tasks(codereval_source, sample_size, seed)
    subject_counts: dict[str, int] = {}
    for doc in docs.math500_docs:
        subject = doc.get("subject")
        if isinstance(subject, str) and subject:
            subject_counts[subject] = subject_counts.get(subject, 0) + 1
    # Stratification only holds when every MATH doc carries a subject;
    # partial metadata falls back to a plain seeded random sample, so the
    # counts stay empty instead of implying a per-subject guarantee.
    all_docs_have_subject = bool(docs.math500_docs) and all(
        isinstance(doc.get("subject"), str) and doc.get("subject") for doc in docs.math500_docs
    )
    if not all_docs_have_subject:
        subject_counts = {}
    if math_sample_size is not None:
        effective_math_size = math_sample_size
    elif subject_counts:
        effective_math_size = max(sample_size, len(subject_counts))
    else:
        effective_math_size = sample_size
    math_entries = build_math500_entries(
        docs.math500_docs,
        select_math500_ordinals(docs.math500_docs, effective_math_size, seed),
        docs.math500_doc_to_text,
    )
    arc_entries = build_arc_entries(docs.arc_docs, sample_size, docs.arc_doc_to_text, seed)
    ds1000_entries = build_custom_entries(ds1000_tasks)
    codereval_entries = build_custom_entries(codereval_tasks)
    math_selection_contract = (
        "stratified seeded random sample: at least one draw per subject "
        f"(seed={seed}); subjects sorted, one Random(seed) sequence"
        if subject_counts
        else "plain seeded random sample (no complete subject metadata)"
    )
    return {
        "format": FORMAT,
        "variant": "A4",
        "sample_size": sample_size,
        "math_sample_size": effective_math_size,
        "seed": seed,
        "datasets": {
            "DS1000": {
                "benchmark": "DS1000",
                "source": str(ds1000_source),
                "source_sha256": sha256_file(ds1000_source),
                "selection_contract": "select_custom_tasks: broken-task filter, then stratified subsample",
                "tasks": ds1000_entries,
            },
            "CoderEval": {
                "benchmark": "CoderEval",
                "source": str(codereval_source),
                "source_sha256": sha256_file(codereval_source),
                "selection_contract": "select_custom_tasks: broken-task filter, then stratified subsample",
                "tasks": codereval_entries,
            },
            "MATH-500": {
                "benchmark": "MATH-500",
                "task": "minerva_math500",
                "doc_source": "HuggingFaceH4/MATH-500",
                "package_version": _package_version("lm-eval"),
                "selection_contract": math_selection_contract,
                "seed": seed,
                "population_size": len(docs.math500_docs),
                "subject_counts": dict(sorted(subject_counts.items())),
                "enforcement": MATH500_ENFORCEMENT,
                "docs": math_entries,
            },
            "ARC-Challenge": {
                "benchmark": "ARC-Challenge",
                "task": "arc_challenge_chat",
                "package_version": _package_version("lm-eval"),
                "selection_contract": (
                    f"seeded random sample over the full test population (seed={seed}), "
                    "driven via lm-eval --samples ordinals and verified from sample logs"
                ),
                "seed": seed,
                "population_size": len(docs.arc_docs),
                "docs": arc_entries,
            },
            "Agentic": {
                "benchmark": "Agentic",
                "source": str(config_source),
                "source_sha256": sha256_file(config_source),
                "scenario_ids": select_agentic_ids(sample_size, seed),
                "selection_contract": "TOOL_EVAL_SCENARIO_IDS random.sample(seed)",
            },
        },
        "route_counts": _count_routes([*ds1000_entries, *codereval_entries]),
    }
