"""Wire tests for the request-level generation seed (GenerationConfig.seed).

The seed pins server-side sampling for one request. Default None keeps the
request body byte-identical to the pre-seed behaviour; a set non-bool integer
is forwarded as body["seed"]. The model config may pin the seed, and run_task
passes it through without touching any sampling default.
"""

from __future__ import annotations

import os
import sys
from typing import Any

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import custom_benchmark as cb
from type_defs import GenerationConfig


def _captured_body(mocker: Any, cfg: GenerationConfig) -> dict:
    """Run generate_answer against a mocked stream transport and capture the body."""
    captured: dict = {}

    def send(_url: str, _headers: dict, body: dict, **_kwargs: Any) -> tuple:
        captured.update(body)
        return "answer", 0.1, 2, 3, 30.0, 0, False, None, None

    mocker.patch.object(cb, "get_api_base", return_value="http://[IP_ADDRESS]:1234/v1")
    mocker.patch.object(cb, "_stream_chat_completion", side_effect=send)
    cb.generate_answer(cfg)
    return captured


class TestRequestSeedField:
    def test_seed_defaults_to_none(self):
        assert GenerationConfig().seed is None

    def test_seed_accepts_int(self):
        assert GenerationConfig(seed=123).seed == 123


class TestRequestSeedBody:
    def test_body_contains_seed_when_set(self, mocker):
        captured = _captured_body(mocker, GenerationConfig(prompt="hello", seed=42, reasoning_template_kwargs={}))
        assert captured["seed"] == 42

    def test_zero_seed_is_sent(self, mocker):
        captured = _captured_body(mocker, GenerationConfig(prompt="hello", seed=0, reasoning_template_kwargs={}))
        assert captured["seed"] == 0

    def test_body_has_no_seed_by_default(self, mocker):
        captured = _captured_body(mocker, GenerationConfig(prompt="hello", reasoning_template_kwargs={}))
        assert "seed" not in captured

    def test_bool_seed_is_not_sent(self, mocker):
        captured = _captured_body(mocker, GenerationConfig(prompt="hello", seed=True, reasoning_template_kwargs={}))
        assert "seed" not in captured


class TestSeedModelConfigWiring:
    @staticmethod
    def _run_task_with_config(monkeypatch: Any, model_config: dict) -> dict:
        captured: dict = {}

        def fake_call_and_evaluate(full_prompt: str, generation_parameters: dict, *args: Any, **kwargs: Any) -> dict:
            captured.update(generation_parameters)
            return {"score": 0.0, "output_status": "empty"}

        monkeypatch.setattr(cb, "_call_and_evaluate", fake_call_and_evaluate)
        task = {"prompt": "task text", "entry_point": "fn", "tests": ["assert fn()"], "setup_code": ""}
        cb.run_task(task, "codereval", model_identifier="vendor/model@q6_k", model_config=model_config)
        return captured

    def test_run_task_passes_model_config_seed(self, monkeypatch):
        model_config = {"temperature": 0.0, "top_p": 1.0, "seed": 7}
        captured = self._run_task_with_config(monkeypatch, model_config)
        assert captured["seed"] == 7

    def test_run_task_without_seed_defaults_to_none(self, monkeypatch):
        model_config = {"temperature": 0.0, "top_p": 1.0}
        captured = self._run_task_with_config(monkeypatch, model_config)
        assert captured["seed"] is None
