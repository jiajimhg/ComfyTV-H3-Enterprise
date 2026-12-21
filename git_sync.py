"""
ComfyTV-H3-Enterprise 双机 / Colab 同步助手（由两个 .bat 调用）

  python git_sync.py pull           从 GitHub 拉取最新版定制插件
  python git_sync.py push           先合并远端更新，再提交并推送本机改动
  python git_sync.py upstream       拉取原作者 jtydhr88/ComfyTV 纯净最新版并按开关写入补丁
  python git_sync.py apply-patches  离线重置 ComfyTV 为当前原版并按开关重新写入补丁
  python git_sync.py comfyui        安全升级本机 ComfyUI 官方本体与前端包（保护 CUDA / 插件 / 模型）

设计要点：
- ComfyTV/js 是 npm 编译产物，两台电脑各自编译必然内容不同。遇到冲突一律以远端为准，
  若本机还有未推送的前端源码改动，则合并后自动重新编译，绝不留下冲突标记。
- 真正的源码冲突（src / Python / 工作流 等）会中止并明确列出文件，绝不假装成功。
- 网络操作依次尝试：直连（含 TUN 模式）-> 自动探测系统代理及 10808 / 7890 / 7897 / 10809（同时兼容 HTTPS 与 SSH）。
"""

from __future__ import annotations

import os
import re
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent
TV_DIR_REL = "ComfyUI/custom_nodes/ComfyTV"
JS_REL = f"{TV_DIR_REL}/js"
SRC_RELS = [
    f"{TV_DIR_REL}/src",
    f"{TV_DIR_REL}/locales",
    f"{TV_DIR_REL}/package.json",
    f"{TV_DIR_REL}/package-lock.json",
    f"{TV_DIR_REL}/vite.config.mts",
    f"{TV_DIR_REL}/tsconfig.json",
]
BRANCH = "main"
DEFAULT_NAME = "jiajimhg"
DEFAULT_EMAIL = "jiajimhg@users.noreply.github.com"

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


class SyncError(Exception):
    pass


def _find_git() -> str:
    found = shutil.which("git")
    if found:
        return found
    for cand in (
        r"C:\Program Files\Git\cmd\git.exe",
        r"C:\Program Files (x86)\Git\cmd\git.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Programs\Git\cmd\git.exe"),
        os.path.expandvars(r"%LOCALAPPDATA%\Programs\WorkBuddy\resources\vendor\PortableGit\cmd\git.exe"),
    ):
        if os.path.isfile(cand):
            return cand
    raise SyncError("未找到 git，请先安装 Git for Windows（https://git-scm.com/download/win）。")


GIT = _find_git()


_NOEDIT_ENV = dict(os.environ, GIT_EDITOR="true", GIT_SEQUENCE_EDITOR="true", GIT_MERGE_AUTOEDIT="no")


def git(*args: str, check: bool = True, capture: bool = True, env: dict | None = None) -> subprocess.CompletedProcess:
    proc = subprocess.run(
        [GIT, "-C", str(ROOT), *args],
        env=env or _NOEDIT_ENV,
        capture_output=capture,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if check and proc.returncode != 0:
        msg = (proc.stderr or proc.stdout or "").strip() if capture else ""
        raise SyncError(f"git {' '.join(args)} 失败：{msg}")
    return proc


def out(*args: str) -> str:
    return git(*args).stdout.strip()


def lines(*args: str) -> list[str]:
    return [x for x in git(*args, check=False).stdout.splitlines() if x.strip()]


def _restore_win_console() -> None:
    """Restore Windows console ENABLE_PROCESSED_OUTPUT after git/ssh/npm subprocesses
    so subsequent newlines never render as '♪○'."""
    if os.name != "nt":
        return
    try:
        import ctypes

        k32 = ctypes.windll.kernel32
        for handle_id in (-11, -12):  # STD_OUTPUT_HANDLE, STD_ERROR_HANDLE
            h = k32.GetStdHandle(handle_id)
            mode = ctypes.c_uint32()
            if h and k32.GetConsoleMode(h, ctypes.byref(mode)):
                k32.SetConsoleMode(h, mode.value | 0x0001 | 0x0002 | 0x0004)
    except Exception:
        pass


def _is_port_open(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.6)
        return sock.connect_ex((host, port)) == 0


def _win_system_proxy() -> str | None:
    """Detect enabled Windows system proxy (if pointing to a listening endpoint)."""
    if os.name != "nt":
        return None
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Internet Settings",
        ) as key:
            enabled, _ = winreg.QueryValueEx(key, "ProxyEnable")
            if not enabled:
                return None
            server, _ = winreg.QueryValueEx(key, "ProxyServer")
    except Exception:
        return None

    raw = str(server or "").strip()
    if not raw:
        return None

    picked = raw
    scheme = "http"
    if "=" in raw:
        mapping: dict[str, str] = {}
        for part in raw.split(";"):
            if "=" in part:
                k, v = part.split("=", 1)
                mapping[k.strip().lower()] = v.strip()
        if "socks" in mapping:
            picked = mapping["socks"]
            scheme = "socks5h"
        elif "https" in mapping:
            picked = mapping["https"]
        elif "http" in mapping:
            picked = mapping["http"]
        else:
            return None

    url = picked if "://" in picked else f"{scheme}://{picked}"
    parsed = urlparse(url)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port
    if not port or not _is_port_open(host, port):
        return None
    out_scheme = "socks5h" if parsed.scheme.startswith("socks") else "http"
    return f"{out_scheme}://{host}:{port}"


def _active_git_proxies() -> list[str | None]:
    """Return [None] (direct / TUN) plus only currently-listening local proxy endpoints."""
    result: list[str | None] = [None]
    seen_endpoints: set[tuple[str, int]] = set()

    sys_proxy = _win_system_proxy()
    if sys_proxy:
        p = urlparse(sys_proxy)
        if p.hostname and p.port:
            seen_endpoints.add((p.hostname, p.port))
            result.append(sys_proxy)

    candidates = [
        ("socks5h://127.0.0.1:10808", "127.0.0.1", 10808),
        ("socks5h://127.0.0.1:7890", "127.0.0.1", 7890),
        ("socks5h://127.0.0.1:7897", "127.0.0.1", 7897),
        ("http://127.0.0.1:10809", "127.0.0.1", 10809),
    ]
    for proxy_url, host, port in candidates:
        if (host, port) in seen_endpoints:
            continue
        if _is_port_open(host, port):
            seen_endpoints.add((host, port))
            result.append(proxy_url)
    return result


def _find_git_connect() -> str | None:
    """Locate Git for Windows' connect.exe for SSH proxy tunneling."""
    cands: list[str] = []
    try:
        git_root = Path(GIT).resolve().parent.parent
        cands.extend([
            str(git_root / "mingw64" / "bin" / "connect.exe"),
            str(git_root / "usr" / "bin" / "connect.exe"),
        ])
    except Exception:
        pass
    cands.extend([
        r"C:\Program Files\Git\mingw64\bin\connect.exe",
        r"C:\Program Files (x86)\Git\mingw64\bin\connect.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Programs\Git\mingw64\bin\connect.exe"),
    ])
    for cand in cands:
        if os.path.isfile(cand):
            return cand.replace("\\", "/")
    found = shutil.which("connect")
    return found.replace("\\", "/") if found else None


def _strip_ssh_proxy_command(ssh_cmd: str) -> str:
    """Remove any hardcoded -o ProxyCommand=... from core.sshCommand."""
    return re.sub(
        r"""(?:^|\s)-o\s*(?:"ProxyCommand=[^"]*"|'ProxyCommand=[^']*'|ProxyCommand=(?:"[^"]*"|'[^']*'|\S+))""",
        "",
        ssh_cmd,
    ).strip()


def _is_ssh_git_op(args: tuple[str, ...]) -> bool:
    for arg in args:
        if arg.startswith(("ssh://", "git@")):
            return True
        if arg.startswith(("http://", "https://")):
            return False
    origin_url = git("config", "--get", "remote.origin.url", check=False).stdout.strip()
    return origin_url.startswith(("ssh://", "git@"))


def _build_ssh_override(proxy: str | None) -> list[str]:
    base_ssh = git("config", "--get", "core.sshCommand", check=False).stdout.strip()
    clean = _strip_ssh_proxy_command(base_ssh) if base_ssh else "ssh"
    if "connecttimeout" not in clean.lower():
        clean = f"{clean} -o ConnectTimeout=15"
    if not proxy:
        return ["-c", f"core.sshCommand={clean} -o ProxyCommand=none"]
    connect_exe = _find_git_connect()
    if not connect_exe:
        return ["-c", f"core.sshCommand={clean}"]
    parsed = urlparse(proxy)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port
    if not port:
        return ["-c", f"core.sshCommand={clean}"]
    flag = "-S" if parsed.scheme.startswith("socks") else "-H"
    return [
        "-c",
        f"core.sshCommand={clean} -o ProxyCommand=\"'{connect_exe}' {flag} {host}:{port} %h %p\"",
    ]


def net_git(*args: str) -> None:
    """Run a network git command, trying direct/TUN first then active local proxies (HTTP + SSH)."""
    proxies = _active_git_proxies()
    use_ssh = _is_ssh_git_op(args)
    for proxy in proxies:
        cfg = ["-c", f"http.https://github.com.proxy={proxy or ''}"]
        if use_ssh:
            cfg.extend(_build_ssh_override(proxy))
        label = "直连（含 TUN）" if not proxy else f"代理 {proxy.rsplit(':', 1)[-1]}"
        print(f"   → {label}：git {' '.join(args)}")
        proc = subprocess.run([GIT, "-C", str(ROOT), *cfg, *args])
        _restore_win_console()
        if proc.returncode == 0:
            return
    detected = [p.rsplit(":", 1)[-1] for p in proxies if p]
    if detected:
        detail = f"直连与已检测到的本地代理（{' / '.join(detected)}）均不可用"
    else:
        detail = "直连失败，且未检测到本地代理端口（10808 / 7890 / 7897 / 10809）在监听"
    raise SyncError(f"连接 GitHub 失败：{detail}，请确认代理或 TUN 模式已开启后重试。")


def ensure_repo() -> None:
    if not (ROOT / ".git").is_dir():
        raise SyncError("当前目录还不是 Git 仓库，请先打开「维护工具箱.bat」选择 [5] 首次绑定 GitHub 仓库。")
    git("config", "core.quotepath", "false", check=False)
    if not git("config", "user.name", check=False).stdout.strip():
        git("config", "user.name", DEFAULT_NAME)
    if not git("config", "user.email", check=False).stdout.strip():
        git("config", "user.email", DEFAULT_EMAIL)
    if (ROOT / ".git" / "rebase-merge").exists() or (ROOT / ".git" / "rebase-apply").exists():
        raise SyncError(
            "检测到上一次合并没有完成（rebase 进行中）。请在本目录打开命令行运行 "
            "`git rebase --abort` 后再重试，或把情况发给 AI 助手处理。"
        )


def is_js(path: str) -> bool:
    return path.replace("\\", "/").startswith(JS_REL + "/") or path.replace("\\", "/") == JS_REL


def src_dirty_uncommitted() -> bool:
    return bool(lines("status", "--porcelain", "--", *SRC_RELS))


def src_in_unpushed_commits() -> bool:
    return bool(lines("diff", "--name-only", f"origin/{BRANCH}...HEAD", "--", *SRC_RELS))


def discard_local_js() -> None:
    git("checkout", "--", JS_REL, check=False)
    git("clean", "-fdq", "--", JS_REL, check=False)


def build_frontend() -> None:
    tv_dir = ROOT / TV_DIR_REL
    if os.environ.get("GIT_SYNC_TEST_BUILD") == "1":  # 仅供自动化测试
        (tv_dir / "js").mkdir(parents=True, exist_ok=True)
        (tv_dir / "js" / "main.js").write_text("built:" + str(time.time()), encoding="utf-8")
        print("✅ [test] fake build")
        return
    npm = shutil.which("npm.cmd") or shutil.which("npm")
    if not npm:
        raise SyncError(
            "前端源码有改动需要重新编译 js/，但本机没有安装 Node.js（npm）。"
            "请安装 Node.js LTS（https://nodejs.org）后重试。"
        )
    print("🔧 正在编译 ComfyTV 前端（npm run build）...")
    if not (tv_dir / "node_modules").is_dir():
        if subprocess.run([npm, "install"], cwd=tv_dir).returncode != 0:
            raise SyncError("npm install 失败，请查看上方报错。")
    # 清理旧的带 hash 编译产物，防止每次重编后旧 .mjs 残留在 js/assets/ 并被提交进仓库
    assets_dir = tv_dir / "js" / "assets"
    if assets_dir.is_dir():
        _rmtree_force(assets_dir)
    if subprocess.run([npm, "run", "build"], cwd=tv_dir).returncode != 0:
        _restore_win_console()
        raise SyncError("前端编译失败，已中止。请修复上方 TypeScript 报错后重试。")
    _restore_win_console()
    print("✅ 前端 js/ 已重新编译。")


def rebase_onto_remote() -> bool:
    """Rebase local commits (and autostash uncommitted changes) onto origin/main.

    Returns True when ComfyTV/js had to be taken from the remote side (rebuild needed).
    """
    took_remote_js = False
    proc = git("rebase", "--rebase-merges", "--autostash", f"origin/{BRANCH}", check=False)
    combined = (proc.stdout or "") + (proc.stderr or "")
    for _ in range(50):
        if proc.returncode == 0:
            break
        conflicted = lines("diff", "--name-only", "--diff-filter=U")
        if not conflicted:
            git("rebase", "--abort", check=False)
            raise SyncError(f"合并远端更新失败：{combined.strip()[-600:]}")
        non_js = [p for p in conflicted if not is_js(p)]
        if non_js:
            git("rebase", "--abort", check=False)
            raise SyncError(
                "两台电脑改了同一份源码的同一处，需要人工决定保留哪边，已撤回本次合并（本机改动完好无损）：\n   "
                + "\n   ".join(non_js)
            )
        # 编译产物冲突：rebase 中 HEAD (--ours) 是远端上游版本；正确处理新增/修改与删除冲突
        to_checkout: list[str] = []
        to_remove: list[str] = []
        for path in conflicted:
            in_ours = git("cat-file", "-e", f"HEAD:{path}", check=False).returncode == 0
            if in_ours:
                to_checkout.append(path)
            else:
                to_remove.append(path)
        if to_checkout:
            git("checkout", "--ours", "--", *to_checkout, check=False)
            git("add", "--", *to_checkout)
        if to_remove:
            git("rm", "-f", "-q", "--ignore-unmatch", "--", *to_remove, check=False)
        took_remote_js = True
        proc = git("rebase", "--continue", check=False)
        combined = (proc.stdout or "") + (proc.stderr or "")
        low = combined.lower()
        if proc.returncode != 0 and (
            "nothing to commit" in low or "nothing left to stage" in low or "no changes" in low
        ):
            proc = git("rebase", "--skip", check=False)
            combined = (proc.stdout or "") + (proc.stderr or "")
    else:
        git("rebase", "--abort", check=False)
        raise SyncError("合并循环次数过多，已撤回。")

    if "autostash" in combined.lower() and "conflict" in combined.lower():
        conflicted = lines("diff", "--name-only", "--diff-filter=U")
        raise SyncError(
            "远端已合并，但恢复本机未提交改动时有冲突。本机改动已安全保存在 git stash 中，"
            "冲突文件：\n   " + ("\n   ".join(conflicted) or "（见上方提示）")
        )
    return took_remote_js


def sync_from_remote() -> tuple[int, bool]:
    """Fetch + rebase. Returns (commits_pulled, needs_rebuild)."""
    print("📡 正在检查 GitHub 上的最新版本...")
    net_git("fetch", "origin", BRANCH, "--progress")
    # Also keep upstream-comfytv vendor ref synced silently (fast-forward only, never rewind local ahead commits)
    try:
        net_git("fetch", "origin", f"+{VENDOR_BRANCH}:refs/remotes/origin/{VENDOR_BRANCH}")
        origin_vendor = git("rev-parse", "--verify", "-q", f"origin/{VENDOR_BRANCH}", check=False).stdout.strip()
        if origin_vendor:
            local_vendor = git("rev-parse", "--verify", "-q", VENDOR_BRANCH, check=False).stdout.strip()
            if not local_vendor:
                git("branch", "-f", VENDOR_BRANCH, origin_vendor, check=False)
            elif local_vendor != origin_vendor:
                if git("merge-base", "--is-ancestor", local_vendor, origin_vendor, check=False).returncode == 0:
                    git("branch", "-f", VENDOR_BRANCH, origin_vendor, check=False)
    except SyncError:
        pass
    behind = int(out("rev-list", "--count", f"HEAD..origin/{BRANCH}") or 0)
    if behind == 0:
        print("✅ 远端没有新提交。")
        return 0, False

    local_src = src_dirty_uncommitted() or src_in_unpushed_commits()
    print(f"⬇️  远端有 {behind} 个新提交，正在合并...")
    # js/ 可再生成：先丢弃本机未提交的编译产物，避免与远端编译结果冲突
    discard_local_js()
    took_remote_js = rebase_onto_remote()
    needs_rebuild = local_src or took_remote_js
    print(f"✅ 已合并远端 {behind} 个新提交。")
    return behind, needs_rebuild


def cmd_pull() -> None:
    ensure_repo()
    pulled, needs_rebuild = sync_from_remote()
    if needs_rebuild:
        print("ℹ️  本机还有未推送的前端源码改动，合并后需要重新编译，确保 js/ 同时包含两边的改动。")
        build_frontend()
    print()
    print("=" * 60)
    if pulled:
        print("  [完成] 已同步至最新版本！请重启 ComfyUI，并在浏览器按 Ctrl+F5 刷新。")
    else:
        print("  [完成] 本机已经是最新版本，无需更新。")
    print("=" * 60)


def cmd_push() -> None:
    ensure_repo()
    _, needs_rebuild = sync_from_remote()
    if needs_rebuild or (src_dirty_uncommitted() and not _src_matches_vendor()):
        build_frontend()

    print("📦 正在整理待上传的改动...")
    git("add", "-A", ".")
    has_staged = git("diff", "--cached", "--quiet", check=False).returncode != 0
    if has_staged:
        for row in lines("diff", "--cached", "--name-status")[:40]:
            print("   ", row)
        host = socket.gethostname() or os.environ.get("COMPUTERNAME", "PC")
        git("commit", "-q", "-m", f"Sync from {host} ({time.strftime('%Y-%m-%d %H:%M')})")

    ahead = int(out("rev-list", "--count", f"origin/{BRANCH}..HEAD") or 0)
    local_vendor = git("rev-parse", "--verify", "-q", VENDOR_BRANCH, check=False).stdout.strip()
    remote_vendor = git("rev-parse", "--verify", "-q", f"origin/{VENDOR_BRANCH}", check=False).stdout.strip()
    vendor_needs_push = bool(local_vendor and local_vendor != remote_vendor)
    if ahead == 0 and not vendor_needs_push:
        print()
        print("[提示] 当前已是最新状态，没有新的改动需要上传。")
        return

    push_refs = [f"HEAD:{BRANCH}"]
    if vendor_needs_push:
        push_refs.append(f"{VENDOR_BRANCH}:{VENDOR_BRANCH}")
    print(f"⬆️  正在推送 {ahead} 个提交到 GitHub...")
    for attempt in range(2):
        try:
            net_git("push", "--progress", "origin", *push_refs)
            break
        except SyncError:
            if attempt == 1:
                raise
            # 推送期间另一台电脑抢先推送了：再合并一次后重试
            print("ℹ️  推送被拒绝，可能另一台电脑刚刚推送过，正在重新合并后重试...")
            _, rebuild = sync_from_remote()
            if rebuild:
                build_frontend()
                git("add", "-A", ".")
                if git("diff", "--cached", "--quiet", check=False).returncode != 0:
                    git("commit", "-q", "-m", "Rebuild ComfyTV frontend after merge")
    print()
    print("=" * 60)
    print("  [成功] 已上传到 GitHub！")
    print("  - 另一台电脑：双击「双击从GitHub拉取更新.bat」")
    print("  - Colab：勾选 UPDATE_COMFYTV 运行【步骤 1】或【步骤 3】")
    print("=" * 60)


# ---------------------------------------------------------------------------
# 上游 ComfyTV（jtydhr88/ComfyTV）更新：纯净原版基座 + 可开关补丁引擎
#
#   upstream-comfytv 分支保存「原作者 100% 纯净原版」ComfyTV（含官方预编译 js/，排除 .map）。
#   每次更新或切换补丁开关：
#     1. 将 ComfyUI/custom_nodes/ComfyTV 干净还原为 upstream-comfytv（保留 node_modules 与本地配置）
#     2. 调用 comfytv_patches/patcher.py 按 comfytv_patches/config.json 开关写入启用的补丁
#     3. 若有前端补丁生效则自动 npm run build；若全关则直接使用原作者官方 js/，零编译！
# ---------------------------------------------------------------------------
UPSTREAM_URL = "https://github.com/jtydhr88/ComfyTV.git"
VENDOR_BRANCH = "upstream-comfytv"
VENDOR_PREFIX = TV_DIR_REL + "/"
PRESERVED_COMFYTV_LOCAL = {
    "node_modules",
    "comfytv.properties",
    "db-backup",
    "workflows_backup",
    "temp",
    "__pycache__",
}


def _fetch_upstream(rev: str) -> str:
    print(f"⬇️  正在下载原作者 ComfyTV（{rev[:10]}）...")
    net_git("fetch", "--depth=1", "--no-tags", UPSTREAM_URL, rev)
    return out("rev-parse", "FETCH_HEAD")


def _vendor_tree(upstream_commit: str) -> str:
    idx = ROOT / ".git" / "comfytv_vendor_index.tmp"
    if idx.exists():
        idx.unlink()
    env = dict(_NOEDIT_ENV, GIT_INDEX_FILE=str(idx))
    try:
        git("read-tree", f"--prefix={VENDOR_PREFIX}", f"{upstream_commit}^{{tree}}", env=env)
        # Drop huge .map sourcemaps to keep repo lean while preserving runnable official js/
        staged = git("ls-files", "-z", env=env).stdout.split("\0")
        maps = [p for p in staged if p.endswith(".map")]
        if maps:
            for i in range(0, len(maps), 200):
                git("rm", "--cached", "-q", "-f", "--ignore-unmatch", "--", *maps[i:i + 200], env=env)
        return git("write-tree", env=env).stdout.strip()
    finally:
        if idx.exists():
            idx.unlink()


def _upstream_version(upstream_commit: str) -> str:
    import json

    try:
        return str(json.loads(out("show", f"{upstream_commit}:package.json")).get("version") or "?")
    except Exception:
        return "?"


def _vendor_upstream_sha(vendor_commit: str) -> str:
    for line in out("log", "-1", "--format=%B", vendor_commit).splitlines():
        if line.startswith("Upstream-Commit:"):
            return line.split(":", 1)[1].strip()
    return ""


def _require_clean(action: str) -> None:
    if lines("status", "--porcelain"):
        raise SyncError(f"本机还有未上传的改动，请先双击「双击上传同步到GitHub.bat」，再{action}。")


def _restore_clean_comfytv(vendor_commit: str) -> None:
    """Reset ComfyUI/custom_nodes/ComfyTV cleanly to vendor_commit while keeping node_modules & local runtime files."""
    tv_dir = ROOT / TV_DIR_REL
    saved_runners_cfg: bytes | None = None
    runners_cfg = tv_dir / "runners" / "config.json"
    if runners_cfg.is_file():
        saved_runners_cfg = runners_cfg.read_bytes()

    if tv_dir.is_dir():
        for child in list(tv_dir.iterdir()):
            if child.name in PRESERVED_COMFYTV_LOCAL:
                continue
            if child.is_dir():
                _rmtree_force(child)
            else:
                try:
                    child.unlink()
                except OSError:
                    pass

    git("checkout", vendor_commit, "--", TV_DIR_REL)
    git("reset", "-q", "HEAD", "--", TV_DIR_REL, check=False)

    if saved_runners_cfg is not None:
        runners_cfg.parent.mkdir(parents=True, exist_ok=True)
        runners_cfg.write_bytes(saved_runners_cfg)


def _apply_patches_and_maybe_build() -> dict:
    import importlib.util

    patcher_py = ROOT / "comfytv_patches" / "patcher.py"
    if not patcher_py.is_file():
        print("ℹ️  未检测到 comfytv_patches/patcher.py，将保留 100% 纯净原版 ComfyTV。")
        return {"needs_frontend_build": False, "any_skipped": False, "patches": {}}

    spec = importlib.util.spec_from_file_location("comfytv_patcher_runtime", str(patcher_py))
    if spec is None or spec.loader is None:
        raise SyncError(f"无法加载补丁引擎：{patcher_py}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)

    state = mod.apply_configured(ROOT / TV_DIR_REL)
    print(f"🧩 补丁引擎执行结果（ComfyTV v{state.get('comfytv_version', '?')}）：")
    for pid, info in (state.get("patches") or {}).items():
        if not info.get("enabled"):
            print(f"   - [{pid}] 已关闭（保持原版）")
        elif info.get("applied"):
            print(f"   - [{pid}] ✅ 写入成功（锚点 {info.get('edits_applied', 0)} 处）")
        else:
            print(f"   - [{pid}] ⚠️ 锚点未命中，已安全跳过（不影响原版运行）：{info.get('error', '')}")

    if state.get("needs_frontend_build"):
        build_frontend()
    else:
        print("✅ 无需重编前端，直接使用原作者官方预编译 js/。")
    return state


def _src_matches_vendor() -> bool:
    if not git("rev-parse", "--verify", "-q", VENDOR_BRANCH, check=False).stdout.strip():
        return False
    return git("diff", "--quiet", VENDOR_BRANCH, "--", *SRC_RELS, check=False).returncode == 0


def _resolve_vendor_commit() -> str:
    for ref in (VENDOR_BRANCH, f"origin/{VENDOR_BRANCH}"):
        sha = git("rev-parse", "--verify", "-q", ref, check=False).stdout.strip()
        if sha:
            return sha
    try:
        net_git("fetch", "origin", f"+{VENDOR_BRANCH}:refs/remotes/origin/{VENDOR_BRANCH}")
        sha = git("rev-parse", "--verify", "-q", f"origin/{VENDOR_BRANCH}", check=False).stdout.strip()
        if sha:
            git("branch", "-f", VENDOR_BRANCH, sha, check=False)
            return sha
    except SyncError:
        pass
    raise SyncError(f"仓库里还没有 {VENDOR_BRANCH} 分支，请先打开「维护工具箱.bat」选择 [1] 更新 ComfyTV 原作者版本。")


def cmd_upstream_init(base_sha: str) -> None:
    """一次性：记录原作者纯净提交，建立 upstream-comfytv 分支。"""
    ensure_repo()
    _require_clean("初始化上游分支")
    up = _fetch_upstream(base_sha)
    tree = _vendor_tree(up)
    ver = _upstream_version(up)
    msg = f"Upstream ComfyTV base v{ver} ({up[:10]})\n\nUpstream-Commit: {up}"
    base_commit = git("commit-tree", tree, "-m", msg).stdout.strip()
    git("branch", "-f", VENDOR_BRANCH, base_commit)
    print(f"✅ 已记录上游基准 v{ver} ({up[:10]})，分支 {VENDOR_BRANCH} = {base_commit[:10]}")


def cmd_apply_patches() -> None:
    ensure_repo()
    vendor_commit = _resolve_vendor_commit()
    print("🔄 正在将 ComfyTV 干净还原为当前纯净原版基座...")
    _restore_clean_comfytv(vendor_commit)
    state = _apply_patches_and_maybe_build()
    print()
    print("=" * 60)
    print(f"  [完成] 已按开关重新应用 ComfyTV v{state.get('comfytv_version', '?')} 补丁！")
    if state.get("any_skipped"):
        print("  ⚠️ 有补丁因原版代码变动已安全跳过（原版仍可正常启动），可把截图发给 AI 助手适配。")
    print("  请重启 ComfyUI，并在浏览器按 Ctrl+F5 强制刷新页面。")
    print("  若需同步到另一台电脑，测试满意后双击「双击上传同步到GitHub.bat」即可。")
    print("=" * 60)


def cmd_upstream(push: bool = True, force: bool = False) -> None:
    ensure_repo()
    if not force:
        _require_clean("更新上游 ComfyTV")
        sync_from_remote()
        _require_clean("更新上游 ComfyTV")
    prev = ""
    try:
        net_git("fetch", "origin", f"+{VENDOR_BRANCH}:refs/remotes/origin/{VENDOR_BRANCH}")
        prev = out("rev-parse", f"origin/{VENDOR_BRANCH}")
    except SyncError:
        prev = git("rev-parse", "--verify", "-q", VENDOR_BRANCH, check=False).stdout.strip()
    prev_up = _vendor_upstream_sha(prev) if prev else ""

    up = _fetch_upstream("main")
    ver = _upstream_version(up)
    if up == prev_up and not force:
        print(f"✅ 本机已处于原作者最新版 v{ver}（{up[:10]}）。如需仅重打补丁开关，请打开「维护工具箱.bat」选择 [3] 离线重新应用补丁开关。")
        return

    tree = _vendor_tree(up)
    msg = f"Upstream ComfyTV v{ver} ({up[:10]})\n\nUpstream-Commit: {up}"
    if prev:
        new_vendor = git("commit-tree", tree, "-p", prev, "-m", msg).stdout.strip()
    else:
        new_vendor = git("commit-tree", tree, "-m", msg).stdout.strip()
    git("branch", "-f", VENDOR_BRANCH, new_vendor)

    print(f"🔄 正在切换到原作者纯净原版 v{ver}（{up[:10]}）...")
    _restore_clean_comfytv(new_vendor)
    state = _apply_patches_and_maybe_build()

    if not force:
        git("add", "-A", ".")
        if git("diff", "--cached", "--quiet", check=False).returncode != 0:
            git("commit", "-q", "-m", f"Update upstream ComfyTV to v{ver} ({up[:10]}) and apply configured patches")
        if push:
            print("⬆️  正在推送到 GitHub...")
            net_git("push", "--progress", "origin", f"HEAD:{BRANCH}", f"{VENDOR_BRANCH}:{VENDOR_BRANCH}")

    print()
    print("=" * 60)
    print(f"  [完成] 已同步原作者 ComfyTV v{ver}（{up[:10]}）并按开关写入补丁！")
    if state.get("any_skipped"):
        print("  ⚠️ 个别补丁因原作者重构已安全跳过（原版完全可用），可把提示发给 AI 助手适配。")
    print("  请重启 ComfyUI，并在浏览器按 Ctrl+F5 强制刷新。")
    if push and not force:
        print("  另一台电脑双击拉取脚本、Colab 勾选 UPDATE_COMFYTV 即可同步。")
    print("=" * 60)


# ---------------------------------------------------------------------------
# 本机 ComfyUI 官方本体与前端包安全升级（绝不触碰 torch/CUDA、custom_nodes、models、user 与 .git）
# ---------------------------------------------------------------------------
COMFYUI_REPO_URL = "https://github.com/comfyanonymous/ComfyUI.git"
PROTECTED_COMFY_TOP = {
    "custom_nodes",
    "models",
    "user",
    "input",
    "output",
    "temp",
    "web_custom_versions",
    ".git",
    ".gitignore",
    "extra_model_paths.yaml",
    "__pycache__",
}
MANAGED_COMFY_DIRS = {
    "api_server",
    "app",
    "comfy",
    "comfy_api",
    "comfy_api_nodes",
    "comfy_config",
    "comfy_execution",
    "comfy_extras",
    "middleware",
    "script_examples",
    "utils",
}
SKIP_UPSTREAM_TOP = {".git", ".github", ".ci", "__pycache__"}
PROTECTED_PIP_PKGS = {
    "torch",
    "torchvision",
    "torchaudio",
    "torchsde",
    "xformers",
    "triton",
    "triton-windows",
}


def _sha256_bytes(path: Path) -> bytes:
    import hashlib

    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.digest()


def _pkg_version(pkg: str) -> str:
    import importlib.metadata

    try:
        return importlib.metadata.version(pkg)
    except Exception:
        return "未安装"


def _parse_safe_comfy_requirements(req_file: Path) -> list[str]:
    import re

    if not req_file.is_file():
        return []
    safe: list[str] = []
    for raw in req_file.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or line.startswith("-"):
            continue
        base = re.split(r"[<>=!~\[\s;]", line, maxsplit=1)[0].strip().lower().replace("_", "-")
        if not base or base in PROTECTED_PIP_PKGS:
            continue
        safe.append(line)
    return safe


def _pip_install_safe(reqs: list[str]) -> None:
    if not reqs:
        return
    base_cmd = [
        sys.executable,
        "-m",
        "pip",
        "install",
        "--upgrade-strategy",
        "only-if-needed",
        "--no-warn-script-location",
    ]
    attempts: list[tuple[str, list[str]]] = [
        ("PyPI 官方源（直连/系统代理）", [*base_cmd, *reqs]),
    ]
    for port in (10808, 10809, 7890, 7897):
        if _is_port_open("127.0.0.1", port):
            attempts.append((f"PyPI 官方源（本地 HTTP 代理 {port}）", [*base_cmd, "--proxy", f"http://127.0.0.1:{port}", *reqs]))
    attempts.append(("清华镜像源", [*base_cmd, "-i", "https://pypi.tuna.tsinghua.edu.cn/simple", *reqs]))
    for label, cmd in attempts:
        print(f"   → 正在通过 {label} 校验并升级前端、模板与核心依赖...", flush=True)
        if subprocess.run(cmd).returncode == 0:
            return
    raise SyncError("pip 升级前端、模板与核心依赖失败，请确认网络可用并确保 ComfyUI 窗口已关闭后重试。")


def _rmtree_force(p: Path) -> None:
    import stat

    def _on_err(func, path, _exc_info):
        try:
            os.chmod(path, stat.S_IWRITE)
            func(path)
        except Exception:
            pass

    if p.exists():
        shutil.rmtree(p, onerror=_on_err)


def _pick_highest_stable_tag(tag_names: list[str]) -> str | None:
    import re

    best: tuple[tuple[int, int, int], str] | None = None
    for name in tag_names:
        m = re.fullmatch(r"v(\d+)\.(\d+)\.(\d+)", name.strip())
        if not m:
            continue
        ver = (int(m.group(1)), int(m.group(2)), int(m.group(3)))
        if best is None or ver > best[0]:
            best = (ver, name.strip())
    return best[1] if best else None


def _resolve_latest_comfyui_release_tag() -> str:
    """Resolve the latest official stable ComfyUI tag (e.g. v0.47.5, including stable patch tags).

    Uses `git ls-remote --tags --refs` first (natively supports socks5h:// proxies and avoids
    GitHub REST API rate limits & `/releases/latest` omitting stable patch tags like v0.47.5),
    then falls back to `curl.exe` / HTTP-only `urllib` against GitHub tags API.
    Never silently falls back to a stale hardcoded tag.
    """
    import json
    import urllib.request

    # 1) Primary: git ls-remote --tags --refs (supports socks5h:// natively, no API rate limit)
    for proxy in _active_git_proxies():
        cfg = ["-c", f"http.https://github.com.proxy={proxy or ''}"]
        try:
            proc = subprocess.run(
                [GIT, *cfg, "ls-remote", "--tags", "--refs", COMFYUI_REPO_URL],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=20,
            )
            if proc.returncode == 0 and proc.stdout:
                tags: list[str] = []
                for line in proc.stdout.splitlines():
                    parts = line.split("\t", 1)
                    if len(parts) == 2 and parts[1].startswith("refs/tags/"):
                        tags.append(parts[1][len("refs/tags/"):].strip())
                best = _pick_highest_stable_tag(tags)
                if best:
                    return best
        except Exception:
            continue

    # 2) Fallback: GitHub tags API via curl.exe (supports socks5h://) or HTTP-only urllib
    tags_api = "https://api.github.com/repos/comfyanonymous/ComfyUI/tags?per_page=30"
    curl = shutil.which("curl.exe") or shutil.which("curl")
    if curl:
        for proxy in _active_git_proxies():
            cmd = [curl, "-fsS", "--max-time", "15", "-H", "User-Agent: ComfyTV-H3-Sync/1.0"]
            if proxy:
                cmd.extend(["-x", proxy])
            cmd.append(tags_api)
            try:
                proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20)
                if proc.returncode == 0 and proc.stdout.strip():
                    data = json.loads(proc.stdout)
                    best = _pick_highest_stable_tag([str(item.get("name") or "") for item in data if isinstance(item, dict)])
                    if best:
                        return best
            except Exception:
                continue

    http_proxies: list[str | None] = [None]
    for port in (10808, 10809, 7890, 7897):
        if _is_port_open("127.0.0.1", port):
            http_proxies.append(f"http://127.0.0.1:{port}")
    for proxy in http_proxies:
        try:
            handlers = [urllib.request.ProxyHandler({"https": proxy, "http": proxy})] if proxy else []
            opener = urllib.request.build_opener(*handlers)
            req = urllib.request.Request(tags_api, headers={"User-Agent": "ComfyTV-H3-Sync/1.0"})
            with opener.open(req, timeout=15) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                best = _pick_highest_stable_tag([str(item.get("name") or "") for item in data if isinstance(item, dict)])
                if best:
                    return best
        except Exception:
            continue

    raise SyncError(
        "无法获取 ComfyUI 官方最新正式版版本号：直连与本地代理均连接 GitHub 失败。\n"
        "请确认代理已开启（如 v2rayN 10808 / Clash 7890）后重试，本次已中止（不会静默回退到旧版本）。"
    )


def cmd_comfyui() -> None:
    import re

    comfy_dir = ROOT / "ComfyUI"
    if not (comfy_dir / "main.py").is_file():
        raise SyncError(f"未找到 ComfyUI 目录：{comfy_dir}")

    if _is_port_open("127.0.0.1", 8188):
        raise SyncError(
            "检测到 ComfyUI 正在运行（127.0.0.1:8188 已占用）。\n"
            "请先关闭正在运行的 ComfyUI 控制台窗口，再双击本脚本升级，以免 Windows 锁定底层文件。"
        )

    old_fe = _pkg_version("comfyui-frontend-package")
    old_tpl = _pkg_version("comfyui-workflow-templates")
    old_ver = "?"
    ver_py = comfy_dir / "comfyui_version.py"
    if ver_py.is_file():
        m = re.search(r'__version__\s*=\s*["\']([^"\']+)["\']', ver_py.read_text(encoding="utf-8", errors="ignore"))
        if m:
            old_ver = m.group(1)

    print("🔍 正在查询 ComfyUI 官方最新正式稳定版标签（含补丁版，如 v0.47.x）...", flush=True)
    target_tag = _resolve_latest_comfyui_release_tag()
    print(f"📌 当前本机版本：ComfyUI {old_ver} | 前端 {old_fe} | 官方模板 {old_tpl}", flush=True)
    print(f"🎯 目标官方最新正式版：{target_tag}（仅同步正式稳定标签，跳过未定型的 master 测试分支）", flush=True)
    stage_dir = ROOT / "_comfyui_upgrade_tmp"
    _rmtree_force(stage_dir)
    try:
        print(f"⬇️  正在拉取官方正式版 ComfyUI ({target_tag}) 核心文件...", flush=True)
        cloned = False
        for proxy in _active_git_proxies():
            cfg = ["-c", f"http.https://github.com.proxy={proxy or ''}"]
            label = "直连" if not proxy else f"代理 {proxy.rsplit(':', 1)[-1]}"
            print(f"   → {label}：git clone ComfyUI ({target_tag})", flush=True)
            _rmtree_force(stage_dir)
            proc = subprocess.run(
                [GIT, *cfg, "clone", "--branch", target_tag, "--depth", "1", "--single-branch", COMFYUI_REPO_URL, str(stage_dir)]
            )
            if proc.returncode == 0 and (stage_dir / "main.py").is_file():
                cloned = True
                break
        if not cloned:
            raise SyncError("拉取官方 ComfyUI 正式版仓库失败，请检查网络或代理（10808 / 7890）后重试。")

        updated_files = 0
        removed_files = 0

        for r, ds, fs in os.walk(stage_dir):
            rel = Path(r).relative_to(stage_dir)
            if rel == Path("."):
                ds[:] = [d for d in ds if d not in PROTECTED_COMFY_TOP and d not in SKIP_UPSTREAM_TOP]
            else:
                ds[:] = [d for d in ds if d != "__pycache__"]

            target_dir = comfy_dir / rel
            target_dir.mkdir(parents=True, exist_ok=True)
            for fn in fs:
                if rel == Path(".") and fn in PROTECTED_COMFY_TOP:
                    continue
                if fn.endswith((".pyc", ".pyo")):
                    continue
                src_f = Path(r) / fn
                dst_f = target_dir / fn
                if not dst_f.is_file() or _sha256_bytes(src_f) != _sha256_bytes(dst_f):
                    shutil.copy2(src_f, dst_f)
                    updated_files += 1

        for sub in MANAGED_COMFY_DIRS:
            local_sub = comfy_dir / sub
            up_sub = stage_dir / sub
            if not local_sub.is_dir() or not up_sub.is_dir():
                continue
            for r, ds, fs in os.walk(local_sub):
                ds[:] = [d for d in ds if d != "__pycache__"]
                rel = Path(r).relative_to(comfy_dir)
                for fn in fs:
                    if fn.endswith((".pyc", ".pyo")):
                        continue
                    if not (stage_dir / rel / fn).exists():
                        try:
                            (Path(r) / fn).unlink()
                            removed_files += 1
                        except OSError:
                            pass

        print(f"✅ ComfyUI 核心代码同步完成（更新 {updated_files} 个文件，清理 {removed_files} 个旧文件）。")
    finally:
        _rmtree_force(stage_dir)

    print("📦 正在安全升级官方前端包、工作流模板与非 PyTorch 依赖（已锁定保护本机 CUDA PyTorch）...")
    safe_reqs = _parse_safe_comfy_requirements(comfy_dir / "requirements.txt")
    _pip_install_safe(safe_reqs)

    new_fe = _pkg_version("comfyui-frontend-package")
    new_tpl = _pkg_version("comfyui-workflow-templates")
    new_ver = old_ver
    if ver_py.is_file():
        m = re.search(r'__version__\s*=\s*["\']([^"\']+)["\']', ver_py.read_text(encoding="utf-8", errors="ignore"))
        if m:
            new_ver = m.group(1)

    print()
    print("=" * 60)
    print("  [完成] 本机 ComfyUI 官方本体、前端与模板已安全升级！")
    print(f"  - ComfyUI 核心版本：{old_ver} -> {new_ver}")
    print(f"  - 官方前端包版本  ：{old_fe} -> {new_fe}")
    print(f"  - 官方工作流模板包：{old_tpl} -> {new_tpl}")
    print("  - 定制插件 / 模型 / 自建工作流 / CUDA PyTorch 均完好无损。")
    print("  请重新启动 ComfyUI，并在浏览器按 Ctrl+F5 强刷页面。")
    print("=" * 60)


def cmd_bind() -> None:
    """首次将当前 ComfyUI_H3 目录绑定至 GitHub 公开仓库（另一台新电脑用一次即可）。"""
    repo_url = "https://github.com/jiajimhg/ComfyTV-H3-Enterprise.git"
    print("=" * 60)
    print("  正在将当前目录绑定至 GitHub 仓库：")
    print(f"  {repo_url}")
    print("  [本机密钥 google_enterprise_config.json、模型与个人数据完全保留]")
    print("=" * 60)
    print()

    if not (ROOT / ".git").is_dir():
        git("init", "-b", BRANCH)
    git("remote", "remove", "origin", check=False)
    git("remote", "add", "origin", repo_url)

    print("[1/2] 正在从 GitHub 下载最新插件与前端包...")
    net_git("fetch", "origin", BRANCH, "--progress")

    print()
    print("[2/2] 正在同步插件与脚本文件...")
    git("checkout", "-f", "-B", BRANCH, f"origin/{BRANCH}")
    try:
        net_git("fetch", "origin", f"+{VENDOR_BRANCH}:refs/remotes/origin/{VENDOR_BRANCH}")
        origin_vendor = git("rev-parse", "--verify", "-q", f"origin/{VENDOR_BRANCH}", check=False).stdout.strip()
        if origin_vendor:
            git("branch", "-f", VENDOR_BRANCH, origin_vendor, check=False)
    except SyncError:
        pass

    print()
    print("=" * 60)
    print("  [成功] 绑定并同步完成！以后每次只需双击「双击从GitHub拉取更新.bat」即可！")
    print("=" * 60)


def cmd_menu() -> None:
    """交互式维护工具箱菜单（由 维护工具箱.bat 调用）。"""
    actions = {
        "1": ("更新 ComfyTV 原作者版本（拉取纯净原版 + 按开关重写补丁并推送）", lambda: cmd_upstream(push=True, force=False)),
        "2": ("升级 ComfyUI 官方本体与前端包（请先关闭 ComfyUI 窗口）", cmd_comfyui),
        "3": ("离线重新应用 ComfyTV 补丁开关（按 comfytv_patches/config.json）", cmd_apply_patches),
        "4": (
            "安装或修复双引擎 TTS 配音套件（IndexTTS-2.5 + Qwen3-TTS）",
            lambda: subprocess.run([sys.executable, str(ROOT / "setup_tts_suite.py")], cwd=str(ROOT)),
        ),
        "5": ("首次绑定 GitHub 仓库（另一台新电脑只需运行一次）", cmd_bind),
    }

    while True:
        print()
        print("=" * 66)
        print("  ComfyTV-H3-Enterprise 维护工具箱")
        print("=" * 66)
        for k, (desc, _) in actions.items():
            print(f"  [{k}] {desc}")
        print("  [0] 退出")
        print("=" * 66)
        try:
            choice = input("请输入数字编号并按回车 [0-5]: ").lstrip("\ufeff").strip()
        except EOFError:
            return
        if choice == "0" or choice.lower() in ("q", "exit"):
            return
        if choice not in actions:
            print("[提示] 无效输入，请输入 0 到 5 之间的数字。")
            continue
        desc, fn = actions[choice]
        print()
        print(f">>> 执行 [{choice}] {desc}")
        print()
        try:
            fn()
        except SyncError as exc:
            print()
            print("[错误]", exc)
        except Exception as exc:
            print()
            print("[错误]", exc)
        try:
            input("\n按回车键返回维护工具箱菜单...")
        except EOFError:
            return


def main() -> int:
    mode = (sys.argv[1] if len(sys.argv) > 1 else "").lower()
    try:
        if mode == "pull":
            cmd_pull()
        elif mode == "push":
            cmd_push()
        elif mode == "upstream":
            cmd_upstream(push="--no-push" not in sys.argv, force="--force" in sys.argv)
        elif mode == "apply-patches":
            cmd_apply_patches()
        elif mode == "upstream-init" and len(sys.argv) > 2:
            cmd_upstream_init(sys.argv[2])
        elif mode == "comfyui":
            cmd_comfyui()
        elif mode == "bind":
            cmd_bind()
        elif mode == "menu":
            cmd_menu()
        else:
            print("用法：python git_sync.py pull|push|upstream|apply-patches|comfyui|bind|menu")
            return 2
        return 0
    except SyncError as exc:
        print()
        print("[错误]", exc)
        return 1
    except KeyboardInterrupt:
        print("\n[已取消]")
        return 130


if __name__ == "__main__":
    sys.exit(main())
