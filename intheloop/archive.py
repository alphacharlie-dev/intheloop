"""Change archiving: verify, openspec archive, git commit, ledger append, and codegraph sync."""
from __future__ import annotations

import hashlib
import json
import pathlib
import shutil
import subprocess
from typing import Any

from . import SUPPORTED_HARNESSES, UsageError, __version__
from . import approval as approval_mod
from . import coverage as coverage_mod
from . import ledger as ledger_mod
from . import project as project_mod
from .harness import get_adapter


def _read_gate_refusals(root: pathlib.Path, change: str, since: str | None) -> list[dict[str, str]]:
    log = project_mod.metadata_dir(root) / "gate.log"
    if not log.is_file():
        return []
    deviations: list[dict[str, str]] = []
    try:
        lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    for line in lines:
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if not isinstance(entry, dict):
            continue
        ts = str(entry.get("time") or "")
        entry_change = entry.get("change")
        if entry_change == change or (not entry_change and (since is None or ts >= since)):
            reason = str(entry.get("reason") or "refused")
            deviations.append({"what": f"gate refusal: {reason}", "time": ts})
    return deviations


def _git_identity_fix(root: pathlib.Path) -> str | None:
    name = subprocess.run(["git", "config", "user.name"], cwd=root, capture_output=True, text=True).stdout.strip()
    email = subprocess.run(["git", "config", "user.email"], cwd=root, capture_output=True, text=True).stdout.strip()
    missing: list[str] = []
    if not name:
        missing.append('git config --global user.name "<Your Name>"')
    if not email:
        missing.append('git config --global user.email "<you@example.com>"')
    if missing:
        return "git identity missing; run " + " and ".join(missing)
    return None


def _commit_change(root: pathlib.Path, change: str, short_hash: str) -> tuple[dict[str, Any], list[dict[str, str]]]:
    in_repo = subprocess.run(
        ["git", "rev-parse", "--is-inside-work-tree"], cwd=root, capture_output=True, text=True,
    )
    if in_repo.returncode != 0:
        init_proc = subprocess.run(["git", "init"], cwd=root, capture_output=True, text=True)
        if init_proc.returncode != 0:
            detail = (init_proc.stderr or init_proc.stdout).strip()
            return {"commit": None, "reason": f"git init failed: {detail[:200]}"}, []

    fix = _git_identity_fix(root)
    if fix is not None:
        return {"commit": None, "reason": fix}, []

    subprocess.run(["git", "add", "-A"], cwd=root, capture_output=True, text=True)
    # Never commit gate.log even if not ignored (either folder name)
    subprocess.run(["git", "reset", "--", ".intheloop/gate.log"], cwd=root, capture_output=True, text=True)
    subprocess.run(["git", "reset", "--", ".apprentice/gate.log"], cwd=root, capture_output=True, text=True)

    msg = f"{change} ({short_hash}): archived by intheloop"
    commit_proc = subprocess.run(["git", "commit", "-m", msg], cwd=root, capture_output=True, text=True)
    if commit_proc.returncode != 0:
        detail = (commit_proc.stderr or commit_proc.stdout).strip().splitlines()[0]
        return {"commit": None, "reason": detail[:300]}, []

    sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True).stdout.strip()
    status = subprocess.run(["git", "status", "--porcelain"], cwd=root, capture_output=True, text=True).stdout.strip()
    dirty = bool(status)

    tree = subprocess.run(
        ["git", "diff-tree", "--no-commit-id", "--name-only", "-r", "--root", "HEAD"],
        cwd=root, capture_output=True, text=True,
    )
    committed_files: list[dict[str, str]] = []
    for rel in sorted(line.strip() for line in tree.stdout.splitlines() if line.strip()):
        full = root / rel
        if full.is_file() and not full.is_symlink():
            digest = hashlib.sha256(full.read_bytes()).hexdigest()
            committed_files.append({"path": rel, "sha256": digest})
    return {"commit": sha, "dirty": dirty}, committed_files


def archive_change(root: pathlib.Path, change: str, force_reason: str | None = None) -> dict[str, Any]:
    v = coverage_mod.verify_change(root, change)
    now = ledger_mod.now_iso()
    deviations: list[dict[str, str]] = []

    if not v["ok"]:
        if force_reason is None:
            problems: list[str] = []
            if v["approval"]["state"] != "valid":
                problems.append(v["approval"]["message"])
            if v["tests"].get("error"):
                problems.append(v["tests"]["error"])
            elif v["tests"].get("exit_code") != 0:
                problems.append(f"tests failed (exit {v['tests'].get('exit_code')})")
            for sc in v["uncovered"]:
                problems.append(f"uncovered: {sc}")
            raise UsageError(
                f"archive refused for {change}:\n" + "\n".join(f"  - {p}" for p in problems)
            )
        deviations.append({"what": f"archive --force: {force_reason}", "time": now})
        if v["approval"]["state"] != "valid":
            deviations.append({"what": f"overridden approval: {v['approval']['message']}", "time": now})
        if v["tests"].get("error"):
            deviations.append({"what": f"overridden tests: {v['tests']['error']}", "time": now})
        elif v["tests"].get("exit_code") != 0:
            deviations.append({"what": f"overridden tests: exit {v['tests'].get('exit_code')}", "time": now})
        for sc in v["uncovered"]:
            deviations.append({"what": f"overridden uncovered: {sc}", "time": now})

    app_rec = approval_mod.load_record(root, change) or {}
    for prev in app_rec.get("previous") or []:
        if isinstance(prev, dict):
            prev_hash = str(prev.get("hash") or "")[:8]
            deviations.append({"what": f"re-approved (previous {prev_hash})", "time": str(prev.get("time") or now)})

    since = ledger_mod.last_archived_time(root)
    deviations.extend(_read_gate_refusals(root, change, since))

    openspec_bin = shutil.which("openspec")
    if openspec_bin is None:
        raise UsageError(
            "openspec is not on PATH: install it with "
            "curl -fsSL https://openspec.dev/cli/install.sh | sh, then run intheloop archive again"
        )
    arch_proc = subprocess.run(
        [openspec_bin, "archive", change, "--yes"],
        cwd=root, capture_output=True, text=True, timeout=60,
    )
    if arch_proc.returncode != 0:
        detail = (arch_proc.stderr or arch_proc.stdout).strip()
        raise UsageError(f"openspec archive {change} --yes failed:\n{detail}" if detail
                         else f"openspec archive {change} --yes failed")

    archived_at = ledger_mod.now_iso()
    short_hash = str(app_rec.get("hash") or "unapproved")[:8]
    git_info, committed_files = _commit_change(root, change, short_hash)

    meta = project_mod.read_project(root)
    harness_name = str(app_rec.get("harness") or meta.get("harness") or "unknown")
    if harness_name in SUPPORTED_HARNESSES:
        adapter = get_adapter(harness_name)
        h_ver = adapter.session_version(root, app_rec.get("session")) or "unknown"
        raw_models = adapter.session_models(root, app_rec.get("session"))
    else:
        h_ver = "unknown"
        raw_models = []
    models = [
        {"model": str(m.get("model") or "unknown"), "host": ledger_mod.extract_host(m.get("host"))}
        for m in raw_models if isinstance(m, dict)
    ]

    # `name` is the approver's git name; records from before it was recorded have none
    raw_name = app_rec.get("name")
    approved: dict[str, Any] = {"user": app_rec.get("user")}
    if isinstance(raw_name, str) and raw_name.strip():
        approved["name"] = raw_name.strip()
    approved.update(
        time=app_rec.get("time"),
        verified=bool(app_rec.get("verified")),
        reason=app_rec.get("reason"),
        session=app_rec.get("session"),
        previous=list(app_rec.get("previous") or []),
    )

    record: dict[str, Any] = {
        "type": "change",
        "project": str(root),
        "change": change,
        "hash": app_rec.get("hash"),
        "approved": approved,
        "archived": archived_at,
        "harness": {"name": harness_name, "version": h_ver},
        "models": models,
        "verify": {
            "ok": bool(v["ok"]),
            "command": v["tests"].get("command"),
            "exit_code": v["tests"].get("exit_code"),
            "scenarios": len(v["scenarios"]),
            "automated": len(v["automated"]),
            "manual": len(v["manual"]),
            "uncovered": len(v["uncovered"]),
        },
        "files": committed_files,
        "git": git_info,
        "deviations": deviations,
        "intheloop": __version__,
    }
    line_no = ledger_mod.append(record)
    chain_ok, broken_line = ledger_mod.verify_chain()

    notes: list[str] = []
    if git_info.get("commit") is None and git_info.get("reason"):
        notes.append(f"git commit skipped: {git_info['reason']}")

    if (root / ".codegraph").is_dir():
        cg = shutil.which("codegraph")
        if cg:
            cg_proc = subprocess.run([cg, "sync"], cwd=root, capture_output=True, text=True, timeout=120)
            if cg_proc.returncode != 0:
                detail = (cg_proc.stderr or cg_proc.stdout).strip()
                notes.append(f"codegraph sync failed: {detail[:200]}")

    return {
        "change": change,
        "archived": archived_at,
        "git": git_info,
        "ledger_line": line_no,
        "chain": {"ok": chain_ok, "broken_line": broken_line},
        "record": record,
        "manual": v["manual"],
        "notes": notes,
    }


def format_archive_text(result: dict[str, Any]) -> str:
    commit = result["git"].get("commit")
    commit_label = f"commit {str(commit)[:7]}" if commit else "commit none"
    lines = [
        f"archived {result['change']} at {result['archived']} ({commit_label}, ledger line {result['ledger_line']})"
    ]
    for note in result.get("notes") or []:
        lines.append(f"note: {note}")
    manual = result.get("manual") or []
    if manual:
        lines.append("manual checklist:")
        for item in manual:
            lines.append(f"  - {item['scenario']}: {item['check']}")
    # Last, the ledger entry itself, for the agent to pass on in its report
    lines.append("")
    lines.append(ledger_mod.format_entry_table(result["record"], result["chain"]))
    return "\n".join(lines)
