"""Change hashing (with exemptions), approval records, and validity checks."""
from __future__ import annotations

import datetime as dt
import getpass
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
from collections.abc import Mapping
from typing import Any

from . import UsageError
from .harness import detect_harness, get_adapter, installed_harnesses
from .project import metadata_dir, read_project

HEADER = "Approve plan"
APPROVE = "Approve"

_TICKED = re.compile(r"- \[[xX]\]")
_DECIDED = re.compile(r"(?m)^## Decided without the user[ \t]*(?:\r?\n.*?)?(?=^## |\Z)", re.S)


def change_dir(root: pathlib.Path, change: str) -> pathlib.Path:
    return root / "openspec" / "changes" / change


def approval_path(root: pathlib.Path, change: str) -> pathlib.Path:
    return metadata_dir(root) / "approvals" / f"{change}.json"


def _file_digest(relative: str, path: pathlib.Path) -> str:
    """SHA-256 of one change file with the two build exemptions applied."""
    data = path.read_bytes()
    name = pathlib.PurePosixPath(relative).name
    if name == "tasks.md":
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            return hashlib.sha256(data).hexdigest()
        return hashlib.sha256(_TICKED.sub("- [ ]", text).encode("utf-8")).hexdigest()
    if name == "proposal.md":
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            return hashlib.sha256(data).hexdigest()
        cleaned = _DECIDED.sub("", text).rstrip("\r\n")
        if cleaned:
            cleaned += "\n"
        return hashlib.sha256(cleaned.encode("utf-8")).hexdigest()
    return hashlib.sha256(data).hexdigest()


def file_digests(root: pathlib.Path, change: str) -> dict[str, str]:
    folder = change_dir(root, change)
    if not folder.is_dir():
        raise UsageError(f"openspec/changes/{change} does not exist")
    digests = {
        p.relative_to(folder).as_posix(): _file_digest(p.relative_to(folder).as_posix(), p)
        for p in sorted(folder.rglob("*"))
        if p.is_file() and not p.is_symlink()
    }
    if not digests:
        raise UsageError(f"openspec/changes/{change} holds no files")
    return digests


def change_hash(digests: Mapping[str, str]) -> str:
    digest = hashlib.sha256()
    for rel in sorted(digests):
        digest.update(rel.encode("utf-8"))
        digest.update(b"\0")
        digest.update(digests[rel].encode("utf-8"))
        digest.update(b"\0")
    return digest.hexdigest()


def latest_edit_ms(root: pathlib.Path, change: str) -> int:
    folder = change_dir(root, change)
    stamps = [p.stat().st_mtime for p in folder.rglob("*") if p.is_file() and not p.is_symlink()]
    return int(max(stamps) * 1000) if stamps else 0


def load_record(root: pathlib.Path, change: str) -> dict[str, Any] | None:
    path = approval_path(root, change)
    if not path.is_file():
        return None
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise UsageError(f"corrupt approval record {path.name}: {exc}") from None
    if not isinstance(doc, dict) or not isinstance(doc.get("hash"), str):
        raise UsageError(f"invalid approval record {path.name}")
    return doc


def save_record(root: pathlib.Path, change: str, doc: Mapping[str, Any]) -> pathlib.Path:
    path = approval_path(root, change)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(dict(doc), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return path


def check_validity(root: pathlib.Path, change: str) -> dict[str, Any]:
    """Return {state, change, record, changed_file, message}.

    state is one of: valid, void, missing, archived.
    """
    record = load_record(root, change)
    if record is None:
        return {
            "state": "missing",
            "change": change,
            "record": None,
            "changed_file": None,
            "message": f"{change} is not approved",
        }
    folder = change_dir(root, change)
    if not folder.is_dir():
        return {
            "state": "archived",
            "change": change,
            "record": record,
            "changed_file": None,
            "message": f"{change} is archived",
        }
    current = file_digests(root, change)
    recorded = record.get("files") if isinstance(record.get("files"), dict) else {}
    changed_file: str | None = None
    for rel in sorted(current):
        if current[rel] != recorded.get(rel):
            changed_file = rel
            break
    if changed_file is None:
        for rel in sorted(recorded):
            if rel not in current:
                changed_file = rel
                break
    if changed_file is not None or change_hash(current) != record.get("hash"):
        when = record.get("time") or "approval"
        fname = changed_file or "change files"
        return {
            "state": "void",
            "change": change,
            "record": record,
            "changed_file": fname,
            "message": f"approval of {change} is void: {fname} changed since {when}",
        }
    return {
        "state": "valid",
        "change": change,
        "record": record,
        "changed_file": None,
        "message": format_approval_status(record),
    }


def format_approval_status(record: Mapping[str, Any]) -> str:
    short_hash = str(record.get("hash", ""))[:8]
    if record.get("verified"):
        return f"approved {record.get('change')} ({short_hash}) — verified"
    reason = record.get("reason") or "no session record to read"
    return f"approved {record.get('change')} ({short_hash}) — unverified: {reason}"


def active_approvals(root: pathlib.Path) -> list[dict[str, Any]]:
    """Validity results for every approval whose change folder still exists (not archived)."""
    folder = metadata_dir(root) / "approvals"
    if not folder.is_dir():
        return []
    results: list[dict[str, Any]] = []
    for path in sorted(folder.glob("*.json")):
        change = path.stem
        if not change_dir(root, change).is_dir():
            continue
        results.append(check_validity(root, change))
    return results


def validate_change(root: pathlib.Path, change: str) -> None:
    openspec_bin = shutil.which("openspec")
    if openspec_bin is None:
        raise UsageError(
            "openspec is not on PATH: install it with "
            "curl -fsSL https://openspec.dev/cli/install.sh | sh, then approve again"
        )
    try:
        proc = subprocess.run(
            [openspec_bin, "validate", change, "--strict"],
            cwd=root, capture_output=True, text=True, timeout=60,
        )
    except subprocess.TimeoutExpired:
        raise UsageError(f"openspec validate timed out for {change}") from None
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip()
        raise UsageError(f"openspec validate {change} --strict failed:\n{detail}" if detail
                         else f"openspec validate {change} --strict failed")


def _current_user() -> str:
    try:
        return getpass.getuser()
    except (OSError, KeyError):
        return "unknown"


def git_user_name(root: pathlib.Path) -> str | None:
    """The name git resolves for the project (`git config user.name`), or None when it has none."""
    try:
        proc = subprocess.run(
            ["git", "config", "user.name"], cwd=root, capture_output=True, text=True, timeout=10,
        )
    except (OSError, subprocess.SubprocessError, UnicodeDecodeError):
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout.strip() or None


def _verify_with_harness(
    root: pathlib.Path,
    change: str,
    edited_ms: int,
    default_harness: str | None,
    env: Mapping[str, str] | None = None,
) -> tuple[str, dict[str, Any]]:
    detected = detect_harness(env)
    if detected is not None:
        return detected, get_adapter(detected).verify_approval(root, change, edited_ms, env=env)

    checked: dict[str, dict[str, Any]] = {}
    for candidate in installed_harnesses(root, env):
        res = get_adapter(candidate).verify_approval(root, change, edited_ms, env=env)
        checked[candidate] = res
        if res.get("verified"):
            return candidate, res

    if default_harness:
        if default_harness in checked:
            return default_harness, checked[default_harness]
        return default_harness, get_adapter(default_harness).verify_approval(root, change, edited_ms, env=env)

    fallback: dict[str, Any] = {
        "verified": False,
        "reason": "no session record to read",
        "session": None,
        "answer_time": None,
    }
    for res in checked.values():
        if res.get("reason") and res["reason"] != "no session record to read":
            fallback = res
            break
    return "unknown", fallback


def approve_change(
    root: pathlib.Path,
    change: str,
    *,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    validate_change(root, change)
    digests = file_digests(root, change)
    digest = change_hash(digests)
    edited_ms = latest_edit_ms(root, change)

    meta = read_project(root)
    raw_default = meta.get("harness")
    default_harness = str(raw_default) if isinstance(raw_default, str) and raw_default else None
    harness_name, check = _verify_with_harness(root, change, edited_ms, default_harness, env=env)

    previous: list[dict[str, str]] = []
    try:
        old = load_record(root, change)
    except UsageError:
        old = None
    if old is not None:
        old_prev = old.get("previous")
        if isinstance(old_prev, list):
            previous.extend(item for item in old_prev if isinstance(item, dict))
        previous.append({"hash": str(old.get("hash", "")), "time": str(old.get("time", ""))})

    now_iso = dt.datetime.now().isoformat(timespec="seconds")
    record: dict[str, Any] = {
        "change": change,
        "harness": harness_name,
        "files": digests,
        "hash": digest,
        "user": _current_user(),
        "time": now_iso,
        "verified": bool(check.get("verified")),
        "reason": None if check.get("verified") else (check.get("reason") or "no session record to read"),
        "session": check.get("session"),
        "answer_time": check.get("answer_time"),
        "previous": previous,
    }
    git_name = git_user_name(root)
    if git_name:
        record["name"] = git_name
    save_record(root, change, record)
    return record
