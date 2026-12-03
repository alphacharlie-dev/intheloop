# audit-ledger Specification

## Purpose

A tamper-evident, append-only record of every archived change: who approved it, which harness and model built it, how it was verified, and its git commit.

## Requirements

### Requirement: One record per archived change
The ledger SHALL be one JSON object per line, in `$INTHELOOP_HOME/ledger.jsonl` (default `~/.intheloop/ledger.jsonl`), shared by every project. Each archived change SHALL add one record, `"type": "change"`, identifying it by `project` (absolute path), `change`, `hash` (the approval hash), `approved` (user, the approver's git name when the approval recorded one, time, verified, reason, session, previous approvals) and `archived` (the time).

#### Scenario: A complete record
- **WHEN** `add-dark-mode` is archived after a verified approval and a clean verify
- **THEN** the ledger's last line is a `change` record for it, with `approved.verified` true

### Requirement: The ledger outlives the previous name
Until a previous `~/.apprentice/` home is moved, the ledger SHALL be read and written there, and `APPRENTICE_HOME` SHALL be accepted when `INTHELOOP_HOME` is unset.

#### Scenario: The home folder of the previous name
- **WHEN** `~/.intheloop/` does not exist but `~/.apprentice/` does, or `APPRENTICE_HOME` is set and `INTHELOOP_HOME` is not
- **THEN** the ledger is read and appended at the previous location, and its chain stays intact

### Requirement: The record says how the change was made and checked
Each record SHALL hold `harness` (from the approval record, falling back to `.intheloop/project.json`, with the version from its approval session or `unknown` — never from `PATH`), `models` (each model used in that session with its provider host, or `unknown`), `verify` (ok, test command, exit code, scenario counts), `files` (committed paths and SHA-256s), `git` (commit and dirty, or null commit and reason), and intheloop's version.

#### Scenario: Models from the session
- **WHEN** the change was built in OpenCode with DeepSeek Flash
- **THEN** the record's `models` lists the model `deepseek-flash` with the provider host `api.deepseek.com`

#### Scenario: Harness version from the session record
- **WHEN** the approval was read from a session whose record carries version `2.4.1`, while the CLI on `PATH` reports a different version or is absent
- **THEN** the ledger record holds `harness.version` `2.4.1`; if the session record holds no version, it holds `unknown`

### Requirement: Deviations recorded
Each record SHALL hold `deviations`: a list of `{what, time}` covering `--force` reasons, failed checks overridden, gate refusals, and approvals given more than once.

#### Scenario: Gate refusals count
- **WHEN** the gate refused two calls while `add-dark-mode` was active
- **THEN** its record lists both refusals as deviations, with their reasons

### Requirement: No secrets or content in the ledger
The ledger SHALL hold no prompts, no code, no spec text, no keys or tokens, and no file contents. It holds hashes, names, hosts, times and counts only. A provider is recorded by its host name, never its full URL.

#### Scenario: A provider URL with a token
- **WHEN** the harness's provider URL is `https://user:token@api.example.com/v1`
- **THEN** the record's provider host is `api.example.com`

### Requirement: Tamper evidence
Each new line SHALL carry `prev`: the SHA-256 of the previous line's exact bytes, or `null` for the first line. Lines SHALL only ever be appended, and two archives running at once SHALL NOT interleave or corrupt lines.

#### Scenario: The chain links
- **WHEN** a record is appended
- **THEN** its `prev` equals the SHA-256 of the line before it

### Requirement: Ledger audit
`intheloop ledger audit [--project <dir>]` SHALL check the chain and print `chain intact` or `chain broken at line <n>`, then one row per change with a column for each of: the change; approved by (`<name> (<account>)`, or the account alone for a record without a name); approved at; verified (`yes` or `no`); harness and models; files; verify result; commit; and the number of deviations. `--json` prints the same as JSON. A broken chain makes audit exit non-zero.

#### Scenario: Intact
- **WHEN** no line has been altered
- **THEN** audit prints `chain intact` and the table, and exits 0

#### Scenario: Who approved, and when
- **WHEN** one record holds the name `Michael Mullins` for the account `michaelmullins` and was approved at `2026-12-03T10:12:42`, and an older one holds the account only
- **THEN** the rows show `Michael Mullins (michaelmullins)` and `michaelmullins` under `APPROVED BY`, the first with `2026-12-03 10:12` under `APPROVED AT`, and `yes` or `no` under `VERIFIED`

#### Scenario: An edited line
- **WHEN** someone edits the third line of the ledger by hand
- **THEN** audit prints `chain broken at line 4` and exits non-zero

#### Scenario: One project
- **WHEN** the user runs `intheloop ledger audit --project .`
- **THEN** only that project's changes are listed, and the whole chain is still checked
