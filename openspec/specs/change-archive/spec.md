# change-archive Specification

## Purpose

Closing a verified change: OpenSpec's archive, one git commit, and an entry in the audit ledger.

## Requirements

### Requirement: Archive only what passed
`intheloop archive <change>` SHALL run the same checks as `intheloop verify <change>` first, and SHALL refuse when they fail, listing what failed. `--force "<reason>"` SHALL archive anyway, recording the reason and each failed check as deviations in the audit record.

#### Scenario: A clean archive
- **WHEN** the change is approved, the tests pass and every scenario is covered
- **THEN** archive proceeds

#### Scenario: Refused
- **WHEN** one scenario is uncovered
- **THEN** archive exits non-zero, names the uncovered scenario, and changes nothing

#### Scenario: Forced
- **WHEN** the agent runs `intheloop archive add-dark-mode --force "focus ring checked by hand, user agreed"`
- **THEN** the change is archived, and its audit record lists the reason and the uncovered scenario as deviations

### Requirement: Archive runs OpenSpec's archive
Once the checks pass, archive SHALL run `openspec archive <change> --yes`. This merges the delta specs into `openspec/specs/` and moves the change under `openspec/changes/archive/`. When OpenSpec fails, archive SHALL stop, show OpenSpec's output, and write no commit and no record.

#### Scenario: Specs updated
- **WHEN** archive succeeds
- **THEN** `openspec/specs/` holds the change's requirements, and `openspec/changes/<change>/` has moved to the archive folder

### Requirement: One git commit per change
After OpenSpec's archive, intheloop SHALL commit the whole project with the message `<change> (<first 8 hex of the approval hash>): archived by intheloop`, running `git init` first when the folder is not yet a repository. It SHALL never push. The commit SHALL include the approval record and `.intheloop/project.json`, but not `.intheloop/gate.log`, which stays untracked.

#### Scenario: Committed
- **WHEN** archive succeeds in a git repository with an identity
- **THEN** `git log -1` shows the commit with that message, and the working tree is clean apart from untracked files the project ignores

### Requirement: A failed commit does not undo the archive
When the commit fails, for example because git has no identity, the archive SHALL still stand, and the audit record SHALL hold `git: {commit: null, reason}` with the fix.

#### Scenario: No git identity
- **WHEN** git has no `user.email`
- **THEN** the change is archived, no commit is made, and the record's `git.reason` says the identity is missing, with the fix

### Requirement: Archive writes the audit record and keeps the index fresh
After the commit, archive SHALL append the change's record to the audit ledger (see audit-ledger), and print the commit, the record's position in the ledger, and the manual checklist. Last of all it SHALL print the record it wrote as a table (see below). When the project has a CodeGraph index, archive SHALL run `codegraph sync` so the next change starts from a current index. A failed sync SHALL be a note, not a failure.

#### Scenario: The finished report
- **WHEN** archive succeeds
- **THEN** it prints `archived add-dark-mode at <time> (commit <short sha>, ledger line <n>)`, followed by the manual checklist from `tests/manual.md`, and ends with the ledger table

### Requirement: Archive ends with the ledger entry as a table
After its other output, archive SHALL print the record it just appended as a two-column Markdown table (`Field`, `Value`), with one row each for Change, Approved by, Approved at, Verified approval, Harness, Model, Tests, Files, Commit, Deviations, and Ledger (the result of checking the hash chain after the append). The table SHALL show what the record holds.

#### Scenario: A verified change
- **WHEN** `add-dns-lookup-app` is archived after a verified approval by `Michael Mullins` (`michaelmullins`) in Claude Code `2.1.334`, built with `claude-opus-5-5`, with 23 scenarios of which 21 are automated and 2 manual, committed as `a3976b0`
- **THEN** the output ends with the rows `| Approved by | Michael Mullins (michaelmullins) |`, `| Verified approval | yes |`, `| Harness | Claude Code 2.1.334 |`, `| Model | claude-opus-5-5 |`, `| Tests | pass, 23/23 scenarios (21 automated, 2 manual) |`, `| Files | 23 |`, `| Commit | a3976b0 |` and `| Ledger | chain intact |`

### Requirement: What the ledger table says
Approved by SHALL be `<name> (<account>)`, or the account alone when the approval recorded no name. Verified approval SHALL be `yes`, or `no (<reason>)`. Harness SHALL be the display name (`OpenCode`, `Claude Code`) and the version, or `unknown`. Model SHALL list every model used, comma-separated, or `unknown`. Tests SHALL say `pass` or `fail`, with the scenarios covered and how many were automated and how many manual. Commit SHALL be the short SHA, or `none` with the reason.

#### Scenario: An unverified approval
- **WHEN** the approval was recorded unverified with the reason `no session record to read`, in Claude Code, whose version is not known
- **THEN** the table says `| Verified approval | no (no session record to read) |`, `| Harness | Claude Code unknown |` and `| Model | unknown |`

#### Scenario: No name, and no commit
- **WHEN** the approval record has no `name`, and the commit was skipped because git has no identity
- **THEN** `Approved by` shows the account alone, and `Commit` says `none (` followed by the reason
