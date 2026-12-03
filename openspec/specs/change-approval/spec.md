# change-approval Specification

## Purpose

Recording the user's approval of a change, checked against the user's own answer in the harness's session record, so that the approval is verified rather than claimed.

## Requirements

### Requirement: Approve records exactly what was approved
`intheloop approve <change>` SHALL validate the change with `openspec validate --strict`, then record, in `.intheloop/approvals/<change>.json` in the project: the change name, the harness the approval was read from, a SHA-256 hash for each file of the change folder, one hash over all of them, the OS user, the approver's git name when git has one (see below), the time, and the verification result (see below). Approve SHALL refuse a change that doesn't validate, naming OpenSpec's errors.

#### Scenario: A valid change
- **WHEN** the agent runs `intheloop approve add-dark-mode` on a change that validates
- **THEN** the approval record exists, and approve prints `approved add-dark-mode (<first 8 hex of the hash>)` with the verification result

#### Scenario: An invalid change
- **WHEN** the change fails `openspec validate --strict`
- **THEN** approve exits non-zero, prints OpenSpec's errors, and records nothing

### Requirement: The approver's name comes from git
Approve SHALL record as `name` the name git resolves for the project, read with `git config user.name` in the project folder, so that a name set for the project counts before one set for the user. When git has no name, the record SHALL carry no `name`, and approve SHALL still succeed. Records written before the name was recorded SHALL still be read, by account only.

#### Scenario: A name is set
- **WHEN** git resolves `user.name` to `Michael Mullins` for the project
- **THEN** the approval record holds `name: "Michael Mullins"` next to `user`, the account

#### Scenario: A name set for the project
- **WHEN** the project's own git configuration sets `user.name` to `Ada Lovelace`, and the user's global configuration says `Trial User`
- **THEN** the record's `name` is `Ada Lovelace`

#### Scenario: No name is set
- **WHEN** git resolves no `user.name` for the project
- **THEN** approve still succeeds, and the record holds `user` with no `name`

### Requirement: What does not void an approval
An approval SHALL stay valid while the change files hash the same, ignoring two kinds of edit that belong to the build: the state of task checkboxes in `tasks.md` (`- [ ]` and `- [x]` hash alike), and the `## Decided without the user` section of `proposal.md`, from its heading to the next `## ` heading or the end. Any other edit to any file of the change, including adding or removing a file, SHALL void the approval.

#### Scenario: Ticking tasks during the build
- **WHEN** the agent ticks `- [x] 1.1` in `tasks.md` after approval
- **THEN** the approval is still valid

#### Scenario: Recording decisions before archive
- **WHEN** the agent adds a `## Decided without the user` section to `proposal.md`
- **THEN** the approval is still valid

#### Scenario: Changing a requirement after approval
- **WHEN** any requirement or scenario text in the change's specs is edited after approval
- **THEN** the approval is void, and `intheloop verify`, `intheloop archive` and the edit gate all report `approval of <change> is void: <file> changed since <time>`

### Requirement: The approval is checked against the user's own answer
Approve SHALL resolve the harness from environment variables (`CLAUDECODE=1`; `OPENCODE=1` or `OPENCODE_SESSION_ID`), else by probing set-up harnesses for a verified `Approve` answer, else `.intheloop/project.json`, else `unknown`. Claude Code lookup SHALL match Claude Code's project-path slug rule. It SHALL check for an `Approve` answer to `Approve plan` after the last edit, recording `harness`, `verified: true`, `session`, and `answer_time`.

#### Scenario: Approved in the popup
- **WHEN** the user picked `Approve` in the popup for `add-dark-mode`, and the change has not changed since
- **THEN** the record says `verified: true`

#### Scenario: Approved in a different harness than project.json
- **WHEN** `.intheloop/project.json` records `opencode`, and the user approves `add-dark-mode` in Claude Code
- **THEN** approve detects Claude Code (via `CLAUDECODE=1` or by finding the answer in Claude Code's transcript), records `harness: "claude"` and `verified: true`

#### Scenario: Claude Code project path with spaces, dots, or long names
- **WHEN** the project path contains spaces or dots (for example `/Volumes/Obsidian/01 Projects/Dev/test.app`) or exceeds 200 characters
- **THEN** approve locates the Claude Code transcript folder using Claude Code's slug rule and verifies the approval

#### Scenario: Harness unknown when no default is recorded
- **WHEN** `.intheloop/project.json` records no default harness and neither environment variables nor session records identify the harness
- **THEN** approve records `harness: "unknown"` and `verified: false`

### Requirement: An unverified approval still records, with its real reason
When no matching `Approve` answer is found, approve SHALL still succeed. The record SHALL say `verified: false` with the precise reason: no session record to read, no approval question, an answer other than Approve, or the change was edited after the answer. Every later report SHALL show that stored reason.

#### Scenario: Edited after the answer
- **WHEN** the agent edited a spec after the user's `Approve`, then ran approve
- **THEN** the record says `verified: false`, with the reason `the change was edited after the answer`, and every later report shows that reason, not a generic one

#### Scenario: A harness with no readable record
- **WHEN** the harness's session record can't be found or read
- **THEN** the record says `verified: false`, with the reason `no session record to read`

### Requirement: The session record is read narrowly
Approve SHALL read only the question-tool entries of the harness's session record, and SHALL never print or store anything else from it.

#### Scenario: Other content untouched
- **WHEN** approve reads an OpenCode session that also holds code and messages
- **THEN** the approval record holds only the session id, the question's answer and its time

### Requirement: Re-approval after a revision
Approving a change again SHALL replace its previous approval record. The previous record's hash and time SHALL be kept in the new record's `previous` list, so the ledger shows every revision.

#### Scenario: The user asks for a change
- **WHEN** the user answers `Change something`, the agent revises the change, the user approves, and the agent runs approve again
- **THEN** the new record is valid, and its `previous` list holds the first approval's hash and time
