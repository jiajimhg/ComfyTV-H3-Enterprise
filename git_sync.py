"""
ComfyTV-H3-Enterprise 双机 / Colab 同步助手（由两个 .bat 调用）

  python git_sync.py pull      从 GitHub 拉取最新版定制插件
  python git_sync.py push      先合并远端更新，再提交并推送本机改动
  python git_sync.py upstream  合并原作者 jtydhr88/ComfyTV 最新版
  python git_sync.py comfyui   安全升级本机 ComfyUI 官方本体与前端包（保护 CUDA / 插件 / 模型）

设计要点：
- ComfyTV/js 是 npm 编译产物，两台电脑各自编译必然内容不同。遇到冲突一律以远端为准，
  若本机还有未推送的前端源码改动，则合并后自动重新编译，绝不留下冲突标记。
- 真正的源码冲突（src / Python / 工作流 等）会中止并明确列出文件，绝不假装成功。
- 网络操作依次尝试：直连 -> v2rayN 10808 -> Clash 7890。
"""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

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
PROXIES = [None, "socks5h://127.0.0.1:10808", "socks5h://127.0.0.1:7890"]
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


def net_git(*args: str) -> None:
    """Run a network git command, falling back through local proxies."""
    for proxy in PROXIES:
        cfg = ["-c", f"http.https://github.com.proxy={proxy}"] if proxy else []
        label = "直连" if not proxy else f"代理 {proxy.rsplit(':', 1)[-1]}"
        print(f"   → {label}：git {' '.join(args)}")
        proc = subprocess.run([GIT, "-C", str(ROOT), *cfg, *args])
        if proc.returncode == 0:
            return
    raise SyncError("连接 GitHub 失败：直连与 10808 / 7890 代理均不可用，请确认代理已开启后重试。")


def ensure_repo() -> None:
    if not (ROOT / ".git").is_dir():
        raise SyncError("当前目录还不是 Git 仓库，请先双击「首次绑定GitHub_另一台电脑用一次即可.bat」。")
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
    if subprocess.run([npm, "run", "build"], cwd=tv_dir).returncode != 0:
        raise SyncError("前端编译失败，已中止。请修复上方 TypeScript 报错后重试。")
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
        # 编译产物冲突：rebase 中 --ours 是远端（上游）版本
        git("checkout", "--ours", "--", *conflicted, check=False)
        git("add", "--", *conflicted)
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
    if needs_rebuild or src_dirty_uncommitted():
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
    if ahead == 0:
        print()
        print("[提示] 当前已是最新状态，没有新的改动需要上传。")
        return

    print(f"⬆️  正在推送 {ahead} 个提交到 GitHub...")
    for attempt in range(2):
        try:
            net_git("push", "--progress", "origin", f"HEAD:{BRANCH}")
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
# 上游 ComfyTV（jtydhr88/ComfyTV）更新：vendor 分支 + 三方合并
#
#   upstream-comfytv 分支只存「原作者原版」的 ComfyTV（不含 js/ 编译产物）。
#   每次更新：把原作者最新版提交到该分支 -> 合并进 main。
#   Git 以「上一版原版」为基准做三方合并：原作者的变化被应用，你的定制保留。
# ---------------------------------------------------------------------------
UPSTREAM_URL = "https://github.com/jtydhr88/ComfyTV.git"
VENDOR_BRANCH = "upstream-comfytv"
VENDOR_PREFIX = TV_DIR_REL + "/"
VENDOR_EXCLUDE = ("js",)  # 相对 ComfyTV 目录：编译产物始终在本机重新生成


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
        for ex in VENDOR_EXCLUDE:
            git("rm", "--cached", "-r", "-q", "-f", "--ignore-unmatch", "--", VENDOR_PREFIX + ex, env=env)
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


def cmd_upstream_init(base_sha: str) -> None:
    """一次性：记录定制版所基于的原作者提交，建立 upstream-comfytv 分支。"""
    ensure_repo()
    _require_clean("初始化上游分支")
    up = _fetch_upstream(base_sha)
    tree = _vendor_tree(up)
    ver = _upstream_version(up)
    msg = f"Upstream ComfyTV base v{ver} ({up[:10]})\n\nUpstream-Commit: {up}"
    base_commit = git("commit-tree", tree, "-m", msg).stdout.strip()
    git("merge", "-s", "ours", "--allow-unrelated-histories", "--no-edit", "-m",
        f"Record ComfyTV upstream base v{ver} ({up[:10]})", base_commit)
    git("branch", "-f", VENDOR_BRANCH, base_commit)
    print(f"✅ 已记录上游基准 v{ver} ({up[:10]})，分支 {VENDOR_BRANCH} = {base_commit[:10]}")


def cmd_upstream(push: bool = True) -> None:
    ensure_repo()
    _require_clean("更新上游 ComfyTV")
    sync_from_remote()
    _require_clean("更新上游 ComfyTV")
    try:
        net_git("fetch", "origin", f"+{VENDOR_BRANCH}:refs/remotes/origin/{VENDOR_BRANCH}")
        prev = out("rev-parse", f"origin/{VENDOR_BRANCH}")
    except SyncError:
        prev = git("rev-parse", "--verify", "-q", VENDOR_BRANCH, check=False).stdout.strip()
        if not prev:
            raise SyncError(f"仓库里还没有 {VENDOR_BRANCH} 分支（上游基准），请让 AI 助手先初始化。")
    prev_up = _vendor_upstream_sha(prev)

    up = _fetch_upstream("main")
    ver = _upstream_version(up)
    if up == prev_up:
        print(f"✅ 你的定制版已包含原作者最新版 v{ver}（{up[:10]}），无需更新。")
        return
    tree = _vendor_tree(up)
    if tree == out("rev-parse", f"{prev}^{{tree}}"):
        print("✅ 原作者最新提交只改了编译产物，无需合并。")
        return
    msg = f"Upstream ComfyTV v{ver} ({up[:10]})\n\nUpstream-Commit: {up}"
    new_vendor = git("commit-tree", tree, "-p", prev, "-m", msg).stdout.strip()
    changed = lines("diff", "--name-only", prev, new_vendor)
    print(f"🔀 原作者自上次同步以来改动了 {len(changed)} 个文件，正在与你的定制版合并...")

    pre_head = out("rev-parse", "HEAD")
    git("merge", "--no-ff", "--no-commit", new_vendor, check=False)
    conflicted = lines("diff", "--name-only", "--diff-filter=U")
    if conflicted:
        git("merge", "--abort", check=False)
        raise SyncError(
            "原作者和你改了同一处代码，需要人工合并。已撤回，你的代码保持原样。\n"
            "请把这个窗口截图发给 AI 助手处理。冲突文件：\n   " + "\n   ".join(conflicted)
        )
    git("commit", "-q", "--no-verify", "-m", f"Merge upstream ComfyTV v{ver} ({up[:10]})")
    git("branch", "-f", VENDOR_BRANCH, new_vendor)

    dep_files = [p for p in changed if p.endswith(("pyproject.toml", "requirements.txt", "package.json"))]
    if dep_files:
        print("ℹ️  原作者改动了依赖清单，如启动报缺少模块请告诉 AI 助手：", ", ".join(dep_files))

    try:
        build_frontend()
    except SyncError as exc:
        git("reset", "--hard", "-q", pre_head, check=False)
        discard_local_js()
        git("branch", "-f", VENDOR_BRANCH, prev, check=False)
        raise SyncError(f"{exc}\n已回滚到更新前的状态，请把报错截图发给 AI 助手。")
    git("add", "-A", ".")
    if git("diff", "--cached", "--quiet", check=False).returncode != 0:
        git("commit", "-q", "-m", f"Rebuild ComfyTV frontend after upstream v{ver} merge")

    if push:
        print("⬆️  正在推送到 GitHub...")
        net_git("push", "--progress", "origin", f"HEAD:{BRANCH}", f"{VENDOR_BRANCH}:{VENDOR_BRANCH}")
    print()
    print("=" * 60)
    print(f"  [完成] 已合并原作者 ComfyTV v{ver}（{up[:10]}），你的定制全部保留！")
    print("  请重启 ComfyUI，并在浏览器按 Ctrl+F5 刷新。")
    if push:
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


def _is_port_open(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.6)
        return sock.connect_ex((host, port)) == 0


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
        ("清华镜像源", [*base_cmd, "-i", "https://pypi.tuna.tsinghua.edu.cn/simple", *reqs]),
        ("本地代理 10809", [*base_cmd, "--proxy", "http://127.0.0.1:10809", *reqs]),
        ("本地代理 7890", [*base_cmd, "--proxy", "http://127.0.0.1:7890", *reqs]),
    ]
    for label, cmd in attempts:
        print(f"   → 正在通过 {label} 校验并升级前端与核心依赖...", flush=True)
        if subprocess.run(cmd).returncode == 0:
            return
    raise SyncError("pip 升级前端与核心依赖失败，请确认网络可用并确保 ComfyUI 窗口已关闭后重试。")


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


def _resolve_latest_comfyui_release_tag(default_tag: str = "v0.47.0") -> str:
    import json
    import urllib.request

    api_url = "https://api.github.com/repos/comfyanonymous/ComfyUI/releases/latest"
    for proxy in PROXIES:
        try:
            handlers = [urllib.request.ProxyHandler({"https": proxy, "http": proxy})] if proxy else []
            opener = urllib.request.build_opener(*handlers)
            req = urllib.request.Request(api_url, headers={"User-Agent": "ComfyTV-H3-Sync/1.0"})
            with opener.open(req, timeout=8) as resp:
                tag = str(json.loads(resp.read().decode("utf-8")).get("tag_name") or "").strip()
                if tag.startswith("v"):
                    return tag
        except Exception:
            continue
    return default_tag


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
    old_ver = "?"
    ver_py = comfy_dir / "comfyui_version.py"
    if ver_py.is_file():
        m = re.search(r'__version__\s*=\s*["\']([^"\']+)["\']', ver_py.read_text(encoding="utf-8", errors="ignore"))
        if m:
            old_ver = m.group(1)

    target_tag = _resolve_latest_comfyui_release_tag("v0.47.0")
    print(f"📌 当前本机版本：ComfyUI {old_ver} | 前端 comfyui-frontend-package {old_fe}", flush=True)
    print(f"🎯 目标官方最新正式版：{target_tag}（仅同步正式发布版，跳过未定型的 master 测试分支）", flush=True)
    stage_dir = ROOT / "_comfyui_upgrade_tmp"
    _rmtree_force(stage_dir)
    try:
        print(f"⬇️  正在拉取官方正式版 ComfyUI ({target_tag}) 核心文件...", flush=True)
        cloned = False
        for proxy in PROXIES:
            cfg = ["-c", f"http.https://github.com.proxy={proxy}"] if proxy else []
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

    print("📦 正在安全升级官方前端包与非 PyTorch 依赖（已锁定保护本机 CUDA PyTorch）...")
    safe_reqs = _parse_safe_comfy_requirements(comfy_dir / "requirements.txt")
    _pip_install_safe(safe_reqs)

    new_fe = _pkg_version("comfyui-frontend-package")
    new_ver = old_ver
    if ver_py.is_file():
        m = re.search(r'__version__\s*=\s*["\']([^"\']+)["\']', ver_py.read_text(encoding="utf-8", errors="ignore"))
        if m:
            new_ver = m.group(1)

    print()
    print("=" * 60)
    print("  [完成] 本机 ComfyUI 官方本体与前端包已安全升级！")
    print(f"  - ComfyUI 核心版本：{old_ver} -> {new_ver}")
    print(f"  - 官方前端包版本  ：{old_fe} -> {new_fe}")
    print("  - 定制插件 / 模型 / 工作流 / CUDA PyTorch 均完好无损。")
    print("  请重新启动 ComfyUI，并在浏览器按 Ctrl+F5 强刷页面。")
    print("=" * 60)


def main() -> int:
    mode = (sys.argv[1] if len(sys.argv) > 1 else "").lower()
    try:
        if mode == "pull":
            cmd_pull()
        elif mode == "push":
            cmd_push()
        elif mode == "upstream":
            cmd_upstream(push="--no-push" not in sys.argv)
        elif mode == "upstream-init" and len(sys.argv) > 2:
            cmd_upstream_init(sys.argv[2])
        elif mode == "comfyui":
            cmd_comfyui()
        else:
            print("用法：python git_sync.py pull|push|upstream|comfyui")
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
