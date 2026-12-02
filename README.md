# In the Loop

**Vibe coding is now agentic engineering, with a human in the loop.**

The speed of an AI coding agent, with the controls a team needs: a plan you approved, proof it was checked, and an audit trail.

![Agentic engineering, with a human in the loop: requirements, plan, approve, build, verify, release, maintenance](docs/agentic-loop.svg)

intheloop is a thin layer on top of a coding harness ([OpenCode](https://opencode.ai) or [Claude Code](https://www.anthropic.com/claude-code)) and [OpenSpec](https://github.com/Fission-AI/OpenSpec). The harness and its model do the work; intheloop adds what they don't give you:

- **One approval, enforced.** The agent drafts the whole change as an OpenSpec proposal, with any open decisions written as stated defaults, then asks you once: *Approve* or *Change something*. Until you approve, an edit gate inside the harness stops it writing code. Your answer is read back from the harness's own session record, so the approval is verified, not just claimed.
- **Guard rails at all times.** No deploys, pushes or package installs, no bulk deletes outside the temporary folder, nothing written outside the project, and no reading of key files. Refusals are logged.
- **Checked against the plan.** `intheloop verify` runs the project's tests and confirms that every scenario in the change is covered by a test or by an entry in a manual checklist.
- **A record of every change.** `intheloop archive` archives the change in OpenSpec, makes one git commit, and appends a hash-chained entry to an audit ledger: who approved it, which model built it, what was verified.

**Evidence for governance.** Every change carries a verified human approval, the model that built it, the verification result and a git commit, in a tamper-evident ledger. That's evidence of human oversight and change control for AI-assisted development, useful for AI management systems such as ISO/IEC 42001 and change-management controls under ISO/IEC 27001 or SOC 2. intheloop supports your controls; it doesn't make you compliant on its own.

It is plain Python (3.10+, standard library only), and runs on **Linux and macOS**. Windows is not supported.

> **Status:** experimental. Tested in OpenCode Desktop, with OpenSpec 2.2.0. The Claude Code adapter is implemented but not yet tested.

## Requirements

Install the requirements first, then intheloop, then run `intheloop setup`, then `intheloop init`. After installing anything, open a new terminal so the new commands are on your `PATH`. Run `intheloop check` at any point — it lists anything still missing, with the command that fixes it.

| What | Why | Install |
|---|---|---|
| Python 3.10+ | runs intheloop | usually already there |
| git, with `user.name` and `user.email` set | one commit per change | your package manager, then `git config --global user.name "Your Name"` and `git config --global user.email "you@example.com"` |
| OpenSpec CLI | plans and specs | `curl -fsSL https://openspec.dev/cli/install.sh \| sh` (standalone, no Node.js needed), or `npm install -g @fission-ai/openspec@latest` if you already use Node |
| OpenCode (Desktop, CLI or both) **or** Claude Code | the coding agent | see below |
| pipx or uv | installs intheloop as a command | `pipx` from your package manager, or uv from astral.sh |
| CodeGraph (optional) | code search for larger projects | only if you want `init --codegraph` |

### Your coding agent

**OpenCode.** Use Desktop, the CLI or both. Install the CLI even if you work in Desktop, so you can work in either.

- Desktop: download it from [opencode.ai](https://opencode.ai).
- CLI: `curl -fsSL https://opencode.ai/install | bash`

**Claude Code:** install it from [anthropic.com/claude-code](https://www.anthropic.com/claude-code).

**Keep it recent.** intheloop is tested against current releases.

- OpenCode CLI: `opencode upgrade`. If `opencode --version` still shows 1.x, run `opencode upgrade --major`. A fresh install can start on 1.x.
- Claude Code: `claude update`.
- OpenCode Desktop: update it the way you installed it.

If you installed any of these through a package manager (Flatpak, Snap, Homebrew, npm), update it there instead, not with the commands above.

## Install

```sh
pipx install git+https://github.com/alphacharlie-dev/intheloop
# or: uv tool install git+https://github.com/alphacharlie-dev/intheloop
```

From a local clone, `pipx install .` works too (add `--editable` while developing intheloop itself).

## Set up your harness (once)

```sh
intheloop setup --harness opencode
# or: intheloop setup --harness claude
```

Setup shows exactly what it will change and asks before writing anything:

- **OpenCode:** copies the intheloop skill into `~/.config/opencode/skills/intheloop/` and the edit gate plugin into `~/.config/opencode/plugins/intheloop-gate.js`.
- **Claude Code:** adds a `PreToolUse` hook for the edit gate to `~/.claude/settings.json` and copies the skill into `~/.claude/skills/intheloop/`.

Use `--project <dir>` to install for one project only, and `--yes` to skip the question. Running setup again reports `already up to date`. To undo it:

```sh
intheloop setup --harness opencode --remove
```

Restart the harness after setup, so it loads the gate.

## Start a project

```sh
intheloop init ~/dev/my-app
cd ~/dev/my-app
intheloop check
```

`init` creates the folder if needed, sets up OpenSpec for your harness, creates `.intheloop/` (which switches the gate on for this folder), and makes a first git commit. Inside an existing repository it adds OpenSpec and commits nothing. Add `--codegraph` to also index the project with CodeGraph.

`check` lists each requirement as ok or with the command that fixes it. It never prints secrets or your name and email.

The gate acts **only** in folders that hold both `openspec/` and `.intheloop/`. Everywhere else, your harness behaves exactly as before.

## Use it

Open the project in your harness and describe what you want, as you normally would. The agent loads the intheloop skill and follows this loop:

1. **Draft:** it looks at the real data and the project, writes the whole change as an OpenSpec proposal, and validates it.
2. **Approve:** it shows a short summary with its stated defaults, and asks one question, `Approve plan`. Pick *Approve*, or *Change something* and say what.
3. **Build:** it writes tests first, marking each with the scenario it covers, then the code. The gate keeps it inside the approved plan.
4. **Verify:** `intheloop verify <change>` runs the tests and checks scenario coverage.
5. **Archive and report:** `intheloop archive <change>` makes the commit and the ledger entry; the agent ends with a short report, including how to try the result and a manual checklist.

For an open idea rather than a clear request, the agent offers OpenSpec's own explore skill first.

## Commands

| Command | What it does |
|---|---|
| `intheloop setup --harness <h> [--project dir] [--remove] [--yes]` | install or remove the skill and the gate |
| `intheloop init [dir] [--harness h] [--codegraph]` | make a folder an intheloop project |
| `intheloop check` | check Python, git, OpenSpec, the harness, the skill, the gate and the project |
| `intheloop approve <change>` | record the approval (normally run by the agent after you approve) |
| `intheloop verify <change> [--cmd "<test command>"] [--json]` | run the tests and check scenario coverage |
| `intheloop archive <change> [--force "<reason>"]` | archive, commit and record the change |
| `intheloop ledger audit [--project] [--json]` | show the audit ledger and check its hash chain |
| `intheloop gate --harness <h>` | the gate's hook endpoint, called by the harness |

## Where things are kept

| File | What | In git |
|---|---|---|
| `.intheloop/approvals/<change>.json` | the approval record | yes |
| `.intheloop/project.json` | the test command and the harness | yes |
| `.intheloop/gate.log` | the gate's refusals | no |
| `~/.intheloop/ledger.jsonl` | the audit ledger, shared by all projects | not in a project |

Set `INTHELOOP_HOME` to keep the ledger somewhere else. You can list extra files the gate must never let the agent read, one path per line, in `~/.intheloop/key-files.txt`.

## Limits

- The shell checks are best effort: they stop an agent drifting outside the plan, not a determined attacker. The harness's own permissions still apply.
- intheloop commits the whole project when it archives a change, so keep your `.gitignore` up to date. `init` writes a sensible default.
- intheloop never pushes, deploys or publishes. That stays your job.

## Licence

MIT. See [LICENSE](LICENSE).

I ask that intheloop not be used for military purposes.
