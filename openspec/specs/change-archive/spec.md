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
After the commit, archive SHALL append the change's record to the audit ledger (see audit-ledger), and print the commit, the record's position in the ledger, and the manual checklist. When the project has a CodeGraph index, archive SHALL run `codegraph sync` so the next change starts from a current index. A failed sync SHALL be a note, not a failure.

#### Scenario: The finished report
- **WHEN** archive succeeds
- **THEN** it prints `archived add-dark-mode at <time> (commit <short sha>, ledger line <n>)`, followed by the manual checklist from `tests/manual.md`
