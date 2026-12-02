# Design

## Context

See proposal.md for why. apprentice v1 (the previous version) lives in its own read-only repository, and is the source for the code worth porting. The specs in this change are the contract. This document covers only how to build them, and what to take from apprentice v1.

The measurements that shape the design, from 2026-12-01, all building the same hostname app:

| Setup | Time | Notes |
|---|---|---|
| apprentice v1: Pro lead plus Flash coder | about 24 min | the coder's own work was 2 min |
| OpenCode Build agent, Pro, OpenSpec skills | 16 min | asked nothing; no coverage check |
| OpenCode Build agent, Flash, OpenSpec skills | under 5 min | found a real bug by testing; edited the user's config because the pasted brief said to |

## Goals / Non-Goals

**Goals:**
- A tool small enough to read in an afternoon: aim for under 1,500 lines of Python, plus the skill.
- Fast: the gate adds no noticeable delay (under 150 ms per call), and `verify` adds seconds, not minutes, beyond the test run.
- Works the same on Linux and macOS.

**Non-Goals:**
- Sandboxing the agent's commands. apprentice v1's `bwrap` sandbox wrapped only the coder's test runs, and it's Linux-only. The harness's own permissions and the gate cover what matters now.
- A coder pipeline, model routing, or any choice of model. The harness picks the model. A user who wants delegation uses the harness's own subagents.
- A curl installer, ZCode, Cursor or other harnesses, and Windows. Packaging comes after the first trials.
- Browser automation of its own. The agent uses the harness's browser tool when it has one.

## Decisions

### Python 3.10+, standard library only
Both harnesses call the gate as a separate process, and Python is on every Linux and macOS machine a developer uses. Using the standard library only means `pipx install` or `uv tool install` needs nothing else, and the apprentice v1 code it ports from is already Python. *Alternative:* TypeScript, which suits OpenCode's plugin system. Rejected, because Claude Code's hooks are any command, so one Python core serves both. OpenCode's plugin is a few lines of JavaScript that call it.

### One core, thin adapters per harness
```
intheloop/
  cli.py          setup, init, check, approve, verify, archive, ledger audit, gate
  project.py      project root, .intheloop/ files, the home folder, the test command
  approval.py     hashing (with the two exemptions), records, validity
  gate.py         the decision: (tool, arguments, project state) -> allow | refuse(reason)
  shellcheck.py   shell command classification for the gate
  coverage.py     scenarios from the change's delta specs; markers; manual.md
  archive.py      openspec archive, git commit, ledger record
  ledger.py       append with a lock, chain check, audit table
  harness/
    opencode.py   install/remove; session store reading; models used
    claude.py     install/remove; transcript reading; models used
  skill/          SKILL.md and references/ (copied into the harness by setup)
  adapters/
    opencode-plugin.js   tool.execute.before -> `intheloop gate --harness opencode`
```
`intheloop gate --harness <h>` reads the harness's hook payload on stdin, and answers in the form that harness expects.
- **OpenCode:** the plugin throws an `Error` carrying the reason, which blocks the tool.
- **Claude Code:** a `PreToolUse` hook on `Write|Edit|MultiEdit|NotebookEdit|Bash`, exiting 2 with the reason on stderr.

The exact payload fields come from each harness's documentation at the time of building, checked by task 4.1 and 5.1.

### What the gate looks at
- **The project root:** the nearest folder above the tool's working directory holding both `openspec/` and `.intheloop/` (a legacy `.apprentice/` counts until it is renamed). If there isn't one, allow everything.
- **Path checks** resolve symlinks and `..` before comparing.
- **Approval state:** read from `.intheloop/approvals/*.json`. A change is approved when its record exists, its hash still matches (with the exemptions), and it hasn't been archived. That's re-hashed on each call: change folders are a handful of small files.
- **Shell commands:** split on `;`, `&&`, `||` and `|`, tokenised with `shlex`, and each part matched against the never-rules, then the pre-approval write rules. Unparseable input is refused, with the reason that it can't be parsed. This is best effort, as the spec says, and a determined agent can get past it. The skill's "a refusal is a rule" covers the rest. The never-rules guard both `intheloop setup` and the previous `apprentice setup`.

### Hash exemptions
Before hashing:
- `tasks.md` has every checkbox normalised: `- [x]` and `- [X]` become `- [ ]`.
- `proposal.md` has its `## Decided without the user` section removed, from that heading to the next `## ` heading or the end of the file.

Everything else is hashed byte for byte, with the file list sorted. Port `file_digests` and `change_hash` from apprentice v1's `approval.py`, adding the normalisation.

### Reading the harness's record of the user's answer
- **Which harness:** `approve` detects the running harness from environment variables first (`CLAUDECODE=1` for Claude Code; `OPENCODE=1` or `OPENCODE_SESSION_ID` for OpenCode). If neither is set, it tries each harness that has intheloop set up and uses the one whose session record holds a verified `Approve` answer. Only if neither works does it fall back to `.intheloop/project.json`'s default harness. The approval record stores `harness`, and `archive` reads the harness name, version, and models from that harness and session (falling back to `project.json` for older approval records without `harness`).
- **OpenCode:** port apprentice v1's `approval.py` reader. That's `~/.local/share/opencode/opencode.db` (or `$XDG_DATA_HOME`), tables `session_v2` and `session_part`, question parts with `$.name = 'question'`, sessions whose directory is the project or a folder above it. Fix apprentice v1's bug: report the stored reason, not "no session to read". Models used come from the same session's messages (`model.id` and `model.providerID`). The provider's host comes from the harness config's `baseURL` for that provider, or a known default. Keys are never read. The harness version recorded at archive comes from the approval session's `version` column in `session_v2` / `session` (or `unknown`), never from `opencode` on `PATH`.
- **Claude Code:** transcripts are JSONL files under `~/.claude/projects/<the project path with / replaced by ->/`. The answer is the `AskUserQuestion` tool result whose question is `Approve plan`. Models come from the assistant messages' `model` field. The host is `api.anthropic.com`, unless the harness's settings name another base URL. The harness version recorded at archive comes from the approval transcript's top-level `version` field (or `unknown`), never from `claude` on `PATH`.
- Both: read-only SQLite connections and line-by-line JSON parsing, keeping only the fields needed.

### Where state lives
| File | What | In git |
|---|---|---|
| `.intheloop/approvals/<change>.json` | the approval record (including the harness it was read from) | yes |
| `.intheloop/project.json` | the test command, and the default harness | yes |
| `.intheloop/gate.log` | refusals | no (`init` adds it to `.gitignore`) |
| `$INTHELOOP_HOME/ledger.jsonl` | the audit ledger, shared by all projects | not in a project |

A project made under the previous name keeps its state in `.apprentice/`; every command and the gate read it there until `intheloop init` renames the folder. The same fallback applies to the home folder: until `setup` moves `~/.apprentice/` to `~/.intheloop/`, the ledger is read and written at the old location, and `APPRENTICE_HOME` is accepted when `INTHELOOP_HOME` is unset.

The ledger stays outside the project, so the record can hold the commit that contains the change. It stays the same file as apprentice v1's: intheloop appends to the existing chain, and `ledger audit` reads apprentice v1 records, showing their missing fields as `-`. Appends take an exclusive `fcntl.flock` on the file, which works on both Linux and macOS.

### Scenario coverage
- Port from apprentice v1's `openspec_plan.py`: `spec_scenarios`, `_normal`, `marker_files`, `covered_markers` and `manual_scenarios`.
- Drop everything tied to tasks and `plan.json`.
- Scenarios come from the change's own delta specs (`openspec show <change> --json --deltas-only`), so a change is judged on what it adds or modifies, not on the whole project.
- Markers count only when the single test command passed. That's coarser than apprentice v1's per-file runs, and much simpler.

### What the skill keeps from apprentice v1
- **The interview method,** from `interview.md`: restate, gather real data, turn traps into stated defaults, ask only what only the user can settle, the question categories.
- **The test traps** from `specs.md`.
- **The manual list,** and the "Decided without the user" section.
- **The report format.**

What the skill drops: everything about `plan.json`, tasks, the coder, the smoke runner and `serve`, and the two agents. The main page is rewritten around OpenSpec's own skills: propose, then popup, approve, apply, verify, archive, report.

### Testing intheloop itself
The user tests with real trials. intheloop keeps only two small automated checks:
- a table of gate decisions (tool, arguments, state → allow or refuse);
- one critical-path run: `init`, a tiny change, `approve`, `verify`, `archive` and `ledger audit` in a temporary folder.

Both run in seconds. No other suites.

## Risks / Trade-offs

- [Shell heuristics miss a write] → Best effort by design. The never-rules and the outside-project rule are the ones that matter. The rest is backed by the skill, and visible in the ledger through the git diff.
- [A harness changes its hook payload or session store] → The gate refuses with a clear reason rather than allowing. An unreadable session record gives `verified: false` with a reason, never a crash. `check` reports the harness version when the CLI is installed.
- [The gate's delay adds up over hundreds of calls] → Python start-up is about 40 ms. The gate imports only what it needs, and doesn't call `openspec` per call.
- [The agent runs `intheloop approve` without asking the user] → The approval then records `verified: false` with the reason, and the audit marks it `unverified`. Blocking that outright would make a broken session store stop all work. Revisit if trials show agents doing it.
- [Archive commits files the user didn't mean to commit] → It commits the whole project, as apprentice v1 did. The project's `.gitignore` decides, and `init` writes a sensible default.
- [A user keeps the previous name's folders] → Nothing breaks: the gate and every command read `.apprentice/` and `~/.apprentice/` until they are renamed or moved, `check` names the fix, and the ledger's chain is unchanged by the move.

## Migration Plan

1. Build intheloop in its own repository. apprentice v1 stays untouched as history.
2. The user installs intheloop (`pipx install git+https://github.com/alphacharlie-dev/intheloop` or `uv tool install`), which adds the `intheloop` command; the previous `apprentice` command can then be uninstalled.
3. `intheloop setup --harness opencode`. It shows, then removes, apprentice v1's `lead-plan` and `lead-build` agents and v1's skill, the installs made under the previous name `apprentice` (skill, plugin, hook entry), offers to move `~/.apprentice/` to `~/.intheloop/`, and installs intheloop's skill and gate.
4. Trial: the hostname prompt in a new folder after `intheloop init`, then the IPv6 change on top. Compare with the 2026-12-01 runs.
5. Rollback: `intheloop setup --harness opencode --remove`, then reinstall apprentice v1. The ledger carries on either way.

## Open Questions

- Whether to also support the Claude Code desktop app's sessions, if they're stored differently from the CLI's transcripts. That can be added to the Claude adapter later, without changing the specs.
