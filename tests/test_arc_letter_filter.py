"""ARC-Challenge answer-letter extraction (repo task lm_eval_tasks/arc_challenge_chat).

The installed lm_eval task asks for a trailing "The best answer is [letter]"
sentence but scores it with exact_match after remove_whitespace -> take_first,
so a full sentence can never match the single-letter target. The repo copy
of the task keeps every other field identical to the installed YAML and only
swaps the filter chain for the custom-extract letter extractor in utils.py.
"""

from __future__ import annotations

import importlib.util
import io
import sys
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
ARC_DIR = REPO_ROOT / "lm_eval_tasks" / "arc_challenge_chat"
ARC_YAML = ARC_DIR / "arc_challenge_chat.yaml"
ARC_UTILS = ARC_DIR / "utils.py"

sys.path.insert(0, str(REPO_ROOT / "src"))

import run_benchmarks as rb  # noqa: E402


def _load_arc_utils() -> Any:
    spec = importlib.util.spec_from_file_location("arc_challenge_chat_utils_under_test", ARC_UTILS)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


arc_utils = _load_arc_utils()
extract_answer_letter = arc_utils.extract_answer_letter


@pytest.mark.parametrize(
    ("response", "expected"),
    [
        ("The best answer is B", "B"),
        ("best answer is: d", "D"),
        ("B", "B"),
        ("(c)", "C"),
        # A wrong letter is still extracted as-is; exact_match downstream
        # scores it 0 against the ground truth (score mechanics unchanged).
        ("The best answer is A", "A"),
        # Same letter twice in tier 1 is one distinct letter, not ambiguity.
        ("The best answer is B. B", "B"),
        (" B\n", "B"),
    ],
)
def test_extracts_unambiguous_letter(response, expected):
    assert extract_answer_letter(response) == expected


@pytest.mark.parametrize(
    "response",
    [
        # Tier 1 with two distinct letters: ambiguous, no tier-2 fallback.
        "The best answer is B or C",
        # Tier 2 with two distinct standalone letters.
        "B C",
        # Article "a" is a standalone tier-2 letter too (documented boundary:
        # it can create ambiguity, which then fails closed as [invalid]).
        "B is a good answer",
        "",
        "I don't know",
        "AB",
    ],
)
def test_ambiguous_or_missing_letter_is_invalid(response):
    assert extract_answer_letter(response) == "[invalid]"


def test_filter_apply_maps_each_response_in_list_form():
    filter_obj = arc_utils.ArcLetterExtractFilter()
    resps = [["The best answer is B"], ["x", "C"]]
    docs = [{}, {}]

    assert filter_obj.apply(resps, docs) == [["B"], ["[invalid]", "C"]]


def test_repo_yaml_matches_installed_yaml_except_filter_list():
    import lm_eval
    from lm_eval.tasks._yaml_loader import load_yaml

    installed_yaml = Path(lm_eval.__file__).resolve().parent / "tasks" / "arc" / "arc_challenge_chat.yaml"
    repo_cfg = load_yaml(ARC_YAML, resolve_func=False)
    installed_cfg = load_yaml(installed_yaml, resolve_func=False)

    repo_filter = repo_cfg.pop("filter_list")
    installed_cfg.pop("filter_list")
    assert repo_cfg == installed_cfg

    assert len(repo_filter) == 1
    assert repo_filter[0]["name"] == "custom-extract"
    chain = repo_filter[0]["filter"]
    assert len(chain) == 2
    assert chain[1] == {"function": "take_first"}


def test_repo_yaml_filter_chain_resolves_and_takes_first():
    from lm_eval.filters import build_filter_ensemble
    from lm_eval.tasks._yaml_loader import load_yaml

    cfg = load_yaml(ARC_YAML, resolve_func=True)
    filter_cfg = cfg["filter_list"][0]
    assert filter_cfg["name"] == "custom-extract"
    components = []
    for fn in filter_cfg["filter"]:
        kwargs = {key: fn[key] for key in fn if key != "function"}
        components.append([fn["function"], kwargs])

    ensemble = build_filter_ensemble(filter_cfg["name"], components)
    resps: list[list[str]] = [["The best answer is B"], ["B C"]]
    docs = [{}, {}]
    for f in ensemble.filters:
        resps = list(f().apply(resps, docs))
    # take_first collapses each doc's list to its first element.
    assert resps == ["B", "[invalid]"]


def test_run_lmeval_passes_repo_arc_yaml_via_include_path(monkeypatch, tmp_path):
    monkeypatch.setattr(rb, "RESULTS_DIR", str(tmp_path))
    fake_proc = MagicMock()
    fake_proc.returncode = 0
    fake_proc.stdout = io.StringIO("")
    fake_proc.stderr = io.StringIO("")

    with patch.object(rb.subprocess, "Popen", return_value=fake_proc) as popen:
        rb.run_lmeval(
            {"key": "arc-model", "display": "ARC Model"},
            {"key": "arc", "name": "ARC-Challenge", "category": "knowledge", "task": "arc_challenge_chat"},
            limit=5,
        )

    command = popen.call_args.args[0]
    assert "--include_path" in command
    include_path = command[command.index("--include_path") + 1]
    assert Path(include_path) == ARC_DIR


def test_build_lmeval_cmd_passes_repo_arc_yaml_via_include_path(tmp_path):
    cmd = rb._build_lmeval_cmd("arc-model", "api/arc", "arc_challenge_chat", 5, str(tmp_path / "out"))

    assert "--include_path" in cmd
    include_path = cmd[cmd.index("--include_path") + 1]
    assert Path(include_path) == ARC_DIR
