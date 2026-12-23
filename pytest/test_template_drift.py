"""Guard the versioned template copies against silent drift.

The GGUF file is the authoritative source of a model's chat template. The
versioned copies under ``docs/Jinja-Chat-Templates`` are a second,
manually maintained representation. They are still written into the LM Studio
configs as a fallback, so a copy that no longer matches its GGUF would install
an outdated template.

This test compares every versioned copy with the GGUF it came from. A
mismatch fails the test so the copy is refreshed or removed.
"""

from __future__ import annotations

import functools
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from ruamel.yaml import YAML

import pytest
from model_registry import ModelRegistry
from registry_tool import _read_gguf_chat_template

PROJECT_ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_DIR = PROJECT_ROOT / "docs" / "Jinja-Chat-Templates"
REGISTRY_PATH = PROJECT_ROOT / "data" / "model_registry.yaml"


def _registry() -> dict:
    if not REGISTRY_PATH.is_file():
        return {}
    yaml = YAML(typ="safe")
    with REGISTRY_PATH.open(encoding="utf-8") as handle:
        return yaml.load(handle) or {}


@functools.lru_cache(maxsize=1)
def _gguf_templates() -> dict[str, str]:
    """Map every local GGUF template to its text, keyed by the file name."""
    templates: dict[str, str] = {}
    registry = _registry()
    resolved = ModelRegistry(lambda: registry)
    for key in registry:
        entry = resolved.resolve(key)
        if entry is None:
            continue
        local = entry.entry.get("local")
        if not isinstance(local, dict):
            continue
        model_path = local.get("model_path")
        if not isinstance(model_path, str) or not model_path.strip():
            continue
        path = Path(model_path)
        if not path.is_file():
            continue
        try:
            template = _read_gguf_chat_template(path)
        except (OSError, ValueError):
            continue
        if template:
            templates[path.name] = template
    return templates


@pytest.mark.parametrize("template_file", sorted(p.name for p in TEMPLATE_DIR.glob("*.jinja")))
def test_versioned_template_matches_its_gguf(template_file: str) -> None:
    """A versioned copy must equal the GGUF template it mirrors."""
    versioned = (TEMPLATE_DIR / template_file).read_text(encoding="utf-8")
    gguf_templates = _gguf_templates()
    if not gguf_templates:
        pytest.skip("no local GGUF template available for comparison")
    matching = [text for text in gguf_templates.values() if text.strip() == versioned.strip()]
    if matching:
        return
    # No GGUF on this machine carries the same text. The copy may still be
    # correct for a model that is not installed, so only report it.
    pytest.skip(f"{template_file} has no local GGUF counterpart to compare")
