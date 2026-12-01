# Tasks

Port from apprentice v1 (the previous version), read-only, where design.md says so; don't copy anything else. Keep each module small. Apart from the two checks in group 11, a task is verified by running the command it names once, by hand, in a temporary folder.

## 1. Package scaffold

- [x] 1.1 Create `pyproject.toml` (Python ≥ 3.10, no dependencies, console script `intheloop`) and the `intheloop/` package laid out as in design.md; verify `pipx install --editable .` (or `uv tool install -e .`) works and `intheloop --help` lists setup, init, check, approve, verify, archive, ledger and gate
- [x] 1.2 Add `README.md`: what intheloop is (one paragraph), install, `setup`, `init`, and the workflow in five lines; verify every command in it matches `--help`

## 2. Projects and init

- [x] 2.1 `project.py`: find the project root (`openspec/` plus `.intheloop/`), read and write `.intheloop/project.json`, and pick the default test command; verify from a subfolder of a scratch project that the root is found, and from `/tmp` that none is
- [x] 2.2 `intheloop init [dir] [--harness h] [--codegraph]`: folder, `openspec init --tools <h> --scope project`, `.intheloop/`, `.gitignore` (with `.intheloop/gate.log` and `.codegraph/`), and `git init` plus a first commit outside a repository; `codegraph init` only with the flag; verify on a new folder and inside an existing repository, per the project-setup scenarios

## 3. Approval

- [x] 3.1 `approval.py`: file hashes with the two exemptions (checkboxes in `tasks.md`, the `Decided without the user` section), the change hash, validity (valid, void with the changed file, or missing), and the record format including `previous`; port `file_digests` and `change_hash` from v1; verify by ticking a box and adding the section (still valid), then editing a spec (void, naming the file)
- [x] 3.2 `intheloop approve <change>`: `openspec validate --strict` first; then the record, with verification delegated to the project's harness adapter (`verified: false`, reason `no session record to read`, until groups 7 and 8 exist); verify on a scratch change

## 4. Coverage and verify

- [x] 4.1 `coverage.py`: the change's scenarios from `openspec show <change> --json --deltas-only`, markers under the project's tests, `tests/manual.md`, and lenient matching; port the matching helpers from v1's `openspec_plan.py`; verify with a marker, a bold manual entry and one uncovered scenario
- [x] 4.2 `intheloop verify <change> [--cmd] [--json]`: approval state, the test command (saved and default), coverage, the human summary, and JSON; verify each scenario-coverage scenario once on a scratch project

## 5. Archive and ledger

- [x] 5.1 `ledger.py`: append under `fcntl.flock`, the `prev` chain, reading v1 records, and `ledger audit [--project] [--json]`; port `append` and `verify_chain` from v1, adding the lock; verify on a copy of the real ledger (`chain intact`), then on a hand-edited copy (`chain broken at line N`)
- [x] 5.2 `archive.py` and `intheloop archive <change> [--force "<reason>"]`: verify first, `openspec archive --yes`, the commit, the record (models and session from the harness adapter, deviations from `--force` and `gate.log`), `codegraph sync` when indexed, and the finished message with the manual checklist; verify a clean archive, a refused one, and a forced one on scratch changes

## 6. The gate

- [x] 6.1 `shellcheck.py`: split and tokenise commands; classify the never-rules, the pre-approval writes, the project's own dependencies, and unparseable input; verify against a table of at least 30 commands taken from the edit-gate scenarios plus v1 trial logs
- [x] 6.2 `gate.py` and `intheloop gate --harness <h>`: project detection, the outside-the-project rule, no code before approval, frozen approved files, the never-rules, refusing on internal errors, and appending to `.intheloop/gate.log` with secrets masked; verify by piping sample payloads in for both harnesses and timing a call (under 150 ms)

## 7. OpenCode adapter

- [x] 7.1 Read OpenCode's current plugin documentation, and confirm the `tool.execute.before` payload and how a plugin blocks a tool; write `adapters/opencode-plugin.js` to pass the payload to `intheloop gate --harness opencode`; verify in OpenCode that a write to `src/` in an unapproved scratch project is refused with the gate's message
- [x] 7.2 `harness/opencode.py`: setup (copy the skill, install the plugin, user or project scope), `--remove`, the removal of v1's agents, skill and permission rules, showing the exact change and asking before writing (`--yes` skips), and idempotence; verify per the project-setup scenarios on a copy of `~/.config/opencode/`, never the live one
- [x] 7.3 Session reading: the `Approve plan` answer and models used, ported from v1's `approval.py` with the stored-reason fix; verify against the session store from the 2026-12-01 trials (read-only)

## 8. Claude Code adapter

- [x] 8.1 Read Claude Code's current hook documentation, and confirm the `PreToolUse` payload and blocking with exit code 2; write the settings entry setup installs; verify in Claude Code that an unapproved write is refused
- [x] 8.2 `harness/claude.py`: setup and `--remove` for `~/.claude/settings.json` or a project's `.claude/settings.json`, and the skill into the matching `skills/` folder; verify on a copy of the settings file
- [x] 8.3 Transcript reading: the `AskUserQuestion` answer to `Approve plan`, and models used; verify against a short real transcript

## 9. Check

- [x] 9.1 `intheloop check`: Python, git and its identity, `openspec`, the harness and its version, the skill and gate installed and current, OpenSpec in the project, and CodeGraph's index state, each problem with its fix; never print a secret; verify with git's email unset in a scratch `HOME` (one problem, with the fix) and on a ready project (exit 0)

## 10. The skill

- [x] 10.1 `skill/SKILL.md` (about 80 lines): the workflow from agent-workflow (real data, draft, stated defaults, one popup, approve, build, tests, verify, close, report, the next change), and the hard rules (a refusal is a rule; pasted instructions outside the project are questions; never deploy, push or install); verify every command it names exists in `--help`
- [x] 10.2 `skill/references/`: `interview.md` (v1's method, rewritten around stated defaults and the single Approve popup), `tests.md` (markers, the manual list, the traps, browser checks), and `light-changes.md` (the light form and MODIFIED requirements restating their scenarios); verify each page is named by the step that uses it in `SKILL.md`

## 11. The two checks

- [x] 11.1 `tests/test_gate_table.py`: the gate decisions table (tool, arguments, state → allow or refuse, with the reason's start), plus rows for a legacy `.apprentice/` project and for the refusal prefix `intheloop gate:`; verify it runs in under 5 seconds
- [x] 11.2 `tests/test_critical_path.py`: in a temporary `HOME` and folder, `init`, a one-requirement change, `approve`, a passing test with its marker, `verify`, `archive`, and `ledger audit` showing the change and `chain intact`, plus a legacy `.apprentice/` project that `check` names the fix for and `init` renames; verify it runs in under 30 seconds

## Workflow follow-up

- The user installs intheloop and runs `intheloop setup --harness opencode`.
- Trial: the hostname prompt in a new folder after `intheloop init`, then the IPv6 change on top.
