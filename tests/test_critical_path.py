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


if __name__ == "__main__":
    unittest.main()
