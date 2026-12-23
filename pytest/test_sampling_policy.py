"""Regression tests for the fixed benchmark sampling policy.

The policy is defined in ``src/sampling_policy.py`` and applied on two
levels: per request (LM-Eval and the custom pipeline) and as start
parameters for the native llama.cpp server, which otherwise falls back to
its own defaults (temp 0.80, top-k 40, top-p 0.95, min-p 0.05).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from benchmark_config import BENCHMARK_CATEGORY_DEFAULTS, get_model_config
from model_registry import ModelRegistry
from parameter_bindings import parameter_binding
from providers.llama_cpp_args import build_server_command
from providers.llama_cpp_provider import LlamaCppProvider
from sampling_policy import (
    BENCHMARK_SAMPLING_BY_CLASS,
    sampling_for_class,
)


def _flags(command: list[str]) -> dict[str, str]:
    """Extract the sampling flags from a llama-server command."""
    wanted = {"--temp", "--top-p", "--top-k", "--min-p"}
    result: dict[str, str] = {}
    for index, argument in enumerate(command):
        if argument in wanted:
            result[argument] = command[index + 1]
    return result


class TestSamplingPolicyValues:
    def test_class_values_match_the_documented_policy(self) -> None:
        assert sampling_for_class("coding") == {
            "temperature": 0.6,
            "top_p": 0.95,
            "top_k": 20,
            "min_p": 0.0,
        }
        assert sampling_for_class("math")["temperature"] == 0.7
        assert sampling_for_class("knowledge")["temperature"] == 0.6
        assert sampling_for_class("agentic")["temperature"] == 0.6

    def test_unknown_class_falls_back_to_coding(self) -> None:
        assert sampling_for_class("does-not-exist") == sampling_for_class("coding")

    def test_thinking_profile_uses_the_vendor_recommended_value(self) -> None:
        assert sampling_for_class("coding", thinking=True)["temperature"] == 0.6

    def test_min_p_is_disabled(self) -> None:
        # 0.0 disables min-p sampling; it is the vendor-conform value and
        # keeps the policy conservative.
        for values in BENCHMARK_SAMPLING_BY_CLASS.values():
            assert values["min_p"] == 0.0

    def test_greedy_decoding_is_not_part_of_the_policy(self) -> None:
        for values in BENCHMARK_SAMPLING_BY_CLASS.values():
            assert values["temperature"] > 0.0


class TestCategoryDefaults:
    def test_category_defaults_carry_the_full_sampling_contract(self) -> None:
        for category, values in BENCHMARK_CATEGORY_DEFAULTS.items():
            assert values["temperature"] == sampling_for_class(category)["temperature"]
            assert values["top_p"] == 0.95
            assert values["top_k"] == 20
            assert values["min_p"] == 0.0
            assert values["max_tokens"] == 4096

    def test_thinking_budget_is_reduced(self) -> None:
        cfg = get_model_config(
            "unknown/never-heard-8b",
            category="math",
            is_thinking_enabled=True,
        )
        assert cfg["max_tokens"] == 4096


class TestLlamaCppServerFlags:
    def _runtime(self, category: str | None) -> dict[str, object]:
        registry = {"vendor/model@q4_k_m": {"context_length": 8192}}
        resolved = ModelRegistry(lambda: registry)
        return resolved.provider_runtime(
            "vendor/model@q4_k_m",
            "llama_cpp",
            category=category,
        )

    def test_server_command_carries_the_sampling_flags(self) -> None:
        command = build_server_command(
            "llama-server.exe",
            "C:/models/m.gguf",
            "vendor/model@q4_k_m",
            8080,
            self._runtime("math"),
        )
        flags = _flags(command)
        assert flags["--temp"] == "0.7"
        assert flags["--top-p"] == "0.95"
        assert flags["--top-k"] == "20"
        assert flags["--min-p"] == "0"

    def test_provider_resolves_the_category_for_the_server(self) -> None:
        registry = {"vendor/model@q4_k_m": {"context_length": 8192}}
        resolved = ModelRegistry(lambda: registry)
        provider = LlamaCppProvider(
            "http://127.0.0.1:8080/v1",
            registry_loader=lambda: registry,
            runtime_loader=lambda key, category=None: resolved.provider_runtime(
                key,
                "llama_cpp",
                category=category,
            ),
            benchmark_category="math",
        )
        command = provider._command("vendor/model@q4_k_m", Path("C:/models/m.gguf"))
        assert _flags(command)["--temp"] == "0.7"

    def test_provider_without_category_uses_the_coding_fallback(self) -> None:
        registry = {"vendor/model@q4_k_m": {"context_length": 8192}}
        resolved = ModelRegistry(lambda: registry)
        provider = LlamaCppProvider(
            "http://127.0.0.1:8080/v1",
            registry_loader=lambda: registry,
            runtime_loader=lambda key, category=None: resolved.provider_runtime(
                key,
                "llama_cpp",
                category=category,
            ),
        )
        command = provider._command("vendor/model@q4_k_m", Path("C:/models/m.gguf"))
        assert _flags(command)["--temp"] == "0.6"

    def test_existing_single_argument_loader_still_works(self) -> None:
        registry = {"vendor/model@q4_k_m": {"context_length": 8192}}
        resolved = ModelRegistry(lambda: registry)
        provider = LlamaCppProvider(
            "http://127.0.0.1:8080/v1",
            registry_loader=lambda: registry,
            runtime_loader=lambda key: resolved.provider_runtime(key, "llama_cpp"),
            benchmark_category="math",
        )
        command = provider._command("vendor/model@q4_k_m", Path("C:/models/m.gguf"))
        assert "--temp" in command


class TestParameterBindings:
    def test_sampling_fields_have_llama_cpp_flags(self) -> None:
        expected = {
            "temperature": "--temp",
            "top_p": "--top-p",
            "top_k": "--top-k",
            "min_p": "--min-p",
        }
        for field, flag in expected.items():
            binding = parameter_binding(field)
            assert binding is not None
            assert binding.llama_cpp_flag == flag
