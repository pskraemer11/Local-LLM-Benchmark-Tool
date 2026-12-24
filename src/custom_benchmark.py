#!/usr/bin/env python3
"""
Benchmark script for local LLMs via LM Studio API - DS1000 + CoderEval (v13).

── Role in the overall system ─────────────────────────────────────────
  This script is the "Custom" pipeline of the four-pipeline architecture:
    Pipeline             Script/Tool                Responsibility
    ────────             ───────────                ─────────────
    Custom (THIS ONE)    custom_benchmark.py    DS1000, CoderEval
    EvalPlus             evalplus.codegen/evaluate  HumanEval+, MBPP+
    LM-Eval              lm_eval CLI                ARC, HellaSwag, ...
    Agentic              tool_eval_bench            Tool-Use Scenarios

── Boundaries ───────────────────────────────────────────────────────
  THIS SCRIPT MUST NOT:
  - Load/unload models (that is done ONLY by run_benchmarks.py)
  - Call own model management functions
  - Start other pipelines

── Invocation ──────────────────────────────────────────────────────
  Normally as subprocess of run_benchmarks.py via:
    python custom_benchmark.py --non-interactive --model-key ... --api-model ... --sample-size N --benchmark DS1000
  Can run standalone (without --non-interactive), but then warns.

── Data sources ───────────────────────────────────────────────────
  JSONL files under simple_evals/:
    - data_science.jsonl                (DS1000: 5 Libraries)
    - codereval_selfcontained.jsonl     (CoderEval: ~138 Tasks)

── Evaluation ───────────────────────────────────────────────────────
  Per task: model generates code via LM Studio API, then
  execution in exec_sandboxed() with 4 evaluation modes:
    1. DS1000-Harness (test_execution)
    2. Namespace comparison (reference_code + setup_code)
    3. Reference as tests
    4. Direct tests
  System metrics (CPU/GPU/RAM) via monitor thread during API call.

── CSV Output ──────────────────────────────────────────────────────
  Uses csv_writer.py for unified schema.
  The launcher aggregates the results across pipelines.

── Changes vs v11 ──────────────────────────────────────────────────
  - CSV output via csv_writer.py (unified schema, ;-delimiter, utf-8)

Sources: DS1000, CoderEval
"""

from __future__ import annotations

import os as _os
import sys as _sys

# Make `src` importable regardless of the working directory
# (python -m src.custom_benchmark from the repo root puts only the CWD
# on sys.path, not `src/`). Fix for Code-Review_2026-08-03.md F4.
_SRC_DIR = _os.path.dirname(_os.path.abspath(__file__))
_sys.path.insert(0, _SRC_DIR)

import ast
import csv
import json
import math
import os
import random
import re
import subprocess
import sys
import threading
import time
import traceback
from datetime import datetime
from typing import Any, cast
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import psutil
import pynvml as _nvml
import requests

import csv_writer as csv_writer
from benchmark_config import EXCLUDE_KEYWORDS, get_model_config
from comparison_manifest import canonical_task_id
from generation_limits import (
    TERMINAL_GENERATION_ERRORS,
    GenerationLimitError,
    RepetitionGuard,
    generation_usage_violation,
    reported_reasoning_tokens,
)

# Model management from shared module (is NOT initiated from here)
# NOTE: This script imports the constants and helper functions from
# model_manager.py, but NEVER calls load/unload. The load management
# is done exclusively by run_benchmarks.py as the parent
# launcher. The exact model ID is passed via --api-model.
from model_manager import (
    get_api_base,
    get_available_models,
    get_current_loaded_model,
    get_provider_name,
    has_unloaded_all_models,
    is_api_available,
    parse_selection,
)
from runtime_policy import reasoning_request_kwargs

# Compatibility export for helper modules that still inspect the historical
# import-time endpoint. Requests themselves use get_api_base().
API_BASE = get_api_base()
from type_defs import (
    GenerationConfig,
    MetricsSummary,
    ModelConfig,
    SandboxResult,
    SystemMetrics,
    TaskResult,
)
from utils.terminal import (
    error,
    info,
    ok,
    warn,
)

# nvidia-ml-py exposes the NVIDIA Management Library API under the historical
# ``pynvml`` module name. Keep the package dependency on nvidia-ml-py; do not
# depend on the deprecated PyPI wrapper package named ``pynvml``.

# ── Registry Reasoning Check ────────────────────────────────────────────
# Used to check if a model supports reasoning (thinking/instruct/unknown).
_REGISTRY_REASONING_CACHE: dict[str, str | None] | None = None


def _model_supports_reasoning(model_identifier: str) -> bool | None:
    """Check registry for reasoning field.

    Returns True (thinking), False (instruct), None (missing / unknown).
    """
    from model_registry import ModelRegistry

    resolved = ModelRegistry().resolve(model_identifier)
    if resolved is None:
        return None
    reasoning = resolved.entry.get("reasoning")
    return reasoning == "thinking" if reasoning in {"thinking", "instruct"} else None


SRC_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(SRC_DIR)
DATA_DIR = os.path.join(PROJECT_ROOT, "simple_evals")
RESULTS_DIR = os.path.join(PROJECT_ROOT, "ergebnisse")
os.makedirs(RESULTS_DIR, exist_ok=True)

TIMEOUT_LOAD_MODEL = 180
TIMEOUT_SAMPLER_JOIN = 3
TIMEOUT_EXEC = 30

# Qwen3.5 compatibility: prompt embedding instead of system message
IS_QWEN_PROMPT_MODE = False
IS_THINKING_MODE = False
HAS_STRUCTURED_OUTPUT = True
KEEP_RESPONSE = False

STRUCTURED_OUTPUT_SCHEMA = {
    "type": "json_schema",
    "json_schema": {
        "name": "code_response",
        "strict": True,
        "schema": {"type": "object", "properties": {"code": {"type": "string"}}, "required": ["code"]},
    },
}


def _can_use_structured_output(model_identifier: str | None) -> bool:
    """Whether the JSON-schema response format can be requested for a model.

    Disabled when structured output is globally off (--no-structured-output),
    when thinking mode is enabled, or for Mamba architectures which reject
    constrained decoding. GLM-4.7 remains capable of an explicitly requested
    JSON response, but capability is not a default policy: its blueprint does
    not enable Structured Output implicitly. Other registry-marked reasoning
    models remain disabled. Also disabled for Codestral-22B whose grammar
    generation fails server-side ("Failed to initialize samplers:
    Unexpected empty grammar stack after accepting piece", Server-Log
    03.08.2026, Code-Review_2026-08-03.md F5). Falls back to regex-based
    extraction otherwise.
    """
    if not HAS_STRUCTURED_OUTPUT:
        return False
    is_glm_47 = bool(model_identifier and "glm-4.7" in model_identifier.lower())
    # GLM-4.7 may use Structured Output when a caller explicitly requests it.
    # This helper answers capability only; it must not turn a missing runtime
    # policy into a request-level response_format.
    if IS_THINKING_MODE and not is_glm_47:
        return False
    if model_identifier and _model_supports_reasoning(model_identifier) is True and not is_glm_47:
        return False
    if model_identifier and "mamba" in model_identifier.lower():
        return False
    if model_identifier and "codestral" in model_identifier.lower():
        return False
    # Muse-Glimmer's chat-template reasoning preservation is not compatible
    # with the strict JSON grammar used by the local API. Keep code extraction
    # on the plain-text path; llama.cpp additionally receives
    # --reasoning-format none from the Registry adapter.
    if model_identifier and "muse-glimmer" in model_identifier.lower():
        return False
    return True


def _structured_output_format(structured_policy: Any) -> dict[str, Any] | None:
    """Return the provider-compatible response format for one policy.

    LM Studio accepts the project's strict ``json_schema`` contract.  The
    direct llama.cpp server currently has a fragile grammar path for that
    schema (notably with Mistral-family templates), while its generic JSON
    mode is stable. Therefore llama.cpp uses ``json_object`` only for an
    explicit model policy such as GLM-4.7; LM Studio's established fallback
    remains available for non-GLM models.
    """
    if not HAS_STRUCTURED_OUTPUT or structured_policy is False:
        return None
    if get_provider_name() == "llama_cpp":
        reasoning_format = os.environ.get("LLAMA_CPP_REASONING_FORMAT", "auto").strip().lower()
        if reasoning_format == "none":
            # ``none`` leaves GLM's <think> block in message.content.  It
            # cannot be accepted by the JSON grammar at the same time.
            return None
        if structured_policy is True:
            return {"type": "json_object"}
        return None
    return STRUCTURED_OUTPUT_SCHEMA


SAMPLE_SIZE = 20
random.seed()

MAX_TASKS_PER_BENCHMARK = 1000

MAX_TOKENS_GENERAL = 4096
MAX_TOKENS_MC = 64

MONITOR_HISTORY_MAX = 500
# Code-Review 2026-07-18 §4.1: sampling interval increased from 0.2s to
# 0.5s to reduce NVML/syscall overhead by ~60%. Median/P90 over 5-10
# samples per task is statistically equivalent for our 1-5s task windows.
MONITOR_SAMPLE_INTERVAL_S = 0.5

# --- Streaming / Timeout / Retry Configuration ---
START_TIMEOUT = 30  # max seconds until first token
FINISH_TIMEOUT = 25  # max seconds between tokens (stall detection)
MAX_RETRIES = 3  # max retries on API errors
RETRY_MULTIPLIER = 1.5  # Timeout-Multiplikator pro Retry
# The fence close ("\n```\n") is intentionally NOT a stop token anymore:
# generation continues past the first block (models append explanations or
# follow-up blocks), and extract_code picks the first non-empty block.
# max_tokens caps the total length. (Previously the stop truncated the
# answer at the first fence close; the opening-fence false match that
# motivated the backslash-n-suffixed variant in 2026-08 is moot without the stop.)
STOP_TOKENS_CODING = ["\n# Task", "\n// ", "[PROMPT_INJECTION]"]
STOP_TOKENS_DEFAULT = ["<|endoftext|>"]

BENCHMARKS = [
    {"key": "1", "name": "DS1000", "file": "data_science.jsonl"},
    # NOTE: The interactive menu uses parse_selection() which expects 1..len(BENCHMARKS).
    # Keep keys sequential so the printed options match what the parser accepts.
    {"key": "2", "name": "CoderEval", "file": "codereval_selfcontained.jsonl"},
]

# Prio 3.13 (Code-Review_2026-07-12.md §3.1 D2): zentralisierte
# Thinking-Konfiguration. Vorher gab es eine doppelte Pflege in
# `MODEL_CONFIG` (hier) und `_get_lmeval_params()` (im Launcher).
# Jetzt in benchmark_config.get_model_config() vereinheitlicht (Variante C+).
# Siehe BENCHMARK_CATEGORY_DEFAULTS + MODEL_TEMP_OVERRIDES.


def parse_tests_field(tests_field: Any) -> list[str]:
    """Normalize the heterogeneous ``tests`` field of a benchmark task.

    Accepts an actual list, a JSON-ish string (e.g. "['assert ...']" or
    "[]"), or a plain string. Returns a list of test code strings; a
    plain string is wrapped in a single-element list as last resort.
    """
    if isinstance(tests_field, list):
        return tests_field
    if isinstance(tests_field, str):
        tests_field = tests_field.strip()
        if not tests_field or tests_field == "[]":
            return []
        try:
            parsed = ast.literal_eval(tests_field)
            if isinstance(parsed, list):
                return parsed
        except (ValueError, SyntaxError):
            pass
        return [tests_field]
    return []


def subsample_tasks(
    tasks: list[dict[str, Any]], task_type: str, sample_size: int = SAMPLE_SIZE
) -> list[dict[str, Any]]:
    """Stratified random subsampling that keeps ``_group`` balance.

    When tasks carry a ``_group`` field, the sample size is distributed
    across the groups (ceil per group) so no library/domain is dropped;
    the result is trimmed to ``sample_size`` if over-selected. Without
    groups, a plain random sample is drawn. Returns the input unchanged
    when there is nothing to subsample.
    """
    if not tasks:
        return tasks
    if sample_size is None or sample_size >= len(tasks):
        return tasks
    groups: dict[str, list[dict[str, Any]]] = {}
    for t in tasks:
        g = t.get("_group")
        if g is not None:
            groups.setdefault(str(g), []).append(t)
    if not groups:
        return random.sample(tasks, min(sample_size, len(tasks)))
    num_groups = len(groups)
    per_group = math.ceil(sample_size / num_groups)
    selected = []
    for g in sorted(groups.keys()):
        pool = groups[g]
        take = min(len(pool), per_group)
        selected.extend(random.sample(pool, take))
    if len(selected) > sample_size:
        selected = random.sample(selected, sample_size)
    return selected


def _select_manifest_tasks(
    tasks: list[dict[str, Any]],
    expected_ids: list[str],
    sample_size: int,
) -> list[dict[str, Any]]:
    """Select the exact manifest task IDs or reject a stale/incompatible manifest."""
    by_id = {canonical_task_id(task, int(task["_manifest_ordinal"])): task for task in tasks}
    if len(by_id) != len(tasks):
        raise ValueError("DS1000 task IDs are not unique; comparison manifest cannot bind them")
    if len(expected_ids) != len(set(expected_ids)) or any(task_id not in by_id for task_id in expected_ids):
        raise ValueError("comparison manifest DS1000 selected_ids do not match the filtered source tasks")
    if len(expected_ids) > sample_size:
        raise ValueError("comparison manifest selects more DS1000 tasks than sample_size")
    return [by_id[task_id] for task_id in expected_ids]


def _confirmed_manifest_task_ids(
    tasks: list[dict[str, Any]],
    results: list[dict[str, Any]],
    expected_ids: list[str],
) -> list[str]:
    """Return IDs only when each expected task has a completed result row."""
    task_indexes: list[int] = []
    for result in results:
        index = result.get("task_index")
        if type(index) is not int:
            raise ValueError("DS1000 result rows do not cover every manifest task exactly once")
        task_indexes.append(index)
    expected_indexes = list(range(1, len(tasks) + 1))
    if sorted(task_indexes) != expected_indexes:
        raise ValueError("DS1000 result rows do not cover every manifest task exactly once")
    ordered_tasks = [tasks[index - 1] for index in sorted(task_indexes)]
    actual_ids = [canonical_task_id(task, int(task["_manifest_ordinal"])) for task in ordered_tasks]
    if actual_ids != expected_ids:
        raise ValueError(
            f"DS1000 completed task IDs differ from comparison manifest: expected={expected_ids}, actual={actual_ids}"
        )
    return actual_ids


_DS1000_BROKEN_API_PATTERNS: list[str] = [
    "interp2d",  # removed in scipy 1.13+, breaks DS1000 task #339
]


def _filter_broken_code_tasks(tasks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Filter out DS1000 tasks whose code_context uses removed/broken APIs.

    The official DS1000 environment pins scipy==1.12.0, but the current
    benchmark environment has scipy>=1.17 where interp2d was removed.
    These tasks would always score 0 due to harness error, not model quality.
    """
    filtered: list[dict[str, Any]] = []
    removed = 0
    for task in tasks:
        code_ctx = task.get("code_context", "")
        if any(p in code_ctx for p in _DS1000_BROKEN_API_PATTERNS):
            removed += 1
            continue
        filtered.append(task)
    if removed:
        print(f"  [FILTER] {removed} Task(s) mit broken APIs entfernt (interp2d in code_context)")
    return filtered


class Monitor:
    def __init__(self) -> None:
        """Initialize rolling resource-history buffers and NVML if available.

        Tries the nvidia-ml-py bindings for GPU/VRAM readings; when
        unavailable, GPU metrics stay empty and a warning is issued. CPU/RAM
        come from psutil.
        """
        self.cpu_percent: list[float] = []
        self.gpu_percent: list[float] = []
        self.ram_usage_gb: list[float] = []
        self.vram_usage_gb: list[float] = []
        self._is_sampling = False
        self._peak: dict[str, float] = {"cpu": 0, "ram": 0, "gpu": 0, "vram": 0}
        self._is_nvml_ok = False
        try:
            _nvml.nvmlInit()
            count = _nvml.nvmlDeviceGetCount()
            if count > 0:
                self._nvml_handle = _nvml.nvmlDeviceGetHandleByIndex(0)
                self._is_nvml_ok = True
        except (_nvml.NVMLError, OSError):
            pass
        if not self._is_nvml_ok:
            warn("GPU/VRAM monitoring via NVML not available")

    def _read_gpu(self) -> tuple[float | None, float | None]:
        """Return (gpu_util_percent, vram_used_gb) via NVML, or (None, None)."""
        if not self._is_nvml_ok:
            return None, None
        try:
            util = _nvml.nvmlDeviceGetUtilizationRates(self._nvml_handle)
            mem = _nvml.nvmlDeviceGetMemoryInfo(self._nvml_handle)
            return util.gpu, mem.used / (1024**3)
        except (_nvml.NVMLError, OSError):
            return None, None

    def _read_cpu_ram(self, interval: float = 0.3) -> tuple[float, float]:
        """Return (cpu_percent, ram_used_gb) sampled over ``interval`` seconds."""
        cpu = psutil.cpu_percent(interval=interval)
        ram = psutil.virtual_memory().used / (1024**3)
        return cpu, ram

    def update(self) -> None:
        """Append one CPU/RAM/GPU/VRAM sample, trimming the rolling history."""
        cpu, ram = self._read_cpu_ram()
        self.cpu_percent.append(cpu)
        self.ram_usage_gb.append(ram)
        gpu, vram = self._read_gpu()
        if gpu is not None and vram is not None:
            self.gpu_percent.append(gpu)
            self.vram_usage_gb.append(vram)
        for lst in (self.cpu_percent, self.ram_usage_gb, self.gpu_percent, self.vram_usage_gb):
            if len(lst) > MONITOR_HISTORY_MAX:
                del lst[:-MONITOR_HISTORY_MAX]

    def get_snapshot(self) -> dict[str, float]:
        """Take a fresh sample and return the latest per-resource values."""
        self.update()
        return {
            "cpu": self.cpu_percent[-1] if self.cpu_percent else 0,
            "ram": self.ram_usage_gb[-1] if self.ram_usage_gb else 0,
            "gpu": self.gpu_percent[-1] if self.gpu_percent else 0,
            "vram": self.vram_usage_gb[-1] if self.vram_usage_gb else 0,
        }

    def start_sampling(self) -> None:
        """Start a daemon thread that tracks peak CPU/RAM/GPU/VRAM values."""
        self._peak = {"cpu": 0, "ram": 0, "gpu": 0, "vram": 0}
        self._is_sampling = True
        import threading as _thr

        def _sample_loop() -> None:
            """Background loop: sample CPU/RAM (and GPU/VRAM) peaks until stopped."""
            while self._is_sampling:
                cpu = psutil.cpu_percent(interval=MONITOR_SAMPLE_INTERVAL_S)
                ram = psutil.virtual_memory().used / (1024**3)
                self._peak["cpu"] = max(self._peak["cpu"], cpu)
                self._peak["ram"] = max(self._peak["ram"], ram)
                if self._is_nvml_ok:
                    try:
                        util = _nvml.nvmlDeviceGetUtilizationRates(self._nvml_handle)
                        mem = _nvml.nvmlDeviceGetMemoryInfo(self._nvml_handle)
                        gpu_val = util.gpu
                        vram_val = mem.used / (1024**3)
                        self._peak["gpu"] = max(self._peak["gpu"], gpu_val)
                        self._peak["vram"] = max(self._peak["vram"], vram_val)
                    except (_nvml.NVMLError, OSError):
                        pass

        self._sampler = _thr.Thread(target=_sample_loop, daemon=True)
        self._sampler.start()

    def stop_sampling(self) -> dict[str, float]:
        """Stop the sampler thread and return the recorded peak values."""
        self._is_sampling = False
        if hasattr(self, "_sampler"):
            self._sampler.join(timeout=TIMEOUT_SAMPLER_JOIN)
        peak = dict(self._peak)
        self._peak = {"cpu": 0, "ram": 0, "gpu": 0, "vram": 0}
        return peak


def collect_system_metrics() -> SystemMetrics:
    """Collect a one-shot snapshot of CPU/RAM (psutil) and GPU (nvidia-smi).

    GPU values come from ``nvidia-smi --query-gpu=...``; the VRAM in-use
    figure is additionally parsed from ``lms ps`` when nvidia-smi fails
    or reports nothing. Missing values are None.
    """
    cpu_percent = psutil.cpu_percent(interval=0.5)
    mem = psutil.virtual_memory()
    ram_percent = mem.percent
    ram_used_gb = mem.used / (1024**3)
    ram_total_gb = mem.total / (1024**3)
    gpu_util = None
    gpu_mem_util = None
    gpu_mem_used_gb = None
    gpu_mem_total_gb = None
    gpu_temp = None
    try:
        r = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=utilization.gpu,utilization.memory,memory.used,memory.total,temperature.gpu",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=15,
            encoding="utf-8",
            errors="replace",
        )
        if r.returncode == 0 and r.stdout.strip():
            parts = [x.strip() for x in r.stdout.strip().split(",")]
            if len(parts) >= 5:
                gpu_util = float(parts[0])
                gpu_mem_util = float(parts[1])
                gpu_mem_used_gb = float(parts[2]) / 1024
                gpu_mem_total_gb = float(parts[3]) / 1024
                gpu_temp = float(parts[4])
    except (ValueError, IndexError, OSError):
        pass
    vram_gb = None
    try:
        r = subprocess.run(
            ["lms", "ps"], capture_output=True, text=True, timeout=15, encoding="utf-8", errors="replace"
        )
        if r.returncode == 0:
            for line in r.stdout.splitlines():
                line = line.strip()
                if not line or line.startswith("NAME") or line.startswith("---"):
                    continue
                parts = re.split(r"\s{2,}", line)
                for p in parts:
                    p = p.strip()
                    m = re.match(r"([\d.]+)\s*(GB|GiB)", p, re.IGNORECASE)
                    if m:
                        vram_gb = float(m.group(1))
                        break
                    m = re.match(r"([\d.]+)\s*(MB|MiB)", p, re.IGNORECASE)
                    if m:
                        vram_gb = float(m.group(1)) / 1024
                        break
                if vram_gb is not None:
                    break
    except (re.error, ValueError, IndexError, OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
        pass
    return {
        "cpu_percent": cpu_percent,
        "ram_percent": ram_percent,
        "ram_used_gb": ram_used_gb,
        "ram_total_gb": ram_total_gb,
        "gpu_util": gpu_util,
        "gpu_mem_util": gpu_mem_util,
        "gpu_mem_used_gb": gpu_mem_used_gb,
        "gpu_mem_total_gb": gpu_mem_total_gb,
        "gpu_temp": gpu_temp,
        "vram_gb": vram_gb,
    }


class MetricsCollector:
    def __init__(self, sample_interval: int = 10) -> None:
        """Create a collector that samples system metrics every ``sample_interval`` seconds."""
        self.samples: list[tuple[float, SystemMetrics]] = []
        self._start_time: float | None = None
        self._last_sample_time = 0.0
        self._sample_interval = sample_interval

    def start(self) -> None:
        """Begin a collection window and record the initial baseline sample."""
        self._start_time = time.time()
        self._last_sample_time = self._start_time
        self.samples = [(0.0, collect_system_metrics())]

    def sample(self) -> None:
        """Record one (elapsed, metrics) sample if the collector is running."""
        if self._start_time is None:
            return
        elapsed = time.time() - self._start_time
        self.samples.append((elapsed, collect_system_metrics()))

    def maybe_sample(self) -> None:
        """Sample now if at least ``sample_interval`` seconds have elapsed."""
        if self._start_time is None:
            return
        now = time.time()
        if now - self._last_sample_time >= self._sample_interval:
            self._last_sample_time = now
            self.sample()

    def stop(self) -> None:
        """Take the final sample and close the collection window."""
        self.sample()
        self._start_time = None

    def _values(self, key: str) -> list[float]:
        """All non-None values of a metric key across the samples."""
        return [value for _, sample in self.samples if isinstance(value := sample.get(key), (float, int))]

    def avg(self, key: str) -> float | None:
        """Average of a metric key over the samples (None if empty)."""
        vals = self._values(key)
        return sum(vals) / len(vals) if vals else None

    def max(self, key: str) -> float | None:
        """Maximum of a metric key over the samples (None if empty)."""
        vals = self._values(key)
        return max(vals) if vals else None

    def min(self, key: str) -> float | None:
        """Minimum of a metric key over the samples (None if empty)."""
        vals = self._values(key)
        return min(vals) if vals else None

    def get_summary(self) -> MetricsSummary:
        """Aggregate avg/max per metric key into a MetricsSummary dict."""
        result = {}
        for k in ("cpu_percent", "gpu_util", "ram_percent", "ram_used_gb", "gpu_mem_used_gb", "gpu_temp", "vram_gb"):
            result[f"{k}_avg"] = self.avg(k)
            result[f"{k}_max"] = self.max(k)
        return cast("MetricsSummary", result)


def load_jsonl(filepath: str) -> list[dict[str, Any]]:
    """Load a JSONL file into a list of dicts, skipping blank lines."""
    with open(filepath, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def _reported_reasoning_tokens(usage: dict[str, Any]) -> int | None:
    """Read exact reasoning usage when the OpenAI-compatible server reports it."""
    value = reported_reasoning_tokens(usage)
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def _generation_limits_disabled() -> bool:
    """Return True only for BENCHMARK_GENERATION_LIMITS=off (exact, fail-closed).

    Unset, empty, or any other value keeps the generation limits on. The
    switch exists for paired on/off measurement on the same worker tasks;
    the default stays on.
    """
    return os.environ.get("BENCHMARK_GENERATION_LIMITS") == "off"


def _cancel_stream_response(response: Any) -> None:
    """Interrupt urllib3's blocking read before releasing the SSE response."""
    shutdown = getattr(getattr(response, "raw", None), "shutdown", None)
    if callable(shutdown):
        try:
            shutdown()
        except (OSError, ValueError, RuntimeError):
            # The socket may already have been released by the worker.
            pass
    try:
        response.close()
    except (OSError, ValueError):
        pass


def _stream_chat_completion(
    url: str,
    headers: dict[str, str],
    body: dict[str, Any],
    start_timeout: int = START_TIMEOUT,
    finish_timeout: int = FINISH_TIMEOUT,
    max_retries: int = MAX_RETRIES,
    *,
    total_timeout: float = 120,
    reasoning_budget: int | None = None,
) -> tuple[str | None, float, int, int, float, int, bool, str | None, str | None]:
    """Consume SSE within one absolute deadline and the reported output budget.

    completion_tokens already includes reasoning; do not add its breakdown a
    second time. Reported reasoning usage must also satisfy the local budget.
    Without server usage, text estimates remain diagnostics and cannot prove
    an exact token limit. A repeated-block guard and the deadline still apply.
    """
    started = time.monotonic()
    deadline = started + total_timeout
    max_tokens_requested = body.get("max_tokens")
    for attempt in range(max_retries):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        current_start_timeout = min(start_timeout * (RETRY_MULTIPLIER**attempt), remaining)
        result: dict[str, Any] = {
            "content": "",
            "thinking": "",
            "done": False,
            "error": None,
            "usage": {},
            "finish_reason": None,
            "response": None,
            "violation": None,
        }
        result_lock = threading.Lock()
        cancel_event = threading.Event()

        def _worker(
            result_lock: threading.Lock = result_lock,
            result: dict[str, Any] = result,
            cancel_event: threading.Event = cancel_event,
            current_start_timeout: float = current_start_timeout,
        ) -> None:
            """Accumulate transport deltas and close the response at a proven cap."""
            sess = None
            resp = None
            content_guard = RepetitionGuard()
            reasoning_guard = RepetitionGuard()
            # Exact "off" disables repetition/usage limits only; the
            # max_tokens at_limit stop below stays active in both arms.
            limits_disabled = _generation_limits_disabled()
            try:
                sess = requests.Session()
                options = body.get("stream_options")
                request_body = {
                    **body,
                    "stream": True,
                    "stream_options": {
                        **(options if isinstance(options, dict) else {}),
                        "include_usage": True,
                    },
                }
                resp = sess.post(
                    url,
                    headers=headers,
                    json=request_body,
                    stream=True,
                    timeout=(min(10, current_start_timeout), current_start_timeout),
                )
                with result_lock:
                    result["response"] = resp
                resp.raise_for_status()
                for line in resp.iter_lines(decode_unicode=True):
                    if cancel_event.is_set():
                        break
                    if not line or not line.strip().startswith("data: "):
                        continue
                    text = line.strip()[6:]
                    if text == "[DONE]":
                        break
                    try:
                        chunk = json.loads(text)
                    except json.JSONDecodeError:
                        continue
                    if not isinstance(chunk, dict):
                        continue
                    choices = chunk.get("choices") or []
                    choice = choices[0] if choices and isinstance(choices[0], dict) else {}
                    delta = choice.get("delta") or {}
                    if not isinstance(delta, dict):
                        delta = {}
                    usage = chunk.get("usage")
                    content_delta = delta.get("content")
                    content_delta = content_delta if isinstance(content_delta, str) else ""
                    reasoning_delta = _extract_reasoning_delta(delta)
                    repetition = (
                        False
                        if limits_disabled
                        else content_guard.feed(content_delta) or reasoning_guard.feed(reasoning_delta)
                    )
                    with result_lock:
                        if isinstance(usage, dict):
                            result["usage"] = usage
                        if choice.get("finish_reason"):
                            result["finish_reason"] = choice["finish_reason"]
                        result["content"] += content_delta
                        result["thinking"] += reasoning_delta
                        result["violation"] = (
                            None
                            if limits_disabled
                            else generation_usage_violation(
                                body,
                                result["usage"],
                                reasoning_budget=reasoning_budget,
                            )
                        )
                        if repetition:
                            result["error_type"] = "repetition_loop"
                            result["error"] = "Four consecutive substantial output blocks repeated"
                        count = result["usage"].get("completion_tokens")
                        at_limit = (
                            isinstance(max_tokens_requested, int)
                            and not isinstance(max_tokens_requested, bool)
                            and max_tokens_requested > 0
                            and isinstance(count, int)
                            and not isinstance(count, bool)
                            and count >= max_tokens_requested
                        )
                        if at_limit:
                            result["finish_reason"] = "length"
                        terminal = result["violation"] is not None or repetition
                    if terminal:
                        cancel_event.set()
                        _cancel_stream_response(resp)
                        break
                    if at_limit:
                        break
                if not limits_disabled and (content_guard.finish() or reasoning_guard.finish()):
                    with result_lock:
                        if result["violation"] is None and result.get("error_type") is None:
                            result["error_type"] = "repetition_loop"
                            result["error"] = "Four consecutive substantial output blocks repeated"
                    cancel_event.set()
                    _cancel_stream_response(resp)
            except (
                requests.exceptions.RequestException,
                ConnectionError,
                TimeoutError,
                ValueError,
                KeyError,
                TypeError,
            ) as exc:
                err_text = str(exc)
                response = getattr(exc, "response", None)
                if response is not None:
                    response_text = getattr(response, "text", "")
                    if response_text:
                        err_text += f" | body={response_text[:300]}"
                with result_lock:
                    if result.get("error_type") is None and result["violation"] is None:
                        result["error"] = err_text
            finally:
                try:
                    if resp is not None:
                        resp.close()
                    if sess is not None:
                        sess.close()
                except (OSError, ValueError):
                    pass
                finally:
                    with result_lock:
                        result["done"] = True

        attempt_start = time.monotonic()
        last_activity = attempt_start
        last_length = 0
        stop_reason = None
        thread = threading.Thread(target=_worker, daemon=True)
        thread.start()
        while True:
            now = time.monotonic()
            with result_lock:
                is_done = result["done"]
                current_length = len(result["content"]) + len(result["thinking"])
                response = result["response"]
            if is_done:
                break
            if current_length != last_length:
                last_activity = now
                last_length = current_length
            if now >= deadline:
                stop_reason = "Absolute streaming deadline reached"
            elif not current_length and now - attempt_start >= current_start_timeout:
                stop_reason = "No response before the first-token deadline"
            elif current_length and now - last_activity >= finish_timeout:
                stop_reason = "Streaming stalled before completion"
            if stop_reason:
                cancel_event.set()
                if response is not None:
                    _cancel_stream_response(response)
                thread.join(timeout=1)
                break
            time.sleep(min(0.05, max(0, deadline - now)))
        elapsed = time.monotonic() - started
        with result_lock:
            thinking = result["thinking"]
            raw_content = result["content"]
            usage = result["usage"]
            finish_reason = result["finish_reason"]
            error_detail = result["error"]
            violation = result["violation"]
            terminal_error = result.get("error_type")
        if error_detail and time.monotonic() >= deadline:
            stop_reason = "Absolute streaming deadline reached"
        content, thinking_estimate = strip_thinking_tokens(raw_content)
        exact_reasoning = _reported_reasoning_tokens(usage)
        thinking_tokens = exact_reasoning if exact_reasoning is not None else len(thinking.split()) + thinking_estimate
        tokens_in = int(usage.get("prompt_tokens", 0))
        reported_output = usage.get("completion_tokens")
        tokens_out = (
            reported_output if isinstance(reported_output, int) else len((raw_content + " " + thinking).split())
        )
        tps = tokens_out / elapsed if elapsed > 0 else 0
        truncated = finish_reason == "length"
        if violation is not None:
            return (
                None,
                elapsed,
                tokens_in,
                tokens_out,
                tps,
                thinking_tokens,
                True,
                violation.error_type,
                violation.detail,
            )
        if terminal_error:
            return None, elapsed, tokens_in, tokens_out, tps, thinking_tokens, True, terminal_error, error_detail
        if stop_reason:
            return None, elapsed, tokens_in, tokens_out, tps, thinking_tokens, True, "timeout", stop_reason
        if error_detail:
            if not raw_content and not thinking and attempt < max_retries - 1 and time.monotonic() < deadline:
                time.sleep(min(2**attempt, max(0, deadline - time.monotonic())))
                continue
            return None, elapsed, tokens_in, tokens_out, tps, thinking_tokens, False, "api_error", error_detail
        return content, elapsed, tokens_in, tokens_out, tps, thinking_tokens, truncated, None, None
    return None, time.monotonic() - started, 0, 0, 0, 0, True, "timeout", "Absolute streaming deadline reached"


def _strip_unclosed_thinking(text: str) -> tuple[str, list[str]]:
    """Discard unclosed <think>/Gemma-channel sections left after closed-block removal.

    For the earliest remaining open tag, everything up to the first code fence
    or the first def/class/import/from line is treated as thinking; the rest is
    kept. Without such a marker the remainder is discarded entirely (the
    thinking_only path downstream then applies). Closed blocks are handled by
    the caller; nested closed blocks keep the existing non-greedy semantics
    (no depth tracking here). Returns (cleaned_text, discarded_contents) so the
    caller can count the removed part in its token estimate.
    """
    discarded: list[str] = []
    while True:
        open_match: re.Match[str] | None = None
        for pattern in (r"<think>", r"<\|channel>thought\n?"):
            m = re.search(pattern, text)
            if m is not None and (open_match is None or m.start() < open_match.start()):
                open_match = m
        if open_match is None:
            return text, discarded
        rest = text[open_match.end() :]
        cut = len(rest)
        fence = re.search(r"```", rest)
        if fence is not None:
            cut = min(cut, fence.start())
        code_line = re.search(r"(?m)^[ \t]*(?:def |class |import |from )", rest)
        if code_line is not None:
            cut = min(cut, code_line.start())
        discarded.append(rest[:cut])
        text = text[: open_match.start()] + rest[cut:]
        if cut >= len(rest):
            return text, discarded


def strip_thinking_tokens(text: str | None) -> tuple[str | None, int]:
    """Remove thinking sections from the response and estimate their token count.

    Supports both:
    - Gemma 4: <|channel>thought\n...<channel|>
    - Legacy: <think>...</think>

    The previous `total_chars // 4` heuristic systematically over-counted
    tokens for Gemma-4 thinking sections because they typically contain
    repeated reasoning phrases, whitespace and special tokens that don't
    tokenize 1:1 with characters. We now use a content-aware estimate:
      - Whitespace-split words (best for natural language + code)
      - Whitespace split + special-token penalty for Gemma-4

    See: server-log 12.07.2026 - Qwen3.6-28b thinking tokens were estimated
    at >50% of total tokens for some prompts; the new heuristic brings that
    to a more realistic 20-35%.
    """
    if not text:
        return text, 0

    # Gemma 4: <|channel>thought\n...<channel|>
    channel_matches = re.findall(r"<\|channel>thought\n(.*?)<channel\|>", text, re.DOTALL)

    # Legacy: <think>...</think>
    think_matches = re.findall(r"<think>(.*?)</think>", text, re.DOTALL)

    all_content = channel_matches + think_matches

    cleaned = text
    cleaned = re.sub(r"<\|channel>thought\n.*?<channel\|>", "", cleaned, flags=re.DOTALL)
    cleaned = re.sub(r"<think>.*?</think>", "", cleaned, flags=re.DOTALL)
    # Unclosed opens (truncated thinking): discard up to the first fence/code line.
    cleaned, unclosed_content = _strip_unclosed_thinking(cleaned)
    all_content = all_content + unclosed_content
    if not all_content:
        return text, 0
    cleaned = cleaned.strip()

    # Content-aware token estimation:
    # - word_count is the most accurate cheap approximation for English/Code
    #   (~0.75-0.85 tokens per word for typical content)
    # - char_count is the fallback (was the old behavior)
    # - We pick the larger of the two as a conservative upper bound and cap
    #   with char//4 to detect pathological whitespace-heavy sections.
    # NB: filter() to exclude empty strings - ``str.split()`` counts
    # consecutive whitespace as empty tokens, inflating word_count.
    word_count = sum(len([w for w in m.split() if w]) for m in all_content)
    char_count = sum(len(m) for m in all_content)
    # If the content is mostly whitespace (word_count == 0), BPE tokenizers
    # would emit a single whitespace token or a few special tokens. We
    # cap at 1 token per ~64 whitespace chars (a conservative estimate).
    if word_count == 0 and char_count > 0:
        estimated_tokens = max(1, char_count // 64)
    else:
        char_based = char_count // 4
        # Whitespace-heavy Gemma-4 chains inflate char_count but not word_count.
        # Average: take word_count * 1.3 (1.3 tokens per word, BPE typical) and
        # char//4, then use the higher of the two. The 1.3 factor accounts for
        # BPE splitting of long words/code identifiers.
        estimated_tokens = max(int(word_count * 1.3), char_based)
    # Cap by char_count (cannot have more tokens than characters) and
    # ensure non-negative.
    estimated_tokens = max(0, min(estimated_tokens, char_count))

    # If thinking tags consumed the entire response, warn
    if estimated_tokens > 0 and (not cleaned or len(cleaned) < 10):
        warn(
            f"Thinking tokens consumed entire response ({estimated_tokens} tok estimated). "
            f"Model may need enable_thinking=False in MODEL_CONFIG."
        )
    return cleaned, estimated_tokens


def _non_streaming_fallback(
    url: str,
    body: dict[str, Any],
    timeout: int,
    headers: dict[str, str] | None = None,
    *,
    reasoning_budget: int | None = None,
) -> tuple[str | None, int, int, int, bool]:
    """Non-streaming fallback, if streaming fails."""
    try:
        payload = json.dumps(body).encode("utf-8")
        request_headers = {"Content-Type": "application/json", **(headers or {})}
        req = Request(url, data=payload, headers=request_headers, method="POST")
        with urlopen(req, timeout=timeout) as resp:
            result = json.loads(resp.read().decode("utf-8"))
        message = result["choices"][0]["message"]
        raw_content = message.get("content", "")
        thinking_tokens = 0
        # gpt-oss: Reasoning ist in message.reasoning (nicht in content)
        reasoning_content = message.get("reasoning", "")
        # DeepSeek R1 Distill etc.: LM Studio liefert reasoning_content
        if not reasoning_content:
            reasoning_content = message.get("reasoning_content", "")
        if reasoning_content:
            thinking_tokens = len(reasoning_content.split())
        content, think_tags = strip_thinking_tokens(raw_content)
        thinking_tokens += think_tags
        usage = result.get("usage", {})
        # Same fail-closed switch as the streaming path (see _generation_limits_disabled).
        violation = (
            None
            if _generation_limits_disabled()
            else generation_usage_violation(body, usage, reasoning_budget=reasoning_budget)
        )
        if violation is not None:
            raise GenerationLimitError(violation, usage)
        exact_reasoning = _reported_reasoning_tokens(usage)
        if exact_reasoning is not None:
            thinking_tokens = exact_reasoning
        tokens_in = usage.get("prompt_tokens", 0)
        tokens_out = usage.get("completion_tokens", 0)
        finish_reason = result.get("choices", [{}])[0].get("finish_reason")
        truncated = finish_reason == "length"
        max_tokens_requested = body.get("max_tokens")
        if max_tokens_requested and usage and tokens_out >= max_tokens_requested:
            truncated = True
        return content, tokens_in, tokens_out, thinking_tokens, truncated
    except (URLError, HTTPError, json.JSONDecodeError, KeyError, TimeoutError) as e:
        error(f"API error (Fallback, {type(e).__name__}): {e}")
        return None, 0, 0, 0, False


def _extract_reasoning_delta(delta: dict[str, Any]) -> str:
    """Extract reasoning content from a streamed chat delta chunk.

    The field name depends on model and LM Studio version:
      - DeepSeek R1 (LM Studio 0.3.9+, App Settings > Developer
        "Separate reasoning_content"): `delta.reasoning_content`
      - gpt-oss (LM Studio 0.3.23+, o3-mini-conform, see
        /docs/developer/api-changelog): `delta.reasoning`
    Returns "" when no reasoning content is present.
    """
    reasoning = delta.get("reasoning_content")
    if reasoning is None and isinstance(delta.get("reasoning"), str):
        reasoning = delta["reasoning"]
    return reasoning if isinstance(reasoning, str) else ""


def _supports_chat_template_kwargs(model_identifier: str | None) -> bool:
    """True if the model's chat template supports ``chat_template_kwargs``.

    ``chat_template_kwargs`` (enable_thinking / reasoning_effort) is the only
    API-level thinking control and is supported by chat templates that render
    ``enable_thinking``:
      - Qwen3/Qwen3.5 and Qwen-based distills (Qwen2 arch, Qwen template)
      - Gemma-4 (minijinja templates render ``<|think|>`` when
        ``enable_thinking`` is truthy; fixed 15.08. — previously only Qwen
        was covered, so Gemma never received the flag and the JSON-config
        budget (2048) kept thinking active for ALL Gemma benchmarks).
    """
    config = get_model_config(model_identifier or "")
    return bool(config.get("_reasoning_template_controls"))


def _is_glm_47_model(model_identifier: str | None) -> bool:
    """Identify GLM-4.7-Flash/REAP, not the separate GLM-4.6V family."""
    return bool(model_identifier and "glm-4.7" in model_identifier.lower())


def generate_answer(
    cfg: GenerationConfig,
) -> tuple[str | None, float, int, int, float, int, bool, str | None, str | None]:
    """Send one chat-completions request (streaming first, then fallback).

    Builds the request body from ``cfg``, including thinking control via
    ``chat_template_kwargs`` for Qwen-based templates. Tries the streaming
    path first; on failure it warns and falls back to a non-streaming
    request. Returns a 9-tuple
    (content, elapsed, t_in, t_out, tps, thinking_tokens, truncated,
    error_type, error_detail) — content is None on error.
    """
    messages = cfg.messages
    if messages is None:
        messages = []
        if cfg.system_msg:
            messages.append({"role": "system", "content": cfg.system_msg})
        messages.append({"role": "user", "content": cfg.prompt})
    body = {
        "model": cfg.model_identifier or "local-model",
        "messages": messages,
        "temperature": cfg.temperature,
        "top_p": cfg.top_p,
        "max_tokens": cfg.max_tokens,
    }
    if cfg.top_k is not None:
        body["top_k"] = cfg.top_k
    if cfg.min_p is not None:
        body["min_p"] = cfg.min_p
    for key in ("presence_penalty", "repetition_penalty"):
        value = getattr(cfg, key, None)
        if value is not None:
            body[key] = value
    if (
        cfg.max_thinking_tokens is not None
        and "gpt-oss" in (cfg.native_model_identifier or cfg.model_identifier or "").lower()
    ):
        body["max_thinking_tokens"] = cfg.max_thinking_tokens
    # Resolve against the canonical native identity before substituting the
    # serving-instance alias into the wire payload.
    template_kwargs = cfg.reasoning_template_kwargs
    if template_kwargs is None:
        policy = dict(get_model_config(cfg.native_model_identifier or cfg.model_identifier or ""))
        policy["enable_thinking"] = cfg.is_thinking_enabled
        policy["reasoning_effort"] = cfg.reasoning_effort
        template_kwargs = reasoning_request_kwargs(policy)
    if template_kwargs:
        body["chat_template_kwargs"] = dict(template_kwargs)
    if cfg.stop:
        body["stop"] = cfg.stop
    if cfg.response_format is not None:
        body["response_format"] = cfg.response_format
    if cfg.seed is not None:
        # Pin server-side sampling per request; bool is excluded because it is
        # an int subclass in Python but never a meaningful seed.
        if isinstance(cfg.seed, int) and not isinstance(cfg.seed, bool):
            body["seed"] = cfg.seed
        else:
            warn(f"Ignoring invalid seed {cfg.seed!r}: request seed must be an int")
    url = f"{get_api_base()}/chat/completions"
    headers = {"Content-Type": "application/json"}
    auth_token = os.environ.get("LMS_OpenAI_AUTH_TOKEN") or os.environ.get("LMS_OPENAI_AUTH_TOKEN")
    if auth_token:
        headers["Authorization"] = f"Bearer {auth_token}"
    streamed_reasoning_only = False
    stream_metrics = (0.0, 0, 0, 0, False)
    if cfg.is_streaming:
        content, elapsed, t_in, t_out, tps, think_tok, truncated, err_type, err_detail = _stream_chat_completion(
            url,
            headers,
            body,
            total_timeout=cfg.timeout,
            reasoning_budget=cfg.max_thinking_tokens,
        )
        if err_type in TERMINAL_GENERATION_ERRORS:
            return content, elapsed, t_in, t_out, tps, think_tok, truncated, err_type, err_detail
        if content and content.strip():
            return content, elapsed, t_in, t_out, tps, think_tok, truncated, err_type, err_detail
        if err_type is None:
            if truncated or (cfg.max_tokens and t_out >= cfg.max_tokens):
                # A second request with the same prompt and output cap cannot
                # recover a final answer after the stream already exhausted
                # that cap. Preserve the first attempt's diagnostics instead
                # of paying for a duplicate full-length reasoning generation.
                warn("Stream reached the output limit without final content; skipping identical non-stream retry.")
                return (
                    "",
                    elapsed,
                    t_in,
                    t_out,
                    tps,
                    think_tok,
                    True,
                    None,
                    "Streaming reached the output limit without final content; retry skipped",
                )
            # Some local chat endpoints stream reasoning deltas but omit the
            # final content, while the non-stream response includes it. Treat
            # a completed content-empty stream as an incomplete transport
            # result and retry once without streaming before scoring it as a
            # model failure (observed with LM Studio + Qwen3.5 on DS1000).
            streamed_reasoning_only = True
            stream_metrics = (elapsed, t_in, t_out, think_tok, truncated)
            warn("Stream completed without final content; retrying the same request without streaming...")
        else:
            warn(f"Streaming failed ({err_detail}), fallback without streaming...")
    start = time.time()
    try:
        content, t_in, t_out, think_tok, truncated = _non_streaming_fallback(
            url,
            {**body, "stream": False},
            cfg.timeout,
            headers=headers,
            reasoning_budget=cfg.max_thinking_tokens,
        )
    except GenerationLimitError as exc:
        elapsed = time.time() - start
        prompt_count = exc.usage.get("prompt_tokens")
        completion_count = exc.usage.get("completion_tokens")
        t_in = prompt_count if isinstance(prompt_count, int) and not isinstance(prompt_count, bool) else 0
        t_out = completion_count if isinstance(completion_count, int) and not isinstance(completion_count, bool) else 0
        think_tok = _reported_reasoning_tokens(exc.usage) or 0
        return (
            None,
            elapsed,
            t_in,
            t_out,
            t_out / elapsed if elapsed > 0 else 0,
            think_tok,
            True,
            exc.violation.error_type,
            exc.violation.detail,
        )
    elapsed = time.time() - start
    if cfg.max_tokens and t_out > cfg.max_tokens:
        return (
            None,
            elapsed,
            t_in,
            t_out,
            0,
            think_tok,
            True,
            "output_budget_exceeded",
            "Server exceeded requested max_tokens",
        )
    if content is not None:
        if streamed_reasoning_only:
            stream_elapsed, stream_t_in, stream_t_out, stream_think, stream_truncated = stream_metrics
            total_elapsed = stream_elapsed + elapsed
            total_t_in = stream_t_in + t_in
            total_t_out = stream_t_out + t_out
            total_think = stream_think + think_tok
            tokens_per_sec = total_t_out / total_elapsed if total_elapsed > 0 else 0
            note = (
                "Streaming returned no final content; a non-stream retry recovered the answer"
                if content.strip()
                else "Streaming and non-stream retry returned no final content"
            )
            return (
                content,
                total_elapsed,
                total_t_in,
                total_t_out,
                tokens_per_sec,
                total_think,
                stream_truncated or truncated,
                None,
                note,
            )
        tokens_per_sec = t_out / elapsed if elapsed > 0 else 0
        return content, elapsed, t_in, t_out, tokens_per_sec, think_tok, truncated, None, None
    return None, elapsed, t_in, t_out, 0, think_tok, truncated, "api_error", "Fallback also failed"


def classify_output(code: str, response: str, is_structured: bool, entry_point: str = "") -> dict[str, Any]:
    """Diagnose how the response was converted to runnable code.

    This is the "Struktur-Gate" diagnostic: it records HOW the raw LLM
    output was translated into `code`, so we can measure structured-output
    fidelity independently of the harness pass/fail.
    """
    status = "empty"
    if response:
        if is_structured:
            try:
                parsed = json.loads(response)
            except (json.JSONDecodeError, TypeError, AttributeError):
                status = "json_invalid"
            else:
                if isinstance(parsed, dict) and (
                    parsed.get("code") or (parsed.get("name") == "code" and parsed.get("content"))
                ):
                    status = "json_ok"
                else:
                    status = "json_missing_code"
        else:
            status = "fenced" if re.search(r"```", response) else "bare"
    ep_found: bool | None = None
    if entry_point:
        ep_found = bool(code and re.search(r"(?m)^\s*def\s+" + re.escape(entry_point) + r"\s*\(", code))
    return {
        "output_status": status,
        "entry_point_found": ep_found,
        "entry_point": entry_point or "",
    }


def _extract_code_with_provenance(text: str | None, is_structured: bool = False) -> tuple[str, str, int, int | None]:
    """Extract code and record how it was obtained.

    Returns ``(code, method, fence_count, fence_index)`` where ``method`` is one of
    ``json``/``fence_first``/``alt_fence``/``def_capture``/``bare``/``none``,
    ``fence_count`` is the number of blocks the winning fence pattern matched,
    and ``fence_index`` is the chosen block's index (first non-empty block;
    ``None`` when no fence branch produced code or outside the fence branches).
    """
    if not text:
        return "", "none", 0, None
    if is_structured:
        try:
            parsed = json.loads(text)
            code = parsed.get("code", "")
            if not code and parsed.get("name") == "code":
                # GLM's llama.cpp chat template may return the generic
                # json_object in its native tool-like form.
                code = parsed.get("content", "")
            if isinstance(code, str) and code:
                return code.strip(), "json", 0, None
        except (json.JSONDecodeError, AttributeError, TypeError):
            pass  # Fallback to regex
    # Try standard markdown code-block extraction
    pattern = r"```(?:python)?\s*\n(.*?)```"
    matches = [match.group(1) for match in re.finditer(pattern, text, re.DOTALL)]
    if matches:
        # First non-empty block wins (upstream Inspect-Evals pattern);
        # an empty leading block must not shadow a later real one.
        for idx, block in enumerate(matches):
            if block.strip():
                return block.strip(), "fence_first", len(matches), idx
        return "", "fence_first", len(matches), None
    # Try alternative code-block delimiters (Granite sometimes uses
    # single backticks or no language tag)
    alt_patterns = [
        r"```\s*\n(.*?)```",  # no language tag
        r"`{3,}\w*\s*(.*?)`{3,}",  # 3+ backticks
    ]
    for alt in alt_patterns:
        m = [match.group(1) for match in re.finditer(alt, text, re.DOTALL)]
        if m:
            for idx, block in enumerate(m):
                if block.strip():
                    return block.strip(), "alt_fence", len(m), idx
            # All alt-fence blocks empty: fall through to the collectors
            # below instead of returning "" (bare/def lines may still follow).
    # No code blocks at all — try to extract Python from plain text
    lines = text.strip().split("\n")
    result = []
    is_started = False
    open_balance = 0
    for line in lines:
        stripped = line.strip()
        is_header = stripped.startswith(("def ", "class ", "import ", "from "))
        if is_started and open_balance > 0:
            result.append(line)
            open_balance = max(0, open_balance + _bracket_balance(_outside_strings_and_comment(line)))
        elif is_header and (not is_started or line.startswith(("def ", "class ", "import ", "from "))):
            # Indented header before capture starts (e.g. after prose): dedent it.
            result.append(line if is_started else stripped)
            is_started = True
            open_balance = max(0, _bracket_balance(_outside_strings_and_comment(stripped)))
        elif is_started and (line.startswith(("    ", "\t")) or stripped == ""):
            result.append(line)
            if stripped:
                open_balance = max(0, open_balance + _bracket_balance(_outside_strings_and_comment(line)))
        elif is_started and (
            _is_bare_statement(stripped) or re.match(r"^(?:try:|else:|finally:|except(?:\s|:))", stripped)
        ):
            # continue capturing non-indented code lines (else/elif/except/for/if etc.)
            result.append(line)
            open_balance = max(0, open_balance + _bracket_balance(_outside_strings_and_comment(stripped)))
        elif is_started:
            # Prose between code lines: skip it and keep capturing later code.
            continue
    if result:
        joined = "\n".join(result).strip()
        return _repair_indentation(joined), "def_capture", 0, None
    # No def/class in response — Granite may emit only bare statements
    # or single expressions. Capture everything that looks like Python.
    # Heuristic: a line is Python if it parses as a Python statement
    # (or contains a Python operator).
    code_lines = []
    open_balance = 0
    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        if open_balance > 0:
            code_lines.append(stripped)
            open_balance = max(0, open_balance + _bracket_balance(_outside_strings_and_comment(stripped)))
            continue
        if _is_bare_statement(stripped):
            balance = _bracket_balance(_outside_strings_and_comment(stripped))
            code_lines.append(stripped if balance > 0 else stripped.rstrip(","))
            open_balance = max(0, balance)
    if code_lines:
        return "\n".join(code_lines), "bare", 0, None
    return "", "none", 0, None


def extract_code(text: str | None, is_structured: bool = False) -> str:
    """Extract Python code from the model's response.

    Handles four output styles (see Code-Review_2026-07-12.md §7.7.7
    for the Granite failure mode):

    1. **Markdown code blocks** — standard ```python ... ``` form
    2. **Structured JSON** — {"code": "..."} form (when structured=True)
    3. **Bare Python** — def/class/import + body (most models)
    4. **Bare statements** — no function wrapper, just calls (Granite
       for some CoderEval tasks). Granite emits bare `return ...` or
       `if ...:` blocks that look like code but lack the `def` header.

    The Granite 0% problem: Granite sometimes emits a code block with
    no `def`/`class`/`import` opener (e.g. just `return x` or
    `print("hello")`). The previous version needed a header line to
    start capturing. We now detect bare-statement outputs and capture
    them via the "no def/class" branch.

    Delegates to `_extract_code_with_provenance`; signature and return
    value are unchanged.
    """
    code, _method, _fence_count, _fence_index = _extract_code_with_provenance(text, is_structured=is_structured)
    return code


def _repair_indentation(code: str, max_iter: int = 10) -> str:
    """Re-indent malformed LLM output so it parses as a Python block.

    Detects block headers (def/class/if/...) and normalizes the following
    lines to 4-space indent levels, handling dedents for else/elif/
    except/finally and comment-only bodies (pass insertion). Used for
    bare-statement and Granite-style outputs extracted by extract_code().
    """
    _BLOCK_HEADER = re.compile(r"^(?:def |class |if |elif |else:|for |while |with |try:|except(?: |:)|finally:)")
    _TOP_LEVEL = re.compile(r"^(?:def |class |async\s+def )")
    for _ in range(max_iter):
        try:
            compile(code, "<repair>", "exec")
            return code
        except (IndentationError, TabError):
            pass
        except SyntaxError:
            pass
        lines = code.split("\n")
        result = []
        indent_level = 0
        for _, line in enumerate(lines):
            stripped = line.strip()
            if not stripped:
                result.append(line)
                continue
            is_header = bool(_BLOCK_HEADER.match(stripped))
            if re.match(r"^(?:else:|elif |except(?: |:)|finally:)", stripped) and indent_level > 0:
                indent_level -= 1
            current_indent = len(line) - len(line.lstrip())

            if current_indent == 0 and _TOP_LEVEL.match(stripped) and indent_level > 0:
                indent_level = 0

            if current_indent > 0 and current_indent < indent_level * 4:
                new_level = current_indent // 4
                indent_level = min(indent_level, new_level)

            expected_indent = indent_level * 4
            if indent_level > 0 and (not line.startswith(("    ", "\t")) or current_indent < expected_indent):
                result.append("    " * indent_level + stripped)
            else:
                result.append(line)
            if is_header:
                indent_level += 1
        # Detect block header without body and insert pass
        new_lines = []
        for i, line in enumerate(result):
            new_lines.append(line)
            stripped = line.strip()
            if _BLOCK_HEADER.match(stripped):
                # Check next line(s) after header
                j = i + 1
                while j < len(result) and not result[j].strip():
                    j += 1
                has_body = j < len(result) and (
                    result[j].startswith(("    ", "\t")) or _is_bare_statement(result[j].strip())
                )
                if not has_body:
                    indent = len(line) - len(line.lstrip()) + 4
                    new_lines.append(" " * indent + "pass")
        code = "\n".join(new_lines)
    return code


def _is_block_header(line: str) -> bool:
    """Check whether a line is a block header without body (def, class, if, for, etc.)"""
    stripped = line.strip()
    return bool(re.match(r"^(?:def |class |if |elif |else:|for |while |with |try:|except(?: |:)|finally:)", stripped))


def _outside_strings_and_comment(line: str) -> str:
    """Return the line with string-literal contents and any trailing comment blanked out.

    Only used for bracket-balance and end-of-call checks in _is_bare_statement
    and the bare/def capture loops, so brackets or ')' inside strings/comments
    do not count. Triple-quoted strings are not tracked (rare in bare lines).
    """
    out: list[str] = []
    quote = ""
    i = 0
    while i < len(line):
        ch = line[i]
        if quote:
            out.append(" ")
            if ch == "\\" and i + 1 < len(line):
                out.append(" ")
                i += 2
                continue
            if ch == quote:
                quote = ""
        elif ch in ("'", '"'):
            quote = ch
            out.append(" ")
        elif ch == "#":
            break
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def _bracket_balance(code_only: str) -> int:
    """Net open-bracket count (([{ minus )]})) of a string/comment-blanked line."""
    balance = 0
    for ch in code_only:
        if ch in "([{":
            balance += 1
        elif ch in ")]}":
            balance -= 1
    return balance


def _is_bare_statement(line: str) -> bool:
    """Check if a line looks like a Python statement (bare, no natural language prefix)."""
    if len(line) < 3:
        return False
    # Python assignment or compound assignment
    if re.match(r"^[a-zA-Z_][\w.]*\s*(?::\s*[\w[\]{}, \"]+)?\s*=(?!=)", line):
        return True
    # Increment/decrement
    if re.match(r"^[a-zA-Z_][\w.]*\s*[+\-*/%]=?", line):
        return True
    # Function/method call: a complete statement (balanced brackets, line ends
    # at the closing paren, optional ';'/comment) or the opening line of a
    # multi-line call (positive bracket balance). Prose after the closing
    # paren ("print(b) shows ...") is not a bare statement.
    if re.match(r"^[a-zA-Z_][\w.]*(?:\[.*?\])*\s*\(", line):
        code_only = _outside_strings_and_comment(line)
        balance = _bracket_balance(code_only)
        if balance > 0:
            return True
        return balance == 0 and code_only.rstrip().rstrip(";").rstrip().endswith(")")
    # Import variants
    if re.match(r"^(?:import|from)\s+", line):
        return True
    # return / yield / raise / pass / break / continue
    if re.match(r"^(?:return|yield|raise|pass|break|continue)\b", line):
        return True
    # if / while / with / try (without trailing content that is natural language)
    if re.match(r"^(?:if|elif|else|while|with|try|except|finally)\s", line):
        return True
    # for-loop header only: `for <identifier>[, <identifier>...] in ...`
    # (prose like "for example, b is ..." must not qualify)
    if re.match(r"^for\s+(?:[A-Za-z_]\w*(?:\s*,\s*[A-Za-z_]\w*)*|\([^)]*\))\s+in\b", line):
        return True
    # @decorator
    if line.startswith("@"):
        return True
    # Comment-only lines (not "here is" explanations)
    if re.match(r"^#\s*(?!.*?\b(?:here|this|the|we|is|are|will|should|can)\b)", line, re.IGNORECASE):
        return True
    # Lambda or walrus
    if re.match(r"^lambda\s", line) or ":=" in line:
        return True
    return False


# --- Sandbox for safe code execution ---
# Executes LLM-generated code in a subprocess with restricted builtins.
# Blocks dangerous modules (os, subprocess, shutil, socket, etc.)
# and unwanted builtins (open, eval, exec, __import__ for blocked modules).

import json as _json
import os as _os
import subprocess as _subprocess
import tempfile as _tempfile

from sandbox_worker import (
    SANDBOX_MAX_OUTPUT_BYTES as _SANDBOX_MAX_OUTPUT_BYTES,
)
from windows_job_object import WindowsJobObject, WindowsJobObjectError

SANDBOX_MEMORY_LIMIT_BYTES = 1024 * 1024 * 1024
SANDBOX_ENV_ALLOWLIST = frozenset(
    {
        "COMSPEC",
        "LOCALAPPDATA",
        "NUMBER_OF_PROCESSORS",
        "OS",
        "PATH",
        "PATHEXT",
        "PROCESSOR_ARCHITECTURE",
        "PROGRAMDATA",
        "PROGRAMFILES",
        "PROGRAMFILES(X86)",
        "PROGRAMW6432",
        "SYSTEMDRIVE",
        "SYSTEMROOT",
        "USERPROFILE",
        "WINDIR",
    }
)
SANDBOX_SECRET_MARKERS = ("KEY", "TOKEN", "SECRET", "PASSWORD", "CREDENTIAL")


def _sandbox_forced_environment(tmpdir: str) -> dict[str, str]:
    """Environment values forced in every sandbox mode (isolation + encoding)."""
    return {
        "PYTHONIOENCODING": "utf-8",
        "PYTHONNOUSERSITE": "1",
        "TEMP": tmpdir,
        "TMP": tmpdir,
        "MPLCONFIGDIR": _os.path.join(tmpdir, ".matplotlib"),
        "HF_HOME": _os.path.join(tmpdir, ".hf"),
        "MPLBACKEND": "Agg",
    }


def _sandbox_environment(tmpdir: str) -> dict[str, str]:
    """Build the small environment needed by local scientific libraries."""
    env = {
        key: value
        for key, value in _os.environ.items()
        if key.upper() in SANDBOX_ENV_ALLOWLIST and not any(marker in key.upper() for marker in SANDBOX_SECRET_MARKERS)
    }
    env.update(_sandbox_forced_environment(tmpdir))
    return env


# Off mode (Design A3, Nutzer 23.12.2026) drops the Job Object memory and
# process limits, so a runaway generation can exhaust the host. Two
# independent variables are required: the mode flag AND the exact
# acknowledgment token. No single inherited or misspelled variable can
# silently disable the limits.
SANDBOX_MODE_ENV = "BENCHMARK_SANDBOX_MODE"
SANDBOX_ACK_ENV = "BENCHMARK_SANDBOX_ACK"
SANDBOX_ACK_TOKEN = "unprotected-execution"  # noqa: S105 - public acknowledgment phrase, not a secret
_SANDBOX_LIMITS_WARNING_SHOWN = False


def _sandbox_limits_disabled() -> bool:
    """True only when the off mode was enabled with its explicit acknowledgment."""
    return (
        _os.environ.get(SANDBOX_MODE_ENV, "").strip().lower() == "off"
        and _os.environ.get(SANDBOX_ACK_ENV, "") == SANDBOX_ACK_TOKEN
    )


def _sandbox_environment_unprotected(tmpdir: str) -> dict[str, str]:
    """Build the off-mode environment: inherited, minus secret-marker variables.

    The off mode keeps the temp-cwd isolation and the forced values of the
    sandbox mode, but inherits the surrounding environment so benchmark code
    is not restricted to the sandbox allowlist. Secret-marker variables are
    stripped with the same rule as in sandbox mode.
    """
    env = {
        key: value
        for key, value in _os.environ.items()
        if not any(marker in key.upper() for marker in SANDBOX_SECRET_MARKERS)
    }
    env.update(_sandbox_forced_environment(tmpdir))
    return env


def _build_sandbox_script(
    code_string: str,
    should_capture_state: bool = False,
    tests: list[str] | None = None,
    *,
    setup_code: str | None = None,
) -> str:
    """Build the JSON request consumed by ``sandbox_worker.py``."""
    request: dict[str, Any] = {
        "code": code_string,
        "capture_state": should_capture_state,
        "tests": tests,
    }
    if setup_code is not None:
        request["setup_code"] = setup_code
    return _json.dumps(request, ensure_ascii=False, separators=(",", ":"))


def _run_sandbox(script: str, timeout: int = TIMEOUT_EXEC) -> SandboxResult:
    """Run one JSON worker request under a Windows Job Object.

    Off mode (BENCHMARK_SANDBOX_MODE=off + acknowledgment) runs the same
    worker process, JSON protocol, timeout and temp cwd, but without the
    Job Object limits and with the inherited environment instead of the
    allowlist. The DS1000 official harness (ds1000_official) is not part
    of this worker path and is never switched.
    """
    global _SANDBOX_LIMITS_WARNING_SHOWN
    limits_disabled = _sandbox_limits_disabled()
    if limits_disabled and not _SANDBOX_LIMITS_WARNING_SHOWN:
        _SANDBOX_LIMITS_WARNING_SHOWN = True
        warn("Sandbox Job Object limits disabled via BENCHMARK_SANDBOX_ACK; worker runs unprotected")
    with _tempfile.TemporaryDirectory(prefix="sandbox_") as _tmpdir:
        worker_path = _os.path.join(_os.path.dirname(__file__), "sandbox_worker.py")
        command = [sys.executable, "-I", "-B", "-X", "utf8", worker_path]
        creationflags = 0
        job: WindowsJobObject | None = None
        if _os.name == "nt":
            creationflags = getattr(_subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
            if not limits_disabled:
                # CREATE_SUSPENDED only serves the Job Object assign-before-
                # resume dance; without a job the worker must start directly.
                creationflags |= getattr(_subprocess, "CREATE_SUSPENDED", 0x00000004)
        process = None
        try:
            if _os.name == "nt" and not limits_disabled:
                job = WindowsJobObject(SANDBOX_MEMORY_LIMIT_BYTES)
            process = _subprocess.Popen(
                command,
                stdin=_subprocess.PIPE,
                stdout=_subprocess.PIPE,
                stderr=_subprocess.PIPE,
                cwd=_tmpdir,
                env=(_sandbox_environment_unprotected(_tmpdir) if limits_disabled else _sandbox_environment(_tmpdir)),
                creationflags=creationflags,
            )
            if job is not None:
                job.assign(process)
                job.resume(process)
            stdout_data, stderr_data = process.communicate(script.encode("utf-8"), timeout=timeout)
            out = _decode_worker_output(stdout_data or b"")
            for line in out.splitlines():
                if line.startswith("__SANDBOX__"):
                    try:
                        return _json.loads(line[len("__SANDBOX__") :])
                    except _json.JSONDecodeError:
                        continue
            stderr = _decode_worker_output(stderr_data or b"").strip()
            if stderr:
                return {"ok": False, "error": stderr[:300], "state": None, "passed": 0, "total": 0}
            return {
                "ok": False,
                "error": "Sandbox worker exited without a result",
                "state": None,
                "passed": 0,
                "total": 0,
            }
        except WindowsJobObjectError as exc:
            if process is not None:
                process.kill()
            return {"ok": False, "error": f"Job Object setup failed: {exc}", "state": None, "passed": 0, "total": 0}
        except _subprocess.TimeoutExpired:
            if job is not None:
                job.terminate()
            elif process is not None:
                process.kill()
            if process is not None:
                try:
                    process.communicate(timeout=2)
                except _subprocess.TimeoutExpired:
                    process.kill()
                    process.communicate()
            return {"ok": False, "error": f"Timeout ({timeout}s)", "state": None, "passed": 0, "total": 0}
        finally:
            if job is not None:
                job.close()


def _decode_worker_output(data: bytes) -> str:
    """Decode bounded worker output without retaining untrusted excess data."""
    if len(data) > _SANDBOX_MAX_OUTPUT_BYTES:
        data = data[-_SANDBOX_MAX_OUTPUT_BYTES:]
    return data.decode("utf-8", errors="replace")


def exec_sandboxed(code: str, timeout: int = TIMEOUT_EXEC) -> tuple[bool, str | None]:
    """Execute code in the sandbox subprocess. Returns (ok, error)."""
    script = _build_sandbox_script(code)
    res = _run_sandbox(script, timeout)
    return res["ok"], (res["error"] if not res["ok"] else None)


DS1000_DIR = _os.path.join(_os.path.dirname(_os.path.dirname(__file__)), "ds1000_official")
_TIMEOUT_DS1000 = 120  # offizielles DS1000-Timeout


def _unwrap_solution_for_insert(solution: str, setup_code: str) -> str:
    """If exec_context has [insert] in a function block,
    and the solution defines a function, take only the body.

    Improvements over the previous implementation (see Code-Review
    2026-07-12.md §7.7.3 for the original failure modes on
    Granite models):

    1. Handle multiple `[insert]` markers (DS1000 problems with
       helper functions sometimes have nested insertion points).
    2. Skip comment-only lines when looking for the FIRST def/class
       line in the solution (Granite sometimes emits a docstring
       that confuses the previous code).
    3. When the solution has NO def/class line but the setup
       expects one, wrap the entire solution in a function with
       a `pass` fallback (instead of just indenting).
    4. When the function names differ, generate a synthetic
       wrapper function with the expected name and a call to the
       model's function.
    """
    import re as _re

    # Multiple [insert] markers can appear in complex DS1000 problems
    m = _re.search(r'exec_context\s*=\s*r?"""(.*?)"""', setup_code, _re.DOTALL)
    if not m:
        return solution
    ctx = m.group(1)
    if "[insert]" not in ctx:
        return solution
    # Take the LAST [insert] block (innermost in nested cases)
    parts = ctx.split("[insert]")
    if len(parts) > 2:
        # Multiple [insert] - the meaningful one is the deepest
        before = parts[-2].strip()
    else:
        before = parts[0].strip()
    if not before:
        return solution
    last = before.split("\n")[-1].strip()
    _BH = r"^(?:def |class |if |elif |else:|for |while |with |try:|except(?: |:)|finally:)"
    if not _re.match(_BH, last):
        return solution  # [insert] at top level -> ok
    # Extract function from exec_context header
    ef = _re.match(r"def\s+(\w+)", last)
    exec_func = ef.group(1) if ef else None
    # In the solution, look for the FIRST def/class line (skipping
    # comment-only and docstring-only lines that Granite emits first)
    sol = solution.strip()
    sol_lines = sol.split("\n")
    def_idx = None
    def_line = None
    for i, line in enumerate(sol_lines):
        stripped = line.strip()
        # Skip empty lines and pure-comment lines
        if not stripped or stripped.startswith("#") or stripped.startswith('"""') or stripped.startswith("'''"):
            continue
        if _re.match(_BH, stripped):
            def_idx = i
            def_line = stripped
            break
    if def_idx is not None:
        # def/class found -> compare function names
        sf = _re.match(r"def\s+(\w+)", def_line or "")
        sol_func = sf.group(1) if sf else None
        if exec_func and sol_func and exec_func != sol_func:
            # Different function name → include the model's function
            # definition AND a synthetic wrapper that calls it.
            indent = "    "
            wrapped = solution + f"\n\ndef {exec_func}(*args, **kwargs):\n{indent}return {sol_func}(*args, **kwargs)\n"
            return wrapped
        # Unwrap: remove the def/class line, keep only the body.
        # Normalize indentation: find minimum indent of non-empty body lines,
        # dedent by that amount, then re-indent to 4 spaces.
        raw_body = list(sol_lines[def_idx + 1 :])
        while raw_body and not raw_body[0].strip():
            raw_body.pop(0)
        if not raw_body:
            return "    pass"
        # Find minimum leading whitespace in non-empty lines
        min_indent = None
        for line in raw_body:
            if line.strip():
                ws = len(line) - len(line.lstrip())
                if min_indent is None or ws < min_indent:
                    min_indent = ws
        if min_indent is None:
            min_indent = 0
        # Dedent and re-indent to 4 spaces
        norm = []
        for line in raw_body:
            if line.strip():
                norm.append("    " + line[min_indent:])
            else:
                norm.append(line)
        # Check whether the body contains only comments/blank lines
        has_real_stmt = any(ln.strip() and not ln.strip().startswith("#") for ln in norm)
        if not has_real_stmt:
            return "    pass"
        return "\n".join(norm)
    # No def/class in the solution (Code-Review 2026-07-18 §6.4: Prio 2.2
    # fix). Granite sometimes emits only bare statements (e.g. "return x * 2")
    # without a wrapping def. When the setup expects a function with a
    # known name, we wrap the body in a synthetic `def expected_func(...):`
    # that contains the model's body, so the exec_context can be exec'd.
    # When the setup has no recognizable def name (exec_func is None),
    # we just indent the body so it plugs into the [insert] position.
    if exec_func:
        indent = "    "
        body_lines = sol_lines
        wrapped = f"def {exec_func}(*args, **kwargs):\n" + "\n".join(
            indent + line if line.strip() else line for line in body_lines
        )
        return wrapped
    # Setup has no recognizable def → just indent the body.
    indent = "    "
    return indent + ("\n" + indent).join(sol_lines)


def _eval_log(msg: str) -> None:
    """Per-Task-Evaluierungs-Details nach stderr (Punkt 2a).

    stdout bleibt fuer Fortschrittsbalken + Zusammenfassung frei; die
    Details stehen im Subprozess-stderr bzw. in der Per-Task-CSV.
    """
    print(f"    [EVAL] {msg}", file=sys.stderr)


def _try_ds1000_harness(generated_code: str, setup_code: str) -> tuple[float, str] | None:
    """Run the official DS1000 harness (test_execution) against the code.

    Only usable when setup_code contains ``test_execution``; returns None
    to signal "not applicable". The solution is unwrapped for [insert]
    positions and matplotlib incompatibilities patched before execution.
    Returns (score, detail); on failure the unpatched original code is
    retried once before giving up.
    """
    if not setup_code or "test_execution" not in setup_code:
        return None
    if DS1000_DIR not in sys.path:
        sys.path.insert(0, DS1000_DIR)
    from execution import check_correctness

    unwrapped = _unwrap_solution_for_insert(generated_code, setup_code)
    # Patch common matplotlib API incompatibilities BEFORE running the
    # harness. Some models (Granite, Qwen3.6) emit `plt.set_xticklabels(...)`
    # which doesn't exist in modern matplotlib. We forward-port those
    # calls to `ax.set_xticklabels(...)` so the harness code doesn't
    # AttributeError. See Code-Review_2026-07-12.md §7.7.3.
    patched_code = _patch_matplotlib_compat(unwrapped)
    test_program = setup_code + "\n" + f"code = {_json.dumps(patched_code)}\n" + "test_execution(code)\n"
    if "test_string(" in setup_code:
        test_program += "test_string(code)\n"
    result = check_correctness(test_program, timeout=_TIMEOUT_DS1000)
    if result["passed"]:
        _eval_log("DS1000-Harness: PASSED")
        return 1.0, "OK (DS1000-Harness)"
    # Fallback: if unwrapping did not help, try with original
    if patched_code != generated_code:
        test_program2 = setup_code + "\n" + f"code = {_json.dumps(generated_code)}\n" + "test_execution(code)\n"
        result2 = check_correctness(test_program2, timeout=_TIMEOUT_DS1000)
        if result2["passed"]:
            _eval_log("DS1000-Harness: PASSED (original)")
            return 1.0, "OK (DS1000-Harness)"
        _eval_log(f"DS1000-Harness: FAILED -> {result['result']}")
        return 0.0, f"Generated code failed DS1000 harness: {result['result']}"
    _eval_log(f"DS1000-Harness: FAILED -> {result['result']}")
    return 0.0, f"Generated code failed DS1000 harness: {result['result']}"


def _patch_matplotlib_compat(code: str) -> str:
    """Forward-port deprecated matplotlib pyplot calls to their
    Axes equivalents. Models (Granite, Qwen3.6) emit these old
    forms which AttributeError in matplotlib >= 3.5.

    Currently handled:
      - ``plt.set_xticklabels(...)`` -> ``plt.gca().set_xticklabels(...)``
      - ``plt.set_yticklabels(...)`` -> ``plt.gca().set_yticklabels(...)``
      - ``plt.set_xlabel(...)``    -> ``plt.gca().set_xlabel(...)``
      - ``plt.set_ylabel(...)``    -> ``plt.gca().set_ylabel(...)``
      - ``plt.set_title(...)``     -> ``plt.gca().set_title(...)``

    The functions are rewritten in-place; the original code is
    otherwise unchanged. We use simple regex substitution to avoid
    tokenizing the generated code.
    """
    if "plt." not in code:
        return code
    import re as _re

    # Map old -> new for the most common offenders
    patches = [
        (r"plt\.set_xticklabels\(", "plt.gca().set_xticklabels("),
        (r"plt\.set_yticklabels\(", "plt.gca().set_yticklabels("),
        (r"plt\.set_xlabel\(", "plt.gca().set_xlabel("),
        (r"plt\.set_ylabel\(", "plt.gca().set_ylabel("),
        (r"plt\.set_title\(", "plt.gca().set_title("),
    ]
    out = code
    for pat, repl in patches:
        out = _re.sub(pat, repl, out)
    return out


def evaluate_code(
    generated_code: str, entry_point: str, tests_field: Any, reference_code: str = "", setup_code: str = ""
) -> tuple[float, str]:
    """Score generated code through one of four evaluation modes.

    1. Entry-point triage (CoderEval): fail early when the requested
       function is missing.
    2. DS1000 harness when setup_code defines test_execution.
    3. Namespace comparison: run reference and generated code in the
       sandbox and compare new outputs or changed setup values.
    4. Reference-as-tests or direct test execution in the sandbox.

    Returns (score 0.0-1.0, human-readable detail).
    """
    if not generated_code:
        return 0.0, "No code generated"

    tests = parse_tests_field(tests_field)
    # Entry-Point-Triage: nur beim direkten Tests-Pfad (CoderEval), wo die
    # aufgerufene Funktion auch wirklich benoetigt wird. DS1000-Harness und
    # Namespace-/Bare-Execution verzichten darauf (entry_point dort leer oder
    # die Signatur steckt im setup_code).
    if tests and entry_point and not re.search(r"(?m)^\s*def\s+" + re.escape(entry_point) + r"\s*\(", generated_code):
        return 0.0, f"Entry point '{entry_point}' not found in code"

    # --- DS1000-Harness (test_execution from code_context) ---
    if not tests and setup_code and "test_execution" in setup_code:
        _eval_log("Trying DS1000-Harness ...")
        result = _try_ds1000_harness(generated_code, setup_code)
        if result is not None:
            return result
        _eval_log("Harness not usable -> falling back to namespace comparison")

    # --- Namespace comparison (Reference vs Generated) ---
    if not tests and reference_code and setup_code:
        script = _build_sandbox_script(reference_code, should_capture_state=True, setup_code=setup_code)
        res = _run_sandbox(script)
        if not res["ok"]:
            if res.get("error_phase") == "setup":
                return 0.0, f"Setup error: {res['error']}"
            return 0.0, f"Reference error: {res['error']}"
        setup_state = res.get("setup_state")
        ref_state = res.get("state")
        setup_hashes = res.get("setup_state_hashes")
        ref_hashes = res.get("state_hashes")
        ref_value_keys = res.get("state_value_keys")
        if (
            setup_state is None
            or ref_state is None
            or setup_hashes is None
            or ref_hashes is None
            or ref_value_keys is None
        ):
            return 0.0, "Reference error: namespace snapshots are missing"
        if setup_state.keys() != setup_hashes.keys() or ref_state.keys() != ref_hashes.keys():
            return 0.0, "Reference error: complete namespace hashes are missing"

        script = _build_sandbox_script(generated_code, should_capture_state=True, setup_code=setup_code)
        res = _run_sandbox(script)
        if not res["ok"]:
            return 0.0, f"Code error: {res['error']}"
        gen_state = res.get("state")
        gen_hashes = res.get("state_hashes")
        gen_value_keys = res.get("state_value_keys")
        if gen_state is None or gen_hashes is None or gen_value_keys is None:
            return 0.0, "Code error: namespace snapshot is missing"
        if gen_state.keys() != gen_hashes.keys():
            return 0.0, "Code error: complete namespace hashes are missing"

        # Reference outputs include both new variables and modifications to
        # setup variables. Unchanged inputs must not inflate the score.
        ref_only = {
            k: digest
            for k, digest in ref_hashes.items()
            if k in ref_value_keys and (k not in setup_hashes or digest != setup_hashes[k])
        }

        if not ref_only:
            _eval_log("Namespace comparison: no comparable reference outputs -> 0.0")
            return 0.0, "Namespace: no comparable reference outputs"

        matched = 0
        for k, ref_digest in ref_only.items():
            if k in gen_value_keys and gen_hashes.get(k) == ref_digest:
                matched += 1
        score = matched / len(ref_only)
        _eval_log(f"Namespace comparison: {matched}/{len(ref_only)} correct")
        return score, f"Namespace: {matched}/{len(ref_only)}"

    if not tests and reference_code:
        tests = [reference_code]

    # --- Direct tests ---
    if not tests:
        # Only execute code, no tests
        combined = ""
        if setup_code:
            combined += setup_code + "\n"
        combined += generated_code
        ok, err = exec_sandboxed(combined)
        if not ok:
            return 0.0, f"Code error: {err}"
        return 1.0, "OK (no tests)"

    # With tests: bundle everything into one sandbox run
    combined_code = ""
    if setup_code:
        combined_code += setup_code + "\n"
    combined_code += generated_code

    script = _build_sandbox_script(combined_code, tests=tests)
    res = _run_sandbox(script)
    if not res["ok"]:
        return 0.0, f"Code error: {res['error']}"

    passed = res.get("passed", 0)
    total = res.get("total", 0)
    _eval_log(f"Direct tests: {passed}/{total} passed")
    return passed / total if total > 0 else 1.0, f"Tests: {passed}/{total}"


def _get_model_config(
    model_identifier: str | None, benchmark_category: str = "coding", is_thinking_enabled: bool = False
) -> ModelConfig:
    """Get merged config via benchmark_config.get_model_config()."""
    return get_model_config(
        model_identifier or "", category=benchmark_category, is_thinking_enabled=is_thinking_enabled
    )


# ── Benchmark-Name → Kategorie-Mapping (Custom-Pipeline) ──
# DS1000 und CoderEval sind beide Coding-Benchmarks.
BENCHMARK_CATEGORY_MAP = {
    "DS1000": "coding",
    "CoderEval": "coding",
}


def get_benchmark_category(benchmark_name: str) -> str:
    """Map a benchmark name to its pipeline category (default: "coding")."""
    return BENCHMARK_CATEGORY_MAP.get(benchmark_name, "coding")


def run_task(
    task: dict[str, Any],
    task_type: str,
    model_identifier: str | None = None,
    api_model: str | None = None,
    model_config: ModelConfig | None = None,
    benchmark_category: str = "coding",
    native_model_identifier: str | None = None,
) -> TaskResult:
    """Run a single benchmark task end-to-end and return the TaskResult.

    Builds the generation parameters from the merged model config,
    applies Qwen system-message embedding when required, dispatches to
    the codereval or data_science prompt+eval pipeline, and returns a
    zero-filled error result for unknown task types.
    """
    prompt = task["prompt"]
    if model_config is None:
        model_config = _get_model_config(
            model_identifier, benchmark_category=benchmark_category, is_thinking_enabled=IS_THINKING_MODE
        )

    generation_parameters = {
        "model_identifier": api_model or model_identifier,
        "native_model_identifier": native_model_identifier or model_identifier,
        "temperature": model_config.get("temperature", 0.0),
        "top_p": model_config.get("top_p", 1.0),
        "top_k": model_config.get("top_k"),
        "min_p": model_config.get("min_p"),
        "presence_penalty": model_config.get("presence_penalty"),
        "repetition_penalty": model_config.get("repetition_penalty"),
        "is_thinking_enabled": model_config.get("enable_thinking"),
        "reasoning_effort": model_config.get("reasoning_effort"),
        "reasoning_template_kwargs": reasoning_request_kwargs(dict(model_config)),
        "max_thinking_tokens": model_config.get("max_thinking_tokens"),
        "stop": model_config.get("stop", STOP_TOKENS_CODING),
        "max_tokens": int(model_config.get("max_tokens", MAX_TOKENS_GENERAL)),
        "seed": model_config.get("seed"),
    }
    runtime = model_config.get("_benchmark_runtime", {})
    if isinstance(runtime, dict):
        if isinstance(runtime.get("max_tokens"), int) and runtime["max_tokens"] > 0:
            generation_parameters["max_tokens"] = runtime["max_tokens"]
        if isinstance(runtime.get("max_thinking_tokens"), int) and runtime["max_thinking_tokens"] > 0:
            generation_parameters["max_thinking_tokens"] = runtime["max_thinking_tokens"]
        generation_parameters["is_streaming"] = bool(runtime.get("streaming", True))
        structured_policy = runtime.get("structured_output")
    else:
        generation_parameters["is_streaming"] = True
        structured_policy = None

    no_system_msg = model_config.get("no_system_msg", False)
    # GLM-4.7's native DeepSeek2 template already separates forced thinking
    # from the final channel. Adding the generic thinking suffix here makes
    # that model repeat the prompt or emit reasoning only. Structured Output,
    # when needed, is supplied explicitly at request level. GLM-4.6V (glm4
    # architecture) does not match this family and keeps the existing prompt
    # policy.
    registry_thinking_model = _model_supports_reasoning(model_identifier or "") is True
    code_only = (
        bool(model_config.get("enable_thinking")) or registry_thinking_model
    ) and structured_policy != "native_channels"
    if isinstance(runtime, dict) and runtime.get("prompt_suffix") == "none":
        code_only = False

    # Qwen3.5 compatibility: embed system message in user prompt
    if no_system_msg and IS_QWEN_PROMPT_MODE:
        qwen_prefix = "You are Qwen, a helpful AI assistant created by Alibaba Cloud. You are a coding expert. "
        prompt = qwen_prefix + prompt

    if task_type == "codereval":
        entry_point = task.get("entry_point", "")
        tests_field = task.get("tests", [])
        setup_code = task.get("setup_code", "")
        full_prompt = _make_codereval_prompt(prompt, entry_point, code_only=code_only)
        result = _call_and_evaluate(
            full_prompt,
            generation_parameters,
            model_identifier,
            entry_point,
            tests_field,
            "",
            setup_code,
            structured_policy=structured_policy,
        )
        return result

    elif task_type == "data_science":
        entry_point = task.get("entry_point", "")
        tests_field = task.get("tests", [])
        reference_code = task.get("reference_code", "")
        full_prompt = _make_datascience_prompt(prompt, entry_point, code_only=code_only)
        setup_code = _extract_setup_code(task, prompt, reference_code)
        result = _call_and_evaluate(
            full_prompt,
            generation_parameters,
            model_identifier,
            entry_point,
            tests_field,
            reference_code,
            setup_code,
            structured_policy=structured_policy,
        )
        try:
            import matplotlib.pyplot as _plt

            _plt.close("all")
        except (ImportError, AttributeError, RuntimeError):
            pass
        return result

    return {
        "response": None,
        "extracted_code": "",
        "score": 0.0,
        "score_detail": f"Unknown task_type: {task_type}",
        "latency": 0.0,
        "tokens_in": 0,
        "tokens_out": 0,
        "tokens_per_sec": 0,
        "thinking_tokens": 0,
        "truncated": False,
        "output_status": "empty",
        "entry_point_found": None,
    }


# Thinking-Modelle (enable_thinking=True) neigen dazu, statt Code eine
# Erklaerung auszugeben ("No code generated" - beobachtet 2026-07-31 bei
# DeepSeek R1 Distill Qwen 14B). Die Haertung steckt jetzt in EINER
# Formatregel: genau ein Python-Codeblock, nichts ausserhalb. Der frueher
# getrennte Thinking-Zusatz ("You may reason during your thinking phase...")
# erzeugte eine zweite, konkurrierende Ausgabeform ("nur Code" plus
# spaeter "nur Code in einem Block") und damit Mehrdeutigkeit.
#
# Rewrite-Vorgabe aus dem Review vom 19.10.2026: eine klare Formatregel, der
# tatsaechliche Einfuegepunkt des Tasks und die erwartete Aufgabenform.
_CODE_OUTPUT_RULE = (
    "Return exactly one Python code block containing the complete solution. "
    "Put no explanation or other text outside the block."
)


def _make_codereval_prompt(prompt: str, entry_point: str, code_only: bool = False) -> str:
    """Build the CoderEval instruction: function completion with one output rule.

    ``code_only`` keeps the single-format contract explicit for thinking
    models; the wording itself no longer changes, because a second rule would
    contradict the first one.
    """
    parts = [
        "Complete the Python function below.",
        "Return exactly one Python code block containing the complete function, "
        "including its required signature. Put no explanation or other text outside "
        "the block. Preserve the task's required interface and use the provided "
        "context and tests as constraints.",
    ]
    if entry_point:
        parts.append(f"Required function name: {entry_point}")
    parts.append("Task:")
    parts.append(prompt)
    return "\n\n".join(parts)


def _make_datascience_prompt(prompt: str, entry_point: str, code_only: bool = False) -> str:
    """Build the DS1000-style instruction: complete the code with one output rule.

    The task decides whether a function is expected. The instruction therefore
    only names ``entry_point`` as a requirement when the task actually asks for
    that function; otherwise the solution may be statements or variables.
    """
    parts = [
        "Solve the task using the supplied code context.",
        "Return exactly one Python code block containing only the missing solution "
        "code. Put no explanation outside the block. Reuse the provided imports, "
        "setup, and variables; do not repeat them. Produce the outputs and interface "
        "requested by the task.",
    ]
    if entry_point:
        parts.append(
            f"Define `{entry_point}` only when the task's expected interface requires "
            "that function; otherwise return the statements or variables the task requests."
        )
    parts.append("Task:")
    parts.append(prompt)
    return "\n\n".join(parts)


def _extract_setup_code(task: dict[str, Any], prompt: str, reference_code: str) -> str:
    """Assemble the setup/execution context for a data-science task.

    Starts from the task's code_context, appends <code> blocks found
    before the SOLUTION marker in the prompt, and prepends the
    matplotlib Agg preamble when the task uses plotting libraries.
    """
    setup_code_value = task.get("code_context", "")
    setup_code = setup_code_value if isinstance(setup_code_value, str) else ""
    for marker in ("# SOLUTION START", "BEGIN SOLUTION\n<code>"):
        idx = prompt.find(marker)
        if idx >= 0:
            prefix = prompt[:idx]
            code_blocks = re.findall(r"<code>(.*?)</code>", prefix, re.DOTALL)
            if code_blocks:
                setup_code += "\n" + "\n".join(code_blocks)
            else:
                setup_code += "\n" + prefix.strip()
            break
    setup_code = setup_code.strip()
    agg_needed = any(kw in (setup_code + reference_code) for kw in ("matplotlib", "plt.", "seaborn"))
    if agg_needed:
        agg_setup = "import matplotlib\nmatplotlib.use('Agg')\nimport matplotlib.pyplot as plt\nplt.ioff()\n"
        setup_code = agg_setup + setup_code
    return setup_code


def _is_prompt_echo(response: str, prompt: str, *, min_prefix_chars: int = 120) -> bool:
    """Detect a completion that starts by reproducing the submitted prompt."""
    normalized_prompt = re.sub(r"\s+", " ", prompt).strip()
    normalized_response = re.sub(r"\s+", " ", response).strip()
    if len(normalized_prompt) < min_prefix_chars or len(normalized_response) < min_prefix_chars:
        return False
    return normalized_response.startswith(normalized_prompt[:min_prefix_chars])


def _call_and_evaluate(
    full_prompt: str,
    generation_parameters: dict[str, Any],
    model_identifier: str | None,
    entry_point: str,
    tests_field: list[str],
    reference_code: str,
    setup_code: str,
    structured_policy: Any = None,
) -> TaskResult:
    """Generate an answer, extract code, classify output and evaluate it.

    Wires generate_answer -> extract_code/classify_output -> evaluate_code
    into a complete TaskResult dict, or an error result when generation
    returned nothing.
    """
    is_glm_47 = _is_glm_47_model(model_identifier)
    structured = _can_use_structured_output(model_identifier)
    if isinstance(structured_policy, bool):
        structured = structured_policy and HAS_STRUCTURED_OUTPUT
    elif get_provider_name() == "llama_cpp" or is_glm_47:
        # Direct llama.cpp and GLM-4.7 require explicit request-level opt-in.
        # Other LM Studio models retain the established strict-schema fallback.
        structured = False
    if (
        get_provider_name() == "llama_cpp"
        and os.environ.get("LLAMA_CPP_REASONING_FORMAT", "auto").strip().lower() == "none"
    ):
        structured = False
    gcfg = GenerationConfig(
        prompt=full_prompt,
        **generation_parameters,
        response_format=_structured_output_format(structured_policy) if structured else None,
    )
    response, latency, t_in, t_out, tps, think_tok, truncated, err_type, err_detail = generate_answer(gcfg)
    if response is None:
        return {
            "response": None,
            "extracted_code": "",
            "score": 0.0,
            "score_detail": f"Timeout/API error ({latency:.1f}s)",
            "latency": latency,
            "tokens_in": t_in,
            "tokens_out": t_out,
            "tokens_per_sec": tps,
            "thinking_tokens": think_tok,
            "extraction_method": "none",
            "fence_count": 0,
            "fence_index": None,
            "truncated": truncated,
            "output_status": "empty",
            "entry_point_found": None,
            "error_type": err_type,
            "error_detail": err_detail,
        }
    if not response and think_tok:
        detail = "No final answer content; the model emitted only a reasoning channel"
        if err_detail:
            detail += f"; {err_detail}"
        return {
            "response": response,
            "extracted_code": "",
            "score": 0.0,
            "score_detail": detail,
            "latency": latency,
            "tokens_in": t_in,
            "tokens_out": t_out,
            "tokens_per_sec": tps,
            "thinking_tokens": think_tok,
            "extraction_method": "none",
            "fence_count": 0,
            "fence_index": None,
            "truncated": truncated,
            "output_status": "thinking_only",
            "entry_point_found": None,
        }
    if response and _is_prompt_echo(response, full_prompt):
        return {
            "response": response,
            "extracted_code": "",
            "score": 0.0,
            "score_detail": "Model echoed the task prompt; no solution code could be extracted",
            "latency": latency,
            "tokens_in": t_in,
            "tokens_out": t_out,
            "tokens_per_sec": tps,
            "thinking_tokens": think_tok,
            "extraction_method": "none",
            "fence_count": 0,
            "fence_index": None,
            "truncated": truncated,
            "output_status": "prompt_echo",
            "entry_point_found": None,
        }
    is_structured = structured
    if response:
        code, extraction_method, fence_count, fence_index = _extract_code_with_provenance(
            response, is_structured=is_structured
        )
    else:
        code, extraction_method, fence_count, fence_index = "", "none", 0, None
    struct = classify_output(code, response or "", is_structured, entry_point)
    score, detail = evaluate_code(code, entry_point, tests_field, reference_code, setup_code=setup_code)
    if err_type is None and err_detail:
        detail += f" [{err_detail}]"
    return {
        "response": response,
        "extracted_code": code,
        "output_status": struct["output_status"],
        "entry_point_found": struct["entry_point_found"],
        "score": score,
        "score_detail": detail,
        "latency": latency,
        "tokens_in": t_in,
        "tokens_out": t_out,
        "tokens_per_sec": tps,
        "thinking_tokens": think_tok,
        "extraction_method": extraction_method,
        "fence_count": fence_count,
        "fence_index": fence_index,
        "truncated": truncated,
    }


def get_task_type(benchmark_file: str) -> str:
    """Map a benchmark JSONL filename to its task type ("data_science" | "codereval")."""
    mapping = {
        "data_science.jsonl": "data_science",
        "codereval_selfcontained.jsonl": "codereval",
    }
    return mapping.get(benchmark_file, "unknown")


class _TaskProgress:
    """Thread-safe single-line progress bar (Punkt 2a).

    Ersetzt die frueheren Per-Task-Ausgaben ([i/n] preview, Score-Zeilen):
    Auf dem Bildschirm laeuft nur dieser Balken, Details gehen in die CSV.
    """

    def __init__(self, total: int, enabled: bool = True) -> None:
        self.total = total
        self.enabled = enabled
        self.done = 0
        self._lock = threading.Lock()
        self._last_len = 0

    def step(self) -> None:
        with self._lock:
            self.done += 1
            if not self.enabled:
                return
            done, total = self.done, self.total
            bar_w = min(total, 50)
            filled = int(bar_w * done / total) if total > 0 else 0
            bar = "#" * filled + "." * (bar_w - filled)
            line = f"  Progress: [{bar}] {done}/{total}"
            pad = " " * max(0, self._last_len - len(line))
            print(f"\r{line}{pad}", end="", flush=True)
            self._last_len = len(line)
            if done >= total:
                print()


def benchmark_model(
    model_info: Any,
    tasks: list[dict[str, Any]],
    task_type: str,
    benchmark_name: str,
    monitor: Monitor,
    is_quiet_mode: bool = False,
    num_parallel: int = 1,
) -> tuple[list[dict[str, Any]], float | None, float, float, dict[str, Any]]:
    """Run all tasks of one benchmark against one model.

    Iterates the tasks with retries on API errors (Channel-Error markers
    are printed for the launcher), records resource peaks via the monitor
    thread and MetricsCollector, prints per-task progress, and returns
    (task_results, avg_score, avg_latency, avg_tps, collector_summary).
    "Average score: XX%" is always printed so the launcher can parse it.

    num_parallel > 1: tasks run in a ThreadPoolExecutor so LM Studio can
    serve them on multiple slots simultaneously (verified: MoE/MTP models
    load with n_slots=4, see Server-Log 04.08.2026). Result order is
    preserved; the monitor samples one peak window over the whole batch
    (per-task peaks are meaningless with overlapping requests).
    """
    is_dict = isinstance(model_info, dict)
    display_name = model_info["display"] if is_dict else model_info
    model_identifier = model_info.get("registry_key", model_info["key"]) if is_dict else model_info
    # Prefer exact API ID, fall back to model_identifier
    api_model = model_info.get("_api_model") if is_dict else model_identifier
    benchmark_category = get_benchmark_category(benchmark_name)
    model_config = _get_model_config(
        model_identifier, benchmark_category=benchmark_category, is_thinking_enabled=IS_THINKING_MODE
    )
    print(f"\n  Benchmark: {benchmark_name} ({benchmark_category})")
    print(f"  Model:     {display_name}")
    print(f"  Tasks:     {len(tasks)}")
    if num_parallel > 1:
        print(f"  Parallel:  {num_parallel} Worker (LM Studio Multi-Slot)")
    # Effektive Generations-Parameter anzeigen (Punkt 1): Quelle ist die
    # Registry-Sampling sowie Kategorie- bzw. Thinking-Fallback.
    _cfg_src = model_config.get("_source", "?")
    print(
        f"  Config:    temp={model_config.get('temperature')}, "
        f"top_p={model_config.get('top_p')}, "
        f"top_k={model_config.get('top_k')}, "
        f"min_p={model_config.get('min_p')}, "
        f"max_tokens={model_config.get('max_tokens')}, "
        f"thinking={model_config.get('enable_thinking')} (Quelle: {_cfg_src})"
    )
    collector = MetricsCollector()
    collector.start()
    results = []

    def _safe(text: str) -> str:
        """Sanitize a string for safe output (lossy UTF-8 round-trip)."""
        return str(text).encode("utf-8", errors="replace").decode("utf-8")

    n_tasks = len(tasks)
    native_identifier = model_identifier
    # Fortschrittsbalken statt Per-Task-Ausgabe (Punkt 2a): Details gehoeren
    # in die CSV (write_per_task_csv); auf dem Bildschirm reicht der Balken.
    _progress = _TaskProgress(total=n_tasks, enabled=not is_quiet_mode)

    def _run_single(task: dict[str, Any], i: int) -> dict[str, Any]:
        """Run one task with retries; returns the raw result dict.

        May execute in a worker thread (num_parallel > 1), so it must not
        touch monitor/collector state.
        """
        try:
            result = None
            for attempt in range(1, MAX_RETRIES + 1):
                try:
                    result = run_task(
                        task,
                        task_type,
                        model_identifier=model_identifier,
                        api_model=api_model,
                        model_config=model_config,
                        native_model_identifier=native_identifier,
                    )
                    if result is not None and result.get("error_type") is None:
                        break
                    if result is not None and result.get("error_type") in TERMINAL_GENERATION_ERRORS:
                        # A terminal generation limit must not start the same
                        # expensive reasoning request again at the task layer.
                        break
                    if result is not None and result.get("error_type"):
                        err_detail = str(result.get("error_detail", "?"))
                        # Detect LM Studio Channel-Error (structured-output + lazy-grammar
                        # conflict, see Server-Log 12.07.2026 L58671/L94468). Print a
                        # marker the launcher can detect to trigger a retry with
                        # --no-structured-output.
                        if "Cannot combine structured output" in err_detail or "Channel Error" in err_detail:
                            print(f"  [CHANNEL-ERROR] {err_detail}")
                        if attempt < MAX_RETRIES:
                            warn(f"API error (Attempt {attempt}/{MAX_RETRIES}): {err_detail}")
                            time.sleep(2**attempt)
                except (requests.exceptions.RequestException, ConnectionError, TimeoutError) as e:
                    if attempt < MAX_RETRIES:
                        warn(f"Exception (Attempt {attempt}/{MAX_RETRIES}): {e}")
                        time.sleep(2**attempt)
                    else:
                        error(f"Task failed ({type(e).__name__}: {e})")
                        result = {
                            "score": 0.0,
                            "score_detail": f"Error: {e}",
                            "latency": 0.0,
                            "tokens_in": 0,
                            "tokens_out": 0,
                            "tokens_per_sec": 0,
                            "thinking_tokens": 0,
                            "truncated": False,
                            "thinking_anteil": 0,
                            "output_status": "empty",
                            "entry_point_found": None,
                            "response": None,
                        }
                except Exception as e:
                    # Keep unexpected task failures observable in the per-task CSV.
                    # Letting them escape from a pool worker discards all results
                    # from the benchmark and makes the failure look like no data.
                    detail = "".join(traceback.format_exception(type(e), e, e.__traceback__, limit=12))
                    error(f"Unexpected task failure ({type(e).__name__}: {e})")
                    result = {
                        "score": 0.0,
                        "score_detail": f"Unexpected exception: {type(e).__name__}: {e}",
                        "error_type": "unexpected_exception",
                        "error_detail": detail[-8000:],
                        "latency": 0.0,
                        "tokens_in": 0,
                        "tokens_out": 0,
                        "tokens_per_sec": 0,
                        "thinking_tokens": 0,
                        "truncated": False,
                        "thinking_anteil": 0,
                        "output_status": "empty",
                        "entry_point_found": None,
                        "response": None,
                    }
                    break
            if result is None:
                result = {
                    "score": 0.0,
                    "score_detail": "Task returned no result",
                    "error_type": "empty_result",
                    "error_detail": "run_task returned None after retries",
                    "latency": 0.0,
                    "tokens_in": 0,
                    "tokens_out": 0,
                    "tokens_per_sec": 0,
                    "thinking_tokens": 0,
                    "truncated": False,
                    "thinking_anteil": 0,
                    "output_status": "empty",
                    "entry_point_found": None,
                    "response": None,
                }
            return result
        finally:
            _progress.step()

    def _finalize(
        result: dict[str, Any], i: int, peak: dict[str, float], before: dict[str, float], after: dict[str, float]
    ) -> None:
        """Attach index/prompt/resource metrics to one result (CSV-Details, Punkt 2a).

        Per-Task-Ausgabe auf dem Bildschirm ist entfernt; die Details (Score,
        Latenz, Ressourcen) landen in der Per-Task-CSV (write_per_task_csv).
        """
        result["task_index"] = i
        result["task_prompt"] = tasks[i - 1]["prompt"]
        for k in ("cpu", "ram", "gpu", "vram"):
            result[f"{k}_before"] = before[k]
            result[f"{k}_during"] = peak.get(k, after[k])
            result[f"{k}_after"] = after[k]
        tok_out = result.get("tokens_out", 0)
        think_tok = result.get("thinking_tokens", 0)
        result["thinking_anteil"] = (think_tok / tok_out * 100) if tok_out > 0 else 0
        results.append(result)

    if num_parallel > 1:
        from concurrent.futures import ThreadPoolExecutor

        before = monitor.get_snapshot()
        monitor.start_sampling()
        with ThreadPoolExecutor(max_workers=num_parallel, thread_name_prefix="bm-task") as pool:
            raw_results = list(pool.map(_run_single, tasks, range(1, n_tasks + 1)))
        peak = monitor.stop_sampling()
        after = monitor.get_snapshot()
        for i, result in enumerate(raw_results, 1):
            collector.maybe_sample()
            _finalize(result, i, peak, before, after)
    else:
        for i, task in enumerate(tasks, 1):
            collector.maybe_sample()
            before = monitor.get_snapshot()
            monitor.start_sampling()
            result = _run_single(task, i)
            peak = monitor.stop_sampling()
            after = monitor.get_snapshot()
            _finalize(result, i, peak, before, after)
    collector.stop()
    collector_summary = collector.get_summary()
    avg_lat = sum(r["latency"] for r in results) / len(results) if results else 0
    avg_tps = sum(r["tokens_per_sec"] for r in results) / len(results) if results else 0
    think_toks = [r.get("thinking_tokens", 0) for r in results]
    tok_outs = [r.get("tokens_out", 0) for r in results]
    sum_think = sum(think_toks)
    sum_out = sum(tok_outs)
    think_ratio = (sum_think / sum_out * 100) if sum_out > 0 else 0
    trunc_n = sum(1 for r in results if r.get("truncated"))
    trunc_ratio = (trunc_n / len(results) * 100) if results else 0
    scores = [r["score"] for r in results if r["score"] is not None]
    avg_score = sum(scores) / len(scores) if scores else None
    # Always print average score for the launcher to parse, even in
    # non-interactive mode (quiet=True). The launcher's regex needs
    # "Average score: XX%" in stdout.
    if avg_score is not None:
        print(f"  Average score: {avg_score:.1%}")
    if not is_quiet_mode:
        print(f"\n  --- Result {benchmark_name} / {model_identifier} ---")
        print(f"  Average latency: {avg_lat:.1f}s")
        print(f"  Average tokens/s: {avg_tps:.1f}")
        print(f"  \u2248{think_ratio:.0f}% Thinking ratio ({sum_think}/{sum_out} tokens)")
        print(f"  Truncated: {trunc_n}/{len(results)} ({trunc_ratio:.0f}%)")
    # System metrics: from per-task peak values (monitor thread, ~5Hz during inference)
    # instead of MetricsCollector (only every 10s over entire run including idle)
    _ram_total_gb = psutil.virtual_memory().total / (1073741824)

    def _peak_avg_max(key: str, min_val: float = 0) -> tuple[float | None, float | None]:
        """Average and max of a per-task resource metric above ``min_val``."""
        vals = [value for r in results if isinstance(value := r.get(key), (int, float)) and value > min_val]
        if not vals:
            return None, None
        return sum(vals) / len(vals), max(vals)

    _cpu_avg, _cpu_max = _peak_avg_max("cpu_during")
    _gpu_avg, _gpu_max = _peak_avg_max("gpu_during")
    _ram_vals = [value for r in results if isinstance(value := r.get("ram_during"), (int, float)) and value > 0]
    _ram_avg_pct = (sum(_ram_vals) / len(_ram_vals) / _ram_total_gb * 100) if _ram_vals and _ram_total_gb > 0 else None
    _ram_max_pct = (max(_ram_vals) / _ram_total_gb * 100) if _ram_vals and _ram_total_gb > 0 else None
    _vram_avg, _vram_max = _peak_avg_max("vram_during")
    _gpu_temp_max = collector_summary.get("gpu_temp_max")
    for r in results:
        r["CPU_avg"] = _cpu_avg
        r["CPU_max"] = _cpu_max
        r["GPU_avg"] = _gpu_avg
        r["GPU_max"] = _gpu_max
        r["RAM_avg"] = _ram_avg_pct
        r["RAM_max"] = _ram_max_pct
        r["VRAM_GB"] = _vram_avg or _vram_max
        r["GPU_Temp_max"] = _gpu_temp_max
    return results, avg_score, avg_lat, avg_tps, collector_summary


# NOTE: Legacy-Aliase (save_csv, save_model_summary) wurden am
# 12.07.2026 entfernt (Code-Review_2026-07-12.md §3.1 D5).
# Direkt csv_writer.write_per_task_csv / write_per_model_csv nutzen.


def _safe_float(value: Any) -> float | None:
    """Convert value to float, returning None for missing/non-numeric inputs.

    Code-Review 2026-07-18 §5.2: replaces 4x repeated
    `try: x.append(float(...)) except (ValueError, TypeError, AttributeError): pass`
    blocks in parse_resource_avgs().
    """
    try:
        return float(value)
    except (ValueError, TypeError, AttributeError):
        return None


def parse_resource_avgs(
    task_results: list[dict[str, Any]],
) -> tuple[float | None, float | None, float | None, float | None]:
    """Average CPU/RAM/GPU/VRAM "during" values across task results.

    Non-numeric or missing values are ignored (via _safe_float); returns
    (cpu, ram, gpu, vram) with None for metrics without samples.
    """
    cpu: list[float] = []
    ram: list[float] = []
    gpu: list[float] = []
    vram: list[float] = []
    for t in task_results:
        for buf, key in ((cpu, "cpu_during"), (ram, "ram_during"), (gpu, "gpu_during"), (vram, "vram_during")):
            v = _safe_float(t.get(key, 0))
            if v is not None:
                buf.append(v)
    return (
        sum(cpu) / len(cpu) if cpu else None,
        sum(ram) / len(ram) if ram else None,
        sum(gpu) / len(gpu) if gpu else None,
        sum(vram) / len(vram) if vram else None,
    )


def select_benchmark() -> list[dict[str, Any]]:
    """Interactive benchmark picker (interactive mode only).

    Prompts until a valid choice is entered; "a" returns all benchmarks,
    "q" exits. Selection syntax is parsed by parse_selection().
    """
    print("\n" + "=" * 60)
    print("  Benchmark selection")
    print("=" * 60)
    for b in BENCHMARKS:
        print(f"  [{b['key']}] {b['name']}")
    print("  [a] All benchmarks sequentially")
    print("  [q] Quit")
    while True:
        choice = input("\n  Your choice: ").strip().lower()
        if choice == "q":
            sys.exit(0)
        if choice == "a":
            return BENCHMARKS
        indices = parse_selection(choice, len(BENCHMARKS))
        if indices is not None:
            result = [BENCHMARKS[i] for i in indices]
            names = ", ".join(b["name"] for b in result)
            print(f"  -> {names}")
            return result
        print("  Invalid input.")


def select_models(available_models: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Interactive model picker (interactive mode only).

    Lists the pre-filtered available models and returns the chosen ones
    ("a" = all). Exits when no models are available.
    """
    # Code-Review 2026-07-18 §4.1: EXCLUDE_KEYWORDS filtering is already
    # applied by get_available_models(); doing it again here is
    # redundant and drift-prone.
    filtered = available_models
    if not filtered:
        warn("No models found in LM Studio.")
        sys.exit(1)
    print("\n" + "-" * 50)
    print("  Available models:")
    for i, m in enumerate(filtered, 1):
        label = m["display"]
        if m.get("params"):
            label += f" ({m['params']})"
        if m.get("publisher"):
            label += f" - {m['publisher']}"
        print(f"  [{i}] {label}")
    print("  [a] Test all models")
    while True:
        choice = input("  Your choice: ").strip().lower()
        if choice == "a":
            return filtered
        indices = parse_selection(choice, len(filtered))
        if indices is not None:
            return [filtered[i] for i in indices]
        print("  Invalid input.")


def _parse_args() -> tuple[Any, int]:
    """Parse CLI arguments, apply module-global flags, seed RNG, print banner.

    Returns (args, seed). The globals IS_QWEN_PROMPT_MODE, IS_THINKING_MODE,
    HAS_STRUCTURED_OUTPUT and KEEP_RESPONSE are set from the parsed flags.
    """
    try:
        import sys as _sys

        reconfigure_stdout = getattr(_sys.stdout, "reconfigure", None)
        if callable(reconfigure_stdout):
            reconfigure_stdout(encoding="utf-8")
    except (AttributeError, OSError):
        # Python <3.7 or non-reconfigurable stdout (subprocess without TTY)
        pass
    import argparse as _ap

    _parser = _ap.ArgumentParser(description="Benchmark tool v13 (DS1000 + CoderEval)")
    _parser.add_argument(
        "--sample-size", type=int, default=SAMPLE_SIZE, help=f"Sample size per benchmark (default: {SAMPLE_SIZE})"
    )
    _parser.add_argument(
        "--non-interactive", action="store_true", help="Skip interactive selection, run all benchmarks + models"
    )
    _parser.add_argument("--model-key", type=str, default=None, help="Model key for non-interactive mode")
    _parser.add_argument("--benchmark", type=str, default=None, help="Run only this benchmark (e.g. DS1000, CoderEval)")
    _parser.add_argument("--api-model", type=str, default=None, help="Exact model ID for API calls (from lms ps)")
    _parser.add_argument(
        "--qwen-prompt", action="store_true", help="Qwen3.5 compatibility: system-less prompt embedding"
    )
    _parser.add_argument("--thinking", action="store_true", help="Enable thinking mode for reasoning models")
    _parser.add_argument("--seed", type=int, default=None, help="Random seed for reproducible task selection")
    _parser.add_argument(
        "--selected-task-ids",
        type=str,
        default=None,
        help="JSON array of exact task IDs supplied by a comparison manifest",
    )
    _parser.add_argument(
        "--no-structured-output",
        action="store_true",
        help="Disable structured JSON output (fallback to regex code extraction)",
    )
    _parser.add_argument(
        "--keep-response",
        action="store_true",
        help="Write full LLM response to per-task CSVs (default: truncated to 200 chars)",
    )
    _args, _ = _parser.parse_known_args()
    if _args.selected_task_ids is not None:
        try:
            _args.selected_task_ids = json.loads(_args.selected_task_ids)
        except json.JSONDecodeError as exc:
            raise ValueError("--selected-task-ids must be a JSON array") from exc
        if (
            not isinstance(_args.selected_task_ids, list)
            or not _args.selected_task_ids
            or any(not isinstance(value, str) or not value for value in _args.selected_task_ids)
        ):
            raise ValueError("--selected-task-ids must be a non-empty JSON array of strings")
    global IS_QWEN_PROMPT_MODE, IS_THINKING_MODE, HAS_STRUCTURED_OUTPUT, KEEP_RESPONSE
    IS_QWEN_PROMPT_MODE = _args.qwen_prompt
    IS_THINKING_MODE = _args.thinking
    HAS_STRUCTURED_OUTPUT = not _args.no_structured_output
    KEEP_RESPONSE = _args.keep_response
    if _args.seed is not None:
        _seed = _args.seed
    else:
        random.seed()
        _seed = random.randrange(2**32)
    random.seed(_seed)

    print(f"  Random-Seed: {_seed}")
    print("  LM Studio Benchmark Tool v13 (DS1000 + CoderEval)")
    print(f"  Subsampling: {_args.sample_size} tasks per benchmark")
    print(f"  Python: {sys.version.split()[0]} ({sys.executable})")
    print()
    return _args, _seed


def _verify_environment() -> Monitor:
    """Create the resource Monitor and verify API reachability + DS1000 deps."""
    monitor = Monitor()
    if not is_api_available():
        error(f"Provider API not reachable: {get_api_base()}")
        sys.exit(1)
    ok(f"Provider API: {get_api_base()}")

    # Check DS1000 dependencies
    ds_deps = ["numpy", "pandas", "matplotlib", "seaborn"]
    missing = []
    for pkg in ds_deps:
        try:
            __import__(pkg)
        except ImportError:
            missing.append(pkg)
    if missing:
        warn(f"DS1000 requires: {', '.join(missing)}")
        print("       Install missing packages with:")
        print(f"       pip install {' '.join(missing)}")
        print()
    return monitor


def _resolve_benchmarks(args: Any) -> list[dict[str, Any]]:
    """Resolve the benchmark list for non-interactive mode (with --benchmark override)."""
    benchmarks = BENCHMARKS
    if args.benchmark:
        benchmarks = [b for b in benchmarks if b["name"].lower() == args.benchmark.lower()]
        if not benchmarks:
            error(f"Benchmark '{args.benchmark}' not found. Possible: {', '.join(b['name'] for b in BENCHMARKS)}")
            sys.exit(1)
    return benchmarks


def _resolve_models(args: Any) -> list[dict[str, Any]]:
    """Resolve exactly one model when a key is supplied; reject ambiguous aliases."""
    available = get_available_models(exclude_keywords=EXCLUDE_KEYWORDS)
    if args.model_key:
        target = args.model_key.strip()
        target_folded = target.casefold()
        # Prefer a full Registry identity. A plain LMS model key can be shared
        # by multiple concrete variants and is therefore not sufficient to
        # select one model.
        registry_exact = [
            model for model in available if str(model.get("registry_key", "")).casefold() == target_folded
        ]
        if len(registry_exact) == 1:
            return registry_exact
        if len(registry_exact) > 1:
            error(f"Model key '{target}' matches multiple Registry entries; selection is ambiguous.")
            sys.exit(1)

        key_exact = [model for model in available if str(model.get("key", "")).casefold() == target_folded]
        if len(key_exact) == 1:
            return key_exact
        if len(key_exact) > 1:
            error(
                f"Model key '{target}' identifies multiple variants; select a full publisher/model@quant Registry key."
            )
            sys.exit(1)

        from model_identity import UniqueMatch, resolve_registry_match

        keys = {str(model.get("registry_key") or model.get("key") or "") for model in available}
        match = resolve_registry_match(target, sorted(keys))
        models = [
            model
            for model in available
            if isinstance(match, UniqueMatch) and str(model.get("registry_key") or model.get("key") or "") == match.key
        ]
        if not models:
            error(f"Model '{args.model_key}' not found.")
            sys.exit(1)
        if len(models) > 1:
            error(
                f"Model key '{target}' matches multiple concrete variants; "
                "select a full publisher/model@quant Registry key."
            )
            sys.exit(1)
    else:
        models = available
    return models


def _run_model_loop(
    models: list[dict[str, Any]], benchmarks: list[dict[str, Any]], monitor: Monitor, args: Any
) -> list[dict[str, Any]]:
    """Run every model against every benchmark; return the summary rows.

    Skips models without a registry reasoning entry, filters broken DS1000
    tasks, subsamples per group, writes per-task and per-model CSVs via
    csv_writer, and collects per-model metric summaries.
    """
    sample_size = args.sample_size
    non_interactive = args.non_interactive
    api_model_override = args.api_model
    summary = []
    for _, model_info in enumerate(models, 1):
        model_identifier = model_info.get("registry_key", model_info["key"])
        model_display = model_info["display"]
        # Reasoning-Registry-Prüfung - ohne Eintrag überspringen
        r = _model_supports_reasoning(model_identifier)
        if r is None:
            error(
                f"{model_display}: reasoning nicht in Registry - `python registry_tool.py sync` ausführen. Überspringe."
            )
            continue
        # Take exact API ID from parent (if set)
        if api_model_override:
            model_info["_api_model"] = api_model_override
        model_results = []
        avg_l: float | None
        avg_t: float | None
        # Model management (load/unload) is initiated ONLY by run_benchmarks.py.
        # We assume that the model is already loaded and ready.
        for bench in benchmarks:
            fp = os.path.join(DATA_DIR, bench["file"])
            if not os.path.exists(fp):
                warn(f"Missing: {fp}")
                continue
            tasks = load_jsonl(fp)
            for task_index, task in enumerate(tasks):
                task["_manifest_ordinal"] = task_index
            if len(tasks) > MAX_TASKS_PER_BENCHMARK:
                print(f"\n  Loading {bench['file']} ({len(tasks)} tasks, using {MAX_TASKS_PER_BENCHMARK})")
                tasks = tasks[:MAX_TASKS_PER_BENCHMARK]
            else:
                print(f"\n  Loading {bench['file']} ({len(tasks)} tasks)")
            # DS1000: Filter tasks whose code_context uses APIs removed from
            # the current environment (e.g. scipy.interpolate.interp2d).
            tasks = _filter_broken_code_tasks(tasks)
            tt = get_task_type(bench["file"])
            expected_ids = getattr(args, "selected_task_ids", None)
            if expected_ids is not None and bench["name"].casefold() == "ds1000":
                tasks = _select_manifest_tasks(tasks, expected_ids, sample_size)
            else:
                tasks = subsample_tasks(tasks, tt, sample_size=sample_size)
            try:
                res, avg_s, avg_l, avg_t, cs = benchmark_model(
                    model_info,
                    tasks,
                    tt,
                    bench["name"],
                    monitor,
                    is_quiet_mode=non_interactive,
                    num_parallel=1 if sample_size <= 5 else 3,
                )
            except Exception as e:
                error(f"Benchmark {bench['name']} completely failed: {e}")
                traceback.print_exc()
                res = []
                avg_s = avg_l = avg_t = None
                cs = {}
            if expected_ids is not None and bench["name"].casefold() == "ds1000":
                confirmed_ids = _confirmed_manifest_task_ids(tasks, res, expected_ids)
                print(f"[MANIFEST_TASK_IDS] {json.dumps(confirmed_ids, ensure_ascii=False)}")
            csv_p = (
                csv_writer.write_per_task_csv(
                    res,
                    bench["name"],
                    model_display,
                    model_key=model_info.get("key", ""),
                    sample_size=sample_size,
                    keep_response=KEEP_RESPONSE,
                )
                if res
                else ""
            )

            avg_cpu, avg_ram, avg_gpu, avg_vram = parse_resource_avgs(res)

            cpu_max = cs.get("cpu_percent_max") if cs else None
            gpu_max = cs.get("gpu_util_max") if cs else None
            ram_max = cs.get("ram_percent_max") if cs else None
            gpu_temp_max = cs.get("gpu_temp_max") if cs else None
            vram_gb = cs.get("vram_gb_max") or cs.get("vram_gb_avg") if cs else None

            model_results.append(
                {
                    "benchmark_name": bench["name"],
                    "avg_score": avg_s,
                    "avg_latency": avg_l,
                    "avg_tps": avg_t,
                    "avg_cpu": avg_cpu,
                    "avg_ram": avg_ram,
                    "avg_gpu": avg_gpu,
                    "avg_vram": avg_vram,
                    "cpu_max": cpu_max,
                    "gpu_max": gpu_max,
                    "ram_max": ram_max,
                    "gpu_temp_max": gpu_temp_max,
                    "vram_gb": vram_gb,
                }
            )
            summary.append(
                {
                    "Model": model_display,
                    "Benchmark": bench["name"],
                    "Tasks": len(tasks),
                    "Score": f"{avg_s:.1%}" if avg_s is not None else "-",
                    "Latency": f"{avg_l:.1f}s" if avg_l is not None else "-",
                    "tok/s": f"{avg_t:.1f}" if avg_t is not None else "-",
                    "CPU [%]": f"{avg_cpu:.0f}" if avg_cpu is not None else "-",
                    "GPU [%]": f"{avg_gpu:.0f}" if avg_gpu is not None else "-",
                    "RAM [GB]": f"{avg_ram:.1f}" if avg_ram is not None else "-",
                    "VRAM [GB]": f"{avg_vram:.1f}" if avg_vram is not None else "-",
                    "CPU_avg": f"{avg_cpu:.0f}" if avg_cpu is not None else "-",
                    "CPU_max": f"{cpu_max:.0f}" if cpu_max is not None else "-",
                    "GPU_avg": f"{avg_gpu:.0f}" if avg_gpu is not None else "-",
                    "GPU_max": f"{gpu_max:.0f}" if gpu_max is not None else "-",
                    "RAM_avg": f"{avg_ram:.1f}" if avg_ram is not None else "-",
                    "RAM_max": f"{ram_max:.1f}" if ram_max is not None else "-",
                    "VRAM_GB": f"{vram_gb:.1f}" if vram_gb is not None else "-",
                    "GPU_Temp_max": f"{gpu_temp_max:.0f}" if gpu_temp_max is not None else "-",
                    "CSV": csv_p,
                }
            )

        if model_results:
            csv_writer.write_per_model_csv(
                model_results,
                model_display,
                model_key=model_info.get("key", ""),
                sample_size=sample_size,
            )
    return summary


def _print_summary(summary: list[dict[str, Any]]) -> None:
    """Print the interactive-mode SUMMARY table and write summary_*.csv."""
    print("\n" + "=" * 60)
    print("  SUMMARY")
    print("=" * 60)
    if summary:
        hdr = "{:<25} {:<20} {:<6} {:<8} {:<8} {:<8}".format("Model", "Benchmark", "Tasks", "Score", "Latency", "tok/s")
        print("  " + hdr)
        print("  " + "-" * len(hdr))
        for r in summary:
            print(
                "  {:<25} {:<20} {:<6} {:<8} {:<8} {:<8}".format(
                    r["Model"][:24], r["Benchmark"][:19], r["Tasks"], r["Score"], r["Latency"], r["tok/s"]
                )
            )
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    sp = os.path.join(RESULTS_DIR, f"summary_{ts}.csv")
    if summary:
        with open(sp, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=summary[0].keys())
            w.writeheader()
            w.writerows(summary)
        info(f"Summary: {sp}")


def main() -> None:
    """CLI entry point for the Custom pipeline (DS1000 + CoderEval).

    Orchestrates: argument parsing -> environment check -> model/benchmark
    selection -> benchmark run loop -> optional interactive SUMMARY.
    """
    args, _seed = _parse_args()
    monitor = _verify_environment()
    if args.non_interactive:
        benchmarks = _resolve_benchmarks(args)
        models = _resolve_models(args)
    else:
        warn("Interactive mode is no longer supported - use run_benchmarks.py")
        info(
            "custom_benchmark.py only implements DS1000 + CoderEval. For HumanEval+/MBPP+/ARC/HellaSwag/TruthfulQA/IFEval/MATH-500 use run_benchmarks.py."
        )
        info("Start with: python run_benchmarks.py --benchmarks DS1000,CoderEval")
        benchmarks = select_benchmark()
        models = select_models(get_available_models())
        # Check whether a model is already loaded (from previous run)
        loaded = get_current_loaded_model()
        if not loaded:
            error("No model loaded. Please load a model first via run_benchmarks.py.")
            sys.exit(1)
    summary = _run_model_loop(models, benchmarks, monitor, args)
    # In non-interactive mode: skip redundant SUMMARY
    # (run_benchmarks.py generates its own summaries)
    if not args.non_interactive:
        _print_summary(summary)
    info("Benchmark complete.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        info("Aborted.")
        info("Unloading models...")
        has_unloaded_all_models()
        sys.exit(0)
    except Exception as e:
        error(str(e))
        traceback.print_exc()
        sys.exit(1)
