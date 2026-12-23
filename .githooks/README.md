# Git Hooks

The repository uses versioned Git hooks through `core.hooksPath=.githooks`.

- `pre-commit`: commit author/committer identity and added staged text for
  prohibited email domains; added text is also checked for concrete Windows
  user-profile paths. It then runs whitespace, file-type, secret, Ruff, Python
  syntax and focused registry checks. Diagnostics never print matches.
- `commit-msg`: prohibited email-domain check, non-empty conventional commit
  subject, 72-character limit and high-confidence secret patterns.
- `pre-push`: checks outgoing author/committer metadata and commit messages for
  prohibited email domains, and added text for domains and profile paths in
  every outgoing commit (including merge-resolution diffs), then runs the
  complete pytest suite. It subsequently runs `pre_review_checks.ps1` with
  `-SkipPytest` to avoid a duplicate suite run, plus `-NoArtifacts`,
  `-NoTranscript` and `-SafeSummary`, and finally `python -m mypy .`
  blocking. Current state: `python -m mypy .` blocking in CI (`ci.yml`,
  `review.yml`) and pre-push/pre-review; `pyproject.toml` `strict = true`,
  `exclude` includes `^scripts/` (dated one-off scripts, still checked by
  Ruff); as of 23.12.2026: 0 errors in 61 checked files. Its review
  artifacts are temporary because the commit already exists when pre-push
  runs.

  `pre-push.local` is a local acceptance check, not a CI or shared-hook
  dependency: with `-SafeSummary` the gate reads the locally ignored
  `data/model_registry.yaml` and the local GGUF inventory on this machine,
  while CI runs `validate --ci`, which skips LM Studio configs and local
  GGUFs, and the shared template never reads that inventory. `.gitignore`
  only prevents tracking of those files; it does not stop the local hook
  from reading them. In SafeSummary mode the Registry validation keeps its
  existing blocking behavior; the separate GGUF-header comparison remains
  informational. Raw Registry/GGUF diagnostics and local paths are suppressed;
  only status, exit codes and counts are printed, and no detailed GGUF report
  is retained. The rest of the existing gate output is unchanged.

The extensionless files (`pre-commit`, `commit-msg`, `pre-push`) are
byte-identical copies of the shared template in
`~/.agents/references/githooks/`. Do not edit them here: changes belong in the
template and are copied. The project rules hang off the shared entry
points as `.local` adapters:

| File               | Purpose                                                                                             |
|--------------------|-----------------------------------------------------------------------------------------------------|
| `pre-commit.local` | sources `pre_commit.ps1`; sourced (not exec) so the shared hook still reaches its test-gate section |
| `pre-push.local`   | runs `pre_push.ps1` and replays Git's ref-update lines from stdin unchanged                         |
| `commit-msg.local` | passes the message path to `commit_msg.ps1`                                                         |

The shared template runs first: `pre-commit` scans staged changes with `gitleaks` and checks added text for prohibited domains (plus user paths and key patterns); `pre-push` scans the push range with `gitleaks` and checks messages, identities and added text for prohibited domains; `commit-msg` checks message and identity with the domain guard. The `.local` adapters run the project PowerShell gates afterwards; the bullet list above describes the combined effect.

`GITHOOKS_TEST_GATE=0` disables only the optional test gate from
`.githooks/test-gate.conf` (not used here); the `.local` adapters keep running.

Activation in this clone:

```powershell
git config core.hooksPath .githooks
```

The hooks are intentionally not bypassed by the normal workflow. Use
`--no-verify` only for a documented emergency, then run the skipped checks
manually before pushing.

The privacy gate blocks concrete `C:\Users\<profile>` paths in added text and
addresses using the `online.de`, `e-mail.de`, or `posteo.de` domains in commit
identities, commit messages, or added text. Portable variables such as `$HOME`
and explicit placeholders are allowed. CI runs the same history-aware check over
each base-to-head range. Push checks inspect only commits newly reachable through
the refs being pushed; they do not rewrite or audit already-published history.

## Ehemalige Bring-Schuld zum Projekt "automatisierter Benchmark-Abgleich"

Der `post-commit`-Hook, der nach jedem Commit auf `main` den Submodul-Pointer im
Projekt "automatisierter Benchmark-Abgleich" (`external/benchmarks`) hob, wurde am
21.12.2026 entfernt: Das Verbraucherprojekt hat sein Submodul am 17.12.2026 für die
öffentliche Veröffentlichung bewusst aus Index und Historie entfernt (ADR 0004
dort) und importiert die gemeinsame Identitaets- und Inventarlogik nicht mehr.
Historische Details stehen in CHANGELOG.md und MEMORIES.md.
