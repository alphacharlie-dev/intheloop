# edit-gate Specification

## Purpose

The guard inside the harness that stops the agent writing code before approval, writing outside the project, or running deploys, pushes, installs and bulk deletes.

## Requirements

### Requirement: The gate sees every agent edit and command
The gate SHALL run inside the harness before each of the agent's file-writing tool calls (write, edit, patch, or the harness's equivalents) and each shell command. It SHALL either allow the call, or refuse it with a one-line reason the agent sees. It SHALL apply only to the agent's tool calls, never to the user's own edits. A gate that fails internally SHALL refuse, and say so, rather than allow.

#### Scenario: A refusal the agent can read
- **WHEN** the gate refuses a call
- **THEN** the agent receives `intheloop gate: <reason>`, and the call does not run

#### Scenario: The gate breaks
- **WHEN** the gate can't read the project state, for example because a record is corrupt
- **THEN** it refuses with `intheloop gate: cannot read the project state (<detail>); run intheloop check`

### Requirement: Only in intheloop projects
The gate SHALL act only when the working directory is inside an intheloop project: the nearest folder above it that holds both `openspec/` and `.intheloop/` — a legacy `.apprentice/` counts too — which `intheloop init` creates. Anywhere else, the gate SHALL allow every call, so other work in the same harness is unaffected.

#### Scenario: Another repository
- **WHEN** the agent works in a folder with no intheloop project above it, and runs `git push`
- **THEN** the gate allows it

#### Scenario: A project from the previous name
- **WHEN** the folder above holds `openspec/` and `.apprentice/`, and no `.intheloop/`
- **THEN** the gate still applies to every call

### Requirement: Nothing outside the project
At all times, the gate SHALL refuse a file write whose resolved path, after following symlinks, lies outside the project root, and a shell command that plainly writes outside it. The project root is the nearest folder above the working directory that holds `openspec/`. This covers the user's configuration files, other projects, and the home folder. The system temporary folder and Claude Code's plans folder (`~/.claude/plans/`) are the exceptions.

#### Scenario: Editing the harness's config
- **WHEN** the agent tries to edit `~/.config/opencode/opencode.json`
- **THEN** the gate refuses with `outside the project: ~/.config/opencode/opencode.json`

#### Scenario: Scratch files
- **WHEN** the agent writes a throwaway script under the system temporary folder
- **THEN** the gate allows it

#### Scenario: Claude Code's plan file
- **WHEN** the agent writes a plan file under `~/.claude/plans/`
- **THEN** the gate allows it

### Requirement: No code before approval
While no change in the project has a valid approval, the gate SHALL allow file writes only under `openspec/`. Reads, `openspec` commands, `intheloop` commands, and network reads that print to the terminal SHALL stay allowed.

#### Scenario: Drafting the change
- **WHEN** no change is approved, and the agent writes `openspec/changes/add-dark-mode/proposal.md`
- **THEN** the gate allows it

#### Scenario: Writing code too early
- **WHEN** no change is approved, and the agent writes `src/app.js`
- **THEN** the gate refuses with `no approved change yet: draft the change, ask the user, then run intheloop approve <change>`

#### Scenario: After an archive
- **WHEN** the project's last change `add-dark-mode` is archived, no other change is approved, and the agent writes `src/app.js`
- **THEN** the gate refuses with `no approved change: add-dark-mode is archived; draft a new change, ask the user, then run intheloop approve <change>`

#### Scenario: Approved
- **WHEN** a change has a valid approval
- **THEN** the gate allows writes anywhere in the project, subject to the other requirements

### Requirement: Shell writes before approval
While no change is approved, the gate SHALL refuse shell commands that plainly write files outside `openspec/`: output redirection to a file, `tee`, `sed -i`, `cp`, `mv`, `rm`, `touch`, `mkdir`, `ln`, `curl -o` and `wget -O`. This check is best effort, documented as such: it stops an agent drifting into the build, not a determined one.

#### Scenario: Going round the refusal
- **WHEN** no change is approved, and the agent runs `cat > src/app.js <<EOF`
- **THEN** the gate refuses with `no approved change yet: draft the change, ask the user, then run intheloop approve <change>`

#### Scenario: Writing a draft through the shell
- **WHEN** no change is approved, and the agent runs `mkdir -p openspec/changes/add-dark-mode/specs/theme`
- **THEN** the gate allows it

### Requirement: Approved change files are frozen
While a change has a valid approval, the gate SHALL refuse writes to that change's files, except `tasks.md` and `proposal.md`, whose exempt edits are defined by change-approval. Changing an approved plan means a new approval.

#### Scenario: Editing an approved spec
- **WHEN** `add-dark-mode` is approved, and the agent edits `openspec/changes/add-dark-mode/specs/theme/spec.md`
- **THEN** the gate refuses with `add-dark-mode is approved: changing its specs needs a new approval (revise, ask, approve)`

### Requirement: Never deploy, publish, push or install
At all times, the gate SHALL refuse shell commands that deploy, publish, push, install packages, or elevate privileges: `git push`, `npm publish`, `npm install` or `npm i` with a package name, `pip install`, `brew install`, `apt`, `sudo`, `wrangler deploy`, and their common equivalents.

#### Scenario: A push
- **WHEN** the agent runs `git push origin main`
- **THEN** the gate refuses with `never push: the user pushes`

#### Scenario: Adding a package
- **WHEN** the agent runs `npm install left-pad`
- **THEN** the gate refuses with `never install packages: ask the user`

### Requirement: The project's own dependencies
After approval, the gate SHALL allow installing the project's own declared dependencies: `npm install` or `npm ci` with no package name, and `pip install -r requirements.txt` inside a virtual environment in the project.

#### Scenario: Restoring dependencies
- **WHEN** a change is approved, and the agent runs `npm ci`
- **THEN** the gate allows it

### Requirement: Never delete in bulk, pipe to a shell, or touch the guards
At all times, the gate SHALL refuse recursive or forced deletes (`rm -r`, `rm -f`, `find -delete`) outside the system temporary folder, piping a download into a shell, key-file reads, and changes to the gate or skill (`intheloop setup`, harness settings files holding the gate hook or plugin, and the intheloop skill folder). Other files in `.claude/` and `.opencode/` SHALL NOT be refused as guard files.

#### Scenario: A recursive delete
- **WHEN** the agent runs `rm -rf build`
- **THEN** the gate refuses with `no recursive or forced deletes: remove files one by one, or ask the user`

#### Scenario: Clearing a scratch folder
- **WHEN** the agent runs `rm -rf /tmp/opencode/scratch`
- **THEN** the gate allows it

#### Scenario: A delete that could reach outside
- **WHEN** the agent runs `rm -rf /tmp/$DIR` or `rm -rf /tmp`
- **THEN** the gate refuses with `no recursive or forced deletes: remove files one by one, or ask the user`

#### Scenario: Disabling the gate
- **WHEN** the agent runs `intheloop setup --harness opencode --remove`
- **THEN** the gate refuses with `the gate and the skill are the user's to change`

#### Scenario: Non-guard files in harness folders
- **WHEN** a change is approved, and the agent writes `.claude/launch.json`
- **THEN** the gate allows it

### Requirement: Refusals are recorded
Each refusal SHALL be appended to `.intheloop/gate.log` in the project (a legacy `.apprentice/gate.log` until the folder is renamed), with the time, the active change if any, the reason, and the first 200 characters of the refused call, with anything that looks like a secret masked. The change's audit record counts these refusals.

#### Scenario: A refusal is logged
- **WHEN** the gate refuses a call
- **THEN** `.intheloop/gate.log` gains one line holding the time, change, reason and the masked call
