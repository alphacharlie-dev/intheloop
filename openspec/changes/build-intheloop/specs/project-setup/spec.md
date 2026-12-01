## ADDED Requirements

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
`intheloop init [dir]` SHALL create the folder if needed, run `openspec init` for the harness with project scope, create `.intheloop/` (which marks the project for the gate), and, outside a git repository, run `git init` and make a first commit so the harness can open it at once. Init SHALL NOT overwrite existing files. In a project that holds a legacy `.apprentice/` and no `.intheloop/`, init SHALL rename the folder to `.intheloop/` (with `git mv` inside a repository).

#### Scenario: A new project
- **WHEN** the user runs `intheloop init ~/dev/notes-app` and the folder does not exist
- **THEN** the folder holds `openspec/` and the harness's OpenSpec skills, it is a git repository with one commit, and intheloop prints the next step (open the folder in the harness and describe the app)

#### Scenario: An existing repository
- **WHEN** the user runs `intheloop init` inside an existing git repository with commits
- **THEN** OpenSpec is added, no new repository is created, and nothing is committed

#### Scenario: A project folder from the previous name
- **WHEN** the user runs `intheloop init` in a project that holds `.apprentice/` and no `.intheloop/`
- **THEN** init renames `.apprentice/` to `.intheloop/`, and the project's records keep working

### Requirement: CodeGraph is opt-in
When the `codegraph` command is installed, `intheloop init --codegraph` SHALL also index the project (`codegraph init`). Without the flag, init SHALL NOT index, because indexing is the user's decision. `intheloop check` SHALL report whether the project is indexed, and whether its index is behind the last commit.

#### Scenario: Indexing at init
- **WHEN** the user runs `intheloop init --codegraph` and `codegraph` is installed
- **THEN** the project has a `.codegraph/` index, and `.codegraph/` is listed in `.gitignore`

#### Scenario: CodeGraph not installed
- **WHEN** the user runs `intheloop init --codegraph` and `codegraph` is not installed
- **THEN** init completes without an index, and prints that `codegraph` is not installed

### Requirement: Check names a fix for each problem
`intheloop check` SHALL report, for the current project and harness, whether each of these is ready: Python's version, git with `user.name` and `user.email`, the `openspec` command, the harness, the installed skill and gate (and whether they are current), and OpenSpec in the project. Each problem SHALL come with the command or action that fixes it. Check SHALL exit 0 only when nothing is missing, and SHALL never print a secret, or the user's name or email.

#### Scenario: Git identity missing
- **WHEN** git has no `user.email`
- **THEN** check prints the problem with `git config --global user.email "<you@example.com>"` as the fix, and exits non-zero

#### Scenario: No personal data in the output
- **WHEN** git has `user.name` and `user.email` set
- **THEN** check prints `git user.name: set` and `git user.email: set`, never the values

#### Scenario: Everything ready
- **WHEN** every item is ready
- **THEN** check prints one line per item marked ok, and exits 0

#### Scenario: A project folder from the previous name
- **WHEN** the project holds `.apprentice/` and no `.intheloop/`
- **THEN** check reports it and names `git mv .apprentice .intheloop` as the fix
