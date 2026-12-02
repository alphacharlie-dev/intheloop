"""Command-line entry point for intheloop."""
from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from . import SUPPORTED_HARNESSES, UsageError, __version__


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="intheloop",
        description="Enforced approval, scenario coverage, and audit ledger on top of OpenCode and Claude Code.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", metavar="<command>")

    p_setup = sub.add_parser("setup", help="Install or remove the intheloop skill and edit gate for a harness.")
    p_setup.add_argument("--harness", required=True, help=f"Target harness ({', '.join(SUPPORTED_HARNESSES)}).")
    p_setup.add_argument("--project", default=None, help="Install into a single project instead of user config.")
    p_setup.add_argument("--remove", action="store_true", help="Remove what setup installed.")
    p_setup.add_argument("--yes", "-y", action="store_true", help="Apply changes without asking for confirmation.")

    p_init = sub.add_parser("init", help="Make a folder ready as an intheloop project.")
    p_init.add_argument("dir", nargs="?", default=".", help="Project folder (default: current directory).")
    p_init.add_argument(
        "--harness",
        default=None,
        help=f"Harness to configure ({', '.join(SUPPORTED_HARNESSES)}; default: recorded or sole set-up harness).",
    )

    sub.add_parser("check", help="Preflight check for the current project and harness.")

    p_approve = sub.add_parser("approve", help="Validate and record approval for an OpenSpec change.")
    p_approve.add_argument("change", help="Name of the OpenSpec change under openspec/changes/.")

    p_verify = sub.add_parser("verify", help="Run tests and check scenario coverage for a change.")
    p_verify.add_argument("change", help="Name of the OpenSpec change.")
    p_verify.add_argument("--cmd", default=None, help="Test command to run and save in .intheloop/project.json.")
    p_verify.add_argument("--json", action="store_true", help="Print result as a single JSON object.")

    p_archive = sub.add_parser("archive", help="Verify, archive via OpenSpec, commit in git, and record in ledger.")
    p_archive.add_argument("change", help="Name of the OpenSpec change.")
    p_archive.add_argument("--force", default=None, metavar="REASON", help="Archive even if verify fails, recording REASON.")

    p_ledger = sub.add_parser("ledger", help="Inspect the tamper-evident audit ledger.")
    ledger_sub = p_ledger.add_subparsers(dest="ledger_command", metavar="<subcommand>")
    p_audit = ledger_sub.add_parser("audit", help="Verify the ledger chain and list archived changes.")
    p_audit.add_argument("--project", default=None, help="Filter rows to a single project path.")
    p_audit.add_argument("--json", action="store_true", help="Print audit output as JSON.")

    p_gate = sub.add_parser("gate", help="Harness hook endpoint: allow or refuse a tool call.")
    p_gate.add_argument("--harness", required=True, help=f"Calling harness ({', '.join(SUPPORTED_HARNESSES)}).")

    return parser


def _check_codegraph(root) -> tuple[bool, str, str | None]:
    import datetime as dt
    import json
    import shutil
    import subprocess

    cg_bin = shutil.which("codegraph")
    if not cg_bin:
        return False, "not found", "npx @colbymchenry/codegraph"
    if root is None:
        cg_ver = ""
        try:
            vp = subprocess.run([cg_bin, "--version"], capture_output=True, text=True, timeout=5)
            if vp.returncode == 0:
                cg_ver = vp.stdout.strip()
        except (OSError, subprocess.SubprocessError):
            pass
        return True, cg_ver or "installed", None
    cg_dir = root / ".codegraph"
    if not cg_dir.is_dir():
        return False, "not indexed", "codegraph init"
    indexed_ts: float | None = None
    try:
        proc = subprocess.run([cg_bin, "status", "--json", str(root)], capture_output=True, text=True, timeout=10)
        if proc.returncode == 0 and proc.stdout.strip():
            data = json.loads(proc.stdout)
            raw = data.get("lastIndexed") if isinstance(data, dict) else None
            if isinstance(raw, str) and raw:
                indexed_ts = dt.datetime.fromisoformat(raw.replace("Z", "+00:00")).timestamp()
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    commit_ts: float | None = None
    try:
        gp = subprocess.run(["git", "log", "-1", "--format=%ct"], cwd=root, capture_output=True, text=True, timeout=5)
        if gp.returncode == 0 and gp.stdout.strip().isdigit():
            commit_ts = float(gp.stdout.strip())
    except (OSError, subprocess.SubprocessError):
        pass
    if indexed_ts is not None and commit_ts is not None and indexed_ts + 1 < commit_ts:
        return False, "indexed, behind last commit", "codegraph sync"
    return True, "indexed and current", None


def _run_check() -> int:
    import shutil
    import subprocess
    from . import project
    from .harness import get_adapter, installed_harnesses

    items: list[tuple[str, bool, str, str | None]] = []

    py_ok = sys.version_info >= (3, 10)
    py_ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    items.append(("python", py_ok, py_ver, None if py_ok else "install Python 3.10 or later"))

    git_bin = shutil.which("git")
    if not git_bin:
        items.append(("git", False, "not found", "install git"))
        items.append(("git user.name", False, "git missing", 'git config --global user.name "<Your Name>"'))
        items.append(("git user.email", False, "git missing", 'git config --global user.email "<you@example.com>"'))
    else:
        gver = subprocess.run([git_bin, "--version"], capture_output=True, text=True).stdout.strip()
        items.append(("git", True, gver or "installed", None))
        gname = subprocess.run([git_bin, "config", "user.name"], capture_output=True, text=True).stdout.strip()
        gmail = subprocess.run([git_bin, "config", "user.email"], capture_output=True, text=True).stdout.strip()
        items.append(("git user.name", bool(gname), "set" if gname else "unset", None if gname else 'git config --global user.name "<Your Name>"'))
        items.append(("git user.email", bool(gmail), "set" if gmail else "unset", None if gmail else 'git config --global user.email "<you@example.com>"'))

    os_bin = shutil.which("openspec")
    if os_bin:
        os_ver = subprocess.run([os_bin, "--version"], capture_output=True, text=True).stdout.strip()
        items.append(("openspec", True, os_ver or "installed", None))
    else:
        items.append(("openspec", False, "not found", "curl -fsSL https://openspec.dev/cli/install.sh | sh"))

    root = project.find_root()
    meta = project.read_project(root) if root is not None else {}
    if meta.get("harness"):
        harness_name = str(meta["harness"])
    else:
        installed = installed_harnesses(root)
        if len(installed) == 1:
            harness_name = installed[0]
        elif get_adapter("opencode").check_harness()[0]:
            harness_name = "opencode"
        elif get_adapter("claude").check_harness()[0]:
            harness_name = "claude"
        else:
            harness_name = "opencode"
    adapter = get_adapter(harness_name)
    h_ok, h_detail, h_fix = adapter.check_harness()
    items.append(("harness", h_ok, h_detail, h_fix))

    inst = adapter.check_installed(root)
    fix_setup = f"intheloop setup --harness {harness_name}"
    items.append(("skill", inst["skill"] == "current", inst["skill"], None if inst["skill"] == "current" else fix_setup))
    items.append(("gate", inst["gate"] == "current", inst["gate"], None if inst["gate"] == "current" else fix_setup))

    if root is not None and (root / "openspec").is_dir():
        items.append(("project", True, str(root), None))
    else:
        items.append(("project", False, "no intheloop project here", "intheloop init"))

    if root is not None and (root / project.LEGACY_METADATA_DIR).is_dir() and not (root / project.METADATA_DIR).is_dir():
        items.append((
            "project folder", False, f"legacy {project.LEGACY_METADATA_DIR}/ in use",
            f"git mv {project.LEGACY_METADATA_DIR} {project.METADATA_DIR}",
        ))

    cg_ok, cg_detail, cg_fix = _check_codegraph(root)
    items.append(("codegraph", cg_ok, cg_detail, cg_fix))

    all_ok = True
    for name, ok, detail, fix in items:
        if ok:
            print(f"[ok]   {name}: {detail}")
        else:
            all_ok = False
            suffix = f" — fix: {fix}" if fix else ""
            print(f"[fail] {name}: {detail}{suffix}")
    return 0 if all_ok else 1


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 0
    if args.command == "ledger" and not args.ledger_command:
        parser.parse_args(["ledger", "--help"])
        return 0
    try:
        if args.command == "setup":
            import pathlib
            from . import project
            from .harness import get_adapter

            project.check_platform()
            adapter = get_adapter(args.harness)
            proj_path = pathlib.Path(args.project).expanduser().resolve() if args.project else None
            adapter.setup(project=proj_path, remove=args.remove, yes=args.yes)
            return 0
        if args.command == "init":
            from . import project
            from .harness import display_name

            res = project.init_project(args.dir, harness=args.harness)
            for note in res["notes"]:
                print(f"note: {note}")
            print(f"ready: {res['root']}")
            print(f"next: open {res['root']} in {display_name(res['harness'])} and describe what to build")
            return 0
        if args.command == "check":
            return _run_check()
        if args.command == "approve":
            from . import approval, project

            root = project.require_root()
            rec = approval.approve_change(root, args.change)
            print(approval.format_approval_status(rec))
            return 0
        if args.command == "verify":
            import json
            from . import coverage, project

            root = project.require_root()
            res = coverage.verify_change(root, args.change, cmd=args.cmd)
            if args.json:
                print(json.dumps(res))
            else:
                print(coverage.format_verify_text(res))
            return 0 if res["ok"] else 1
        if args.command == "archive":
            from . import archive, project

            root = project.require_root()
            res = archive.archive_change(root, args.change, force_reason=args.force)
            print(archive.format_archive_text(res))
            return 0
        if args.command == "ledger" and args.ledger_command == "audit":
            import json
            from . import ledger

            res = ledger.audit(project=args.project)
            if args.json:
                print(json.dumps(res))
            else:
                print(ledger.format_audit_text(res))
            return 0 if res["ok"] else 1
        if args.command == "gate":
            from . import gate

            code, err = gate.run_gate(args.harness, sys.stdin.read())
            if err:
                print(err, file=sys.stderr)
            return code
        raise UsageError(f"command '{args.command}' is not implemented yet")
    except UsageError as exc:
        print(f"intheloop: {exc}", file=sys.stderr)
        return 1
