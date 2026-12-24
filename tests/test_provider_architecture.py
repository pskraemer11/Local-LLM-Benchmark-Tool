"""Contract tests for the phase-one provider boundary."""

from __future__ import annotations

import json
import os
import sys
from types import SimpleNamespace
from typing import TYPE_CHECKING

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import model_manager
from providers.llama_cpp_provider import LlamaCppProvider
from providers.lmstudio_provider import LMStudioProvider
from providers.openai_compat_provider import OpenAICompatProvider
from providers.tabbyapi_provider import TabbyAPIProvider
from providers.unsloth_server_provider import UnslothServerProvider

if TYPE_CHECKING:
    from pathlib import Path


def test_provider_factory_selects_explicit_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_API_BASE", "http://127.0.0.1:5000/v1")
    monkeypatch.setenv("LLM_PROVIDER", "tabbyapi")
    assert isinstance(model_manager.get_provider(), TabbyAPIProvider)


def test_provider_factory_selects_direct_llama_cpp_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "llama_cpp")
    monkeypatch.setenv("LLAMA_CPP_API_BASE", "http://127.0.0.1:18080/v1")
    monkeypatch.setenv("LLAMA_CPP_SERVER_EXE", "C:/Program Files/llama.cpp/llama-server.exe")
    monkeypatch.setattr(model_manager, "API_BASE", model_manager._configured_api_base())

    provider = model_manager.get_provider()

    assert isinstance(provider, LlamaCppProvider)
    assert provider.base_url == "http://127.0.0.1:18080/v1"
    assert provider.capabilities.can_load_models is True
    assert provider.capabilities.can_unload_models is True
    assert provider.capabilities.max_parallel == 3


def test_direct_llama_cpp_uses_local_auth_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LMS_OpenAI_AUTH_TOKEN", "local-test-token")
    provider = LlamaCppProvider("http://127.0.0.1:18080/v1")
    assert provider.headers["Authorization"] == "Bearer local-test-token"


def test_provider_context_owns_client_endpoint_and_capabilities(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "llama_cpp")
    monkeypatch.setenv("LLAMA_CPP_API_BASE", "http://127.0.0.1:18083/v1")
    monkeypatch.setenv("LLAMA_CPP_SERVER_EXE", "C:/Program Files/llama.cpp/llama-server.exe")
    monkeypatch.setattr(model_manager, "API_BASE", model_manager._configured_api_base())

    context = model_manager.get_provider_context()

    assert context.name == "llama_cpp"
    assert context.base_url == "http://127.0.0.1:18083/v1"
    assert context.client is model_manager.get_provider()
    assert context.capabilities.max_parallel == 3


def test_provider_specific_api_base_aliases(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "tabbyapi")
    monkeypatch.setenv("TABBYAPI_API_BASE", "http://127.0.0.1:5500/v1")
    assert model_manager._configured_api_base() == "http://127.0.0.1:5500/v1"

    monkeypatch.setenv("LLM_PROVIDER", "lmstudio")
    monkeypatch.setenv("LMSTUDIO_API_BASE", "http://127.0.0.1:1555/v1")
    assert model_manager._configured_api_base() == "http://127.0.0.1:1555/v1"


def test_provider_factory_accepts_openai_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    assert isinstance(model_manager.get_provider(), OpenAICompatProvider)


def test_provider_factory_selects_process_owned_unsloth_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "unsloth_server")
    monkeypatch.setenv("UNSLOTH_LOCAL_API_BASE", "http://127.0.0.1:8890/v1")
    monkeypatch.setattr(model_manager, "API_BASE", model_manager._configured_api_base())
    provider = model_manager.get_provider()
    assert isinstance(provider, UnslothServerProvider)
    assert provider.base_url == "http://127.0.0.1:8890/v1"
    assert provider.capabilities.can_load_models is True
    assert provider.capabilities.can_unload_models is True


def test_unsloth_alias_uses_provider_specific_base_and_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "unsloth")
    monkeypatch.setenv("UNSLOTH_API_BASE", "http://127.0.0.1:8888/v1")
    monkeypatch.setenv("UNSLOTH_API_KEY", "unsloth-key")
    monkeypatch.setattr(model_manager, "API_BASE", model_manager._configured_api_base())
    assert model_manager.get_provider_name() == "openai_compat"
    provider = model_manager.get_provider()
    assert provider.base_url == "http://127.0.0.1:8888/v1"
    assert provider.headers["Authorization"] == "Bearer unsloth-key"
    assert provider.capabilities.can_load_models is True
    assert provider.capabilities.can_unload_models is True


def test_explicit_llm_api_base_wins_over_stale_unsloth_base(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "unsloth")
    monkeypatch.setenv("LLM_API_BASE", "http://127.0.0.1:8890/v1")
    monkeypatch.setenv("UNSLOTH_API_BASE", "http://127.0.0.1:8888/v1")
    assert model_manager._configured_api_base() == "http://127.0.0.1:8890/v1"


def test_provider_factory_rejects_unknown_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "does-not-exist")
    with pytest.raises(ValueError, match="Unknown LLM_PROVIDER"):
        model_manager.get_provider_name()


def test_lmstudio_is_default_legacy_compatibility_path(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    assert model_manager.get_provider_name() == "lmstudio"
    assert model_manager._uses_legacy_lmstudio_path() is True
    assert isinstance(model_manager.get_provider(), LMStudioProvider)


def test_lmstudio_uses_explicit_local_auth_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LMS_OpenAI_AUTH_TOKEN", "local-test-token")
    provider = LMStudioProvider("http://127.0.0.1:1234/v1")
    assert provider.headers["Authorization"] == "Bearer local-test-token"


def test_lmstudio_resolves_placeholder_quant_from_full_gguf_filename() -> None:
    provider = LMStudioProvider(
        "http://127.0.0.1:1234/v1",
        subprocess_run=lambda *_args, **_kwargs: SimpleNamespace(
            returncode=0,
            stdout='[{"modelKey":"ternary-bonsai-27b@?",'
            '"selectedVariant":"ternary-bonsai-27b@?",'
            '"quantization":{"name":"?"},'
            '"path":"D:/models/prism-ml/Ternary-Bonsai-27B-Q2_g64.gguf"}]',
        ),
    )

    [model] = provider.list_models()

    assert model["key"] == "ternary-bonsai-27b@Q2_G64"
    assert model["quant"] == "Q2_G64"
    # Keep LM Studio's load identifier separate from our corrected registry key.
    assert model["model_identifier"] == "ternary-bonsai-27b@?"


def test_lmstudio_current_model_falls_back_to_native_loaded_instances() -> None:
    native_models = {
        "models": [
            {
                "key": "ternary-bonsai-27b@?",
                "publisher": "prism-ml",
                "quantization": {"name": "Q2_G64"},
                "display_name": "Ternary Bonsai 27B Q2 G64",
                "loaded_instances": [{"id": "ternary-bonsai-27b@?"}],
            }
        ]
    }
    lms_inventory = [
        {
            "modelKey": "ternary-bonsai-27b@?",
            "selectedVariant": "ternary-bonsai-27b@?",
            "publisher": "prism-ml",
            "displayName": "Ternary Bonsai 27B Q2 G64",
            "quantization": {"name": "?"},
            "path": "D:/models/prism-ml/Ternary-Bonsai-27B-Q2_g64.gguf",
        }
    ]

    def run_lms(args: list[str], **_kwargs: object) -> SimpleNamespace:
        payload = [] if args[1:3] == ["ps", "--json"] else lms_inventory
        return SimpleNamespace(returncode=0, stdout=json.dumps(payload))

    provider = LMStudioProvider(
        "http://127.0.0.1:1234/v1",
        rest_request=lambda *_args, **_kwargs: native_models,
        subprocess_run=run_lms,
        registry_loader=lambda: {"prism-ml/ternary-bonsai-27b@q2_g64": {}},
    )

    current = provider.current_model()

    assert current is not None
    assert current["identifier"] == "ternary-bonsai-27b@?"
    assert current["model_identifier"] == "prism-ml/ternary-bonsai-27b@q2_g64"


def test_lmstudio_native_empty_state_overrides_stale_cli_process_row() -> None:
    cli_called = False

    def run_lms(_args: list[str], **_kwargs: object) -> SimpleNamespace:
        nonlocal cli_called
        cli_called = True
        return SimpleNamespace(
            returncode=0,
            stdout=json.dumps([{"modelKey": "stale-model", "identifier": "stale-instance"}]),
        )

    provider = LMStudioProvider(
        "http://127.0.0.1:1234/v1",
        rest_request=lambda *_args, **_kwargs: {"models": []},
        subprocess_run=run_lms,
    )

    assert provider.current_model() is None
    assert cli_called is False


def test_lmstudio_load_rejects_explicit_api_error() -> None:
    responses = [
        {"status": "error", "error": "model not found"},
        {"models": []},
    ]
    provider = LMStudioProvider(
        "http://127.0.0.1:1234/v1",
        rest_request=lambda *args, **kwargs: responses.pop(0),
        ensure_server=lambda: pytest.fail("an explicit API error must not start a second server"),
    )
    assert provider.load_model("missing-model") == (False, None)


def test_lmstudio_load_passes_registry_expert_count_to_native_api() -> None:
    calls: list[dict[str, object]] = []

    def request(endpoint: str, **kwargs: object) -> dict[str, object]:
        calls.append({"endpoint": endpoint, **kwargs})
        if endpoint == "/api/v1/models":
            return {"models": [{
                "key": "ggml-org/gpt-oss-20b",
                "quantization": {"name": "MXFP4"},
                "loaded_instances": [{"id": "gpt-oss-instance"}],
            }]}
        return {
            "status": "loaded",
            "instance_id": "gpt-oss-instance",
            "load_time_seconds": 1.0,
            "load_config": {"num_experts": 32},
        }

    provider = LMStudioProvider(
        "http://127.0.0.1:1234/v1",
        rest_request=request,
        runtime_loader=lambda _model: {"num_experts": 32, "max_experts": 32},
    )

    assert provider.load_model("ggml-org/gpt-oss-20b@mxfp4") == (True, "gpt-oss-instance")
    assert calls[0]["endpoint"] == "/api/v1/models/load"
    assert calls[0]["data"] == {
        "model": "ggml-org/gpt-oss-20b@mxfp4",
        "echo_load_config": True,
        "num_experts": 32,
    }


def test_facade_delegates_model_listing_to_non_lms_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    class FakeProvider:
        def list_models(
            self,
            exclude_keywords: list[str] | None = None,
            registry_only: bool = False,
        ) -> list[dict[str, str]]:
            del exclude_keywords, registry_only
            return [{"key": "tabby-model", "display": "Tabby model"}]

    monkeypatch.setenv("LLM_PROVIDER", "tabbyapi")
    monkeypatch.setattr(model_manager, "get_provider", lambda: FakeProvider())
    monkeypatch.setattr(model_manager.subprocess, "run", lambda *args, **kwargs: pytest.fail("lms must not run"))
    assert model_manager.get_available_models() == [{"key": "tabby-model", "display": "Tabby model"}]


def test_facade_delegates_model_load_to_non_lms_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    class FakeProvider:
        def load_model(self, model_identifier: str, gpu_offload: float | None = None) -> tuple[bool, str]:
            assert gpu_offload == 0.8
            return True, model_identifier

    monkeypatch.setenv("LLM_PROVIDER", "openai_compat")
    monkeypatch.setattr(model_manager, "get_provider", lambda: FakeProvider())
    assert model_manager.load_model_via_lms("model-a", gpu_offload=0.8) == (True, "model-a")


def test_model_manager_separates_tabby_api_name_from_registry_key(monkeypatch: pytest.MonkeyPatch) -> None:
    models = [{"key": "google_gemma-4-26b-a4b-it", "model_identifier": "google_gemma-4-26b-a4b-it"}]
    registry = {"unsloth/gemma-4-26b-a4b-it@iq3_s": {}}
    monkeypatch.setattr(model_manager, "_MODEL_REGISTRY", None)
    monkeypatch.setattr(model_manager, "_load_registry_data", lambda: registry)

    resolved = model_manager._attach_registry_identity(models)

    assert resolved[0]["model_identifier"] == "google_gemma-4-26b-a4b-it"
    assert resolved[0]["registry_key"] == "unsloth/gemma-4-26b-a4b-it@iq3_s"


def test_openai_compat_list_models_maps_openai_response(monkeypatch: pytest.MonkeyPatch) -> None:
    provider = OpenAICompatProvider("http://127.0.0.1:1234/v1")
    monkeypatch.setattr(
        provider,
        "request_json",
        lambda *args, **kwargs: {
            "data": [
                {"id": "model-a", "loaded": True, "context_length": 8192},
                {"id": "publisher/model-b", "loaded": False, "display_name": "Model B"},
            ],
        },
    )
    models = provider.list_models()
    assert [model["model_identifier"] for model in models] == ["model-a", "publisher/model-b"]
    assert models[1]["publisher"] == "publisher"
    assert models[0]["loaded"] is True
    assert models[0]["context_length"] == 8192
    assert models[1]["display"] == "Model B"


def test_openai_compat_uses_explicit_loaded_state(monkeypatch: pytest.MonkeyPatch) -> None:
    provider = OpenAICompatProvider("http://127.0.0.1:1234/v1")
    monkeypatch.setattr(provider, "list_models", lambda **kwargs: [
        {"model_identifier": "loaded-model", "display": "Loaded", "loaded": True, "context_length": 4096},
        {"model_identifier": "available-model", "display": "Available", "loaded": False},
    ])
    assert provider.current_model() == {
        "identifier": "loaded-model",
        "model_identifier": "loaded-model",
        "display_name": "Loaded",
        "status": "loaded",
        "context_length": 4096,
    }
    assert provider.load_model("available-model") == (False, None)


def test_unsloth_lifecycle_loads_and_polls_explicit_model_state(monkeypatch: pytest.MonkeyPatch) -> None:
    provider = OpenAICompatProvider(
        "http://127.0.0.1:8888/v1",
        lifecycle=True,
        lifecycle_timeout=1,
    )
    calls: list[tuple[str, str, dict | None]] = []
    model_checks = 0

    def request_json(endpoint: str, method: str = "GET", payload: dict | None = None, **kwargs: object) -> dict:
        nonlocal model_checks
        calls.append((endpoint, method, payload))
        if endpoint == "/models":
            model_checks += 1
            return {"data": [{"id": "model-a", "loaded": model_checks > 1}]}
        return {"status": "loaded"}

    monkeypatch.setattr(provider, "request_json", request_json)
    assert provider.load_model("model-a") == (True, "model-a")
    assert calls[1] == ("/load", "POST", {"model_path": "model-a"})


def test_unsloth_lifecycle_unloads_loaded_models(monkeypatch: pytest.MonkeyPatch) -> None:
    provider = OpenAICompatProvider("http://127.0.0.1:8888/v1", lifecycle=True)
    calls: list[tuple[str, str, dict | None]] = []
    model_checks = 0

    def request_json(endpoint: str, method: str = "GET", payload: dict | None = None, **kwargs: object) -> dict:
        nonlocal model_checks
        calls.append((endpoint, method, payload))
        if endpoint == "/models":
            model_checks += 1
            return {"data": [{"id": "model-a", "loaded": model_checks == 1}]}
        return {"status": "unloaded", "model": "model-a"}

    monkeypatch.setattr(provider, "request_json", request_json)
    assert provider.unload_all(timeout=1) is True
    assert calls[1] == ("/unload", "POST", {"model_path": "model-a"})


def test_openai_compat_preserves_provider_auth_header_precedence(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("UNSLOTH_API_KEY", raising=False)
    monkeypatch.setenv("LLM_API_KEY", "generic-key")
    monkeypatch.setenv("OPENAI_API_KEY", "provider-key")
    provider = OpenAICompatProvider("http://127.0.0.1:1234/v1")
    assert provider.headers["Authorization"] == "Bearer provider-key"


def test_openai_compat_does_not_infer_current_model_from_models_endpoint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = OpenAICompatProvider("http://127.0.0.1:1234/v1")
    monkeypatch.setattr(provider, "list_models", lambda **kwargs: [{"model_identifier": "model-a"}])
    assert provider.current_model() is None


def test_openai_compat_load_is_only_an_availability_check(monkeypatch: pytest.MonkeyPatch) -> None:
    provider = OpenAICompatProvider("http://127.0.0.1:1234/v1")
    calls: list[str] = []
    monkeypatch.setattr(provider, "list_models", lambda **kwargs: calls.append("/models") or [
        {"model_identifier": "publisher/model-a"},
    ])
    assert provider.load_model("publisher/model-a") == (True, "publisher/model-a")
    assert calls == ["/models"]


def test_openai_compat_does_not_claim_unload_support() -> None:
    provider = OpenAICompatProvider("http://127.0.0.1:1234/v1")
    assert provider.capabilities.can_unload_models is False
    assert provider.unload_all() is False


def test_runner_rejects_unload_between_for_inference_only_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    import run_benchmarks

    monkeypatch.setattr(
        run_benchmarks,
        "get_provider_capabilities",
        lambda: SimpleNamespace(can_unload_models=False),
    )
    args = SimpleNamespace(unload_between=True)
    assert run_benchmarks._run_benchmarks_for_model(
        {"key": "model-a", "model_identifier": "model-a", "display": "Model A"},
        [],
        args,
        False,
        [],
    ) == []


def test_runner_uses_readiness_check_when_current_model_is_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import run_benchmarks

    monkeypatch.setattr(
        run_benchmarks,
        "get_provider_capabilities",
        lambda: SimpleNamespace(can_report_current_model=False),
    )
    monkeypatch.setattr(run_benchmarks, "is_model_ready", lambda timeout: True)
    monkeypatch.setattr(
        run_benchmarks,
        "load_model",
        lambda *args, **kwargs: pytest.fail("inference-only provider must not reload blindly"),
    )
    run_benchmarks._ensure_model_still_loaded("model-a", "model-a", "HellaSwag")


def test_non_lmstudio_prompt_check_is_short_circuited(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "tabbyapi")
    monkeypatch.setattr(model_manager, "get_provider", lambda: pytest.fail("must not inspect LM Studio JSON"))

    assert model_manager.has_assembled_system_prompt("model-a") is None


def test_lmstudio_provider_reports_prompt_artifact_state(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from providers.lmstudio_provider import LMStudioProvider

    json_path = tmp_path / "gpt-oss-20b.json"
    json_path.write_text(
        """
        {
          "operation": {
            "fields": [
              {"key": "llm.prediction.systemPrompt", "value": "assembled"}
            ]
          }
        }
        """.strip(),
        encoding="utf-8",
    )
    config_entries = [{"dir_name": "gpt-oss-20b", "json_path": json_path}]
    monkeypatch.setattr(
        "assemble_blueprint.read_lms_configs",
        lambda *args, **kwargs: config_entries,
    )
    monkeypatch.setattr(
        "assemble_blueprint.normalize_model_name",
        lambda value: str(value).lower().split("/", 1)[-1].split("@", 1)[0],
    )

    provider = LMStudioProvider("http://127.0.0.1:1234/v1")
    assert provider.has_assembled_system_prompt("openai/gpt-oss-20b@mxfp4") is True

    json_path.write_text(
        """
        {
          "operation": {
            "fields": [
              {"key": "llm.prediction.systemPrompt", "value": "   "}
            ]
          }
        }
        """.strip(),
        encoding="utf-8",
    )
    assert provider.has_assembled_system_prompt("openai/gpt-oss-20b@mxfp4") is False


def test_inference_contract_exposes_chat_and_text_completions(monkeypatch: pytest.MonkeyPatch) -> None:
    provider = OpenAICompatProvider("http://127.0.0.1:1234/v1")
    calls: list[tuple[str, str, dict]] = []

    def request_json(endpoint: str, method: str = "GET", payload: dict | None = None, **kwargs: object) -> dict:
        calls.append((endpoint, method, payload or {}))
        return {"ok": True}

    monkeypatch.setattr(provider, "request_json", request_json)
    assert provider.chat_completions({"messages": []}) == {"ok": True}
    assert provider.completions({"prompt": "ping"}) == {"ok": True}
    assert calls == [
        ("/chat/completions", "POST", {"messages": []}),
        ("/completions", "POST", {"prompt": "ping"}),
    ]


def test_tabbyapi_load_sends_provider_specific_payload(monkeypatch: pytest.MonkeyPatch) -> None:
    provider = TabbyAPIProvider(
        "http://127.0.0.1:5000/v1",
        config_loader=lambda: {"cache_size": 8192, "max_seq_len": 16384},
    )
    calls: list[tuple[str, str, dict | None]] = []

    def request_json(endpoint: str, method: str = "GET", payload: dict | None = None, **kwargs: object) -> dict:
        calls.append((endpoint, method, payload))
        if endpoint == "/model":
            return {}
        return {}

    monkeypatch.setattr(provider, "request_json", request_json)
    monkeypatch.setenv("TABBYAPI_LOAD_TIMEOUT", "0")
    ok, model_id = provider.load_model("model-a")
    assert (ok, model_id) == (False, None)
    assert calls[0][0] == "/model"
    assert calls[1][0] == "/model/load"
    assert calls[1][1] == "POST"
    assert calls[1][2] == {"model_name": "model-a", "cache_size": 8192, "max_seq_len": 16384}


def test_tabbyapi_separates_inference_and_admin_headers() -> None:
    provider = TabbyAPIProvider(
        "http://127.0.0.1:5000/v1",
        api_key="inference-secret",
        admin_key="admin-secret",
    )
    assert provider.headers["Authorization"] == "Bearer inference-secret"
    assert provider._admin_headers["Authorization"] == "Bearer admin-secret"


def test_tabbyapi_current_model_reads_nested_parameters(monkeypatch: pytest.MonkeyPatch) -> None:
    provider = TabbyAPIProvider("http://127.0.0.1:5000/v1", model_dir="C:/tabby/models")
    monkeypatch.setattr(
        provider,
        "request_json",
        lambda *args, **kwargs: {
            "id": "model-folder",
            "parameters": {"max_seq_len": 32768, "cache_mode": "Q4"},
        },
    )
    current = provider.current_model()
    assert current is not None
    assert current["identifier"] == "model-folder"
    assert current["api_model_id"] == "model-folder"
    assert current["context_length"] == 32768
    assert current["model_path"].replace("\\", "/") == "C:/tabby/models/model-folder"


def test_tabbyapi_runtime_values_override_config_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    provider = TabbyAPIProvider(
        "http://127.0.0.1:5000/v1",
        config_loader=lambda: {"cache_size": 8192, "max_seq_len": 16384, "cache_mode": "Q4"},
        runtime_loader=lambda model: {"cache_size": 32768, "max_seq_len": 32768, "cache_mode": "4,4"},
    )
    calls: list[tuple[str, dict, dict]] = []
    model_checks = 0

    def request_json(endpoint: str, method: str = "GET", payload: dict | None = None, **kwargs: object) -> dict | None:
        nonlocal model_checks
        calls.append((endpoint, payload or {}, kwargs))
        if endpoint == "/model":
            model_checks += 1
            if model_checks == 1:
                return None
            return {"id": "model-a", "parameters": {"max_seq_len": 32768}}
        return {}

    monkeypatch.setattr(provider, "request_json", request_json)
    ok, model_id = provider.load_model("model-a")
    assert (ok, model_id) == (True, "model-a")
    assert calls[0][0] == "/model"
    assert calls[1][0] == "/model/load"
    assert calls[1][1] == {
        "model_name": "model-a",
        "cache_size": 32768,
        "max_seq_len": 32768,
        "cache_mode": "4,4",
    }
    assert calls[1][2]["read_body"] is False


def test_tabbyapi_load_refuses_unmappable_kv_pair(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    provider = TabbyAPIProvider(
        "http://[IP_ADDRESS]:5000/v1",
        runtime_loader=lambda model: {"_kv_cache_unmappable": ("q8_0", "q5_1"), "cache_size": 32768},
    )
    calls: list[str] = []

    def request_json(endpoint: str, **kwargs: object) -> dict:
        calls.append(endpoint)
        return {}

    monkeypatch.setattr(provider, "request_json", request_json)
    assert provider.load_model("model-a") == (False, None)
    # Only the current-model probe ran; no load was attempted.
    assert calls == ["/model"]
    assert "refused" in capsys.readouterr().out


def test_tabbyapi_unload_is_idempotent_when_no_model_is_loaded(monkeypatch: pytest.MonkeyPatch) -> None:
    provider = TabbyAPIProvider("http://127.0.0.1:5000/v1")
    calls: list[str] = []

    def request_json(endpoint: str, **kwargs: object) -> dict | None:
        calls.append(endpoint)
        return None if endpoint == "/model" else {}

    monkeypatch.setattr(provider, "request_json", request_json)
    assert provider.unload_all() is True
    assert calls == ["/model", "/models"]


def test_tabbyapi_unload_does_not_parse_null_success_body(monkeypatch: pytest.MonkeyPatch) -> None:
    provider = TabbyAPIProvider("http://127.0.0.1:5000/v1")
    calls: list[tuple[str, dict[str, object]]] = []
    model_checks = 0

    def request_json(endpoint: str, **kwargs: object) -> dict[str, object] | None:
        nonlocal model_checks
        calls.append((endpoint, kwargs))
        if endpoint == "/model":
            model_checks += 1
            return {"id": "model-a"} if model_checks == 1 else None
        return {}

    monkeypatch.setattr(provider, "request_json", request_json)
    assert provider.unload_all(timeout=1) is True
    assert calls[1][0] == "/model/unload"
    assert calls[1][1]["read_body"] is False
