"""Regression tests for the lms.exe resolution and the empty pre-push input."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import registry_tool as rt

REPO_ROOT = Path(__file__).resolve().parents[1]
PRIVACY_GATE = REPO_ROOT / "src" / "privacy_gate.py"


def _make_binary(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    # Plausible real binary: MZ header and >= 1 MB (see _is_plausible_lms_binary).
    path.write_bytes(b"MZ" + b"\x00" * (1_000_000 - 2))
    return path


def test_lms_executables_prefers_the_application_binary(tmp_path: Path, monkeypatch: object) -> None:
    """The daemon bundle on the PATH hangs; the application binary answers."""
    home = tmp_path / "home"
    localappdata = tmp_path / "localappdata"
    monkeypatch.setenv("LOCALAPPDATA", str(localappdata))  # type: ignore[attr-defined]
    app_cli = _make_binary(localappdata / "Programs" / "LM Studio" / "resources" / "app" / ".webpack" / "lms.exe")
    bin_cli = _make_binary(home / ".lmstudio" / "bin" / "lms.exe")
    daemon_cli = _make_binary(home / ".lmstudio" / "llmster" / "0.0.25-1" / ".bundle" / "lms.exe")
    staging_cli = _make_binary(home / ".lmstudio" / "llmster" / "bootstrap-staging" / "payload" / ".bundle" / "lms.exe")
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))  # type: ignore[arg-type]
    monkeypatch.setattr(rt.shutil, "which", lambda name: None)  # type: ignore[arg-type]

    resolved = rt._lms_executables()

    assert resolved[0] == app_cli
    assert bin_cli in resolved
    assert daemon_cli in resolved
    assert staging_cli not in resolved


def test_lms_executables_deduplicates_the_path_copy(tmp_path: Path, monkeypatch: object) -> None:
    home = tmp_path / "home"
    daemon_cli = _make_binary(home / ".lmstudio" / "llmster" / "0.0.25-1" / ".bundle" / "lms.exe")
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))  # type: ignore[arg-type]
    monkeypatch.setattr(rt.shutil, "which", lambda name: str(daemon_cli))  # type: ignore[arg-type]

    resolved = rt._lms_executables()

    assert resolved.count(daemon_cli) == 1


def test_lms_executables_skips_zero_byte_placeholder(tmp_path: Path, monkeypatch: object) -> None:
    """A 0-byte lms.exe placeholder must not be treated as executable."""
    home = tmp_path / "home"
    localappdata = tmp_path / "localappdata"
    localappdata.mkdir(parents=True)
    empty_cli = home / ".lmstudio" / "bin" / "lms.exe"
    empty_cli.parent.mkdir(parents=True, exist_ok=True)
    empty_cli.write_bytes(b"")
    good_cli = _make_binary(home / ".lmstudio" / "llmster" / "0.0.25-1" / ".bundle" / "lms.exe")
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))  # type: ignore[arg-type]
    monkeypatch.setattr(rt.shutil, "which", lambda name: None)  # type: ignore[arg-type]
    monkeypatch.setenv("LOCALAPPDATA", str(localappdata))  # type: ignore[attr-defined]

    resolved = rt._lms_executables()

    assert empty_cli not in resolved
    assert good_cli in resolved


def test_lms_executables_skips_64_byte_mz_stub(tmp_path: Path, monkeypatch: object) -> None:
    """Regression 24.12.2026: the 64-byte .webpack stub must never be executed.

    Executing it makes Windows show a modal 16-bit dialog that blocked
    the pre-review gate for ~22 minutes with zero CPU progress.
    """
    home = tmp_path / "home"
    localappdata = tmp_path / "localappdata"
    stub_cli = localappdata / "Programs" / "LM Studio" / "resources" / "app" / ".webpack" / "lms.exe"
    stub_cli.parent.mkdir(parents=True, exist_ok=True)
    stub_cli.write_bytes(b"MZ" + b"\x00" * 62)
    good_cli = _make_binary(home / ".lmstudio" / "llmster" / "0.0.25-1" / ".bundle" / "lms.exe")
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))  # type: ignore[arg-type]
    monkeypatch.setattr(rt.shutil, "which", lambda name: None)  # type: ignore[attr-defined]
    monkeypatch.setenv("LOCALAPPDATA", str(localappdata))  # type: ignore[attr-defined]

    resolved = rt._lms_executables()

    assert stub_cli not in resolved
    assert good_cli in resolved


def test_lms_ls_json_zero_byte_binary_returns_error_instead_of_raising(tmp_path: Path) -> None:
    """Executing a 0-byte placeholder raises OSError on Windows (WinError 193)."""
    binary = tmp_path / "lms.exe"
    binary.write_bytes(b"")

    rows, error = rt._lms_ls_json(binary, timeout=5)

    assert rows is None
    assert error
    assert binary.name in error


def test_run_lms_ls_falls_through_to_next_candidate(monkeypatch: object, capsys: object) -> None:
    rows = [{"key": "publisher/model"}]
    bad = Path("bad-lms.exe")
    good = Path("good-lms.exe")

    def fake_ls_json(binary: Path, timeout: int) -> tuple[list[dict[str, str]] | None, str]:
        if binary == bad:
            return None, "defekt"
        return rows, ""

    monkeypatch.setattr(rt, "_lms_executables", lambda: [bad, good])  # type: ignore[arg-type]
    monkeypatch.setattr(rt, "_lms_ls_json", fake_ls_json)  # type: ignore[arg-type]

    assert rt._run_lms_ls() == rows

    out = capsys.readouterr().out  # type: ignore[attr-defined]
    assert "[INFO]" not in out
    assert "nicht verwendbar" not in out


def test_run_lms_ls_reports_all_candidates_once_when_all_fail(monkeypatch: object, capsys: object) -> None:
    import model_manager

    bad_first = Path("bad-first-lms.exe")
    bad_second = Path("bad-second-lms.exe")

    def fake_ls_json(binary: Path, timeout: int) -> tuple[None, str]:
        return None, "defekt"

    def fake_running() -> bool:
        return False

    monkeypatch.setattr(rt, "_lms_executables", lambda: [bad_first, bad_second])  # type: ignore[attr-defined]
    monkeypatch.setattr(rt, "_lms_ls_json", fake_ls_json)  # type: ignore[attr-defined]
    monkeypatch.setattr(model_manager, "_is_lmstudio_running", fake_running)  # type: ignore[attr-defined]

    assert rt._run_lms_ls() == []

    out = capsys.readouterr().out  # type: ignore[attr-defined]
    assert out.count("[INFO]") == 1
    assert "alle 2" in out
    assert str(bad_first) in out
    assert str(bad_second) in out
    assert "nicht verwendbar" not in out


def test_pre_push_without_ref_updates_does_not_block(tmp_path: Path) -> None:
    """Git runs the hook even when nothing has to be pushed; stdin is then empty."""
    subprocess.run(["git", "init", "--quiet"], cwd=tmp_path, check=True, capture_output=True)

    result = subprocess.run(
        [sys.executable, str(PRIVACY_GATE), "pre-push"],
        cwd=tmp_path,
        input="",
        env={**os.environ, "PYTHONUTF8": "1"},
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert "Nothing to push" in result.stdout
