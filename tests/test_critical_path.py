"""Critical-path end-to-end check: init -> change -> approve -> test -> verify -> archive -> ledger audit."""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent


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

            # Approve
            r_app = self._run("approve", "add-greeting", cwd=proj, env=env)
            self.assertEqual(r_app.returncode, 0, r_app.stderr + r_app.stdout)
            self.assertIn("approved add-greeting", r_app.stdout)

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
            import json
            aud_data = json.loads(r_aud_json.stdout)
            self.assertEqual(aud_data["changes"][-1]["harness"]["version"], "unknown")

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

            # 3. Both harnesses set up: init without --harness fails on new folder,
            #    succeeds on existing project using its recorded harness, and rejects --codegraph
            r_setup_oc = self._run("setup", "--harness", "opencode", "--yes", cwd=base, env=env)
            self.assertEqual(r_setup_oc.returncode, 0, r_setup_oc.stderr + r_setup_oc.stdout)
            proj_both = base / "proj-both"
            r_both = self._run("init", str(proj_both), cwd=base, env=env)
            self.assertNotEqual(r_both.returncode, 0)
            self.assertIn("--harness", r_both.stderr)
            self.assertFalse(proj_both.exists())

            r_rerun = self._run("init", str(proj_claude), cwd=base, env=env)
            self.assertEqual(r_rerun.returncode, 0, r_rerun.stderr + r_rerun.stdout)
            self.assertIn("in Claude Code", r_rerun.stdout)

            r_flag = self._run("init", str(proj_both), "--harness", "opencode", "--codegraph", cwd=base, env=env)
            self.assertNotEqual(r_flag.returncode, 0)

            r_init_oc = self._run("init", str(proj_both), "--harness", "opencode", cwd=base, env=env)
            self.assertEqual(r_init_oc.returncode, 0, r_init_oc.stderr + r_init_oc.stdout)
            self.assertIn("in OpenCode", r_init_oc.stdout)
            self.assertTrue((proj_both / ".codegraph").is_dir())
            self.assertTrue((proj_both / ".claude" / "skills").is_dir())
            self.assertTrue((proj_both / ".agents" / "skills").is_dir())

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
            slug = os.path.realpath(proj).replace("/", "-")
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
            self.assertIn("OpenSpec and .intheloop/ are already in place", r_fail.stderr)
            self.assertIn("intheloop init", r_fail.stderr)
            self.assertTrue((proj / "openspec").is_dir())
            self.assertTrue((proj / ".intheloop" / "project.json").is_file())
            self.assertFalse((proj / ".git").exists())

            # Rerunning init with working codegraph (without --harness) finishes the job
            r_recover = self._run("init", str(proj), cwd=base, env=env)
            self.assertEqual(r_recover.returncode, 0, r_recover.stderr + r_recover.stdout)
            self.assertTrue((proj / ".codegraph").is_dir())
            self.assertTrue((proj / ".git").is_dir())
            log_out = subprocess.run(["git", "log", "-1", "--oneline"], cwd=proj, capture_output=True, text=True, check=True)
            self.assertIn("init: intheloop project", log_out.stdout)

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
            slug = os.path.realpath(proj).replace("/", "-")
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


if __name__ == "__main__":
    unittest.main()
