#Requires -Version 7
<#
.SYNOPSIS
    Ships the current commit to the default branch via a branch and pull request.

.DESCRIPTION
    Replaces six manual steps: create a branch, reset the default branch,
    push, open a PR, wait for checks, merge, pull the default branch.

    The default branch is read from origin/HEAD (fallback 'main').

    Aborts if the working tree is dirty or a check fails; the branch then
    stays in place and nothing is merged. Without -Branch, a name is
    generated from date and time.

    Before pushing, the script shows 'git status' and waits for Enter;
    anything else aborts without pushing anything.

    Prerequisites: clean working tree, current default branch or a wave
    branch ('welle-*'), at least one commit ahead of
    origin/<default-branch>, gh authenticated.

.PARAMETER Branch
    Name of the working branch. Without a value: welle-<yyyyMMdd-HHmm>.

.PARAMETER DryRun
    Only shows what would happen (no prompt).

.EXAMPLE
    pwsh -NoProfile -File .\scripts\ship.ps1
#>
param(
    [string]$Branch = "",
    [switch]$DryRun
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Push-Location $root
try {
    function Invoke-Git([string[]]$Arguments) {
        $out = & git @Arguments 2>&1
        if ($LASTEXITCODE -ne 0) { throw "git $($Arguments -join ' ') failed:`n$out" }
        return ($out | Out-String).Trim()
    }

    # Read the default branch from origin/HEAD; fall back to 'main' if
    # origin/HEAD is missing (e.g. a nested-repo clone) or unreadable.
    $defaultBranch = 'main'
    try {
        $head = Invoke-Git @('symbolic-ref', 'refs/remotes/origin/HEAD')
        $candidate = ($head -replace 'refs/remotes/origin/', '').Trim()
        if ($candidate -and $candidate -notmatch '\s') { $defaultBranch = $candidate }
    } catch {
        # origin/HEAD not set - keep fallback 'main'
    }

    # Show status first: the requested 'git status' view before anything
    # happens.
    Write-Host '--- git status ---'
    Invoke-Git @('status', '--short', '--branch') | Write-Host

    # Block only tracked changes. Untracked files (screenshots, review/)
    # are left untouched and merely counted - they are not part of the
    # commit, and the commit is what gets shipped here.
    $dirty = Invoke-Git @('status', '--porcelain', '--untracked-files=no')
    if ($dirty) { throw "Working tree is not clean:`n$dirty" }
    $untracked = Invoke-Git @('ls-files', '--others', '--exclude-standard')
    if ($untracked) {
        $untrackedPaths = @($untracked -split "`n" | Where-Object { $_ -ne '' })
        Write-Host "Note: $($untrackedPaths.Count) untracked files are left untouched:"
        $untrackedPaths |
            Group-Object {
                $top = ($_ -split '/')[0].TrimEnd("`r").Trim('"')
                if ($_ -match '/') { "$top/" } else { $top }
            } |
            Sort-Object Count -Descending |
            ForEach-Object { Write-Host "  $($_.Name): $($_.Count)" }
    }

    $current = Invoke-Git @('rev-parse', '--abbrev-ref', 'HEAD')
    $resume = $current -ne $defaultBranch
    if ($resume -and $current -notlike 'welle-*') {
        throw "Current branch is '$current', expected '$defaultBranch' or a wave branch ('welle-*')."
    }

    $ahead = [int](Invoke-Git @('rev-list', '--count', "origin/$defaultBranch..HEAD"))
    if ($ahead -lt 1) { throw "No commit ahead of origin/$defaultBranch - nothing to ship." }

    if ($resume) {
        # Resume: an earlier run already created the branch, reset the
        # default branch, and pushed, then failed at the checks or the PR.
        # A second run must neither recreate the branch nor reset the
        # default branch again.
        $Branch = $current
    }
    elseif (-not $Branch) {
        $Branch = 'welle-' + (Get-Date -Format 'yyyyMMdd-HHmm')
    }

    $steps = if ($resume) {
        @(
            "git push -u origin $Branch",
            "gh pr list --head $Branch --state open (reuse PR number, create one otherwise)",
            "gh pr checks <number> --watch --required",
            "gh pr checks <number> --json state,name (look for FAILURE)",
            "gh pr merge <number> --merge --delete-branch (fallback: --squash if merge commits are not allowed)",
            "git switch $defaultBranch",
            "git pull --ff-only"
        )
    }
    else {
        @(
            "git branch $Branch",
            "git reset --hard origin/$defaultBranch",
            "git switch $Branch",
            "git push -u origin $Branch",
            "gh pr create --base $defaultBranch --head $Branch --fill (capture PR number from output URL; fallback: gh pr list lookup)",
            "gh pr checks <number> --watch --required",
            "gh pr checks <number> --json state,name (look for FAILURE)",
            "gh pr merge <number> --merge --delete-branch (fallback: --squash if merge commits are not allowed)",
            "git switch $defaultBranch",
            "git pull --ff-only"
        )
    }
    if ($DryRun) {
        if ($resume) { "Resuming on $Branch ($ahead commit(s) ahead of origin/$defaultBranch)" }
        else { "Branch: $Branch ($ahead commit(s)) onto $defaultBranch" }
        $steps | ForEach-Object { "  $_" }
        return
    }

    # Prompt: proceed only on Enter; anything else aborts without pushing
    # anything.
    $answer = Read-Host "Push and open a pull request on '$Branch'? [Enter = yes, anything else = abort]"
    if ($answer -ne '') { throw 'Aborted by user. Nothing was pushed.' }

    if ($resume) {
        "Resuming on $Branch ($ahead commit(s) ahead of origin/$defaultBranch)."
    }
    else {
        Invoke-Git @('branch', $Branch) | Out-Null
        Invoke-Git @('reset', '--hard', "origin/$defaultBranch") | Out-Null
        Invoke-Git @('switch', $Branch) | Out-Null
        "Branch $Branch created ($ahead commit(s))."
    }

    Invoke-Git @('push', '-u', 'origin', $Branch) | Out-Null
    "Pushed."

    # An existing open PR is reused; only without one is a new PR created.
    # Otherwise the second run would fail with "already exists".
    $existing = (& gh pr list --head $Branch --state open --json number --jq '.[0].number' | Out-String).Trim()
    # Die PR-Nummer wird ab hier explizit mitgefuehrt: Checks und Merge
    # laufen per Nummer, nicht per Branch-Suche. Der frisch erstellte PR
    # war ueber die Branch-Suche naemlich nicht auffindbar (Merge-Fehler
    # vom 17.12.2026) - alle Folgeschritte brauchen die Nummer direkt.
    if ($existing) {
        $prNumber = $existing
        "Reusing PR #$prNumber."
    }
    else {
        $created = (& gh pr create --base $defaultBranch --head $Branch --fill | Out-String).Trim()
        if ($LASTEXITCODE -ne 0) { throw 'Could not create PR.' }
        if ($created -match '/pull/(\d+)') {
            $prNumber = $Matches[1]
        }
        else {
            # Fallback: Lookup wie oben, bis ~30 s in Schleife - Nummer
            # muss vor den Checks feststehen.
            $lookupDeadline = (Get-Date).AddSeconds(30)
            while (-not $prNumber -and (Get-Date) -lt $lookupDeadline) {
                $prNumber = (& gh pr list --head $Branch --state open --json number --jq '.[0].number' | Out-String).Trim()
                if (-not $prNumber) { Start-Sleep -Seconds 3 }
            }
            if (-not $prNumber) { throw "Could not determine PR number for branch $Branch (create output: $created)." }
        }
        "Created PR #$prNumber."
    }

    # Only required checks block. GitHub occasionally leaves a finished
    # job stuck on "in_progress" - status and conclusion contradict each
    # other, and --watch without --required then waits forever (incident
    # 2026-11-21, job "Zeilenenden und BOM"). A failure among the optional
    # checks still counts.
    # Right after the push the checks are not registered yet; gh then
    # reports "no checks reported" (or with --required "no required checks
    # reported") and exits 1. That is not a failure, just too early - so
    # wait and retry (max. 3 minutes). Any other exit code is a real
    # result and aborts immediately.
    # If required-checks resolution is unavailable (plan limit on private
    # repos: rulesets need a paid plan; or token scope), fall back to
    # watching all checks - a superset, never weaker.
    # AI-IDE-Hints is private on the free plan: rulesets and branch
    # protection are unavailable there (API 403), so this fallback is the
    # normal case for the parent repo, not an exception.
    $deadline = (Get-Date).AddMinutes(3)
    $requiredGrace = (Get-Date).AddSeconds(60)
    $useAllChecks = $false
    # Probe the capability once instead of waiting for the grace window.
    # The rulesets endpoint answers 403 on private repos without a paid
    # plan (AI-IDE-Hints), so no required checks can exist there. Token
    # scope errors are treated the same way; watching all checks is a
    # superset, never weaker.
    $null = (& gh api 'repos/{owner}/{repo}/rulesets' 2>&1)
    if ($LASTEXITCODE -ne 0) {
        $useAllChecks = $true
        Write-Host 'Rulesets unavailable; watching all checks instead.'
    }
    while ($true) {
        $watchArgs = @('pr', 'checks', $prNumber, '--watch')
        if (-not $useAllChecks) { $watchArgs += '--required' }
        $report = (& gh @watchArgs 2>&1 | Out-String)
        if ($LASTEXITCODE -eq 0) { break }
        $checksUnavailable = $report -match 'Resource not accessible|Upgrade to GitHub Pro'
        if ($checksUnavailable -and -not $useAllChecks) {
            $useAllChecks = $true
            Write-Host 'Required-checks resolution unavailable; watching all checks instead.'
        }
        # Persistently "no required checks reported" past the grace window
        # means the repo has no required checks configured (e.g. a private
        # repo on the free plan, where rulesets are unavailable) - fall
        # back to watching all checks, a superset that is never weaker.
        if (-not $useAllChecks -and ($report -match 'no required checks reported') -and ((Get-Date) -gt $requiredGrace)) {
            $useAllChecks = $true
            Write-Host 'No required checks configured; watching all checks instead.'
        }
        # Transient network errors (connect timeouts, resets, EOF) are not
        # results - retry them within the deadline like 'checks reported'.
        $transient = $report -match 'dial tcp|connection reset|EOF|TLS handshake|timed out|timeout|server misbehaving|no such host'
        if ((($report -notmatch 'checks reported') -and (-not $checksUnavailable) -and (-not $transient)) -or ((Get-Date) -gt $deadline)) {
            throw "Required checks did not pass. Branch $Branch is left in place; $defaultBranch is unchanged.`n$($report.Trim())"
        }
        Start-Sleep -Seconds 5
    }

    $failed = & gh pr checks $prNumber --json state,name --jq '[.[] | select(.state == "FAILURE") | .name] | join(", ")'
    if ($failed) {
        throw "Check failed: $failed. Branch $Branch is left in place; $defaultBranch is unchanged."
    }

    # Use the PR number determined explicitly above directly here; no
    # new lookup - after --delete-branch the branch ref may be gone and
    # gh could then no longer resolve it.

    # Wait for the branch policy to report CLEAN before merging. Checks
    # can be green while mergeStateStatus is still BLOCKED: the policy
    # lags behind the --watch check above (seen twice on 2026-12-18,
    # PRs #10 and #11 - 'gh pr merge' then failed with "the base branch
    # policy prohibits the merge" although the PR was in fact mergeable).
    # Poll mergeable/mergeStateStatus with the explicit PR number until
    # both report ready. CONFLICTING/DIRTY and a BEHIND branch can never
    # heal by waiting, so they abort at once instead of polling.
    function Resolve-MergeReadiness {
        param([string]$Mergeable, [string]$MergeStateStatus)
        if ($Mergeable -eq 'CONFLICTING' -or $MergeStateStatus -eq 'DIRTY') { return 'abort-conflict' }
        if ($MergeStateStatus -eq 'BEHIND') { return 'abort-behind' }
        if ($Mergeable -eq 'MERGEABLE' -and $MergeStateStatus -eq 'CLEAN') { return 'ready' }
        return 'poll'
    }

    $mergeDeadline = (Get-Date).AddMinutes(3)
    $lastMergeable = 'UNKNOWN'
    $lastMergeStateStatus = 'UNKNOWN'
    $mergeReady = $false
    while (-not $mergeReady) {
        $view = (& gh pr view $prNumber --json mergeable,mergeStateStatus 2>&1 | Out-String).Trim()
        if ($LASTEXITCODE -eq 0) {
            try {
                $prView = $view | ConvertFrom-Json
                if ($prView.mergeable) { $lastMergeable = [string]$prView.mergeable }
                if ($prView.mergeStateStatus) { $lastMergeStateStatus = [string]$prView.mergeStateStatus }
            } catch {
                # Unparseable answer: keep the last known state and poll on.
            }
        }
        # On a gh failure the last known state is kept and polled until
        # the deadline below decides.
        $decision = Resolve-MergeReadiness -Mergeable $lastMergeable -MergeStateStatus $lastMergeStateStatus
        if ($decision -eq 'ready') {
            $mergeReady = $true
        }
        elseif ($decision -eq 'abort-conflict') {
            throw "PR #$prNumber cannot be merged (mergeable=$lastMergeable, mergeStateStatus=$lastMergeStateStatus) - resolve the conflict first; polling cannot heal this. Branch $Branch is left in place; $defaultBranch is unchanged."
        }
        elseif ($decision -eq 'abort-behind') {
            throw "PR #$prNumber is BEHIND $defaultBranch (mergeable=$lastMergeable, mergeStateStatus=$lastMergeStateStatus) - branch $Branch is behind the base and must be updated first; this script does not update it automatically. Branch $Branch is left in place; $defaultBranch is unchanged."
        }
        elseif ((Get-Date) -ge $mergeDeadline) {
            throw "Timed out waiting for PR #$prNumber to become mergeable (last mergeable=$lastMergeable, mergeStateStatus=$lastMergeStateStatus). Branch $Branch is left in place; $defaultBranch is unchanged."
        }
        else {
            Start-Sleep -Seconds 10
        }
    }

    $mergeOut = (& gh pr merge $prNumber --merge --delete-branch 2>&1 | Out-String)
    if ($LASTEXITCODE -ne 0 -and $mergeOut -match 'Merge commits are not allowed') {
        Write-Host 'Merge commits not allowed; retrying with --squash.'
        $mergeOut = (& gh pr merge $prNumber --squash --delete-branch 2>&1 | Out-String)
    }
    if ($mergeOut.Trim()) { Write-Host $mergeOut.Trim() }
    if ($LASTEXITCODE -ne 0) {
        # gh exits non-zero when the merge succeeded but the branch
        # cleanup failed - e.g. a local change blocked the switch to the
        # default branch. Only a PR that is not MERGED is a failed merge.
        $state = if ($prNumber -match '^\d+$') {
            (& gh pr view $prNumber --json state --jq '.state' | Out-String).Trim()
        }
        else { 'UNKNOWN' }
        if ($state -ne 'MERGED') {
            throw "Merge failed (PR state: $state). Branch $Branch is left in place; $defaultBranch is unchanged."
        }
        Write-Host 'PR is merged; branch cleanup failed (local changes?).'
    }

    try {
        Invoke-Git @('switch', $defaultBranch) | Out-Null
        Invoke-Git @('pull', '--ff-only') | Out-Null
    } catch {
        Write-Host "PR merged, but the local checkout was not updated: $($_.Exception.Message)"
        Write-Host "Resolve the local changes, then run: git switch $defaultBranch; git pull --ff-only"
        return
    }
    # Lokalen Wave-Branch aufraeumen, falls gh --delete-branch ihn nicht
    # schon entfernt hat; -d verweigert Unmerged, Fehler folgenlos.
    try { Invoke-Git @('branch', '-d', $Branch) 2>$null | Out-Null } catch { }
    "Done: $Branch merged, $defaultBranch pulled."
} finally {
    Pop-Location
}
