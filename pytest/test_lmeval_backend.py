"""Regression tests for the request cleanup on the lm-eval path.

Two task fields never act on the local chat-completions backend:
``do_sample`` is popped before the payload is built, and ``max_gen_toks``
is superseded by ``max_tokens``. The task YAML keeps both because lm-eval
uses ``max_gen_toks`` for its internal context budget. The request must not
carry them.
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from lmeval_backend import DEAD_REQUEST_FIELDS, BenchmarksChatCompletion, register


class _ModelStub:
    """Minimal stand-in for the backend attributes used while building a payload."""

    model = "local-model"
    _max_gen_toks = 256


def _payload(**gen_kwargs: object) -> dict[str, object]:
    payload = BenchmarksChatCompletion._create_payload(
        _ModelStub(),
        [],
        generate=True,
        gen_kwargs=dict(gen_kwargs),
        seed=42,
    )
    payload.pop("messages", None)
    return payload


class TestDeadRequestFields:
    def test_do_sample_is_removed(self) -> None:
        payload = _payload(do_sample=False, temperature=0.6, max_tokens=4096)
        assert "do_sample" not in payload

    def test_max_gen_toks_is_removed(self) -> None:
        payload = _payload(max_gen_toks=2048, temperature=0.6, max_tokens=4096)
        assert "max_gen_toks" not in payload

    def test_effective_values_survive(self) -> None:
        payload = _payload(
            until=["\n\n"],
            max_gen_toks=2048,
            do_sample=False,
            temperature=0.6,
            top_p=0.95,
            top_k=20,
            min_p=0.0,
            max_tokens=4096,
        )
        assert payload["temperature"] == 0.6
        assert payload["top_p"] == 0.95
        assert payload["top_k"] == 20
        assert payload["min_p"] == 0.0
        assert payload["max_tokens"] == 4096
        assert payload["stop"] == ["\n\n"]

    def test_seed_is_carried_into_payload(self) -> None:
        payload = _payload(temperature=0.6)
        assert payload["seed"] == 42

    def test_dead_fields_are_declared(self) -> None:
        assert DEAD_REQUEST_FIELDS == frozenset({"do_sample", "max_gen_toks"})


class TestRegistration:
    def test_backend_is_registered_under_its_own_name(self) -> None:
        from lm_eval.api.registry import model_registry

        register()
        assert "benchmarks-chat-completions" in model_registry
        assert model_registry.get("benchmarks-chat-completions") is BenchmarksChatCompletion
