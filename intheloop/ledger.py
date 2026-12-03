"""Tamper-evident audit ledger with file locking, chain checks, and audit table."""
from __future__ import annotations

import datetime as dt
import fcntl
import hashlib
import json
import os
import pathlib
from collections.abc import Mapping, Sequence
from typing import Any
from urllib.parse import urlsplit

from . import UsageError
from .harness import display_name
from .project import intheloop_home

AUDIT_HEADINGS = (
    "CHANGE", "APPROVED BY", "APPROVED AT", "VERIFIED",
    "HARNESS", "MODELS", "FILES", "VERIFY", "COMMIT", "DEVIATIONS",
)


def ledger_path(env: Mapping[str, str] | None = None) -> pathlib.Path:
    return intheloop_home(env) / "ledger.jsonl"


def now_iso() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


def chain_status(ok: bool, broken_line: int | None) -> str:
    return "chain intact" if ok else f"chain broken at line {broken_line}"


def extract_host(url_or_host: str | None) -> str:
    """Return only the hostname from a URL or host string, never credentials or path."""
    if not url_or_host:
        return "unknown"
    raw = str(url_or_host).strip()
    if not raw:
        return "unknown"
    parsed = urlsplit(raw if "://" in raw else f"//{raw}")
    host = (parsed.hostname or "").lower()
    return host or "unknown"


def append(record: Mapping[str, Any], env: Mapping[str, str] | None = None) -> int:
    """Append one record under an exclusive flock with SHA-256 `prev` link. Returns 1-based line number."""
    path = ledger_path(env)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a+b") as handle:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            try:
                handle.seek(0)
                lines = handle.read().splitlines(keepends=True)
                prev = hashlib.sha256(lines[-1]).hexdigest() if lines else None
                out = {**record, "prev": prev}
                payload = (json.dumps(out, separators=(",", ":")) + "\n").encode("utf-8")
                handle.seek(0, os.SEEK_END)
                handle.write(payload)
                handle.flush()
                return len(lines) + 1
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    except OSError as exc:
        raise UsageError(f"cannot write ledger {path}: {exc.strerror or exc}") from None


def verify_chain(env: Mapping[str, str] | None = None) -> tuple[bool, int | None]:
    """Check the `prev` SHA-256 chain across the whole ledger.

    Returns (True, None) when intact, or (False, lineno) at the first broken 1-based line.
    """
    path = ledger_path(env)
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return True, None
    except OSError as exc:
        raise UsageError(f"cannot read ledger {path}: {exc.strerror or exc}") from None
    prev_hash: str | None = None
    chained = False
    for lineno, line in enumerate(raw.splitlines(keepends=True), 1):
        try:
            record = json.loads(line.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return False, lineno
        if not isinstance(record, dict):
            return False, lineno
        if "prev" in record:
            chained = True
            if record["prev"] != prev_hash:
                return False, lineno
        elif chained:
            return False, lineno
        prev_hash = hashlib.sha256(line).hexdigest()
    return True, None


def read_records(env: Mapping[str, str] | None = None) -> list[dict[str, Any]]:
    path = ledger_path(env)
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    except OSError as exc:
        raise UsageError(f"cannot read ledger {path}: {exc.strerror or exc}") from None
    records: list[dict[str, Any]] = []
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if isinstance(rec, dict):
            records.append(rec)
    return records


def _project_matches(value: Any, query: str) -> bool:
    if not isinstance(value, str):
        return False
    try:
        return os.path.realpath(value) == os.path.realpath(os.path.expanduser(query))
    except OSError:
        return value == query


def last_archived_time(project: pathlib.Path, env: Mapping[str, str] | None = None) -> str | None:
    target = str(project)
    last: str | None = None
    for rec in read_records(env):
        if rec.get("type") == "change" and _project_matches(rec.get("project"), target):
            ts = rec.get("archived") or rec.get("ts")
            if isinstance(ts, str):
                last = ts
    return last


def audit(project: str | None = None, env: Mapping[str, str] | None = None) -> dict[str, Any]:
    ok, broken_line = verify_chain(env)
    changes = [
        rec for rec in read_records(env)
        if rec.get("type") == "change"
        and (project is None or _project_matches(rec.get("project"), project))
    ]
    return {"ok": ok, "broken_line": broken_line, "changes": changes}


def _harness_cell(rec: Mapping[str, Any]) -> str:
    h = rec.get("harness")
    if isinstance(h, Mapping):
        name = str(h.get("name") or "").strip()
        ver = str(h.get("version") or "").strip()
        if name and ver and ver.lower().startswith(name.lower()):
            return ver
        return f"{name} {ver}".strip() or "-"
    if isinstance(h, str) and h.strip():
        return h.strip()
    return "-"


def _models_cell(rec: Mapping[str, Any]) -> str:
    models = rec.get("models")
    if isinstance(models, list) and models:
        parts: list[str] = []
        for item in models:
            if isinstance(item, Mapping):
                model = str(item.get("model") or "")
                host = str(item.get("host") or "")
                if host and host != "unknown" and model:
                    parts.append(f"{host}:{model}")
                elif model:
                    parts.append(model)
        return ", ".join(parts) if parts else "-"
    # Backwards-compatible display for v1 records (lead/coder)
    parts = []
    for key in ("lead", "coder"):
        role = rec.get(key)
        if isinstance(role, Mapping):
            model = role.get("model")
            host = role.get("host")
            if host and model:
                parts.append(f"{host}:{model}")
            elif model:
                parts.append(str(model))
    return ", ".join(parts) if parts else "-"


def _files_cell(rec: Mapping[str, Any]) -> str:
    files = rec.get("files")
    if isinstance(files, list):
        return str(len(files))
    tasks = rec.get("tasks")
    if isinstance(tasks, list):
        return str(sum(len(t.get("files") or ()) for t in tasks if isinstance(t, Mapping)))
    return "-"


def _verify_counts(v: Mapping[str, Any]) -> tuple[str, int | None, Any]:
    """(status, scenarios covered, scenarios total) from a record's verify block."""
    status = "pass" if v.get("ok") else "fail"
    total = v.get("scenarios")
    if total is None:
        return status, None, None
    if "automated" in v:
        covered = int(v.get("automated") or 0) + int(v.get("manual") or 0)
    else:
        covered = int(v.get("covered") or 0)
    return status, covered, total


def _verify_cell(rec: Mapping[str, Any]) -> str:
    v = rec.get("verify")
    if not isinstance(v, Mapping):
        return "-"
    status, covered, total = _verify_counts(v)
    return f"{status} {covered}/{total}" if total is not None else status


def approver_label(app: Mapping[str, Any]) -> str:
    """`<git name> (<account>)`, the account alone when no name was recorded, or `-`."""
    user = str(app.get("user") or "").strip()
    name = str(app.get("name") or "").strip()
    if name and user:
        return f"{name} ({user})"
    return user or name or "-"


def _minute(value: Any) -> str:
    """`2026-12-03 10:12` from a recorded ISO time; the raw text when it doesn't parse."""
    raw = str(value or "").strip()
    if not raw:
        return "-"
    try:
        parsed = dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return raw
    return parsed.isoformat(timespec="minutes").replace("T", " ")


def _layout(rows: Sequence[Sequence[str]], right: Sequence[int] = ()) -> list[str]:
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]
    out: list[str] = []
    for row in rows:
        cells = [cell.rjust(widths[i]) if i in right else cell.ljust(widths[i]) for i, cell in enumerate(row)]
        out.append("  ".join(cells).rstrip())
    return out


def format_audit_text(result: Mapping[str, Any]) -> str:
    status = chain_status(result["ok"], result["broken_line"])
    changes = result.get("changes") or []
    if not changes:
        return f"{status}\n(no changes recorded)"
    rows: list[list[str]] = [list(AUDIT_HEADINGS)]
    for rec in changes:
        app = rec.get("approved") if isinstance(rec.get("approved"), Mapping) else {}
        g = rec.get("git") if isinstance(rec.get("git"), Mapping) else {}
        if g.get("commit"):
            commit_cell = f"{str(g['commit'])[:7]}{'*' if g.get('dirty') else ''}"
        elif g:
            reason = str(g.get("reason") or "no commit")
            commit_cell = f"none ({reason[:28]})"
        else:
            commit_cell = "-"
        devs = rec.get("deviations") if isinstance(rec.get("deviations"), list) else []
        rows.append([
            str(rec.get("change") or "-"),
            approver_label(app),
            _minute(app.get("time")),
            "yes" if app.get("verified") else "no",
            _harness_cell(rec),
            _models_cell(rec),
            _files_cell(rec),
            _verify_cell(rec),
            commit_cell,
            str(len(devs)),
        ])
    return "\n".join([status, *_layout(rows, right=(6, 9))])


def _display_harness_cell(h: Any) -> str:
    """`Claude Code 2.1.334`: the harness's display name and version, or `unknown`."""
    if not isinstance(h, Mapping):
        return "unknown"
    name = str(h.get("name") or "").strip()
    ver = str(h.get("version") or "").strip()
    label = display_name(name) if name else ""
    if label and ver.lower().startswith(label.lower()):
        return ver
    return f"{label} {ver}".strip() or "unknown"


def _model_names(rec: Mapping[str, Any]) -> list[str]:
    names: list[str] = []
    for item in rec.get("models") or []:
        if isinstance(item, Mapping):
            model = str(item.get("model") or "").strip()
            if model and model not in names:
                names.append(model)
    return names


def _md_cell(value: str) -> str:
    """Text safe for one Markdown table cell: no line breaks, pipes escaped."""
    return " ".join(value.split()).replace("|", "\\|")


def format_entry_table(record: Mapping[str, Any], chain: Mapping[str, Any]) -> str:
    """One ledger record as a two-column Markdown table, as `intheloop archive` ends by printing."""
    app = record.get("approved") if isinstance(record.get("approved"), Mapping) else {}
    v = record.get("verify") if isinstance(record.get("verify"), Mapping) else {}
    g = record.get("git") if isinstance(record.get("git"), Mapping) else {}

    if app.get("verified"):
        verified = "yes"
    else:
        reason = str(app.get("reason") or "").strip()
        verified = f"no ({reason})" if reason else "no"

    status, covered, total = _verify_counts(v)
    tests = status
    if total is not None:
        tests = (
            f"{status}, {covered}/{total} scenarios "
            f"({int(v.get('automated') or 0)} automated, {int(v.get('manual') or 0)} manual)"
        )

    if g.get("commit"):
        commit = str(g["commit"])[:7] + (" (dirty)" if g.get("dirty") else "")
    elif g.get("reason"):
        commit = f"none ({g['reason']})"
    else:
        commit = "none"

    devs = record.get("deviations") if isinstance(record.get("deviations"), list) else []
    rows = [
        ("Change", str(record.get("change") or "-")),
        ("Approved by", approver_label(app)),
        ("Approved at", _minute(app.get("time"))),
        ("Verified approval", verified),
        ("Harness", _display_harness_cell(record.get("harness"))),
        ("Model", ", ".join(_model_names(record)) or "unknown"),
        ("Tests", tests),
        ("Files", _files_cell(record)),
        ("Commit", commit),
        ("Deviations", str(len(devs))),
        ("Ledger", chain_status(chain["ok"], chain["broken_line"])),
    ]
    return "\n".join(
        ["| Field | Value |", "|---|---|", *(f"| {field} | {_md_cell(value)} |" for field, value in rows)]
    )
