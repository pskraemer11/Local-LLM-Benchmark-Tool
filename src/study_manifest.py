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
import re
from typing import TYPE_CHECKING, Any, NamedTuple

from comparison_manifest import (
    _package_version,
    _select_stratified_tasks,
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
    """Select MATH-500 document ordinals, stratified by subject metadata.

    The launcher drives the frozen ordinals through lm-eval's ``--samples``
    (run_benchmarks.run_lmeval/_build_lmeval_cmd), which is why ordinals are
    frozen instead of a limit: ``--limit`` can only truncate to doc:0..N-1,
    while ``--samples`` accepts a task-to-index mapping for arbitrary
    document sets. Subjects are heavily imbalanced (Algebra 124 ... Counting &
    Probability 38), so a first-N slice would cover only the dataset's early
    ordering; the repo's shared selection contract (custom_benchmark.subsample_tasks,
    mirrored by comparison_manifest._select_stratified_tasks) keeps every subject
    represented. Without subject metadata, evenly spaced ordinals are used
    instead of a doc:0..N truncation for the same reason.
    """
    if sample_size < 1:
        raise ValueError("sample_size must be positive")
    if sample_size >= len(docs):
        return list(range(len(docs)))
    if docs and all(isinstance(doc.get("subject"), str) and doc.get("subject") for doc in docs):
        annotated = [dict(doc, _group=str(doc["subject"]), _ordinal=ordinal) for ordinal, doc in enumerate(docs)]
        selected = _select_stratified_tasks(annotated, sample_size, seed)
        return [int(doc["_ordinal"]) for doc in selected]
    return [(index * len(docs)) // sample_size for index in range(sample_size)]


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
            indices.append(int(doc_id.removeprefix("doc:")))
        except ValueError as exc:
            raise ValueError(f"MATH-500 manifest entry has a non-numeric doc ordinal: {doc_id}") from exc
    if len(set(indices)) != len(indices):
        raise ValueError("MATH-500 manifest entry has duplicate doc ordinals")
    return {task: indices}


def build_arc_entries(
    docs: list[dict[str, Any]],
    sample_size: int,
    doc_to_text: Callable[[dict[str, Any]], str],
) -> list[dict[str, Any]]:
    """Freeze the first N ARC docs (positional contract of run_lmeval --limit)."""
    return [
        {"id": f"doc:{ordinal}", "prompt_sha256": prompt_sha256(doc_to_text(docs[ordinal]))}
        for ordinal in range(min(sample_size, len(docs)))
    ]


def _load_lmeval_docs(project_root: Path) -> LmevalDocs:
    """Load the lmeval task docs exactly as run_lmeval sees them.

    minerva_math500 resolves through the repo task dir (the same
    ``--include_path`` the launcher passes, overriding the installed copy);
    arc_challenge_chat comes from the installed lm_eval package.
    """
    from lm_eval.tasks import TaskManager

    include_path = str(project_root.resolve() / "lm_eval_tasks")
    math_task = TaskManager(include_path=include_path).load("minerva_math500")["tasks"]["minerva_math500"]
    arc_task = TaskManager().load("arc_challenge_chat")["tasks"]["arc_challenge_chat"]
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
) -> dict[str, Any]:
    """Freeze the A4 dataset: sample_size tasks per dataset contract."""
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
    math_entries = build_math500_entries(
        docs.math500_docs,
        select_math500_ordinals(docs.math500_docs, sample_size, seed),
        docs.math500_doc_to_text,
    )
    arc_entries = build_arc_entries(docs.arc_docs, sample_size, docs.arc_doc_to_text)
    ds1000_entries = build_custom_entries(ds1000_tasks)
    codereval_entries = build_custom_entries(codereval_tasks)
    return {
        "format": FORMAT,
        "variant": "A4",
        "sample_size": sample_size,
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
                "selection_contract": "subject-stratified ordinals via the shared stratified-selection contract",
                "enforcement": MATH500_ENFORCEMENT,
                "docs": math_entries,
            },
            "ARC-Challenge": {
                "benchmark": "ARC-Challenge",
                "task": "arc_challenge_chat",
                "package_version": _package_version("lm-eval"),
                "selection_contract": "first N test docs (positional), verified from lm_eval sample logs",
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
