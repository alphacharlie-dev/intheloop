"""Claude Code adapter: skill/hook setup, previous-name cleanup, and JSONL transcript reader."""
from __future__ import annotations

import datetime as dt
import difflib
import json
import os
import pathlib
import re
import shutil
import subprocess
from collections.abc import Mapping
from typing import Any

from .. import UsageError
from ..ledger import extract_host
from ..project import legacy_home, move_home
from . import confirm, copy_skill, expand_home, remove_path, skill_status

HEADER = "Approve plan"
APPROVE = "Approve"
DISPLAY_NAME = "Claude Code"
HOOK_MATCHER = "Write|Edit|MultiEdit|NotebookEdit|Bash"
HOOK_COMMAND = "intheloop gate --harness claude"
V1_OLD_SKILL = "apprentice-teacher"
LEGACY_SKILL = "apprentice"
LEGACY_HOOK_COMMAND = "apprentice gate --harness claude"
SLUG_MAX = 200


def config_dir(project: pathlib.Path | None = None, env: Mapping[str, str] | None = None) -> pathlib.Path:
    if project is not None:
        return project.resolve() / ".claude"
    source = os.environ if env is None else env
    custom = source.get("CLAUDE_CONFIG_DIR")
    if custom and os.path.isabs(custom):
        return pathlib.Path(custom)
    return expand_home("~/.claude", source)


def settings_file(project: pathlib.Path | None = None, env: Mapping[str, str] | None = None) -> pathlib.Path:
    return config_dir(project, env) / "settings.json"


def skill_dir(project: pathlib.Path | None = None, env: Mapping[str, str] | None = None) -> pathlib.Path:
    return config_dir(project, env) / "skills" / "intheloop"


def _hook_entry() -> dict[str, Any]:
    return {
        "matcher": HOOK_MATCHER,
        "hooks": [
            {
                "type": "command",
                "command": HOOK_COMMAND,
                "timeout": 15,
            }
        ],
    }


def _is_our_handler(handler: Any) -> bool:
    return isinstance(handler, dict) and handler.get("command") == HOOK_COMMAND


def _is_legacy_handler(handler: Any) -> bool:
    """A hook entry installed under the previous name (`apprentice gate ...`)."""
    return isinstance(handler, dict) and handler.get("command") == LEGACY_HOOK_COMMAND


def _has_our_hook(doc: Mapping[str, Any]) -> bool:
    hooks = doc.get("hooks")
    if not isinstance(hooks, dict):
        return False
    pre = hooks.get("PreToolUse")
    if not isinstance(pre, list):
        return False
    for group in pre:
        if not isinstance(group, dict):
            continue
        if group.get("matcher") == HOOK_MATCHER and any(_is_our_handler(h) for h in (group.get("hooks") or [])):
            return True
    return False


def _any_our_hook(doc: Mapping[str, Any]) -> bool:
    hooks = doc.get("hooks")
    if not isinstance(hooks, dict):
        return False
    pre = hooks.get("PreToolUse")
    if not isinstance(pre, list):
        return False
    return any(
        isinstance(g, dict) and any(_is_our_handler(h) for h in (g.get("hooks") or []))
        for g in pre
    )


def _strip_matching_hooks(doc: dict[str, Any], handler_match) -> bool:
    hooks = doc.get("hooks")
    if not isinstance(hooks, dict):
        return False
    pre = hooks.get("PreToolUse")
    if not isinstance(pre, list):
        return False
    changed = False
    new_pre: list[Any] = []
    for group in pre:
        if not isinstance(group, dict) or not isinstance(group.get("hooks"), list):
            new_pre.append(group)
            continue
        kept = [h for h in group["hooks"] if not handler_match(h)]
        if len(kept) != len(group["hooks"]):
            changed = True
            if kept:
                new_group = dict(group)
                new_group["hooks"] = kept
                new_pre.append(new_group)
        else:
            new_pre.append(group)
    if not changed:
        return False
    if new_pre:
        hooks["PreToolUse"] = new_pre
    else:
        hooks.pop("PreToolUse", None)
        if not hooks:
            doc.pop("hooks", None)
    return True


def _strip_our_hooks(doc: dict[str, Any]) -> bool:
    return _strip_matching_hooks(doc, _is_our_handler)


def _strip_legacy_hooks(doc: dict[str, Any]) -> bool:
    return _strip_matching_hooks(doc, _is_legacy_handler)


def _has_legacy_hook(doc: Mapping[str, Any]) -> bool:
    hooks = doc.get("hooks")
    if not isinstance(hooks, dict):
        return False
    pre = hooks.get("PreToolUse")
    if not isinstance(pre, list):
        return False
    return any(
        isinstance(g, dict) and any(_is_legacy_handler(h) for h in (g.get("hooks") or []))
        for g in pre
    )


def _gate_status(path: pathlib.Path) -> str:
    if not path.is_file():
        return "missing"
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "stale"
    if not isinstance(doc, dict):
        return "stale"
    if _has_our_hook(doc):
        return "current"
    if _any_our_hook(doc):
        return "stale"
    return "missing"


def check_installed(project: pathlib.Path | None = None, env: Mapping[str, str] | None = None) -> dict[str, str]:
    s_user = skill_status(skill_dir(None, env))
    g_user = _gate_status(settings_file(None, env))
    if project is not None:
        s_proj = skill_status(skill_dir(project, env))
        g_proj = _gate_status(settings_file(project, env))
        skill_st = "current" if "current" in (s_user, s_proj) else (s_proj if s_proj != "missing" else s_user)
        gate_st = "current" if "current" in (g_user, g_proj) else (g_proj if g_proj != "missing" else g_user)
        return {"skill": skill_st, "gate": gate_st}
    return {"skill": s_user, "gate": g_user}


def setup(
    *,
    project: pathlib.Path | None = None,
    remove: bool = False,
    yes: bool = False,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    s_target = skill_dir(project, env)
    cfg_path = settings_file(project, env)
    old_skill = config_dir(project, env) / "skills" / V1_OLD_SKILL
    legacy_skill = config_dir(project, env) / "skills" / LEGACY_SKILL

    original = ""
    doc: dict[str, Any] = {}
    if cfg_path.is_file():
        original = cfg_path.read_text(encoding="utf-8")
        try:
            parsed = json.loads(original) if original.strip() else {}
        except ValueError:
            raise UsageError(f"{cfg_path} is not valid JSON: fix it first") from None
        if not isinstance(parsed, dict):
            raise UsageError(f"{cfg_path} must hold a JSON object")
        doc = parsed

    actions: list[str] = []
    updated_text: str | None = None

    if remove:
        if os.path.lexists(s_target):
            actions.append(f"remove skill: {s_target}")
        updated_doc = json.loads(json.dumps(doc))
        if _strip_our_hooks(updated_doc):
            updated_text = json.dumps(updated_doc, indent=2) + "\n"
            actions.append(f"remove PreToolUse gate hook from {cfg_path}")
        if not actions:
            print("already up to date (nothing installed to remove)")
            return {"changed": False, "actions": []}
        print("Planned changes for Claude Code (--remove):")
        for line in actions:
            print(f"  - {line}")
        if updated_text is not None:
            print("\n".join(difflib.unified_diff(
                original.splitlines(), updated_text.splitlines(),
                fromfile=f"{cfg_path} (before)", tofile=f"{cfg_path} (after)", lineterm="",
            )))
        if not confirm("Apply these changes?", yes):
            print("cancelled; nothing was changed")
            return {"changed": False, "actions": actions}
        remove_path(s_target)
        if updated_text is not None:
            tmp = cfg_path.with_suffix(".tmp")
            tmp.write_text(updated_text, encoding="utf-8")
            os.replace(tmp, cfg_path)
        print("removed intheloop skill and gate for Claude Code")
        return {"changed": True, "actions": actions}

    need_skill = skill_status(s_target) != "current"
    need_hook = not _has_our_hook(doc)
    legacy_hook = _has_legacy_hook(doc)
    if need_skill:
        verb = "install" if not os.path.lexists(s_target) else "update"
        actions.append(f"{verb} skill: {s_target}")
    if os.path.lexists(old_skill):
        actions.append(f"remove v1 skill: {old_skill}")
    if os.path.lexists(legacy_skill):
        actions.append(f"remove skill installed as 'apprentice': {legacy_skill}")
    home_move = legacy_home(env)
    if home_move is not None:
        actions.append(f"move home folder: {home_move} -> {home_move.parent / '.intheloop'}")
    if legacy_hook:
        actions.append(f"remove previous 'apprentice gate' hook from {cfg_path}")
    if need_hook or legacy_hook:
        updated_doc = json.loads(json.dumps(doc))
        _strip_our_hooks(updated_doc)
        _strip_legacy_hooks(updated_doc)
        if need_hook:
            hooks = updated_doc.setdefault("hooks", {})
            if not isinstance(hooks, dict):
                raise UsageError(f"{cfg_path}: 'hooks' must be a JSON object")
            pre = hooks.setdefault("PreToolUse", [])
            if not isinstance(pre, list):
                raise UsageError(f"{cfg_path}: 'hooks.PreToolUse' must be a JSON list")
            pre.append(_hook_entry())
            actions.append(f"install PreToolUse gate hook in {cfg_path}")
        updated_text = json.dumps(updated_doc, indent=2) + "\n"

    if not actions:
        print("already up to date")
        return {"changed": False, "actions": []}

    print("Planned changes for Claude Code:")
    for line in actions:
        print(f"  - {line}")
    if updated_text is not None:
        print("\n".join(difflib.unified_diff(
            original.splitlines(), updated_text.splitlines(),
            fromfile=f"{cfg_path} (before)", tofile=f"{cfg_path} (after)", lineterm="",
        )))

    if not confirm("Apply these changes?", yes):
        print("cancelled; nothing was changed")
        return {"changed": False, "actions": actions}

    if need_skill:
        copy_skill(s_target)
    if os.path.lexists(old_skill):
        remove_path(old_skill)
    if os.path.lexists(legacy_skill):
        remove_path(legacy_skill)
    if home_move is not None:
        note = move_home(home_move)
        if note:
            print(f"note: {note}")
    if updated_text is not None:
        cfg_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = cfg_path.with_suffix(".tmp")
        tmp.write_text(updated_text, encoding="utf-8")
        os.replace(tmp, cfg_path)

    print("setup complete for Claude Code")
    return {"changed": True, "actions": actions}


def harness_version(env: Mapping[str, str] | None = None) -> str | None:
    path = env.get("PATH") if env is not None else None
    prog = shutil.which("claude", path=path)
    if not prog:
        return None
    try:
        proc = subprocess.run([prog, "--version"], capture_output=True, text=True, timeout=5)
        m = re.search(r"\d+(?:\.\d+)+", proc.stdout or proc.stderr or "")
        return m.group(0) if m else None
    except (OSError, subprocess.SubprocessError):
        return None


def check_harness(env: Mapping[str, str] | None = None) -> tuple[bool, str, str | None]:
    """Report Claude Code as found when the `claude` command is on PATH."""
    path = env.get("PATH") if env is not None else None
    cli = shutil.which("claude", path=path)
    if cli:
        ver = harness_version(env)
        return True, f"claude ({ver})" if ver else "claude", None
    return False, "claude not found", "install Claude Code"


# --------------------------------------------------------------------------- transcript reading

def _string_hash(value: str) -> int:
    """Claude Code's 32-bit string hash over UTF-16 code units."""
    data = value.encode("utf-16-le")
    total = 0
    for i in range(0, len(data), 2):
        unit = data[i] | (data[i + 1] << 8)
        total = ((total << 5) - total + unit) & 0xFFFFFFFF
    return total - 0x100000000 if total >= 0x80000000 else total


def _base36(value: int) -> str:
    digits = "0123456789abcdefghijklmnopqrstuvwxyz"
    if value == 0:
        return "0"
    out: list[str] = []
    while value:
        value, rem = divmod(value, 36)
        out.append(digits[rem])
    return "".join(reversed(out))


def _project_slug(path: pathlib.Path) -> str:
    """The folder name Claude Code gives a project under ~/.claude/projects/.

    Every character that isn't a letter or a digit becomes ``-``. A name longer
    than 200 characters is cut to 200 and gets ``-<hash of the path>`` appended.
    """
    raw = os.path.realpath(path)
    slug = re.sub(r"[^a-zA-Z0-9]", "-", raw)
    if len(slug) <= SLUG_MAX:
        return slug
    return f"{slug[:SLUG_MAX]}-{_base36(abs(_string_hash(raw)))}"


def _transcript_files(root: pathlib.Path, env: Mapping[str, str] | None = None) -> list[pathlib.Path]:
    base = config_dir(None, env) / "projects"
    if not base.is_dir():
        return []
    here = pathlib.Path(os.path.realpath(root))
    dirs = [here, *here.parents]
    files: list[pathlib.Path] = []
    seen: set[pathlib.Path] = set()
    for d in dirs:
        folder = base / _project_slug(d)
        if not folder.is_dir():
            continue
        for f in folder.glob("*.jsonl"):
            if f.is_file() and f not in seen:
                seen.add(f)
                files.append(f)
    files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return files


def _parse_ts_ms(value: Any, fallback_ms: int) -> int:
    if isinstance(value, (int, float)):
        return int(value) if value > 1e12 else int(value * 1000)
    if isinstance(value, str) and value.strip():
        try:
            parsed = dt.datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
            return int(parsed.timestamp() * 1000)
        except ValueError:
            pass
    return fallback_ms


def _extract_answer_from_text(text: str, question_text: str) -> str | None:
    escaped = re.escape(question_text)
    m = re.search(rf'"{escaped}"\s*=\s*"([^"]+)"', text)
    if m:
        return m.group(1)
    if APPROVE in text:
        return APPROVE
    return None


def _scan_transcript_questions(path: pathlib.Path, change: str) -> list[dict[str, Any]]:
    """Read only AskUserQuestion entries line by line from a Claude Code JSONL transcript."""
    found: list[dict[str, Any]] = []
    pending: dict[str, dict[str, str]] = {}
    file_mtime_ms = int(path.stat().st_mtime * 1000)
    session_id = path.stem

    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            for line in handle:
                if "AskUserQuestion" not in line and "toolUseResult" not in line and not pending:
                    continue
                try:
                    obj = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(obj, dict):
                    continue
                if isinstance(obj.get("sessionId"), str):
                    session_id = obj["sessionId"]

                # 1. Native Claude Code toolUseResult dict: {questions: [...], answers: {q: a}}
                tur = obj.get("toolUseResult")
                if isinstance(tur, dict) and isinstance(tur.get("questions"), list):
                    answers = tur.get("answers")
                    for q in tur["questions"]:
                        if (
                            isinstance(q, dict)
                            and q.get("header") == HEADER
                            and change in str(q.get("question") or "")
                        ):
                            q_text = str(q.get("question") or "")
                            ans = answers.get(q_text) if isinstance(answers, dict) else None
                            ts_ms = _parse_ts_ms(obj.get("timestamp"), file_mtime_ms)
                            found.append({"session": session_id, "answer": ans, "end": ts_ms})
                    continue

                # 2. Fallback: pair assistant tool_use with user tool_result
                msg = obj.get("message") if isinstance(obj.get("message"), dict) else {}
                content = msg.get("content")
                if not isinstance(content, list):
                    continue
                for blk in content:
                    if not isinstance(blk, dict):
                        continue
                    btype = blk.get("type")
                    if btype == "tool_use" and blk.get("name") == "AskUserQuestion":
                        inp = blk.get("input") if isinstance(blk.get("input"), dict) else {}
                        qs = inp.get("questions") if isinstance(inp.get("questions"), list) else []
                        for q in qs:
                            if (
                                isinstance(q, dict)
                                and q.get("header") == HEADER
                                and change in str(q.get("question") or "")
                            ):
                                tid = str(blk.get("id") or "")
                                if tid:
                                    pending[tid] = {"question": str(q.get("question") or "")}
                    elif btype == "tool_result":
                        tid = str(blk.get("tool_use_id") or "")
                        if tid in pending:
                            info = pending.pop(tid)
                            raw_c = blk.get("content")
                            text = raw_c if isinstance(raw_c, str) else json.dumps(raw_c)
                            ans = _extract_answer_from_text(text, info["question"])
                            ts_ms = _parse_ts_ms(obj.get("timestamp"), file_mtime_ms)
                            found.append({"session": session_id, "answer": ans, "end": ts_ms})
    except OSError:
        return []
    return found


def verify_approval(
    root: pathlib.Path,
    change: str,
    edited_ms: int,
    *,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    files = _transcript_files(root, env)
    if not files:
        return {"verified": False, "reason": "no session record to read", "session": None, "answer_time": None}

    calls: list[dict[str, Any]] = []
    for f in files:
        calls.extend(_scan_transcript_questions(f, change))

    if not calls:
        return {"verified": False, "reason": "no approval question", "session": None, "answer_time": None}

    last_reason = "an answer other than Approve"
    for call in sorted(calls, key=lambda c: c["end"], reverse=True):
        ans = call.get("answer")
        if not isinstance(ans, str) or not ans.strip().startswith(APPROVE):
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


def _anthropic_host(env: Mapping[str, str] | None = None) -> str:
    source = os.environ if env is None else env
    cfg = settings_file(None, source)
    if cfg.is_file():
        try:
            doc = json.loads(cfg.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            doc = {}
        cfg_env = doc.get("env") if isinstance(doc, dict) else None
        if isinstance(cfg_env, dict):
            url = cfg_env.get("ANTHROPIC_BASE_URL")
            if isinstance(url, str) and url.strip():
                return extract_host(url)
    env_url = source.get("ANTHROPIC_BASE_URL")
    if env_url and env_url.strip():
        return extract_host(env_url)
    return "api.anthropic.com"


def session_version(
    root: pathlib.Path,
    session_id: str | None = None,
    *,
    env: Mapping[str, str] | None = None,
) -> str | None:
    """Harness version recorded in the approval's Claude Code JSONL transcript, or None."""
    if not session_id:
        return None
    files = _transcript_files(root, env)
    if not files:
        return None
    targets = [f for f in files if f.stem == session_id] or files
    found: str | None = None
    for f in targets:
        try:
            with open(f, encoding="utf-8", errors="replace") as handle:
                for line in handle:
                    if '"version"' not in line:
                        continue
                    try:
                        obj = json.loads(line)
                    except ValueError:
                        continue
                    if not isinstance(obj, dict):
                        continue
                    if f.stem != session_id and obj.get("sessionId") != session_id:
                        continue
                    ver = obj.get("version")
                    if isinstance(ver, str) and ver.strip():
                        found = ver.strip()
        except OSError:
            continue
        if found is not None:
            return found
    return None


def session_models(
    root: pathlib.Path,
    session_id: str | None = None,
    *,
    env: Mapping[str, str] | None = None,
) -> list[dict[str, str]]:
    files = _transcript_files(root, env)
    if not files:
        return []
    targets = [f for f in files if session_id and f.stem == session_id] or files[:1]
    host = _anthropic_host(env)
    seen: set[str] = set()
    out: list[dict[str, str]] = []
    for f in targets:
        try:
            with open(f, encoding="utf-8", errors="replace") as handle:
                for line in handle:
                    if '"assistant"' not in line or '"model"' not in line:
                        continue
                    try:
                        obj = json.loads(line)
                    except ValueError:
                        continue
                    if not isinstance(obj, dict) or obj.get("type") != "assistant":
                        continue
                    msg = obj.get("message")
                    model = msg.get("model") if isinstance(msg, dict) else None
                    if isinstance(model, str) and model and not model.startswith("<") and model not in seen:
                        seen.add(model)
                        out.append({"model": model, "host": host})
        except OSError:
            continue
    return out
