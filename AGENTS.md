# AGENTS.md - Kontext für Agenten – Benchmarks-Projekt
Actual year: 2026
Last change: 6th Nov 2026

## Umgebung

**Hardware und lokale LLM-Backends:** siehe zentrale Referenz `$HOME\.agents\skills\local-llm-runner\SKILL.md`.

**LM Studio JSON-Configs (lokale Runtime-Artefakte unter anderem für `numParallelSessions`, `useUnifiedKvCache`, KV-Cache-Quant, SystemPrompt, promptTemplate etc.):**
  `$HOME\.lmstudio\.internal\user-concrete-model-default-config\`
**Wichtig:** Diese JSON-Config-Felder sind NICHT die globale Benchmark-Quelle der Wahrheit. Hier im Projekt ist `data/model_registry.yaml` die Single Source of Truth (SSOT)
  für Benchmark-Policy und provider-neutrale Runtime-Werte;
  `registry_tool.py pipeline full`/`assemble` schreibt LM-Studio-Artefakte daraus, während andere Provider direkt aus Registry/GGUF ableiten.

**Shell:** PowerShell 7+ (`pwsh`). Nicht bash.
**Python:** Python 3.12.
-  Der Launcher (`run_benchmarks.py`) startet Benchmarks in einem Subprozess mit `sys.executable`.
-  Lint, Tests und Typechecks richten sich nach `pyproject.toml` und den Gates
   unter `.githooks/`; für den vollständigen Ablauf deren README verwenden.
-  Systemweites Python hat inspect-ai ebenfalls installiert (OpenStack-oslo-Stack wurde dafür entfernt), ist aber nicht erste Wahl.

**Windows-Kompatibilität ist Pflicht:**
  Vor Einsatz einer neuen Bibliothek oder Standard-Funktionalität prüfen, ob sie auf Windows in der aktuellen Version verfügbar ist.
  Bekannte Fallen (alle schon real aufgetreten):
  - `signal.alarm()` / `signal.SIGALRM` existieren auf Windows NICHT. Betroffen waren
    u.a. lm-eval `minerva_math500` (gefixt 15.07. via eigenem Task) und
    `evalplus.gen.util.openai_request.make_auto_request` (gefixt 14.08. via
    `_WindowsSignalShim`). Bei neuen Abhängigkeiten/Codepfaden diese Stelle prüfen.
  - `os.fork`, POSIX-Signale, `/dev/...` etc. sind nicht verfügbar.
  - hilfreich wäre LINUX Kompatibilität, insbesondere zu DEBIAN-Distributionen

**Tests:** Bei neuen/geänderten Abhängigkeiten oder Codepfaden Kompatibilität mit Windows und python 3.12 testen (import + Smoke-Test),
  nicht nur logisch prüfen.

## Repo-Struktur (Auszug)
- `src/` – Hauptcode (`run_benchmarks.py`, `custom_benchmark.py`, `registry_tool.py`, `assemble_blueprint.py`, `model_registry.py`, `local_model_resolver.py`, `src/providers/`, `evalplus_subset_eval.py`, …)
- `tests/` – bestehende Pytest-Suite
- `pytest/` – neue Pytest-Testquellen; `pytest/artifacts/` nur Laufartefakte
- `pytest/artifacts/` – ignorierte, lokale Pytest-Temporär- und Laufdaten; keine Testquellen
- `data/model_registry.yaml` – SSOT-Datenbank für Modellidentität, Benchmark-Policy und Runtime-Parameter (maschinenbezogen, gitignored)
- `data/blueprint_definitions.yaml` – versionierte Prompt-Blueprint-Policy; `data/model_registry.yaml` bleibt maschinenlokal
- `docs/` – Architektur-Doku, Jinja-Chat-Templates/, Model Specific Hints/, Developer-Docs/
- `PLANUNG.md` – zentrale Workflow- und Architekturplanung im Projektroot
- lokale `run.*.yaml`-Run-Specs – Benchmark-Läufe außerhalb des versionierten Quellcodes
- `ergebnisse/`, `Doku-intern/` – gitignored (Lauf-Ergebnisse, Terminal-Logs, Chatverlauf-Compactions)


## Konventionen
- Compaction: Blöcke **IMMER** hinten in `$HOME\Python-Projekte\Benchmarks\MEMORIES.md` anhängen
  (Dateiname großgeschrieben, analog CHANGELOG.md; kein Unterordner).
  CHANGELOG = „was", Compaction = „warum/next". Nur per Write/Edit-Tool schreiben.

- Lint/Typecheck: `ruff check` (config: `pyproject.toml`; ANN-Regeln aktiv).
- Hook-Skripte und Gate-Konfigurationen müssen LF haben; nach Werkzeugläufen `grep` auf CR prüfen.
- Pytest-Artefakte gehören unter `pytest/artifacts/`; keine neuen `.pytest-*`-Ordner im Projektstamm anlegen.
- Vor Commit: Ruff-Cleanliness für geänderte `src/`-Dateien sicherstellen.
- `utils/` ist fremder Code und bleibt untracked.
- Review: verwende den installierten Skill `code-review` und das zentrale Review-Gate
  `$HOME\.agents\references\gates\review.md`. Die verbindliche
  projektspezifische Anwendung ist in `REVIEW-GATE.md` beschrieben.

## Git-Hooks und Sicherheitsgate
- Der versionierte Hook-Pfad ist `.githooks/`; im lokalen Clone muss `git config core.hooksPath .githooks` gesetzt sein.
- `pre-commit` prüft vor jedem Commit die konfigurierte Autor-/Committer-Identität sowie hinzugefügte staged Textzeilen auf konkrete Windows-Profilpfade (`C:\Users\<Profil>`) und E-Mail-Adressen mit den Domains `online.de`, `e-mail.de` oder `posteo.de`; Treffer dürfen keine Pfad-, E-Mail- oder Identitätswerte ausgeben.
- `commit-msg` prüft Commit-Nachrichten zusätzlich auf dieselben verbotenen E-Mail-Domains.
- `pre-push` prüft ausgehende Commit-Autor-/Committer-Metadaten und Nachrichten auf verbotene E-Mail-Domains sowie hinzugefügte Textzeilen auf Domains und konkrete Windows-Profilpfade; historische Commits werden nicht umgeschrieben.
- GitHub Actions prüfen denselben Privacy-Vertrag für den jeweiligen Push- bzw. Pull-Request-Commitbereich.
- `pre-commit` prüft staged Dateien außerdem auf Diff-Whitespace, sensible Dateitypen, hochwahrscheinliche Secret-Muster,
    Ruff, Python-Syntax, YAML/JSON und bei Registry-Änderungen `registry_tool.py validate --ci` sowie fokussierte Tests.
- `commit-msg` verlangt eine nichtleere Conventional-Commit-Subject-Zeile (maximal 72 Zeichen);
    Merge-/Revert-Nachrichten bleiben erlaubt.
- `pre-push` führt zuerst die vollständige pytest-Suite aus, danach `pre_review_checks.ps1`
    mit `-SkipPytest` (keine doppelte Ausführung), `-NoArtifacts` und `-NoTranscript`
    sowie anschließend `python -m mypy .` blockierend. Neuer Ist-Stand:
    `python -m mypy .` blockierend in CI (`ci.yml`, `review.yml`) und
    pre-push/pre-review; `pyproject.toml` `strict = true`, `exclude` enthält
    `^scripts/` (datierte Einweg-Skripte, Ruff prüft sie weiter); Stand
    23.12.2026: 0 Fehler in 61 geprüften Dateien. Die dabei erzeugten
    Artefakte bleiben temporär, weil der Commit beim Pre-Push bereits erstellt ist.
- `--no-verify` nur mit ausdrücklicher Freigabe im Auftrag; übersprungene Prüfungen danach nachholen.
- Die vollständige lokale Suite und GitHub Actions bleiben unabhängige zweite und dritte Schutzebenen;
    ein lokaler Hook ersetzt keine CI-Prüfung.

## Benchmarkauswertung und Skills

- Für lokale Modell- und Backend-Fakten gilt `$HOME/.agents/skills/local-llm-runner/SKILL.md`; Registry- und Laufparameter dieses Projekts bleiben in `data/model_registry.yaml` maßgeblich.
- Bei einer Analyse von Benchmark-Ergebnissen passende installierte Skills wie `validate-data`, `analyze-data-quality`, `visualize-data` oder `metric-diagnostics` nutzen. Skill-Namen sind nicht mit Harness-Namespace-Präfixen zu versehen.

## Testlayout

- `pyproject.toml` konfiguriert die Testquellen unter `tests/` und `pytest/`; neue Tests dort nach Domäne gliedern.
- Laufartefakte gehören ausschließlich nach `pytest/artifacts/`; kein `pytest/__init__.py` anlegen.
- Der vollständige Prüfablauf und die einmalige Einrichtung der Hooks stehen in `.githooks/README.md`.

## Tests – tmp_path-Workaround (Codex-Windows-Sandbox)

Pytest legt `tmp_path`- und Basetemp-Verzeichnisse mit `mode=0o700` an;
die Codex-Sandbox kann danach nicht mehr darauf zugreifen. Daher gilt
in diesem Repo:

1. Ein dauerhaft vorhandener Repo-Ordner dient als Artefakt-Root, z. B.
   `tests/artifacts/` (in `tests/conftest.py` angelegt).
2. `tests/artifacts/` ist in `.gitignore` aufgenommen.
3. Pro Test ein eigener Ordner unter `tests/artifacts/` mit `.mkdir()`
   (ohne `mode`).
4. Nach dem Test mit `shutil.rmtree(..., ignore_errors=True)` aufräumen.
5. Kein `--basetemp`-Flag verwenden.

Zu vermeiden:

- `tmp_path` (Pytest)
- `tmp_path_factory.mktemp`
- `tempfile.TemporaryDirectory` / `tempfile.mkdtemp`
  (auch diese erzeugen intern `0o700`-Ordner)

Die Testartefakte liegen vorübergehend im Repo; da `tests/artifacts/`
bereits ignoriert ist, ist das als Projektkonvention vertretbar.
