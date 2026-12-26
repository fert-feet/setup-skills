#!/usr/bin/env python3
"""setup-pi: copy-based config sync for Pi (no symlinks)."""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
REPO_CONFIG = SKILL_DIR / "config"

# Top-level files to manage (relative to the Pi agent dir / repo config dir).
MANAGED_FILES = [
    "settings.json",
    "keybindings.json",
    "mcp.json",
    "models.json",
    "AGENTS.md",
    "AGENTS.override.md",
    "SYSTEM.md",
    "APPEND_SYSTEM.md",
    # plugin configs (kept in the agent dir root by their plugins)
    "open-tui.json",
    "web-search.json",
]

# Directories to manage. Files inside are synced individually.
MANAGED_TREES = ["extensions", "skills", "prompts", "themes"]

# Runtime fields in settings.json that must not be captured or compared.
IGNORED_SETTINGS_KEYS = ("lastChangelogVersion", "extensionChangelogVersions")

IGNORED_NAMES = {".DS_Store", "Thumbs.db", "node_modules", "__pycache__"}
IGNORED_SUFFIXES = (".pyc", ".log")
MANAGED_MARKER = ".pebrel-managed"

SECRET_PATTERNS = [
    re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"sk-[A-Za-z0-9_-]{20,}"),
    re.compile(r"(?i)(?:api[_-]?key|access[_-]?token|secret|password)\s*[:=]\s*[\"'][^\"']{12,}[\"']"),
    re.compile(r"(?i)\"api[_-]?key\"\s*:\s*\"[^\"$!][^\"]{8,}\""),
]


def agent_dir() -> Path:
    env = os.environ.get("PI_CODING_AGENT_DIR")
    if env:
        return Path(os.path.expanduser(env))
    return Path.home() / ".pi" / "agent"


def state_root() -> Path:
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "setup-skills"
    xdg = os.environ.get("XDG_STATE_HOME")
    return (Path(xdg) if xdg else Path.home() / ".local" / "state") / "setup-skills"


STATE_FILE = state_root() / "state" / "setup-pi.json"
BACKUP_ROOT = state_root() / "backups"


def ensure_utf8() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def load_state() -> dict:
    if not STATE_FILE.is_file():
        return {"files": {}}
    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        if not isinstance(data.get("files"), dict):
            raise ValueError("bad state")
        return data
    except (OSError, ValueError):
        return {"files": {}}


def save_state(state: dict) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, STATE_FILE)


def semantic_hash(path: Path, rel: str) -> str:
    if rel == "settings.json":
        try:
            obj = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ValueError(f"{path} 不是合法 JSON: {exc}") from exc
        if not isinstance(obj, dict):
            raise ValueError(f"{path} 顶层必须是 JSON 对象")
        for key in IGNORED_SETTINGS_KEYS:
            obj.pop(key, None)
        data = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return hashlib.sha256(data).hexdigest()
    return hashlib.sha256(path.read_bytes()).hexdigest()


def walk_tree(root: Path, trees: list[str], skip_managed: bool) -> dict[str, Path]:
    out: dict[str, Path] = {}
    for tree in trees:
        base = root / tree
        if not base.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(base):
            current = Path(dirpath)
            keep = []
            for dirname in dirnames:
                if dirname in IGNORED_NAMES:
                    continue
                if skip_managed and (current / dirname / MANAGED_MARKER).is_file():
                    continue
                keep.append(dirname)
            dirnames[:] = keep
            for filename in filenames:
                path = current / filename
                if filename in IGNORED_NAMES or filename.endswith(IGNORED_SUFFIXES):
                    continue
                if filename.endswith(MANAGED_MARKER):
                    continue
                if skip_managed and Path(str(path) + MANAGED_MARKER).is_file():
                    continue
                rel = path.relative_to(root).as_posix()
                out[rel] = path
    return out


def collect() -> tuple[list[dict], list[str], dict]:
    repo_root = REPO_CONFIG
    target_root = agent_dir()
    repo_map: dict[str, Path] = {}
    target_map: dict[str, Path] = {}

    for name in MANAGED_FILES:
        rp = repo_root / name
        tp = target_root / name
        if rp.is_file():
            repo_map[name] = rp
        if tp.is_file():
            target_map[name] = tp

    repo_map.update(walk_tree(repo_root, MANAGED_TREES, skip_managed=False))
    target_map.update(walk_tree(target_root, MANAGED_TREES, skip_managed=True))

    state = load_state()
    errors: list[str] = []
    rows: list[dict] = []
    for rel in sorted(set(repo_map) | set(target_map)):
        rp = repo_map.get(rel)
        tp = target_map.get(rel)
        rh = th = None
        if rp is not None:
            try:
                rh = semantic_hash(rp, rel)
            except ValueError as exc:
                errors.append(str(exc))
        if tp is not None:
            try:
                th = semantic_hash(tp, rel)
            except ValueError as exc:
                errors.append(str(exc))
        last = state["files"].get(rel, {})
        if rh is None and th is not None:
            status = "untracked"
        elif rh is not None and th is None:
            status = "missing"
        elif rh == th:
            status = "synced"
        elif last.get("target_hash") == th and last.get("repo_hash") != rh:
            status = "repo-newer"
        elif last:
            status = "machine-drift"
        else:
            status = "conflict"
        rows.append(
            {
                "rel": rel,
                "status": status,
                "repo": str(rp) if rp else None,
                "target": str(tp) if tp else None,
                "repo_hash": rh,
                "target_hash": th,
            }
        )
    return rows, errors, state


def atomic_write_bytes(dest: Path, data: bytes) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".setup-tmp")
    tmp.write_bytes(data)
    os.replace(tmp, dest)


def atomic_copy(src: Path, dest: Path) -> None:
    atomic_write_bytes(dest, src.read_bytes())


def write_settings_merge(repo_file: Path, target_file: Path) -> None:
    repo_obj = json.loads(repo_file.read_text(encoding="utf-8"))
    local_obj = {}
    if target_file.is_file():
        try:
            loaded = json.loads(target_file.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                local_obj = loaded
        except ValueError:
            local_obj = {}
    merged = dict(repo_obj)
    for key in IGNORED_SETTINGS_KEYS:
        if key in local_obj:
            merged[key] = local_obj[key]
    text = json.dumps(merged, ensure_ascii=False, indent=2) + "\n"
    atomic_write_bytes(target_file, text.encode("utf-8"))


def write_settings_canonical(src: Path, dest: Path) -> None:
    obj = json.loads(src.read_text(encoding="utf-8"))
    if not isinstance(obj, dict):
        raise ValueError(f"{src} 顶层必须是 JSON 对象")
    for key in IGNORED_SETTINGS_KEYS:
        obj.pop(key, None)
    text = json.dumps(obj, ensure_ascii=False, indent=2) + "\n"
    atomic_write_bytes(dest, text.encode("utf-8"))


def backup_file(src: Path, rel: str, stamp: str) -> Path:
    dest = BACKUP_ROOT / stamp / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dest)
    return dest


def find_secrets(path: Path) -> list[str]:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return []
    return [pat.pattern for pat in SECRET_PATTERNS if pat.search(text)]


def show_diff(rel: str, repo_file: Path | None, target_file: Path) -> None:
    if repo_file is None or not repo_file.is_file():
        print(f"  + {rel} (仓库中不存在，将新增)")
        return
    try:
        old = repo_file.read_text(encoding="utf-8").splitlines()
        new = target_file.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        print(f"  ~ {rel} (二进制或不可读，内容不同)")
        return
    print(f"--- {rel} 差异（repo -> machine）---")
    for line in difflib.unified_diff(old, new, fromfile=f"repo/{rel}", tofile=f"machine/{rel}", lineterm=""):
        print(line)


def cmd_status(args: argparse.Namespace) -> int:
    rows, errors, _ = collect()
    if errors:
        for err in errors:
            print(f"错误：{err}", file=sys.stderr)
        return 1
    if args.json:
        print(
            json.dumps(
                {"agent_dir": str(agent_dir()), "files": rows},
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    print(f"Pi 配置目录: {agent_dir()}")
    for row in rows:
        print(f"  {row['rel']}: {row['status']}")
    hints = {
        "missing": "本机缺少该文件，可运行 apply",
        "repo-newer": "仓库比本机新，可运行 apply",
        "machine-drift": "本机自上次同步后有改动，先 capture 或确认后用 --force 覆盖",
        "conflict": "本机与仓库不一致且无同步记录，先 capture 或确认后用 --force 覆盖",
        "untracked": "本机独有、仓库未收录，可运行 capture 回收",
    }
    for row in rows:
        if row["status"] in hints:
            print(f"  -> {row['rel']}: {hints[row['status']]}")
    return 0


def cmd_apply(args: argparse.Namespace) -> int:
    rows, errors, state = collect()
    if errors:
        for err in errors:
            print(f"错误：{err}", file=sys.stderr)
        return 1

    target_dir = agent_dir()
    blocked = [r for r in rows if r["status"] in {"machine-drift", "conflict"}]
    if blocked and not args.force:
        print("检测到本机配置有未采集的改动，已中止（未写入任何文件）：")
        for row in blocked:
            print(f"  - {row['rel']} ({row['status']})")
        print("请先运行 capture 回收改动，或在确认覆盖后加 --force。")
        return 1

    actionable = [
        r
        for r in rows
        if r["repo"] is not None and r["status"] in {"missing", "repo-newer", "machine-drift", "conflict"}
    ]

    if not args.yes or args.dry_run:
        print(f"Pi 配置目录: {target_dir}")
        for row in rows:
            rel = row["rel"]
            if row["status"] == "synced":
                print(f"  = {rel} (synced，跳过)")
            elif row["status"] == "untracked":
                print(f"  ? {rel} (本机独有，apply 不处理，可 capture)")
            elif row["status"] == "missing":
                print(f"  + {rel} -> {target_dir / rel} (本机不存在，将写入)")
            else:
                extra = "（--force 覆盖本机改动）" if row["status"] in {"machine-drift", "conflict"} else ""
                print(f"  ~ {rel} -> {target_dir / rel} (将备份后覆盖) {extra}")
        print("这是计划模式，未写入任何文件。确认后运行 apply --yes。")
        return 0

    stamp = time.strftime("%Y%m%d-%H%M%S")
    for row in rows:
        rel = row["rel"]
        if row["status"] == "synced":
            state["files"][rel] = {"target_hash": row["repo_hash"], "repo_hash": row["repo_hash"]}
        if row not in actionable:
            continue
        repo_file = Path(row["repo"])
        target_file = target_dir / rel
        if target_file.is_file():
            dest = backup_file(target_file, rel, stamp)
            print(f"  ! 备份 {rel} -> {dest}")
        if rel == "settings.json":
            write_settings_merge(repo_file, target_file)
        else:
            atomic_copy(repo_file, target_file)
        state["files"][rel] = {
            "target_hash": semantic_hash(target_file, rel),
            "repo_hash": semantic_hash(repo_file, rel),
        }
        print(f"  + 写入 {target_file}")
    save_state(state)
    return 0


def cmd_capture(args: argparse.Namespace) -> int:
    rows, errors, state = collect()
    if errors:
        for err in errors:
            print(f"错误：{err}", file=sys.stderr)
        return 1

    to_capture = [r for r in rows if r["target"] is not None and r["status"] != "synced"]
    target_missing = [r for r in rows if r["target"] is None]

    for row in to_capture:
        rel = row["rel"]
        hits = find_secrets(Path(row["target"]))
        if hits:
            print(
                f"错误：{rel} 中检测到疑似密钥（匹配 {len(hits)} 条规则），已中止采集。请先清理相关内容。",
                file=sys.stderr,
            )
            return 1

    if not to_capture:
        for row in rows:
            if row["status"] == "synced":
                state["files"][row["rel"]] = {
                    "target_hash": row["target_hash"],
                    "repo_hash": row["repo_hash"],
                }
        save_state(state)
        print("本机与仓库已一致，无需采集。")
        return 0

    for row in to_capture:
        show_diff(row["rel"], Path(row["repo"]) if row["repo"] else None, Path(row["target"]))

    if not args.yes or args.dry_run:
        print("这是计划模式，仓库未改动。确认后运行 capture --yes。")
        return 0

    for row in to_capture:
        rel = row["rel"]
        target_file = Path(row["target"])
        repo_file = REPO_CONFIG / rel
        if rel == "settings.json":
            write_settings_canonical(target_file, repo_file)
        else:
            atomic_copy(target_file, repo_file)
        state["files"][rel] = {
            "target_hash": semantic_hash(target_file, rel),
            "repo_hash": semantic_hash(repo_file, rel),
        }
        print(f"  + 采集 {rel} -> {repo_file}")
    for row in rows:
        if row["status"] == "synced":
            state["files"][row["rel"]] = {
                "target_hash": row["target_hash"],
                "repo_hash": row["repo_hash"],
            }
    save_state(state)
    if target_missing:
        print("提示：以下文件仅在仓库中存在，本机缺失，capture 不会删除仓库文件：")
        for row in target_missing:
            print(f"  - {row['rel']}")
    return 0


def main() -> int:
    ensure_utf8()
    parser = argparse.ArgumentParser(description="Sync Pi user config between repo and this machine (copy-based).")
    sub = parser.add_subparsers(dest="command", required=True)

    p_status = sub.add_parser("status", help="Show sync status (read-only)")
    p_status.add_argument("--json", action="store_true", help="Output JSON")
    p_status.set_defaults(func=cmd_status)

    p_apply = sub.add_parser("apply", help="Copy repo config to this machine")
    p_apply.add_argument("--yes", action="store_true", help="Actually write")
    p_apply.add_argument("--dry-run", action="store_true", help="Plan only")
    p_apply.add_argument("--force", action="store_true", help="Overwrite machine drift/conflict")
    p_apply.set_defaults(func=cmd_apply)

    p_capture = sub.add_parser("capture", help="Copy this machine's config back to the repo")
    p_capture.add_argument("--yes", action="store_true", help="Actually write")
    p_capture.add_argument("--dry-run", action="store_true", help="Plan only")
    p_capture.set_defaults(func=cmd_capture)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
