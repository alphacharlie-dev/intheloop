"""OpenCode adapter: skill/plugin setup, v1 and previous-name cleanup, and session store reader."""
from __future__ import annotations

import datetime as dt
import difflib
import json
import os
import pathlib
import re
import shutil
import sqlite3
import subprocess
from collections.abc import Mapping, Sequence
from typing import Any

from .. import UsageError
from ..ledger import extract_host
from ..project import legacy_home, move_home
from . import (
    KNOWN_PROVIDER_HOSTS,
    adapter_file,
    confirm,
    copy_skill,
    expand_home,
    remove_path,
    skill_status,
)

HEADER = "Approve plan"
APPROVE = "Approve"
DISPLAY_NAME = "OpenCode"
PLUGIN_SRC = "opencode-plugin.js"
PLUGIN_NAME = "intheloop-gate.js"
V1_AGENTS = ("lead-plan", "lead-build")
V1_OLD_SKILL = "apprentice-teacher"
LEGACY_SKILL = "apprentice"
LEGACY_PLUGIN = "apprentice-gate.js"


def config_dir(project: pathlib.Path | None = None, env: Mapping[str, str] | None = None) -> pathlib.Path:
    if project is not None:
        return project.resolve() / ".opencode"
    source = os.environ if env is None else env
    xdg = source.get("XDG_CONFIG_HOME")
    if xdg and os.path.isabs(xdg):
        return pathlib.Path(xdg) / "opencode"
    return expand_home("~/.config", source) / "opencode"


def config_file(project: pathlib.Path | None = None, env: Mapping[str, str] | None = None) -> pathlib.Path:
    if project is not None:
        return project.resolve() / "opencode.json"
    return config_dir(None, env) / "opencode.json"


def skill_dir(project: pathlib.Path | None = None, env: Mapping[str, str] | None = None) -> pathlib.Path:
    return config_dir(project, env) / "skills" / "intheloop"


def plugin_path(project: pathlib.Path | None = None, env: Mapping[str, str] | None = None) -> pathlib.Path:
    return config_dir(project, env) / "plugins" / PLUGIN_NAME


def _plugin_status(target: pathlib.Path) -> str:
    src = adapter_file(PLUGIN_SRC)
    if not target.is_file():
        return "missing"
    try:
        return "current" if target.read_bytes() == src.read_bytes() else "stale"
    except OSError:
        return "stale"


def check_installed(project: pathlib.Path | None = None, env: Mapping[str, str] | None = None) -> dict[str, str]:
    s_user = skill_status(skill_dir(None, env))
    p_user = _plugin_status(plugin_path(None, env))
    if project is not None:
        s_proj = skill_status(skill_dir(project, env))
        p_proj = _plugin_status(plugin_path(project, env))
        skill_st = "current" if "current" in (s_user, s_proj) else (s_proj if s_proj != "missing" else s_user)
        plug_st = "current" if "current" in (p_user, p_proj) else (p_proj if p_proj != "missing" else p_user)
        return {"skill": skill_st, "gate": plug_st}
    return {"skill": s_user, "gate": p_user}


def setup(
    *,
    project: pathlib.Path | None = None,
    remove: bool = False,
    yes: bool = False,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    s_target = skill_dir(project, env)
    p_target = plugin_path(project, env)
    cfg_path = config_file(project, env)
    old_skill = config_dir(project, env) / "skills" / V1_OLD_SKILL
    legacy_skill = config_dir(project, env) / "skills" / LEGACY_SKILL
    legacy_plugin = config_dir(project, env) / "plugins" / LEGACY_PLUGIN

    actions: list[str] = []
    config_before = ""
    config_after: str | None = None
    removed_agents: list[str] = []

    if remove:
        if os.path.lexists(s_target):
            actions.append(f"remove skill: {s_target}")
        if os.path.lexists(p_target):
            actions.append(f"remove gate plugin: {p_target}")
        if not actions:
            print("already up to date (nothing installed to remove)")
            return {"changed": False, "actions": []}
        print("Planned changes for OpenCode (--remove):")
        for line in actions:
            print(f"  - {line}")
        if not confirm("Apply these changes?", yes):
            print("cancelled; nothing was changed")
            return {"changed": False, "actions": actions}
        remove_path(s_target)
        remove_path(p_target)
        print("removed intheloop skill and gate for OpenCode")
        return {"changed": True, "actions": actions}

    need_skill = skill_status(s_target) != "current"
    need_plugin = _plugin_status(p_target) != "current"
    if need_skill:
        verb = "install" if not os.path.lexists(s_target) else "update"
        actions.append(f"{verb} skill: {s_target}")
    if need_plugin:
        verb = "install" if not os.path.lexists(p_target) else "update"
        actions.append(f"{verb} gate plugin: {p_target}")
    if os.path.lexists(old_skill):
        actions.append(f"remove v1 skill: {old_skill}")
    if os.path.lexists(legacy_skill):
        actions.append(f"remove skill installed as 'apprentice': {legacy_skill}")
    if os.path.lexists(legacy_plugin):
        actions.append(f"remove gate plugin installed as 'apprentice-gate.js': {legacy_plugin}")
    home_move = legacy_home(env)
    if home_move is not None:
        actions.append(f"move home folder: {home_move} -> {home_move.parent / '.intheloop'}")

    # Check opencode.json for v1 agents (lead-plan, lead-build) and their permission rules
    if cfg_path.is_file():
        config_before = cfg_path.read_text(encoding="utf-8")
        try:
            doc = json.loads(config_before) if config_before.strip() else {}
        except ValueError:
            raise UsageError(f"{cfg_path} is not valid JSON: fix it first") from None
        if isinstance(doc, dict) and isinstance(doc.get("agent"), dict):
            agents = doc["agent"]
            for name in V1_AGENTS:
                if name in agents:
                    removed_agents.append(name)
            if removed_agents:
                updated_doc = json.loads(config_before)
                for name in removed_agents:
                    updated_doc["agent"].pop(name, None)
                config_after = json.dumps(updated_doc, indent=2) + "\n"
                actions.append(f"remove v1 agents from {cfg_path}: {', '.join(removed_agents)}")

    if not actions:
        print("already up to date")
        return {"changed": False, "actions": []}

    print("Planned changes for OpenCode:")
    for line in actions:
        print(f"  - {line}")
    if config_after is not None:
        diff = "\n".join(difflib.unified_diff(
            config_before.splitlines(), config_after.splitlines(),
            fromfile=f"{cfg_path} (before)", tofile=f"{cfg_path} (after)", lineterm="",
        ))
        if diff:
            print(diff)

    if not confirm("Apply these changes?", yes):
        print("cancelled; nothing was changed")
        return {"changed": False, "actions": actions}

    if need_skill:
        copy_skill(s_target)
    if need_plugin:
        p_target.parent.mkdir(parents=True, exist_ok=True)
        p_target.write_bytes(adapter_file(PLUGIN_SRC).read_bytes())
    if os.path.lexists(old_skill):
        remove_path(old_skill)
    if os.path.lexists(legacy_skill):
        remove_path(legacy_skill)
    if os.path.lexists(legacy_plugin):
        remove_path(legacy_plugin)
    if home_move is not None:
        note = move_home(home_move)
        if note:
            print(f"note: {note}")
    if config_after is not None:
        tmp = cfg_path.with_suffix(".tmp")
        tmp.write_text(config_after, encoding="utf-8")
        os.replace(tmp, cfg_path)

    print("setup complete for OpenCode")
    return {"changed": True, "actions": actions}


def harness_version(env: Mapping[str, str] | None = None) -> str | None:
    path = env.get("PATH") if env is not None else None
    prog = shutil.which("opencode", path=path)
    if not prog:
        return None
    try:
        proc = subprocess.run([prog, "--version"], capture_output=True, text=True, timeout=5)
        m = re.search(r"\d+(?:\.\d+)+", proc.stdout or proc.stderr or "")
        return m.group(0) if m else None
    except (OSError, subprocess.SubprocessError):
        return None


def check_harness(env: Mapping[str, str] | None = None) -> tuple[bool, str, str | None]:
    """Report OpenCode as found when either the CLI or the session store exists."""
    path = env.get("PATH") if env is not None else None
    cli = shutil.which("opencode", path=path)
    if cli:
        ver = harness_version(env)
        return True, f"opencode ({ver})" if ver else "opencode", None
    if store_path(env) is not None:
        return True, "opencode", None
    return False, "opencode not found", "install OpenCode, or open OpenCode Desktop once"


# --------------------------------------------------------------------------- session store reading

def store_path(env: Mapping[str, str] | None = None) -> pathlib.Path | None:
    source = os.environ if env is None else env
    xdg = source.get("XDG_DATA_HOME")
    base = pathlib.Path(xdg) if xdg else expand_home("~/.local/share", source)
    path = base / "opencode" / "opencode.db"
    return path if path.is_file() else None


def _session_directories(root: pathlib.Path) -> list[str]:
    here = pathlib.Path(os.path.realpath(root))
    return [str(here), *(str(parent) for parent in here.parents)]


def _tables(db: sqlite3.Connection) -> set[str]:
    return {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def _find_sessions(db: sqlite3.Connection, tables: set[str], directories: Sequence[str]) -> list[str]:
    placeholders = ",".join("?" for _ in directories)
    sessions: list[str] = []
    for table in ("session_v2", "session"):
        if table not in tables:
            continue
        cols = {row[1] for row in db.execute(f"PRAGMA table_info({table})")}
        if not {"id", "directory"} <= cols:
            continue
        order = "ORDER BY time_updated DESC" if "time_updated" in cols else ""
        for (sid,) in db.execute(
            f"SELECT id FROM {table} WHERE directory IN ({placeholders}) {order}", directories
        ):
            if sid not in sessions:
                sessions.append(sid)
    return sessions


def _question_calls(db: sqlite3.Connection, tables: set[str], sessions: Sequence[str]) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    for sid in sessions:
        for part_table, key in (("session_part", "$.name"), ("part", "$.tool")):
            if part_table not in tables:
                continue
            cols = {row[1] for row in db.execute(f"PRAGMA table_info({part_table})")}
            if not {"session_id", "data", "time_updated"} <= cols:
                continue
            rows = db.execute(
                f"SELECT data, time_updated FROM {part_table} WHERE session_id=? "
                f"AND json_valid(data) AND json_extract(data, '{key}') = 'question'",
                (sid,),
            )
            for blob, updated in rows:
                try:
                    parsed = json.loads(blob)
                except ValueError:
                    continue
                if not isinstance(parsed, dict):
                    continue
                state = parsed.get("state") if isinstance(parsed.get("state"), dict) else {}
                inp = state.get("input") if isinstance(state.get("input"), dict) else {}
                questions = inp.get("questions")
                if not isinstance(questions, list):
                    continue
                if not any(isinstance(q, dict) and q.get("header") == HEADER for q in questions):
                    continue
                meta = state.get("metadata") if isinstance(state.get("metadata"), dict) else {}
                answers = meta.get("answers")
                top_time = parsed.get("time") if isinstance(parsed.get("time"), dict) else {}
                st_time = state.get("time") if isinstance(state.get("time"), dict) else {}
                end = (
                    top_time.get("completed")
                    or st_time.get("end")
                    or st_time.get("completed")
                    or updated
                )
                found.append({
                    "session": sid,
                    "questions": questions,
                    "answers": answers if isinstance(answers, list) else [],
                    "end": int(end) if isinstance(end, (int, float)) else 0,
                })
    return found


def verify_approval(
    root: pathlib.Path,
    change: str,
    edited_ms: int,
    *,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    store = store_path(env)
    if store is None:
        return {"verified": False, "reason": "no session record to read", "session": None, "answer_time": None}
    try:
        db = sqlite3.connect(f"file:{store}?mode=ro", uri=True)
    except sqlite3.Error:
        return {"verified": False, "reason": "no session record to read", "session": None, "answer_time": None}
    try:
        tables = _tables(db)
        if not ({"session_v2", "session_part"} <= tables or {"session", "part"} <= tables):
            return {"verified": False, "reason": "no session record to read", "session": None, "answer_time": None}
        sessions = _find_sessions(db, tables, _session_directories(root))
        if not sessions:
            return {"verified": False, "reason": "no session record to read", "session": None, "answer_time": None}
        calls = _question_calls(db, tables, sessions)
    except sqlite3.Error:
        return {"verified": False, "reason": "no session record to read", "session": None, "answer_time": None}
    finally:
        db.close()

    matching = [
        call for call in calls
        if any(
            isinstance(q, dict) and q.get("header") == HEADER and change in str(q.get("question") or "")
            for q in call["questions"]
        )
    ]
    if not matching:
        return {"verified": False, "reason": "no approval question", "session": None, "answer_time": None}

    last_reason = "an answer other than Approve"
    for call in sorted(matching, key=lambda c: c["end"], reverse=True):
        questions, answers = call["questions"], call["answers"]
        if len(answers) != len(questions):
            last_reason = "an answer other than Approve"
            continue
        chosen = None
        for q, ans in zip(questions, answers):
            if isinstance(q, dict) and q.get("header") == HEADER and change in str(q.get("question") or ""):
                chosen = ans if isinstance(ans, list) else [ans]
                break
        if not chosen or not str(chosen[0]).strip().startswith(APPROVE):
            last_reason = "an answer other than Approve"
            continue
        if call["end"] <= edited_ms:
            last_reason = "the change was edited after the answer"
            continue
        ans_iso = dt.datetime.fromtimestamp(call["end"] / 1000).isoformat(timespec="seconds")
        return {
            "verified": True,
            "reason": None,
            "session": call["session"],
            "answer_time": ans_iso,
        }

    return {"verified": False, "reason": last_reason, "session": None, "answer_time": None}


def _provider_hosts(env: Mapping[str, str] | None = None) -> dict[str, str]:
    hosts = dict(KNOWN_PROVIDER_HOSTS)
    cfg = config_file(None, env)
    if cfg.is_file():
        try:
            doc = json.loads(cfg.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            doc = {}
        providers = doc.get("provider") if isinstance(doc, dict) else None
        if isinstance(providers, dict):
            for pid, pdata in providers.items():
                if not isinstance(pdata, dict):
                    continue
                opts = pdata.get("options") if isinstance(pdata.get("options"), dict) else {}
                base_url = opts.get("baseURL")
                if isinstance(base_url, str) and base_url.strip():
                    hosts[pid] = extract_host(base_url)
    return hosts


def session_version(
    root: pathlib.Path,
    session_id: str | None = None,
    *,
    env: Mapping[str, str] | None = None,
) -> str | None:
    """Harness version recorded on the approval's session row in opencode.db, or None."""
    if not session_id:
        return None
    store = store_path(env)
    if store is None:
        return None
    try:
        db = sqlite3.connect(f"file:{store}?mode=ro", uri=True)
    except sqlite3.Error:
        return None
    try:
        tables = _tables(db)
        for table in ("session_v2", "session"):
            if table not in tables:
                continue
            cols = {row[1] for row in db.execute(f"PRAGMA table_info({table})")}
            if not {"id", "version"} <= cols:
                continue
            row = db.execute(f"SELECT version FROM {table} WHERE id=?", (session_id,)).fetchone()
            if row and isinstance(row[0], str) and row[0].strip():
                return row[0].strip()
        return None
    except sqlite3.Error:
        return None
    finally:
        db.close()


def session_models(
    root: pathlib.Path,
    session_id: str | None = None,
    *,
    env: Mapping[str, str] | None = None,
) -> list[dict[str, str]]:
    """Models used in the session (or the latest session for root), with provider host only."""
    store = store_path(env)
    if store is None:
        return []
    try:
        db = sqlite3.connect(f"file:{store}?mode=ro", uri=True)
    except sqlite3.Error:
        return []
    try:
        tables = _tables(db)
        target_sessions = [session_id] if session_id else _find_sessions(db, tables, _session_directories(root))[:1]
        if not target_sessions:
            return []
        hosts = _provider_hosts(env)
        seen: set[tuple[str, str]] = set()
        out: list[dict[str, str]] = []
        for sid in target_sessions:
            if "session_message" in tables:
                rows = db.execute(
                    "SELECT json_extract(data, '$.model.id'), json_extract(data, '$.model.providerID') "
                    "FROM session_message WHERE session_id=? AND json_valid(data) "
                    "AND json_extract(data, '$.model.id') IS NOT NULL",
                    (sid,),
                )
                for mid, pid in rows:
                    if not isinstance(mid, str) or not mid:
                        continue
                    host = hosts.get(str(pid or ""), "unknown")
                    key = (mid, host)
                    if key not in seen:
                        seen.add(key)
                        out.append({"model": mid, "host": host})
            if "message" in tables:
                rows = db.execute(
                    "SELECT json_extract(data, '$.modelID'), json_extract(data, '$.providerID') "
                    "FROM message WHERE session_id=? AND json_valid(data) "
                    "AND json_extract(data, '$.modelID') IS NOT NULL",
                    (sid,),
                )
                for mid, pid in rows:
                    if not isinstance(mid, str) or not mid:
                        continue
                    host = hosts.get(str(pid or ""), "unknown")
                    key = (mid, host)
                    if key not in seen:
                        seen.add(key)
                        out.append({"model": mid, "host": host})
        return out
    except sqlite3.Error:
        return []
    finally:
        db.close()
