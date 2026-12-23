from pathlib import Path

from src.tools.lmstudio_log_parser import parse_log


def _write_log(tmp_path: Path, content: str) -> Path:
    log_path = tmp_path / "2026-10-23.1.log"
    log_path.write_text(content, encoding="utf-8")
    return log_path


def test_parse_mtp_probability_and_max_draft(tmp_path: Path) -> None:
    log_path = _write_log(
        tmp_path,
        """[2026-10-23 12:00:00][DEBUG] 0.00.000.001 I srv load_model: loading model 'D:/models/publisher/model-GGUF/model-q4_k_m.gguf'
[2026-10-23 12:00:01][DEBUG] 0.00.001.000 I common_speculative_init_result: loading draft model 'D:/models/publisher/model-GGUF/mtp-model-Q8_0.gguf'
0.00.001.100 I spec common_specu: adding speculative implementation 'draft-mtp'
0.00.001.200 I spec common_specu: - n_max=5, n_min=0, p_min=0.65, n_embd=5120, backend_sampling=1
[2026-10-23 12:00:02][DEBUG] 0.00.002.000 I slot print_timing: id 0 | task 0 | prompt eval time = 100.00 ms / 10 tokens
0.00.003.500 I slot print_timing: id 0 | task 0 | eval time = 1500.00 ms / 150 tokens
0.00.003.600 I slot print_timing: id 0 | task 0 | draft acceptance = 0.75000 ( 60 accepted / 80 generated), mean len = 3.75
""",
    )

    rows, _, ignored = parse_log(log_path)

    assert not ignored
    assert len(rows) == 1
    assert rows[0]["Modell_ID"] == "publisher/model@Q4_K_M"
    assert rows[0]["Laufzeit_sec"] == "1.5"
    assert rows[0]["Geschwindigkeit_tokens_pro_sec"] == "100.0"
    assert rows[0]["Tokens"] == 150
    assert rows[0]["Drafter_Typ"] == "draft-mtp"
    assert rows[0]["Draft_Acceptance_pct"] == "75.0"
    assert rows[0]["Max_Draft_Token"] == 5
    assert rows[0]["Draft_Probability"] == "0.65"


def test_default_probability_and_uninitialized_acceptance_is_ignored(tmp_path: Path) -> None:
    log_path = _write_log(
        tmp_path,
        """[2026-10-23 13:00:00][DEBUG] 0.00.000.001 I srv load_model: loading model 'D:/models/publisher/mtp-model-GGUF/mtp-model-q4_k_m.gguf'
[2026-10-23 13:00:01][DEBUG] 0.00.001.000 I common_speculative_init_result: creating MTP draft context against the target model
[2026-10-23 13:00:02][DEBUG] 0.00.002.000 I slot print_timing: id 0 | task 0 | prompt eval time = 100.00 ms / 10 tokens
0.00.003.500 I slot print_timing: id 0 | task 0 | eval time = 1000.00 ms / 90 tokens
0.00.003.600 I slot print_timing: id 0 | task 0 | draft acceptance = 0.50000 ( 5 accepted / 10 generated), mean len = 2.50
[2026-10-23 13:01:00][DEBUG] 0.00.000.001 I srv load_model: loading model 'D:/models/publisher/plain-GGUF/plain-q8_0.gguf'
[2026-10-23 13:01:02][DEBUG] 0.00.002.000 I slot print_timing: id 0 | task 0 | prompt eval time = 100.00 ms / 10 tokens
0.00.003.500 I slot print_timing: id 0 | task 0 | eval time = 1000.00 ms / 90 tokens
0.00.003.600 I slot print_timing: id 0 | task 0 | draft acceptance = 0.90000 ( 9 accepted / 10 generated), mean len = 3.00
""",
    )

    rows, _, ignored = parse_log(log_path)

    assert len(rows) == 2
    assert rows[0]["Draft_Probability"] == "0.00"
    assert rows[0]["Max_Draft_Token"] == ""
    assert rows[0]["Draft_Acceptance_pct"] == "50.0"
    assert rows[1]["Drafter_aktiv"] == "nein"
    assert rows[1]["Draft_Probability"] == ""
    assert rows[1]["Draft_Acceptance_pct"] == ""
    assert len(ignored) == 1
