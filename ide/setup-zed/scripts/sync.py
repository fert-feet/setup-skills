#!/usr/bin/env python3
"""setup-zed: copy-based config sync for Zed (no symlinks)."""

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

# Only these files are managed. Everything else in the Zed dir is untouched.
MANAGED = ["settings.json", "keymap.json"]

SECRET_PATTERNS = [
    re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"sk-[A-Za-z0-9_-]{20,}"),
    re.compile(r"(?i)(?:api[_-]?key|access[_-]?token|secret|password)\s*[:=]\s*[\"'][^\"']{12,}[\"']"),
]


def zed_dir() -> Path:
    if os.name == "nt":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(base) / "Zed"
    return Path.home() / ".config" / "zed"


def state_root() -> Path:
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "setup-skills"
    xdg = os.environ.get("XDG_STATE_HOME")
    return (Path(xdg) if xdg else Path.home() / ".local" / "state") / "setup-skills"


STATE_FILE = state_root() / "state" / "setup-zed.json"
BACKUP_ROOT = state_root() / "backups"


def sha256(path: Path) -> str | None:
    if not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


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


def find_secrets(text: str) -> list[str]:
    hits = []
    for pat in SECRET_PATTERNS:
        if pat.search(text):
            hits.append(pat.pattern)
    return hits


def inspect() -> list[dict]:
    state = load_state()
    target_dir = zed_dir()
    rows = []
    for name in MANAGED:
        repo_file = REPO_CONFIG / name
        target_file = target_dir / name
        repo_hash = sha256(repo_file)
        target_hash = sha256(target_file)
        last = state["files"].get(name, {})
        if repo_hash is None:
            status = "repo-missing"
        elif target_hash is None:
            status = "missing"
        elif target_hash == repo_hash:
            status = "synced"
        elif last.get("target_hash") == target_hash and last.get("repo_hash") != repo_hash:
            status = "repo-newer"
        elif last:
            status = "machine-drift"
        else:
            status = "conflict"
        rows.append(
            {
                "file": name,
                "status": status,
                "repo": str(repo_file),
                "target": str(target_file),
                "repo_hash": repo_hash,
                "target_hash": target_hash,
                "last": last,
            }
        )
    return rows


def ensure_utf8() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def cmd_status(args: argparse.Namespace) -> int:
    rows = inspect()
    if args.json:
        print(json.dumps({"target_dir": str(zed_dir()), "files": rows}, ensure_ascii=False, indent=2))
        return 0
    print(f"Zed 配置目录: {zed_dir()}")
    for row in rows:
        print(f"  {row['file']}: {row['status']}")
    hints = {
        "missing": "本机缺少该文件，可运行 apply",
        "repo-newer": "仓库比本机新，可运行 apply",
        "machine-drift": "本机自上次同步后有改动，先 capture 或确认后用 --force 覆盖",
        "conflict": "本机与仓库不一致且无同步记录，先 capture 或确认后用 --force 覆盖",
        "repo-missing": "仓库中缺少该文件，检查仓库是否完整",
    }
    for row in rows:
        if row["status"] in hints:
            print(f"  -> {row['file']}: {hints[row['status']]}")
    return 0


def backup_file(src: Path, name: str, stamp: str) -> Path:
    dest = BACKUP_ROOT / stamp / name
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dest)
    return dest


def atomic_copy(src: Path, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".setup-tmp")
    shutil.copyfile(src, tmp)
    os.replace(tmp, dest)


def show_diff(name: str, repo_file: Path, target_file: Path) -> None:
    old = repo_file.read_text(encoding="utf-8", errors="replace").splitlines()
    new = target_file.read_text(encoding="utf-8", errors="replace").splitlines()
    for line in difflib.unified_diff(old, new, fromfile=f"repo/{name}", tofile=f"machine/{name}", lineterm=""):
        print(line)


def cmd_apply(args: argparse.Namespace) -> int:
    rows = inspect()
    target_dir = zed_dir()
    if any(r["status"] == "repo-missing" for r in rows):
        print("错误：仓库 config/ 缺少纳管文件，中止。", file=sys.stderr)
        return 1

    blocked = [r for r in rows if r["status"] in {"machine-drift", "conflict"}]
    if blocked and not args.force:
        print("检测到本机配置有未采集的改动，已中止（未写入任何文件）：")
        for r in blocked:
            print(f"  - {r['file']} ({r['status']})")
        print("请先运行 capture 回收改动，或在确认覆盖后加 --force。")
        return 1

    if not args.yes or args.dry_run:
        print(f"Zed 配置目录: {target_dir}")
        for r in rows:
            if r["status"] == "synced":
                print(f"  = {r['file']} (synced，跳过)")
            elif r["status"] == "missing":
                print(f"  + {r['file']} -> {r['target']} (本机不存在，将写入)")
            else:
                extra = "（--force 覆盖本机改动）" if r["status"] in {"machine-drift", "conflict"} else ""
                print(f"  ~ {r['file']} -> {r['target']} (将备份后覆盖) {extra}")
        print("这是计划模式，未写入任何文件。确认后运行 apply --yes。")
        return 0

    stamp = time.strftime("%Y%m%d-%H%M%S")
    state = load_state()
    for r in rows:
        name = r["file"]
        repo_file = REPO_CONFIG / name
        target_file = target_dir / name
        if r["status"] == "synced":
            state["files"][name] = {"target_hash": r["repo_hash"], "repo_hash": r["repo_hash"]}
            print(f"  = {name} (已同步)")
            continue
        if target_file.is_file():
            dest = backup_file(target_file, name, stamp)
            print(f"  ! 备份 {name} -> {dest}")
        atomic_copy(repo_file, target_file)
        state["files"][name] = {"target_hash": sha256(target_file), "repo_hash": sha256(repo_file)}
        print(f"  + 写入 {target_file}")
    save_state(state)
    return 0


def cmd_capture(args: argparse.Namespace) -> int:
    rows = inspect()
    target_dir = zed_dir()
    if any(r["target_hash"] is None for r in rows):
        missing = ", ".join(r["file"] for r in rows if r["target_hash"] is None)
        print(f"错误：本机缺少文件 ({missing})，无法采集。", file=sys.stderr)
        return 1

    differing = [r for r in rows if r["status"] != "synced"]
    for r in differing:
        name = r["file"]
        target_file = Path(r["target"])
        hits = find_secrets(target_file.read_text(encoding="utf-8", errors="replace"))
        if hits:
            print(f"错误：{name} 中检测到疑似密钥，已中止采集。请先清理相关内容。", file=sys.stderr)
            return 1

    if not differing:
        state = load_state()
        for r in rows:
            state["files"][r["file"]] = {"target_hash": r["target_hash"], "repo_hash": r["repo_hash"]}
        save_state(state)
        print("本机与仓库已一致，无需采集。")
        return 0

    for r in differing:
        name = r["file"]
        print(f"--- {name} 差异（repo -> machine）---")
        show_diff(name, REPO_CONFIG / name, Path(r["target"]))

    if not args.yes or args.dry_run:
        print("这是计划模式，仓库未改动。确认后运行 capture --yes。")
        return 0

    state = load_state()
    for r in differing:
        name = r["file"]
        target_file = Path(r["target"])
        atomic_copy(target_file, REPO_CONFIG / name)
        state["files"][name] = {"target_hash": sha256(target_file), "repo_hash": sha256(REPO_CONFIG / name)}
        print(f"  + 采集 {name} -> {REPO_CONFIG / name}")
    for r in rows:
        if r["status"] == "synced":
            state["files"][r["file"]] = {"target_hash": r["target_hash"], "repo_hash": r["repo_hash"]}
    save_state(state)
    return 0


def main() -> int:
    ensure_utf8()
    parser = argparse.ArgumentParser(description="Sync Zed config between repo and this machine (copy-based).")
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
