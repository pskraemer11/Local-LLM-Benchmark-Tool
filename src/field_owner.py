"""Feld-Ownership-Tabelle: Wer ist fuer welches Modell-Feld zustaendig?

SSOT-Design (Fix 2026-08-11): Die **Registry (model_registry.yaml) ist Single
Source of Truth** fuer alle Benchmark-Parameter. JSON-Configs sind Runtime-
Artefakte (LM Studio liest beim Load, API kann nicht ueberschreiben).

Quellen:
  - "gguf":     GGUF-Header (unveraenderlich, architektur-bedingt)
  - "registry": model_registry.yaml (SSOT seit 11.08.2026)
  - "hub":      LM-Studio-Hub model.yaml (referenz, nie anfassen)

auto_fix=True nur bei unveraenderlichen Quellen (gguf): Abweichungen werden
automatisch aus der Quelle in die Registry geschrieben.

Wichtige Felder:
  - num_parallel: KEIN Registry-Feld mehr (feste Policy: SS<=5 -> 1, sonst 3;
    ein LM-Studio-Slot bleibt fuer den permission-guard-Reviewer frei)
  - useUnifiedKvCache: Formel (>= 12 GB -> True) + Ausnahmen
    (gemma-4, kimi-linear, gpt-oss -> immer True, vertragen keine KV-Quant)
  - context_length: Registry-SSOT (Benchmark-Wert, <= GGUF-Native-Max)
  - experts: GGUF expert_used_count (auto-fix via sync-from-gguf); the same
    Registry value is passed to LM Studio as loaded experts and to llama.cpp
    as the expert_used_count override (existing dual-use semantics)
  - max_experts: immutable GGUF architectural maximum; never use it as the
    selected runtime count automatically
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class FieldRule:
    source: str                       # gguf | config | hub | lms | registry
    target: str                       # registry | config
    auto_fix: bool = False            # nur gguf/lms erlaubt (unveraenderlich)
    checks: tuple[str, ...] = ()      # zusaetzliche Querverweise
    description: str = ""

    def __post_init__(self) -> None:
        if self.auto_fix and self.source not in ("gguf", "lms"):
            raise ValueError(f"auto_fix nur fuer gguf/lms-Quellen, nicht {self.source}")


FIELD_OWNERSHIP: dict[str, FieldRule] = {
    # ── GGUF-Header (unveraenderlich) → Registry, Auto-Fix ─────────
    "n_layers": FieldRule(
        "gguf", "registry", True, description="block_count aus GGUF-Header"
    ),
    "hidden_dim": FieldRule(
        "gguf", "registry", True, description="embedding_length aus GGUF-Header"
    ),
    "max_context_length": FieldRule(
        "gguf", "registry", True, checks=("hub_crosscheck",),
        description="context_length aus GGUF-Header, Hub-Kreuzcheck",
    ),
    "arch": FieldRule(
        "gguf", "registry", True, description="moe/mtp/dense aus GGUF expert_count",
    ),
    "architecture_family": FieldRule(
        "gguf", "registry", True, description="general.architecture aus GGUF-Header (LMS-Architekturfamilie)",
    ),
    # ── lms ls --json (unveraenderlich) → Registry, Auto-Fix ────────
    "file_size_bytes": FieldRule(
        "lms", "registry", True, description="Dateigroesse aus lms ls"
    ),
    # ── GGUF-Header, aber Interpretationsspielraum → nur melden ────
    "reasoning": FieldRule(
        "gguf", "registry", False, checks=("arch_map", "hub"),
        description="aus GGUF chat_template + Familien-Map; Dual-Mode-Interpretation (nicht rein architektur-bedingt)",
    ),
    # ── Registry (SSOT seit 2026-08-11) ─────────────────────────────
    # UKV/context_length sind durch die Registry definiert (Single Source of
    # Truth). JSON-Configs sind Runtime-Artefakte (LM Studio liest beim Load,
    # API kann nicht überschreiben). Kein Drift-Check mehr — Registry gewinnt.
    # num_parallel ist seit 13.08. keine Registry-Eigenschaft mehr (feste Policy).
    "useUnifiedKvCache": FieldRule(
        "registry", "registry", False, description="SSOT: Formel (>=12GB) + Ausnahmen (gemma-4/kimi-linear/gpt-oss immer True)"
    ),
    "offload": FieldRule(
        "registry", "registry", False, description="SSOT: Standard 1.0 (full GPU)"
    ),
    "context_length": FieldRule(
        "registry", "registry", False, checks=("gguf_max",),
        description="SSOT: Benchmark-Wert; darf GGUF-Native-Max nicht uebersteigen",
    ),
    "reasoning_format": FieldRule(
        "registry", "registry", False,
        description="Provider-spezifische Reasoning-Kanalpolicy, z. B. llama.cpp deepseek",
    ),
    "llama_cpp": FieldRule(
        "registry", "registry", False,
        description="Provider-spezifische llama.cpp-Laufzeitargumente und Overrides",
    ),
    # ── Registry (menschliche Entscheidung) → Config, nur Pruefung ─
    "blueprint": FieldRule(
        "registry", "config", False, description="Blueprint-Auswahl (menschlich)"
    ),
    "blueprint_policy": FieldRule(
        "registry", "config", False, description="Explizite Blueprint-Auswahl bei Klassifikation erhalten"
    ),
    "speculative_policy": FieldRule(
        "registry", "config", False, description="Drafter deaktivieren, explizit binden oder aus LMS ableiten"
    ),
    "reasoning_budget": FieldRule(
        "registry", "config", False, description="Explizites natives Reasoning-Tokenbudget"
    ),
    "reasoning_effort": FieldRule(
        "registry", "config", False, description="Explizite native Reasoning-Stärke"
    ),
    "template": FieldRule(
        "registry", "config", False, checks=("template_file",),
        description="Jinja-Vorlage-Referenz (menschlich)"
    ),
    "template_policy": FieldRule(
        "registry", "registry", False, description="Template-Auswahlpolicy (blueprint vs explicit_file)"
    ),
    "template_variant": FieldRule(
        "registry", "registry", False, description="Benannte Template-Variante fuer explicit_file-Modelle"
    ),
    "truncation": FieldRule(
        "registry", "config", False, description="Truncation-Verhalten (menschlich)"
    ),
    # ── Registry (menschliche Entscheidung), nur Pflichtfeld-Pruefung
    "capabilities": FieldRule("registry", "registry", False),
    "publisher": FieldRule("registry", "registry", False),
    "k_cache": FieldRule("registry", "registry", False),
    "v_cache": FieldRule("registry", "registry", False),
    "quants": FieldRule("registry", "registry", False),
    "quantization_status": FieldRule(
        "registry", "registry", False,
        description="Layer-wise mixed quantization; @? is valid only with status mix",
    ),
    "hf_url": FieldRule("registry", "registry", False),
    "pub_url": FieldRule("registry", "registry", False),
    "notes": FieldRule("registry", "registry", False),
    "display_name": FieldRule("registry", "registry", False),
    "sampling": FieldRule(
        "registry",
        "registry",
        False,
        description="Sampling values and compact provenance per registry model",
    ),
    "experts": FieldRule(
        "gguf", "registry", True,
        description="expert_used_count aus GGUF-Header (Auto-Fix via sync-from-gguf)",
    ),
    "max_experts": FieldRule(
        "gguf", "registry", True,
        description="Immutable GGUF architectural expert maximum",
    ),
    "custom_template": FieldRule("registry", "registry", False),
    "local": FieldRule(
        "registry", "registry", False,
        description="Maschinenlokale GGUF-/LM-Studio-Config- und Companion-Bindings; registry_tool materialisiert nur eindeutig belegte Pfade",
    ),
}


def resolve(field: str) -> FieldRule | None:
    """Regel zu einem Feldnamen (None fuer unbekannte Felder)."""
    return FIELD_OWNERSHIP.get(field)


def auto_fix_fields() -> tuple[str, ...]:
    """Alle Felder mit auto_fix=True (aus gguf/lms, unveraenderlich)."""
    return tuple(f for f, r in FIELD_OWNERSHIP.items() if r.auto_fix)


def report_only_fields() -> tuple[str, ...]:
    """Alle Felder, deren Abweichungen gemeldet werden (kein Auto-Fix)."""
    return tuple(f for f, r in FIELD_OWNERSHIP.items() if not r.auto_fix)


def field_sources() -> dict[str, set[str]]:
    """Quellen-Lookup fuer Reports: quelle -> felder."""
    out: dict[str, set[str]] = {}
    for f, r in FIELD_OWNERSHIP.items():
        out.setdefault(r.source, set()).add(f)
    return out


@dataclass
class Drift:
    """Eine erkannte Abweichung zwischen Quelle und Registry."""

    field: str
    registry_value: object
    source_value: object
    rule: FieldRule
    context: str = ""

    @property
    def auto_fixable(self) -> bool:
        return self.rule.auto_fix

    def report_line(self) -> str:
        action = "AUTO-FIX" if self.auto_fixable else "MELDEN"
        return (
            f"  [{action}] {self.field}: Registry={self.registry_value!r} "
            f"vs Quelle({self.rule.source})={self.source_value!r}"
            + (f" ({self.context})" if self.context else "")
        )
