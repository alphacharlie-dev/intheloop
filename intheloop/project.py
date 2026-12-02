"""Project root discovery, .intheloop/ metadata (legacy .apprentice/ still read), home folder, and project init."""
from __future__ import annotations

import json
import os
import pathlib
import shutil
import subprocess
import sys
from collections.abc import Mapping
from typing import Any

from . import SUPPORTED_HARNESSES, UsageError

METADATA_DIR = ".intheloop"
LEGACY_METADATA_DIR = ".apprentice"
PROJECT_FILE = "project.json"
DEFAULT_GITIGNORE = (
    ".intheloop/gate.log",
    ".codegraph/",
    "node_modules/",
    "__pycache__/",
    "*.py[cod]",
    ".venv/",
    ".DS_Store",
)
REQUIRED_GITIGNORE = (".intheloop/gate.log", ".codegraph/")


def check_platform() -> None:
    if sys.platform not in ("linux", "darwin"):
        raise UsageError(f"unsupported platform: {sys.platform} (supported: linux, darwin)")


def check_harness(harness: str) -> str:
    if harness not in SUPPORTED_HARNESSES:
        raise UsageError(
            f"unsupported harness: {harness} (supported: {', '.join(SUPPORTED_HARNESSES)})"
        )
    return harness


def intheloop_home(env: Mapping[str, str] | None = None) -> pathlib.Path:
    """The user's home folder for the ledger and key files.

    INTHELOOP_HOME wins; APPRENTICE_HOME (the previous name) is accepted when
    INTHELOOP_HOME is unset. The default is ~/.intheloop/, read from the previous
    ~/.apprentice/ until setup moves it.
    """
    source = os.environ if env is None else env
    raw = source.get("INTHELOOP_HOME")
    if raw:
        return pathlib.Path(os.path.expanduser(raw))
    raw = source.get("APPRENTICE_HOME")
    if raw:
        return pathlib.Path(os.path.expanduser(raw))
    home = source.get("HOME")
    base = pathlib.Path(home) if home else pathlib.Path.home()
    modern = base / ".intheloop"
    if modern.exists() or not (base / ".apprentice").exists():
        return modern
    return base / ".apprentice"


def legacy_home(env: Mapping[str, str] | None = None) -> pathlib.Path | None:
    """The previous ~/.apprentice/ home folder, when it exists and ~/.intheloop/ doesn't.

    None when INTHELOOP_HOME or APPRENTICE_HOME is set: then the home folder is
    chosen explicitly and there is nothing to move.
    """
    source = os.environ if env is None else env
    if source.get("INTHELOOP_HOME") or source.get("APPRENTICE_HOME"):
        return None
    home = source.get("HOME")
    base = pathlib.Path(home) if home else pathlib.Path.home()
    old = base / ".apprentice"
    if (base / ".intheloop").exists() or not old.exists():
        return None
    return old


def move_home(old: pathlib.Path) -> str:
    """Rename the previous home folder to ~/.intheloop/. Returns a note on failure."""
    new = old.parent / ".intheloop"
    try:
        os.rename(old, new)
    except OSError as exc:
        return f"could not move {old} to {new}: {exc}"
    return ""


def metadata_dir(root: pathlib.Path) -> pathlib.Path:
    """The project's .intheloop/ folder, falling back to a legacy .apprentice/ one."""
    modern = root / METADATA_DIR
    if modern.exists():
        return modern
    legacy = root / LEGACY_METADATA_DIR
    if legacy.exists():
        return legacy
    return modern


def find_root(start: pathlib.Path | str | None = None) -> pathlib.Path | None:
    """Nearest folder at or above start holding openspec/ and .intheloop/ (a legacy .apprentice/ counts)."""
    here = pathlib.Path(start if start is not None else os.getcwd()).resolve()
    if here.is_file():
        here = here.parent
    for candidate in (here, *here.parents):
        if (candidate / "openspec").is_dir() and (
            (candidate / METADATA_DIR).is_dir() or (candidate / LEGACY_METADATA_DIR).is_dir()
        ):
            return candidate
    return None


def require_root(start: pathlib.Path | str | None = None) -> pathlib.Path:
    root = find_root(start)
    if root is None:
        raise UsageError("not inside an intheloop project (run `intheloop init` first)")
    return root


def read_project(root: pathlib.Path) -> dict[str, Any]:
    target = metadata_dir(root) / PROJECT_FILE
    if not target.is_file():
        return {}
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise UsageError(f"cannot read {target}: {exc}") from None
    if not isinstance(data, dict):
        raise UsageError(f"{target} must hold a JSON object")
    return data


def write_project(root: pathlib.Path, data: Mapping[str, Any]) -> None:
    target = metadata_dir(root) / PROJECT_FILE
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps(dict(data), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, target)


def _in_git_repo(target: pathlib.Path) -> bool:
    proc = subprocess.run(
        ["git", "rev-parse", "--is-inside-work-tree"],
        cwd=target, capture_output=True, text=True,
    )
    return proc.returncode == 0 and proc.stdout.strip() == "true"


def _rename_metadata_dir(target: pathlib.Path) -> bool:
    """Rename a legacy .apprentice/ project folder to .intheloop/ (git mv when tracked)."""
    legacy = target / LEGACY_METADATA_DIR
    modern = target / METADATA_DIR
    if not legacy.is_dir() or modern.exists():
        return False
    renamed = False
    if _in_git_repo(target):
        proc = subprocess.run(
            ["git", "mv", LEGACY_METADATA_DIR, METADATA_DIR],
            cwd=target, capture_output=True, text=True,
        )
        renamed = proc.returncode == 0 and modern.is_dir()
    if not renamed:
        os.rename(legacy, modern)
        renamed = modern.is_dir()
    if renamed:
        _migrate_gitignore(target)
    return renamed


def _migrate_gitignore(target: pathlib.Path) -> None:
    """Point an existing .gitignore's gate.log line at the renamed folder."""
    gi = target / ".gitignore"
    if not gi.is_file():
        return
    text = gi.read_text(encoding="utf-8", errors="replace")
    old_entry = f"{LEGACY_METADATA_DIR}/gate.log"
    if old_entry in text:
        gi.write_text(text.replace(old_entry, f"{METADATA_DIR}/gate.log"), encoding="utf-8")


def default_test_cmd(root: pathlib.Path) -> str | None:
    pkg = root / "package.json"
    if pkg.is_file():
        try:
            data = json.loads(pkg.read_text(encoding="utf-8"))
            scripts = data.get("scripts") if isinstance(data, dict) else None
            if isinstance(scripts, dict) and isinstance(scripts.get("test"), str) and scripts["test"].strip():
                return "npm test"
        except (OSError, ValueError):
            pass
    tests_dir = root / "tests"
    if tests_dir.is_dir():
        for path in tests_dir.rglob("*.py"):
            if path.name.startswith("test_") or path.name.endswith("_test.py"):
                return "python3 -m pytest"
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in (".git", "node_modules", ".venv", ".codegraph")]
        if any(name.endswith(".test.js") for name in filenames):
            return "node --test"
    return None


def _ensure_gitignore(target: pathlib.Path) -> None:
    gi = target / ".gitignore"
    if not gi.exists():
        gi.write_text("\n".join(DEFAULT_GITIGNORE) + "\n", encoding="utf-8")
        return
    existing = gi.read_text(encoding="utf-8", errors="replace")
    lines = {line.strip() for line in existing.splitlines()}
    missing = [entry for entry in REQUIRED_GITIGNORE if entry not in lines]
    if missing:
        prefix = "" if (not existing or existing.endswith("\n")) else "\n"
        with open(gi, "a", encoding="utf-8") as handle:
            handle.write(prefix + "\n".join(missing) + "\n")


def init_project(
    directory: str = ".",
    harness: str | None = None,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    from .harness import installed_harnesses

    check_platform()
    target = pathlib.Path(directory).expanduser().resolve()
    existing_meta = read_project(target) if target.is_dir() else {}
    recorded = existing_meta.get("harness")
    installed = installed_harnesses(target, env)
    if harness is not None:
        check_harness(harness)
    elif isinstance(recorded, str) and recorded:
        harness = check_harness(recorded)
    else:
        if len(installed) == 1:
            harness = installed[0]
        elif len(installed) > 1:
            harness = None
        else:
            raise UsageError(
                "no harness has intheloop set up: "
                "pass --harness opencode or --harness claude (or run `intheloop setup --harness <name>` first)"
            )

    openspec_bin = shutil.which("openspec")
    if openspec_bin is None:
        raise UsageError(
            "openspec is not on PATH: install it with "
            "curl -fsSL https://openspec.dev/cli/install.sh | sh, then run intheloop init again"
        )
    cg_bin = shutil.which("codegraph")
    if cg_bin is None:
        raise UsageError(
            "codegraph is not on PATH: install it with npx @colbymchenry/codegraph, "
            "then run intheloop init again"
        )

    target.mkdir(parents=True, exist_ok=True)
    existing_repo = _in_git_repo(target)

    tools_arg = ",".join(installed) if len(installed) > 1 else str(harness)
    proc = subprocess.run(
        [openspec_bin, "init", "--tools", tools_arg, "--scope", "project", "--no-animation"],
        cwd=target, capture_output=True, text=True, timeout=60,
    )
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip()
        raise UsageError(f"openspec init failed: {detail[:300]}")

    notes: list[str] = []
    if _rename_metadata_dir(target):
        notes.append(f"renamed legacy {LEGACY_METADATA_DIR}/ to {METADATA_DIR}/")
    (target / METADATA_DIR).mkdir(exist_ok=True)
    meta = read_project(target)
    if harness is not None and "harness" not in meta:
        meta["harness"] = harness
        write_project(target, meta)
    recorded_harness: str | None = str(meta["harness"]) if meta.get("harness") else None

    _ensure_gitignore(target)

    committed = False
    if not existing_repo:
        subprocess.run(["git", "init"], cwd=target, capture_output=True, text=True, check=True)
        subprocess.run(["git", "add", "-A"], cwd=target, capture_output=True, text=True, check=True)
        c_proc = subprocess.run(
            ["git", "commit", "-m", "init: intheloop project"],
            cwd=target, capture_output=True, text=True,
        )
        if c_proc.returncode == 0:
            committed = True
        else:
            detail = (c_proc.stderr or c_proc.stdout).strip().splitlines()
            msg = detail[0] if detail else "git commit failed"
            notes.append(f"initial git commit skipped ({msg}); set git user.name and user.email")

    if committed:
        partial_note = (
            "OpenSpec, .intheloop/ and the first git commit are already in place; "
            "fix the problem and run `intheloop init` again to finish"
        )
    else:
        partial_note = (
            "OpenSpec and .intheloop/ are already in place; "
            "fix the problem and run `intheloop init` again to finish"
        )
    indexed = False
    try:
        cg_proc = subprocess.run([cg_bin, "init", "--yes"], cwd=target, capture_output=True, text=True, timeout=600)
    except subprocess.TimeoutExpired:
        raise UsageError(f"codegraph init timed out after 600s ({partial_note})") from None
    if cg_proc.returncode == 0:
        indexed = True
    else:
        detail = (cg_proc.stderr or cg_proc.stdout).strip()
        raise UsageError(f"codegraph init failed: {detail[:200]} ({partial_note})")

    return {
        "root": str(target),
        "harness": recorded_harness,
        "existing_repo": existing_repo,
        "committed": committed,
        "indexed": indexed,
        "notes": notes,
    }
