#!/usr/bin/env python3
"""setup-pi: copy-based config sync for Pi (no symlinks).

Manages:
- Pi agent config files and trees (settings.json, plugin configs, extensions/,
  skills/, prompts/, themes/, ...)
- Package overlays: user modifications to installed npm packages, stored as
  changed files + pristine/overlay hashes under config/package-overlays/<pkg>/
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
REPO_CONFIG = SKILL_DIR / "config"
OVERLAY_ROOT = REPO_CONFIG / "package-overlays"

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

PKG_SEGMENT = re.compile(r"^[A-Za-z0-9._@+-]+$")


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


def hash_payload(path: Path) -> bytes:
    """Bytes used for hashing: text is normalized to LF, binary is raw.

    Git checkouts with core.autocrlf=true (Windows) rewrite text files to
    CRLF while the machine side stays LF; normalizing makes hashes match
    regardless of checkout line endings. Overlay *_meta.json hashes are
    recorded on LF content, so this keeps them stable cross-platform.
    """
    data = path.read_bytes()
    if b"\x00" in data:
        return data
    return data.replace(b"\r\n", b"\n")


def sha256_file(path: Path) -> str | None:
    if not path.is_file():
        return None
    return hashlib.sha256(hash_payload(path)).hexdigest()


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
    return hashlib.sha256(hash_payload(path)).hexdigest()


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


# ---------------------------------------------------------------------------
# Package overlays (user modifications to installed npm packages)
# ---------------------------------------------------------------------------


def valid_package_name(name: str) -> bool:
    parts = name.split("/")
    if len(parts) == 1:
        return bool(parts[0]) and parts[0] not in {".", ".."} and PKG_SEGMENT.match(parts[0]) is not None
    if len(parts) == 2:
        return (
            parts[0].startswith("@")
            and len(parts[0]) > 1
            and parts[1] not in {"", ".", ".."}
            and PKG_SEGMENT.match(parts[0]) is not None
            and PKG_SEGMENT.match(parts[1]) is not None
        )
    return False


def installed_package_dir(name: str) -> Path:
    return agent_dir() / "npm" / "node_modules" / Path(name)


def read_package_version(pkg_dir: Path) -> str | None:
    pkg_json = pkg_dir / "package.json"
    try:
        data = json.loads(pkg_json.read_text(encoding="utf-8"))
        version = data.get("version")
        return version if isinstance(version, str) else None
    except (OSError, ValueError):
        return None


def iter_package_files(root: Path) -> dict[str, Path]:
    out: dict[str, Path] = {}
    if not root.is_dir():
        return out
    for dirpath, dirnames, filenames in os.walk(root):
        current = Path(dirpath)
        dirnames[:] = [d for d in dirnames if d not in IGNORED_NAMES]
        for filename in filenames:
            if filename in IGNORED_NAMES or filename.endswith(IGNORED_SUFFIXES):
                continue
            path = current / filename
            rel = path.relative_to(root).as_posix()
            out[rel] = path
    return out


def load_overlay_metas() -> list[tuple[Path, dict]]:
    out: list[tuple[Path, dict]] = []
    if not OVERLAY_ROOT.is_dir():
        return out
    for meta_path in sorted(OVERLAY_ROOT.glob("*/_meta.json")):
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ValueError(f"{meta_path} 读取失败: {exc}") from exc
        if not isinstance(meta, dict) or not isinstance(meta.get("name"), str):
            raise ValueError(f"{meta_path} 缺少合法的 name 字段")
        if not isinstance(meta.get("files"), dict):
            raise ValueError(f"{meta_path} 缺少合法的 files 字段")
        out.append((meta_path.parent, meta))
    return out


def overlay_statuses() -> tuple[list[dict], list[str]]:
    rows: list[dict] = []
    errors: list[str] = []
    try:
        metas = load_overlay_metas()
    except ValueError as exc:
        return [], [str(exc)]

    for meta_dir, meta in metas:
        name = meta["name"]
        version = meta.get("version")
        pkg_dir = installed_package_dir(name)
        row = {
            "name": name,
            "version": version,
            "overlay_dir": str(meta_dir),
            "package_dir": str(pkg_dir),
            "entries": [],
        }
        if not pkg_dir.is_dir():
            row["status"] = "package-missing"
            rows.append(row)
            continue

        installed_version = read_package_version(pkg_dir)
        row["installed_version"] = installed_version
        entries = []
        any_drift = False
        any_need = False
        for rel, spec in sorted(meta["files"].items()):
            target = pkg_dir / rel
            th = sha256_file(target)
            base = spec.get("base")
            ov = spec.get("overlay")
            if ov is not None:
                repo_file = meta_dir / "files" / rel
                if not repo_file.is_file():
                    errors.append(f"overlay {name} 缺少文件: {rel}")
                    st = "overlay-missing"
                elif th is None:
                    st = "needs-apply"
                elif th == ov:
                    st = "synced"
                elif base is not None and th == base:
                    st = "needs-apply"
                else:
                    st = "drift"
            else:
                if th is None:
                    st = "synced"
                elif th == base:
                    st = "needs-apply"
                else:
                    st = "drift"
            if st == "drift":
                any_drift = True
            if st == "needs-apply":
                any_need = True
            entries.append(
                {
                    "rel": rel,
                    "status": st,
                    "base": base,
                    "overlay": ov,
                    "target": str(target),
                    "repo": str(meta_dir / "files" / rel) if ov is not None else None,
                }
            )
        row["entries"] = entries
        if installed_version != version:
            row["status"] = "version-mismatch"
        elif any_drift:
            row["status"] = "drift"
        elif any_need:
            row["status"] = "needs-apply"
        else:
            row["status"] = "synced"
        rows.append(row)
    return rows, errors


def run_npm_pack(name: str, version: str, dest: Path) -> Path:
    npm = shutil.which("npm") or shutil.which("npm.cmd")
    if not npm:
        raise RuntimeError("找不到 npm 命令，无法下载上游原始包进行比对")
    args = ["pack", f"{name}@{version}", "--pack-destination", str(dest), "--silent"]
    if os.name == "nt" and npm.lower().endswith((".cmd", ".bat")):
        cmd = [os.environ.get("COMSPEC", "cmd.exe"), "/c", npm, *args]
    else:
        cmd = [npm, *args]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        raise RuntimeError(f"npm pack 失败: {(proc.stderr or proc.stdout).strip()}")
    tgzs = sorted(dest.glob("*.tgz"))
    if not tgzs:
        raise RuntimeError("npm pack 未产生 .tgz 文件")
    return tgzs[0]


def extract_pristine(tgz: Path, dest: Path) -> Path:
    dest.mkdir(parents=True, exist_ok=True)
    resolved_dest = dest.resolve()
    with tarfile.open(tgz, "r:gz") as tf:
        for member in tf.getmembers():
            target = (dest / member.name).resolve()
            if target != resolved_dest and resolved_dest not in target.parents:
                raise RuntimeError(f"tarball 包含不安全路径: {member.name}")
        tf.extractall(dest)
    pkg_root = dest / "package"
    if not pkg_root.is_dir():
        raise RuntimeError("tarball 中缺少 package/ 目录")
    return pkg_root


def write_overlay_meta(meta_dir: Path, meta: dict) -> None:
    meta_dir.mkdir(parents=True, exist_ok=True)
    path = meta_dir / "_meta.json"
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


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


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------


def cmd_status(args: argparse.Namespace) -> int:
    rows, errors, _ = collect()
    overlays, overlay_errors = overlay_statuses()
    errors = errors + overlay_errors
    if errors:
        for err in errors:
            print(f"错误：{err}", file=sys.stderr)
        return 1
    if args.json:
        print(
            json.dumps(
                {"agent_dir": str(agent_dir()), "files": rows, "packages": overlays},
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

    if overlays:
        print("包 overlay（已安装 npm package 的本地改动）:")
        for row in overlays:
            print(f"  {row['name']}@{row.get('installed_version') or '?'} (overlay 版本 {row.get('version')}): {row['status']}")
            if row["status"] in {"needs-apply", "drift"}:
                for entry in row["entries"]:
                    if entry["status"] == "needs-apply":
                        action = "将写入/更新" if entry["overlay"] is not None else "将删除"
                    elif entry["status"] == "drift":
                        action = "已偏离 overlay"
                    else:
                        continue
                    print(f"    {entry['rel']}: {entry['status']} ({action})")
        hints2 = {
            "package-missing": "包未安装；启动 Pi 或运行 pi update --extensions 安装后再 apply",
            "needs-apply": "运行 apply --dry-run / apply --yes 应用 overlay",
            "drift": "包内文件与 overlay 不一致；修改包后运行 capture-package <包名> 刷新 overlay，或确认后用 --force 覆盖",
            "version-mismatch": "已安装版本与 overlay 记录的版本不同；先升级 overlay（capture-package <包名>）或确认后用 --force",
        }
        for row in overlays:
            if row["status"] in hints2:
                print(f"  -> {row['name']}: {hints2[row['status']]}")
    return 0


def cmd_apply(args: argparse.Namespace) -> int:
    rows, errors, state = collect()
    overlays, overlay_errors = overlay_statuses()
    errors = errors + overlay_errors
    if errors:
        for err in errors:
            print(f"错误：{err}", file=sys.stderr)
        return 1

    target_dir = agent_dir()
    blocked = [r for r in rows if r["status"] in {"machine-drift", "conflict"}]
    blocked_pkgs = [p for p in overlays if p["status"] in {"drift", "version-mismatch"}]
    if (blocked or blocked_pkgs) and not args.force:
        print("检测到未采集或版本不匹配的改动，已中止（未写入任何文件）：")
        for row in blocked:
            print(f"  - {row['rel']} ({row['status']})")
        for pkg in blocked_pkgs:
            print(f"  - package {pkg['name']} ({pkg['status']})")
        print("请先运行 capture / capture-package 回收改动，或在确认覆盖后加 --force。")
        return 1

    actionable = [
        r
        for r in rows
        if r["repo"] is not None and r["status"] in {"missing", "repo-newer", "machine-drift", "conflict"}
    ]
    actionable_pkgs = []
    for pkg in overlays:
        if pkg["status"] == "package-missing":
            continue
        entries = [e for e in pkg["entries"] if e["status"] != "synced"]
        if entries:
            actionable_pkgs.append((pkg, entries))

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
        for pkg in overlays:
            name = pkg["name"]
            if pkg["status"] == "package-missing":
                print(f"  ? package {name} (未安装，跳过 overlay；安装后重新 apply)")
            elif pkg["status"] == "synced":
                print(f"  = package {name}@{pkg.get('installed_version')} (synced，跳过)")
            else:
                extra = "（--force）" if pkg["status"] in {"drift", "version-mismatch"} else ""
                print(f"  ~ package {name} (overlay {pkg.get('version')}, 已安装 {pkg.get('installed_version')}) {extra}")
                for entry in pkg["entries"]:
                    if entry["status"] == "synced":
                        continue
                    if entry["overlay"] is not None:
                        if entry["status"] == "needs-apply":
                            print(f"      + {entry['rel']} (写入/恢复 overlay)")
                        else:
                            print(f"      ! {entry['rel']} ({entry['status']})")
                    else:
                        if entry["status"] == "needs-apply":
                            print(f"      - {entry['rel']} (删除，overlay 记录为移除)")
                        else:
                            print(f"      ! {entry['rel']} ({entry['status']})")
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

    for pkg, entries in actionable_pkgs:
        name = pkg["name"]
        for entry in entries:
            rel = entry["rel"]
            target_file = Path(entry["target"])
            backup_rel = f"packages/{name}/{rel}"
            if target_file.is_file():
                dest = backup_file(target_file, backup_rel, stamp)
                print(f"  ! 备份 package {name}/{rel} -> {dest}")
            if entry["overlay"] is None:
                if target_file.is_file():
                    target_file.unlink()
                    print(f"  - 删除 package {name}/{rel}")
            else:
                atomic_copy(Path(entry["repo"]), target_file)
                print(f"  + 写入 package {name}/{rel}")
    return 0


def cmd_capture(args: argparse.Namespace) -> int:
    rows, errors, state = collect()
    overlays, overlay_errors = overlay_statuses()
    errors = errors + overlay_errors
    if errors:
        for err in errors:
            print(f"错误：{err}", file=sys.stderr)
        return 1

    to_capture = [r for r in rows if r["target"] is not None and r["status"] != "synced"]
    target_missing = [r for r in rows if r["target"] is None]

    # Refresh existing overlay files from installed packages (tracked files only;
    # changes to other package files need `capture-package <name>`).
    overlay_updates: list[dict] = []
    for pkg in overlays:
        if pkg["status"] == "package-missing":
            continue
        if pkg.get("installed_version") != pkg.get("version"):
            continue
        for entry in pkg["entries"]:
            if entry["overlay"] is None:
                continue
            target = Path(entry["target"])
            if not target.is_file():
                continue
            th = sha256_file(target)
            if th != entry["overlay"]:
                overlay_updates.append(
                    {
                        "name": pkg["name"],
                        "overlay_dir": pkg["overlay_dir"],
                        "rel": entry["rel"],
                        "target": entry["target"],
                        "repo": entry["repo"],
                        "hash": th,
                    }
                )

    for row in to_capture:
        rel = row["rel"]
        hits = find_secrets(Path(row["target"]))
        if hits:
            print(
                f"错误：{rel} 中检测到疑似密钥（匹配 {len(hits)} 条规则），已中止采集。请先清理相关内容。",
                file=sys.stderr,
            )
            return 1
    for upd in overlay_updates:
        hits = find_secrets(Path(upd["target"]))
        if hits:
            print(
                f"错误：package {upd['name']}/{upd['rel']} 中检测到疑似密钥，已中止采集。请先清理相关内容。",
                file=sys.stderr,
            )
            return 1

    if not to_capture and not overlay_updates:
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
    for upd in overlay_updates:
        print(f"--- package {upd['name']}/{upd['rel']} 差异（overlay -> installed）---")
        show_diff(upd["rel"], Path(upd["repo"]), Path(upd["target"]))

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

    if overlay_updates:
        groups: dict[str, dict] = {}
        for upd in overlay_updates:
            groups.setdefault(upd["overlay_dir"], {})[upd["rel"]] = upd
        for meta_dir_str, updates in groups.items():
            meta_dir = Path(meta_dir_str)
            meta_path = meta_dir / "_meta.json"
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            for rel, upd in updates.items():
                atomic_copy(Path(upd["target"]), meta_dir / "files" / rel)
                meta["files"][rel]["overlay"] = upd["hash"]
                print(f"  + 采集 package {upd['name']}/{rel} -> {meta_dir / 'files' / rel}")
            write_overlay_meta(meta_dir, meta)

    if target_missing:
        print("提示：以下文件仅在仓库中存在，本机缺失，capture 不会删除仓库文件：")
        for row in target_missing:
            print(f"  - {row['rel']}")
    if to_capture or overlay_updates:
        print("提示：如修改了包内其他文件，运行 capture-package <包名> 重新生成 overlay。")
    return 0


def cmd_capture_package(args: argparse.Namespace) -> int:
    name = args.package
    if not valid_package_name(name):
        print(f"错误：非法包名 {name!r}", file=sys.stderr)
        return 1
    pkg_dir = installed_package_dir(name)
    if not pkg_dir.is_dir():
        print(f"错误：未安装包 {name}（目录不存在：{pkg_dir}）", file=sys.stderr)
        return 1
    installed_version = read_package_version(pkg_dir)
    if not installed_version:
        print(f"错误：无法读取 {pkg_dir / 'package.json'} 的版本", file=sys.stderr)
        return 1

    with tempfile.TemporaryDirectory(prefix="setup-pi-pack-") as td:
        tmp = Path(td)
        try:
            tgz = run_npm_pack(name, installed_version, tmp)
            pristine_root = extract_pristine(tgz, tmp / "extract")
        except (RuntimeError, OSError, tarfile.TarError) as exc:
            print(f"错误：{exc}", file=sys.stderr)
            return 1

        base_files = iter_package_files(pristine_root)
        inst_files = iter_package_files(pkg_dir)
        base_hash = {rel: sha256_file(p) for rel, p in base_files.items()}
        inst_hash = {rel: sha256_file(p) for rel, p in inst_files.items()}

        changed: dict[str, dict] = {}
        for rel in sorted(set(base_hash) | set(inst_hash)):
            bh = base_hash.get(rel)
            ih = inst_hash.get(rel)
            if bh == ih:
                continue
            changed[rel] = {"base": bh, "overlay": ih}
            if bh is None:
                print(f"  + 新增 {rel}")
            elif ih is None:
                print(f"  - 删除 {rel}")
            else:
                print(f"  ~ 修改 {rel}")

        if not changed:
            print(f"{name}@{installed_version} 与上游发布包一致，无需 overlay。")
            if args.yes and not args.dry_run:
                existing = OVERLAY_ROOT / name
                if existing.exists():
                    shutil.rmtree(existing)
                    print(f"  已移除旧 overlay: {existing}")
            return 0

        for rel, spec in changed.items():
            if spec["overlay"] is None:
                continue
            hits = find_secrets(pkg_dir / rel)
            if hits:
                print(
                    f"错误：{name}/{rel} 中检测到疑似密钥（匹配 {len(hits)} 条规则），已中止。",
                    file=sys.stderr,
                )
                return 1

        if not args.yes or args.dry_run:
            print(f"这是计划模式，未写入仓库。确认后运行 capture-package {name} --yes。")
            return 0

        meta_dir = OVERLAY_ROOT / name
        if meta_dir.exists():
            shutil.rmtree(meta_dir)
        files_dir = meta_dir / "files"
        files_dir.mkdir(parents=True, exist_ok=True)
        for rel, spec in changed.items():
            if spec["overlay"] is None:
                continue
            dest = files_dir / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(pkg_dir / rel, dest)
        meta = {"name": name, "version": installed_version, "files": changed}
        write_overlay_meta(meta_dir, meta)
        print(f"已写入 {meta_dir}（{len(changed)} 个条目，版本 {installed_version}）")
        print(f"提示：建议在 settings.json 的 packages 中固定版本 npm:{name}@{installed_version}，避免自动升级后 overlay 失配。")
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

    p_capture_pkg = sub.add_parser(
        "capture-package",
        help="Diff an installed npm package against its pristine version and store changed files as an overlay",
    )
    p_capture_pkg.add_argument("package", help="Package name, e.g. pi-open-tui")
    p_capture_pkg.add_argument("--yes", action="store_true", help="Actually write")
    p_capture_pkg.add_argument("--dry-run", action="store_true", help="Plan only")
    p_capture_pkg.set_defaults(func=cmd_capture_package)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
