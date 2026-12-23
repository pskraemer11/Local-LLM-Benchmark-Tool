from __future__ import annotations

import argparse
import csv
import re
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Sequence

PROJECT_ROOT = Path(__file__).resolve().parents[2]
# Fixed defaults below are an example for the Oct 2026 run (log dir / CSV);
# override them with --log-dir/--start-date/--end-date/--output.
DEFAULT_LOG_DIR = Path.home() / ".lmstudio" / "server-logs" / "2026-10"
DEFAULT_START_DATE = date(2026, 10, 23)
DEFAULT_END_DATE = date(2026, 10, 25)
DEFAULT_OUTPUT = PROJECT_ROOT / "ergebnisse" / "lmstudio-testlaeufe-2026-10-23-25.csv"

TIMESTAMP_RE = re.compile(r"^\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\]")
LOAD_MODEL_RE = re.compile(r"load_model: loading model '([^']+\.gguf)'")
SLOT_TASK_RE = re.compile(r"slot\s+\w+:\s*id\s+(\d+)\s*\|\s*task\s+(\d+)\s*\|")
PROMPT_EVAL_RE = re.compile(r"prompt eval time\s*=\s*([\d.]+) ms /\s*(\d+) tokens")
EVAL_RE = re.compile(r"(?<!prompt )\beval time\s*=\s*([\d.]+) ms /\s*(\d+) tokens")
DRAFT_ACCEPTANCE_RE = re.compile(
    r"draft acceptance\s*=\s*([\d.]+)\s*"
    r"\(\s*(\d+) accepted /\s*(\d+) generated\),\s*mean len\s*=\s*([\d.]+)"
)
EXCLUDED_SECTION_RE = re.compile(
    r"LMSAuthenticator.*Client=plugin:installed:mcp/sandbox-python-isolated.*Endpoint=setToolsProvider"
)
UNUSED_TENSOR_RE = re.compile(r"model has unused tensor", re.IGNORECASE)
DRAFT_INIT_RE = re.compile(
    r"common_speculative_init_result:\s*"
    r"(?:loading draft model '([^']+)'|creating MTP draft context)"
)
ADD_DRAFT_IMPL_RE = re.compile(r"adding speculative implementation '([^']+)'")
MTP_DRAFT_CONFIG_RE = re.compile(r"common_specu:\s*-\s*n_max=(\d+),\s*n_min=0,\s*p_min=([\d.]+),\s*n_embd=\d+")
DFLASH_DRAFT_CONFIG_RE = re.compile(
    r"common_speculative_impl_draft_dflash:\s*-\s*n_max=(\d+),\s*n_min=0,\s*p_min=([\d.]+)"
)
NGRAM_NMAX_RE = re.compile(r"common_specu:\s*-\s*n_match=\d+,\s*n_max=(\d+)")
QUANT_RE = re.compile(
    r"(?i)(?<![A-Z0-9])(?:UD-)?"
    r"(?:IQ\d(?:_[A-Z0-9]+)+|Q\d(?:_[A-Z0-9]+)+)"
    r"(?![A-Z0-9_])"
)

TYPE_ORDER = ("draft-mtp", "draft-dflash", "ngram-mod", "externer-drafter")


def round_half_up(value: Decimal, places: int = 1) -> str:
    quantum = Decimal(1).scaleb(-places)
    return str(value.quantize(quantum, rounding=ROUND_HALF_UP))


def model_identity(model_path: str) -> tuple[str, str, str, str]:
    parts = Path(model_path).parts
    if len(parts) < 3:
        return model_path, "", model_path, ""

    publisher = parts[-3]
    repo = parts[-2]
    filename_stem = Path(parts[-1]).stem

    quant_matches = list(QUANT_RE.finditer(filename_stem))
    quant = quant_matches[-1].group(0).upper() if quant_matches else ""
    if quant.startswith("UD-"):
        quant = "UD-" + quant[3:].upper()

    model_name = re.sub(r"-GGUF$", "", repo, flags=re.IGNORECASE)
    if quant:
        model_name = re.sub(
            rf"(?i)[-_]{re.escape(quant)}(?=(?:[-_]|$))",
            "",
            model_name,
            count=1,
        )

    model_id = f"{publisher}/{model_name}@{quant or 'unbekannt'}"
    return model_id, publisher, model_name, quant


def draft_type_from_path(path: str | None) -> str:
    if not path:
        return "externer-drafter"
    lower = path.lower()
    if "mtp-" in lower or "-mtp" in lower:
        return "draft-mtp"
    if "dflash" in lower:
        return "draft-dflash"
    return "externer-drafter"


def primary_drafter_type(types: set[str]) -> str:
    for draft_type in TYPE_ORDER:
        if draft_type in types:
            return draft_type
    return ""


@dataclass
class DraftConfig:
    active_types: set[str] = field(default_factory=set)
    n_max: dict[str, int] = field(default_factory=dict)
    probability: dict[str, str] = field(default_factory=dict)
    last_impl: str = ""
    unused_tensor: bool = False

    @property
    def active(self) -> bool:
        return bool(self.active_types)


@dataclass
class PendingPrompt:
    slot: str
    task: str
    timestamp: str


LOG_DATE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})")


def discover_log_files(log_dir: Path, start_date: date, end_date: date) -> list[Path]:
    files: list[Path] = []
    for path in sorted(log_dir.glob("*.log")):
        match = LOG_DATE_RE.match(path.name)
        if not match:
            continue
        file_date = date.fromisoformat(match.group(1))
        if start_date <= file_date <= end_date:
            files.append(path)
    return files


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Extract LM Studio server-log timing and drafter metrics.")
    parser.add_argument("--log-dir", type=Path, default=DEFAULT_LOG_DIR)
    parser.add_argument("--log-file", action="append", type=Path, default=[])
    parser.add_argument("--start-date", type=date.fromisoformat, default=DEFAULT_START_DATE)
    parser.add_argument("--end-date", type=date.fromisoformat, default=DEFAULT_END_DATE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser


def parse_log(log_file: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    rows: list[dict[str, Any]] = []
    segments: list[dict[str, Any]] = []
    ignored_acceptance: list[dict[str, Any]] = []

    current_ts = ""
    load_ts = ""
    model_path = ""
    draft = DraftConfig()
    pending_prompt: PendingPrompt | None = None
    latest_rows: dict[tuple[str, str], dict[str, Any]] = {}
    skip_section = False
    segment_has_eval = False

    def finish_segment() -> None:
        nonlocal segment_has_eval
        if model_path:
            segments.append(
                {
                    "log": log_file.name,
                    "load_ts": load_ts,
                    "model": model_path,
                    "drafter_types": sorted(draft.active_types),
                    "drafter_active": draft.active,
                    "n_max": dict(draft.n_max),
                    "probability": dict(draft.probability),
                    "unused_tensor": draft.unused_tensor,
                    "has_eval": segment_has_eval,
                }
            )
        segment_has_eval = False

    for line_number, raw in enumerate(
        log_file.read_text(encoding="utf-8", errors="replace").splitlines(),
        start=1,
    ):
        timestamp_match = TIMESTAMP_RE.match(raw)
        if timestamp_match:
            current_ts = timestamp_match.group(1)

        load_match = LOAD_MODEL_RE.search(raw)
        if load_match:
            finish_segment()
            skip_section = False
            load_ts = current_ts
            model_path = load_match.group(1)
            draft = DraftConfig()
            pending_prompt = None
            latest_rows = {}
            continue

        if EXCLUDED_SECTION_RE.search(raw):
            skip_section = True
            pending_prompt = None
            continue

        if skip_section or not model_path:
            continue

        if UNUSED_TENSOR_RE.search(raw):
            draft.unused_tensor = True

        init_match = DRAFT_INIT_RE.search(raw)
        if init_match:
            draft_path = init_match.group(1)
            draft_type = "draft-mtp" if "creating MTP draft context" in raw else draft_type_from_path(draft_path)
            draft.active_types.add(draft_type)
            draft.last_impl = draft_type

        impl_match = ADD_DRAFT_IMPL_RE.search(raw)
        if impl_match:
            impl = impl_match.group(1)
            if impl in {"draft-mtp", "draft-dflash", "ngram-mod"}:
                draft.active_types.add(impl)
                draft.last_impl = impl

        draft_config_match = MTP_DRAFT_CONFIG_RE.search(raw)
        if draft_config_match and draft.last_impl in {"draft-mtp", "draft-dflash"}:
            draft.n_max[draft.last_impl] = int(draft_config_match.group(1))
            draft.probability[draft.last_impl] = round_half_up(Decimal(draft_config_match.group(2)), 2)

        dflash_match = DFLASH_DRAFT_CONFIG_RE.search(raw)
        if dflash_match:
            draft.n_max["draft-dflash"] = int(dflash_match.group(1))
            draft.probability["draft-dflash"] = round_half_up(Decimal(dflash_match.group(2)), 2)
            draft.last_impl = "draft-dflash"

        ngram_nmax_match = NGRAM_NMAX_RE.search(raw)
        if ngram_nmax_match:
            draft.n_max["ngram-mod"] = int(ngram_nmax_match.group(1))

        prompt_match = PROMPT_EVAL_RE.search(raw)
        if prompt_match:
            task_match = SLOT_TASK_RE.search(raw)
            if task_match:
                pending_prompt = PendingPrompt(
                    slot=task_match.group(1),
                    task=task_match.group(2),
                    timestamp=current_ts or load_ts,
                )
            continue

        eval_match = EVAL_RE.search(raw)
        if eval_match and pending_prompt is not None:
            task_match = SLOT_TASK_RE.search(raw)
            if task_match and (
                task_match.group(1) != pending_prompt.slot or task_match.group(2) != pending_prompt.task
            ):
                continue

            slot = task_match.group(1) if task_match else pending_prompt.slot
            task = task_match.group(2) if task_match else pending_prompt.task
            elapsed_ms = Decimal(eval_match.group(1))
            tokens = int(eval_match.group(2))
            speed = tokens / (elapsed_ms / Decimal(1000)) if elapsed_ms else Decimal(0)
            primary_type = primary_drafter_type(draft.active_types)
            other_types = sorted(draft.active_types - {primary_type})
            max_draft = draft.n_max.get(primary_type)
            draft_probability = ""
            if primary_type in {"draft-mtp", "draft-dflash"}:
                draft_probability = draft.probability.get(primary_type, "0.00")

            hints: list[str] = []
            if not draft.active and draft.unused_tensor:
                hints.append("MTP-Tensoren vorhanden, Drafter in diesem Lauf nicht aktiv")
            model_id, publisher, model_name, quant = model_identity(model_path)
            row: dict[str, Any] = {
                "DatumZeit": timestamp_match.group(1) if timestamp_match else pending_prompt.timestamp,
                "Modell_ID": model_id,
                "Publisher": publisher,
                "Modellname": model_name,
                "Quant": quant,
                "Laufzeit_sec": round_half_up(elapsed_ms / Decimal(1000)),
                "Geschwindigkeit_tokens_pro_sec": round_half_up(speed),
                "Tokens": tokens,
                "Drafter_aktiv": "ja" if draft.active else "nein",
                "Drafter_Typ": primary_type,
                "Weitere_Drafter": ", ".join(other_types),
                "Draft_Acceptance_pct": "",
                "Max_Draft_Token": max_draft if max_draft is not None else "",
                "Draft_Probability": draft_probability,
                "Max_Draft_Quelle": "Log_n_max" if max_draft is not None else ("nicht_im_Log" if draft.active else ""),
                "Mean_Draft_Len": "",
                "Accepted_Tokens": "",
                "Generated_Tokens": "",
                "MTP_Tensor_unbenutzt": "ja" if draft.unused_tensor else "nein",
                "Modell_geladen": load_ts,
                "Quelle_Logdatei": log_file.name,
                "Logzeile": line_number,
                "Hinweis": "; ".join(hints),
            }
            rows.append(row)
            latest_rows[(slot, task)] = row
            pending_prompt = None
            segment_has_eval = True
            continue

        acceptance_match = DRAFT_ACCEPTANCE_RE.search(raw)
        if acceptance_match:
            task_match = SLOT_TASK_RE.search(raw)
            if not task_match:
                continue
            key = (task_match.group(1), task_match.group(2))
            matched_row = latest_rows.get(key)
            acceptance = Decimal(acceptance_match.group(1)) * Decimal(100)
            if not draft.active:
                ignored_acceptance.append(
                    {
                        "log": log_file.name,
                        "line": line_number,
                        "ts": current_ts,
                        "model": model_path,
                        "slot": key[0],
                        "task": key[1],
                        "acceptance_pct": round_half_up(acceptance),
                    }
                )
                if matched_row is not None:
                    existing = matched_row["Hinweis"]
                    note = "Draft-Acceptance ohne aktive Drafter-Initialisierung im Block ignoriert"
                    matched_row["Hinweis"] = f"{existing}; {note}" if existing else note
                continue
            if matched_row is None:
                continue
            matched_row["Draft_Acceptance_pct"] = round_half_up(acceptance)
            matched_row["Mean_Draft_Len"] = round_half_up(Decimal(acceptance_match.group(4)))
            matched_row["Accepted_Tokens"] = int(acceptance_match.group(2))
            matched_row["Generated_Tokens"] = int(acceptance_match.group(3))

    finish_segment()
    return rows, segments, ignored_acceptance


def write_csv(rows: list[dict[str, Any]], output_path: Path) -> None:
    fieldnames = [
        "DatumZeit",
        "Modell_ID",
        "Publisher",
        "Modellname",
        "Quant",
        "Laufzeit_sec",
        "Geschwindigkeit_tokens_pro_sec",
        "Tokens",
        "Drafter_aktiv",
        "Drafter_Typ",
        "Weitere_Drafter",
        "Draft_Acceptance_pct",
        "Max_Draft_Token",
        "Draft_Probability",
        "Max_Draft_Quelle",
        "Mean_Draft_Len",
        "Accepted_Tokens",
        "Generated_Tokens",
        "MTP_Tensor_unbenutzt",
        "Modell_geladen",
        "Quelle_Logdatei",
        "Logzeile",
        "Hinweis",
    ]
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, delimiter=";")
        writer.writeheader()
        writer.writerows(rows)


def main(argv: Sequence[str] | None = None) -> None:
    args = build_argument_parser().parse_args(argv)
    if args.start_date > args.end_date:
        raise ValueError("--start-date must not be after --end-date")

    if args.log_file:
        log_files = [path if path.is_absolute() else args.log_dir / path for path in args.log_file]
    else:
        log_files = discover_log_files(args.log_dir, args.start_date, args.end_date)
    if not log_files:
        raise FileNotFoundError(
            f"No LM Studio logs found in {args.log_dir} for {args.start_date} through {args.end_date}"
        )

    output_path = args.output.resolve()
    all_rows: list[dict[str, Any]] = []
    all_segments: list[dict[str, Any]] = []
    all_ignored: list[dict[str, Any]] = []
    for log_file in log_files:
        if not log_file.exists():
            raise FileNotFoundError(log_file)
        rows, segments, ignored = parse_log(log_file)
        all_rows.extend(rows)
        all_segments.extend(segments)
        all_ignored.extend(ignored)

    all_rows.sort(key=lambda row: (row["DatumZeit"], row["Quelle_Logdatei"], row["Logzeile"]))
    write_csv(all_rows, output_path)

    active_rows = sum(row["Drafter_aktiv"] == "ja" for row in all_rows)
    acceptance_rows = sum(bool(row["Draft_Acceptance_pct"]) for row in all_rows)
    probability_rows = sum(bool(row["Draft_Probability"]) for row in all_rows)
    unused_rows = sum(row["MTP_Tensor_unbenutzt"] == "ja" for row in all_rows)
    print(f"output={output_path}")
    print(f"rows={len(all_rows)}")
    print(f"segments={len(all_segments)}")
    print(f"segments_with_eval={sum(segment['has_eval'] for segment in all_segments)}")
    print(f"rows_with_active_drafter={active_rows}")
    print(f"rows_with_acceptance={acceptance_rows}")
    print(f"rows_with_draft_probability={probability_rows}")
    print(f"rows_with_unused_mtp_tensor={unused_rows}")
    print(f"ignored_acceptance_lines_without_active_drafter={len(all_ignored)}")


if __name__ == "__main__":
    main()
