import json
import os
import sys
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

import custom_benchmark as cb
from custom_benchmark import (
    _extract_code_with_provenance,
    _extract_reasoning_delta,
    _is_bare_statement,
    _patch_matplotlib_compat,
    _repair_indentation,
    _unwrap_solution_for_insert,
    classify_output,
    collect_system_metrics,
    evaluate_code,
    exec_sandboxed,
    extract_code,
    get_task_type,
    load_jsonl,
    parse_resource_avgs,
    parse_selection,
    parse_tests_field,
    strip_thinking_tokens,
    subsample_tasks,
)

# ======================================================================
# Monitor / nvidia-ml-py binding
# ======================================================================


class TestMonitorNvmlBinding:
    def test_reads_gpu_metrics_through_nvidia_ml_py_binding(self, monkeypatch):
        fake_nvml = SimpleNamespace(
            NVMLError=RuntimeError,
            nvmlInit=lambda: None,
            nvmlDeviceGetCount=lambda: 1,
            nvmlDeviceGetHandleByIndex=lambda index: f"gpu-{index}",
            nvmlDeviceGetUtilizationRates=lambda handle: SimpleNamespace(gpu=55),
            nvmlDeviceGetMemoryInfo=lambda handle: SimpleNamespace(used=2 * 1024**3),
        )
        monkeypatch.setattr(cb, "_nvml", fake_nvml)

        monitor = cb.Monitor()

        assert monitor._is_nvml_ok is True
        assert monitor._read_gpu() == (55, 2.0)


class TestLmStudioGptOssReasoningFields:
    """LM Studio 0.3.23 keeps GPT-OSS reasoning out of final content."""

    def test_streaming_uses_gpt_oss_reasoning_field(self):
        assert _extract_reasoning_delta({"reasoning": "analysis"}) == "analysis"

    def test_streaming_keeps_deepseek_compatibility(self):
        assert _extract_reasoning_delta({"reasoning_content": "thinking"}) == "thinking"


# ======================================================================
# Pure utilities
# ======================================================================


class TestIsBareStatement:
    def test_short_line_is_not_statement(self):
        assert _is_bare_statement("a") is False
        assert _is_bare_statement("") is False

    def test_simple_assignment(self):
        assert _is_bare_statement("x = 1") is True
        assert _is_bare_statement("x.y = 2") is True

    def test_compound_assignment(self):
        assert _is_bare_statement("x += 1") is True
        assert _is_bare_statement("x -= 2") is True

    def test_function_call(self):
        assert _is_bare_statement("print('hello')") is True
        assert _is_bare_statement("obj.method()") is True
        assert _is_bare_statement("arr[0]()") is True

    def test_import(self):
        assert _is_bare_statement("import os") is True
        assert _is_bare_statement("from sys import argv") is True

    def test_return_yield(self):
        assert _is_bare_statement("return 42") is True
        assert _is_bare_statement("yield x") is True

    def test_block_header(self):
        assert _is_bare_statement("if x > 0:") is True
        # else:/except:/finally: need a preceding block (handled in
        # _repair_indentation, not by _is_bare_statement alone).
        # So `else:` on its own returns False here.
        assert _is_bare_statement("else:") is False
        assert _is_bare_statement("elif x:") is True

    def test_decorator(self):
        assert _is_bare_statement("@decorator") is True

    def test_arithmetic_only_compared_short(self):
        # Just an operator on its own is not valid Python → False
        # (len < 3 returns False anyway)
        assert _is_bare_statement("==") is False


class TestRepairIndentation:
    def test_valid_code_passes_through(self):
        valid = "def f():\n    return 1\n"
        assert _repair_indentation(valid) == valid

    def test_top_level_def_no_body_inserts_pass(self):
        # `def f(): ...` with no body should get `pass` inserted
        code = "def f():\n"
        result = _repair_indentation(code)
        # Should have `pass` after `def f():`
        assert "pass" in result
        # Should compile after repair
        compile(result, "<test>", "exec")

    def test_under_indented_compiles(self):
        # Body indented with 2 spaces instead of 4 — should be normalized
        code = "def f():\n  return 1\n"
        result = _repair_indentation(code)
        compile(result, "<test>", "exec")


class TestUnwrapSolutionForInsert:
    def test_keeps_bare_return(self):
        # If the body is just "return x", don't add a def
        code = "return x"
        # The function is implementation-specific; just check it doesn't crash
        result = _unwrap_solution_for_insert(code, setup_code="")
        assert isinstance(result, str)


class TestPatchMatplotlibCompat:
    def test_patches_set_xticklabels(self):
        # Find the actual pattern
        import inspect as _i

        import custom_benchmark as cb

        _i.getsource(cb._patch_matplotlib_compat)
        # Just verify it exists and doesn't crash on simple code
        result = _patch_matplotlib_compat("x = 1")
        assert isinstance(result, str)
        assert "x = 1" in result

    def test_no_change_for_safe_code(self):
        result = _patch_matplotlib_compat("y = plt.plot([1,2,3])\n")
        assert "plot" in result


# ======================================================================
# extract_code (Granite/Markdown/JSON/Bare)
# ======================================================================


class TestExtractCode:
    def test_returns_empty_for_none(self):
        assert extract_code(None) == ""

    def test_returns_empty_for_empty(self):
        assert extract_code("") == ""

    def test_extracts_markdown_code_block(self):
        text = "Here is the solution:\n```python\ndef hello():\n    return 1\n```\nDone"
        result = extract_code(text)
        assert "def hello():" in result
        assert "return 1" in result

    def test_extracts_code_block_without_language(self):
        text = "```\nx = 1\n```"
        result = extract_code(text)
        assert "x = 1" in result

    def test_extracts_first_block_when_multiple(self):
        # Umkehr der frueheren "letzter gewinnt"-Regel: erster nichtleerer
        # Block gewinnt (Upstream-Muster Inspect-Evals; Review-Befund B2:
        # Modelle haengen oft eine korrigierte/zweite Variante oder
        # Beispielnutzung an, der erste Block ist die Loesung).
        text = "```python\nfirst = 1\n```\nThen:\n```python\nsecond = 2\n```"
        result = extract_code(text)
        assert "first = 1" in result
        assert "second" not in result

    def test_extracts_structured_json(self):
        # Properly JSON-escaped string (json.dumps converts \n to \\n)
        text = json.dumps({"code": "def foo():\n    return 42"})
        result = extract_code(text, is_structured=True)
        assert "def foo():" in result
        assert "return 42" in result

    def test_extracts_glm_native_code_object(self):
        text = json.dumps({"name": "code", "content": "def foo():\n    return 42"})
        result = extract_code(text, is_structured=True)
        assert "def foo():" in result
        assert "return 42" in result

    def test_structured_falls_through_to_text(self):
        # Invalid JSON → fall through to regex fallback
        text = "```python\nx = 1\n```"
        result = extract_code(text, is_structured=True)
        assert "x = 1" in result


class TestExtractCodeProvenance:
    """Extraction provenance (Commit 1): method/fence_count/fence_index per branch."""

    def test_json_branch(self):
        text = json.dumps({"code": "def foo():\n    return 42"})
        code, method, fence_count, fence_index = _extract_code_with_provenance(text, is_structured=True)
        assert "def foo():" in code
        assert method == "json"
        assert fence_count == 0
        assert fence_index is None

    def test_fence_branch_first_wins(self):
        text = "```python\nfirst = 1\n```\nThen:\n```python\nsecond = 2\n```"
        code, method, fence_count, fence_index = _extract_code_with_provenance(text)
        assert code == "first = 1"
        assert method == "fence_first"
        assert fence_count == 2
        assert fence_index == 0

    def test_fence_branch_skips_empty_blocks(self):
        text = "```python\n\n```\nThen:\n```python\nsecond = 2\n```"
        code, method, fence_count, fence_index = _extract_code_with_provenance(text)
        assert code == "second = 2"
        assert method == "fence_first"
        assert fence_count == 2
        assert fence_index == 1

    def test_fence_branch_all_empty_returns_empty(self):
        text = "```python\n\n```\nThen:\n```python\n  \n```"
        code, method, fence_count, fence_index = _extract_code_with_provenance(text)
        assert code == ""
        assert method == "fence_first"
        assert fence_count == 2
        assert fence_index is None

    def test_first_fence_wins_def_plus_usage(self):
        # Definition in Block 1, Benutzung in Block 2: Block 1 gewinnt
        # (kein spaeterer Block wird angehaengt).
        text = "```python\ndef f():\n    return 1\n```\n```python\nprint(f())\n```"
        code, method, fence_count, fence_index = _extract_code_with_provenance(text)
        assert "def f():" in code
        assert "print(f())" not in code
        assert method == "fence_first"
        assert fence_index == 0

    def test_alt_fence_branch(self):
        # Inline fence without newline after the opening backticks: neither the
        # standard pattern nor alt pattern 1 (both require \n) matches; only the
        # generic 3+-backtick alt pattern does. (A ````python fence would be
        # caught by the standard pattern starting at the second backtick.)
        text = "Here: ```python def foo(): return 1``` done"
        code, method, fence_count, fence_index = _extract_code_with_provenance(text)
        assert "def foo" in code
        assert method == "alt_fence"
        assert fence_count == 1
        assert fence_index == 0

    def test_def_capture_branch(self):
        text = "def hello():\n    return 1\necho"
        code, method, fence_count, fence_index = _extract_code_with_provenance(text)
        assert "def hello():" in code
        assert method == "def_capture"
        assert fence_count == 0
        assert fence_index is None

    def test_def_capture_keeps_try_except_else_bodies(self):
        # Column-0 try/else/finally headers must not be dropped by the
        # resume logic (their indented bodies stay attached to them).
        text = "import numpy as np\ntry:\n    y = int(x)\nexcept ValueError:\n    y = 0\nprint(y)"
        code, method, _, _ = _extract_code_with_provenance(text)
        assert method == "def_capture"
        assert "try:" in code
        assert "y = int(x)" in code
        assert "except ValueError:" in code
        assert "y = 0" in code
        compile(code, "<extracted>", "exec")

    def test_def_capture_skips_for_prose_line(self):
        # `for example, ...` is prose, not a for-loop header: the resume
        # logic must skip it (only try/else/finally/except headers resume).
        text = "import numpy as np\nfor example, the array is created below:\ndef f(x):\n    return x"
        code, method, _, _ = _extract_code_with_provenance(text)
        assert method == "def_capture"
        assert "for example" not in code
        assert "def f(x):" in code
        compile(code, "<extracted>", "exec")

    def test_empty_alt_fence_falls_through_to_bare_capture(self):
        text = "```python3\n\n```\nprint(1)"
        code, method, _, _ = _extract_code_with_provenance(text)
        assert "print(1)" in code
        assert method == "bare"

    def test_bare_branch(self):
        code, method, fence_count, fence_index = _extract_code_with_provenance("x = 1\ny = 2")
        assert "x = 1" in code
        assert method == "bare"
        assert fence_count == 0
        assert fence_index is None

    def test_ratio_branch_removed(self):
        # Verhaeltnis-Heuristik geloescht (I1): kein Bare-Treffer, keine
        # Mitgliedschaftszaehlung mehr -> leer / none.
        text = "((x)) = ((1))"
        code, method, fence_count, fence_index = _extract_code_with_provenance(text)
        assert code == ""
        assert method == "none"
        assert fence_count == 0
        assert fence_index is None

    def test_none_branch(self):
        code, method, fence_count, fence_index = _extract_code_with_provenance(
            "Some natural language explanation with no code."
        )
        assert code == ""
        assert method == "none"
        assert fence_count == 0
        assert fence_index is None

    def test_public_extract_code_signature_unchanged(self):
        import inspect

        sig = inspect.signature(extract_code)
        assert list(sig.parameters) == ["text", "is_structured"]
        assert sig.parameters["is_structured"].default is False

    def test_provenance_code_matches_public_extract_code(self):
        text = "```python\ndef hello():\n    return 1\n```"
        code, _method, _count, _index = _extract_code_with_provenance(text)
        assert code == extract_code(text)

    def test_call_and_evaluate_records_provenance_fields(self, mocker):
        mocker.patch.object(
            cb,
            "generate_answer",
            return_value=("```python\ndef f():\n    return 1\n```", 0.1, 1, 2, 1.0, 0, False, None, None),
        )
        mocker.patch.object(cb, "get_provider_name", return_value="lmstudio")
        mocker.patch.object(cb, "_can_use_structured_output", return_value=False)
        result = cb._call_and_evaluate(
            "complete this task",
            {"temperature": 0.2, "top_p": 1.0, "max_tokens": 8192},
            "example/unknown",
            "f",
            [],
            "",
            "",
        )
        assert result["extraction_method"] == "fence_first"
        assert result["fence_count"] == 1
        assert result["fence_index"] == 0

    def test_stop_tokens_do_not_cap_at_fence_close(self):
        assert "\n```\n" not in cb.STOP_TOKENS_CODING

    def test_def_capture_resumes_after_prose_between_import_and_def(self):
        # B3: Prosa zwischen import und def darf die Erfassung nicht abbrechen.
        text = "import numpy as np\nHere is the explanation of the approach:\ndef f(x):\n    return x + 1"
        code, method, _count, _index = _extract_code_with_provenance(text)
        assert method == "def_capture"
        assert "import numpy as np" in code
        assert "def f(x):" in code
        assert "return x + 1" in code
        assert "Here is the explanation" not in code

    def test_def_capture_resumes_after_prose_before_assignment(self):
        # B3: Prosa zwischen def-Block und nachfolgender Zuweisung ueberspringen.
        text = "def f(x):\n    return x\nThen compute the result:\ny = f(3)"
        code, method, _count, _index = _extract_code_with_provenance(text)
        assert method == "def_capture"
        assert "def f(x):" in code
        assert "y = f(3)" in code
        assert "Then compute" not in code

    def test_indented_def_after_prose_is_captured(self):
        text = "Here is the solution:\n    def f():\n        return 1"
        code, method, _count, _index = _extract_code_with_provenance(text)
        assert method == "def_capture"
        assert "def f():" in code
        assert "return 1" in code

    def test_bare_for_requires_in_clause(self):
        # B4: "for example, ..." ist Prosa, kein for-Header.
        assert _is_bare_statement("for example, b is the result") is False
        assert _is_bare_statement("for i in range(3):") is True
        assert _is_bare_statement("for key, val in items:") is True

    def test_bare_print_requires_complete_call(self):
        # B4: Prosa nach der schliessenden Klammer disqualifiziert den Call.
        assert _is_bare_statement("print(b) shows the value") is False
        assert _is_bare_statement("print(b)") is True
        assert _is_bare_statement("print(b);") is True
        assert _is_bare_statement("print(b)  # show it") is True

    def test_bare_multiline_call_opening_line(self):
        assert _is_bare_statement("plt.plot([1, 2,") is True

    def test_bare_multiline_literal_collected(self):
        # B4: Fortsetzungszeilen einer offenen Klammer werden mitgenommen.
        text = "result = np.asarray([1, 2,\n                     3, 4])\nprint(result)"
        code, method, _count, _index = _extract_code_with_provenance(text)
        assert method == "bare"
        assert "np.asarray([1, 2," in code
        assert "3, 4])" in code
        assert "print(result)" in code

    def test_bare_multiline_call_collected(self):
        text = "plt.plot([1,\n         2])\nplt.show()"
        code, method, _count, _index = _extract_code_with_provenance(text)
        assert method == "bare"
        assert "plt.plot([1," in code
        assert "2])" in code
        assert "plt.show()" in code

    def test_bare_prose_for_example_not_harvested(self):
        text = "for example, b is the answer.\nfor i in items:\n    print(i)"
        code = extract_code(text)
        assert "for example" not in code
        assert "for i in items:" in code
        assert "print(i)" in code


# ======================================================================
# classify_output (Struktur-Gate / Structured-Output-Fidelity)
# ======================================================================


class TestClassifyOutput:
    def test_empty_response(self):
        assert classify_output("", "", False)["output_status"] == "empty"

    def test_json_ok(self):
        text = json.dumps({"code": "def f(): pass"})
        meta = classify_output("def f(): pass", text, True)
        assert meta["output_status"] == "json_ok"

    def test_json_missing_code(self):
        text = json.dumps({"code": ""})
        meta = classify_output("", text, True)
        assert meta["output_status"] == "json_missing_code"

    def test_json_invalid(self):
        meta = classify_output("", "not json{", True)
        assert meta["output_status"] == "json_invalid"

    def test_fenced(self):
        meta = classify_output("x = 1", "```python\nx = 1\n```", False)
        assert meta["output_status"] == "fenced"

    def test_bare(self):
        meta = classify_output("def f(): pass", "def f(): pass", False)
        assert meta["output_status"] == "bare"

    def test_entry_point_found(self):
        meta = classify_output("def f():\n    return 1", "def f():\n    return 1", False, entry_point="f")
        assert meta["entry_point_found"] is True

    def test_entry_point_missing(self):
        meta = classify_output("def g():\n    return 1", "def g():\n    return 1", False, entry_point="f")
        assert meta["entry_point_found"] is False

    def test_entry_point_empty_returns_none(self):
        meta = classify_output("x = 1", "x = 1", False)
        assert meta["entry_point_found"] is None

    def test_extracts_bare_python(self):
        text = "def hello():\n    return 1\necho"
        result = extract_code(text)
        assert "def hello():" in result
        assert "return 1" in result

    def test_extracts_bare_statements(self):
        # Granite-style: bare statements without def
        text = "x = 1\ny = 2\nz = x + y"
        result = extract_code(text)
        # Without def/class, bare statements should be picked up
        # (at least some lines)
        assert "x = 1" in result or "y = 2" in result or "z = x + y" in result

    def test_no_code_in_response_returns_empty(self):
        text = "Some natural language explanation with no code."
        result = extract_code(text)
        # Should return "" since no code indicators
        assert result == ""

    def test_high_code_density_fallback(self):
        # Response that looks like code without specific markers
        text = "x = (1 + 2)\nprint(x)\ny = (3 + 4)\nprint(y)"
        result = extract_code(text)
        # Should fallback to returning the text as-is
        assert result != ""


# ======================================================================
# strip_thinking_tokens
# ======================================================================


class TestStripThinkingTokens:
    def test_returns_text_unchanged_when_no_thinking(self):
        text = "def hello(): return 1"
        cleaned, count = strip_thinking_tokens(text)
        assert cleaned == text
        assert count == 0

    def test_strips_legacy_think_tags(self):
        # The legacy stripper recognizes only  content and
        # channel>thought<\/channel|>. Sections of plain text outside those
        # tags are preserved.
        open_tag = "<|channel>thought"  # tag containing '<|'
        text = f"before {open_tag}\nmy reasoning here\n<channel|> after"
        cleaned, count = strip_thinking_tokens(text)
        assert "my reasoning here" not in cleaned
        assert count > 0

    def test_strips_channel_thought(self):
        # Same pattern as above (channel>thought are alternate names
        # for the Gemma 4 format -- verifying either branch works).
        open_tag = "<|channel>thought"
        text = f"before {open_tag}\ninner thought\n<channel|> after"
        cleaned, count = strip_thinking_tokens(text)
        assert "inner thought" not in cleaned
        assert count > 0

    def test_strips_unclosed_think_before_fence(self):
        text = "<think>still reasoning here\n```python\ndef f():\n    return 1\n```"
        cleaned, count = strip_thinking_tokens(text)
        assert "still reasoning" not in cleaned
        assert "def f():" in cleaned
        assert count > 0

    def test_strips_unclosed_think_before_def_line(self):
        text = "<think>thinking about it\ndef f():\n    return 1"
        cleaned, count = strip_thinking_tokens(text)
        assert "thinking about" not in cleaned
        assert "def f():" in cleaned
        assert count > 0

    def test_strips_unclosed_think_without_code_returns_empty(self):
        text = "<think>only reasoning, no answer follows"
        cleaned, count = strip_thinking_tokens(text)
        assert cleaned == ""
        assert count > 0

    def test_strips_unclosed_gemma_channel_before_fence(self):
        text = "<|channel>thought\nreasoning without close\n```python\nx = 1\n```"
        cleaned, count = strip_thinking_tokens(text)
        assert "reasoning without close" not in cleaned
        assert "x = 1" in cleaned
        assert count > 0

    def test_strips_gemma_channel_tags(self):
        text = "before <|channel>thought\nmy thinking\n<channel|> after"
        cleaned, count = strip_thinking_tokens(text)
        assert "my thinking" not in cleaned
        assert count > 0

    def test_empty_text_returns_zero_count(self):
        cleaned, count = strip_thinking_tokens(None)
        assert cleaned is None
        assert count == 0


# ======================================================================
# parse_tests_field
# ======================================================================


class TestParseTestsField:
    def test_list_returned_as_is(self):
        assert parse_tests_field(["a", "b"]) == ["a", "b"]

    def test_string_with_brackets_parsed(self):
        assert parse_tests_field("['test1', 'test2']") == ["test1", "test2"]

    def test_empty_string_returns_empty(self):
        assert parse_tests_field("") == []

    def test_string_with_brackets_only(self):
        assert parse_tests_field("[]") == []

    def test_plain_string_returns_as_singleton(self):
        assert parse_tests_field("assert x == 1") == ["assert x == 1"]

    def test_invalid_string_returns_as_singleton(self):
        # ast.literal_eval fails → fallback to singleton
        assert parse_tests_field("not valid python [") == ["not valid python ["]

    def test_none_returns_empty(self):
        assert parse_tests_field(None) == []

    def test_int_returns_empty(self):
        assert parse_tests_field(42) == []


# ======================================================================
# parse_selection
# ======================================================================


class TestParseSelection:
    def test_empty_returns_none(self):
        assert parse_selection("", 5) is None

    def test_single_number(self):
        assert parse_selection("3", 5) == [2]

    def test_range(self):
        result = parse_selection("1-3", 5)
        assert result == [0, 1, 2]

    def test_comma_separated(self):
        result = parse_selection("1,3,5", 5)
        assert result == [0, 2, 4]

    def test_mixed_range_and_singles(self):
        result = parse_selection("1-2,4", 5)
        assert result == [0, 1, 3]

    def test_invalid_range_high_returns_none(self):
        assert parse_selection("1-100", 5) is None

    def test_invalid_range_zero_returns_none(self):
        assert parse_selection("0-3", 5) is None

    def test_inverted_range_returns_none(self):
        assert parse_selection("5-2", 10) is None

    def test_non_numeric_returns_none(self):
        assert parse_selection("abc", 5) is None

    def test_whitespace_tolerated(self):
        result = parse_selection(" 1 , 3 ", 5)
        assert result == [0, 2]

    def test_dedup(self):
        result = parse_selection("1,1,2", 5)
        assert result == [0, 1]


# ======================================================================
# get_task_type
# ======================================================================


class TestGetTaskType:
    def test_data_science(self):
        assert get_task_type("data_science.jsonl") == "data_science"

    def test_codereval(self):
        assert get_task_type("codereval_selfcontained.jsonl") == "codereval"

    def test_unknown(self):
        assert get_task_type("foo.jsonl") == "unknown"


# ======================================================================
# load_jsonl
# ======================================================================


class TestLoadJsonl:
    def test_loads_simple(self, tmp_path):
        f = tmp_path / "data.jsonl"
        f.write_text(
            '{"a": 1}\n{"b": 2}\n',
            encoding="utf-8",
        )
        result = load_jsonl(str(f))
        assert result == [{"a": 1}, {"b": 2}]

    def test_skips_blank_lines(self, tmp_path):
        f = tmp_path / "data.jsonl"
        f.write_text(
            '{"a": 1}\n\n{"b": 2}\n\n',
            encoding="utf-8",
        )
        result = load_jsonl(str(f))
        assert result == [{"a": 1}, {"b": 2}]

    def test_empty_file(self, tmp_path):
        f = tmp_path / "empty.jsonl"
        f.write_text("", encoding="utf-8")
        assert load_jsonl(str(f)) == []


# ======================================================================
# parse_resource_avgs
# ======================================================================


class TestParseResourceAvgs:
    def test_empty_returns_all_none(self):
        result = parse_resource_avgs([])
        assert result == (None, None, None, None)

    def test_returns_averages(self):
        results = [
            {"cpu_during": 10, "ram_during": 20, "gpu_during": 30, "vram_during": 40},
            {"cpu_during": 20, "ram_during": 40, "gpu_during": 60, "vram_during": 80},
        ]
        cpu, ram, gpu, vram = parse_resource_avgs(results)
        assert cpu == pytest.approx(15.0)
        assert ram == pytest.approx(30.0)
        assert gpu == pytest.approx(45.0)
        assert vram == pytest.approx(60.0)

    def test_missing_values_default_to_zero(self):
        results = [{}, {}]
        cpu, ram, gpu, vram = parse_resource_avgs(results)
        assert cpu == 0.0
        assert ram == 0.0
        assert gpu == 0.0
        assert vram == 0.0

    def test_invalid_values_skipped(self):
        results = [
            {"cpu_during": "garbage", "ram_during": 20},
            {"cpu_during": 10, "ram_during": 30},
        ]
        cpu, ram, _, _ = parse_resource_avgs(results)
        # Only one valid cpu
        assert cpu == 10.0
        assert ram == pytest.approx(25.0)


# ======================================================================
# subsample_tasks
# ======================================================================


class TestSubsampleTasks:
    def test_empty_returns_empty(self):
        assert subsample_tasks([], "data_science", 5) == []

    def test_sample_size_none_returns_all(self):
        tasks = [{"id": i} for i in range(5)]
        assert subsample_tasks(tasks, "data_science", None) == tasks

    def test_sample_size_larger_returns_all(self):
        tasks = [{"id": i} for i in range(5)]
        assert subsample_tasks(tasks, "data_science", 10) == tasks

    def test_random_subsample_no_groups(self):
        tasks = [{"id": i} for i in range(20)]
        result = subsample_tasks(tasks, "data_science", 5)
        assert len(result) == 5

    def test_grouped_subsample(self):
        # Two groups, sample_size=4 → 2 per group
        tasks = [{"id": f"a{i}", "_group": "g1"} for i in range(5)] + [
            {"id": f"b{i}", "_group": "g2"} for i in range(5)
        ]
        result = subsample_tasks(tasks, "data_science", 4)
        # Should pick ~per_group=ceil(4/2)=2 from each
        assert len(result) == 4
        # Every task should still be in original list
        for r in result:
            assert r in tasks

    def test_grouped_more_than_pool(self):
        # Group with only 1 item, sample requires 4 per group
        tasks = [
            {"id": "a0", "_group": "g1"},
            {"id": "b0", "_group": "g2"},
            {"id": "b1", "_group": "g2"},
            {"id": "b2", "_group": "g2"},
            {"id": "b3", "_group": "g2"},
        ]
        result = subsample_tasks(tasks, "data_science", 4)
        # per_group = ceil(4/2) = 2
        # g1 only has 1, so take 1; g2 has 4, take 2 → total 3
        assert len(result) == 3


# ======================================================================
# evaluate_code (covers paths via mocked _run_sandbox)
# ======================================================================


class TestEvaluateCode:
    @pytest.mark.parametrize(
        ("generated", "reference", "setup", "expected_score"),
        [
            ("answer = initial + 1", "answer = 1", "initial = 0", 1.0),
            ("answer = 2", "answer = 1", "initial = 0", 0.0),
            ("pass", "answer = 1", "initial = 0", 0.0),
            ("answer = 1", "answer = 1\nother = 2", "initial = 0", 0.5),
            ("initial += 1", "initial = 1", "initial = 0", 1.0),
            ("pass", "initial = 1", "initial = 0", 0.0),
            ("answer = inc(0)", "answer = 1", "def inc(x):\n    return x + 1", 1.0),
            ("values.append(1)", "values.append(1)", "values = []", 1.0),
            ("pass", "values.append(1)", "values = []", 0.0),
            ("mutate(values)", "mutate(values)", "values = []\ndef mutate(items):\n    items.append(1)", 1.0),
            ("pass", "mutate(values)", "values = []\ndef mutate(items):\n    items.append(1)", 0.0),
            ("answer = 'x' * 1000 + 'correct'", "answer = 'x' * 1000 + 'correct'", "initial = 0", 1.0),
            ("answer = 'x' * 1000 + 'wrong'", "answer = 'x' * 1000 + 'correct'", "initial = 0", 0.0),
            ("answer += 'correct'", "answer += 'correct'", "answer = 'x' * 1000", 1.0),
            ("answer += 'wrong'", "answer += 'correct'", "answer = 'x' * 1000", 0.0),
            ("values.append(1)", "values.append(1)", "values = [0] * 1000", 1.0),
            ("values.append(2)", "values.append(1)", "values = [0] * 1000", 0.0),
            ("answer = np.arange(10000)", "answer = np.arange(10000)", "import numpy as np", 1.0),
            ("answer = np.arange(10000)\nanswer[5000] = -1", "answer = np.arange(10000)", "import numpy as np", 0.0),
            ("answer[5000] = -1", "answer[5000] = -1", "import numpy as np\nanswer = np.arange(10000)", 1.0),
            ("answer[5000] = -2", "answer[5000] = -1", "import numpy as np\nanswer = np.arange(10000)", 0.0),
            ("answer = [np.arange(10000)]", "answer = [np.arange(10000)]", "import numpy as np", 1.0),
            (
                "answer = [np.arange(10000)]\nanswer[0][5000] = -1",
                "answer = [np.arange(10000)]",
                "import numpy as np",
                0.0,
            ),
            (
                "answer = pd.DataFrame({'x': range(10000)})",
                "answer = pd.DataFrame({'x': range(10000)})",
                "import pandas as pd",
                1.0,
            ),
            (
                "answer = pd.DataFrame({'x': range(10000)})\nanswer.iloc[5000, 0] = -1",
                "answer = pd.DataFrame({'x': range(10000)})",
                "import pandas as pd",
                0.0,
            ),
            (
                "answer.iloc[5000, 0] = -1",
                "answer.iloc[5000, 0] = -1",
                "import pandas as pd\nanswer = pd.DataFrame({'x': range(10000)})",
                1.0,
            ),
            (
                "answer.iloc[5000, 0] = -2",
                "answer.iloc[5000, 0] = -1",
                "import pandas as pd\nanswer = pd.DataFrame({'x': range(10000)})",
                0.0,
            ),
            ("answer = pd.Series(range(10000))", "answer = pd.Series(range(10000))", "import pandas as pd", 1.0),
            (
                "answer = pd.Series(range(10000))\nanswer.iloc[5000] = -1",
                "answer = pd.Series(range(10000))",
                "import pandas as pd",
                0.0,
            ),
            ("answer = pd.Index(range(10000))", "answer = pd.Index(range(10000))", "import pandas as pd", 1.0),
            (
                "answer = pd.Index([i if i != 5000 else -1 for i in range(10000)])",
                "answer = pd.Index(range(10000))",
                "import pandas as pd",
                0.0,
            ),
            (
                "answer = np.array([{'data': np.arange(10000)}], dtype=object)",
                "answer = np.array([{'data': np.arange(10000)}], dtype=object)",
                "import numpy as np",
                1.0,
            ),
            (
                "answer = np.array([{'data': np.arange(10000)}], dtype=object)\nanswer[0]['data'][5000] = -1",
                "answer = np.array([{'data': np.arange(10000)}], dtype=object)",
                "import numpy as np",
                0.0,
            ),
            ("answer = np.arange(10000, dtype=np.float64)", "answer = np.arange(10000)", "import numpy as np", 0.0),
            (
                "answer = pd.DataFrame({'y': range(10000)})",
                "answer = pd.DataFrame({'x': range(10000)})",
                "import pandas as pd",
                0.0,
            ),
            (
                "answer = pd.Series(range(10000))\nanswer.index = range(1, 10001)",
                "answer = pd.Series(range(10000))",
                "import pandas as pd",
                0.0,
            ),
        ],
    )
    def test_namespace_compares_outputs_in_real_sandbox(self, generated, reference, setup, expected_score):
        score, detail = evaluate_code(generated, "", [], reference_code=reference, setup_code=setup)

        assert score == expected_score
        assert detail.startswith("Namespace:")

    @pytest.mark.parametrize(
        ("generated", "reference", "setup", "expected_error"),
        [
            ("answer = 1", "answer = 1", "raise ValueError('bad setup')", "Setup error:"),
            ("answer = 1", "raise ValueError('bad reference')", "initial = 0", "Reference error:"),
            ("raise ValueError('bad candidate')", "answer = 1", "initial = 0", "Code error:"),
            ("answer = 1", "pass", "initial = 0", "Namespace: no comparable reference outputs"),
            (
                "answer = []\nanswer.append(answer)",
                "answer = []\nanswer.append(answer)",
                "initial = 0",
                "Reference error: complete namespace hashes are missing",
            ),
            (
                "answer = object()",
                "answer = object()",
                "initial = 0",
                "Reference error: complete namespace hashes are missing",
            ),
            (
                "answer = np.ma.array([1, 2], mask=[False, True])",
                "answer = np.ma.array([1, 2], mask=[True, False])",
                "import numpy as np",
                "Reference error: complete namespace hashes are missing",
            ),
        ],
    )
    def test_namespace_does_not_pass_without_valid_reference(self, generated, reference, setup, expected_error):
        score, detail = evaluate_code(generated, "", [], reference_code=reference, setup_code=setup)

        assert score == 0.0
        assert detail.startswith(expected_error)

    def test_empty_generated_returns_zero(self):
        score, msg = evaluate_code("", "f", [])
        assert score == 0.0
        assert "No code" in msg

    def test_entry_point_not_found_with_tests(self):
        # Direct-tests path (CoderEval): entry_point must exist in code
        score, msg = evaluate_code("def g(): return 1", "f", ["assert True"])
        assert score == 0.0
        assert "Entry point 'f' not found" in msg

    @patch.object(cb, "_run_sandbox")
    def test_direct_tests_passing(self, mock_sandbox):
        mock_sandbox.return_value = {"ok": True, "error": None, "passed": 2, "total": 3}
        score, msg = evaluate_code("def f(): return 1", "f", ["assert f() == 1", "assert True", "assert False"])
        assert score == pytest.approx(2 / 3)
        assert "2/3" in msg

    @patch.object(cb, "_run_sandbox")
    def test_direct_tests_code_error(self, mock_sandbox):
        mock_sandbox.return_value = {"ok": False, "error": "NameError", "passed": 0, "total": 0}
        score, msg = evaluate_code("def f(): return 1", "f", ["assert True"])
        assert score == 0.0
        assert "Code error" in msg

    @patch.object(cb, "_run_sandbox")
    def test_no_tests_no_errors_returns_one(self, mock_sandbox):
        mock_sandbox.return_value = {"ok": True, "error": None, "passed": 0, "total": 0}
        score, msg = evaluate_code("def f(): pass", "f", [])
        assert score == 1.0
        assert "OK" in msg

    @patch.object(cb, "_run_sandbox")
    def test_no_tests_with_setup_code(self, mock_sandbox):
        mock_sandbox.return_value = {"ok": True, "error": None, "passed": 0, "total": 0}
        # No tests, no reference → falls through to bare execution
        score, msg = evaluate_code("x = 1", "f", [], setup_code="import os")
        assert score == 1.0
        assert "OK" in msg


# ======================================================================
# exec_sandboxed
# ======================================================================


class TestExecSandboxed:
    @patch.object(cb, "_run_sandbox")
    def test_returns_ok(self, mock_sandbox):
        mock_sandbox.return_value = {"ok": True, "error": None}
        ok, err = exec_sandboxed("x = 1")
        assert ok is True
        assert err is None

    @patch.object(cb, "_run_sandbox")
    def test_returns_error(self, mock_sandbox):
        mock_sandbox.return_value = {"ok": False, "error": "NameError: x"}
        ok, err = exec_sandboxed("undefined_thing()")
        assert ok is False
        assert "NameError" in err

    @patch.object(cb, "_run_sandbox")
    def test_passes_timeout(self, mock_sandbox):
        mock_sandbox.return_value = {"ok": True, "error": None}
        exec_sandboxed("x = 1", timeout=42)
        # Check sandbox was called with timeout arg
        args, kwargs = mock_sandbox.call_args
        # Either positional or keyword
        assert (len(args) >= 2 and args[1] == 42) or kwargs.get("timeout") == 42


# ======================================================================
# collect_system_metrics
# ======================================================================


class TestCollectSystemMetrics:
    @patch.object(cb, "subprocess")
    @patch("psutil.cpu_percent", return_value=42.0)
    @patch("psutil.virtual_memory")
    def test_returns_cpu_and_ram(self, mock_vm, mock_cpu, mock_subprocess):
        mock_vm.return_value = MagicMock(percent=50.0, used=8 * 1024**3, total=16 * 1024**3)
        mock_subprocess.run.return_value = MagicMock(returncode=1, stdout="", stderr="")
        metrics = collect_system_metrics()
        assert metrics["cpu_percent"] == 42.0
        assert metrics["ram_percent"] == 50.0
        assert metrics["ram_used_gb"] == pytest.approx(8.0)
        assert metrics["ram_total_gb"] == pytest.approx(16.0)

    @patch.object(cb, "subprocess")
    @patch("psutil.cpu_percent", return_value=42.0)
    @patch("psutil.virtual_memory")
    def test_parses_nvidia_smi(self, mock_vm, mock_cpu, mock_subprocess):
        mock_vm.return_value = MagicMock(percent=50.0, used=8 * 1024**3, total=16 * 1024**3)
        mock_subprocess.run.return_value = MagicMock(
            returncode=0,
            stdout="55, 42, 4096, 8192, 70\n",
            stderr="",
        )
        metrics = collect_system_metrics()
        assert metrics["gpu_util"] == 55.0
        assert metrics["gpu_mem_util"] == 42.0
        assert metrics["gpu_mem_used_gb"] == pytest.approx(4.0)
        assert metrics["gpu_mem_total_gb"] == pytest.approx(8.0)
        assert metrics["gpu_temp"] == 70.0


# ======================================================================
# _resolve_models (tolerantes Key-Matching, REAP-/Mischquant-Keys)
# ======================================================================


class _Args:
    def __init__(
        self,
        model_key=None,
        api_model=None,
        sample_size=10,
        benchmark="DS1000",
        non_interactive=True,
        qwen_prompt=False,
        thinking=False,
        no_structured_output=False,
        keep_response=False,
        seed=2026,
    ) -> None:
        self.model_key = model_key
        self.api_model = api_model
        self.sample_size = sample_size
        self.benchmark = benchmark
        self.non_interactive = non_interactive
        self.qwen_prompt = qwen_prompt
        self.thinking = thinking
        self.no_structured_output = no_structured_output
        self.keep_response = keep_response
        self.seed = seed


def _fake_model(key, display=None) -> dict[str, Any]:
    return {
        "key": key,
        "model_identifier": key,
        "display": display or key,
        "variant": key,
        "quant": "",
        "variants": [],
        "identifier": "",
        "params": "",
        "publisher": "",
        "vram_gb": "",
        "modelKey": key,
    }


class TestResolveModels:
    @patch.object(cb, "get_available_models")
    def test_exact_key_match(self, mock_get):
        mock_get.return_value = [_fake_model("unsloth/phi-4")]
        args = _Args(model_key="unsloth/phi-4")
        models = cb._resolve_models(args)
        assert len(models) == 1
        assert models[0]["key"] == "unsloth/phi-4"

    @patch.object(cb, "get_available_models")
    def test_exact_registry_key_excludes_other_publishers_with_same_base_name(self, mock_get):
        mock_get.return_value = [
            {
                **_fake_model("liquidai/lfm2.5-8b-a1b@q6_k"),
                "registry_key": "liquidai/lfm2.5-8b-a1b@q6_k",
            },
            {
                **_fake_model("unsloth/lfm2.5-8b-a1b@mxfp4"),
                "registry_key": "unsloth/lfm2.5-8b-a1b@mxfp4",
            },
        ]
        args = _Args(model_key="unsloth/lfm2.5-8b-a1b@mxfp4")
        models = cb._resolve_models(args)
        assert [model["registry_key"] for model in models] == ["unsloth/lfm2.5-8b-a1b@mxfp4"]

    @patch.object(cb, "get_available_models")
    def test_ambiguous_quantless_key_fails_closed(self, mock_get):
        mock_get.return_value = [
            _fake_model("lfm2.5-8b-a1b@q6_k"),
            _fake_model("lfm2.5-8b-a1b@mxfp4"),
        ]
        args = _Args(model_key="lfm2.5-8b-a1b")
        with pytest.raises(SystemExit):
            cb._resolve_models(args)

    @patch.object(cb, "get_available_models")
    def test_explicit_quant_never_falls_back_to_other_variant(self, mock_get):
        mock_get.return_value = [
            {
                **_fake_model("publisher/model@q6_k"),
                "registry_key": "publisher/model@q6_k",
            }
        ]
        args = _Args(model_key="publisher/model@q5_k_s")
        with pytest.raises(SystemExit):
            cb._resolve_models(args)

    @patch.object(cb, "get_available_models")
    def test_explicit_quant_alias_matches_only_same_quant(self, mock_get):
        mock_get.return_value = [
            {
                **_fake_model("publisher/model@Q5-K-S"),
                "registry_key": "publisher/model@Q5-K-S",
            },
            {
                **_fake_model("publisher/model@q6_k"),
                "registry_key": "publisher/model@q6_k",
            },
        ]
        args = _Args(model_key="publisher/model@q5_k_s")
        models = cb._resolve_models(args)
        assert [model["registry_key"] for model in models] == ["publisher/model@Q5-K-S"]

    @patch.object(cb, "get_available_models")
    def test_registry_mixed_key_requires_proven_publisher(self, mock_get):
        # REAP-Fall: Launcher übergibt Registry-Key mit '@mixed', LMS-Key
        # ist der Basis-Key ohne Quant (Fix 13.08.: REAP DS1000/CoderEval).
        mock_get.return_value = [_fake_model("gemma4-26b-a4b-reap-25")]
        args = _Args(model_key="crucible-labs/gemma4-26b-a4b-reap-25@mixed")
        with pytest.raises(SystemExit):
            cb._resolve_models(args)

    @patch.object(cb, "get_available_models")
    def test_unknown_mixed_key_cannot_relabel_concrete_quant(self, mock_get):
        # Umgekehrte Richtung: LMS-Key mit Quant (@Q3_K) gegen Registry-@mixed.
        mock_get.return_value = [_fake_model("gemma4-26b-a4b-reap-25@Q3_K")]
        args = _Args(model_key="crucible-labs/gemma4-26b-a4b-reap-25@mixed")
        with pytest.raises(SystemExit):
            cb._resolve_models(args)

    @patch.object(cb, "get_available_models")
    def test_unknown_key_errors(self, mock_get):
        mock_get.return_value = [_fake_model("unsloth/phi-4")]
        args = _Args(model_key="does-not-exist")
        with pytest.raises(SystemExit):
            cb._resolve_models(args)


def test_custom_pipeline_selects_exact_manifest_tasks_and_fails_on_stale_id():
    tasks = [
        {"task_id": "second", "_manifest_ordinal": 1},
        {"task_id": "first", "_manifest_ordinal": 0},
    ]
    selected = cb._select_manifest_tasks(tasks, ["first", "second"], sample_size=2)
    assert [task["task_id"] for task in selected] == ["first", "second"]

    with pytest.raises(ValueError, match="do not match"):
        cb._select_manifest_tasks(tasks, ["missing"], sample_size=1)


def test_custom_manifest_confirmation_requires_one_result_per_selected_task():
    tasks = [
        {"task_id": "first", "_manifest_ordinal": 0},
        {"task_id": "second", "_manifest_ordinal": 1},
    ]
    results = [{"task_index": 2}, {"task_index": 1}]

    assert cb._confirmed_manifest_task_ids(tasks, results, ["first", "second"]) == [
        "first",
        "second",
    ]

    with pytest.raises(ValueError, match="do not cover every manifest task"):
        cb._confirmed_manifest_task_ids(tasks, [{"task_index": 1}], ["first", "second"])


class TestModelSupportsReasoning:
    @pytest.fixture(autouse=True)
    def _reasoning_registry(self, monkeypatch) -> None:
        # Exercise the real resolver without relying on a private local catalog.
        monkeypatch.setattr(
            "model_registry.load_registry",
            lambda: {
                "techhermit/gemma-4-26b-a4b-it-reap126@iq4_nl": {"reasoning": "thinking"},
                "lmstudio-community/qwen2.5-coder-14b-instruct@q4_k_m": {"reasoning": "instruct"},
                "unsloth/phi-4@q5_k_m": {"reasoning": "thinking"},
            },
        )

    def test_quantless_lms_key_resolves_reap_registry_entry(self):
        # REAP-Fall: LMS modelKey ohne Quant muss auf den vorhandenen
        # techhermit-Registryeintrag mit Quant-Suffix auflösen.
        assert cb._model_supports_reasoning("gemma-4-26b-a4b-it-reap126") is True

    def test_full_registry_key_with_quant(self):
        assert cb._model_supports_reasoning("techhermit/gemma-4-26b-a4b-it-reap126@iq4_nl") is True

    def test_instruct_model_returns_false(self):
        assert cb._model_supports_reasoning("qwen2-5-coder-14b-instruct") is False

    def test_thinking_model_returns_true(self):
        assert cb._model_supports_reasoning("unsloth/phi-4") is True

    def test_unknown_model_returns_none(self):
        assert cb._model_supports_reasoning("totally-unknown-model-xyz") is None
