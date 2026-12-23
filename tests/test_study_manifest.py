from __future__ import annotations

import hashlib
import json
import random
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from pathlib import Path

import pytest
from comparison_manifest import select_agentic_ids, select_custom_task_ids, select_custom_tasks
from study_manifest import (
    FORMAT,
    LmevalDocs,
    build_a3_manifest,
    build_a4_manifest,
    build_arc_entries,
    build_math500_entries,
    classify_task_route,
    math500_samples_from_entry,
    select_math500_ordinals,
)


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    content = "\n".join(json.dumps(row) for row in rows) + "\n"
    path.write_text(content, encoding="utf-8")


def _ds1000_rows(count_per_group: int = 3, groups: tuple[str, ...] = ("pandas", "numpy")) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for group in groups:
        for index in range(count_per_group):
            rows.append(
                {
                    "prompt": f"DS1000 task {group}-{index}",
                    "_group": group,
                    "code_context": f"import {group}\nsetup\ntest_execution(code)",
                    "tests": [],
                    "reference_code": "x = 1",
                }
            )
    return rows


def _codereval_rows(count: int = 3) -> list[dict[str, Any]]:
    return [
        {
            "prompt": f"CoderEval task {index}",
            "setup_code": "import math",
            "tests": ["assert f(1) == 1"],
            "entry_point": "f",
        }
        for index in range(count)
    ]


def _write_task_manifest(path: Path, source: Path, ids: list[str]) -> None:
    # Hash the written file bytes (sha256_file semantics); write_text applies
    # CRLF translation on Windows, so hashing the in-memory LF string would
    # not match what the builder reads back from disk.
    manifest = {
        "format": "benchmark-task-manifests-v1",
        "manifests": [
            {
                "format": "benchmark-task-manifest-v1",
                "benchmark": "CoderEval",
                "source": "fixture-source",
                "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
                "task_count": len(ids),
                "tasks": [{"ordinal": index, "id": value} for index, value in enumerate(ids)],
                "prompt_injection_warnings": [],
            }
        ],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def _custom_project(tmp_path: Path, ds1000_rows: list[dict[str, Any]], codereval_rows: list[dict[str, Any]]) -> Path:
    simple_evals = tmp_path / "simple_evals"
    simple_evals.mkdir()
    _write_jsonl(simple_evals / "data_science.jsonl", ds1000_rows)
    codereval_source = simple_evals / "codereval_selfcontained.jsonl"
    _write_jsonl(codereval_source, codereval_rows)
    _write_task_manifest(
        tmp_path / "ergebnisse" / "task_manifest.json",
        codereval_source,
        [str(index) for index in range(len(codereval_rows))],
    )
    src = tmp_path / "src"
    src.mkdir()
    (src / "benchmark_config.py").write_text("TOOL_EVAL_SCENARIO_IDS = []\n", encoding="utf-8")
    return tmp_path


def test_select_custom_tasks_matches_select_custom_task_ids(tmp_path: Path) -> None:
    rows = [*_ds1000_rows(), {"prompt": "broken", "_group": "scipy", "code_context": "interp2d", "tests": []}]
    source = tmp_path / "data_science.jsonl"
    _write_jsonl(source, rows)

    tasks = select_custom_tasks(source, sample_size=3, seed=42)
    ids = select_custom_task_ids(source, sample_size=3, seed=42)

    assert [str(task["_manifest_ordinal"]) for task in tasks] == ids
    assert len(tasks) == 3
    assert all("interp2d" not in str(task.get("code_context", "")) for task in tasks)


def test_classify_task_route_mirrors_evaluate_code_dispatch() -> None:
    assert classify_task_route({"tests": [], "code_context": "test_execution(code)"}) == "ds1000_harness"
    assert classify_task_route({"tests": [], "setup_code": "def test_execution(c): pass"}) == "ds1000_harness"
    assert classify_task_route({"tests": "[]", "code_context": "test_execution(code)"}) == "ds1000_harness"
    assert classify_task_route({"tests": ["assert f(1) == 1"], "setup_code": "import math"}) == "worker"
    assert classify_task_route({"tests": ["assert f(1) == 1"], "code_context": "test_execution(code)"}) == "worker"
    assert classify_task_route({"tests": [], "code_context": "plain namespace task"}) == "worker"
    assert classify_task_route({}) == "worker"


def test_classify_task_route_matches_review_reproducers() -> None:
    # parse_tests_field runs strings through ast.literal_eval, so "[ ]"
    # normalizes to an empty test list exactly like "[]" and the harness
    # marker in code_context decides the route.
    assert classify_task_route({"tests": "[ ]", "code_context": "test_execution(code)"}) == "ds1000_harness"
    # _extract_setup_code appends the prompt's pre-SOLUTION code blocks to the
    # setup, so the harness marker may live in the prompt prefix alone.
    prefix_prompt = "Some task text\n<code>extra = 1\ntest_execution(code)\n</code>\n# SOLUTION START\nsolution"
    assert (
        classify_task_route({"tests": "[]", "code_context": "import numpy as np", "prompt": prefix_prompt})
        == "ds1000_harness"
    )
    # The same marker behind the SOLUTION marker is not part of the setup.
    suffix_prompt = "Some task text\n# SOLUTION START\n<code>test_execution(code)</code>"
    assert (
        classify_task_route({"tests": "[]", "code_context": "import numpy as np", "prompt": suffix_prompt}) == "worker"
    )


def test_select_math500_ordinals_stratifies_by_subject() -> None:
    subjects = ("Algebra", "Geometry", "Number Theory")
    docs = [{"problem": f"problem-{index}", "subject": subjects[index % len(subjects)]} for index in range(9)]

    first = select_math500_ordinals(docs, sample_size=6, seed=42)
    second = select_math500_ordinals(docs, sample_size=6, seed=42)

    assert first == second
    assert len(first) == 6
    assert len(set(first)) == 6
    assert all(0 <= ordinal < len(docs) for ordinal in first)
    assert {docs[ordinal]["subject"] for ordinal in first} == set(subjects)


def test_select_math500_ordinals_seeded_random_without_subject() -> None:
    docs = [{"problem": f"problem-{index}"} for index in range(10)]

    # Repo sampling rule: seeded random draw from the full population,
    # never a positional first-N slice (unless the sample covers it all).
    assert select_math500_ordinals(docs, sample_size=3, seed=42) == random.Random(42).sample(range(10), 3)
    assert select_math500_ordinals(docs, sample_size=3, seed=42) == select_math500_ordinals(
        docs, sample_size=3, seed=42
    )
    assert select_math500_ordinals(docs, sample_size=10, seed=42) == list(range(10))


def test_select_math500_ordinals_guarantees_one_draw_per_subject() -> None:
    subjects = ("Algebra", "Geometry", "Number Theory")
    docs = [{"problem": f"problem-{index}", "subject": subjects[index % len(subjects)]} for index in range(9)]

    one_each = select_math500_ordinals(docs, sample_size=3, seed=42)
    assert len(one_each) == 3
    assert {docs[ordinal]["subject"] for ordinal in one_each} == set(subjects)

    with pytest.raises(ValueError, match="cover every subject"):
        select_math500_ordinals(docs, sample_size=2, seed=42)


def test_select_math500_ordinals_rejects_non_positive_sample_size() -> None:
    docs = [{"problem": "problem-0", "subject": "Algebra"}]

    with pytest.raises(ValueError, match="sample_size must be positive"):
        select_math500_ordinals(docs, sample_size=0, seed=42)
    with pytest.raises(ValueError, match="sample_size must be positive"):
        select_math500_ordinals([], sample_size=0, seed=42)


def test_select_math500_ordinals_caps_tiny_stratum_near_full_population() -> None:
    # A x1 + B x99 at n=99: the uncapped largest-remainder allocation would
    # give the singleton stratum 2 draws and rng.sample would fail.
    docs = [{"problem": "a-0", "subject": "A"}] + [{"problem": f"b-{index}", "subject": "B"} for index in range(99)]

    selected = select_math500_ordinals(docs, sample_size=99, seed=42)

    assert len(selected) == 99
    assert len(set(selected)) == 99
    assert [ordinal for ordinal in selected if docs[ordinal]["subject"] == "A"] == [0]

    # population-1 sample with a singleton stratum
    docs_small = [{"problem": "a-0", "subject": "A"}] + [
        {"problem": f"b-{index}", "subject": "B"} for index in range(49)
    ]
    selected_small = select_math500_ordinals(docs_small, sample_size=49, seed=42)

    assert len(selected_small) == 49
    assert len(set(selected_small)) == 49
    assert [ordinal for ordinal in selected_small if docs_small[ordinal]["subject"] == "A"] == [0]


def test_build_math500_entries_freezes_prompt_hash() -> None:
    docs = [{"problem": f"problem-{index}", "subject": "Algebra"} for index in range(4)]

    def doc_to_text(doc: dict[str, Any]) -> str:
        return f"Solve:\n{doc['problem']}\nAnswer:"

    entries = build_math500_entries(docs, [1, 3], doc_to_text)

    assert [entry["id"] for entry in entries] == ["doc:1", "doc:3"]
    assert entries[0]["subject"] == "Algebra"
    for ordinal, entry in zip((1, 3), entries, strict=True):
        expected = hashlib.sha256(doc_to_text(docs[ordinal]).encode("utf-8")).hexdigest()
        assert entry["prompt_sha256"] == expected


def test_build_arc_entries_is_seeded_random_sample() -> None:
    docs = [{"question": f"question-{index}"} for index in range(6)]

    def doc_to_text(doc: dict[str, Any]) -> str:
        return f"Question: {doc['question']}"

    entries = build_arc_entries(docs, sample_size=3, doc_to_text=doc_to_text, seed=42)

    expected = random.Random(42).sample(range(6), 3)
    assert [entry["id"] for entry in entries] == [f"doc:{ordinal}" for ordinal in expected]
    assert entries[0]["prompt_sha256"] == hashlib.sha256(doc_to_text(docs[expected[0]]).encode("utf-8")).hexdigest()
    # Reproducible for the recorded seed; a full-population sample is all docs.
    again = build_arc_entries(docs, sample_size=3, doc_to_text=doc_to_text, seed=42)
    assert again == entries
    assert [entry["id"] for entry in build_arc_entries(docs, sample_size=6, doc_to_text=doc_to_text)] == [
        f"doc:{index}" for index in range(6)
    ]
    with pytest.raises(ValueError, match="sample_size must be positive"):
        build_arc_entries(docs, sample_size=0, doc_to_text=doc_to_text)


def test_build_a3_manifest_freezes_ids_routes_and_hashes(tmp_path: Path) -> None:
    root = _custom_project(tmp_path, _ds1000_rows(), _codereval_rows())

    manifest = build_a3_manifest(root, ds1000_sample_size=2, seed=42)

    assert manifest["format"] == FORMAT
    assert manifest["variant"] == "A3"
    assert manifest["seed"] == 42
    codereval = manifest["datasets"]["CoderEval"]
    assert [task["id"] for task in codereval["tasks"]] == ["0", "1", "2"]
    assert all(task["route"] == "worker" for task in codereval["tasks"])
    expected_hash = hashlib.sha256(_codereval_rows()[0]["prompt"].encode("utf-8")).hexdigest()
    assert codereval["tasks"][0]["prompt_sha256"] == expected_hash
    ds1000 = manifest["datasets"]["DS1000"]
    assert len(ds1000["tasks"]) == 2
    assert all(task["route"] == "ds1000_harness" for task in ds1000["tasks"])
    assert manifest["route_counts"] == {"ds1000_harness": 2, "worker": 3}
    assert build_a3_manifest(root, ds1000_sample_size=2, seed=42) == manifest


def test_build_a3_manifest_rejects_stale_coder_eval_reference(tmp_path: Path) -> None:
    root = _custom_project(tmp_path, _ds1000_rows(), _codereval_rows())
    codereval_source = root / "simple_evals" / "codereval_selfcontained.jsonl"
    with codereval_source.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"prompt": "added later", "tests": ["assert True"]}) + "\n")

    with pytest.raises(ValueError, match="task_manifest"):
        build_a3_manifest(root, ds1000_sample_size=2, seed=42)


def test_build_a3_manifest_rejects_non_positive_ds1000_sample_size(tmp_path: Path) -> None:
    root = _custom_project(tmp_path, _ds1000_rows(), _codereval_rows())

    with pytest.raises(ValueError, match="ds1000_sample_size must be positive"):
        build_a3_manifest(root, ds1000_sample_size=0, seed=42)


def test_build_a4_manifest_with_fixture_lmeval_docs(tmp_path: Path) -> None:
    root = _custom_project(tmp_path, _ds1000_rows(count_per_group=3), _codereval_rows(count=3))
    subjects = ("Algebra", "Geometry", "Number Theory")
    math_docs = [{"problem": f"math-{index}", "subject": subjects[index % len(subjects)]} for index in range(9)]
    arc_docs = [{"question": f"arc-{index}"} for index in range(6)]

    def math_doc_to_text(doc: dict[str, Any]) -> str:
        return f"Problem: {doc['problem']}\nAnswer:"

    def arc_doc_to_text(doc: dict[str, Any]) -> str:
        return f"Question: {doc['question']}"

    lmeval_docs = LmevalDocs(
        math500_docs=math_docs,
        math500_doc_to_text=math_doc_to_text,
        arc_docs=arc_docs,
        arc_doc_to_text=arc_doc_to_text,
    )

    manifest = build_a4_manifest(root, sample_size=5, seed=42, lmeval_docs=lmeval_docs)
    datasets = manifest["datasets"]

    assert manifest["format"] == FORMAT
    assert manifest["variant"] == "A4"
    assert manifest["sample_size"] == 5
    assert manifest["math_sample_size"] == 5
    assert manifest["seed"] == 42
    assert len(datasets["DS1000"]["tasks"]) == 5
    assert all(task["route"] == "ds1000_harness" for task in datasets["DS1000"]["tasks"])
    assert len(datasets["CoderEval"]["tasks"]) == 3
    assert all(task["route"] == "worker" for task in datasets["CoderEval"]["tasks"])
    math_entries = datasets["MATH-500"]["docs"]
    assert len(math_entries) == 5
    assert {entry["subject"] for entry in math_entries} == set(subjects)
    assert "launcher-driven" in datasets["MATH-500"]["enforcement"]
    arc_entries = datasets["ARC-Challenge"]["docs"]
    assert [entry["id"] for entry in arc_entries] == [
        f"doc:{ordinal}" for ordinal in random.Random(42).sample(range(6), 5)
    ]
    assert datasets["ARC-Challenge"]["population_size"] == 6
    assert datasets["MATH-500"]["subject_counts"] == dict.fromkeys(subjects, 3)
    agentic_ids = datasets["Agentic"]["scenario_ids"]
    assert agentic_ids == select_agentic_ids(sample_size=5, seed=42)
    assert len(agentic_ids) == 5
    assert manifest["route_counts"] == {"ds1000_harness": 5, "worker": 3}
    assert isinstance(datasets["MATH-500"]["package_version"], str)
    assert isinstance(datasets["ARC-Challenge"]["package_version"], str)

    rebuilt = build_a4_manifest(root, sample_size=5, seed=42, lmeval_docs=lmeval_docs)
    assert rebuilt == manifest


def test_build_a4_manifest_math_covers_every_subject(tmp_path: Path) -> None:
    root = _custom_project(tmp_path, _ds1000_rows(count_per_group=3), _codereval_rows(count=3))
    subjects = (
        "Algebra",
        "Counting & Probability",
        "Geometry",
        "Intermediate Algebra",
        "Number Theory",
        "Prealgebra",
        "Precalculus",
    )
    math_docs = [{"problem": f"math-{index}", "subject": subjects[index % len(subjects)]} for index in range(14)]
    lmeval_docs = LmevalDocs(
        math500_docs=math_docs,
        math500_doc_to_text=lambda doc: f"Problem: {doc['problem']}\nAnswer:",
        arc_docs=[{"question": f"arc-{index}"} for index in range(6)],
        arc_doc_to_text=lambda doc: f"Question: {doc['question']}",
    )

    # sample_size=5 < 7 subjects: MATH grows to one seeded draw per subject.
    manifest = build_a4_manifest(root, sample_size=5, seed=42, lmeval_docs=lmeval_docs)

    assert manifest["math_sample_size"] == 7
    math_entries = manifest["datasets"]["MATH-500"]["docs"]
    assert len(math_entries) == 7
    assert {entry["subject"] for entry in math_entries} == set(subjects)
    assert manifest["datasets"]["MATH-500"]["subject_counts"] == dict.fromkeys(subjects, 2)
    assert manifest["datasets"]["MATH-500"]["population_size"] == 14


def test_build_a4_manifest_partial_subject_metadata_stays_honest(tmp_path: Path) -> None:
    root = _custom_project(tmp_path, _ds1000_rows(count_per_group=3), _codereval_rows(count=3))
    math_docs = [
        {"problem": "math-0", "subject": "Algebra"},
        {"problem": "math-1", "subject": "Geometry"},
        {"problem": "math-2", "subject": "Number Theory"},
    ] + [{"problem": f"math-{index}"} for index in range(3, 10)]
    lmeval_docs = LmevalDocs(
        math500_docs=math_docs,
        math500_doc_to_text=lambda doc: f"Problem: {doc['problem']}\nAnswer:",
        arc_docs=[{"question": f"arc-{index}"} for index in range(6)],
        arc_doc_to_text=lambda doc: f"Question: {doc['question']}",
    )

    # Partial subject metadata falls back to a plain seeded random sample in
    # select_math500_ordinals, so the manifest must not claim stratification.
    manifest = build_a4_manifest(root, sample_size=5, seed=42, lmeval_docs=lmeval_docs)
    math_entry = manifest["datasets"]["MATH-500"]

    assert len(math_entry["docs"]) == 5
    assert math_entry["subject_counts"] == {}
    assert "at least one draw per subject" not in math_entry["selection_contract"]
    assert "plain seeded random sample (no complete subject metadata)" in math_entry["selection_contract"]


def test_math500_samples_from_entry_derives_frozen_ordinals() -> None:
    entry = {
        "benchmark": "MATH-500",
        "task": "minerva_math500",
        "docs": [{"id": f"doc:{ordinal}"} for ordinal in (115, 199, 334, 149, 18)],
    }

    samples = math500_samples_from_entry(entry)

    # The derivation preserves the manifest's frozen selection order; the
    # launcher (run_benchmarks._resolved_task_samples) sorts ascending before
    # the indices reach the lm-eval command line.
    assert samples == {"minerva_math500": [115, 199, 334, 149, 18]}


def test_math500_samples_from_a4_manifest_match_frozen_docs(tmp_path: Path) -> None:
    root = _custom_project(tmp_path, _ds1000_rows(), _codereval_rows())
    subjects = ("Algebra", "Geometry", "Number Theory")
    lmeval_docs = LmevalDocs(
        math500_docs=[{"problem": f"math-{index}", "subject": subjects[index % len(subjects)]} for index in range(9)],
        math500_doc_to_text=lambda doc: f"Problem: {doc['problem']}\nAnswer:",
        arc_docs=[{"question": f"arc-{index}"} for index in range(6)],
        arc_doc_to_text=lambda doc: f"Question: {doc['question']}",
    )

    manifest = build_a4_manifest(root, sample_size=5, seed=42, lmeval_docs=lmeval_docs)
    entry = manifest["datasets"]["MATH-500"]

    samples = math500_samples_from_entry(entry)

    frozen_ids = [doc["id"] for doc in entry["docs"]]
    assert [f"doc:{ordinal}" for ordinal in samples[entry["task"]]] == frozen_ids


def test_math500_samples_from_entry_rejects_incomplete_selection() -> None:
    with pytest.raises(ValueError, match="MATH-500 manifest entry"):
        math500_samples_from_entry({"task": "minerva_math500", "docs": []})
    with pytest.raises(ValueError, match="MATH-500 manifest entry"):
        math500_samples_from_entry({"task": "minerva_math500", "docs": [{"id": "doc:1"}, {"id": "doc:1"}]})
    with pytest.raises(ValueError, match="MATH-500 manifest entry"):
        math500_samples_from_entry({"task": "minerva_math500", "docs": [{"id": "not-a-doc"}]})
    with pytest.raises(ValueError, match="MATH-500 manifest entry"):
        math500_samples_from_entry({"task": "", "docs": [{"id": "doc:1"}]})
    with pytest.raises(ValueError, match="MATH-500 manifest entry"):
        math500_samples_from_entry({"task": "minerva_math500", "docs": [{"id": "doc:-1"}]})
