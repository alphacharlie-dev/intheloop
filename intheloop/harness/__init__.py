"""Harness adapter registry and shared skill/confirmation helpers."""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import shutil
import sys
from collections.abc import Mapping
from types import ModuleType
from typing import Any

from .. import SUPPORTED_HARNESSES, UsageError, __version__
from ..project import check_harness

HARNESS_DISPLAY_NAMES: dict[str, str] = {
    "opencode": "OpenCode",
    "claude": "Claude Code",
}

SKILL_MARKER = ".intheloop-skill.json"
KNOWN_PROVIDER_HOSTS: dict[str, str] = {
    "anthropic": "api.anthropic.com",
    "openai": "api.openai.com",
    "deepseek": "api.deepseek.com",
    "openrouter": "openrouter.ai",
    "google": "generativelanguage.googleapis.com",
    "groq": "api.groq.com",
    "xai": "api.x.ai",
    "mistral": "api.mistral.ai",
    "together": "api.together.xyz",
}


def get_adapter(harness: str) -> ModuleType:
    check_harness(harness)
    if harness == "opencode":
        from . import opencode
        return opencode
    from . import claude
    return claude


def display_name(harness: str) -> str:
    return HARNESS_DISPLAY_NAMES.get(harness, harness)


def detect_harness(env: Mapping[str, str] | None = None) -> str | None:
    """Return the harness running the current process from its environment, or None."""
    source = os.environ if env is None else env
    is_claude = source.get("CLAUDECODE") == "1"
    is_opencode = source.get("OPENCODE") == "1" or bool(source.get("OPENCODE_SESSION_ID"))
    if is_claude and not is_opencode:
        return "claude"
    if is_opencode and not is_claude:
        return "opencode"
    return None


def installed_harnesses(
    project: pathlib.Path | None = None,
    env: Mapping[str, str] | None = None,
) -> list[str]:
    """Return harnesses that have intheloop's skill and gate set up (current or stale)."""
    found: list[str] = []
    for name in SUPPORTED_HARNESSES:
        inst = get_adapter(name).check_installed(project, env)
        if inst.get("skill") in ("current", "stale") and inst.get("gate") in ("current", "stale"):
            found.append(name)
    return found


def package_root() -> pathlib.Path:
    return pathlib.Path(__file__).resolve().parent.parent


def skill_source() -> pathlib.Path:
    return package_root() / "skill"


def adapter_file(name: str) -> pathlib.Path:
    return package_root() / "adapters" / name


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def skill_source_files(root: pathlib.Path | None = None) -> dict[str, str]:
    """Return {relative_posix_path: sha256} for all regular files in intheloop/skill/."""
    base = skill_source() if root is None else root
    if not base.is_dir():
        return {}
    out: dict[str, str] = {}
    for p in sorted(base.rglob("*")):
        if p.is_file() and not p.is_symlink():
            rel = p.relative_to(base).as_posix()
            out[rel] = _sha256(p.read_bytes())
    return out


def skill_status(target: pathlib.Path) -> str:
    """Return 'current', 'stale', 'missing', or 'foreign' for an installed skill directory."""
    if not os.path.lexists(target):
        return "missing"
    if target.is_symlink() or not target.is_dir():
        return "stale"
    marker_path = target / SKILL_MARKER
    if not marker_path.is_file():
        return "foreign"
    try:
        marker = json.loads(marker_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "stale"
    wanted = skill_source_files()
    if not isinstance(marker, dict) or marker.get("files") != wanted:
        return "stale"
    for rel, digest in wanted.items():
        fp = target / rel
        if not fp.is_file() or _sha256(fp.read_bytes()) != digest:
            return "stale"
    return "current"


def copy_skill(target: pathlib.Path) -> None:
    """Install a clean copy of intheloop/skill/ into target with its manifest."""
    src = skill_source()
    wanted = skill_source_files(src)
    if os.path.lexists(target):
        if target.is_symlink() or target.is_file():
            target.unlink()
        else:
            shutil.rmtree(target)
    target.mkdir(parents=True, exist_ok=True)
    for rel in wanted:
        dst = target / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes((src / rel).read_bytes())
    manifest = {"version": __version__, "files": wanted}
    (target / SKILL_MARKER).write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def remove_path(target: pathlib.Path) -> None:
    if not os.path.lexists(target):
        return
    if target.is_symlink() or target.is_file():
        target.unlink()
    else:
        shutil.rmtree(target)


def confirm(prompt: str, yes: bool) -> bool:
    if yes:
        return True
    try:
        answer = input(f"{prompt} [y/N] ").strip().lower()
    except EOFError:
        return False
    return answer in ("y", "yes")


def expand_home(path: str, env: Mapping[str, str] | None = None) -> pathlib.Path:
    source = os.environ if env is None else env
    home = source.get("HOME")
    if path == "~" and home:
        return pathlib.Path(home)
    if path.startswith("~/") and home:
        return pathlib.Path(home) / path[2:]
    return pathlib.Path(os.path.expanduser(path))
