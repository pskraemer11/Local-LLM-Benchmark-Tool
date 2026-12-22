"""Tests for local GGUF discovery and benchmark eligibility filtering."""

from __future__ import annotations

import os
import sys
from typing import TYPE_CHECKING, Any

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import model_paths
from local_model_resolver import LocalModelResolver, ModelResolutionError

if TYPE_CHECKING:
    from pathlib import Path


def _touch(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"GGUF test placeholder")


def test_same_root_probe_folds_roots_like_paths() -> None:
    """Regression 22.12.: der Same-Root-Vergleich faltet Wurzeln wie Pfade.

    ``_canonical_path`` schreibt Pfade fuer die Dedup-Schluessel klein. Der
    Same-Root-Vergleich stellte diese kleingeschriebenen Pfade bisher einem
    unveraenderten Wurzelordner gegen: Auf case-sensitiven Dateisystemen
    (Linux) schlug er fehl, sobald der Wurzelordner Grossbuchstaben enthaelt,
    und die zweite Datei einer mehrdeutigen Paarung wurde still verworfen
    (erster Linux-CI-Lauf 21.12.2026, PR #3: falscher sync-from-gguf).
    Pure-POSIX-Pfade machen die Schreibweise-Semantik auch unter Windows
    pruefbar; der Fehler selbst ist nur auf Linux reproduzierbar und wird
    dort vom bestehenden test_ambiguous_physical_artifacts_do_not_sync
    abgedeckt.
    """
    from pathlib import PurePosixPath

    unfolded_root = "/work/Local-LLM-Benchmark-Tool/tests/artifacts/x/models"
    first = PurePosixPath("/work/local-llm-benchmark-tool/tests/artifacts/x/models/vendor/m/a.gguf")
    second = PurePosixPath("/work/local-llm-benchmark-tool/tests/artifacts/x/models/vendor/m/b.gguf")

    assert LocalModelResolver._under_same_root(first, second, [PurePosixPath(unfolded_root.casefold())])
    # Unfolded root: the old failure mode on case-sensitive filesystems.
    assert not LocalModelResolver._under_same_root(first, second, [PurePosixPath(unfolded_root)])


def test_llama_arg_models_dir_is_the_highest_priority_root(monkeypatch, tmp_path: Path) -> None:
    legacy = tmp_path / "legacy"
    llama_models = tmp_path / "llama-models"
    legacy.mkdir()
    llama_models.mkdir()
    monkeypatch.setenv("GGUF_MODEL_ROOT", str(legacy))
    monkeypatch.setenv("LLAMA_ARG_MODELS_DIR", str(llama_models))

    roots = model_paths.configured_gguf_roots()
    resolver = LocalModelResolver()

    assert roots == (llama_models,)
    assert resolver.model_roots == roots


def test_missing_environment_root_does_not_hide_the_local_collection(monkeypatch, tmp_path: Path) -> None:
    """A stale override must not make the Registry scan find nothing.

    The environment override used to point at a directory that no longer
    existed. Silently using it produced an empty GGUF inventory, which read
    like "no models installed" instead of "the configured path is wrong".
    """
    monkeypatch.setenv("LLAMA_ARG_MODELS_DIR", str(tmp_path / "gone"))
    monkeypatch.delenv("GGUF_MODEL_ROOT", raising=False)
    monkeypatch.delenv("UNSLOTH_MODEL_ROOT", raising=False)
    monkeypatch.delenv("LMSTUDIO_MODELS_DIR", raising=False)

    roots = model_paths.configured_gguf_roots()

    assert tmp_path / "gone" not in roots
    assert model_paths.PRIMARY_GGUF_ROOT in roots
    assert model_paths.ALTERNATE_GGUF_ROOT in roots


def test_resolver_reuses_central_blacklist_and_support_file_filter(tmp_path: Path) -> None:
    _touch(tmp_path / "unsloth" / "gpt-oss-20b-GGUF" / "gpt-oss-20b-MXFP4.gguf")
    _touch(tmp_path / "unsloth" / "f2llm-v2-1.7B-GGUF" / "f2llm-v2-1.7B-Q8_0.gguf")
    _touch(tmp_path / "vendor" / "ocr-model-GGUF" / "ocr-model-Q8_0.gguf")
    _touch(tmp_path / "vendor" / "valid-model-GGUF" / "mmproj-F32.gguf")
    _touch(tmp_path / "vendor" / "valid-model-GGUF" / "mtp-draft-Q8_0.gguf")

    resolver = LocalModelResolver(tmp_path)

    assert [candidate.model_identifier for candidate in resolver.candidates()] == ["unsloth/gpt-oss-20b-GGUF@mxfp4"]


def test_resolver_keeps_standalone_mtp_model(tmp_path: Path) -> None:
    path = tmp_path / "unsloth" / "Qwen3.6-27B-MTP-GGUF" / "model.gguf"
    _touch(path)

    candidates = LocalModelResolver(tmp_path).candidates()

    assert len(candidates) == 1
    assert candidates[0].path == path


def test_resolver_keeps_small_integrated_mtp_main_model(tmp_path: Path) -> None:
    path = tmp_path / "publisher" / "small-mtp" / "small-mtp-Q4_K_M.gguf"
    _touch(path)

    candidates = LocalModelResolver(tmp_path).candidates()

    assert len(candidates) == 1
    assert candidates[0].path == path


def test_resolver_maps_unsloth_hf_cache_to_logical_model_id(tmp_path: Path) -> None:
    path = (
        tmp_path
        / "hub"
        / "models--unsloth--Qwen3.6-27B-MTP-GGUF"
        / "snapshots"
        / "revision"
        / "Qwen3.6-27B-UD-Q4_K_XL.gguf"
    )
    _touch(path)

    candidates = LocalModelResolver(tmp_path).candidates()

    assert len(candidates) == 1
    assert candidates[0].model_identifier == "unsloth/Qwen3.6-27B-MTP-GGUF@q4_k_xl"
    assert candidates[0].path == path


def test_resolver_maps_root_level_hf_cache_to_logical_model_id(tmp_path: Path) -> None:
    path = tmp_path / "models--ggml-org--gpt-oss-20b-GGUF" / "snapshots" / "revision" / "gpt-oss-20b-MXFP4.gguf"
    _touch(path)

    candidates = LocalModelResolver(tmp_path).candidates()

    assert len(candidates) == 1
    assert candidates[0].model_identifier == "ggml-org/gpt-oss-20b-GGUF@mxfp4"
    assert candidates[0].path == path


def test_resolver_matches_registry_and_exposes_local_path(tmp_path: Path) -> None:
    path = tmp_path / "openai" / "gpt-oss-20b" / "gpt-oss-20b-MXFP4.gguf"
    _touch(path)
    registry: dict[str, Any] = {
        "openai/gpt-oss-20b@mxfp4": {"display_name": "GPT-OSS 20B"},
    }

    candidates = LocalModelResolver(tmp_path, registry_loader=lambda: registry).candidates(registry_only=True)

    assert len(candidates) == 1
    assert candidates[0].model_identifier == "openai/gpt-oss-20b@mxfp4"
    assert candidates[0].registry_key == "openai/gpt-oss-20b@mxfp4"
    assert candidates[0].display == "GPT-OSS 20B@mxfp4"
    assert candidates[0].path == path


def test_resolver_keeps_publisher_separate_from_namespaced_model_name(tmp_path: Path) -> None:
    path = tmp_path / "lmstudio-community" / "qwen" / "qwen3.5-9b" / "Qwen3.5-9B-Q6_K.gguf"
    _touch(path)
    registry: dict[str, Any] = {
        "lmstudio-community/qwen/qwen3.5-9b@q6_k": {},
        "byteshape/qwen3.5-9b@q5_k_s": {},
    }

    candidates = LocalModelResolver(tmp_path, registry_loader=lambda: registry).candidates(registry_only=True)

    assert len(candidates) == 1
    assert candidates[0].model_identifier == "lmstudio-community/qwen/qwen3.5-9b@q6_k"
    assert candidates[0].identity_evidence.publisher == "lmstudio-community"
    assert candidates[0].identity_evidence.model_name == "qwen/qwen3.5-9b"
    assert candidates[0].identity_evidence.path == path


def test_resolver_combines_flat_physical_publisher_with_lms_namespace(tmp_path: Path) -> None:
    path = tmp_path / "lmstudio-community" / "Qwen3.5-9B-GGUF" / "Qwen3.5-9B-Q6_K.gguf"
    _touch(path)
    registry: dict[str, Any] = {
        "lmstudio-community/qwen/qwen3.5-9b@q6_k": {},
        "byteshape/qwen3.5-9b@q5_k_s": {},
    }

    candidates = LocalModelResolver(tmp_path, registry_loader=lambda: registry).candidates(registry_only=True)

    assert len(candidates) == 1
    assert candidates[0].registry_key == "lmstudio-community/qwen/qwen3.5-9b@q6_k"
    assert candidates[0].model_identifier == "lmstudio-community/qwen/qwen3.5-9b@q6_k"


def test_resolver_honors_persisted_local_model_binding(tmp_path: Path) -> None:
    preferred = tmp_path / "publisher" / "model" / "preferred-Q6_K.gguf"
    duplicate = tmp_path / "publisher" / "model" / "duplicate-Q6_K.gguf"
    for path in (preferred, duplicate):
        _touch(path)
    registry: dict[str, Any] = {"publisher/model@q6_k": {"local": {"model_path": str(preferred)}}}

    resolver = LocalModelResolver(tmp_path, registry_loader=lambda: registry)

    resolved = resolver.resolve("publisher/model@q6_k")
    assert resolved.path == preferred
    assert [candidate.path for candidate in resolver.candidates()] == [preferred]


def test_resolver_fails_closed_for_stale_persisted_local_model_binding(tmp_path: Path) -> None:
    stale = tmp_path / "missing" / "model-Q6_K.gguf"
    registry: dict[str, Any] = {"publisher/model@q6_k": {"local": {"model_path": str(stale)}}}

    with pytest.raises(ModelResolutionError, match="Persistierter lokaler GGUF"):
        LocalModelResolver(tmp_path, registry_loader=lambda: registry).resolve("publisher/model@q6_k")


def test_resolver_normalizes_unsloth_gguf_folder_for_registry_match(tmp_path: Path) -> None:
    path = tmp_path / "bartowski" / "mistralai_Magistral-Small-2509-GGUF" / "mistralai-Magistral-Small-2509-Q3_K_M.gguf"
    _touch(path)
    registry: dict[str, Any] = {
        "bartowski/mistralai-magistral-small-2509@q3_k_m": {},
    }

    candidates = LocalModelResolver(tmp_path, registry_loader=lambda: registry).candidates(registry_only=True)

    assert len(candidates) == 1
    assert candidates[0].registry_key == "bartowski/mistralai-magistral-small-2509@q3_k_m"
    assert candidates[0].model_identifier == "bartowski/mistralai-magistral-small-2509@q3_k_m"


def test_resolver_does_not_assign_wrong_registry_quant(tmp_path: Path) -> None:
    _touch(tmp_path / "unsloth" / "model" / "model-Q4_K_XL.gguf")
    registry: dict[str, Any] = {"unsloth/model@q8_0": {"display_name": "Model"}}

    assert LocalModelResolver(tmp_path, registry_loader=lambda: registry).candidates(registry_only=True) == []


def test_resolver_does_not_assign_wrong_quant_after_flexible_base_match(tmp_path: Path) -> None:
    _touch(tmp_path / "unsloth" / "Qwen3.6-27B-MTP-GGUF" / "Qwen3.6-27B-UD-Q4_K_XL.gguf")
    registry: dict[str, Any] = {"unsloth/qwen3.6-27b-mtp@q8_0": {}}

    assert LocalModelResolver(tmp_path, registry_loader=lambda: registry).candidates(registry_only=True) == []


def test_resolver_rejects_missing_local_model_without_remote_fallback(tmp_path: Path) -> None:
    resolver = LocalModelResolver(tmp_path)

    with pytest.raises(RuntimeError, match="Remote-Downloads"):
        resolver.resolve("unsloth/missing-model@q4_k_m")


def test_default_roots_use_primary_then_legacy_fallback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    primary = tmp_path / "primary"
    legacy = tmp_path / "legacy"
    monkeypatch.delenv("GGUF_MODEL_ROOT", raising=False)
    monkeypatch.delenv("UNSLOTH_MODEL_ROOT", raising=False)
    monkeypatch.delenv("LMSTUDIO_MODELS_DIR", raising=False)
    monkeypatch.setattr(model_paths, "PRIMARY_GGUF_ROOT", primary)
    monkeypatch.setattr(model_paths, "ALTERNATE_GGUF_ROOT", tmp_path / "alternate")
    monkeypatch.setattr(model_paths, "LEGACY_GGUF_ROOT", legacy)

    primary_model = primary / "vendor" / "model" / "model-Q4_K_M.gguf"
    fallback_only = legacy / "vendor" / "fallback" / "fallback-Q8_0.gguf"
    _touch(primary_model)
    _touch(fallback_only)

    candidates = LocalModelResolver().candidates()

    assert {candidate.path for candidate in candidates} == {primary_model, fallback_only}
    assert LocalModelResolver().model_roots == (primary, tmp_path / "alternate", legacy)


def test_primary_root_wins_for_duplicate_model_identity(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    primary = tmp_path / "primary"
    legacy = tmp_path / "legacy"
    monkeypatch.delenv("GGUF_MODEL_ROOT", raising=False)
    monkeypatch.delenv("UNSLOTH_MODEL_ROOT", raising=False)
    monkeypatch.delenv("LMSTUDIO_MODELS_DIR", raising=False)
    monkeypatch.setattr(model_paths, "PRIMARY_GGUF_ROOT", primary)
    monkeypatch.setattr(model_paths, "LEGACY_GGUF_ROOT", legacy)

    primary_model = primary / "vendor" / "model" / "model-Q4_K_M.gguf"
    legacy_model = legacy / "vendor" / "model" / "model-Q4_K_M.gguf"
    _touch(primary_model)
    _touch(legacy_model)

    candidates = LocalModelResolver().candidates()

    assert len(candidates) == 1
    assert candidates[0].path == primary_model


def test_explicit_root_override_does_not_scan_implicit_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    override = tmp_path / "override"
    fallback = tmp_path / "fallback"
    _touch(override / "vendor" / "override" / "override-Q4_K_M.gguf")
    _touch(fallback / "vendor" / "fallback" / "fallback-Q8_0.gguf")
    monkeypatch.setenv("GGUF_MODEL_ROOT", str(fallback))

    candidates = LocalModelResolver(override).candidates()

    assert len(candidates) == 1
    assert candidates[0].path.is_relative_to(override)


def test_neutral_environment_root_overrides_default_roots(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    override = tmp_path / "configured"
    override.mkdir()
    monkeypatch.setenv("GGUF_MODEL_ROOT", str(override))
    monkeypatch.setenv("UNSLOTH_MODEL_ROOT", str(tmp_path / "older-unsloth"))
    monkeypatch.setenv("LMSTUDIO_MODELS_DIR", str(tmp_path / "older-lmstudio"))

    assert LocalModelResolver().model_roots == (override,)
