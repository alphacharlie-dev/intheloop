"""Critical-path end-to-end check: init -> change -> approve -> test -> verify -> archive -> ledger audit."""
from __future__ import annotations

import os
import pathlib
import re
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent


TABLE_HEADINGS = ["CHANGE", "APPROVED BY", "APPROVED AT", "VERIFIED", "HARNESS", "MODELS", "FILES", "VERIFY", "COMMIT", "DEVIATIONS"]


def _table(stdout: str) -> list[str]:
    """The 13 lines of the ledger table `archive` ends with (header, rule, 11 rows)."""
    return stdout.rstrip().splitlines()[-13:]


def _cells(row: str) -> list[str]:
    """The cells of one row of the plain-text audit table (columns are two or more spaces apart)."""
    return re.split(r"\s{2,}", row.strip())


class CriticalPathTest(unittest.TestCase):
    def _run(self, *args: str, cwd: pathlib.Path, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-m", "intheloop", *args],
            cwd=cwd, env=env, capture_output=True, text=True, timeout=60,
        )

    def _env(self, base: pathlib.Path) -> dict[str, str]:
        home = base / "home"
        home.mkdir(exist_ok=True)
        return {
            **os.environ,
            "HOME": str(home),
            "XDG_CONFIG_HOME": str(home / ".config"),
            "XDG_DATA_HOME": str(home / ".local" / "share"),
            "INTHELOOP_HOME": str(base / "apphome"),
            "PYTHONPATH": str(REPO_ROOT),
        }

    def test_full_change_lifecycle(self) -> None:
        import getpass
        import json

        with tempfile.TemporaryDirectory(prefix="intheloop-crit-") as tmp:
            base = pathlib.Path(tmp)
            env = self._env(base)
            subprocess.run(["git", "config", "--global", "user.name", "Trial User"], env=env, check=True)
            subprocess.run(["git", "config", "--global", "user.email", "trial@example.com"], env=env, check=True)

            proj = base / "notes-app"
            r_init = self._run("init", str(proj), "--harness", "opencode", cwd=base, env=env)
            self.assertEqual(r_init.returncode, 0, r_init.stderr + r_init.stdout)

            # Create a one-requirement OpenSpec change
            cdir = proj / "openspec" / "changes" / "add-greeting"
            (cdir / "specs" / "greeting").mkdir(parents=True)
            (cdir / "proposal.md").write_text(
                "## Why\nGreet the user.\n\n## What Changes\n- Add greeting helper.\n",
                encoding="utf-8",
            )
            (cdir / "tasks.md").write_text(
                "## 1. Greeting\n- [ ] 1.1 Implement greet()\n",
                encoding="utf-8",
            )
            (cdir / "specs" / "greeting" / "spec.md").write_text(
                "## ADDED Requirements\n\n"
                "### Requirement: Greeting\n"
                "The module SHALL return `Hello, <name>!`.\n\n"
                "#### Scenario: Greets by name\n"
                "- **WHEN** greet(\"Ada\") is called\n"
                "- **THEN** it returns `Hello, Ada!`\n",
                encoding="utf-8",
            )

            # Approve: the record holds the approver's git name next to the account
            r_app = self._run("approve", "add-greeting", cwd=proj, env=env)
            self.assertEqual(r_app.returncode, 0, r_app.stderr + r_app.stdout)
            self.assertIn("approved add-greeting", r_app.stdout)
            app_rec = json.loads((proj / ".intheloop" / "approvals" / "add-greeting.json").read_text(encoding="utf-8"))
            self.assertEqual(app_rec["name"], "Trial User")
            self.assertEqual(app_rec["user"], getpass.getuser())

            # Build code + passing test with marker + tick task + Decided without the user
            (proj / "greet.py").write_text("def greet(name: str) -> str:\n    return f'Hello, {name}!'\n", encoding="utf-8")
            (proj / "tests").mkdir()
            (proj / "tests" / "test_greet.py").write_text(
                "import unittest\n"
                "from greet import greet\n\n"
                "class TestGreet(unittest.TestCase):\n"
                "    # scenario: Greeting/Greets by name\n"
                "    def test_greets_by_name(self):\n"
                "        self.assertEqual(greet('Ada'), 'Hello, Ada!')\n",
                encoding="utf-8",
            )
            (cdir / "tasks.md").write_text("## 1. Greeting\n- [x] 1.1 Implement greet()\n", encoding="utf-8")
            with open(cdir / "proposal.md", "a", encoding="utf-8") as handle:
                handle.write("\n## Decided without the user\n- Exported greet() at top level.\n")

            # Verify
            r_ver = self._run(
                "verify", "add-greeting", "--cmd", f"{sys.executable} -m unittest discover -s tests",
                cwd=proj, env=env,
            )
            self.assertEqual(r_ver.returncode, 0, r_ver.stderr + r_ver.stdout)
            self.assertIn("1 scenarios: 1 automated, 0 manual", r_ver.stdout)

            # Archive
            r_arc = self._run("archive", "add-greeting", cwd=proj, env=env)
            self.assertEqual(r_arc.returncode, 0, r_arc.stderr + r_arc.stdout)
            self.assertIn("archived add-greeting", r_arc.stdout)
            self.assertFalse(cdir.exists())
            self.assertTrue((proj / "openspec" / "specs" / "greeting" / "spec.md").is_file())

            # Ledger audit
            r_aud = self._run("ledger", "audit", "--project", str(proj), cwd=proj, env=env)
            self.assertEqual(r_aud.returncode, 0, r_aud.stderr + r_aud.stdout)
            self.assertIn("chain intact", r_aud.stdout)
            self.assertIn("add-greeting", r_aud.stdout)
            # Without a session record, archive must record "unknown" (never PATH CLI version)
            r_aud_json = self._run("ledger", "audit", "--project", str(proj), "--json", cwd=proj, env=env)
            self.assertEqual(r_aud_json.returncode, 0, r_aud_json.stderr)
            aud_data = json.loads(r_aud_json.stdout)
            self.assertEqual(aud_data["changes"][-1]["harness"]["version"], "unknown")
            entry = aud_data["changes"][-1]
            self.assertEqual(entry["approved"]["name"], "Trial User")

            # Who approved, and when, each in their own column
            account = getpass.getuser()
            aud_lines = r_aud.stdout.splitlines()
            self.assertEqual(_cells(aud_lines[1]), TABLE_HEADINGS)
            self.assertEqual(
                _cells(aud_lines[2])[:4],
                ["add-greeting", f"Trial User ({account})", entry["approved"]["time"][:16].replace("T", " "), "no"],
            )

            # Archive ends with the ledger entry it wrote, as a Markdown table
            table = _table(r_arc.stdout)
            self.assertEqual(table[0], "| Field | Value |")
            self.assertIn("| Change | add-greeting |", table)
            self.assertIn(f"| Approved by | Trial User ({account}) |", table)
            self.assertRegex(table[4], r"\| Approved at \| \d{4}-\d\d-\d\d \d\d:\d\d \|")
            self.assertIn("| Verified approval | no (no session record to read) |", table)
            self.assertRegex(table[6], r"\| Harness \| (OpenCode|Claude Code) unknown \|")
            self.assertIn("| Model | unknown |", table)
            self.assertIn("| Tests | pass, 1/1 scenarios (1 automated, 0 manual) |", table)
            self.assertIn(f"| Files | {len(entry['files'])} |", table)
            self.assertIn(f"| Commit | {entry['git']['commit'][:7]} |", table)
            self.assertIn("| Deviations | 0 |", table)
            self.assertEqual(table[-1], "| Ledger | chain intact |")

    def test_legacy_apprentice_project(self) -> None:
        # A project folder made under the previous name (.apprentice/, no .intheloop/):
        # check names the fix, init renames the folder itself, and the gate then applies.
        with tempfile.TemporaryDirectory(prefix="intheloop-legacy-") as tmp:
            base = pathlib.Path(tmp)
            env = self._env(base)
            subprocess.run(["git", "config", "--global", "user.name", "Trial User"], env=env, check=True)
            subprocess.run(["git", "config", "--global", "user.email", "trial@example.com"], env=env, check=True)

            legacy = base / "legacy-app"
            (legacy / "openspec").mkdir(parents=True)
            (legacy / ".apprentice").mkdir()
            (legacy / ".gitignore").write_text(".apprentice/gate.log\n", encoding="utf-8")
            subprocess.run(["git", "init"], cwd=legacy, capture_output=True, check=True)
            subprocess.run(["git", "add", "-A"], cwd=legacy, capture_output=True, check=True)
            subprocess.run(["git", "commit", "-m", "init"], cwd=legacy, capture_output=True, check=True, env=env)

            # check reports the legacy folder with the fix
            r_check = self._run("check", cwd=legacy, env=env)
            self.assertNotEqual(r_check.returncode, 0)
            self.assertIn("legacy .apprentice/ in use", r_check.stdout)
            self.assertIn("git mv .apprentice .intheloop", r_check.stdout)

            # init renames the folder itself (git mv inside a repository)
            r_init = self._run("init", str(legacy), "--harness", "opencode", cwd=legacy, env=env)
            self.assertEqual(r_init.returncode, 0, r_init.stderr + r_init.stdout)
            self.assertIn("renamed legacy .apprentice/ to .intheloop/", r_init.stdout)
            self.assertFalse((legacy / ".apprentice").exists())
            self.assertTrue((legacy / ".intheloop").is_dir())
            gitignore = (legacy / ".gitignore").read_text(encoding="utf-8")
            self.assertIn(".intheloop/gate.log", gitignore)
            self.assertNotIn(".apprentice/gate.log", gitignore)

            # the renamed project works: an unapproved write is refused with the gate's prefix
            from intheloop import gate
            payload = f'{{"tool": "Write", "args": {{"file_path": "src/app.js"}}, "cwd": "{legacy}"}}'
            code, err = gate.run_gate("opencode", payload)
            self.assertEqual(code, 2)
            self.assertIsNotNone(err)
            self.assertTrue(err.startswith("intheloop gate:"), f"got {err!r}")

    def test_init_harness_selection_and_check_output(self) -> None:
        import json
        import shutil
        import stat

        with tempfile.TemporaryDirectory(prefix="intheloop-init-check-") as tmp:
            base = pathlib.Path(tmp)
            env = self._env(base)
            subprocess.run(["git", "config", "--global", "user.name", "Trial User"], env=env, check=True)
            subprocess.run(["git", "config", "--global", "user.email", "trial@example.com"], env=env, check=True)

            # 1. Neither harness set up: init without --harness fails and creates nothing
            proj_none = base / "proj-none"
            r_none = self._run("init", str(proj_none), cwd=base, env=env)
            self.assertNotEqual(r_none.returncode, 0)
            self.assertIn("--harness", r_none.stderr)
            self.assertFalse(proj_none.exists())

            # 2. Only Claude Code set up: init without --harness picks claude and prints Claude Code
            r_setup_claude = self._run("setup", "--harness", "claude", "--yes", cwd=base, env=env)
            self.assertEqual(r_setup_claude.returncode, 0, r_setup_claude.stderr + r_setup_claude.stdout)
            proj_claude = base / "proj-claude"
            r_init_claude = self._run("init", str(proj_claude), cwd=base, env=env)
            self.assertEqual(r_init_claude.returncode, 0, r_init_claude.stderr + r_init_claude.stdout)
            self.assertIn("in Claude Code", r_init_claude.stdout)
            self.assertTrue((proj_claude / ".codegraph").is_dir())
            meta = json.loads((proj_claude / ".intheloop" / "project.json").read_text(encoding="utf-8"))
            self.assertEqual(meta["harness"], "claude")

            # 3. Both harnesses set up: init without --harness configures OpenSpec for both,
            #    records no default harness, and names both harnesses in next:.
            #    Rerunning on a project with a recorded harness keeps it; --harness still records a default.
            r_setup_oc = self._run("setup", "--harness", "opencode", "--yes", cwd=base, env=env)
            self.assertEqual(r_setup_oc.returncode, 0, r_setup_oc.stderr + r_setup_oc.stdout)
            proj_both = base / "proj-both"
            r_both = self._run("init", str(proj_both), cwd=base, env=env)
            self.assertEqual(r_both.returncode, 0, r_both.stderr + r_both.stdout)
            self.assertIn(
                f"next: open {proj_both.resolve()} in OpenCode or Claude Code and describe what to build",
                r_both.stdout,
            )
            self.assertTrue((proj_both / ".codegraph").is_dir())
            self.assertTrue((proj_both / ".claude" / "skills").is_dir())
            self.assertTrue((proj_both / ".agents" / "skills").is_dir())
            pjson_both = proj_both / ".intheloop" / "project.json"
            if pjson_both.is_file():
                self.assertNotIn("harness", json.loads(pjson_both.read_text(encoding="utf-8")))

            r_rerun = self._run("init", str(proj_claude), cwd=base, env=env)
            self.assertEqual(r_rerun.returncode, 0, r_rerun.stderr + r_rerun.stdout)
            self.assertIn("in Claude Code", r_rerun.stdout)

            proj_explicit = base / "proj-explicit"
            r_flag = self._run("init", str(proj_explicit), "--harness", "opencode", "--codegraph", cwd=base, env=env)
            self.assertNotEqual(r_flag.returncode, 0)

            r_init_oc = self._run("init", str(proj_explicit), "--harness", "opencode", cwd=base, env=env)
            self.assertEqual(r_init_oc.returncode, 0, r_init_oc.stderr + r_init_oc.stdout)
            self.assertIn("in OpenCode", r_init_oc.stdout)
            self.assertTrue((proj_explicit / ".codegraph").is_dir())
            self.assertTrue((proj_explicit / ".claude" / "skills").is_dir())
            self.assertTrue((proj_explicit / ".agents" / "skills").is_dir())
            meta_explicit = json.loads((proj_explicit / ".intheloop" / "project.json").read_text(encoding="utf-8"))
            self.assertEqual(meta_explicit["harness"], "opencode")
            proj_both = proj_explicit

            # 4. Missing codegraph / openspec at init & check
            bin_no_cg = base / "bin-no-cg"
            bin_no_cg.mkdir()
            for tool in ("git", "openspec"):
                real = shutil.which(tool)
                if real:
                    os.symlink(real, bin_no_cg / tool)
            env_no_cg = {**env, "PATH": str(bin_no_cg)}
            proj_no_cg = base / "proj-no-cg"
            r_init_no_cg = self._run("init", str(proj_no_cg), "--harness", "opencode", cwd=base, env=env_no_cg)
            self.assertNotEqual(r_init_no_cg.returncode, 0)
            self.assertIn(
                "codegraph is not on PATH: install it with npx @colbymchenry/codegraph, then run intheloop init again",
                r_init_no_cg.stderr,
            )
            self.assertFalse(proj_no_cg.exists())

            r_check_no_cg = self._run("check", cwd=proj_both, env=env_no_cg)
            self.assertNotEqual(r_check_no_cg.returncode, 0)
            self.assertIn("[fail] codegraph: not found — fix: npx @colbymchenry/codegraph", r_check_no_cg.stdout)

            bin_no_os = base / "bin-no-os"
            bin_no_os.mkdir()
            for tool in ("git", "codegraph"):
                real = shutil.which(tool)
                if real:
                    os.symlink(real, bin_no_os / tool)
            env_no_os = {**env, "PATH": str(bin_no_os)}
            proj_no_os = base / "proj-no-os"
            r_init_no_os = self._run("init", str(proj_no_os), "--harness", "opencode", cwd=base, env=env_no_os)
            self.assertNotEqual(r_init_no_os.returncode, 0)
            self.assertIn(
                "openspec is not on PATH: install it with curl -fsSL https://openspec.dev/cli/install.sh | sh, then run intheloop init again",
                r_init_no_os.stderr,
            )
            self.assertFalse(proj_no_os.exists())

            # Unindexed project fails check with `codegraph init`
            shutil.rmtree(proj_claude / ".codegraph")
            r_unindexed = self._run("check", cwd=proj_claude, env=env)
            self.assertNotEqual(r_unindexed.returncode, 0)
            self.assertIn("[fail] codegraph: not indexed — fix: codegraph init", r_unindexed.stdout)
            self.assertNotIn("opt-in", r_unindexed.stdout)

            # 5. check with OpenCode Desktop session store only (no opencode CLI on PATH)
            bin_dir = base / "bin"
            bin_dir.mkdir()
            for tool in ("git", "openspec"):
                real = shutil.which(tool)
                if real:
                    os.symlink(real, bin_dir / tool)
            fake_cg = bin_dir / "codegraph"
            fake_cg.write_text("#!/bin/sh\necho 1.6.5\n", encoding="utf-8")
            fake_cg.chmod(fake_cg.stat().st_mode | stat.S_IEXEC)
            env_desktop = {**env, "PATH": str(bin_dir)}
            r_missing = self._run("check", cwd=proj_both, env=env_desktop)
            self.assertNotEqual(r_missing.returncode, 0)
            self.assertIn(
                "[fail] harness: opencode not found — fix: install OpenCode, or open OpenCode Desktop once",
                r_missing.stdout,
            )

            store = pathlib.Path(env["XDG_DATA_HOME"]) / "opencode" / "opencode.db"
            store.parent.mkdir(parents=True, exist_ok=True)
            store.write_bytes(b"")
            r_desktop = self._run("check", cwd=proj_both, env=env_desktop)
            self.assertEqual(r_desktop.returncode, 0, r_desktop.stdout + r_desktop.stderr)
            self.assertIn("[ok]   harness: opencode\n", r_desktop.stdout)
            self.assertNotIn("tested", r_desktop.stdout)

            # 6. check with opencode CLI shows version found and no "tested" version
            fake_oc = bin_dir / "opencode"
            fake_oc.write_text("#!/bin/sh\necho 1.19.6\n", encoding="utf-8")
            fake_oc.chmod(fake_oc.stat().st_mode | stat.S_IEXEC)
            r_cli = self._run("check", cwd=proj_both, env=env_desktop)
            self.assertEqual(r_cli.returncode, 0, r_cli.stdout + r_cli.stderr)
            self.assertIn("[ok]   harness: opencode (1.19.6)\n", r_cli.stdout)
            self.assertNotIn("tested", r_cli.stdout)

            # 7. check uses codegraph status --json pendingChanges (not lastIndexed vs commit time)
            fake_cg.write_text(
                '#!/bin/sh\n'
                'echo \'{"initialized":true,"lastIndexed":"2020-01-01T00:00:00.000Z","pendingChanges":{"added":0,"modified":0,"removed":0}}\'\n',
                encoding="utf-8",
            )
            r_cg_ok = self._run("check", cwd=proj_both, env=env_desktop)
            self.assertEqual(r_cg_ok.returncode, 0, r_cg_ok.stdout + r_cg_ok.stderr)
            self.assertIn("[ok]   codegraph: indexed and current", r_cg_ok.stdout)

            fake_cg.write_text(
                '#!/bin/sh\n'
                'echo \'{"initialized":true,"lastIndexed":"2099-01-01T00:00:00.000Z","pendingChanges":{"added":2,"modified":1,"removed":0}}\'\n',
                encoding="utf-8",
            )
            r_cg_dirty = self._run("check", cwd=proj_both, env=env_desktop)
            self.assertNotEqual(r_cg_dirty.returncode, 0)
            self.assertIn("[fail] codegraph:", r_cg_dirty.stdout)
            self.assertIn("fix: codegraph sync", r_cg_dirty.stdout)

    def test_session_version_from_session_records(self) -> None:
        import json
        import sqlite3
        from intheloop.harness import claude, opencode

        with tempfile.TemporaryDirectory(prefix="intheloop-sessver-") as tmp:
            base = pathlib.Path(tmp)
            env = self._env(base)
            proj = base / "app"
            proj.mkdir()

            # OpenCode: session_v2 version column
            db_path = pathlib.Path(env["XDG_DATA_HOME"]) / "opencode" / "opencode.db"
            db_path.parent.mkdir(parents=True, exist_ok=True)
            con = sqlite3.connect(db_path)
            con.execute("CREATE TABLE session_v2 (id TEXT, directory TEXT, version TEXT)")
            con.execute("INSERT INTO session_v2 VALUES ('ses_v2', ?, '2.4.1')", (str(proj),))
            con.execute("INSERT INTO session_v2 VALUES ('ses_empty', ?, '')", (str(proj),))
            con.commit()
            con.close()

            self.assertEqual(opencode.session_version(proj, "ses_v2", env=env), "2.4.1")
            self.assertIsNone(opencode.session_version(proj, "ses_empty", env=env))
            self.assertIsNone(opencode.session_version(proj, None, env=env))

            # Claude Code: JSONL top-level version field
            slug = claude._project_slug(proj)
            cdir = pathlib.Path(env["HOME"]) / ".claude" / "projects" / slug
            cdir.mkdir(parents=True, exist_ok=True)
            (cdir / "sess-abc.jsonl").write_text(
                json.dumps({"type": "queue-operation", "sessionId": "sess-abc"}) + "\n"
                + json.dumps({"type": "user", "sessionId": "sess-abc", "version": "2.1.330"}) + "\n",
                encoding="utf-8",
            )
            (cdir / "sess-nover.jsonl").write_text(
                json.dumps({"type": "user", "sessionId": "sess-nover"}) + "\n",
                encoding="utf-8",
            )

            self.assertEqual(claude.session_version(proj, "sess-abc", env=env), "2.1.330")
            self.assertIsNone(claude.session_version(proj, "sess-nover", env=env))
            self.assertIsNone(claude.session_version(proj, None, env=env))

    def test_per_approval_harness_and_failed_codegraph_recovery(self) -> None:
        import getpass
        import json
        import shutil
        import stat
        import time

        with tempfile.TemporaryDirectory(prefix="intheloop-switch-") as tmp:
            base = pathlib.Path(tmp)
            env = self._env(base)
            subprocess.run(["git", "config", "--global", "user.name", "Trial User"], env=env, check=True)
            subprocess.run(["git", "config", "--global", "user.email", "trial@example.com"], env=env, check=True)

            # Set up both harnesses
            self.assertEqual(self._run("setup", "--harness", "opencode", "--yes", cwd=base, env=env).returncode, 0)
            self.assertEqual(self._run("setup", "--harness", "claude", "--yes", cwd=base, env=env).returncode, 0)

            # 1. Failed codegraph init leaves partial setup, and rerunning init finishes the job
            bin_bad_cg = base / "bin-bad-cg"
            bin_bad_cg.mkdir()
            for tool in ("git", "openspec"):
                real = shutil.which(tool)
                if real:
                    os.symlink(real, bin_bad_cg / tool)
            bad_cg = bin_bad_cg / "codegraph"
            bad_cg.write_text("#!/bin/sh\necho 'boom' >&2\nexit 1\n", encoding="utf-8")
            bad_cg.chmod(bad_cg.stat().st_mode | stat.S_IEXEC)
            env_bad_cg = {**env, "PATH": f"{bin_bad_cg}:{env['PATH']}"}

            proj = base / "switch-app"
            r_fail = self._run("init", str(proj), "--harness", "opencode", cwd=base, env=env_bad_cg)
            self.assertNotEqual(r_fail.returncode, 0)
            self.assertIn("OpenSpec, .intheloop/ and the first git commit are already in place", r_fail.stderr)
            self.assertIn("intheloop init", r_fail.stderr)
            self.assertTrue((proj / "openspec").is_dir())
            self.assertTrue((proj / ".intheloop" / "project.json").is_file())
            self.assertTrue((proj / ".git").is_dir())
            log_out = subprocess.run(["git", "log", "-1", "--oneline"], cwd=proj, capture_output=True, text=True, check=True)
            self.assertIn("init: intheloop project", log_out.stdout)

            # Rerunning init with working codegraph (without --harness) finishes indexing
            r_recover = self._run("init", str(proj), cwd=base, env=env)
            self.assertEqual(r_recover.returncode, 0, r_recover.stderr + r_recover.stdout)
            self.assertTrue((proj / ".codegraph").is_dir())

            # Failed codegraph init in an existing git repo must not mention "the first git commit"
            existing = base / "existing-repo"
            existing.mkdir()
            subprocess.run(["git", "init"], cwd=existing, capture_output=True, check=True)
            (existing / "README.md").write_text("hi\n", encoding="utf-8")
            subprocess.run(["git", "add", "-A"], cwd=existing, capture_output=True, check=True)
            subprocess.run(["git", "commit", "-m", "initial"], cwd=existing, capture_output=True, check=True, env=env)
            r_existing_fail = self._run("init", str(existing), cwd=base, env=env_bad_cg)
            self.assertNotEqual(r_existing_fail.returncode, 0)
            self.assertIn("OpenSpec and .intheloop/ are already in place", r_existing_fail.stderr)
            self.assertNotIn("first git commit", r_existing_fail.stderr)

            # 2. Project initialized as opencode, but approved in Claude Code
            cdir = proj / "openspec" / "changes" / "add-ping"
            (cdir / "specs" / "ping").mkdir(parents=True)
            (cdir / "proposal.md").write_text("## Why\nPing.\n\n## What Changes\n- Add ping.\n", encoding="utf-8")
            (cdir / "tasks.md").write_text("## 1. Ping\n- [ ] 1.1 Implement ping()\n", encoding="utf-8")
            (cdir / "specs" / "ping" / "spec.md").write_text(
                "## ADDED Requirements\n\n### Requirement: Ping\nThe module SHALL return pong.\n\n"
                "#### Scenario: Returns pong\n- **WHEN** ping() is called\n- **THEN** it returns pong\n",
                encoding="utf-8",
            )

            # Write a Claude Code transcript with an Approve answer after file mtime
            from intheloop.harness import claude
            slug = claude._project_slug(proj)
            tdir = pathlib.Path(env["HOME"]) / ".claude" / "projects" / slug
            tdir.mkdir(parents=True, exist_ok=True)
            ans_ts = int(time.time() * 1000) + 5000
            (tdir / "sess-claude-1.jsonl").write_text(
                json.dumps({
                    "type": "user",
                    "sessionId": "sess-claude-1",
                    "version": "2.1.99",
                    "timestamp": ans_ts,
                    "toolUseResult": {
                        "questions": [{"header": "Approve plan", "question": "Approve add-ping?"}],
                        "answers": {"Approve add-ping?": "Approve"},
                    },
                }) + "\n"
                + json.dumps({
                    "type": "assistant",
                    "sessionId": "sess-claude-1",
                    "message": {"model": "claude-sonnet-4-6"},
                }) + "\n",
                encoding="utf-8",
            )

            # Approve without env vars -> probes set-up harnesses and finds Claude Code's answer
            env_clean = {k: v for k, v in env.items() if k not in ("CLAUDECODE", "OPENCODE", "OPENCODE_SESSION_ID")}
            r_app = self._run("approve", "add-ping", cwd=proj, env=env_clean)
            self.assertEqual(r_app.returncode, 0, r_app.stderr + r_app.stdout)
            self.assertIn("verified", r_app.stdout)
            app_rec = json.loads((proj / ".intheloop" / "approvals" / "add-ping.json").read_text(encoding="utf-8"))
            self.assertEqual(app_rec["harness"], "claude")
            self.assertTrue(app_rec["verified"])

            # Add passing test and archive -> ledger records claude, version 2.1.99, and claude-sonnet-4-6
            (proj / "tests").mkdir()
            (proj / "tests" / "test_ping.py").write_text(
                "import unittest\nclass TestPing(unittest.TestCase):\n"
                "    # scenario: Ping/Returns pong\n"
                "    def test_pong(self):\n        self.assertEqual('pong', 'pong')\n",
                encoding="utf-8",
            )
            r_ver = self._run("verify", "add-ping", "--cmd", f"{sys.executable} -m unittest discover -s tests", cwd=proj, env=env_clean)
            self.assertEqual(r_ver.returncode, 0, r_ver.stderr + r_ver.stdout)
            r_arc = self._run("archive", "add-ping", cwd=proj, env=env_clean)
            self.assertEqual(r_arc.returncode, 0, r_arc.stderr + r_arc.stdout)

            r_aud = self._run("ledger", "audit", "--project", str(proj), "--json", cwd=proj, env=env_clean)
            self.assertEqual(r_aud.returncode, 0, r_aud.stderr)
            entry = json.loads(r_aud.stdout)["changes"][-1]
            self.assertEqual(entry["harness"], {"name": "claude", "version": "2.1.99"})
            self.assertEqual(entry["models"], [{"model": "claude-sonnet-4-6", "host": "api.anthropic.com"}])
            self.assertEqual(entry["approved"]["name"], "Trial User")

            # The table archive ended with names the approver, the verified approval, the display name and the model
            table = _table(r_arc.stdout)
            self.assertEqual(table[0], "| Field | Value |")
            self.assertIn("| Change | add-ping |", table)
            self.assertIn(f"| Approved by | Trial User ({getpass.getuser()}) |", table)
            self.assertIn("| Verified approval | yes |", table)
            self.assertIn("| Harness | Claude Code 2.1.99 |", table)
            self.assertIn("| Model | claude-sonnet-4-6 |", table)
            self.assertIn("| Tests | pass, 1/1 scenarios (1 automated, 0 manual) |", table)
            self.assertEqual(table[-1], "| Ledger | chain intact |")

            r_aud_txt = self._run("ledger", "audit", "--project", str(proj), cwd=proj, env=env_clean)
            self.assertEqual(r_aud_txt.returncode, 0, r_aud_txt.stderr + r_aud_txt.stdout)
            self.assertEqual(
                _cells(r_aud_txt.stdout.splitlines()[2])[:5],
                [
                    "add-ping",
                    f"Trial User ({getpass.getuser()})",
                    entry["approved"]["time"][:16].replace("T", " "),
                    "yes",
                    "claude 2.1.99",
                ],
            )

            # 3. No default harness and no detectable harness -> approve records "unknown", archive succeeds
            proj_unk = base / "unknown-harness-app"
            self.assertEqual(self._run("init", str(proj_unk), cwd=base, env=env).returncode, 0)
            cdir_u = proj_unk / "openspec" / "changes" / "add-hi"
            (cdir_u / "specs" / "hi").mkdir(parents=True)
            (cdir_u / "proposal.md").write_text("## Why\nHi.\n\n## What Changes\n- Add hi.\n", encoding="utf-8")
            (cdir_u / "tasks.md").write_text("## 1. Hi\n- [ ] 1.1 Say hi\n", encoding="utf-8")
            (cdir_u / "specs" / "hi" / "spec.md").write_text(
                "## ADDED Requirements\n\n### Requirement: Hi\nThe app SHALL say hi.\n\n"
                "#### Scenario: Says hi\n- **WHEN** run\n- **THEN** prints hi\n",
                encoding="utf-8",
            )
            r_app_u = self._run("approve", "add-hi", cwd=proj_unk, env=env_clean)
            self.assertEqual(r_app_u.returncode, 0, r_app_u.stderr + r_app_u.stdout)
            app_rec_u = json.loads((proj_unk / ".intheloop" / "approvals" / "add-hi.json").read_text(encoding="utf-8"))
            self.assertEqual(app_rec_u["harness"], "unknown")
            self.assertFalse(app_rec_u["verified"])

            (proj_unk / "tests").mkdir()
            (proj_unk / "tests" / "test_hi.py").write_text(
                "import unittest\nclass TestHi(unittest.TestCase):\n"
                "    # scenario: Hi/Says hi\n"
                "    def test_hi(self):\n        self.assertTrue(True)\n",
                encoding="utf-8",
            )
            self.assertEqual(
                self._run("verify", "add-hi", "--cmd", f"{sys.executable} -m unittest discover -s tests", cwd=proj_unk, env=env_clean).returncode,
                0,
            )
            r_arc_u = self._run("archive", "add-hi", cwd=proj_unk, env=env_clean)
            self.assertEqual(r_arc_u.returncode, 0, r_arc_u.stderr + r_arc_u.stdout)
            r_aud_u = self._run("ledger", "audit", "--project", str(proj_unk), "--json", cwd=proj_unk, env=env_clean)
            entry_u = json.loads(r_aud_u.stdout)["changes"][-1]
            self.assertEqual(entry_u["harness"], {"name": "unknown", "version": "unknown"})
            self.assertEqual(entry_u["models"], [])
            # An unverified approval in an unknown harness says so, with the reason
            table_u = _table(r_arc_u.stdout)
            self.assertIn("| Change | add-hi |", table_u)
            self.assertIn("| Verified approval | no (no session record to read) |", table_u)
            self.assertIn("| Harness | unknown |", table_u)
            self.assertIn("| Model | unknown |", table_u)
            r_aud_u_txt = self._run("ledger", "audit", "--project", str(proj_unk), cwd=proj_unk, env=env_clean)
            self.assertEqual(r_aud_u_txt.returncode, 0, r_aud_u_txt.stderr + r_aud_u_txt.stdout)
            self.assertEqual(
                _cells(r_aud_u_txt.stdout.splitlines()[2])[:5],
                [
                    "add-hi",
                    f"Trial User ({getpass.getuser()})",
                    entry_u["approved"]["time"][:16].replace("T", " "),
                    "no",
                    "unknown",
                ],
            )

    def test_claude_slug_and_opencode_paths_with_spaces_and_dots(self) -> None:
        import json
        import sqlite3
        import time
        from intheloop.harness import claude, opencode

        with tempfile.TemporaryDirectory(prefix="intheloop-slug-") as tmp:
            base = pathlib.Path(tmp)
            env = self._env(base)

            # 1. Path with spaces and dots
            proj = base / "01 Projects" / ".config.dir" / "my app_v2"
            proj.mkdir(parents=True)
            real = os.path.realpath(proj)
            slug = claude._project_slug(proj)
            self.assertNotIn(" ", slug)
            self.assertNotIn(".", slug)
            self.assertNotIn("_", slug)
            self.assertIn("-01-Projects--config-dir-my-app-v2", slug)

            now_ms = int(time.time() * 1000)
            cdir = pathlib.Path(env["HOME"]) / ".claude" / "projects" / slug
            cdir.mkdir(parents=True)
            (cdir / "sess-space.jsonl").write_text(
                json.dumps({
                    "type": "user",
                    "sessionId": "sess-space",
                    "version": "2.1.334",
                    "timestamp": now_ms + 5000,
                    "toolUseResult": {
                        "questions": [{"header": "Approve plan", "question": "Approve add-x?"}],
                        "answers": {"Approve add-x?": "Approve"},
                    },
                }) + "\n"
                + json.dumps({
                    "type": "assistant",
                    "sessionId": "sess-space",
                    "message": {"model": "claude-sonnet-4-6"},
                }) + "\n",
                encoding="utf-8",
            )
            res = claude.verify_approval(proj, "add-x", now_ms, env=env)
            self.assertTrue(res["verified"], res)
            self.assertEqual(claude.session_version(proj, res["session"], env=env), "2.1.334")
            self.assertEqual(
                claude.session_models(proj, res["session"], env=env),
                [{"model": "claude-sonnet-4-6", "host": "api.anthropic.com"}],
            )

            # 2. Very long path (>200 chars): truncated to 200 chars + "-" + base36 hash
            long_proj = base / ("segment-with-spaces-" * 4) / ("another.long.segment." * 4) / ("deep-folder-" * 4)
            long_proj.mkdir(parents=True)
            long_slug = claude._project_slug(long_proj)
            self.assertGreater(len(os.path.realpath(long_proj)), 200)
            self.assertEqual(long_slug[200], "-")
            self.assertLessEqual(len(long_slug), 210)
            lcdir = pathlib.Path(env["HOME"]) / ".claude" / "projects" / long_slug
            lcdir.mkdir(parents=True)
            (lcdir / "sess-long.jsonl").write_text(
                json.dumps({
                    "type": "user",
                    "sessionId": "sess-long",
                    "timestamp": now_ms + 5000,
                    "toolUseResult": {
                        "questions": [{"header": "Approve plan", "question": "Approve add-y?"}],
                        "answers": {"Approve add-y?": "Approve"},
                    },
                }) + "\n",
                encoding="utf-8",
            )
            res_long = claude.verify_approval(long_proj, "add-y", now_ms, env=env)
            self.assertTrue(res_long["verified"], res_long)

            # 3. OpenCode session lookup with spaces and dots in project path
            db_path = pathlib.Path(env["XDG_DATA_HOME"]) / "opencode" / "opencode.db"
            db_path.parent.mkdir(parents=True, exist_ok=True)
            con = sqlite3.connect(db_path)
            con.execute("CREATE TABLE session_v2 (id TEXT, directory TEXT, version TEXT, time_updated INTEGER)")
            con.execute("CREATE TABLE session_part (session_id TEXT, data TEXT, time_updated INTEGER)")
            con.execute("CREATE TABLE session_message (session_id TEXT, data TEXT)")
            con.execute("INSERT INTO session_v2 VALUES ('ses_sp', ?, '2.4.1', ?)", (real, now_ms + 5000))
            part_data = json.dumps({
                "name": "question",
                "state": {
                    "input": {"questions": [{"header": "Approve plan", "question": "Approve add-x?"}]},
                    "metadata": {"answers": [["Approve"]]},
                    "time": {"end": now_ms + 5000},
                },
            })
            con.execute("INSERT INTO session_part VALUES ('ses_sp', ?, ?)", (part_data, now_ms + 5000))
            con.execute(
                "INSERT INTO session_message VALUES ('ses_sp', ?)",
                (json.dumps({"model": {"id": "deepseek-chat", "providerID": "deepseek"}}),),
            )
            con.commit()
            con.close()

            oc_res = opencode.verify_approval(proj, "add-x", now_ms, env=env)
            self.assertTrue(oc_res["verified"], oc_res)
            self.assertEqual(opencode.session_version(proj, "ses_sp", env=env), "2.4.1")
            self.assertEqual(
                opencode.session_models(proj, "ses_sp", env=env),
                [{"model": "deepseek-chat", "host": "api.deepseek.com"}],
            )

    def test_ledger_tables(self) -> None:
        from intheloop import ledger

        intact = {"ok": True, "broken_line": None}
        recorded = {
            "type": "change",
            "change": "add-dns-lookup-app",
            "approved": {
                "user": "michaelmullins", "name": "Michael Mullins", "time": "2026-12-03T10:12:42",
                "verified": True, "reason": None, "session": "s1", "previous": [],
            },
            "harness": {"name": "claude", "version": "2.1.334"},
            "models": [
                {"model": "claude-opus-5-5", "host": "api.anthropic.com"},
                {"model": "claude-opus-5-5", "host": "api.anthropic.com"},
                {"model": "claude-sonnet-4-6", "host": "api.anthropic.com"},
            ],
            "verify": {"ok": True, "scenarios": 23, "automated": 21, "manual": 2, "uncovered": 0},
            "files": [{}] * 23,
            "git": {"commit": "a3976b0123456789", "dirty": False},
            "deviations": [],
        }
        self.assertEqual(ledger.format_entry_table(recorded, intact).splitlines(), [
            "| Field | Value |",
            "|---|---|",
            "| Change | add-dns-lookup-app |",
            "| Approved by | Michael Mullins (michaelmullins) |",
            "| Approved at | 2026-12-03 10:12 |",
            "| Verified approval | yes |",
            "| Harness | Claude Code 2.1.334 |",
            "| Model | claude-opus-5-5, claude-sonnet-4-6 |",
            "| Tests | pass, 23/23 scenarios (21 automated, 2 manual) |",
            "| Files | 23 |",
            "| Commit | a3976b0 |",
            "| Deviations | 0 |",
            "| Ledger | chain intact |",
        ])
        # OpenCode is named by its display name too; a dirty tree is said next to the commit
        opencode = {**recorded, "harness": {"name": "opencode", "version": "2.4.1"}, "git": {"commit": "a3976b0123456789", "dirty": True}}
        self.assertIn("| Harness | OpenCode 2.4.1 |", ledger.format_entry_table(opencode, intact))
        self.assertIn("| Commit | a3976b0 (dirty) |", ledger.format_entry_table(opencode, intact))

        # A record from before the name was recorded: the account alone, and no commit with its reason
        older = {
            **recorded,
            "change": "older-change",
            "approved": {"user": "michaelmullins", "time": "2026-12-01T09:05:11", "verified": False, "reason": "no session record to read"},
            "harness": {"name": "claude", "version": "unknown"},
            "models": [],
            "git": {"commit": None, "reason": 'git identity missing; run git config --global user.name "<Your Name>"'},
            "deviations": [{"what": "re-approved (previous 0123abcd)", "time": "t"}],
        }
        self.assertEqual(ledger.format_entry_table(older, {"ok": False, "broken_line": 7}).splitlines()[2:], [
            "| Change | older-change |",
            "| Approved by | michaelmullins |",
            "| Approved at | 2026-12-01 09:05 |",
            "| Verified approval | no (no session record to read) |",
            "| Harness | Claude Code unknown |",
            "| Model | unknown |",
            "| Tests | pass, 23/23 scenarios (21 automated, 2 manual) |",
            "| Files | 23 |",
            '| Commit | none (git identity missing; run git config --global user.name "<Your Name>") |',
            "| Deviations | 1 |",
            "| Ledger | chain broken at line 7 |",
        ])

        # Audit: one column each for who, when, and whether it was verified
        lines = ledger.format_audit_text({"ok": True, "broken_line": None, "changes": [older, recorded]}).splitlines()
        self.assertEqual(lines[0], "chain intact")
        self.assertEqual(_cells(lines[1]), TABLE_HEADINGS)
        self.assertEqual(_cells(lines[2])[:5], ["older-change", "michaelmullins", "2026-12-01 09:05", "no", "claude unknown"])
        self.assertEqual(_cells(lines[3])[:5], ["add-dns-lookup-app", "Michael Mullins (michaelmullins)", "2026-12-03 10:12", "yes", "claude 2.1.334"])

        # A pipe in a name can't break the Markdown table
        piped = {**recorded, "approved": {**recorded["approved"], "name": "Ann | Bob"}}
        self.assertIn("| Approved by | Ann \\| Bob (michaelmullins) |", ledger.format_entry_table(piped, intact))

    def test_approver_name_from_git(self) -> None:
        import getpass
        import json

        with tempfile.TemporaryDirectory(prefix="intheloop-gitname-") as tmp:
            base = pathlib.Path(tmp)
            env = self._env(base)
            subprocess.run(["git", "config", "--global", "user.name", "Trial User"], env=env, check=True)
            subprocess.run(["git", "config", "--global", "user.email", "trial@example.com"], env=env, check=True)
            # Git then sees neither the user's global config nor the system's: no name anywhere
            env_noname = {**env, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
            account = getpass.getuser()

            proj = base / "no-name-app"
            r_init = self._run("init", str(proj), "--harness", "opencode", cwd=base, env=env)
            self.assertEqual(r_init.returncode, 0, r_init.stderr + r_init.stdout)
            cdir = proj / "openspec" / "changes" / "add-bye"
            (cdir / "specs" / "bye").mkdir(parents=True)
            (cdir / "proposal.md").write_text("## Why\nBye.\n\n## What Changes\n- Add bye.\n", encoding="utf-8")
            (cdir / "tasks.md").write_text("## 1. Bye\n- [ ] 1.1 Say bye\n", encoding="utf-8")
            (cdir / "specs" / "bye" / "spec.md").write_text(
                "## ADDED Requirements\n\n### Requirement: Bye\nThe app SHALL say bye.\n\n"
                "#### Scenario: Says bye\n- **WHEN** run\n- **THEN** prints bye\n",
                encoding="utf-8",
            )
            approval_file = proj / ".intheloop" / "approvals" / "add-bye.json"

            def approve() -> dict:
                r = self._run("approve", "add-bye", cwd=proj, env=env_noname)
                self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
                return json.loads(approval_file.read_text(encoding="utf-8"))

            # 1. No name anywhere: approve still succeeds; the record keeps the account and has no `name`
            rec = approve()
            self.assertEqual(rec["user"], account)
            self.assertNotIn("name", rec)

            # 2. A name set for the project is the name git resolves for it, over the global "Trial User"
            subprocess.run(["git", "config", "user.name", "Project Owner"], cwd=proj, env=env, check=True)
            rec = approve()
            self.assertEqual(rec["name"], "Project Owner")
            self.assertEqual(len(rec["previous"]), 1)

            # 3. Without a commit (no identity): the table and the audit show the account alone
            subprocess.run(["git", "config", "--unset", "user.name"], cwd=proj, env=env_noname, check=True)
            self.assertNotIn("name", approve())
            (proj / "tests").mkdir()
            (proj / "tests" / "test_bye.py").write_text(
                "import unittest\nclass TestBye(unittest.TestCase):\n"
                "    # scenario: Bye/Says bye\n"
                "    def test_bye(self):\n        self.assertTrue(True)\n",
                encoding="utf-8",
            )
            r_ver = self._run("verify", "add-bye", "--cmd", f"{sys.executable} -m unittest discover -s tests", cwd=proj, env=env_noname)
            self.assertEqual(r_ver.returncode, 0, r_ver.stderr + r_ver.stdout)
            r_arc = self._run("archive", "add-bye", cwd=proj, env=env_noname)
            self.assertEqual(r_arc.returncode, 0, r_arc.stderr + r_arc.stdout)
            table = _table(r_arc.stdout)
            self.assertIn("| Change | add-bye |", table)
            self.assertIn(f"| Approved by | {account} |", table)
            self.assertIn("| Verified approval | no (no session record to read) |", table)
            self.assertTrue(any(line.startswith("| Commit | none (git identity missing") for line in table), table)
            self.assertIn("| Deviations | 2 |", table)
            self.assertEqual(table[-1], "| Ledger | chain intact |")

            r_aud_json = self._run("ledger", "audit", "--project", str(proj), "--json", cwd=proj, env=env_noname)
            self.assertEqual(r_aud_json.returncode, 0, r_aud_json.stderr)
            entry = json.loads(r_aud_json.stdout)["changes"][-1]
            self.assertEqual(entry["approved"]["user"], account)
            self.assertNotIn("name", entry["approved"])
            self.assertIsNone(entry["git"]["commit"])
            r_aud = self._run("ledger", "audit", "--project", str(proj), cwd=proj, env=env_noname)
            self.assertEqual(r_aud.returncode, 0, r_aud.stderr + r_aud.stdout)
            self.assertEqual(
                _cells(r_aud.stdout.splitlines()[2])[:4],
                ["add-bye", account, entry["approved"]["time"][:16].replace("T", " "), "no"],
            )


if __name__ == "__main__":
    unittest.main()
