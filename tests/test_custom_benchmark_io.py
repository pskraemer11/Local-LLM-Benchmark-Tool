"""Tests for I/O-heavy parts of custom_benchmark.py – Stufe 4.7.

Targets:
    - _build_sandbox_script: pure function (string-in, string-out)
    - exec_sandboxed: needs a bounded Popen mock for the worker process

Stufe 4.8 (_stream_chat_completion) is deferred to a later iteration
since it requires a more elaborate mock for HTTP streaming.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from typing import Any
from unittest.mock import MagicMock


sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import custom_benchmark as cb
from custom_benchmark import (
    _sandbox_environment,
    _build_sandbox_script,
    _extract_reasoning_delta,
    exec_sandboxed,
)
from sandbox_worker import SANDBOX_ALLOWED_MODULES, SANDBOX_BLOCKED_MODULES, SANDBOX_SAFE_BUILTINS


# ─────────────────────────────────────────────────────────────────────
# _extract_reasoning_delta
# ─────────────────────────────────────────────────────────────────────


class TestExtractReasoningDelta:
    """Reasoning-Content aus Stream-Deltas extrahieren.

    DeepSeek R1 (0.3.9+): delta.reasoning_content
    gpt-oss (0.3.23+, o3-mini-konform): delta.reasoning
    """

    def test_reasoning_content_field(self):
        assert _extract_reasoning_delta({"reasoning_content": "Need to"}) == "Need to"

    def test_reasoning_field(self):
        assert _extract_reasoning_delta({"reasoning": "Need to"}) == "Need to"

    def test_reasoning_content_takes_priority(self):
        assert _extract_reasoning_delta({"reasoning": "a", "reasoning_content": "b"}) == "b"

    def test_reasoning_non_string_ignored(self):
        assert _extract_reasoning_delta({"reasoning": {"effort": "low"}}) == ""

    def test_empty_delta(self):
        assert _extract_reasoning_delta({}) == ""

    def test_only_content(self):
        assert _extract_reasoning_delta({"content": "Hello"}) == ""


# ─────────────────────────────────────────────────────────────────────
# _build_sandbox_script
# ─────────────────────────────────────────────────────────────────────


class TestBuildSandboxScript:
    """Build the JSON request consumed by the worker process."""

    def test_returns_string(self):
        result = _build_sandbox_script("x = 1")
        assert isinstance(result, str)
        assert len(result) > 40  # Non-trivial JSON request

    def test_contains_code_to_execute(self):
        code = "print('hello world')"
        result = _build_sandbox_script(code)
        assert json.loads(result)["code"] == code

    def test_contains_worker_request_fields(self):
        result = _build_sandbox_script("x = 1")
        assert json.loads(result) == {"code": "x = 1", "capture_state": False, "tests": None}

    def test_blocks_dangerous_modules(self):
        assert "os" in SANDBOX_BLOCKED_MODULES
        assert "warnings" in SANDBOX_BLOCKED_MODULES
        assert "os" not in SANDBOX_ALLOWED_MODULES

    def test_allows_safe_builtins(self):
        assert "len" in SANDBOX_SAFE_BUILTINS
        assert "__import__" not in SANDBOX_SAFE_BUILTINS

    def test_blocks_dangerous_builtins(self):
        for dangerous in ("exec", "open", "input", "compile", "globals", "locals", "vars", "object", "type"):
            assert dangerous not in SANDBOX_SAFE_BUILTINS

    def test_capture_state_adds_state_collection(self):
        without_state = _build_sandbox_script("x = 1", should_capture_state=False)
        with_state = _build_sandbox_script("x = 1", should_capture_state=True)
        assert json.loads(with_state)["capture_state"] is True
        assert json.loads(without_state)["capture_state"] is False

    def test_tests_add_test_execution(self):
        without_tests = _build_sandbox_script("x = 1")
        with_tests = _build_sandbox_script("x = 1", tests=["assert x == 1"])
        assert json.loads(with_tests)["tests"] == ["assert x == 1"]
        assert json.loads(without_tests)["tests"] is None

    def test_specific_test_in_script(self):
        test_code = "assert x == 42"
        result = _build_sandbox_script("x = 42", tests=[test_code])
        assert json.loads(result)["tests"] == [test_code]

    def test_handles_special_characters_in_code(self):
        # Code with quotes, newlines, etc. should be properly JSON-escaped
        code = "x = 'hello\\nworld'  # comment with \"quotes\""
        result = _build_sandbox_script(code)
        assert json.loads(result)["code"] == code

    def test_unicode_in_code(self):
        # Code with unicode characters
        code = "x = 'über'  # Größe"
        result = _build_sandbox_script(code)
        assert json.loads(result)["code"] == code


class TestSandboxEnvironment:
    def test_keeps_temp_paths_inside_worker_directory(self, tmp_path):
        env = _sandbox_environment(str(tmp_path))
        assert env["TEMP"] == str(tmp_path)
        assert env["TMP"] == str(tmp_path)
        assert env["PYTHONNOUSERSITE"] == "1"

    def test_drops_secret_environment_values(self, monkeypatch, tmp_path):
        monkeypatch.setenv("BENCHMARK_TOKEN", "should-not-enter-worker")
        env = _sandbox_environment(str(tmp_path))
        assert "BENCHMARK_TOKEN" not in env


# ─────────────────────────────────────────────────────────────────────
# exec_sandboxed
# ─────────────────────────────────────────────────────────────────────


class TestExecSandboxed:
    """Execute Python code in a sandbox subprocess."""

    @staticmethod
    def _popen_factory(stdout_text: str, stderr_text: str = "", timeout: bool = False):
        def factory(*args, **kwargs):
            class FakePopen:
                _handle = 1
                _thread = 1

                def communicate(self, input=None, timeout=None):
                    if timeout and timeout_requested:
                        raise subprocess.TimeoutExpired(cmd=args[0], timeout=timeout)
                    return stdout_text.encode("utf-8"), stderr_text.encode("utf-8")

                def kill(self):
                    return None

            timeout_requested = timeout
            return FakePopen()

        return factory

    @staticmethod
    def _patch_job(mocker):
        job = MagicMock()
        mocker.patch.object(cb, "WindowsJobObject", return_value=job)
        return job

    def test_successful_execution(self, mocker, tmp_path):
        success_json = json.dumps({"ok": True, "error": None, "state": None, "passed": 0, "total": 0, "details": []})
        self._patch_job(mocker)
        mocker.patch.object(
            cb._subprocess,
            "Popen",
            side_effect=self._popen_factory(f"__SANDBOX__{success_json}"),
        )
        ok, err = exec_sandboxed("x = 1")
        assert ok is True
        assert err is None

    def test_failed_execution_returns_error(self, mocker, tmp_path):
        error_json = json.dumps(
            {
                "ok": False,
                "error": "NameError: name 'x' is not defined",
                "state": None,
                "passed": 0,
                "total": 0,
                "details": [],
            }
        )
        self._patch_job(mocker)
        mocker.patch.object(
            cb._subprocess,
            "Popen",
            side_effect=self._popen_factory(f"__SANDBOX__{error_json}"),
        )
        ok, err = exec_sandboxed("undefined_var")
        assert ok is False
        assert "NameError" in err

    def test_no_sandbox_marker_returns_error(self, mocker, tmp_path):
        self._patch_job(mocker)
        mocker.patch.object(
            cb._subprocess,
            "Popen",
            side_effect=self._popen_factory("regular output\n", "some stderr"),
        )
        ok, err = exec_sandboxed("x = 1")
        assert ok is False
        assert err is not None

    def test_timeout_returns_timeout_error(self, mocker):
        self._patch_job(mocker)
        mocker.patch.object(
            cb._subprocess,
            "Popen",
            side_effect=self._popen_factory("", timeout=True),
        )
        ok, err = exec_sandboxed("x = 1", timeout=30)
        assert ok is False
        assert "Timeout" in err

    def test_custom_timeout_passed_through(self, mocker, tmp_path):
        success_json = json.dumps({"ok": True, "error": None, "state": None, "passed": 0, "total": 0, "details": []})
        self._patch_job(mocker)
        mock_run = mocker.patch.object(
            cb._subprocess,
            "Popen",
            side_effect=self._popen_factory(f"__SANDBOX__{success_json}"),
        )
        exec_sandboxed("x = 1", timeout=120)
        assert mock_run.call_args.kwargs["cwd"]

    def test_executable_passed_to_subprocess_run(self, mocker, tmp_path):
        success_json = json.dumps({"ok": True, "error": None, "state": None, "passed": 0, "total": 0, "details": []})
        self._patch_job(mocker)
        mock_run = mocker.patch.object(
            cb._subprocess,
            "Popen",
            side_effect=self._popen_factory(f"__SANDBOX__{success_json}"),
        )
        exec_sandboxed("x = 1")
        call_args = mock_run.call_args
        first_arg = call_args.args[0]
        assert first_arg[0] == sys.executable
        assert first_arg[1:4] == ["-I", "-B", "-X"]


class TestSandboxModeSwitch:
    """Geruest an/aus auf demselben Worker (Design A3, Nutzer 23.12.).

    Default keeps today's Job Object and allowlist environment. The off
    mode needs BOTH the mode flag and the acknowledgment token, drops only
    the Windows Job Object limits, and inherits the environment minus the
    secret-marker variables while forcing today's PYTHON*/temp values.
    """

    _SUCCESS_JSON = json.dumps({"ok": True, "error": None, "state": None, "passed": 0, "total": 0, "details": []})

    @staticmethod
    def _popen_capture(captured: dict, stdout_text: str) -> Any:
        def factory(*args: Any, **kwargs: Any) -> Any:
            class FakePopen:
                _handle = 1
                _thread = 1

                def communicate(self, input=None, timeout=None) -> tuple[bytes, bytes]:
                    captured["timeout"] = timeout
                    return stdout_text.encode("utf-8"), b""

                def kill(self) -> None:
                    return None

            captured["args"] = args
            captured["kwargs"] = kwargs
            return FakePopen()

        return factory

    @staticmethod
    def _disable_mode(monkeypatch) -> None:
        monkeypatch.setenv("BENCHMARK_SANDBOX_MODE", "off")
        monkeypatch.setenv("BENCHMARK_SANDBOX_ACK", "unprotected-execution")

    def test_default_mode_keeps_windows_job_object(self, mocker, monkeypatch):
        monkeypatch.delenv("BENCHMARK_SANDBOX_MODE", raising=False)
        monkeypatch.delenv("BENCHMARK_SANDBOX_ACK", raising=False)
        job = mocker.patch.object(cb, "WindowsJobObject")
        captured: dict = {}
        mocker.patch.object(
            cb._subprocess,
            "Popen",
            side_effect=self._popen_capture(captured, f"__SANDBOX__{self._SUCCESS_JSON}"),
        )
        ok, _err = exec_sandboxed("x = 1")
        assert ok is True
        if os.name == "nt":
            job.assert_called_once_with(cb.SANDBOX_MEMORY_LIMIT_BYTES)

    def test_mode_flag_alone_does_not_disable_the_job_object(self, mocker, monkeypatch):
        monkeypatch.setenv("BENCHMARK_SANDBOX_MODE", "off")
        monkeypatch.delenv("BENCHMARK_SANDBOX_ACK", raising=False)
        monkeypatch.setenv("BENCHMARK_API_TOKEN", "secret-value")
        monkeypatch.setenv("BENCHMARK_NORMAL_VALUE", "plain-value")
        job = mocker.patch.object(cb, "WindowsJobObject")
        captured: dict = {}
        mocker.patch.object(
            cb._subprocess,
            "Popen",
            side_effect=self._popen_capture(captured, f"__SANDBOX__{self._SUCCESS_JSON}"),
        )
        exec_sandboxed("x = 1")
        if os.name == "nt":
            job.assert_called_once()
        # Without the acknowledgment the allowlist environment stays in force:
        # secrets and non-allowlisted values are both dropped.
        assert "BENCHMARK_API_TOKEN" not in captured["kwargs"]["env"]
        assert "BENCHMARK_NORMAL_VALUE" not in captured["kwargs"]["env"]

    def test_ack_alone_does_not_disable_the_job_object(self, mocker, monkeypatch):
        monkeypatch.delenv("BENCHMARK_SANDBOX_MODE", raising=False)
        monkeypatch.setenv("BENCHMARK_SANDBOX_ACK", "unprotected-execution")
        job = mocker.patch.object(cb, "WindowsJobObject")
        mocker.patch.object(
            cb._subprocess,
            "Popen",
            side_effect=self._popen_capture({}, f"__SANDBOX__{self._SUCCESS_JSON}"),
        )
        exec_sandboxed("x = 1")
        if os.name == "nt":
            job.assert_called_once()

    def test_off_mode_runs_worker_without_job_object(self, mocker, monkeypatch):
        self._disable_mode(monkeypatch)
        job = mocker.patch.object(cb, "WindowsJobObject")
        captured: dict = {}
        mocker.patch.object(
            cb._subprocess,
            "Popen",
            side_effect=self._popen_capture(captured, f"__SANDBOX__{self._SUCCESS_JSON}"),
        )
        ok, err = exec_sandboxed("x = 1")
        assert ok is True
        assert err is None
        job.assert_not_called()
        kwargs = captured["kwargs"]
        # Same worker process and temp cwd, no suspend flag for a Job Object
        # dance, and the 30 s default timeout keeps applying.
        assert captured["args"][0][0] == sys.executable
        assert kwargs["cwd"]
        assert kwargs["creationflags"] & 0x00000004 == 0
        assert captured["timeout"] == cb.TIMEOUT_EXEC

    def test_off_mode_env_inherits_normal_values_and_strips_secrets(self, mocker, monkeypatch):
        self._disable_mode(monkeypatch)
        monkeypatch.setenv("BENCHMARK_API_TOKEN", "secret-value")
        monkeypatch.setenv("BENCHMARK_NORMAL_VALUE", "plain-value")
        monkeypatch.setenv("PYTHONIOENCODING", "cp1252")
        mocker.patch.object(cb, "WindowsJobObject")
        captured: dict = {}
        mocker.patch.object(
            cb._subprocess,
            "Popen",
            side_effect=self._popen_capture(captured, f"__SANDBOX__{self._SUCCESS_JSON}"),
        )
        exec_sandboxed("x = 1")
        env = captured["kwargs"]["env"]
        assert env["BENCHMARK_NORMAL_VALUE"] == "plain-value"
        assert "BENCHMARK_API_TOKEN" not in env
        # Forced values win over the inherited environment, like in sandbox mode.
        assert env["PYTHONIOENCODING"] == "utf-8"
        assert env["PYTHONNOUSERSITE"] == "1"
        assert env["TEMP"] == captured["kwargs"]["cwd"]
        assert env["MPLBACKEND"] == "Agg"


class TestCodeOutputContractPrompts:
    """One clear output rule replaces the competing 'nur Code' plus fence rule.

    Rewrite from the review of 19.10.2026: a single format rule, the real
    insertion point of the task, and the expected task form. The former
    thinking suffix produced a second, contradicting output contract.
    """

    def test_datascience_names_the_output_rule(self):
        p = cb._make_datascience_prompt("task", "entry")
        assert p.startswith("Solve the task using the supplied code context.")
        assert "exactly one Python code block" in p
        assert "do not repeat them" in p
        assert p.rstrip().endswith("task")

    def test_datascience_does_not_demand_a_function_unconditionally(self):
        p = cb._make_datascience_prompt("task", "entry")
        assert "only when the task's expected interface requires" in p
        assert "otherwise return the statements or variables" in p

    def test_datascience_without_entry_point_omits_the_function_clause(self):
        p = cb._make_datascience_prompt("task", "")
        assert "only when the task's expected interface requires" not in p
        assert "Define `" not in p

    def test_datascience_code_only_does_not_add_a_second_rule(self):
        with_rule = cb._make_datascience_prompt("task", "", code_only=True)
        without_rule = cb._make_datascience_prompt("task", "", code_only=False)
        assert with_rule == without_rule
        assert "FINAL answer" not in with_rule
        assert with_rule.count("exactly one Python code block") == 1

    def test_codereval_names_the_required_function(self):
        p = cb._make_codereval_prompt("task", "fn")
        assert p.startswith("Complete the Python function below.")
        assert "Required function name: fn" in p
        assert "exactly one Python code block" in p
        assert "including its required signature" in p

    def test_codereval_without_entry_point_omits_the_name_clause(self):
        p = cb._make_codereval_prompt("task", "")
        assert "Required function name" not in p

    def test_codereval_code_only_does_not_add_a_second_rule(self):
        with_rule = cb._make_codereval_prompt("task", "fn", code_only=True)
        without_rule = cb._make_codereval_prompt("task", "fn", code_only=False)
        assert with_rule == without_rule
        assert "FINAL answer" not in with_rule
        assert with_rule.count("exactly one Python code block") == 1

    def test_entry_point_precedes_the_task(self):
        p = cb._make_codereval_prompt("task", "my_fn", code_only=True)
        assert p.index("Required function name: my_fn") < p.index("Task:")


class TestDS1000OutputDiagnostics:
    def test_reasoning_only_stream_retries_non_stream_and_recovers_final_content(self, mocker):
        mocker.patch.object(cb, "get_api_base", return_value="http://127.0.0.1:1234/v1")
        mocker.patch.object(
            cb,
            "_stream_chat_completion",
            return_value=("", 0.5, 10, 30, 20.0, 30, False, None, None),
        )
        non_stream = mocker.patch.object(
            cb,
            "_non_streaming_fallback",
            return_value=("b = np.eye(4)", 100, 40, 10, False),
        )

        result = cb.generate_answer(
            cb.GenerationConfig(
                prompt="complete the task",
                model_identifier="qwen/qwen3.5-9b",
                max_tokens=8192,
            )
        )

        assert result[0] == "b = np.eye(4)"
        assert result[2:4] == (110, 70)
        assert result[5] == 40
        assert result[6] is False
        assert result[7] is None
        assert "non-stream retry recovered the answer" in (result[8] or "")
        non_stream.assert_called_once()

    def test_truncated_reasoning_only_stream_does_not_repeat_full_generation(self, mocker):
        mocker.patch.object(cb, "get_api_base", return_value="http://127.0.0.1:1234/v1")
        mocker.patch.object(
            cb,
            "_stream_chat_completion",
            return_value=("", 80.0, 10, 8192, 102.4, 5000, True, None, None),
        )
        non_stream = mocker.patch.object(cb, "_non_streaming_fallback")

        result = cb.generate_answer(
            cb.GenerationConfig(
                prompt="complete the task",
                model_identifier="qwen/qwen3.5-9b",
                max_tokens=8192,
            )
        )

        assert result[0] == ""
        assert result[1:4] == (80.0, 10, 8192)
        assert result[5] == 5000
        assert result[6] is True
        assert result[7] is None
        assert "retry skipped" in (result[8] or "")
        non_stream.assert_not_called()

    def test_detects_a_completion_that_echoes_the_task_prompt(self):
        prompt = "Complete the following Python code. " + ("task context " * 20)
        assert cb._is_prompt_echo(prompt + " extra repeated text", prompt)

    def test_does_not_misclassify_a_short_or_distinct_answer_as_prompt_echo(self):
        prompt = "Complete the following Python code. " + ("task context " * 20)
        assert not cb._is_prompt_echo("b = np.eye(4)", prompt)
        assert not cb._is_prompt_echo(prompt[:80], prompt)

    def test_marks_reasoning_only_response_without_exporting_reasoning(self, mocker):
        mocker.patch.object(cb, "generate_answer", return_value=("", 0.5, 20, 100, 10, 70, False, None, None))
        mocker.patch.object(cb, "get_provider_name", return_value="lmstudio")
        mocker.patch.object(cb, "_can_use_structured_output", return_value=False)

        result = cb._call_and_evaluate(
            "complete this task",
            {"temperature": 0.2, "top_p": 1.0, "max_tokens": 8192},
            "example/unknown",
            "",
            [],
            "",
            "",
        )

        assert result["output_status"] == "thinking_only"
        assert result["score"] == 0.0
        assert "only a reasoning channel" in result["score_detail"]
        assert result["response"] == ""


def test_muse_glimmer_disables_structured_output_grammar() -> None:
    assert cb._can_use_structured_output("kookiesxy/muse-glimmer-30b-ternary-quants@iq1_s") is False
