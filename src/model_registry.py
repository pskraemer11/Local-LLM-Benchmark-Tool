"""Central, read-only Registry resolution and runtime derivation.

``model_registry.py`` is the provider-neutral runtime reader. It resolves
aliases, context limits, cache policy, reasoning and locally stored sampling
blocks from ``data/model_registry.yaml``. It does not perform web research,
modify the Registry, or write LM Studio configuration files. New-model
onboarding is handled by ``registry_tool.py add/sync``; unresolved web evidence
is reviewed through the project sampling-review workflow.
"""

from __future__ import annotations

import argparse
import copy
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from ruamel.yaml import YAML

from artifact_bundle import validate_companion_binding
from chat_template_cache import template_from_registry_entry
from kv_cache_policy import normalize_kv_pair
from model_identity import UniqueMatch, resolve_registry_match
from providers.llama_cpp_args import normalize_cache_type
from runtime_policy import resolve_context_length, resolve_template
from sampling_policy import sampling_for_class
from speculative import companion_role, llama_cpp_spec_type, normalize_speculative_profile, registry_speculative_policy

RegistryLoader = Callable[[], dict[str, Any]]

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
_DEFAULT_REGISTRY_PATH = _PROJECT_ROOT / "data" / "model_registry.yaml"
_DEFAULT_TEMPLATE_ROOT = _PROJECT_ROOT / "docs" / "Jinja-Chat-Templates"
_TABBYAPI_CACHE_MODES = {
    "fp16": "FP16",
    "f16": "FP16",
    "q8_0": "8,8",
    "q8": "8,8",
    "q6": "6,6",
    "q4": "4,4",
    "q4_0": "4,4",
}
def load_registry(path: Path | None = None) -> dict[str, Any]:
    """Load ``model_registry.yaml`` as a plain mapping."""
    registry_path = path or _DEFAULT_REGISTRY_PATH
    if not registry_path.exists():
        return {}
    yaml = YAML()
    yaml.preserve_quotes = True
    try:
        with registry_path.open(encoding="utf-8") as handle:
            data = yaml.load(handle) or {}
    except (OSError, UnicodeDecodeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


@dataclass(frozen=True)
class ResolvedRegistryEntry:
    """One registry entry resolved from a requested model key."""

    requested_key: str
    registry_key: str
    entry: dict[str, Any]

    @staticmethod
    def _positive_int(value: Any) -> int | None:
        if isinstance(value, int) and not isinstance(value, bool) and value > 0:
            return value
        return None

    @property
    def quant(self) -> str | None:
        """Return the quant suffix from the registry key when present."""
        if "@" in self.registry_key:
            quant = self.registry_key.rsplit("@", 1)[1].strip()
            return quant.casefold() if quant else None
        quants = self.entry.get("quants")
        if isinstance(quants, str) and quants.strip():
            return quants.strip().casefold()
        first = quants[0] if isinstance(quants, list) and quants else None
        if isinstance(first, str) and first.strip():
            return first.strip().casefold()
        return None

    def native_context_length(self) -> int | None:
        """Return the technical max context from the registry/GGUF contract."""
        return self._positive_int(self.entry.get("max_context_length"))

    def benchmark_context_length(self) -> int | None:
        """Return the benchmark context length clipped to the technical max."""
        return cast("int | None", resolve_context_length(self.entry))

    def technical_boundary_issues(self) -> list[str]:
        """Report technical-boundary violations between registry and GGUF limit."""
        benchmark = self._positive_int(self.entry.get("context_length"))
        native = self.native_context_length()
        if benchmark is not None and native is not None and benchmark > native:
            return [
                f"context_length {benchmark} exceeds native max_context_length {native}",
            ]
        return []

    def benchmark_runtime(self) -> dict[str, Any]:
        """Provider-neutral runtime data derived from the registry entry."""
        runtime: dict[str, Any] = {}
        native_context_length = self.native_context_length()
        if native_context_length is not None:
            runtime["native_context_length"] = native_context_length
        benchmark_context_length = self.benchmark_context_length()
        if benchmark_context_length is not None:
            runtime["context_length"] = benchmark_context_length
        cache_pair = normalize_kv_pair(self.entry.get("k_cache"), self.entry.get("v_cache"))
        runtime.update({
            key: value for key, value in zip(("k_cache", "v_cache"), cache_pair, strict=True)
            if value is not None
        })
        unified_kv = self.entry.get("useUnifiedKvCache")
        if isinstance(unified_kv, bool):
            runtime["useUnifiedKvCache"] = unified_kv
        reasoning = self.entry.get("reasoning")
        if isinstance(reasoning, str) and reasoning.strip():
            runtime["reasoning"] = reasoning.strip()
        # The Registry `sampling` block is research history: values,
        # provenance and sources. It stays visible under its own key but is
        # not the runtime request default. The benchmark sampling policy
        # (src/sampling_policy.py) provides the effective values.
        sampling = self.entry.get("sampling")
        if isinstance(sampling, dict) and sampling:
            runtime["sampling_research"] = copy.deepcopy(sampling)
        quant = self.quant
        if quant:
            runtime["quant"] = quant
        parallel = self.entry.get("parallel")
        if isinstance(parallel, int) and parallel > 0:
            runtime["parallel"] = parallel
        runtime_experts = self._positive_int(self.entry.get("experts"))
        if runtime_experts is not None:
            runtime["num_experts"] = runtime_experts
        max_experts = self._positive_int(self.entry.get("max_experts"))
        if max_experts is not None:
            runtime["max_experts"] = max_experts
        issues = self.technical_boundary_issues()
        if issues:
            runtime["technical_boundary_issues"] = issues
        return runtime

    def provider_runtime(
        self,
        provider_name: str,
        template_root: Path | None = None,
        category: str | None = None,
    ) -> dict[str, Any]:
        """Return provider-specific runtime overrides derived from the registry.

        ``category`` selects the benchmark class whose sampling values apply.
        Without it the coding class is used, because the native llama.cpp
        server is started once per model and its sampling defaults are a
        server-level setting rather than a per-request one.
        """
        provider = provider_name.strip().casefold().replace("-", "_")
        runtime = self.benchmark_runtime()
        explicit = self.entry.get(provider)
        if not isinstance(explicit, dict):
            explicit = {}

        if provider == "tabbyapi":
            overrides: dict[str, Any] = {}
            context_length = runtime.get("context_length")
            if isinstance(context_length, int) and context_length > 0:
                overrides["max_seq_len"] = context_length
                overrides["cache_size"] = context_length
            cache_mode = self._tabbyapi_cache_mode(
                runtime.get("k_cache"),
                runtime.get("v_cache"),
            )
            if cache_mode:
                overrides["cache_mode"] = cache_mode
            # Registry-specific provider fields win over the derived defaults.
            overrides.update({key: value for key, value in explicit.items() if value is not None})
            if cache_mode is None and "cache_mode" not in overrides:
                kv_pair = (runtime.get("k_cache"), runtime.get("v_cache"))
                if kv_pair[0] is not None and kv_pair[1] is not None:
                    # No Tabby mode represents this pair (mixed or unsupported
                    # symmetric). Mark it so the Tabby loader refuses loudly
                    # instead of silently falling back to the server default
                    # while metadata shows the registry pair.
                    overrides["_kv_cache_unmappable"] = kv_pair
            return overrides

        if provider in {"lmstudio", "lm_studio"}:
            from speculative import lms_speculative_values

            overrides = {}
            for field in ("k_cache", "v_cache"):
                if field in runtime:
                    overrides[field] = runtime[field]
            context_length = runtime.get("context_length")
            if isinstance(context_length, int) and context_length > 0:
                overrides["context_length"] = context_length
            runtime_experts = runtime.get("num_experts")
            if isinstance(runtime_experts, int) and runtime_experts > 0:
                overrides["num_experts"] = runtime_experts
            overrides.update({key: value for key, value in explicit.items() if value is not None})
            cache_pair = normalize_kv_pair(overrides.get("k_cache"), overrides.get("v_cache"))
            if cache_pair[0] is not None:
                overrides["k_cache"], overrides["v_cache"] = cache_pair
                overrides["_kv_cache_expected"] = cache_pair
            context_length = resolve_context_length({**self.entry, "context_length": overrides.get("context_length")})
            if context_length is not None:
                overrides["context_length"] = context_length
            else:
                overrides.pop("context_length", None)
            # Native load IDs may use the Hub namespace instead of the
            # physical GGUF publisher. Keep the resolved benchmark identity
            # attached while passing the exact catalog load ID separately.
            overrides["_registry_key"] = self.registry_key
            speculative_expected = lms_speculative_values(self.entry)
            if speculative_expected is not None:
                # This is a verification contract, never an unsupported
                # native REST load argument. Saved defaults alone do not
                # prove the configuration of an already loaded instance.
                overrides["_speculative_expected"] = speculative_expected
            return overrides

        if provider in {"unsloth_server", "llama_cpp"}:
            overrides = {}
            context_length = runtime.get("context_length")
            if isinstance(context_length, int) and context_length > 0:
                overrides["context_length"] = context_length
            k_cache, v_cache = normalize_kv_pair(runtime.get("k_cache"), runtime.get("v_cache"))
            if k_cache is not None:
                overrides["cache_type_k"] = k_cache
            if v_cache is not None:
                overrides["cache_type_v"] = v_cache
            unified_kv = runtime.get("useUnifiedKvCache")
            if isinstance(unified_kv, bool):
                overrides["kv_unified"] = unified_kv
            # The GGUF chat template is the authoritative source. It is
            # extracted into the machine-local cache and passed to the
            # server, so a model revision cannot be shadowed by a stale
            # versioned copy. An explicit file policy stays authoritative
            # for models that deliberately use a patched template.
            if self.entry.get("template_policy") == "explicit_file":
                template_name = resolve_template(self.entry, None)
                if isinstance(template_name, str) and template_name.strip():
                    root = template_root or _DEFAULT_TEMPLATE_ROOT
                    overrides["chat_template_file"] = str(root / template_name.strip())
            else:
                from registry_tool import _read_gguf_chat_template

                cached = template_from_registry_entry(
                    self.entry,
                    self.registry_key,
                    read_gguf_template=_read_gguf_chat_template,
                )
                if cached is not None:
                    overrides["chat_template_file"] = str(cached)
            # llama-server exposes these controls directly.  Keep them
            # provider-specific: they are not part of the LM Studio JSON
            # contract and must never be inferred from a GUI artifact.
            if provider == "llama_cpp":
                # The native server applies its own sampling defaults
                # (temp 0.80, top-k 40, top-p 0.95, min-p 0.05) unless the
                # start command overrides them.  The benchmark policy has to
                # reach the server explicitly, otherwise the class values
                # never take effect on the direct llama.cpp path.
                # The category may arrive through the explicit argument or
                # through the runtime mapping itself, because the server is
                # started before the benchmark loop knows the class.
                runtime_category = category
                if runtime_category is None:
                    candidate = runtime.get("benchmark_category")
                    if isinstance(candidate, str) and candidate.strip():
                        runtime_category = candidate.strip()
                overrides.update(sampling_for_class(runtime_category or "coding"))
                overrides.pop("benchmark_category", None)
                # An instruct model must not inherit llama.cpp's automatic
                # reasoning-preservation parser.  Auto mode is appropriate
                # for explicit thinking profiles, but Muse-/chat-template
                # families can emit ordinary assistant text that auto mode
                # then sends through the PEG reasoning parser.  The Registry
                # reasoning field is the authoritative model-policy signal;
                # an explicit entry-level reasoning_format still wins below.
                if self.entry.get("reasoning") == "instruct" and self.entry.get("reasoning_format") is None:
                    overrides["reasoning_format"] = "none"
                runtime_experts = runtime.get("num_experts")
                architecture_family = self.entry.get("architecture_family")
                if (
                    isinstance(runtime_experts, int)
                    and not isinstance(runtime_experts, bool)
                    and runtime_experts > 0
                ):
                    overrides["num_experts"] = runtime_experts
                    if isinstance(architecture_family, str) and architecture_family.strip():
                        overrides["expert_override_key"] = (
                            f"{architecture_family.strip()}.expert_used_count"
                        )
                local = self.entry.get("local")
                local_llama = local.get("llama_cpp") if isinstance(local, dict) else None
                speculative = (
                    local_llama.get("speculative")
                    if isinstance(local_llama, dict)
                    else None
                )
                companions = local.get("companions") if isinstance(local, dict) else None
                if registry_speculative_policy(self.entry) == "disabled":
                    speculative = {}
                    overrides["spec_type"] = "none"
                if isinstance(speculative, dict):
                    normalized_speculative = normalize_speculative_profile(speculative)
                    if normalized_speculative:
                        overrides["spec_kind"] = normalized_speculative["type"]
                        for field in ("mode", "method"):
                            if field in normalized_speculative:
                                overrides[f"spec_{field}"] = normalized_speculative[field]
                    role = speculative.get("companion_role")
                    if not isinstance(role, str):
                        role = companion_role(normalized_speculative)
                    if role == "draft" and isinstance(companions, dict) and "draft" not in companions:
                        role = "drafter" if "drafter" in companions else role
                    draft_path: str | None = None
                    if isinstance(role, str) and isinstance(companions, dict):
                        configured_draft_path = companions.get(role)
                        if isinstance(configured_draft_path, str) and configured_draft_path.strip():
                            draft_path = configured_draft_path.strip()
                    backend_spec_type = llama_cpp_spec_type(normalized_speculative)
                    # Separate MTP and draft profiles are executable only when
                    # their exact companion path was materialized. Integrated
                    # MTP has no companion requirement. Missing evidence must
                    # not produce a broken llama-server command.
                    if speculative:
                        main_path = local.get("model_path") if isinstance(local, dict) else None
                        bundle_errors = validate_companion_binding(
                            main_path if isinstance(main_path, str) else None,
                            draft_path,
                            speculative,
                        )
                        if bundle_errors:
                            raise ValueError(
                                f"invalid speculative bundle for {self.registry_key}: "
                                + "; ".join(bundle_errors)
                            )
                    if backend_spec_type is not None and (role is None or draft_path is not None):
                        overrides["spec_type"] = backend_spec_type
                    if draft_path is not None:
                        overrides["draft_model_path"] = draft_path
                    for field in (
                        "draft_n_max",
                        "draft_n_min",
                        "draft_p_min",
                    ):
                        value = speculative.get(field)
                        if value is not None and field not in overrides:
                            overrides[field] = value
                for field in (
                    "reasoning_format",
                    "reasoning",
                    "reasoning_budget",
                    "reasoning_effort",
                    "batch_size",
                    "ubatch_size",
                    "gpu_layers",
                    "flash_attn",
                    "cont_batching",
                    "jinja",
                ):
                    value = self.entry.get(field)
                    if value is not None:
                        overrides[field] = value
            # Registry-specific provider fields win over the derived defaults.
            if provider == "llama_cpp":
                # These fields identify the validated bundle. An independent
                # provider override must never swap its algorithm or helper.
                for field in ("spec_type", "spec_kind", "spec_mode", "spec_method", "draft_model_path"):
                    proposed = explicit.get(field)
                    if proposed is not None and proposed != overrides.get(field):
                        raise ValueError(
                            f"{field} override conflicts with the validated speculative bundle "
                            f"for {self.registry_key}"
                        )
            overrides.update({key: value for key, value in explicit.items() if value is not None})
            cache_pair = normalize_kv_pair(overrides.get("cache_type_k"), overrides.get("cache_type_v"))
            if cache_pair[0] is not None:
                overrides["cache_type_k"], overrides["cache_type_v"] = cache_pair
            return overrides

        return {key: value for key, value in explicit.items() if value is not None}

    @staticmethod
    def _tabbyapi_cache_mode(k_cache: Any, v_cache: Any) -> str | None:
        if not isinstance(k_cache, str) or not isinstance(v_cache, str):
            return None
        k_norm = k_cache.strip().casefold().replace("-", "_")
        v_norm = v_cache.strip().casefold().replace("-", "_")
        if not k_norm or k_norm != v_norm:
            return None
        return _TABBYAPI_CACHE_MODES.get(k_norm)

    @staticmethod
    def _normalize_cache_type(value: Any) -> str | None:
        return cast("str | None", normalize_cache_type(value))


class ModelRegistry:
    """Central registry resolver with provider-runtime derivations."""

    def __init__(
        self,
        registry_loader: RegistryLoader | None = None,
        template_root: Path | None = None,
    ) -> None:
        self._registry_loader = registry_loader or load_registry
        self._template_root = template_root or _DEFAULT_TEMPLATE_ROOT

    def load(self) -> dict[str, Any]:
        """Return the latest registry mapping."""
        data = self._registry_loader()
        return data if isinstance(data, dict) else {}

    def resolve(self, model_key: str) -> ResolvedRegistryEntry | None:
        """Resolve a model key to a concrete registry entry."""
        data = self.load()
        if not data:
            return None
        keys = list(data)
        result = resolve_registry_match(model_key, keys)
        if not isinstance(result, UniqueMatch) and "/" not in model_key and "_" in model_key:
            result = resolve_registry_match(model_key.replace("_", "/", 1), keys)
        if not isinstance(result, UniqueMatch):
            return None
        registry_key = result.key
        entry = data.get(registry_key)
        if not isinstance(entry, dict):
            return None
        return ResolvedRegistryEntry(
            requested_key=model_key,
            registry_key=registry_key,
            entry=entry,
        )

    def benchmark_runtime(self, model_key: str) -> dict[str, Any]:
        """Return provider-neutral runtime data for one model key."""
        resolved = self.resolve(model_key)
        return resolved.benchmark_runtime() if resolved else {}

    def provider_runtime(
        self,
        model_key: str,
        provider_name: str,
        category: str | None = None,
    ) -> dict[str, Any]:
        """Return provider-specific runtime overrides for one model key."""
        resolved = self.resolve(model_key)
        if not resolved:
            return {}
        return resolved.provider_runtime(
            provider_name,
            template_root=self._template_root,
            category=category,
        )


def _main() -> None:
    """Expose the module boundary and its read-only role through ``--help``."""
    parser = argparse.ArgumentParser(
        description=(
            "Read-only provider-neutral model registry resolver. "
            "Benchmark runs consume local Registry data only; use "
            "registry_tool.py add/sync for one-time model onboarding and web sampling research."
        )
    )
    parser.parse_args()


if __name__ == "__main__":
    _main()
