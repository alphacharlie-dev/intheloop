"""Delta spec scenario extraction, test markers, manual checklist, and verify."""
from __future__ import annotations

import json
import os
import pathlib
import re
import shutil
import subprocess
from typing import Any

from . import UsageError
from . import approval as approval_mod
from . import project as project_mod

TIMEOUT_S = 30
TEST_TIMEOUT_S = 300
MARKER_RE = re.compile(r"scenario:\s*(.+?)\s*$")
MANUAL_RE = re.compile(r"^\s*[-*]\s+([^:\n]+?)\s*:\s*(.+?)\s*$")
TEST_EXTS = (".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".sh", ".go", ".rs", ".rb", ".java", ".html")
SKIP_DIRS = {".git", "node_modules", ".venv", ".codegraph", "openspec", ".intheloop", ".apprentice", "__pycache__"}


def strip_emphasis(text: str) -> str:
    """Remove markdown emphasis (**, __, backticks, boundary * / _) without harming snake_case."""
    out = text.replace("**", "").replace("__", "").replace("`", "")
    out = re.sub(r"(?:^|(?<=[\s/]))\*+|\*+(?=$|[\s/])", "", out)
    out = re.sub(r"(?:^|(?<=[\s/]))_+|_+(?=$|[\s/])", "", out)
    return out


def _normal(name: str) -> str:
    return re.sub(r"\s+", " ", strip_emphasis(name)).strip()


def _key(name: str) -> str:
    cleaned = _normal(name)
    cleaned = re.sub(r"\s*/\s*", "/", cleaned)
    return cleaned.lower()


def _clean_marker_tail(raw: str) -> str:
    return re.sub(r"\s*(?:\*/|-->)\s*$", "", raw).strip()


def change_scenarios(root: pathlib.Path, change: str) -> list[dict[str, str]]:
    """Scenarios from the change's ADDED and MODIFIED delta specs via openspec show."""
    openspec_bin = shutil.which("openspec")
    if openspec_bin is None:
        raise UsageError(
            "openspec is not on PATH: install it with "
            "curl -fsSL https://openspec.dev/cli/install.sh | sh, then run intheloop verify again"
        )
    try:
        proc = subprocess.run(
            [openspec_bin, "show", change, "--json", "--deltas-only"],
            cwd=root, capture_output=True, text=True, timeout=TIMEOUT_S,
        )
    except subprocess.TimeoutExpired:
        raise UsageError(f"openspec show timed out for {change}") from None
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip()
        raise UsageError(f"openspec show {change} failed: {detail[:200]}" if detail
                         else f"openspec show {change} failed")
    try:
        doc = json.loads(proc.stdout)
    except ValueError:
        raise UsageError(f"openspec show {change} did not output JSON") from None
    deltas = doc.get("deltas") if isinstance(doc, dict) else None
    if not isinstance(deltas, list):
        raise UsageError(f"openspec show {change} returned no deltas")

    seen: set[str] = set()
    out: list[dict[str, str]] = []
    for delta in deltas:
        if not isinstance(delta, dict):
            continue
        op = str(delta.get("operation") or "").upper()
        if op not in ("ADDED", "MODIFIED"):
            continue
        req = delta.get("requirement")
        if not isinstance(req, dict) or not isinstance(req.get("name"), str):
            continue
        req_name = _normal(req["name"])
        spec_name = str(delta.get("spec") or "")
        for sc in req.get("scenarios") or []:
            if not isinstance(sc, dict) or not isinstance(sc.get("name"), str):
                continue
            sc_name = _normal(sc["name"])
            label = f"{req_name}/{sc_name}"
            k = _key(label)
            if k in seen:
                continue
            seen.add(k)
            out.append({"spec": spec_name, "requirement": req_name, "scenario": sc_name, "name": label})
    return out


def _iter_test_files(root: pathlib.Path) -> list[pathlib.Path]:
    found: list[pathlib.Path] = []
    seen: set[pathlib.Path] = set()
    for folder in ("tests", "test"):
        base = root / folder
        if not base.is_dir():
            continue
        for p in sorted(base.rglob("*")):
            if p.is_file() and p.suffix in TEST_EXTS and p not in seen:
                seen.add(p)
                found.append(p)
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fname in sorted(filenames):
            if ".test." in fname or fname.startswith("test_") or fname.endswith("_test.py"):
                p = pathlib.Path(dirpath) / fname
                if p.suffix in TEST_EXTS and p not in seen:
                    seen.add(p)
                    found.append(p)
    return found


def marker_files(root: pathlib.Path) -> dict[str, list[str]]:
    """Map normalized marker text -> list of relative test file paths carrying it."""
    found: dict[str, list[str]] = {}
    for path in _iter_test_files(root):
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        rel = path.relative_to(root).as_posix()
        for line in lines:
            match = MARKER_RE.search(line)
            if match:
                text = _normal(_clean_marker_tail(match.group(1)))
                if text:
                    files = found.setdefault(text, [])
                    if rel not in files:
                        files.append(rel)
    return found


def covered_markers(root: pathlib.Path) -> set[str]:
    return set(marker_files(root).keys())


def manual_scenarios(root: pathlib.Path) -> list[dict[str, str]]:
    """Parse tests/manual.md entries of the form `- <requirement>/<scenario>: <what to try>`."""
    path = root / "tests" / "manual.md"
    if not path.is_file():
        return []
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    entries: list[dict[str, str]] = []
    for line in lines:
        match = MANUAL_RE.match(line)
        if not match:
            continue
        scenario = _normal(match.group(1))
        if "/" in scenario:
            entries.append({"scenario": scenario, "check": match.group(2).strip()})
    return entries


def _marker_matches(marker: str, spec: str, label: str) -> bool:
    mk = _key(marker)
    target = _key(label)
    if mk == target:
        return True
    if spec and mk == f"{spec.lower()}:{target}":
        return True
    return False


def match_coverage(
    scenarios: list[dict[str, str]],
    markers: set[str],
    manual_entries: list[dict[str, str]],
    tests_passed: bool,
) -> dict[str, Any]:
    automated: list[str] = []
    manual: list[dict[str, str]] = []
    uncovered: list[str] = []

    manual_by_key = {_key(entry["scenario"]): entry for entry in manual_entries}

    for sc in scenarios:
        label = sc["name"]
        spec = sc["spec"]
        k = _key(label)
        has_marker = tests_passed and any(_marker_matches(m, spec, label) for m in markers)
        if has_marker:
            automated.append(label)
        elif k in manual_by_key:
            manual.append({"scenario": label, "check": manual_by_key[k]["check"]})
        else:
            uncovered.append(label)

    return {
        "scenarios": [sc["name"] for sc in scenarios],
        "automated": automated,
        "manual": manual,
        "uncovered": uncovered,
    }


def _tail(text: str, max_lines: int = 40, max_chars: int = 4000) -> str:
    lines = text.splitlines()
    if len(lines) > max_lines:
        lines = lines[-max_lines:]
    out = "\n".join(lines)
    return out[-max_chars:] if len(out) > max_chars else out


def verify_change(root: pathlib.Path, change: str, cmd: str | None = None) -> dict[str, Any]:
    meta = project_mod.read_project(root)
    if cmd is not None:
        meta["test_cmd"] = cmd
        project_mod.write_project(root, meta)

    app_info = approval_mod.check_validity(root, change)
    rec = app_info.get("record") or {}
    approval_out = {
        "state": app_info["state"],
        "verified": bool(rec.get("verified")) if rec else False,
        "reason": rec.get("reason") if rec else None,
        "message": app_info["message"],
        "hash": rec.get("hash") if rec else None,
    }

    test_cmd = cmd or meta.get("test_cmd") or project_mod.default_test_cmd(root)
    if not test_cmd:
        tests_out: dict[str, Any] = {
            "command": None,
            "exit_code": None,
            "output": "",
            "error": 'no test command: pass --cmd "<command>"',
        }
        tests_passed = False
    else:
        try:
            proc = subprocess.run(
                test_cmd, shell=True, cwd=root, capture_output=True, text=True, timeout=TEST_TIMEOUT_S,
            )
            combined = (proc.stdout or "") + (("\n" + proc.stderr) if proc.stderr else "")
            tests_out = {
                "command": test_cmd,
                "exit_code": proc.returncode,
                "output": _tail(combined.strip()),
                "error": None,
            }
            tests_passed = proc.returncode == 0
        except subprocess.TimeoutExpired:
            tests_out = {
                "command": test_cmd,
                "exit_code": 124,
                "output": "",
                "error": f"test command timed out after {TEST_TIMEOUT_S}s",
            }
            tests_passed = False

    scenarios = change_scenarios(root, change)
    markers = covered_markers(root) if tests_passed else set()
    manual_entries = manual_scenarios(root)
    cov = match_coverage(scenarios, markers, manual_entries, tests_passed)

    ok = (
        approval_out["state"] == "valid"
        and tests_out["exit_code"] == 0
        and len(cov["uncovered"]) == 0
    )
    return {
        "ok": ok,
        "change": change,
        "approval": approval_out,
        "tests": tests_out,
        "scenarios": cov["scenarios"],
        "automated": cov["automated"],
        "manual": cov["manual"],
        "uncovered": cov["uncovered"],
    }


def format_verify_text(result: dict[str, Any]) -> str:
    lines: list[str] = [result["approval"]["message"]]
    tests = result["tests"]
    if tests.get("error"):
        lines.append(tests["error"])
    elif tests.get("exit_code") == 0:
        lines.append(f"tests: pass ({tests['command']})")
    else:
        lines.append(f"tests: fail (exit {tests['exit_code']}, {tests['command']})")
        if tests.get("output"):
            lines.append(tests["output"])

    total = len(result["scenarios"])
    n_auto = len(result["automated"])
    n_man = len(result["manual"])
    lines.append(f"{total} scenarios: {n_auto} automated, {n_man} manual")
    for item in result["manual"]:
        lines.append(f"manual: {item['scenario']}: {item['check']}")
    for name in result["uncovered"]:
        lines.append(f"uncovered: {name}")
    return "\n".join(lines)
