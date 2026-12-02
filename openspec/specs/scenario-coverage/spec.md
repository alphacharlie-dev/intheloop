# scenario-coverage Specification

## Purpose

Checking a change before it is archived: the project's tests pass, and every scenario in the change is covered by a test or a manual checklist entry.

## Requirements

### Requirement: Verify runs the project's tests
`intheloop verify <change>` SHALL run the project's test command from the project's folder, and report its exit code and the end of its output. A command given as `--cmd "<command>"` SHALL be saved in `.intheloop/project.json` and reused by later runs.

#### Scenario: A saved command
- **WHEN** the agent ran `intheloop verify add-dark-mode --cmd "npm test"` once before
- **THEN** a later `intheloop verify add-dark-mode` runs `npm test` again without the flag

### Requirement: A default test command
When no command has been saved, verify SHALL take it from the project: `npm test` when `package.json` defines a test script, `python3 -m pytest` when `tests/` holds Python tests, or `node --test` when there are `*.test.js` files. With none of these, verify SHALL ask for `--cmd`.

#### Scenario: A Node project
- **WHEN** `package.json` has a `test` script and no command is saved
- **THEN** verify runs `npm test`

#### Scenario: No test command
- **WHEN** the project has no recognisable tests and no saved command
- **THEN** verify exits non-zero with `no test command: pass --cmd "<command>"`

### Requirement: Every scenario of the change is covered
Verify SHALL list every scenario in the change's delta specs (ADDED and MODIFIED) as `<requirement>/<scenario>`, and count each as **automated** when a file under the project's tests holds the comment marker `scenario: <requirement>/<scenario>` and the tests passed, or **manual** when `tests/manual.md` holds `- <requirement>/<scenario>: <what to try>`. It SHALL list each uncovered scenario by name.

#### Scenario: All covered
- **WHEN** 12 scenarios have markers, 2 are in `manual.md`, and the tests pass
- **THEN** verify reports `14 scenarios: 12 automated, 2 manual`, lists the manual ones, and exits 0

#### Scenario: One uncovered
- **WHEN** the scenario `Theme/Dark mode survives a reload` has no marker and isn't in `manual.md`
- **THEN** verify exits non-zero and lists `uncovered: Theme/Dark mode survives a reload`

#### Scenario: Markers don't count when the tests fail
- **WHEN** the test command exits non-zero
- **THEN** no scenario counts as automated, and verify exits non-zero, showing the test output

### Requirement: Lenient name matching
Matching scenario names SHALL ignore case, surrounding spaces and markdown emphasis (`**`, `_`, backticks), and verify SHALL show names without that emphasis.

#### Scenario: Bold names in the manual list
- **WHEN** `manual.md` holds `- **Theme/Toggle has focus ring**: tab to the toggle`
- **THEN** the scenario `Theme/Toggle has focus ring` counts as manual, and is shown without the asterisks

### Requirement: Verify checks the approval
Verify SHALL report the state of the change's approval (valid, void, or missing, and verified or not, with the stored reason). A void or missing approval SHALL make verify exit non-zero.

#### Scenario: Not approved
- **WHEN** the change has no approval record
- **THEN** verify exits non-zero with `add-dark-mode is not approved`

### Requirement: Verify output for people and agents
Verify SHALL print a short human summary by default, and with `--json` exactly one JSON object holding `ok`, `approval`, `tests` (command and exit code), `scenarios`, `automated`, `manual` (a list of `{scenario, check}`) and `uncovered`. It SHALL change no file except under `.intheloop/`.

#### Scenario: JSON for the agent
- **WHEN** the agent runs `intheloop verify add-dark-mode --json`
- **THEN** stdout holds exactly one JSON object with those fields
