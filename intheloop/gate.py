"""Edit-gate decision logic and refusal logging for OpenCode and Claude Code hooks."""
from __future__ import annotations

import datetime as dt
import json
import os
import pathlib
import re
import sys
import tempfile
from collections.abc import Mapping
from typing import Any

from . import approval as approval_mod
from . import project as project_mod
from . import shellcheck
from .harness import expand_home
from .harness import claude as claude_mod

WRITE_TOOLS = {
    "write", "edit", "multiedit", "notebookedit", "patch", "apply_patch",
    "str_replace", "create_file", "edit_file", "write_file",
}
SHELL_TOOLS = {"bash", "shell", "run_shell", "terminal"}
READ_TOOLS = {"read", "read_file", "view"}
EXEMPT_APPROVED_FILES = {"tasks.md", "proposal.md"}
NO_APPROVAL_MSG = "no approved change yet: draft the change, ask the user, then run intheloop approve <change>"

_PATCH_FILE_RE = re.compile(r"^\*\*\*\s+(?:Update|Add|Delete)\s+File:\s*(.+?)\s*$", re.M)
_SECRET_PATTERNS = (
    re.compile(r"\b(?:sk-[A-Za-z0-9_-]{16,}|ghp_[A-Za-z0-9]{20,}|gho_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16})\b"),
    re.compile(r"(?i)(Bearer\s+)[A-Za-z0-9._~+/=-]{8,}"),
    re.compile(r"(?i)((?:api[_-]?key|token|secret|password)\s*[=:]\s*)[^\s\"'&;]+"),
    re.compile(r"(https?://[^/\s:@]+:)[^/\s@]+(@)"),
)


def mask_secrets(text: str) -> str:
    out = _SECRET_PATTERNS[0].sub("<secret>", text)
    out = _SECRET_PATTERNS[1].sub(r"\1<secret>", out)
    out = _SECRET_PATTERNS[2].sub(r"\1<secret>", out)
    out = _SECRET_PATTERNS[3].sub(r"\1<secret>\2", out)
    return out


def _temp_roots() -> tuple[str, ...]:
    candidates = [tempfile.gettempdir(), "/tmp", "/var/tmp"]
    roots: list[str] = []
    for c in candidates:
        real = os.path.realpath(c)
        if real not in roots:
            roots.append(real)
    return tuple(roots)


def _is_under(path: pathlib.Path, parent: str | pathlib.Path) -> bool:
    p = os.path.realpath(path)
    base = os.path.realpath(parent)
    return p == base or p.startswith(base + os.sep)


def _is_in_temp(path: pathlib.Path, env: Mapping[str, str] | None = None) -> bool:
    real = os.path.realpath(path)
    home = (os.environ if env is None else env).get("HOME")
    if home:
        real_home = os.path.realpath(home)
        if real == real_home or real.startswith(real_home + os.sep):
            return False
    return any(real == t or real.startswith(t + os.sep) for t in _temp_roots())


_PROTECTED_FILES = {
    "opencode.json",
    ".claude/settings.json",
    ".claude/settings.local.json",
    ".opencode/plugins/intheloop-gate.js",
}
_PROTECTED_DIRS = (
    ".claude/skills/intheloop",
    ".opencode/skills/intheloop",
)


def _is_in_claude_plans(path: pathlib.Path, env: Mapping[str, str] | None = None) -> bool:
    return _is_under(path, claude_mod.config_dir(None, env) / "plans")


def _is_project_guard_file(root: pathlib.Path, resolved: pathlib.Path) -> bool:
    try:
        rel = resolved.relative_to(pathlib.Path(os.path.realpath(root))).as_posix()
    except ValueError:
        return False
    if rel in _PROTECTED_FILES:
        return True
    return any(rel == d or rel.startswith(d + "/") for d in _PROTECTED_DIRS)


def _extra_key_files(env: Mapping[str, str] | None = None) -> set[str]:
    """Optional user-maintained key-file list in $INTHELOOP_HOME/key-files.txt (paths only)."""
    found: set[str] = set()
    kf = project_mod.intheloop_home(env) / "key-files.txt"
    if kf.is_file():
        try:
            for line in kf.read_text(encoding="utf-8", errors="replace").splitlines():
                s = line.strip()
                if s and not s.startswith("#"):
                    found.add(os.path.realpath(os.path.expanduser(s)))
        except OSError:
            pass
    return found


def _extract_write_paths(tool: str, args: Mapping[str, Any]) -> list[str]:
    paths: list[str] = []
    for key in ("file_path", "filePath", "path", "notebook_path", "target_file", "filename"):
        val = args.get(key)
        if isinstance(val, str) and val.strip():
            paths.append(val.strip())
    if tool in ("patch", "apply_patch"):
        text = args.get("patchText") or args.get("patch") or args.get("input") or ""
        if isinstance(text, str):
            paths.extend(m.group(1).strip() for m in _PATCH_FILE_RE.finditer(text))
    return paths


def _check_write_target(
    raw: str,
    resolved: pathlib.Path,
    root: pathlib.Path,
    approved_changes: set[str],
    no_approval_reason: str,
    env: Mapping[str, str] | None = None,
) -> str | None:
    if not _is_under(resolved, root):
        if _is_in_temp(resolved, env) or _is_in_claude_plans(resolved, env):
            return None
        return f"outside the project: {raw}"
    if _is_project_guard_file(root, resolved):
        return "the gate and the skill are the user's to change"

    openspec_root = pathlib.Path(os.path.realpath(root / "openspec"))
    if not approved_changes:
        if not _is_under(resolved, openspec_root):
            return no_approval_reason
        return None

    # Approved change(s): freeze approved change files except tasks.md and proposal.md
    for change in sorted(approved_changes):
        cdir = pathlib.Path(os.path.realpath(root / "openspec" / "changes" / change))
        if _is_under(resolved, cdir):
            try:
                rel = resolved.relative_to(cdir).as_posix()
            except ValueError:
                rel = ""
            if rel not in EXEMPT_APPROVED_FILES:
                return f"{change} is approved: changing its specs needs a new approval (revise, ask, approve)"
    return None


def _log_refusal(root: pathlib.Path, change: str | None, reason: str, summary: str) -> None:
    entry = {
        "time": dt.datetime.now().isoformat(timespec="seconds"),
        "change": change,
        "reason": reason,
        "call": mask_secrets(" ".join(summary.split()))[:200],
    }
    log_path = project_mod.metadata_dir(root) / "gate.log"
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with open(log_path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, separators=(",", ":")) + "\n")
    except OSError:
        pass


def _last_archived_change(root: pathlib.Path) -> str | None:
    folder = project_mod.metadata_dir(root) / "approvals"
    if not folder.is_dir():
        return None
    archived: list[tuple[str, float, str]] = []
    for path in sorted(folder.glob("*.json")):
        change = path.stem
        if approval_mod.change_dir(root, change).is_dir():
            continue
        rec = approval_mod.load_record(root, change)
        when = str(rec.get("time") or "") if rec else ""
        try:
            mtime = path.stat().st_mtime
        except OSError:
            mtime = 0.0
        archived.append((when, mtime, change))
    if not archived:
        return None
    archived.sort()
    return archived[-1][2]


def decide(
    tool: str,
    arguments: Mapping[str, Any] | None,
    cwd: pathlib.Path | str,
    *,
    env: Mapping[str, str] | None = None,
    log: bool = True,
) -> tuple[bool, str | None, str | None]:
    """Decide (allowed, reason, active_change) for one tool call."""
    args = arguments if isinstance(arguments, Mapping) else {}
    tool_low = str(tool or "").strip().lower()
    cwd_path = pathlib.Path(cwd).resolve()

    root = project_mod.find_root(cwd_path)
    if root is None:
        return True, None, None

    try:
        active = approval_mod.active_approvals(root)
        valid = [a for a in active if a["state"] == "valid"]
        void = [a for a in active if a["state"] == "void"]
        archived_change = _last_archived_change(root) if not valid and not void else None
    except Exception as exc:
        reason = f"cannot read the project state ({exc}); run intheloop check"
        if log:
            _log_refusal(root, None, reason, f"{tool} {json.dumps(dict(args), default=str)}")
        return False, reason, None

    approved_changes = {a["change"] for a in valid}
    active_change = valid[0]["change"] if valid else (void[0]["change"] if void else None)
    if void:
        no_approval_reason = void[0]["message"]
    elif archived_change:
        no_approval_reason = (
            f"no approved change: {archived_change} is archived; "
            "draft a new change, ask the user, then run intheloop approve <change>"
        )
    else:
        no_approval_reason = NO_APPROVAL_MSG
    extra_keys = _extra_key_files(env)

    reason: str | None = None
    summary = f"{tool}"

    if tool_low in WRITE_TOOLS:
        paths = _extract_write_paths(tool_low, args)
        summary = f"{tool} {' '.join(paths)}"
        for raw in paths:
            p = expand_home(raw, env)
            if not p.is_absolute():
                p = cwd_path / p
            resolved = pathlib.Path(os.path.realpath(p))
            reason = _check_write_target(raw, resolved, root, approved_changes, no_approval_reason, env)
            if reason:
                break
    elif tool_low in READ_TOOLS:
        paths = _extract_write_paths(tool_low, args)
        summary = f"{tool} {' '.join(paths)}"
        for raw in paths:
            p = expand_home(raw, env)
            if not p.is_absolute():
                p = cwd_path / p
            resolved = pathlib.Path(os.path.realpath(p))
            if shellcheck.is_key_file(raw, resolved, extra_keys):
                reason = f"never read or print key file: {raw}"
                break
    elif tool_low in SHELL_TOOLS:
        cmd = str(args.get("command") or args.get("cmd") or "")
        summary = f"{tool} {cmd}"
        info = shellcheck.analyze(cmd, cwd=cwd_path, root=root, env=env, extra_key_files=extra_keys)
        if info["refusal"]:
            reason = info["refusal"]
        else:
            for raw, resolved in info["write_targets"]:
                reason = _check_write_target(raw, resolved, root, approved_changes, no_approval_reason, env)
                if reason:
                    break
            if reason is None and info["is_project_dep_install"] and not approved_changes:
                reason = no_approval_reason

    if reason is not None:
        if log:
            _log_refusal(root, active_change, reason, summary)
        return False, reason, active_change
    return True, None, active_change


def parse_hook_payload(harness: str, raw_stdin: str) -> tuple[str, dict[str, Any], str]:
    """Extract (tool, arguments, cwd) from a harness hook JSON payload."""
    data = json.loads(raw_stdin) if raw_stdin.strip() else {}
    if not isinstance(data, dict):
        raise ValueError("hook payload is not a JSON object")
    if harness == "claude":
        tool = str(data.get("tool_name") or data.get("tool") or "")
        args = data.get("tool_input") if isinstance(data.get("tool_input"), dict) else data.get("args")
        cwd = str(data.get("cwd") or os.getcwd())
    else:
        tool = str(data.get("tool") or data.get("tool_name") or "")
        args = data.get("args") if isinstance(data.get("args"), dict) else data.get("tool_input")
        cwd = str(data.get("cwd") or data.get("directory") or os.getcwd())
    return tool, (args if isinstance(args, dict) else {}), cwd


def run_gate(harness: str, raw_stdin: str) -> tuple[int, str | None]:
    """Entry point for `intheloop gate --harness <h>`. Returns (exit_code, stderr_message)."""
    try:
        project_mod.check_harness(harness)
        tool, args, cwd = parse_hook_payload(harness, raw_stdin)
        allowed, reason, _ = decide(tool, args, cwd)
        if allowed:
            return 0, None
        return 2, f"intheloop gate: {reason}"
    except Exception as exc:
        return 2, f"intheloop gate: cannot read the project state ({exc}); run intheloop check"
