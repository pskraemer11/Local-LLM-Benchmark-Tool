import io
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import NoReturn
from unittest.mock import MagicMock, patch

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

import run_benchmarks as rb
from run_benchmarks import (
    ALL_BENCHMARKS,
    API_BASE,
    _build_lmeval_cmd,
    _ensure_model_still_loaded,
    _get_evaluation_parameters,
    _get_safe_context,
    _is_gemma_model,
    _is_gptoss_model,
    _is_moe_model,
    _is_qwen3_5_model,
    _is_qwen3_6_model,
    _is_qwen3_8_model,
    _is_reasoning_model,
    _model_family,
    _model_short_name,
    _parse_subset_score,
    _resolve_num_parallel,
    _verify_lmeval_sample_log,
    resolve_benchmarks,
    resolve_models,
)
from run_benchmarks import (
    SAFE_CONTEXT_FALLBACK as SAFE_CONTEXT,
)


def test_provider_child_environment_sets_tool_eval_api_key(monkeypatch):
    monkeypatch.delenv("LMS_OPENAI_AUTH_TOKEN", raising=False)
    monkeypatch.setenv("LMS_OpenAI_AUTH_TOKEN", "local-test-token")
    context = SimpleNamespace(name="llama_cpp", base_url="http://127.0.0.1:8081/v1")

    child_env = rb._provider_child_environment(context)

    assert child_env["OPENAI_API_KEY"] == "local-test-token"
    assert child_env["LLM_API_KEY"] == "local-test-token"
    assert child_env["TOOL_EVAL_API_KEY"] == "local-test-token"


@pytest.mark.parametrize("text", ["- unexpected-list\n", "unexpected-scalar\n"])
def test_registry_context_loader_rejects_non_mapping_yaml(monkeypatch, mocker, text):
    monkeypatch.setattr(rb, "_REGISTRY_DATA", None)
    monkeypatch.setattr(rb, "_REGISTRY_NORM", None)
    mocker.patch("pathlib.Path.exists", return_value=True)
    mocker.patch("builtins.open", mocker.mock_open(read_data=text))

    assert rb._load_registry_for_context() == ({}, {})
    assert rb._check_reasoning_registry("publisher/model@q4_k_m") is None


def test_task_until_loader_handles_lmeval_function_tags_without_global_registration(monkeypatch, tmp_path):
    import yaml

    task_path = tmp_path / "local_task.yaml"
    task_path.write_text(
        "process_results: !function module.process\ngeneration_kwargs:\n  until: ['STOP']\n",
        encoding="utf-8",
    )
    original_constructors = dict(yaml.SafeLoader.yaml_multi_constructors)
    monkeypatch.setattr(rb, "LMEVAL_TASKS_DIR", str(tmp_path))

    assert rb._task_yaml_has_until_sequence("local_task") is True
    task_path.write_text("generation_kwargs:\n  until: []\n", encoding="utf-8")
    assert rb._task_yaml_has_until_sequence("local_task") is False
    assert yaml.SafeLoader.yaml_multi_constructors == original_constructors


class TestCustomComparisonManifest:
    @staticmethod
    def _run_custom(
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        stdout: str,
    ) -> tuple[MagicMock, SimpleNamespace]:
        data_dir = tmp_path / "data"
        data_dir.mkdir()
        (data_dir / "data_science.jsonl").write_text("{}\n", encoding="utf-8")
        monkeypatch.setattr(rb, "DATA_DIR", str(data_dir))
        monkeypatch.setattr(rb, "_provider_child_environment", lambda _context: {})
        process = MagicMock(returncode=0, stdout=stdout, stderr="")
        context = SimpleNamespace(name="llama_cpp", base_url="http://127.0.0.1:18089/v1")
        return process, context

    def test_custom_manifest_execution_ids_are_returned_to_launcher(self, monkeypatch, tmp_path):
        selected = ["161"]
        process, context = self._run_custom(
            monkeypatch,
            tmp_path,
            '[MANIFEST_TASK_IDS] ["161"]\nAverage score: 0%\n',
        )
        with patch.object(rb.subprocess, "run", return_value=process):
            result = rb.run_custom_benchmark(
                {"key": "publisher/model@q4_k_m", "registry_key": "publisher/model@q4_k_m", "display": "Model"},
                {"name": "DS1000", "file": "data_science.jsonl", "category": "coding"},
                sample_size=1,
                selected_task_ids=selected,
                provider_context=context,
            )

        assert result is not None
        assert result["selected_ids"] == selected

    def test_custom_manifest_rejects_different_subprocess_task_ids(self, monkeypatch, tmp_path):
        process, context = self._run_custom(
            monkeypatch,
            tmp_path,
            '[MANIFEST_TASK_IDS] ["other"]\nAverage score: 100%\n',
        )
        with patch.object(rb.subprocess, "run", return_value=process):
            with pytest.raises(ValueError, match="did not confirm"):
                rb.run_custom_benchmark(
                    {"key": "publisher/model@q4_k_m", "registry_key": "publisher/model@q4_k_m", "display": "Model"},
                    {"name": "DS1000", "file": "data_science.jsonl", "category": "coding"},
                    sample_size=1,
                    selected_task_ids=["161"],
                    provider_context=context,
                )


def test_launcher_unloads_model_when_manifest_execution_fails(monkeypatch):
    args = SimpleNamespace(thinking=False)
    model = {"key": "publisher/model@q4_k_m", "display": "Model"}
    provider_context = SimpleNamespace(
        name="llama_cpp",
        base_url="http://127.0.0.1:18089/v1",
        capabilities=SimpleNamespace(can_unload_models=True),
    )
    monkeypatch.setattr(rb, "_parse_args", lambda: (args, None))
    monkeypatch.setattr(rb, "_acquire_single_instance_lock", lambda: None)
    monkeypatch.setattr(rb, "get_provider_context", lambda: provider_context)
    monkeypatch.setattr(rb, "get_available_models", lambda **_kwargs: [model])
    monkeypatch.setattr(rb, "_resolve_models", lambda _args, available: available)
    monkeypatch.setattr(rb, "_resolve_benchmarks", lambda _args: [{"name": "DS1000"}])
    monkeypatch.setattr(rb, "_validate_comparison_manifest_for_run", lambda *_args: {"pipelines": {}})
    monkeypatch.setattr(rb, "_start_proxy_if_needed", lambda *_args: None)
    monkeypatch.setattr(rb, "_check_registry_for_model", lambda *_args: False)
    monkeypatch.setattr(rb, "_load_model", lambda *_args: "publisher/model@q4_k_m")
    monkeypatch.setattr(
        rb,
        "_run_benchmarks_for_model",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(ValueError("manifest mismatch")),
    )
    stop_proxy = MagicMock()
    unload = MagicMock(return_value=True)
    monkeypatch.setattr(rb, "_stop_lmeval_proxy", stop_proxy)
    monkeypatch.setattr(rb, "unload_all", unload)

    with pytest.raises(ValueError, match="manifest mismatch"):
        rb.main()

    stop_proxy.assert_called_once_with()
    unload.assert_called_once_with()


def _patch_gpt_oss_registry(mocker):
    import benchmark_config as bc

    registry = {key: entry for key, entry in bc._load_quant_registry().items() if "gpt-oss-20b" not in key.lower()}
    gpt_entry = {
        "blueprint": "gptoss_reasoning",
        "reasoning": "thinking",
        "sampling_source": "web-research",
        "sampling": {
            category: {"temperature": 1.0, "top_p": 1.0} for category in ("coding", "knowledge", "agentic", "math")
        },
    }
    # Give this request its own exact publisher/quant fixture. A newly
    # installed GPT-OSS variant from another publisher must not make these
    # request-output tests depend on the user's changing local inventory.
    registry["unsloth/gpt-oss-20b@mxfp4"] = dict(gpt_entry)
    mocker.patch.object(bc, "_load_quant_registry", return_value=registry)


# ======================================================================
# Detection helpers
# ======================================================================


class TestModelDetection:
    def test_qwen3_6_detection(self):
        assert _is_qwen3_6_model("qwen3.6-30b-a3b-instruct") is True
        assert _is_qwen3_6_model("Qwen3.6-something") is True
        assert _is_qwen3_6_model("qwen3-32b") is False
        assert _is_qwen3_6_model("llama3") is False

    def test_qwen3_8_detection(self):
        assert _is_qwen3_8_model("qwen3.8-27b") is True
        assert _is_qwen3_8_model("qwen3.6-27b") is False

    def test_qwen3_5_detection(self):
        assert _is_qwen3_5_model("qwen3.5-72b-instruct") is True
        assert _is_qwen3_5_model("Qwopus3-something") is True
        assert _is_qwen3_5_model("qwen3.6") is False
        assert _is_qwen3_5_model("llama") is False

    def test_gptoss_detection(self):
        assert _is_gptoss_model("gpt-oss-20b") is True
        assert _is_gptoss_model("GPT-OSS-120b") is True
        assert _is_gptoss_model("gpt-4") is False

    def test_gemma_detection(self):
        assert _is_gemma_model("gemma-3-12b") is True
        assert _is_gemma_model("GEMMA-2-9b") is True
        assert _is_gemma_model("llama") is False

    def test_moe_detection(self):
        # MOE pattern: digits+B-letter-digits+B (e.g. "8b-a1b", "30b-a3b")
        assert _is_moe_model("qwen3-moe-30b-a3b-instruct") is True
        assert _is_moe_model("llama-moe-30b-a4b") is True
        assert _is_moe_model("plain-7b") is False
        assert _is_moe_model("qwen3-a3b-instruct") is False  # no leading "Xb"
        assert _is_moe_model("llama-8b") is False

    def test_reasoning_detection(self):
        # Mock registry with reasoning field using real normalized keys
        registry_data = {
            "deepseek-r1-distill-7b": {
                "reasoning": "thinking",
                "context_length": 16384,
            },
            "o1-reasoning": {
                "reasoning": "thinking",
                "context_length": 16384,
            },
            "think-model": {
                "reasoning": "thinking",
                "context_length": 16384,
            },
            "llama-3b": {
                "reasoning": "instruct",
                "context_length": 8192,
            },
        }
        norm_map = {
            "deepseek-r1-distill-7b": "deepseek-r1-distill-7b",
            "o1-reasoning": "o1-reasoning",
            "think-model": "think-model",
            "llama-3b": "llama-3b",
        }
        with patch.object(rb, "_load_registry_for_context", return_value=(registry_data, norm_map)):
            assert _is_reasoning_model("deepseek-r1-distill-7b") is True
            assert _is_reasoning_model("o1-reasoning") is True
            assert _is_reasoning_model("think-model") is True
            assert _is_reasoning_model("llama-3b") is False


# ======================================================================
# Model utility helpers
# ======================================================================


class TestModelHelpers:
    def test_num_parallel_uses_one_worker_for_small_samples(self):
        assert _resolve_num_parallel(1) == 1
        assert _resolve_num_parallel(5) == 1

    def test_num_parallel_uses_three_workers_above_small_sample_threshold(self):
        assert _resolve_num_parallel(6) == 3
        assert _resolve_num_parallel(20) == 3

    def test_num_parallel_respects_provider_capability(self):
        context = MagicMock()
        context.capabilities.max_parallel = 2
        assert _resolve_num_parallel(20, context) == 2

    def test_num_parallel_ignores_invalid_provider_capability(self):
        context = MagicMock()
        context.capabilities.max_parallel = 0
        assert _resolve_num_parallel(20, context) == 3

    def test_model_short_name_basic(self):
        assert _model_short_name("plain-model") == "plain-model"

    def test_model_short_name_replaces_slashes(self):
        # Implementation replaces / and \ with _, so no "last segment" split
        # (rsplit in lines 118-120 is dead code since sep is gone after line 117).
        assert _model_short_name("author/my-model") == "author_my-model"
        assert _model_short_name("author\\my-model") == "author_my-model"

    def test_model_short_name_replaces_spaces(self):
        assert _model_short_name("my model name") == "my_model_name"

    def test_model_short_name_truncates_to_30(self):
        long_name = "a" * 100
        assert len(_model_short_name(long_name)) == 30

    def test_model_family_returns_last_segment(self):
        assert _model_family("publisher/my-model") == "my-model"
        assert _model_family("publisher\\my-model") == "my-model"
        assert _model_family("plain-model") == "plain-model"
        assert _model_family("author/Mixed-Case") == "mixed-case"

    def test_safe_context_returns_matching_value(self):
        # pick first SAFE_CONTEXT pattern that exists
        first_pattern = next(iter(SAFE_CONTEXT))
        expected = SAFE_CONTEXT[first_pattern]
        assert _get_safe_context(first_pattern) == expected

    def test_safe_context_returns_none_for_unknown(self):
        assert _get_safe_context("definitely-not-in-the-list-xyz") is None

    def test_gguf_lookup_uses_configured_model_root(self, tmp_path, monkeypatch):
        model_path = tmp_path / "vendor" / "model" / "model-Q4_K_M.gguf"
        model_path.parent.mkdir(parents=True)
        model_path.write_bytes(b"GGUF")
        monkeypatch.setenv("GGUF_MODEL_ROOT", str(tmp_path))

        assert rb._resolve_model_gguf_path("vendor/model") == str(model_path)


# ======================================================================
# resolve_models
# ======================================================================


class TestResolveModels:
    @pytest.fixture
    def sample_models(self):
        # Code-Review 2026-07-18 §4.1: EXCLUDE_KEYWORDS filtering moved
        # upstream into get_available_models(). These tests receive
        # pre-filtered models (whisper is gone).
        return [
            {"key": "qwen3.6-30b", "display": "Qwen3.6 30B", "name": "Qwen3.6", "quant": ""},
            {"key": "llama-8b", "display": "Llama 8B", "name": "Llama 8B", "quant": ""},
        ]

    def test_none_arg_returns_all_filtered(self, sample_models, capsys):
        result = resolve_models(sample_models, None)
        assert result is not None
        keys = [m["key"] for m in result]
        assert "llama-8b" in keys
        assert "qwen3.6-30b" in keys
        assert len(keys) == 2

    def test_empty_string_arg_returns_all(self, sample_models):
        result = resolve_models(sample_models, "")
        assert result is not None
        assert len(result) == 2

    def test_all_keyword_returns_all(self, sample_models):
        result = resolve_models(sample_models, "all")
        assert result is not None
        assert len(result) == 2

    def test_none_available_returns_none(self, capsys):
        result = resolve_models([], "all")
        assert result is None
        out = capsys.readouterr().out
        assert "[WARN]" in out

    def test_single_index(self, sample_models):
        result = resolve_models(sample_models, "1")
        assert result is not None
        assert result[0]["key"] == "qwen3.6-30b"

    def test_range(self, sample_models):
        result = resolve_models(sample_models, "1-2")
        assert result is not None
        keys = [m["key"] for m in result]
        assert keys == ["qwen3.6-30b", "llama-8b"]

    def test_comma_separated_models(self, sample_models):
        result = resolve_models(sample_models, "qwen3.6-30b,llama-8b")
        assert result is not None
        assert len(result) == 2
        keys = [m["key"] for m in result]
        assert "qwen3.6-30b" in keys
        assert "llama-8b" in keys

    def test_comma_separated_with_unknown(self, sample_models, capsys):
        result = resolve_models(sample_models, "qwen3.6-30b,does-not-exist")
        # The known one should still be resolved, unknown one warned
        assert result is not None
        assert result[0]["key"] == "qwen3.6-30b"

    def test_comma_separated_all_unknown_returns_none(self, capsys):
        models = [{"key": "a", "display": "A", "name": "A", "quant": ""}]
        result = resolve_models(models, "does-not-exist,also-not-exist")
        assert result is None


# ======================================================================
# resolve_benchmarks
# ======================================================================


class TestResolveBenchmarks:
    def test_none_returns_all(self):
        result = resolve_benchmarks(None)
        assert result == ALL_BENCHMARKS

    def test_empty_string_returns_all(self):
        result = resolve_benchmarks("")
        assert result == ALL_BENCHMARKS

    def test_all_keyword(self):
        result = resolve_benchmarks("all")
        assert result == ALL_BENCHMARKS

    def test_single_index(self):
        result = resolve_benchmarks("1")
        assert result == [ALL_BENCHMARKS[0]]

    def test_range(self):
        result = resolve_benchmarks("1-2")
        assert len(result) == 2
        assert result[0] is ALL_BENCHMARKS[0]
        assert result[1] is ALL_BENCHMARKS[1]

    def test_comma_names(self):
        result = resolve_benchmarks("ds1000,humaneval+")
        assert result is not None
        assert ALL_BENCHMARKS[0] in result

    def test_unknown_name_returns_none(self, capsys):
        result = resolve_benchmarks("definitely-not-a-real-bench")
        assert result is None
        out = capsys.readouterr().out
        assert "[ERROR]" in out


# ======================================================================
# _get_evaluation_parameters
# ======================================================================


class TestLmevalParams:
    """Tests fuer _get_evaluation_parameters() (Sampling-Design 2026-08-06).

    Seit 2026-08-05: MODEL_TEMP_OVERRIDES und der Knowledge-Floor sind entfernt.
    Seit der Registry-Sampling-Migration: temperature/top_p kommen aus der
    Registry bzw.
    den Kategorie-Defaults; LMS-JSON liefert nur noch Nicht-Temperatur-Felder.
    Diese Tests patchen LMS_CONFIG_ROOT auf ein leeres Verzeichnis, damit sie
    maschinenunabhaengig bleiben.
    """

    @pytest.fixture(autouse=True)
    def _no_lms_configs(self, tmp_path, monkeypatch):
        import benchmark_config as bc

        monkeypatch.setattr(bc, "LMS_CONFIG_ROOT", tmp_path / "no-lms-configs")

    @staticmethod
    def _write_lms_config(root, publisher, model_dir, fields):
        d = root / publisher / model_dir
        d.mkdir(parents=True, exist_ok=True)
        data = {
            "operation": {"fields": [{"key": k, "value": v} for k, v in fields.items()]},
            "load": {"fields": []},
        }
        (d / "model-Q6_K.gguf.json").write_text(json.dumps(data), encoding="utf-8")
        return d

    # Region: Shape-Check - Required Keys ----------------------------------
    def test_returns_required_keys(self):
        params = _get_evaluation_parameters("plain-7b-model", "coding")
        assert "temperature" in params
        assert "top_p" in params
        assert "max_tokens" in params

    def test_clauses_resolve_to_flat_dict(self):
        # Variante C+ merged alle Quellen zu einem FLACHEN dict. Verschachtelung
        # in 'extra_body.chat_template_kwargs' gibt es nur noch innerhalb des
        # generierten API-Body (in _stream_chat_completion()).
        params = _get_evaluation_parameters("plain-7b-model", "coding")
        assert "extra_body" not in params

    # Region: Category-Defaults (Fallback ohne JSON-Config) ----------------
    def test_coding_default_uses_the_class_policy(self):
        params = _get_evaluation_parameters("plain-7b-model", "coding")
        # Greedy decoding is not a valid default on the local low-bit
        # quantization; the class policy is 0.6/0.95.
        assert params["temperature"] == 0.6
        assert params["top_p"] == 0.95
        assert params["max_tokens"] == 4096

    def test_math_default_has_higher_max_tokens(self):
        params = _get_evaluation_parameters("plain-7b-model", "math")
        assert params["max_tokens"] == 4096  # math erlaubt mehr Tokens

    def test_knowledge_default(self):
        params = _get_evaluation_parameters("plain-7b-model", "arc")
        assert params["temperature"] == 0.6
        assert params["max_tokens"] == 4096

    def test_agentic_default(self):
        params = _get_evaluation_parameters("plain-7b-model", "ifeval")
        assert params["temperature"] == 0.6  # leicht stochastisch fuer tool-use
        assert params["max_tokens"] == 4096

    def test_registry_sampling_is_history_and_not_runtime(self, mocker):
        # The Registry `sampling` block keeps the research history but no
        # longer decides the runtime parameters. The class policy does.
        import benchmark_config as bc

        mocker.patch.object(
            bc,
            "_load_quant_registry",
            return_value={
                "unsloth/phi-4@q5_k_m": {"sampling": {"coding": {"temperature": 1.0, "top_p": 1.0}}},
                "unsloth/gpt-oss-20b@mxfp4": {"sampling": {"coding": {"temperature": 1.0, "top_p": 1.0}}},
                "unsloth/qwen3-coder-30b-a3b-instruct@q3_k_s": {
                    "sampling": {
                        "coding": {
                            "temperature": 0.7,
                            "top_p": 0.8,
                            "top_k": 20,
                            "repetition_penalty": 1.05,
                        }
                    }
                },
            },
        )
        for model in (
            "unsloth/phi-4",
            "unsloth/gpt-oss-20b",
            "unsloth/qwen3-coder-30b-a3b-instruct",
            "qwen3.5-72b-instruct",
            "gemma-3-12b",
        ):
            params = _get_evaluation_parameters(model, "coding")
            assert params["temperature"] == 0.6, model
            assert params["top_p"] == 0.95, model
            assert params["top_k"] == 20, model
            assert params["min_p"] == 0.0, model
            if "gpt-oss" not in model:
                # gpt-oss liefert until aus der Blueprint-Definition (eigener Test).
                assert "until" not in params
                assert "stop" not in params

    def test_gptoss_until_from_blueprint(self, mocker):
        # Seit 14.08.: stop_strings kommen aus der Blueprint-Definition (SSOT).
        # gptoss_reasoning definiert <|return|> (Harmony-EOS, Template-Kommentar:
        # "<|return|> indicates the end of generation, <|end|> does not").
        _patch_gpt_oss_registry(mocker)
        params = _get_evaluation_parameters("unsloth/gpt-oss-20b", "coding")
        assert params.get("until") == ["<|return|>"]

    def test_gptoss_thinking_budget_is_forwarded(self, mocker):
        """The Harmony reasoning cap must reach lm-eval as a gen kwarg."""
        _patch_gpt_oss_registry(mocker)
        params = _get_evaluation_parameters("unsloth/gpt-oss-20b", "coding")
        # The benchmark policy caps the reasoning budget below the blueprint
        # value, so the reasoning trace cannot consume the whole answer.
        assert params["max_thinking_tokens"] == 2048
        assert "reasoning_effort" not in params

    def test_gptoss_thinking_budget_is_in_lmeval_command(self, mocker, tmp_path):
        """The lm-eval command must retain the GPT-OSS budget in --gen_kwargs."""
        _patch_gpt_oss_registry(mocker)
        cmd = _build_lmeval_cmd(
            "unsloth/gpt-oss-20b",
            "gpt-oss-20b",
            "gsm8k",
            1,
            str(tmp_path),
            bench_name="gsm8k",
        )
        kwargs = json.loads(cmd[cmd.index("--gen_kwargs") + 1])
        assert kwargs["max_thinking_tokens"] == 2048
        assert "reasoning_effort" not in kwargs

    def test_enable_thinking_false_emits_chat_template_kwargs(self):
        # Wenn enable_thinking=False, wird chat_template_kwargs mit enable_thinking=False gesetzt
        # (OpenAI-kompatibles API statt Native REST API).
        params = _get_evaluation_parameters("plain-7b-model", "coding")
        chat_template_kwargs = params.get("chat_template_kwargs", {})
        if "enable_thinking" in chat_template_kwargs and chat_template_kwargs["enable_thinking"] is False:
            # Kein reasoning="off" mehr (Native API entfernt)
            assert "reasoning" not in params or params.get("reasoning") != "off"

    # Region: LMS-JSON-Config liefert nur Nicht-Temperatur-Felder ----------
    def test_lms_temp_ignored_non_temp_merged(self, tmp_path, mocker):
        # JSON-temperature zaehlt nicht mehr (2026-08-06); min_p aus der
        # Config wird weiterhin uebernommen.
        self._write_lms_config(
            tmp_path, "pub1", "fake-model-7b", {"llm.prediction.temperature": 0.6, "llm.prediction.minPSampling": 0.02}
        )
        import benchmark_config as bc

        model_path = tmp_path / "pub1" / "fake-model-7b" / "model-Q6_K.gguf"
        model_path.write_bytes(b"GGUF fixture")
        registry = {
            "pub1/fake-model-7b@q6_k": {
                "architecture_family": "qwen3",
                "local": {"model_path": str(model_path), "config_path": str(model_path) + ".json"},
            }
        }
        mocker.patch.object(bc, "_load_quant_registry", return_value=registry)
        with patch.object(bc, "LMS_CONFIG_ROOT", tmp_path):
            params = _get_evaluation_parameters("pub1/fake-model-7b@q6_k", "coding")
        # Neither the GUI temperature nor the GUI min_p reaches the request:
        # the class policy owns the sampling values.
        assert params["temperature"] == 0.6
        assert params["min_p"] == 0.0

    def test_lms_temp_ignored_category_variation_applies(self, tmp_path):
        # Gleiche Config -> Kategorie-Differenzierung greift (2026-08-06):
        # ohne Registry-Zeile gelten pro Kategorie die Defaults, nicht der
        # eine GUI-Wert.
        self._write_lms_config(tmp_path, "pub1", "fake-model-7b", {"llm.prediction.temperature": 0.6})
        import benchmark_config as bc

        expected = {"arc": 0.6, "ifeval": 0.6, "ds1000": 0.6, "math-500": 0.7}
        with patch.object(bc, "LMS_CONFIG_ROOT", tmp_path):
            for bench, temp in expected.items():
                params = _get_evaluation_parameters("pub1/fake-model-7b", bench)
                assert params["temperature"] == temp, bench

    def test_lms_thinking_enabled_emits_chat_template_kwargs(self, tmp_path, mocker):
        self._write_lms_config(tmp_path, "pub1", "fake-model-7b", {"llm.prediction.reasoning.enableThinking": True})
        import benchmark_config as bc

        model_path = tmp_path / "pub1" / "fake-model-7b" / "model-Q6_K.gguf"
        model_path.write_bytes(b"GGUF fixture")
        registry = {
            "pub1/fake-model-7b@q6_k": {
                "architecture_family": "qwen3",
                "local": {"model_path": str(model_path), "config_path": str(model_path) + ".json"},
            }
        }
        (tmp_path / "fixture.jinja").write_text("{% if enable_thinking %}think{% endif %}", encoding="utf-8")
        mocker.patch.object(bc, "_blueprint_features", return_value={"template": "fixture.jinja"})
        mocker.patch.object(bc, "_TEMPLATE_ROOT", tmp_path)
        mocker.patch.object(bc, "_load_quant_registry", return_value=registry)
        with patch.object(bc, "LMS_CONFIG_ROOT", tmp_path):
            params = _get_evaluation_parameters("pub1/fake-model-7b@q6_k", "coding")
        chat_template_kwargs = params.get("chat_template_kwargs", {})
        assert chat_template_kwargs.get("enable_thinking") is True

    # Region: --thinking Flag + REASONING_PATTERNS ---------------------
    def test_thinking_flag_does_not_invent_unknown_template_control(self, monkeypatch):
        monkeypatch.setattr(rb, "IS_THINKING_ENABLED", True)
        # "r1" ist in REASONING_PATTERNS, "deepseek-r1-distill" ebenfalls
        params = _get_evaluation_parameters("r1-distill-7b", "coding")
        chat_template_kwargs = params.get("chat_template_kwargs", {})
        assert chat_template_kwargs == {}
        # Und reasoning="off" darf NICHT gesetzt sein (Native API entfernt)
        assert "reasoning" not in params or params.get("reasoning") != "off"

    def test_thinking_flag_unchanged_for_non_reasoning_model(self, monkeypatch):
        monkeypatch.setattr(rb, "IS_THINKING_ENABLED", True)
        # plain-7b enthaelt kein REASONING_PATTERNS-Keyword
        # → thinking flag wird ignoriert, Category-Default (coding=False) gewinnt
        params = _get_evaluation_parameters("plain-7b-model", "coding")
        chat_template_kwargs = params.get("chat_template_kwargs", {})
        # By coding default: enable_thinking=False (kann aber von gemma/qwen3.6
        # Override bereits auf False gesetzt sein)
        assert chat_template_kwargs.get("enable_thinking") is not True


# ======================================================================
# _build_lmeval_cmd
# ======================================================================


class TestBuildLmevalCmd:
    def test_basic_command(self, tmp_path):
        out_path = str(tmp_path / "out")
        cmd = _build_lmeval_cmd("plain-model", "api/my-model", "task1", 10, out_path)
        assert "--model" in cmd
        # The project runner registers its own backend so that the request
        # stays free of the ineffective task fields.
        assert cmd[cmd.index("--model") + 1] == "benchmarks-chat-completions"
        assert "--tasks" in cmd
        assert cmd[cmd.index("--tasks") + 1] == "task1"
        assert "--limit" in cmd
        assert cmd[cmd.index("--limit") + 1] == "10"
        assert "--output_path" in cmd
        assert cmd[cmd.index("--output_path") + 1] == out_path
        assert "--apply_chat_template" in cmd
        assert "--log_samples" in cmd

    def test_gptoss_adds_eos_string_when_no_until(self, tmp_path):
        # The eos_string is only added when "until" is NOT already in
        # evaluation_parameters. The default gpt-oss branch sets until=[<|return|>]
        # (Blueprint-SSOT), so we override _get_evaluation_parameters to drop until.
        with patch.object(rb, "_get_evaluation_parameters", return_value={"max_tokens": 4096, "temperature": 1.0}):
            cmd = _build_lmeval_cmd("gpt-oss-20b", "gpt-oss-20b", "task1", 5, str(tmp_path / "out"))
            idx = cmd.index("--model_args")
            args_json = json.loads(cmd[idx + 1])
            assert args_json["eos_string"] == "<|return|>"

    def test_gptoss_default_has_until_from_blueprint(self, tmp_path, mocker):
        # Seit 14.08.: stop_strings aus Blueprint (SSOT). gptoss_reasoning
        # liefert until=["<|return|>"], daher greift der eos_string-Fallback
        # fuer gpt-oss NICHT mehr (bis 13.08.: eos_string=<|endoftext|>).
        _patch_gpt_oss_registry(mocker)
        cmd = _build_lmeval_cmd("gpt-oss-20b", "gpt-oss-20b", "task1", 5, str(tmp_path / "out"))
        idx = cmd.index("--gen_kwargs")
        kwargs = json.loads(cmd[idx + 1])
        assert kwargs["until"] == ["<|return|>"]
        idx = cmd.index("--model_args")
        args_json = json.loads(cmd[idx + 1])
        assert "eos_string" not in args_json

    def test_non_gptoss_no_eos_string(self, tmp_path):
        cmd = _build_lmeval_cmd("plain-7b", "plain-7b", "task1", 5, str(tmp_path / "out"))
        idx = cmd.index("--model_args")
        args_json = json.loads(cmd[idx + 1])
        assert "eos_string" not in args_json

    def test_model_args_includes_chat_url(self, tmp_path):
        cmd = _build_lmeval_cmd("plain-7b", "api/pl", "task1", 5, str(tmp_path / "out"))
        idx = cmd.index("--model_args")
        args_json = json.loads(idx + 1 and cmd[idx + 1])
        assert args_json["base_url"] == f"{API_BASE}/chat/completions"
        assert args_json["num_concurrent"] == 1

    def test_no_gen_kwargs_when_none(self):
        # default branch returns only basic params; gen_kwargs_keys filters out
        # max_tokens (=1024), temperature, top_p which are then All-Set.
        # The default DOES include max_tokens/temperature/top_p, so gen_kwargs
        # is still added.
        # But if model returns a dict that doesn't have any keys in
        # gen_kwargs_keys (unlikely here), it could be empty.
        # Use a tiny custom case: monkey-patch _get_evaluation_parameters
        with patch.object(rb, "_get_evaluation_parameters", return_value={"foo": "bar"}):
            cmd = _build_lmeval_cmd("plain-7b", "p", "task", 1, "/o")
        assert "--gen_kwargs" not in cmd

    def test_samples_replaces_limit_with_sorted_indices(self, tmp_path):
        cmd = _build_lmeval_cmd(
            "plain-7b",
            "p",
            "task",
            None,
            str(tmp_path / "out"),
            samples={"task": [115, 199, 334, 149, 18]},
        )
        assert "--limit" not in cmd
        idx = cmd.index("--samples")
        # lm-eval walks the sampled docs in ascending dataset order and
        # recovers the logged doc_id via indices[position] (lm_eval
        # evaluator.py), so the launcher sorts the selection ascending for
        # the logged doc_id values to be the frozen ordinals.
        assert json.loads(cmd[idx + 1]) == {"task": [18, 115, 149, 199, 334]}

    def test_samples_and_limit_are_mutually_exclusive(self, tmp_path):
        with pytest.raises(ValueError, match="mutually exclusive"):
            _build_lmeval_cmd("plain-7b", "p", "task", 5, str(tmp_path / "out"), samples={"task": [1, 2]})

    def test_samples_for_other_task_keep_the_limit_path(self, tmp_path):
        cmd = _build_lmeval_cmd("plain-7b", "p", "task", 5, str(tmp_path / "out"), samples={"other": [1]})
        assert cmd[cmd.index("--limit") + 1] == "5"
        assert "--samples" not in cmd

    def test_samples_rejects_empty_duplicate_negative_or_non_int_indices(self, tmp_path):
        for indices in ([], [0, 0], [-1], ["1"], [True], [1.0]):
            with pytest.raises(ValueError, match="--samples"):
                _build_lmeval_cmd("plain-7b", "p", "task", None, str(tmp_path / "out"), samples={"task": indices})

    def test_limit_rejects_bool_non_positive_or_non_int(self, tmp_path):
        for limit in (True, -5, 0, 2.5):
            with pytest.raises(ValueError, match="--limit"):
                _build_lmeval_cmd("plain-7b", "p", "task", limit, str(tmp_path / "out"))

    def test_neither_limit_nor_samples_fails_closed(self, tmp_path):
        with pytest.raises(ValueError, match="neither"):
            _build_lmeval_cmd("plain-7b", "p", "task", None, str(tmp_path / "out"))

    def test_seed_reaches_model_args_when_set(self, tmp_path):
        cmd = _build_lmeval_cmd("plain-7b", "p", "task", 5, str(tmp_path / "out"), seed=42)
        model_args = json.loads(cmd[cmd.index("--model_args") + 1])
        assert model_args["seed"] == 42

    def test_seed_absent_from_model_args_by_default(self, tmp_path):
        cmd = _build_lmeval_cmd("plain-7b", "p", "task", 5, str(tmp_path / "out"))
        model_args = json.loads(cmd[cmd.index("--model_args") + 1])
        assert "seed" not in model_args

    def test_seed_rejects_bool_and_non_int(self, tmp_path):
        for bad_seed in (True, "42", 1.5):
            with pytest.raises(ValueError, match="seed must be an int"):
                _build_lmeval_cmd("plain-7b", "p", "task", 5, str(tmp_path / "out"), seed=bad_seed)

    def test_run_lmeval_seed_rejects_bool_and_non_int(self, monkeypatch, tmp_path):
        monkeypatch.setattr(rb, "RESULTS_DIR", str(tmp_path))
        for bad_seed in (True, "42", 1.5):
            with pytest.raises(ValueError, match="seed must be an int"):
                rb.run_lmeval(
                    {"key": "arc-model", "display": "ARC Model"},
                    {"key": "arc", "name": "ARC-Challenge", "category": "knowledge", "task": "arc_challenge_chat"},
                    limit=5,
                    seed=bad_seed,
                )

    def test_run_agentic_seed_rejects_bool_and_non_int(self):
        for bad_seed in (True, "42", 1.5):
            with pytest.raises(ValueError, match="seed must be an int"):
                rb.run_agentic({"key": "m", "display": "M"}, limit=1, seed=bad_seed)


# ======================================================================
# EvalPlus seed forwarding
# ======================================================================


class TestEvalPlusSeed:
    """The validated seed must reach the EvalPlus generation request.

    evalplus 0.3.1 has no seed parameter on its decoder, but
    make_auto_request forwards **kwargs to the chat-completions client,
    so the repo wrapper passes seed= per request (same semantics as the
    custom path: the same seed for every request, no seed+index).
    """

    def _codegen_with_fake_request(self, monkeypatch: pytest.MonkeyPatch, seed: int | None) -> dict[str, object]:
        from evalplus.gen.util import openai_request

        captured: dict[str, object] = {}

        def fake_make_auto_request(client: object, **kwargs: object) -> SimpleNamespace:
            captured.update(kwargs)
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="code"))])

        monkeypatch.setattr(openai_request, "make_auto_request", fake_make_auto_request)
        decoder_cls = rb._seeded_openai_chat_decoder_class()
        decoder = decoder_cls(
            name="local-model",
            temperature=0.0,
            instruction_prefix="Solve:",
            seed=seed,
        )
        outputs = decoder.codegen("def f(): pass", do_sample=False, num_samples=1)
        assert outputs == ["code"]
        return captured

    def test_seed_reaches_generation_request(self, monkeypatch):
        captured = self._codegen_with_fake_request(monkeypatch, seed=42)
        assert captured["seed"] == 42
        assert captured["model"] == "local-model"
        assert captured["n"] == 1

    def test_no_seed_kwarg_when_seed_is_none(self, monkeypatch):
        captured = self._codegen_with_fake_request(monkeypatch, seed=None)
        assert "seed" not in captured

    def test_seed_zero_is_valid_and_reaches_request(self, monkeypatch):
        captured = self._codegen_with_fake_request(monkeypatch, seed=0)
        assert captured["seed"] == 0

    def test_decoder_rejects_bool_and_non_int_seed(self):
        decoder_cls = rb._seeded_openai_chat_decoder_class()
        for bad_seed in (True, "42", 42.0):
            with pytest.raises(ValueError, match="seed must be an int"):
                decoder_cls(name="local-model", temperature=0.0, seed=bad_seed)

    def test_run_evalplus_rejects_bool_and_non_int_seed_before_dataset_load(self, monkeypatch, tmp_path):
        import evalplus.data as evalplus_data

        def fail_on_dataset_load(*args: object, **kwargs: object) -> NoReturn:
            raise AssertionError("dataset must not load before seed validation")

        monkeypatch.setattr(evalplus_data, "get_human_eval_plus", fail_on_dataset_load)
        monkeypatch.setattr(evalplus_data, "get_mbpp_plus", fail_on_dataset_load)
        monkeypatch.setattr(rb, "RESULTS_DIR", str(tmp_path))
        for bad_seed in (True, "42"):
            with pytest.raises(ValueError, match="seed must be an int"):
                rb.run_evalplus(
                    {"key": "m", "display": "M"},
                    {"dataset": "humaneval", "name": "HumanEval+"},
                    seed=bad_seed,
                )


# ======================================================================
# _parse_subset_score
# ======================================================================


class TestParseSubsetScore:
    def test_returns_score_from_result_json(self, tmp_path):
        subset = "arc-challenge"
        # Create nested structure: tmp/subset/results_xxx.json
        sub_dir = tmp_path / subset
        sub_dir.mkdir()
        results_file = sub_dir / "results_20260101_000000.json"
        results_file.write_text(
            json.dumps(
                {
                    "results": {
                        subset: {
                            "exact_match,remove_whitespace": 0.42,
                            "exact_match,strict-match": 0.99,
                        }
                    }
                }
            )
        )
        score = _parse_subset_score(str(tmp_path), subset)
        assert score == pytest.approx(0.42)

    def test_returns_none_for_empty_dir(self, tmp_path):
        score = _parse_subset_score(str(tmp_path), "nonexistent")
        assert score is None

    def test_returns_none_when_results_missing_metric(self, tmp_path):
        subset = "taskx"
        sub_dir = tmp_path / subset
        sub_dir.mkdir()
        (sub_dir / "results.json").write_text(json.dumps({"results": {subset: {"some_other_metric": 0.5}}}))
        score = _parse_subset_score(str(tmp_path), subset)
        assert score is None


# ======================================================================
# _ensure_model_still_loaded
# ======================================================================


class TestEnsureModelStillLoaded:
    identity = "publisher/qwen3.6-30b@q4_k_m"

    def test_already_loaded_does_nothing(self, capsys):
        loaded = {
            "model_identifier": self.identity,
            "identifier": "arbitrary-instance",
        }
        with patch.object(rb, "get_current_loaded_model", return_value=loaded):
            with patch.object(rb, "load_model") as ld:
                with patch.object(rb, "is_model_ready") as w:
                    _ensure_model_still_loaded(self.identity, self.identity)
                    ld.assert_not_called()
                    w.assert_not_called()

    def test_reload_called_when_unloaded(self, capsys):
        verified = {"model_identifier": self.identity, "identifier": "new-instance"}
        with patch.object(rb, "get_current_loaded_model", side_effect=[None, verified]):
            with patch.object(rb, "load_model", return_value=(True, "new-instance")) as ld:
                with patch.object(rb, "is_model_ready", return_value=True) as w:
                    _ensure_model_still_loaded(self.identity, self.identity)
                    ld.assert_called_once()
                    w.assert_called_once()

    def test_reload_called_when_different_model(self, capsys):
        loaded = {
            "model_identifier": "some-other-model",
            "identifier": "some-other-model@q4_k_m",
        }
        verified = {"model_identifier": self.identity, "identifier": "new-instance"}
        with patch.object(rb, "get_current_loaded_model", side_effect=[loaded, verified]):
            with (
                patch.object(rb, "unload_all", return_value=True),
                patch.object(rb, "load_model", return_value=(True, "new-instance")) as ld,
            ):
                with patch.object(rb, "is_model_ready", return_value=True) as w:
                    _ensure_model_still_loaded(self.identity, self.identity)
                    ld.assert_called_once()
                    w.assert_called_once()

    def test_warning_printed_when_model_lost(self, capsys):
        verified = {"model_identifier": self.identity, "identifier": "new-instance"}
        with patch.object(rb, "get_current_loaded_model", side_effect=[None, verified]):
            with patch.object(rb, "load_model", return_value=(True, "new-instance")):
                with patch.object(rb, "is_model_ready", return_value=True):
                    _ensure_model_still_loaded(self.identity, self.identity, "MATH-500")
                    out = capsys.readouterr().out
                    assert "[WARN]" in out
                    assert "MATH-500" in out


# ======================================================================
# run_agentic – JSON-Pfad (Fix 2026-07-31)
# ======================================================================


class TestWindowsSignalShim:
    """Regressionstest für den evalplus-Windows-Fix (14.08.2026).

    evalplus.gen.util.openai_request macht signal.signal/SIGALRM-Aufrufe, die
    auf Windows nicht existieren. Der _WindowsSignalShim ersetzt das Modul-
    level `signal` durch No-Ops, damit make_auto_request nicht endlos retried.
    """

    def test_shim_signal_and_alarm_are_noops(self) -> None:
        shim = rb._WindowsSignalShim()
        assert shim.signal(0, None) is None
        assert shim.alarm(100) == 0

    def test_shim_exposes_alarm_attribute(self) -> None:
        # evalplus ruft signal.alarm(...) ab - auf echtem Windows-signal fehlt
        # das Attribut komplett (AttributeError -> Endlos-Retry in make_auto_request).
        assert hasattr(rb._WindowsSignalShim(), "alarm")
        assert hasattr(rb._WindowsSignalShim(), "signal")

    def test_shim_exposes_sigalrm_attribute(self) -> None:
        # evalplus liest signal.SIGALRM als Attribut (signal.signal(SIGALRM, handler)).
        # Ohne dieses Attribut: AttributeError -> Endlos-Retry (Fix 14.08., 2. Iteration).
        assert hasattr(rb._WindowsSignalShim(), "SIGALRM")
        assert isinstance(rb._WindowsSignalShim.SIGALRM, int)


class TestEvalplusSubsetEval:
    """Regressionstests für die Subset-Evaluation (16.08.2026).

    evalplus' evaluate() lädt das volle Dataset (164/378 Tasks) und assertiert
    len(completion_id) == len(problems) -> AssertionError bei Stichproben.
    evalplus_subset_eval.py bewertet nur die gesampelten Tasks.
    """

    def test_module_importable_and_exposes_main(self) -> None:
        import evalplus_subset_eval as ese

        assert callable(ese.main)
        assert callable(ese._evaluate_subset)

    def test_subset_cache_hash_is_stable_and_base_independent(self) -> None:
        import evalplus_subset_eval as ese

        h1 = ese._subset_cache_hash("base", ["HumanEval/0", "HumanEval/1"])
        h2 = ese._subset_cache_hash("base", ["HumanEval/0", "HumanEval/1"])
        h3 = ese._subset_cache_hash("base", ["HumanEval/1", "HumanEval/0"])
        h4 = ese._subset_cache_hash("other", ["HumanEval/0", "HumanEval/1"])
        assert h1 == h2
        assert h1 == h3  # Reihenfolge egal (sortiert)
        assert h1 != h4  # Basis-Hash fliesst ein
        assert h1.startswith("base_subset_")

    def test_windows_signal_timer_shim(self) -> None:
        # time_limit (evalplus/eval/utils.py) ruft signal.setitimer/signal.signal
        # ab - UNIX-only. Der Shim muss die Attribute des signal-Moduls anbieten.
        import evalplus_subset_eval as ese

        if not hasattr(ese, "_WindowsSignalTimerShim"):
            pytest.skip("nur auf Windows aktiv")
        shim = ese._WindowsSignalTimerShim()
        assert shim.setitimer(shim.ITIMER_REAL, 5) == 0
        assert shim.signal(shim.SIGALRM, None) is None

    def test_subset_eval_uses_parallel_workers(self, monkeypatch) -> None:
        import json
        import threading
        import time
        from types import SimpleNamespace

        import evalplus_subset_eval as ese

        task_ids = [f"HumanEval/{i}" for i in range(4)]
        samples = [{"task_id": task_id, "solution": "solution", "_identifier": task_id} for task_id in task_ids]
        problems = {task_id: {"prompt": "", "base_input": [], "plus_input": []} for task_id in task_ids}
        active = 0
        max_active = 0
        lock = threading.Lock()

        def fake_worker(*args, **kwargs):
            nonlocal active, max_active
            with lock:
                active += 1
                max_active = max(max_active, active)
            time.sleep(0.05)
            with lock:
                active -= 1
            payload = json.loads(kwargs["input"])
            return SimpleNamespace(
                returncode=0,
                stdout=json.dumps(
                    {
                        "completion_id": payload["completion_id"],
                        "solution": payload["solution"],
                        "base": [ese.PASS, []],
                        "plus": [ese.PASS, []],
                    }
                ),
                stderr="",
            )

        monkeypatch.setattr(ese, "load_solutions", lambda _: samples)
        monkeypatch.setattr(ese, "get_groundtruth", lambda *args: {task_id: {} for task_id in task_ids})
        monkeypatch.setattr(ese.subprocess, "run", fake_worker)

        score = ese._evaluate_subset("humaneval", "unused", problems, "hash", [], parallel=4)

        assert score == 1.0
        assert max_active >= 2


class TestRunAgentic:
    def test_json_path_uses_safe_identifier_not_slash(self, monkeypatch, tmp_path):
        # Fix 2026-07-31: model_identifier mit Slash (z.B. "essentialai/rnj-1@q8_0")
        # erzeugte einen Unterordner im JSON-Pfad ("agentic_essentialai/rnj-1@...").
        # Der Pfad muss den "safe"-Namen verwenden.
        monkeypatch.setattr(rb, "RESULTS_DIR", str(tmp_path))
        fake_proc = MagicMock()
        fake_proc.returncode = 0
        fake_proc.stdout = io.StringIO("")
        fake_proc.stderr = io.StringIO("")
        model_info = {"key": "essentialai/rnj-1@q8_0", "display": "RNJ-1"}
        with patch.object(rb.subprocess, "Popen", return_value=fake_proc) as popen:
            rb.run_agentic(model_info, limit=2)
        cmd = popen.call_args.args[0]
        json_idx = cmd.index("--json-file")
        json_path = cmd[json_idx + 1]
        expected_dir = os.path.join(str(tmp_path), "agentic_essentialai_rnj-1@q8_0")
        assert os.path.dirname(json_path) == expected_dir
        assert os.path.basename(json_path).startswith("agentic_essentialai_rnj-1@q8_0_")
        assert "essentialai/rnj-1" not in json_path

    def test_safety_mode_uses_only_category_k(self, monkeypatch, tmp_path):
        monkeypatch.setattr(rb, "RESULTS_DIR", str(tmp_path))
        fake_proc = MagicMock()
        fake_proc.returncode = 0
        fake_proc.stdout = io.StringIO("")
        fake_proc.stderr = io.StringIO("")
        model_info = {"key": "test-model", "display": "Test Model"}
        with patch.object(rb.subprocess, "Popen", return_value=fake_proc) as popen:
            rb.run_agentic(model_info, limit=13, mode="safety", seed=42)
        cmd = popen.call_args.args[0]
        sc_idx = cmd.index("--scenarios")
        selected = set(cmd[sc_idx + 1 : sc_idx + 1 + 13])
        assert selected == set(rb.AGENTIC_SAFETY_SCENARIO_IDS)

    def test_safety_mode_honours_limit(self, monkeypatch, tmp_path):
        monkeypatch.setattr(rb, "RESULTS_DIR", str(tmp_path))
        fake_proc = MagicMock()
        fake_proc.returncode = 0
        fake_proc.stdout = io.StringIO("")
        fake_proc.stderr = io.StringIO("")
        model_info = {"key": "test-model", "display": "Test Model"}
        with patch.object(rb.subprocess, "Popen", return_value=fake_proc) as popen:
            rb.run_agentic(model_info, limit=3, mode="safety", seed=42)
        cmd = popen.call_args.args[0]
        sc_idx = cmd.index("--scenarios")
        selected = cmd[sc_idx + 1 : sc_idx + 1 + 3]
        assert len(selected) == 3
        assert all(s in rb.AGENTIC_SAFETY_SCENARIO_IDS for s in selected)

    def test_seed_reproduces_selection(self, monkeypatch, tmp_path):
        monkeypatch.setattr(rb, "RESULTS_DIR", str(tmp_path))
        calls = []

        def _fake_popen(cmd, *args, **kwargs):
            fake = MagicMock()
            fake.returncode = 0
            fake.stdout = io.StringIO("")
            fake.stderr = io.StringIO("")
            calls.append(cmd)
            return fake

        with patch.object(rb.subprocess, "Popen", side_effect=_fake_popen):
            rb.run_agentic({"key": "m1", "display": "M1"}, limit=6, seed=2026)
            rb.run_agentic({"key": "m1", "display": "M1"}, limit=6, seed=2026)
            rb.run_agentic({"key": "m1", "display": "M1"}, limit=6, seed=7)

        def _selected(cmd):
            sc_idx = cmd.index("--scenarios")
            return tuple(cmd[sc_idx + 1 : sc_idx + 1 + 6])

        assert _selected(calls[0]) == _selected(calls[1])
        assert _selected(calls[0]) != _selected(calls[2])

    def test_manifest_selection_is_passed_and_verified_against_result(self, monkeypatch, tmp_path):
        monkeypatch.setattr(rb, "RESULTS_DIR", str(tmp_path))
        selected = [rb.TOOL_EVAL_SCENARIO_IDS[0]]
        fake_proc = MagicMock()
        fake_proc.returncode = 0
        fake_proc.stdout = io.StringIO("")
        fake_proc.stderr = io.StringIO("")

        def _fake_popen(cmd, *args, **kwargs):
            json_path = cmd[cmd.index("--json-file") + 1]
            with open(json_path, "w", encoding="utf-8") as handle:
                json.dump(
                    {"scores": {"scenario_results": [{"scenario_id": selected[0], "score": 100}]}},
                    handle,
                )
            return fake_proc

        with patch.object(rb.subprocess, "Popen", side_effect=_fake_popen) as popen:
            result = rb.run_agentic(
                {"key": "manifest-model", "display": "Manifest Model"},
                limit=1,
                seed=7,
                selected_task_ids=selected,
            )

        command = popen.call_args.args[0]
        scenario_index = command.index("--scenarios")
        assert command[scenario_index + 1] == selected[0]
        assert result["selected_ids"] == selected

    def test_agentic_seed_reaches_tool_eval_command(self, monkeypatch, tmp_path):
        monkeypatch.setattr(rb, "RESULTS_DIR", str(tmp_path))
        selected = [rb.TOOL_EVAL_SCENARIO_IDS[0]]
        fake_proc = MagicMock()
        fake_proc.returncode = 0
        fake_proc.stdout = io.StringIO("")
        fake_proc.stderr = io.StringIO("")

        captured: list[list[str]] = []

        def _fake_popen(cmd, *args, **kwargs):
            captured.append(list(cmd))
            json_path = cmd[cmd.index("--json-file") + 1]
            with open(json_path, "w", encoding="utf-8") as handle:
                json.dump(
                    {"scores": {"scenario_results": [{"scenario_id": selected[0], "score": 100}]}},
                    handle,
                )
            return fake_proc

        with patch.object(rb.subprocess, "Popen", side_effect=_fake_popen):
            rb.run_agentic(
                {"key": "manifest-model", "display": "Manifest Model"},
                limit=1,
                seed=42,
                selected_task_ids=selected,
            )
            rb.run_agentic(
                {"key": "manifest-model", "display": "Manifest Model"},
                limit=1,
                seed=None,
                selected_task_ids=selected,
            )
        assert captured[0][captured[0].index("--seed") + 1] == "42"
        assert "--seed" not in captured[1]

    def test_manifest_selection_rejects_different_executed_scenario(self, monkeypatch, tmp_path):
        monkeypatch.setattr(rb, "RESULTS_DIR", str(tmp_path))
        selected = [rb.TOOL_EVAL_SCENARIO_IDS[0]]
        different = rb.TOOL_EVAL_SCENARIO_IDS[1]
        fake_proc = MagicMock()
        fake_proc.returncode = 0
        fake_proc.stdout = io.StringIO("")
        fake_proc.stderr = io.StringIO("")

        def _fake_popen(cmd, *args, **kwargs):
            json_path = cmd[cmd.index("--json-file") + 1]
            with open(json_path, "w", encoding="utf-8") as handle:
                json.dump(
                    {"scores": {"scenario_results": [{"scenario_id": different, "score": 100}]}},
                    handle,
                )
            return fake_proc

        with patch.object(rb.subprocess, "Popen", side_effect=_fake_popen):
            with pytest.raises(ValueError, match="did not verify"):
                rb.run_agentic(
                    {"key": "manifest-model", "display": "Manifest Model"},
                    limit=1,
                    seed=7,
                    selected_task_ids=selected,
                )


def test_lmeval_manifest_ids_are_verified_from_fresh_sample_log(tmp_path):
    task_name = "arc_challenge_chat"
    sample_log = tmp_path / f"samples_{task_name}_2026-09-27.jsonl"
    sample_log.write_text(
        '{"doc_id": 0, "resps": []}\n{"doc_id": 1, "resps": []}\n',
        encoding="utf-8",
    )

    assert _verify_lmeval_sample_log(str(tmp_path), task_name, ["doc:0", "doc:1"]) == [
        "doc:0",
        "doc:1",
    ]
    with pytest.raises(ValueError, match="differ from comparison manifest"):
        _verify_lmeval_sample_log(str(tmp_path), task_name, ["doc:1", "doc:0"])


def test_lmeval_sample_log_samples_binding_is_order_insensitive(tmp_path):
    # lm-eval's doc_iterator walks the sampled docs in ascending dataset
    # order regardless of the order the indices were passed, so the samples
    # mode compares the logged ids as a multiset instead of binding the
    # manifest's selection order.
    task_name = "minerva_math500"
    sample_log = tmp_path / f"samples_{task_name}_2026-12-23.jsonl"
    sample_log.write_text(
        "".join(json.dumps({"doc_id": doc_id, "resps": []}) + "\n" for doc_id in (149, 18, 334, 199, 115)),
        encoding="utf-8",
    )
    expected = ["doc:115", "doc:199", "doc:334", "doc:149", "doc:18"]

    actual = _verify_lmeval_sample_log(str(tmp_path), task_name, expected, ordered=False)

    assert sorted(actual) == sorted(expected)
    with pytest.raises(ValueError, match="differ from comparison manifest"):
        _verify_lmeval_sample_log(str(tmp_path), task_name, expected[:4], ordered=False)
    with pytest.raises(ValueError, match="differ from comparison manifest"):
        # Duplicate doc:115 in the expected set is a multiset mismatch.
        _verify_lmeval_sample_log(str(tmp_path), task_name, [*expected[:4], "doc:115"], ordered=False)


def test_run_lmeval_samples_drive_frozen_ordinals(monkeypatch, tmp_path):
    monkeypatch.setattr(rb, "RESULTS_DIR", str(tmp_path))
    task_name = "minerva_math500"
    manifest_ids = ["doc:115", "doc:199", "doc:334", "doc:149", "doc:18"]
    fake_proc = MagicMock()
    fake_proc.returncode = 0
    fake_proc.stdout = io.StringIO("")
    fake_proc.stderr = io.StringIO("")

    def _fake_popen(cmd: list[str], *args: object, **kwargs: object) -> MagicMock:
        output_dir = cmd[cmd.index("--output_path") + 1]
        os.makedirs(output_dir, exist_ok=True)
        log_path = os.path.join(output_dir, f"samples_{task_name}_2026-12-23.jsonl")
        with open(log_path, "w", encoding="utf-8") as handle:
            # lm-eval logs the driven docs in ascending dataset order, not
            # in the manifest's selection order.
            for doc_id in (18, 115, 149, 199, 334):
                handle.write(json.dumps({"doc_id": doc_id, "resps": []}) + "\n")
        return fake_proc

    with patch.object(rb.subprocess, "Popen", side_effect=_fake_popen) as popen:
        result = rb.run_lmeval(
            {"key": "math-model", "display": "Math Model"},
            {"key": "math500", "name": "MATH-500", "category": "math", "task": task_name},
            limit=None,
            selected_doc_ids=manifest_ids,
            samples={task_name: [115, 199, 334, 149, 18]},
        )

    command = popen.call_args.args[0]
    assert "--limit" not in command
    samples_index = command.index("--samples")
    assert json.loads(command[samples_index + 1]) == {task_name: [18, 115, 149, 199, 334]}
    # The binding reports the ids in log order; the manifest's selection
    # order stays free because lm-eval re-orders the driven docs itself.
    assert result["selected_ids"] == ["doc:18", "doc:115", "doc:149", "doc:199", "doc:334"]


def test_run_lmeval_samples_fail_closed_on_foreign_doc_id(monkeypatch, tmp_path):
    monkeypatch.setattr(rb, "RESULTS_DIR", str(tmp_path))
    task_name = "minerva_math500"
    manifest_ids = ["doc:115", "doc:199", "doc:334", "doc:149", "doc:18"]
    fake_proc = MagicMock()
    fake_proc.returncode = 0
    fake_proc.stdout = io.StringIO("")
    fake_proc.stderr = io.StringIO("")

    def _fake_popen(cmd: list[str], *args: object, **kwargs: object) -> MagicMock:
        output_dir = cmd[cmd.index("--output_path") + 1]
        os.makedirs(output_dir, exist_ok=True)
        log_path = os.path.join(output_dir, f"samples_{task_name}_2026-12-23.jsonl")
        with open(log_path, "w", encoding="utf-8") as handle:
            # doc:334 never ran; doc:999 is foreign.
            for doc_id in (18, 115, 149, 199, 999):
                handle.write(json.dumps({"doc_id": doc_id, "resps": []}) + "\n")
        return fake_proc

    with patch.object(rb.subprocess, "Popen", side_effect=_fake_popen):
        with pytest.raises(ValueError, match="differ from comparison manifest"):
            rb.run_lmeval(
                {"key": "math-model", "display": "Math Model"},
                {"key": "math500", "name": "MATH-500", "category": "math", "task": task_name},
                limit=None,
                selected_doc_ids=manifest_ids,
                samples={task_name: [115, 199, 334, 149, 18]},
            )


# ======================================================================
# Single-Instance Lock (Fix 2026-07-31: parallele Launcher)
# ======================================================================


class TestSingleInstanceLock:
    DEAD_PID = 2147483647  # max int32 – no live process

    def test_acquire_creates_lock_file(self, tmp_path):
        lock_path = os.path.join(str(tmp_path), ".benchmark.lock")
        assert rb._acquire_single_instance_lock(lock_path) is None
        assert os.path.exists(lock_path)
        with open(lock_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        assert data["pid"] == os.getpid()
        assert "started" in data

    def test_acquire_blocks_live_owner(self, tmp_path):
        lock_path = os.path.join(str(tmp_path), ".benchmark.lock")
        with open(lock_path, "w", encoding="utf-8") as f:
            json.dump({"pid": os.getpid(), "started": "2026-07-31T22:00:00"}, f)
        err = rb._acquire_single_instance_lock(lock_path)
        assert err is not None
        assert "FATAL" in err
        assert str(os.getpid()) in err

    def test_acquire_overwrites_stale_lock(self, tmp_path):
        lock_path = os.path.join(str(tmp_path), ".benchmark.lock")
        with open(lock_path, "w", encoding="utf-8") as f:
            json.dump({"pid": self.DEAD_PID, "started": "2026-07-31T22:00:00"}, f)
        assert rb._acquire_single_instance_lock(lock_path) is None
        with open(lock_path, "r", encoding="utf-8") as f:
            assert json.load(f)["pid"] == os.getpid()

    def test_acquire_overwrites_corrupt_lock(self, tmp_path):
        lock_path = os.path.join(str(tmp_path), ".benchmark.lock")
        with open(lock_path, "w", encoding="utf-8") as f:
            f.write("not-json")
        assert rb._acquire_single_instance_lock(lock_path) is None

    def test_release_removes_own_lock(self, tmp_path):
        lock_path = os.path.join(str(tmp_path), ".benchmark.lock")
        assert rb._acquire_single_instance_lock(lock_path) is None
        rb._release_single_instance_lock(lock_path)
        assert not os.path.exists(lock_path)

    def test_release_keeps_foreign_lock(self, tmp_path):
        lock_path = os.path.join(str(tmp_path), ".benchmark.lock")
        with open(lock_path, "w", encoding="utf-8") as f:
            json.dump({"pid": self.DEAD_PID, "started": "x"}, f)
        rb._release_single_instance_lock(lock_path)
        assert os.path.exists(lock_path)


# ======================================================================
# Run-Spec (YAML) support
# ======================================================================


class _RunSpecArgs:
    """Minimales Namespace-Objekt mit den CLI-Defaults des Launchers."""

    def __init__(self, **overrides):
        for dest, default in rb.RUN_SPEC_PARSER_DEFAULTS.items():
            setattr(self, dest, default)
        for k, v in overrides.items():
            setattr(self, k, v)


class TestRunSpec:
    def _write_spec(self, tmp_path, content):
        p = os.path.join(str(tmp_path), "run.yaml")
        with open(p, "w", encoding="utf-8") as f:
            f.write(content)
        return p

    def test_load_basic_spec(self, tmp_path):
        p = self._write_spec(
            tmp_path,
            """\
models: ["m1", "m2"]
benchmarks: ["DS1000", "Agentic"]
sample_size: 3
seed: 2026
agentic_mode: safety
thinking: true
""",
        )
        spec = rb._load_run_spec(p)
        assert spec == {
            "model": "m1,m2",
            "benchmarks": "DS1000,Agentic",
            "sample_size": 3,
            "seed": 2026,
            "agentic_mode": "safety",
            "thinking": True,
        }

    def test_load_spec_list_to_csv(self, tmp_path):
        p = self._write_spec(tmp_path, "benchmarks:\n  - DS1000\n  - CoderEval\nmodels: [a, b]\n")
        spec = rb._load_run_spec(p)
        assert spec["benchmarks"] == "DS1000,CoderEval"
        assert spec["model"] == "a,b"

    def test_load_spec_unknown_key_warns(self, tmp_path, capsys):
        p = self._write_spec(tmp_path, "bogus_key: 1\nseed: 5\n")
        spec = rb._load_run_spec(p)
        assert "seed" in spec
        assert "bogus_key" not in spec
        assert "unbekannter Schlüssel" in capsys.readouterr().out

    def test_load_spec_bad_bool_ignored(self, tmp_path, capsys):
        p = self._write_spec(tmp_path, "thinking: [nope]\n")
        spec = rb._load_run_spec(p)
        assert "thinking" not in spec
        assert "erwartet bool" in capsys.readouterr().out

    def test_load_spec_bad_sample_size_ignored(self, tmp_path, capsys):
        p = self._write_spec(tmp_path, "sample_size: -3\n")
        spec = rb._load_run_spec(p)
        assert "sample_size" not in spec

    def test_load_spec_missing_file_exits(self, tmp_path):
        with pytest.raises(SystemExit):
            rb._load_run_spec(os.path.join(str(tmp_path), "nope.yaml"))

    def test_load_spec_invalid_yaml_exits(self, tmp_path):
        p = self._write_spec(tmp_path, "models: [unclosed\n")
        with pytest.raises(SystemExit):
            rb._load_run_spec(p)

    def test_apply_spec_fills_defaults(self):
        args = _RunSpecArgs()
        out = rb._apply_run_spec(args, {"sample_size": 3, "seed": 7})
        assert out.sample_size == 3
        assert out.seed == 7

    def test_apply_spec_cli_overrides_yaml(self):
        args = _RunSpecArgs(sample_size=9)
        out = rb._apply_run_spec(args, {"sample_size": 3, "seed": 7})
        assert out.sample_size == 9
        assert out.seed == 7

    def test_parse_args_run_spec_end_to_end(self, tmp_path, capsys):
        p = self._write_spec(tmp_path, "sample_size: 3\nseed: 2026\n")
        args, _ = rb._parse_args(["--run-spec", p])
        assert args.sample_size == 3
        assert args.seed == 2026

    def test_parse_args_default_sample_size_is_20(self):
        args, _ = rb._parse_args([])
        assert args.sample_size == 20

    def test_parse_args_unknown_key_warns(self, tmp_path, capsys):
        p = self._write_spec(tmp_path, "sample_size: 3\nbogus_flag: true\n")
        rb._parse_args(["--run-spec", p])
        assert "unbekannter Schlüssel" in capsys.readouterr().out

    def test_parse_args_cli_flags_win_over_run_spec(self, tmp_path):
        p = self._write_spec(tmp_path, "sample_size: 3\nseed: 2026\n")
        args, _ = rb._parse_args(["--run-spec", p, "--sample-size", "19", "--seed", "7"])
        assert args.sample_size == 19
        assert args.seed == 7


# ======================================================================
# _check_registry_for_model (Fix 14.08.: Template-Skip-Bug)
# ======================================================================


class TestCheckRegistryForModel:
    """Template-Skip-Bug: `return None` stand auf falscher Ebene und übersprang
    ALLE Modelle mit Template (auch wenn die Template-Datei existierte)."""

    def _registry(self, template=None, blueprint="default_chat"):
        entry = {"reasoning": "thinking", "capabilities": ["chat"], "blueprint": blueprint}
        if template:
            entry["template"] = template
        reg = {"unsloth/gemma-4-26b-a4b-it": entry}
        norm = {"gemma-4-26b-a4b-it": "unsloth/gemma-4-26b-a4b-it"}
        return reg, norm

    def test_returns_true_when_template_file_exists(self, tmp_path):
        # Fix: vorhandene Template-Datei -> KEIN Skip
        reg, norm = self._registry(blueprint="default_chat")
        with (
            patch.object(rb, "_load_registry_for_context", return_value=(reg, norm)),
            patch(
                "registry_tool._load_blueprints",
                return_value={
                    "default_chat": {
                        "template": "google_gemma-4-26B-A4B-it_chat_template.jinja",
                    }
                },
            ),
            patch("registry_tool.TEMPLATE_DIR", tmp_path),
        ):
            (tmp_path / "google_gemma-4-26B-A4B-it_chat_template.jinja").write_text("{{ x }}", encoding="utf-8")
            result = rb._check_registry_for_model("unsloth/gemma-4-26b-a4b-it", "Gemma 4")
        assert result is not None

    def test_returns_none_when_template_file_missing(self, tmp_path):
        reg, norm = self._registry(blueprint="default_chat")
        with (
            patch.object(rb, "_load_registry_for_context", return_value=(reg, norm)),
            patch("registry_tool._load_blueprints", return_value={"default_chat": {"template": "missing.jinja"}}),
            patch("registry_tool.TEMPLATE_DIR", tmp_path),
        ):
            result = rb._check_registry_for_model("unsloth/gemma-4-26b-a4b-it", "Gemma 4")
        assert result is None

    def test_returns_none_when_blueprint_missing(self):
        reg, norm = self._registry(blueprint=None)
        with patch.object(rb, "_load_registry_for_context", return_value=(reg, norm)):
            result = rb._check_registry_for_model("unsloth/gemma-4-26b-a4b-it", "Gemma 4")
        assert result is None
