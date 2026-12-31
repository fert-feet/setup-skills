#!/usr/bin/env python3
"""setup-agent-skills: copy-based sync for global agent skills (~/.agents/skills).

Managed (self-authored) skills live under config/skills/ and are synced file by
file both ways. Third-party skills are listed in config/third-party.json by
name/source/content hashes only; their content is never copied into the repo,
status reports whether they still match the recorded hashes, and capture
refreshes those hashes.
"""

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
REPO_SKILLS = REPO_CONFIG / "skills"
THIRD_PARTY_FILE = REPO_CONFIG / "third-party.json"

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


def skills_dir() -> Path:
    env = os.environ.get("AGENTS_SKILLS_DIR")
    if env:
        return Path(os.path.expanduser(env))
    return Path.home() / ".agents" / "skills"


def state_root() -> Path:
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "setup-skills"
    xdg = os.environ.get("XDG_STATE_HOME")
    return (Path(xdg) if xdg else Path.home() / ".local" / "state") / "setup-skills"


STATE_FILE = state_root() / "state" / "setup-agent-skills.json"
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


def hash_payload(path: Path) -> bytes:
    """Bytes used for hashing: text is normalized to LF, binary is raw.

    Keeps hashes stable across git checkouts with core.autocrlf=true (CRLF)
    and LF machine files.
    """
    data = path.read_bytes()
    if b"\x00" in data:
        return data
    return data.replace(b"\r\n", b"\n")


def sha256_file(path: Path) -> str | None:
    if not path.is_file():
        return None
    return hashlib.sha256(hash_payload(path)).hexdigest()


def load_third_party() -> dict:
    if not THIRD_PARTY_FILE.is_file():
        return {"skills": {}}
    try:
        data = json.loads(THIRD_PARTY_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"{THIRD_PARTY_FILE} 读取失败: {exc}") from exc
    skills = data.get("skills")
    if not isinstance(skills, dict):
        raise ValueError(f"{THIRD_PARTY_FILE} 缺少合法的 skills 字段")
    for name, entry in skills.items():
        if not isinstance(entry, dict) or not isinstance(entry.get("files"), dict):
            raise ValueError(f"{THIRD_PARTY_FILE} 中 {name} 缺少合法的 files 字段")
    return data


def walk_tree(root: Path, skip_names: set[str], skip_managed: bool) -> dict[str, Path]:
    """Map relpath -> Path for files under <root>/<skill>/... ."""
    out: dict[str, Path] = {}
    if not root.is_dir():
        return out
    for dirpath, dirnames, filenames in os.walk(root):
        current = Path(dirpath)
        keep = []
        for dirname in dirnames:
            if dirname in IGNORED_NAMES:
                continue
            top = (current / dirname).relative_to(root).parts[0]
            if top in skip_names:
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
            top = path.relative_to(root).parts[0]
            if top in skip_names:
                continue
            out[path.relative_to(root).as_posix()] = path
    return out


def collect() -> tuple[list[dict], list[str], dict, dict]:
    target_root = skills_dir()
    third = load_third_party()
    skip_names = set(third["skills"])

    repo_map = walk_tree(REPO_SKILLS, skip_names=set(), skip_managed=False)
    target_map = walk_tree(target_root, skip_names=skip_names, skip_managed=True)

    state = load_state()
    errors: list[str] = []
    rows: list[dict] = []
    for rel in sorted(set(repo_map) | set(target_map)):
        rp = repo_map.get(rel)
        tp = target_map.get(rel)
        rh = sha256_file(rp) if rp is not None else None
        th = sha256_file(tp) if tp is not None else None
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
    return rows, errors, state, third


def third_party_status() -> list[dict]:
    third = load_third_party()
    rows: list[dict] = []
    for name, entry in sorted(third["skills"].items()):
        root = skills_dir() / name
        recorded = entry["files"]
        row = {
            "name": name,
            "source": entry.get("source"),
            "target": str(root),
            "recorded_files": len(recorded),
        }
        if not root.is_dir():
            row["status"] = "missing"
            rows.append(row)
            continue
        local: dict[str, str] = {}
        for dirpath, dirnames, filenames in os.walk(root):
            current = Path(dirpath)
            dirnames[:] = [d for d in dirnames if d not in IGNORED_NAMES]
            for filename in filenames:
                if filename in IGNORED_NAMES or filename.endswith(IGNORED_SUFFIXES):
                    continue
                if filename.endswith(MANAGED_MARKER):
                    continue
                path = current / filename
                local[path.relative_to(root).as_posix()] = sha256_file(path)
        added = sorted(set(local) - set(recorded))
        removed = sorted(set(recorded) - set(local))
        modified = sorted(k for k in set(local) & set(recorded) if local[k] != recorded[k])
        row["added"] = added
        row["removed"] = removed
        row["modified"] = modified
        row["status"] = "unchanged" if not (added or removed or modified) else "changed"
        rows.append(row)
    return rows


def atomic_write_bytes(dest: Path, data: bytes) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".setup-tmp")
    tmp.write_bytes(data)
    os.replace(tmp, dest)


def atomic_copy(src: Path, dest: Path) -> None:
    atomic_write_bytes(dest, src.read_bytes())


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


def current_manifest_files(name: str) -> dict[str, str] | None:
    root = skills_dir() / name
    if not root.is_dir():
        return None
    out: dict[str, str] = {}
    for dirpath, dirnames, filenames in os.walk(root):
        current = Path(dirpath)
        dirnames[:] = [d for d in dirnames if d not in IGNORED_NAMES]
        for filename in filenames:
            if filename in IGNORED_NAMES or filename.endswith(IGNORED_SUFFIXES):
                continue
            if filename.endswith(MANAGED_MARKER):
                continue
            path = current / filename
            out[path.relative_to(root).as_posix()] = sha256_file(path)
    return out


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------


def cmd_status(args: argparse.Namespace) -> int:
    rows, errors, _, _ = collect()
    if errors:
        for err in errors:
            print(f"错误：{err}", file=sys.stderr)
        return 1
    third_rows = third_party_status()
    if args.json:
        print(
            json.dumps(
                {"skills_dir": str(skills_dir()), "files": rows, "third_party": third_rows},
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    print(f"全局 skills 目录: {skills_dir()}")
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

    if third_rows:
        print("第三方 skill（只记录来源与哈希，不存正文）:")
        for row in third_rows:
            print(f"  {row['name']} ({row.get('source') or '?'}): {row['status']}")
            if row["status"] == "changed":
                if row["modified"]:
                    print(f"    修改 {len(row['modified'])}: {', '.join(row['modified'][:5])}{' ...' if len(row['modified']) > 5 else ''}")
                if row["added"]:
                    print(f"    新增 {len(row['added'])}: {', '.join(row['added'][:5])}{' ...' if len(row['added']) > 5 else ''}")
                if row["removed"]:
                    print(f"    删除 {len(row['removed'])}: {', '.join(row['removed'][:5])}{' ...' if len(row['removed']) > 5 else ''}")
        for row in third_rows:
            if row["status"] == "changed":
                print(f"  -> {row['name']}: 本机内容与清单哈希不一致；确认后运行 capture 刷新哈希，或重新从上游安装")
            elif row["status"] == "missing":
                print(f"  -> {row['name']}: 本机未安装该第三方 skill")
    return 0


def cmd_apply(args: argparse.Namespace) -> int:
    rows, errors, state, _ = collect()
    if errors:
        for err in errors:
            print(f"错误：{err}", file=sys.stderr)
        return 1

    target_dir = skills_dir()
    blocked = [r for r in rows if r["status"] in {"machine-drift", "conflict"}]
    if blocked and not args.force:
        print("检测到未采集的改动，已中止（未写入任何文件）：")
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
        print(f"全局 skills 目录: {target_dir}")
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
    for row in actionable:
        rel = row["rel"]
        repo_file = Path(row["repo"])
        target_file = target_dir / rel
        if target_file.is_file():
            dest = backup_file(target_file, rel, stamp)
            print(f"  ! 备份 {rel} -> {dest}")
        atomic_copy(repo_file, target_file)
        state["files"][rel] = {
            "target_hash": sha256_file(target_file),
            "repo_hash": sha256_file(repo_file),
        }
        print(f"  + 写入 {target_file}")
    save_state(state)
    return 0


def cmd_capture(args: argparse.Namespace) -> int:
    rows, errors, state, third = collect()
    if errors:
        for err in errors:
            print(f"错误：{err}", file=sys.stderr)
        return 1

    to_capture = [r for r in rows if r["target"] is not None and r["status"] != "synced"]
    target_missing = [r for r in rows if r["target"] is None]

    third_rows = third_party_status()
    third_updates: list[dict] = []
    for row in third_rows:
        if row["status"] != "changed":
            continue
        files = current_manifest_files(row["name"])
        if files is not None:
            third_updates.append({"name": row["name"], "files": files, "row": row})

    for row in to_capture:
        hits = find_secrets(Path(row["target"]))
        if hits:
            print(
                f"错误：{row['rel']} 中检测到疑似密钥（匹配 {len(hits)} 条规则），已中止采集。请先清理相关内容。",
                file=sys.stderr,
            )
            return 1

    if not to_capture and not third_updates:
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
    for upd in third_updates:
        r = upd["row"]
        print(f"--- 第三方 {upd['name']} 哈希清单变化（只刷新哈希，不拷贝正文）---")
        for rel in r["modified"]:
            print(f"  ~ {rel}")
        for rel in r["added"]:
            print(f"  + {rel}")
        for rel in r["removed"]:
            print(f"  - {rel}")

    if not args.yes or args.dry_run:
        print("这是计划模式，仓库未改动。确认后运行 capture --yes。")
        return 0

    for row in to_capture:
        rel = row["rel"]
        target_file = Path(row["target"])
        repo_file = REPO_SKILLS / rel
        atomic_copy(target_file, repo_file)
        state["files"][rel] = {
            "target_hash": sha256_file(target_file),
            "repo_hash": sha256_file(repo_file),
        }
        print(f"  + 采集 {rel} -> {repo_file}")
    for row in rows:
        if row["status"] == "synced":
            state["files"][row["rel"]] = {
                "target_hash": row["target_hash"],
                "repo_hash": row["repo_hash"],
            }
    save_state(state)

    if third_updates:
        for upd in third_updates:
            third["skills"][upd["name"]]["files"] = upd["files"]
        text = json.dumps(third, ensure_ascii=False, indent=2) + "\n"
        atomic_write_bytes(THIRD_PARTY_FILE, text.encode("utf-8"))
        for upd in third_updates:
            print(f"  + 刷新第三方哈希清单 {upd['name']} -> {THIRD_PARTY_FILE}")

    if target_missing:
        print("提示：以下文件仅在仓库中存在，本机缺失，capture 不会删除仓库文件：")
        for row in target_missing:
            print(f"  - {row['rel']}")
    return 0


def main() -> int:
    ensure_utf8()
    parser = argparse.ArgumentParser(
        description="Sync global agent skills (~/.agents/skills) between repo and this machine (copy-based)."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_status = sub.add_parser("status", help="Show sync status (read-only)")
    p_status.add_argument("--json", action="store_true", help="Output JSON")
    p_status.set_defaults(func=cmd_status)

    p_apply = sub.add_parser("apply", help="Copy repo skills to this machine")
    p_apply.add_argument("--yes", action="store_true", help="Actually write")
    p_apply.add_argument("--dry-run", action="store_true", help="Plan only")
    p_apply.add_argument("--force", action="store_true", help="Overwrite machine drift/conflict")
    p_apply.set_defaults(func=cmd_apply)

    p_capture = sub.add_parser("capture", help="Copy this machine's skills back to the repo")
    p_capture.add_argument("--yes", action="store_true", help="Actually write")
    p_capture.add_argument("--dry-run", action="store_true", help="Plan only")
    p_capture.set_defaults(func=cmd_capture)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
