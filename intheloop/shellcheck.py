"""Best-effort shell command classification for the edit gate."""
from __future__ import annotations

import os
import pathlib
import re
import shlex
from collections.abc import Mapping
from typing import Any

_HEREDOC_OP = re.compile(r"<<-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1")
_ENV_ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=.*")
_WRAPPERS = {"command", "env", "nohup", "time", "builtin"}
_DOWNLOADERS = {"curl", "wget", "fetch"}
_SHELLS = {"sh", "bash", "zsh", "dash", "fish", "ksh", "python", "python3", "node", "perl", "ruby"}
_PRIV_ESCALATION = {"sudo", "su", "doas", "pkexec"}
_SYS_PKG_MANAGERS = {"apt", "apt-get", "dnf", "yum", "pacman", "apk"}
_REDIRECT_OPS = {">", ">>", ">|", "1>", "1>>", "2>", "2>>", "&>", "&>>"}
_DEV_TARGETS = {"/dev/null", "/dev/stdout", "/dev/stderr"}

_KEY_BASENAMES = {
    ".env", ".netrc", ".npmrc", ".pypirc",
    "id_rsa", "id_dsa", "id_ecdsa", "id_ed25519",
    "credentials", "hosts.yml",
}
_KEY_EXTS = (".pem", ".key", ".p12", ".pfx")


def is_key_file(raw: str, resolved: pathlib.Path, extra_key_files: set[str] | None = None) -> bool:
    """Return True if a path refers to a known credential/key file (checks path only, never reads content)."""
    if extra_key_files and str(resolved) in extra_key_files:
        return True
    name = resolved.name.lower()
    parts = [p.lower() for p in resolved.parts]
    if ".ssh" in parts:
        return True
    if name in _KEY_BASENAMES or name.startswith(".env."):
        return True
    if name.endswith(_KEY_EXTS):
        return True
    if ".aws" in parts and name == "credentials":
        return True
    if "gh" in parts and name == "hosts.yml":
        return True
    return False


def _strip_heredocs(command: str) -> str:
    """Drop heredoc body lines so quoted content inside a heredoc doesn't confuse shlex."""
    lines = command.splitlines()
    if len(lines) <= 1 or "<<" not in command:
        return command
    out: list[str] = []
    delim: str | None = None
    for line in lines:
        if delim is not None:
            if line.strip() == delim:
                delim = None
            continue
        out.append(line)
        m = _HEREDOC_OP.search(line)
        if m:
            delim = m.group(2)
    return "\n".join(out)


def _tokenize(command: str) -> list[str]:
    lexer = shlex.shlex(_strip_heredocs(command), posix=True, punctuation_chars=";&|><")
    lexer.whitespace_split = True
    # Merge adjacent `2` + `>` into `2>` etc.
    raw = list(lexer)
    tokens: list[str] = []
    i = 0
    while i < len(raw):
        tok = raw[i]
        if tok in ("1", "2", "&") and i + 1 < len(raw) and raw[i + 1] in (">", ">>", ">|"):
            tokens.append(tok + raw[i + 1])
            i += 2
            continue
        tokens.append(tok)
        i += 1
    return tokens


def _split_pipelines(tokens: list[str]) -> list[list[list[str]]]:
    """Split tokens into pipelines (by ;, &&, ||) and each pipeline into segments (by |)."""
    pipelines: list[list[list[str]]] = []
    cur_pipe: list[list[str]] = []
    cur_seg: list[str] = []
    for tok in tokens:
        if tok in (";", "&&", "||"):
            if cur_seg:
                cur_pipe.append(cur_seg)
                cur_seg = []
            if cur_pipe:
                pipelines.append(cur_pipe)
                cur_pipe = []
        elif tok == "|":
            if cur_seg:
                cur_pipe.append(cur_seg)
                cur_seg = []
        else:
            cur_seg.append(tok)
    if cur_seg:
        cur_pipe.append(cur_seg)
    if cur_pipe:
        pipelines.append(cur_pipe)
    return pipelines


def _read_backtick(command: str, start: int) -> tuple[str, int]:
    """command[start - 1] is the opening backtick; return (inner text, index just past the closing one)."""
    body: list[str] = []
    i = start
    while i < len(command):
        ch = command[i]
        if ch == "\\" and i + 1 < len(command):
            body.append(command[i + 1])
            i += 2
            continue
        if ch == "`":
            return "".join(body), i + 1
        body.append(ch)
        i += 1
    return "".join(body), len(command)


def _read_parens(command: str, start: int) -> tuple[str, int]:
    """command[start] is the '(' of '$('; return (inner text, index just past the matching ')')."""
    depth = 0
    quote: str | None = None
    body_start = start + 1
    i = body_start
    while i < len(command):
        ch = command[i]
        if quote:
            if ch == "\\" and quote == '"' and i + 1 < len(command):
                i += 2
                continue
            if ch == quote:
                quote = None
            i += 1
            continue
        if ch in ("'", '"'):
            quote = ch
        elif ch == "`":
            _, i = _read_backtick(command, i + 1)
            continue
        elif command.startswith("$(", i):
            depth += 1
            i += 2
            continue
        elif ch == "(":
            depth += 1
        elif ch == ")":
            if depth == 0:
                return command[body_start:i], i + 1
            depth -= 1
        i += 1
    return command[body_start:], len(command)


def _split_substitutions(command: str) -> tuple[str, list[str]]:
    """Replace each `$( ... )` and `` ` ... ` `` with a placeholder word.

    Returns the command without them plus the inner command strings. Single quotes
    suppress substitution; double quotes and unquoted text do not.
    """
    outer: list[str] = []
    inners: list[str] = []
    quote: str | None = None
    i = 0
    while i < len(command):
        ch = command[i]
        if quote:
            if ch == "\\" and quote == '"' and i + 1 < len(command):
                outer.append(command[i : i + 2])
                i += 2
                continue
            if ch == quote:
                quote = None
            outer.append(ch)
            i += 1
            continue
        if ch in ("'", '"'):
            quote = ch
            outer.append(ch)
            i += 1
            continue
        if ch == "\\" and i + 1 < len(command):
            outer.append(command[i : i + 2])
            i += 2
            continue
        if ch == "`":
            inner, i = _read_backtick(command, i + 1)
            inners.append(inner)
            outer.append("_SUBST_")
            continue
        if command.startswith("$(", i):
            inner, i = _read_parens(command, i + 2)
            inners.append(inner)
            outer.append("_SUBST_")
            continue
        outer.append(ch)
        i += 1
    return "".join(outer), inners


def _resolve(raw: str, cwd: pathlib.Path, env: Mapping[str, str] | None = None) -> pathlib.Path:
    from .harness import expand_home

    p = expand_home(raw, env)
    if not p.is_absolute():
        p = cwd / p
    return pathlib.Path(os.path.realpath(p))


def _extract_command(seg: list[str]) -> tuple[str | None, list[str], list[str], list[str]]:
    """Return (base_cmd, full_argv, redirect_targets, all_nonflag_args)."""
    redirects: list[str] = []
    argv: list[str] = []
    i = 0
    while i < len(seg):
        tok = seg[i]
        if tok in _REDIRECT_OPS:
            if i + 1 < len(seg):
                target = seg[i + 1]
                if not target.startswith("&") and target not in _DEV_TARGETS:
                    redirects.append(target)
                i += 2
                continue
            i += 1
            continue
        if tok.startswith(">") and len(tok) > 1 and not tok.startswith(">&"):
            target = tok.lstrip(">|")
            if target and target not in _DEV_TARGETS:
                redirects.append(target)
            i += 1
            continue
        if tok in ("<", "<<", "<<-", "<<<"):
            i += 2
            continue
        argv.append(tok)
        i += 1

    # Strip leading env assignments and wrappers
    idx = 0
    while idx < len(argv):
        if _ENV_ASSIGN.match(argv[idx]):
            idx += 1
            continue
        base = os.path.basename(argv[idx])
        if base in _WRAPPERS:
            idx += 1
            while idx < len(argv) and (argv[idx].startswith("-") or _ENV_ASSIGN.match(argv[idx])):
                idx += 1
            continue
        break
    argv = argv[idx:]
    if not argv:
        return None, [], redirects, []
    cmd = os.path.basename(argv[0])
    nonflags = [a for a in argv[1:] if not a.startswith("-")]
    return cmd, argv, redirects, nonflags


def _rm_is_recursive_or_forced(args: list[str]) -> bool:
    for arg in args:
        if arg == "--":
            break
        if arg in ("--recursive", "--force"):
            return True
        if arg.startswith("-") and not arg.startswith("--"):
            if any(ch in arg[1:] for ch in ("r", "R", "f")):
                return True
    return False


_UNSAFE_PATH_CHARS = ("$", "`", "*", "?", "~")


def _path_args(args: list[str]) -> list[str]:
    """Non-option arguments of rm (-- ends the options; everything after it is a path)."""
    paths: list[str] = []
    opts_done = False
    for a in args:
        if opts_done:
            paths.append(a)
        elif a == "--":
            opts_done = True
        elif a.startswith("-") and a != "-":
            continue
        else:
            paths.append(a)
    return paths


def _find_start_paths(args: list[str]) -> list[str]:
    """Leading path arguments of find (empty means the current folder)."""
    paths: list[str] = []
    for a in args:
        if a in ("-H", "-L", "-P"):
            continue
        if a.startswith("-") or a in ("(", ")", "!", ","):
            break
        paths.append(a)
    return paths


def _in_scratch_temp(raw: str, cwd: pathlib.Path, env: Mapping[str, str] | None) -> bool:
    """True when raw names a path strictly inside a system temporary folder."""
    from . import gate  # imported here because gate imports this module

    if not raw or any(ch in raw for ch in _UNSAFE_PATH_CHARS):
        return False
    resolved = _resolve(raw, cwd, env)
    if str(resolved) in gate._temp_roots():
        return False
    return gate._is_in_temp(resolved, env)


def _is_in_project_venv(argv0: str, cwd: pathlib.Path, root: pathlib.Path | None, env: Mapping[str, str]) -> bool:
    if root is None:
        return False
    real_root = os.path.realpath(root)
    if "/" in argv0:
        resolved = str(_resolve(argv0, cwd, env))
        if resolved.startswith(real_root + os.sep):
            return True
    venv = env.get("VIRTUAL_ENV")
    if venv:
        real_venv = os.path.realpath(venv)
        if real_venv == real_root or real_venv.startswith(real_root + os.sep):
            return True
    return False


def _check_pip_install(
    argv: list[str], start_idx: int, cwd: pathlib.Path, root: pathlib.Path | None, env: Mapping[str, str],
) -> tuple[str | None, bool]:
    """Check `pip install ...`. Returns (refusal, is_project_dep_install)."""
    args = argv[start_idx:]
    has_req_file = False
    extra_pkgs: list[str] = []
    i = 0
    while i < len(args):
        a = args[i]
        if a in ("-r", "--requirement"):
            has_req_file = True
            i += 2
            continue
        if a.startswith("--requirement="):
            has_req_file = True
            i += 1
            continue
        if a in ("-c", "--constraint", "-i", "--index-url", "--extra-index-url", "-f", "--find-links", "-t", "--target"):
            i += 2
            continue
        if a.startswith("-"):
            i += 1
            continue
        extra_pkgs.append(a)
        i += 1
    if has_req_file and not extra_pkgs and _is_in_project_venv(argv[0], cwd, root, env):
        return None, True
    return "never install packages: ask the user", False


def _collect_write_targets(cmd: str, argv: list[str]) -> list[str]:
    args = argv[1:]
    targets: list[str] = []
    if cmd == "tee":
        targets.extend(a for a in args if not a.startswith("-"))
    elif cmd == "sed":
        in_place = any(a == "--in-place" or a.startswith("--in-place=") or a == "-i" or (a.startswith("-i") and not a.startswith("--")) for a in args)
        if in_place:
            # Skip script args after -e / -f and first non-flag if no -e/-f
            has_ef = any(a in ("-e", "-f") or a.startswith(("-e", "-f")) for a in args if a.startswith("-"))
            pos: list[str] = []
            i = 0
            while i < len(args):
                a = args[i]
                if a in ("-e", "-f"):
                    i += 2
                    continue
                if a == "-i" and i + 1 < len(args) and not args[i + 1].startswith("-") and args[i + 1] in ("", "''", ".bak"):
                    i += 2
                    continue
                if a.startswith("-"):
                    i += 1
                    continue
                pos.append(a)
                i += 1
            targets.extend(pos if has_ef else pos[1:])
    elif cmd in ("cp", "mv", "ln"):
        t_dir: str | None = None
        pos = []
        i = 0
        while i < len(args):
            a = args[i]
            if a in ("-t", "--target-directory") and i + 1 < len(args):
                t_dir = args[i + 1]
                i += 2
                continue
            if a.startswith("--target-directory="):
                t_dir = a.split("=", 1)[1]
                i += 1
                continue
            if a.startswith("-"):
                i += 1
                continue
            pos.append(a)
            i += 1
        if t_dir:
            targets.append(t_dir)
        elif pos:
            targets.append(pos[-1])
        if cmd == "mv" and len(pos) >= 2:
            targets.extend(pos[:-1])
    elif cmd in ("rm", "rmdir", "touch", "mkdir"):
        targets.extend(a for a in args if not a.startswith("-"))
    elif cmd == "curl":
        i = 0
        while i < len(args):
            a = args[i]
            if a in ("-o", "--output") and i + 1 < len(args):
                if args[i + 1] != "/dev/null":
                    targets.append(args[i + 1])
                i += 2
                continue
            if a.startswith("--output="):
                val = a.split("=", 1)[1]
                if val != "/dev/null":
                    targets.append(val)
                i += 1
                continue
            if a in ("-O", "--remote-name") or (a.startswith("-") and not a.startswith("--") and ("o" in a[1:] or "O" in a[1:])):
                if "o" in a[1:] and i + 1 < len(args) and not a.startswith("--"):
                    if args[i + 1] != "/dev/null":
                        targets.append(args[i + 1])
                    i += 2
                    continue
                targets.append(".")
            i += 1
    elif cmd == "wget":
        stdout_only = False
        explicit: list[str] = []
        i = 0
        while i < len(args):
            a = args[i]
            if a in ("-O", "--output-document") and i + 1 < len(args):
                val = args[i + 1]
                if val == "-":
                    stdout_only = True
                elif val != "/dev/null":
                    explicit.append(val)
                i += 2
                continue
            if a.startswith("--output-document="):
                val = a.split("=", 1)[1]
                if val == "-":
                    stdout_only = True
                elif val != "/dev/null":
                    explicit.append(val)
                i += 1
                continue
            i += 1
        if explicit:
            targets.extend(explicit)
        elif not stdout_only:
            targets.append(".")
    elif cmd == "dd":
        for a in args:
            if a.startswith("of=") and a[3:] != "/dev/null":
                targets.append(a[3:])
    return targets


def analyze(
    command: str,
    *,
    cwd: pathlib.Path | str,
    root: pathlib.Path | None = None,
    env: Mapping[str, str] | None = None,
    extra_key_files: set[str] | None = None,
) -> dict[str, Any]:
    """Classify a shell command for the edit gate."""
    env_map = os.environ if env is None else env
    cur_cwd = pathlib.Path(cwd).resolve()
    if not command or not command.strip():
        return {"unparseable": False, "refusal": None, "write_targets": [], "is_project_dep_install": False}

    write_targets: list[tuple[str, pathlib.Path]] = []
    is_project_dep = False

    # Commands inside $( ... ) and backticks are judged as commands of their own
    outer, substitutions = _split_substitutions(_strip_heredocs(command))
    for sub_cmd in substitutions:
        sub = analyze(sub_cmd, cwd=cur_cwd, root=root, env=env, extra_key_files=extra_key_files)
        if sub["refusal"]:
            return {
                "unparseable": False,
                "refusal": sub["refusal"],
                "write_targets": [],
                "is_project_dep_install": False,
            }
        write_targets.extend(sub["write_targets"])
        is_project_dep = is_project_dep or sub["is_project_dep_install"]

    try:
        tokens = _tokenize(outer)
    except ValueError:
        return {
            "unparseable": True,
            "refusal": "cannot parse shell command: rewrite it cleanly or ask the user",
            "write_targets": [],
            "is_project_dep_install": False,
        }

    pipelines = _split_pipelines(tokens)

    for pipeline in pipelines:
        seg_cmds: list[str | None] = []
        parsed_segs = [_extract_command(seg) for seg in pipeline]
        for cmd, _, _, _ in parsed_segs:
            seg_cmds.append(cmd)

        # Check piping a download into a shell/interpreter
        for idx, cmd in enumerate(seg_cmds):
            if cmd in _DOWNLOADERS and any(later in _SHELLS for later in seg_cmds[idx + 1 :]):
                return {
                    "unparseable": False,
                    "refusal": "never pipe a download into a shell",
                    "write_targets": [],
                    "is_project_dep_install": False,
                }

        for cmd, argv, redirects, nonflags in parsed_segs:
            for r in redirects:
                write_targets.append((r, _resolve(r, cur_cwd, env_map)))

            if cmd is None:
                continue

            if cmd == "cd":
                dest = nonflags[0] if nonflags else "~"
                cur_cwd = _resolve(dest, cur_cwd, env_map)
                continue

            args = argv[1:]
            sub = nonflags[0] if nonflags else ""

            # 1. Privilege escalation
            if cmd in _PRIV_ESCALATION:
                return {"unparseable": False, "refusal": "never elevate privileges: ask the user",
                        "write_targets": [], "is_project_dep_install": False}

            # 2. Guards / skill (the current name and the previous one)
            if cmd in ("apprentice", "intheloop") and sub == "setup":
                return {"unparseable": False, "refusal": "the gate and the skill are the user's to change",
                        "write_targets": [], "is_project_dep_install": False}
            if cmd in ("python", "python3") and "-m" in args:
                m_idx = args.index("-m")
                if m_idx + 2 < len(args) and args[m_idx + 1] in ("apprentice", "intheloop") and args[m_idx + 2] == "setup":
                    return {"unparseable": False, "refusal": "the gate and the skill are the user's to change",
                            "write_targets": [], "is_project_dep_install": False}

            # 3. Recursive or forced deletes, except of paths strictly inside temp folders
            if cmd == "rm" and _rm_is_recursive_or_forced(args):
                if not all(_in_scratch_temp(p, cur_cwd, env_map) for p in _path_args(args)):
                    return {"unparseable": False,
                            "refusal": "no recursive or forced deletes: remove files one by one, or ask the user",
                            "write_targets": [], "is_project_dep_install": False}
            if cmd == "find" and "-delete" in args:
                starts = _find_start_paths(args) or ["."]
                if not all(_in_scratch_temp(p, cur_cwd, env_map) for p in starts):
                    return {"unparseable": False,
                            "refusal": "no recursive or forced deletes: remove files one by one, or ask the user",
                            "write_targets": [], "is_project_dep_install": False}

            # 4. Push / deploy / publish
            if cmd == "git" and sub == "push":
                return {"unparseable": False, "refusal": "never push: the user pushes",
                        "write_targets": [], "is_project_dep_install": False}
            if (
                (cmd in ("npm", "pnpm", "yarn") and sub == "publish")
                or (cmd == "wrangler" and sub in ("deploy", "publish"))
                or (cmd in ("vercel", "netlify", "fly", "flyctl") and sub == "deploy")
                or (cmd == "twine" and sub == "upload")
                or (cmd == "cargo" and sub == "publish")
                or (cmd == "docker" and sub == "push")
                or (cmd == "gh" and len(nonflags) >= 2 and nonflags[0] == "release" and nonflags[1] == "create")
            ):
                return {"unparseable": False, "refusal": "never deploy or publish: ask the user",
                        "write_targets": [], "is_project_dep_install": False}

            # 5. Package installs & project-dep exception
            if cmd in _SYS_PKG_MANAGERS or (cmd == "brew" and sub in ("install", "upgrade", "tap")):
                return {"unparseable": False, "refusal": "never install packages: ask the user",
                        "write_targets": [], "is_project_dep_install": False}
            if cmd in ("npx", "bunx") or (cmd == "pnpm" and sub == "dlx"):
                return {"unparseable": False, "refusal": "never install packages: ask the user",
                        "write_targets": [], "is_project_dep_install": False}
            if cmd in ("npm", "pnpm", "yarn", "bun"):
                if sub == "add":
                    return {"unparseable": False, "refusal": "never install packages: ask the user",
                            "write_targets": [], "is_project_dep_install": False}
                if sub in ("install", "i", "ci"):
                    pkgs = nonflags[1:]
                    if pkgs:
                        return {"unparseable": False, "refusal": "never install packages: ask the user",
                                "write_targets": [], "is_project_dep_install": False}
                    is_project_dep = True
                elif cmd == "yarn" and not sub:
                    is_project_dep = True
            elif cmd in ("pip", "pip3") and sub == "install":
                refusal, ok_dep = _check_pip_install(argv, argv.index("install") + 1, cur_cwd, root, env_map)
                if refusal:
                    return {"unparseable": False, "refusal": refusal, "write_targets": [], "is_project_dep_install": False}
                is_project_dep = is_project_dep or ok_dep
            elif cmd in ("python", "python3") and "-m" in args:
                m_idx = args.index("-m")
                if m_idx + 2 < len(args) and args[m_idx + 1] == "pip" and args[m_idx + 2] == "install":
                    refusal, ok_dep = _check_pip_install(argv, m_idx + 4, cur_cwd, root, env_map)
                    if refusal:
                        return {"unparseable": False, "refusal": refusal, "write_targets": [], "is_project_dep_install": False}
                    is_project_dep = is_project_dep or ok_dep
            elif cmd == "uv" and (sub == "add" or (sub == "pip" and len(nonflags) >= 2 and nonflags[1] == "install")):
                return {"unparseable": False, "refusal": "never install packages: ask the user",
                        "write_targets": [], "is_project_dep_install": False}

            # 6. Key-file reads/prints
            for tok in nonflags:
                if tok.startswith(("http://", "https://")):
                    continue
                resolved = _resolve(tok, cur_cwd, env_map)
                if is_key_file(tok, resolved, extra_key_files):
                    return {"unparseable": False, "refusal": f"never read or print key file: {tok}",
                            "write_targets": [], "is_project_dep_install": False}

            # 7. Write targets
            for target in _collect_write_targets(cmd, argv):
                write_targets.append((target, _resolve(target, cur_cwd, env_map)))

    return {
        "unparseable": False,
        "refusal": None,
        "write_targets": write_targets,
        "is_project_dep_install": is_project_dep,
    }
