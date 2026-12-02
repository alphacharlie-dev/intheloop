# project-setup Specification

## Purpose

Installing intheloop into a harness, making a folder an intheloop project, and checking that everything it needs is in place.

## Requirements

### Requirement: Supported platforms and harnesses
intheloop SHALL run on Linux and macOS, and SHALL support OpenCode and Claude Code as harnesses. Any other platform or harness SHALL get a clear refusal naming what is supported, never a partial install.

#### Scenario: A supported setup
- **WHEN** the user runs `intheloop setup --harness opencode` on Linux or macOS
- **THEN** the setup proceeds

#### Scenario: An unsupported harness
- **WHEN** the user runs `intheloop setup --harness cursor`
- **THEN** intheloop exits non-zero with `unsupported harness: cursor (supported: opencode, claude)` and changes nothing

### Requirement: Setup installs the skill and the gate
`intheloop setup --harness <name>` SHALL install the intheloop skill and the edit gate for that harness, for the user (the default) or for one project (`--project <dir>`). Before writing any file the user owns, such as a harness settings file, it SHALL show the exact change and ask, unless `--yes` is given. It SHALL be idempotent.

#### Scenario: First setup shows the change
- **WHEN** the user runs `intheloop setup --harness claude` without `--yes`
- **THEN** intheloop prints the lines it will add to the harness settings file and the files it will copy, and writes nothing until the user confirms

#### Scenario: Running setup twice
- **WHEN** setup has already run and the user runs it again
- **THEN** it reports `already up to date` and changes nothing

### Requirement: Setup migrates installs from the previous versions
Setup SHALL remove, as listed changes applied on confirmation: what apprentice v1 (the previous version) installed (its `lead-plan` and `lead-build` agents, skill and permission rules), and what earlier builds installed under the previous name `apprentice` (its skill folder, the `apprentice-gate.js` plugin, the old `apprentice gate` hook entry). When `~/.apprentice/` exists and `~/.intheloop/` does not, setup SHALL offer to rename it, keeping the ledger intact.

#### Scenario: Upgrading from v1
- **WHEN** apprentice v1's `lead-plan` and `lead-build` agents exist in the OpenCode config
- **THEN** setup lists them as removals in the change it shows, and removes them once confirmed

#### Scenario: Upgrading from the previous name
- **WHEN** the harness holds installs made under the previous name `apprentice`: its skill folder, the `apprentice-gate.js` plugin, or the old `apprentice gate` hook entry in the Claude Code settings
- **THEN** setup lists each as a removal in the change it shows, and removes them once confirmed

#### Scenario: Moving the previous home folder
- **WHEN** `~/.apprentice/` exists, `~/.intheloop/` does not, and the user runs setup
- **THEN** setup lists the move in the change it shows, and renames the folder when confirmed, leaving the ledger's contents untouched so its chain stays intact

### Requirement: Setup can be undone
`intheloop setup --harness <name> --remove` SHALL remove exactly what setup installed, and nothing else, after showing the change and asking for confirmation.

#### Scenario: Removing the gate
- **WHEN** the user runs `intheloop setup --harness opencode --remove` and confirms
- **THEN** the skill and the gate are gone, and every other line of the user's configuration is unchanged

### Requirement: Init makes a project ready
`intheloop init [dir]` SHALL pick the default harness (`--harness`, else recorded, else sole set-up harness; record none when both are set up; fail when neither is), require `openspec` and `codegraph`, run `openspec init` (for both harnesses when both are set up), create `.intheloop/`, commit outside git, and then run `codegraph init`. It SHALL NOT overwrite files, SHALL rename `.apprentice/`, and SHALL name the recorded harness (or `OpenCode or Claude Code`) in `next:`.

#### Scenario: A new project
- **WHEN** the user runs `intheloop init ~/dev/notes-app` and the folder does not exist
- **THEN** the folder holds `openspec/`, the harness's OpenSpec skills, and a `.codegraph/` index listed in `.gitignore`, it is a git repository with one commit, and intheloop prints the next step naming the recorded harness (`OpenCode` or `Claude Code`)

#### Scenario: Harness inferred from setup
- **WHEN** only Claude Code has intheloop set up and the user runs `intheloop init ~/dev/notes-app` without `--harness`
- **THEN** init configures OpenSpec for Claude Code, records `claude` in `.intheloop/project.json`, and prints `next:` naming `Claude Code`

#### Scenario: Both harnesses set up without --harness
- **WHEN** both harnesses have intheloop set up, the project records no harness, and the user runs `intheloop init ~/dev/notes-app` without `--harness`
- **THEN** init configures OpenSpec for both harnesses, records no default harness, and prints `next: open <path> in OpenCode or Claude Code and describe what to build`

#### Scenario: Rerunning init in an existing project
- **WHEN** both harnesses are set up, `.intheloop/project.json` already records `claude`, and the user reruns `intheloop init` without `--harness`
- **THEN** init uses the recorded `claude` harness without asking for `--harness`

#### Scenario: Neither harness set up
- **WHEN** neither harness has intheloop set up, the project records no harness, and the user runs `intheloop init ~/dev/notes-app` without `--harness`
- **THEN** init exits non-zero asking the user to pass `--harness`, and creates nothing

#### Scenario: An existing repository
- **WHEN** the user runs `intheloop init` inside an existing git repository with commits
- **THEN** OpenSpec and CodeGraph are added, no new repository is created, and nothing is committed

#### Scenario: A project folder from the previous name
- **WHEN** the user runs `intheloop init` in a project that holds `.apprentice/` and no `.intheloop/`
- **THEN** init renames `.apprentice/` to `.intheloop/`, and the project's records keep working

### Requirement: CodeGraph is required
`intheloop init` SHALL require `codegraph` on `PATH` and run `codegraph init` (600s timeout) after any first git commit. If missing, `init` SHALL fail unchanged with `npx @colbymchenry/codegraph`. On failure or timeout, `init` SHALL state what is in place (never mentioning a first commit in an existing repo) and that rerunning finishes the job. `check` SHALL fail if missing, unindexed, or `pendingChanges` is above 0, with `codegraph sync` as the fix.

#### Scenario: Indexing at init
- **WHEN** the user runs `intheloop init` and `codegraph` is installed
- **THEN** the project has a `.codegraph/` index, and `.codegraph/` is listed in `.gitignore`

#### Scenario: CodeGraph not installed at init
- **WHEN** the user runs `intheloop init ~/dev/notes-app` and `codegraph` is not on `PATH`
- **THEN** init exits non-zero with `codegraph is not on PATH: install it with npx @colbymchenry/codegraph, then run intheloop init again`, and creates nothing

#### Scenario: CodeGraph init fails or times out in a new repository
- **WHEN** `codegraph init` exits non-zero or exceeds 600 seconds during `intheloop init` on a new folder
- **THEN** init exits non-zero stating that OpenSpec, `.intheloop/` and the first git commit are already in place and that running `intheloop init` again finishes the job; rerunning `intheloop init` after the fix indexes the project

#### Scenario: CodeGraph init fails in an existing repository
- **WHEN** `codegraph init` exits non-zero during `intheloop init` inside an existing git repository
- **THEN** init exits non-zero stating that OpenSpec and `.intheloop/` are already in place and that running `intheloop init` again finishes the job, without mentioning a first git commit

#### Scenario: CodeGraph missing or unindexed at check
- **WHEN** `codegraph` is missing from `PATH`, or the project has no `.codegraph/` folder
- **THEN** check fails with `npx @colbymchenry/codegraph` or `codegraph init` as the fix

#### Scenario: CodeGraph has pending changes at check
- **WHEN** `codegraph status --json` reports `added`, `modified`, or `removed` above 0 under `pendingChanges`
- **THEN** check fails with `codegraph sync` as the fix; when all three are 0, check reports CodeGraph as ok even if a commit happened after `lastIndexed`

### Requirement: Check names a fix for each problem
`intheloop check` SHALL check Python, git (`user.name` and `user.email`), `openspec`, the harness, CodeGraph, the installed skill and gate, and OpenSpec in the project. OpenCode SHALL count as found when either `opencode` or its session store exists, showing only any found CLI version (never a "tested" version). Each problem SHALL include its fix; check SHALL exit 0 only when all pass, and SHALL never print secrets or personal data.

#### Scenario: Git identity missing
- **WHEN** git has no `user.email`
- **THEN** check prints the problem with `git config --global user.email "<you@example.com>"` as the fix, and exits non-zero

#### Scenario: No personal data in the output
- **WHEN** git has `user.name` and `user.email` set
- **THEN** check prints `git user.name: set` and `git user.email: set`, never the values

#### Scenario: OpenCode Desktop without the CLI
- **WHEN** the project uses OpenCode, `opencode` is not on `PATH`, and OpenCode's session store exists
- **THEN** check reports the harness as ok (`opencode`) without a CLI version

#### Scenario: Fresh Desktop-only OpenCode install
- **WHEN** neither `opencode` nor OpenCode's session store exists
- **THEN** check fails with `install OpenCode, or open OpenCode Desktop once` as the fix

#### Scenario: Harness version shown without a tested version
- **WHEN** the harness CLI is installed
- **THEN** check prints the version found (for example `opencode (1.19.6)`) with no "tested" version

#### Scenario: Everything ready
- **WHEN** every item is ready
- **THEN** check prints one line per item marked ok, and exits 0

#### Scenario: A project folder from the previous name
- **WHEN** the project holds `.apprentice/` and no `.intheloop/`
- **THEN** check reports it and names `git mv .apprentice .intheloop` as the fix
