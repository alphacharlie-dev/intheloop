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

> **Status:** experimental. Tested on Linux and macOS, in OpenCode Desktop and Claude Code, with OpenSpec 2.2.0.

## Who it's for

- **Vibe coders who want structure.** Short projects go fine on instinct. Long ones drift: the agent forgets what was decided, changes things nobody asked for, and you lose track of what's done. intheloop gives every change a plan, an approval, a check and a record.
- **Startups and small businesses** that use AI coding agents but have no agentic development pipeline of their own, and need an audit trail of every change.

## Install

You need Python 3.10+, git, pipx, OpenSpec, a coding agent (OpenCode or Claude Code), Node.js and CodeGraph. Follow the steps in order. Each box holds one command: copy it, paste it into a terminal and press Enter. Once intheloop is installed, `intheloop check` lists anything still missing, with the command that fixes it.

### 1. Python

```bash
python3 --version
```

It should show 3.10 or later. Most Linux systems and macOS already have it. If not, install it from your package manager or [python.org](https://www.python.org).

On macOS, the built-in `python3` can be older than 3.10. If it is, install a current one with Homebrew:

```bash
brew install python
```

### 2. git

intheloop makes one git commit per change. Check whether git is installed:

```bash
git --version
```

If the command isn't found, install it. On Ubuntu or Debian:

```bash
sudo apt install git
```

On macOS:

```bash
xcode-select --install
```

On other Linux systems, use your package manager. Then set your name and email. They appear on every commit:

```bash
git config --global user.name "Your Name"
```

```bash
git config --global user.email "you@example.com"
```

### 3. pipx

pipx installs Python command-line tools, such as intheloop. Check whether you have it:

```bash
pipx --version
```

If the command isn't found, install it. On Ubuntu or Debian:

```bash
sudo apt install pipx
```

On macOS, this needs Homebrew. If `brew` isn't found, install it from [brew.sh](https://brew.sh).

```bash
brew install pipx
```

Then put the folder it installs commands into on your PATH:

```bash
pipx ensurepath
```

### 4. OpenSpec

OpenSpec holds the plans and specs. This installs the standalone version, which needs no Node.js:

```bash
curl -fsSL https://openspec.dev/cli/install.sh | sh
```

### 5. Your coding agent

Use OpenCode, Claude Code or both.

**OpenCode.** Use Desktop, the CLI or both. Install the CLI even if you work in Desktop, so you can work in either. The CLI:

```bash
curl -fsSL https://opencode.ai/install | bash
```

OpenCode Desktop: download it from [opencode.ai/desktop](https://opencode.ai/desktop). If you use only Desktop, open it once before running `intheloop check`.

**Claude Code.** Use the Claude desktop app (its Code tab), the CLI or both. Install the CLI even if you work in the desktop app, so you can work in either. The CLI:

```bash
curl -fsSL https://claude.ai/install.sh | bash
```

Claude desktop app: follow [Anthropic's install guide](https://support.claude.com/en/articles/10065433-install-claude-desktop).

### 6. Open a new terminal

The installers above added folders to your PATH, but only new terminals see them. Open a new terminal, or reload your shell in this one. On Linux:

```bash
source ~/.bashrc
```

On macOS:

```bash
source ~/.zshrc
```

### 7. Keep your coding agent recent

intheloop is tested against current releases. A fresh OpenCode CLI install can start on version 1.x. Check it:

```bash
opencode --version
```

If it shows 1.x, move to version 2:

```bash
opencode upgrade --major
```

Otherwise, to update it later:

```bash
opencode upgrade
```

To update Claude Code:

```bash
claude update
```

Update OpenCode Desktop the way you installed it. If you installed any of these through a package manager (Flatpak, Snap, Homebrew, npm), update it there instead, not with the commands above.

### 8. Node.js and CodeGraph

CodeGraph is a local-first tool that turns your project into a knowledge graph the agent can query. The agent finds the code it needs in one lookup, instead of reading file after file, which saves tokens and time. It needs Node.js. Check whether you have it:

```bash
node --version
```

If the command isn't found, install Node.js from [nodejs.org](https://nodejs.org). Then run the CodeGraph installer:

```bash
npx @colbymchenry/codegraph
```

When it asks, choose your coding agent and say yes to putting `codegraph` on your PATH. It adds CodeGraph to your agent's settings and instructions file (for example `CLAUDE.md` or `AGENTS.md`); `codegraph uninstall` removes that.

If it says it could not install the CLI (permission denied), install it with:

```bash
sudo npm install -g @colbymchenry/codegraph
```

Check that it's on your PATH:

```bash
codegraph --version
```

If the command isn't found, open a new terminal. `intheloop init` indexes each project for you.

### 9. intheloop

```bash
pipx install git+https://github.com/alphacharlie-dev/intheloop
```

If you use uv instead of pipx:

```bash
uv tool install git+https://github.com/alphacharlie-dev/intheloop
```

From a local clone, `pipx install .` works too (add `--editable` while developing intheloop itself). Check that it's on your PATH:

```bash
intheloop --version
```

If the command isn't found, open a new terminal (step 6).

## Your model

Your coding agent needs a model to work with. If you haven't already, connect it before your first project:

- **OpenCode:** connect a model provider and add its API key, in Desktop's settings or in the CLI. See OpenCode's [provider docs](https://opencode.ai/docs/providers/).
- **Claude Code:** run `claude` once and sign in, or set your Anthropic API key.

Choose a capable, current coding model. intheloop keeps the agent to the approved plan and checks the result, but it can't make a weak model write good code. A great harness won't turn a donkey into a racehorse.

## Set up your harness (once)

Run the line for each harness you use. For OpenCode:

```bash
intheloop setup --harness opencode
```

For Claude Code:

```bash
intheloop setup --harness claude
```

Setup shows exactly what it will change and asks before writing anything:

- **OpenCode:** copies the intheloop skill into `~/.config/opencode/skills/intheloop/` and the edit gate plugin into `~/.config/opencode/plugins/intheloop-gate.js`.
- **Claude Code:** adds a `PreToolUse` hook for the edit gate to `~/.claude/settings.json` and copies the skill into `~/.claude/skills/intheloop/`.

Use `--project <dir>` to install for one project only, and `--yes` to skip the question. Running setup again reports `already up to date`.

Restart the harness after setup, so it loads the gate.

To undo setup for OpenCode:

```bash
intheloop setup --harness opencode --remove
```

For Claude Code:

```bash
intheloop setup --harness claude --remove
```

## Start a project

Make a folder an intheloop project (here `~/dev/my-app`):

```bash
intheloop init ~/dev/my-app
```

Go into it:

```bash
cd ~/dev/my-app
```

Check that everything is in place:

```bash
intheloop check
```

`init` creates the folder if needed, sets up OpenSpec for your harness, indexes the project with CodeGraph, creates `.intheloop/` (which switches the gate on for this folder), and makes a first git commit. Inside an existing repository it adds OpenSpec and commits nothing.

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
| `intheloop init [dir] [--harness h]` | make a folder an intheloop project |
| `intheloop check` | check Python, git, OpenSpec, the harness, CodeGraph, the skill, the gate and the project |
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

The MIT licence permits any use. As the author, I ask that intheloop not be used for military purposes.
