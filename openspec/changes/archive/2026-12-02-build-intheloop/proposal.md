# Proposal

## Why

On 2026-12-01 the same small app was built three ways. apprentice v1 (the previous version) — a lead model planning for a coder model through its own pipeline — took about 24 minutes. Plain OpenCode with DeepSeek V4 Pro and OpenSpec's own skills took 16. Plain OpenCode with DeepSeek Flash alone took under 5, and it found a real bug the others missed. The harness and OpenSpec already run the whole loop: propose, approve, build, test, archive, commit. apprentice v1 duplicated that loop more slowly, with about 7,000 lines built for a weak local coder we no longer use.

What no harness gives on its own is what intheloop keeps:
- an **enforced approval**: no code before the user approves a fixed set of change files, and a record of that approval;
- **proof that every scenario is tested or on a manual checklist**;
- an **audit record** per change: which models wrote it, where data went, who approved what, how it was checked, and what deviated. Each change is one git commit, in a tamper-evident ledger.

## What Changes

- The project is named **intheloop** ("In the Loop"); it was built first as "apprentice v2" and renamed before release because the old name clashed on GitHub and PyPI. The command, package, skill, plugin, `.intheloop/` project folder and `~/.intheloop/` home folder all carry the new name, and the refusal prefix is `intheloop gate:`.
- intheloop is a **thin layer on top of a coding harness** (OpenCode first, Claude Code second). OpenSpec's own skills run the propose, apply and archive steps. The harness runs the model the user picks.
- **New:** a gate hook in the harness that refuses code edits before approval, and refuses edits outside the project at any time.
- **New:** `intheloop init` makes a project usable at once: OpenSpec for the harness, git, and a first commit.
- **Kept from apprentice v1 (the previous version), rewritten small:** `approve`, `verify` (tests and scenario coverage), `archive` (OpenSpec archive, git commit, ledger record), `ledger audit`, `check`, `setup`, and the skill's interview method, test traps and report.
- **Changed from apprentice v1:** one approval popup holding only Approve or Change something. Decisions are stated defaults in the draft. Ticking tasks and adding the "Decided without the user" section don't void an approval. The build follows the approval in the same agent, with no agent switch.
- **BREAKING, removed from apprentice v1:** the coder pipeline (`run`, `wait`, `detach`, `test`, `plan`, `plan.json`, `tasks/`, the runner and fix rounds), the `[lead]` and `[coder]` config sections, the `lead-plan` and `lead-build` agents, the `bwrap` sandbox, the smoke runner and `smoke.json`, `serve`, and `new` (now `init`).
- **Migration from the previous name:** `setup` removes the harness installs made as `apprentice` (its skill, the `apprentice-gate.js` plugin, the old Claude Code hook entry) alongside apprentice v1's, offers to move `~/.apprentice/` to `~/.intheloop/`, and accepts `APPRENTICE_HOME` and `.apprentice/` projects until they are moved or renamed.
- **Platforms:** Linux and macOS. Windows is out of scope.

## Capabilities

### New Capabilities

- `project-setup`: `intheloop setup` (installing the skill and the gate into a harness, with the migration removals), `intheloop init` (making a project ready), and `intheloop check` (a preflight that names a fix for each problem).
- `change-approval`: `intheloop approve`, what an approval covers, what voids it, and how it is checked against the harness's own record of the user's answer.
- `edit-gate`: the harness hook that allows, or refuses, the agent's file edits and shell commands, depending on the approval and the project's boundary.
- `scenario-coverage`: `intheloop verify`, which runs the project's tests and checks that every scenario of the change is covered by a test marker or the manual list.
- `change-archive`: `intheloop archive`, which runs OpenSpec's archive, makes the git commit, and appends the audit record.
- `audit-ledger`: the ledger's record format, its hash chain, and `intheloop ledger audit`.
- `agent-workflow`: what the intheloop skill tells the agent to do, from the request to the report.

### Modified Capabilities

None. This is a new project; apprentice v1's specs aren't carried over.

## Impact

- New repository `alphacharlie-dev/intheloop` on GitHub. apprentice v1 (the previous version) stays as history and as the source of code to port: the approval store reading, the ledger chain, and the coverage markers.
- Users of apprentice v1, and of the builds made under the previous name `apprentice`, re-run `intheloop setup --harness <harness>`, which removes the old agents, skill, plugin and hook entry, offers to move the previous home folder, and installs intheloop's skill and gate.
- Depends on: Python 3.10 or later, git, OpenSpec (Node), and one supported harness.
