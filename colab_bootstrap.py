"""
ComfyTV-H3-Enterprise Colab 统一部署与运行引擎（colab_bootstrap.py）

设计原则（单一事实来源）：
- 本文件随 Git 仓库一起版本化维护，桌面/Colab 的 ComfyTV.ipynb 只保留极薄表单与入口；
- 所有自研定制组件统一打成一个云盘缓存包 `_enterprise_bundle.tar` + `_enterprise_bundle.sha`：
    * ComfyUI/custom_nodes/ComfyTV
    * ComfyUI/custom_nodes/ComfyUI-Director-Studio
    * ComfyUI/custom_nodes/ComfyUI-Google-Enterprise
    * ComfyUI/user/default/workflows/*.json
    * comfytv_patches/
    * setup_tts_suite.py
- 启动时先用 `git ls-remote`（~0.3 秒）比对远端 commit SHA：
    * SHA 未变 -> 1 秒直接解压云盘单包到本地 NVMe，不重复克隆；
    * 本地刚 push 新改动 -> 自动克隆、校验、原子更新本地与云盘单包；
    * GitHub 偶发波动 -> 自动回退使用云盘已有归档，绝不导致 ComfyTV 丢失；
- TTS 插件（IndexTTS-2.5 / Qwen3-TTS）直接复用仓库内 setup_tts_suite.py 的全部 17 项
  Python 3.13 / transformers 5.x / TimbreAudioRouter / speaking_speed 补丁，零重复维护；
- ComfyUI 本体采用与 git_sync.py 一致的最高正式稳定 tag 检索（git ls-remote --tags --refs），
  彻底移除写死回退 v0.47.0 的定时炸弹。
"""

from __future__ import annotations

import codecs
import copy
import gc
import glob
import hashlib
import importlib.util
import json
import os
import re
import secrets
import select
import shlex
import shutil
import socket
import sqlite3
import subprocess
import sys
import tarfile
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

ENTERPRISE_REPO_URL = "https://github.com/jiajimhg/ComfyTV-H3-Enterprise.git"
ENTERPRISE_BRANCH = "main"
COMFYUI_REPO_URL = "https://github.com/comfyanonymous/ComfyUI.git"

# ComfyUI v0.48+ 后端自带的 comfyui-frontend-package>=1.61 将 io.Autogrow.Input 从 NodeSlots 移进了 WidgetGrid，
# 会导致 ComfyTV v1.18.9 及更早版本左侧 `+` 插槽消失、连线错位。
# 上游 ComfyTV v1.18.10（2026-12-14，commits 471f6b8c / a502bb99）已正式修复前端 1.61+ 兼容。
# 启动时会自动检测实际安装的 ComfyTV 版本：
#   - ComfyTV < 1.18.10：自动锁定前端包为 1.59.15（后端仍完整保留 ComfyUI v0.48+ 降显存与加速）；
#   - ComfyTV >= 1.18.10：自动解除锁定并对齐 ComfyUI 官方 requirements.txt 推荐前端版本。
COMFYTV_SAFE_FRONTEND_VERSION: str | None = "1.59.15"
COMFYTV_FRONTEND_161_FIXED_MIN_VERSION: tuple[int, int, int] = (1, 18, 10)

# 跨 cell 重载共享的进程级状态（确保重跑步骤 3 或执行步骤 4 时能准确停止旧守护线程并复用同步锁）
_STATE: dict[str, Any] = sys.__dict__.setdefault(
    "_comfytv_colab_state",
    {
        "plugin_sync_lock": threading.Lock(),
        "user_sync_lock": threading.Lock(),
        "synced_db_fp": {},
        "tracked_plugins": None,
        "active_run_token": None,
        "active_shutdown_token": None,
    },
)
_PLUGIN_SYNC_LOCK: threading.Lock = _STATE["plugin_sync_lock"]
_USER_SYNC_LOCK: threading.Lock = _STATE["user_sync_lock"]
_SYNCED_DB_FP: dict[str, tuple] = _STATE["synced_db_fp"]

_CORE_SKIP_TOP = {
    "models", "output", "input", "user", "custom_nodes", "temp",
    ".git", "__pycache__",
    "_comfyui_core.tar", "_comfyui_core.tar.tmp",
    "_comfyui_core_manifest.json", "_comfyui_core_manifest.json.tmp",
}

# 全部由本引擎单包托管的目录与缓存文件（绝不走 Google Drive FUSE 散碎文件同步）
_MANAGED_CUSTOM_NODES = {
    "ComfyTV",
    "ComfyUI-Director-Studio",
    "ComfyUI-Google-Enterprise",
    "ComfyUI-Index-TTS",
    "ComfyUI-QwenTTS",
    "_comfytv_cache.tar", "_comfytv_cache.tar.tmp",
    "_enterprise_bundle.tar", "_enterprise_bundle.tar.tmp", "_enterprise_bundle.sha",
    "_colab_bootstrap.py", "_colab_bootstrap.py.tmp", "_colab_bootstrap.sha",
    "_indextts_cache.tar", "_indextts_cache.tar.tmp",
    "_qwentts_cache.tar", "_qwentts_cache.tar.tmp",
}

_ENTERPRISE_REQUIRED_STAGE_FILES = (
    ("ComfyUI", "custom_nodes", "ComfyTV", "__init__.py"),
    ("ComfyUI", "custom_nodes", "ComfyTV", "runners", "__init__.py"),
    ("ComfyUI", "custom_nodes", "ComfyTV", "js", "main.js"),
    ("ComfyUI", "custom_nodes", "ComfyTV", "nodes", "stages", "generators.py"),
    ("ComfyUI", "custom_nodes", "ComfyUI-Director-Studio", "__init__.py"),
    ("ComfyUI", "custom_nodes", "ComfyUI-Director-Studio", "api_routes.py"),
    ("ComfyUI", "custom_nodes", "ComfyUI-Director-Studio", "workflow_sync.py"),
    ("ComfyUI", "custom_nodes", "ComfyUI-Google-Enterprise", "__init__.py"),
)

_ENTERPRISE_REQUIRED_LOCAL_FILES = (
    ("custom_nodes", "ComfyTV", "__init__.py"),
    ("custom_nodes", "ComfyTV", "runners", "__init__.py"),
    ("custom_nodes", "ComfyTV", "js", "main.js"),
    ("custom_nodes", "ComfyTV", "nodes", "stages", "generators.py"),
    ("custom_nodes", "ComfyUI-Director-Studio", "__init__.py"),
    ("custom_nodes", "ComfyUI-Director-Studio", "api_routes.py"),
    ("custom_nodes", "ComfyUI-Director-Studio", "workflow_sync.py"),
    ("custom_nodes", "ComfyUI-Google-Enterprise", "__init__.py"),
)


# ---------------------------------------------------------------------------
# 基础工具：Drive 挂载 / 原子写 / 安全解压 / 稳定 tag 解析
# ---------------------------------------------------------------------------
def ensure_drive_mounted() -> None:
    if os.path.isdir("/content/drive/MyDrive"):
        return
    print("📂 正在自动挂载 Google Drive...")
    try:
        from google.colab import drive  # type: ignore

        drive.mount("/content/drive")
    except ValueError:
        print("\n❌ Google Drive 挂载超时或授权弹窗被拦截！")
        print("👉 解决方法：请先点击 Colab 最左侧边栏的【📁 文件夹图标】-> 顶部【挂载云端硬盘】，完成授权看到 drive/MyDrive 出现后重试。")
        raise SystemExit(1)


def _atomic_copy_to_drive(src_file: str, dst_file: str) -> None:
    os.makedirs(os.path.dirname(dst_file), exist_ok=True)
    dst_tmp = dst_file + ".tmp"
    shutil.copy2(src_file, dst_tmp)
    try:
        os.replace(dst_tmp, dst_file)
    except OSError:
        shutil.copy2(src_file, dst_file)
        if os.path.exists(dst_tmp):
            try:
                os.remove(dst_tmp)
            except OSError:
                pass


def _atomic_write_text(dst_file: str, text: str) -> None:
    os.makedirs(os.path.dirname(dst_file), exist_ok=True)
    tmp_p = dst_file + ".tmp"
    with open(tmp_p, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    try:
        os.replace(tmp_p, dst_file)
    except OSError:
        with open(dst_file, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        if os.path.exists(tmp_p):
            try:
                os.remove(tmp_p)
            except OSError:
                pass


def _safe_extract_tar(tar_path: str, dest_dir: str) -> bool:
    try:
        with tarfile.open(tar_path, "r:*") as tf:
            for m in tf.getmembers():
                if m.name.startswith("/") or ".." in m.name.split("/"):
                    return False
            try:
                tf.extractall(path=dest_dir, filter="tar")
            except TypeError:
                tf.extractall(path=dest_dir)
        return True
    except Exception:
        return False


def _ensure_symlink(link_path: str, target_path: str) -> None:
    if os.path.islink(link_path):
        if os.readlink(link_path) != target_path:
            os.unlink(link_path)
            os.symlink(target_path, link_path)
    elif os.path.isdir(link_path):
        shutil.rmtree(link_path, ignore_errors=True)
        os.symlink(target_path, link_path)
    elif os.path.exists(link_path):
        os.remove(link_path)
        os.symlink(target_path, link_path)
    else:
        os.symlink(target_path, link_path)


def _read_text_stripped(path: str) -> str:
    try:
        if os.path.isfile(path):
            return open(path, "r", encoding="utf-8", errors="ignore").read().strip()
    except OSError:
        pass
    return ""


def _pick_highest_stable_tag(tag_names: list[str]) -> str | None:
    best: tuple[tuple[int, int, int], str] | None = None
    for name in tag_names:
        m = re.fullmatch(r"v(\d+)\.(\d+)\.(\d+)", name.strip())
        if not m:
            continue
        ver = (int(m.group(1)), int(m.group(2)), int(m.group(3)))
        if best is None or ver > best[0]:
            best = (ver, name.strip())
    return best[1] if best else None


def resolve_latest_comfyui_release_tag() -> str:
    """获取 ComfyUI 官方最新正式稳定版 tag（如 v0.47.5，与本地 git_sync.py 算法完全一致）。"""
    try:
        proc = subprocess.run(
            ["git", "ls-remote", "--tags", "--refs", COMFYUI_REPO_URL],
            capture_output=True, text=True, timeout=20,
        )
        if proc.returncode == 0 and proc.stdout:
            tags = [
                line.split("\t", 1)[1][len("refs/tags/"):].strip()
                for line in proc.stdout.splitlines()
                if "\trefs/tags/" in line
            ]
            best = _pick_highest_stable_tag(tags)
            if best:
                return best
    except Exception:
        pass

    try:
        req = urllib.request.Request(
            "https://api.github.com/repos/comfyanonymous/ComfyUI/tags?per_page=30",
            headers={"User-Agent": "ComfyTV-Colab/2.0"},
        )
        with urllib.request.urlopen(req, timeout=12) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            best = _pick_highest_stable_tag(
                [str(item.get("name") or "") for item in data if isinstance(item, dict)]
            )
            if best:
                return best
    except Exception:
        pass

    raise RuntimeError("无法从 GitHub 获取 ComfyUI 官方最新正式版版本号，请检查网络后重试。")


def resolve_enterprise_remote_sha(timeout: int = 12) -> str:
    """用 git ls-remote 快速获取 ComfyTV-H3-Enterprise 远端 main 分支最新 commit SHA（约 0.3 秒）。"""
    try:
        proc = subprocess.run(
            ["git", "ls-remote", "--heads", ENTERPRISE_REPO_URL, ENTERPRISE_BRANCH],
            capture_output=True, text=True, timeout=timeout,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            sha = proc.stdout.strip().splitlines()[0].split()[0].strip()
            if re.fullmatch(r"[0-9a-fA-F]{40}", sha):
                return sha
    except Exception:
        pass
    return ""


# ---------------------------------------------------------------------------
# 1. ComfyUI 官方核心同步（NVMe 打包 + 增量同步云盘）
# ---------------------------------------------------------------------------
def sync_comfyui_via_nvme(comfy_dir: str, action_label: str = "更新") -> None:
    t0 = time.time()
    print(f"⚡ 正在通过本地 NVMe 极速{action_label} ComfyUI 本体...")
    stage_dir = "/content/_comfyui_stage"
    tmp_core_tar = "/tmp/_comfyui_core.tar"
    shutil.rmtree(stage_dir, ignore_errors=True)
    if os.path.exists(tmp_core_tar):
        os.remove(tmp_core_tar)

    rel_tag = resolve_latest_comfyui_release_tag()
    print(f"🎯 锁定官方最新正式稳定版 ComfyUI ({rel_tag})，跳过未定型的 master 测试分支...")
    subprocess.run(
        [
            "git", "clone", "--branch", rel_tag, "--depth", "1",
            "--single-branch", "-q", COMFYUI_REPO_URL, stage_dir,
        ],
        check=True,
    )
    shutil.rmtree(os.path.join(stage_dir, ".git"), ignore_errors=True)
    if not os.path.isfile(os.path.join(stage_dir, "main.py")):
        shutil.rmtree(stage_dir, ignore_errors=True)
        raise RuntimeError("ComfyUI 源码拉取不完整，请检查网络后重试。")

    os.makedirs(comfy_dir, exist_ok=True)
    # 异步清理云盘旧版遗留的庞大 .git 目录
    legacy_git = os.path.join(comfy_dir, ".git")
    if os.path.isdir(legacy_git):
        trash_git = os.path.join(comfy_dir, f"._git_trash_{int(time.time())}")
        try:
            os.rename(legacy_git, trash_git)
            threading.Thread(target=lambda p=trash_git: shutil.rmtree(p, ignore_errors=True), daemon=True).start()
        except OSError:
            threading.Thread(target=lambda p=legacy_git: shutil.rmtree(p, ignore_errors=True), daemon=True).start()
    for stale_trash in glob.glob(os.path.join(comfy_dir, "._git_trash*")):
        threading.Thread(target=lambda p=stale_trash: shutil.rmtree(p, ignore_errors=True), daemon=True).start()

    new_manifest: dict[str, str] = {}
    local_files: list[tuple[str, str, int, str]] = []
    with tarfile.open(tmp_core_tar, "w") as tf:
        for root, dirs, files in os.walk(stage_dir):
            rel_dir = os.path.relpath(root, stage_dir)
            if rel_dir == ".":
                dirs[:] = [d for d in dirs if d not in _CORE_SKIP_TOP and not d.startswith("._git_trash")]
            else:
                dirs[:] = [d for d in dirs if d != "__pycache__"]
            for fn in files:
                if fn.endswith(".pyc") or (rel_dir == "." and fn in _CORE_SKIP_TOP):
                    continue
                src_f = os.path.join(root, fn)
                if os.path.islink(src_f):
                    continue
                rel_posix = os.path.relpath(src_f, stage_dir).replace(os.sep, "/")
                with open(src_f, "rb") as f:
                    data = f.read()
                h = hashlib.sha256(data).hexdigest()
                new_manifest[rel_posix] = h
                local_files.append((rel_posix, src_f, len(data), h))
                tf.add(src_f, arcname=rel_posix)

    manifest_path = os.path.join(comfy_dir, "_comfyui_core_manifest.json")
    old_manifest = None
    if os.path.isfile(manifest_path):
        try:
            loaded = json.load(open(manifest_path, "r", encoding="utf-8"))
            if isinstance(loaded, dict) and loaded:
                old_manifest = loaded
        except Exception:
            old_manifest = None

    req_dirs = {os.path.dirname(rel) for rel, _, _, _ in local_files if os.path.dirname(rel)}
    for d_rel in sorted(req_dirs):
        os.makedirs(os.path.join(comfy_dir, d_rel), exist_ok=True)

    if old_manifest is not None and os.path.isfile(os.path.join(comfy_dir, "main.py")):
        to_copy = [(rel, src_f) for rel, src_f, _, h in local_files if old_manifest.get(rel) != h]
        to_remove = [rel for rel in old_manifest if rel not in new_manifest]
        if to_copy:
            with ThreadPoolExecutor(max_workers=16) as pool:
                list(pool.map(lambda it: shutil.copy2(it[1], os.path.join(comfy_dir, it[0])), to_copy))
        for rel in to_remove:
            rm_p = os.path.join(comfy_dir, rel)
            if os.path.isfile(rm_p):
                try:
                    os.remove(rm_p)
                except OSError:
                    pass
        changed_n = len(to_copy)
    else:
        def _sync_if_diff(item):
            rel, src_f, sz, h = item
            dst_f = os.path.join(comfy_dir, rel)
            try:
                if os.path.isfile(dst_f) and os.path.getsize(dst_f) == sz:
                    with open(dst_f, "rb") as df:
                        if hashlib.sha256(df.read()).hexdigest() == h:
                            return 0
            except OSError:
                pass
            shutil.copy2(src_f, dst_f)
            return 1

        with ThreadPoolExecutor(max_workers=24) as pool:
            changed_n = sum(pool.map(_sync_if_diff, local_files))

    os.makedirs(os.path.join(comfy_dir, "custom_nodes"), exist_ok=True)
    ws_src = os.path.join(stage_dir, "custom_nodes", "websocket_image_save.py")
    ws_dst = os.path.join(comfy_dir, "custom_nodes", "websocket_image_save.py")
    if os.path.isfile(ws_src) and not os.path.isfile(ws_dst):
        shutil.copy2(ws_src, ws_dst)

    drive_core_tar = os.path.join(comfy_dir, "_comfyui_core.tar")
    _atomic_copy_to_drive(tmp_core_tar, drive_core_tar)

    if os.path.isdir("/content/ComfyUI_local"):
        _safe_extract_tar(tmp_core_tar, "/content/ComfyUI_local")
    os.remove(tmp_core_tar)

    _atomic_write_text(manifest_path, json.dumps(new_manifest))
    shutil.rmtree(stage_dir, ignore_errors=True)
    print(f"✅ ComfyUI 本体{action_label}完成（版本 {rel_tag}，同步 {changed_n} 个变动文件，耗时 {time.time()-t0:.1f} 秒）")


# ---------------------------------------------------------------------------
# 2. 统一企业定制包（ComfyTV + Director-Studio + Google-Enterprise + patches + workflows）
# ---------------------------------------------------------------------------
def _missing_enterprise_stage_files(stage_dir: str) -> list[str]:
    missing = []
    for parts in _ENTERPRISE_REQUIRED_STAGE_FILES:
        if not os.path.isfile(os.path.join(stage_dir, *parts)):
            missing.append("/".join(parts))
    return missing


def _missing_enterprise_local_files(run_comfy_dir: str) -> list[str]:
    missing = []
    for parts in _ENTERPRISE_REQUIRED_LOCAL_FILES:
        if not os.path.isfile(os.path.join(run_comfy_dir, *parts)):
            missing.append("/".join(parts))
    return missing


def _pack_enterprise_bundle_from_stage(stage_dir: str, tmp_tar: str) -> bool:
    """将完整企业定制套件打成单一未压缩 tar（解压到 NVMe 仅需 ~1 秒）。"""
    if os.path.exists(tmp_tar):
        os.remove(tmp_tar)

    def _filter_clean(ti: tarfile.TarInfo) -> tarfile.TarInfo | None:
        parts = ti.name.split("/")
        if "__pycache__" in parts or "node_modules" in parts or ".git" in parts:
            return None
        if ti.name.endswith((".pyc", ".pyo", ".map")):
            return None
        return ti

    try:
        with tarfile.open(tmp_tar, "w") as tf:
            for plugin_name in ("ComfyTV", "ComfyUI-Director-Studio", "ComfyUI-Google-Enterprise"):
                p_src = os.path.join(stage_dir, "ComfyUI", "custom_nodes", plugin_name)
                if os.path.isdir(p_src):
                    tf.add(p_src, arcname=f"custom_nodes/{plugin_name}", filter=_filter_clean)
            patches_src = os.path.join(stage_dir, "comfytv_patches")
            if os.path.isdir(patches_src):
                tf.add(patches_src, arcname="comfytv_patches", filter=_filter_clean)
            tts_setup_src = os.path.join(stage_dir, "setup_tts_suite.py")
            if os.path.isfile(tts_setup_src):
                tf.add(tts_setup_src, arcname="setup_tts_suite.py")
            wf_src = os.path.join(stage_dir, "ComfyUI", "user", "default", "workflows")
            if os.path.isdir(wf_src):
                for fn in sorted(os.listdir(wf_src)):
                    if fn.endswith(".json"):
                        tf.add(os.path.join(wf_src, fn), arcname=f"default_workflows/{fn}")
        return True
    except Exception as exc:
        print(f"⚠️ 打包企业定制归档失败：{exc}")
        return False


def _deploy_enterprise_bundle_tar(bundle_tar: str, run_comfy_dir: str, drive_comfy_dir: str, sha: str = "") -> bool:
    """将 `_enterprise_bundle.tar` 原子部署到运行时目录（ComfyTV / Director-Studio / Google-Enterprise / patches / workflows）。"""
    unpack_tmp = "/tmp/_enterprise_unpack"
    shutil.rmtree(unpack_tmp, ignore_errors=True)
    os.makedirs(unpack_tmp, exist_ok=True)
    try:
        if not _safe_extract_tar(bundle_tar, unpack_tmp):
            return False
        missing = _missing_enterprise_local_files(unpack_tmp)
        if missing:
            print(f"⚠️ 归档内容不完整（缺少: {', '.join(missing[:4])}）")
            return False

        run_cn = os.path.join(run_comfy_dir, "custom_nodes")
        os.makedirs(run_cn, exist_ok=True)
        for plugin_name in ("ComfyTV", "ComfyUI-Director-Studio", "ComfyUI-Google-Enterprise"):
            src_p = os.path.join(unpack_tmp, "custom_nodes", plugin_name)
            dst_p = os.path.join(run_cn, plugin_name)
            shutil.rmtree(dst_p, ignore_errors=True)
            shutil.move(src_p, dst_p)

        # 同步 comfytv_patches 与 setup_tts_suite.py 到 ComfyUI 同级父目录（如 /content/comfytv_patches）
        # 这样 Director-Studio 的 _find_patches_dir() 能直接读到版本和状态，TTS 也能直接加载 17 个补丁
        runtime_parent = os.path.dirname(os.path.abspath(run_comfy_dir))
        src_patches = os.path.join(unpack_tmp, "comfytv_patches")
        if os.path.isdir(src_patches):
            dst_patches = os.path.join(runtime_parent, "comfytv_patches")
            shutil.rmtree(dst_patches, ignore_errors=True)
            shutil.move(src_patches, dst_patches)
        src_tts_setup = os.path.join(unpack_tmp, "setup_tts_suite.py")
        if os.path.isfile(src_tts_setup):
            shutil.move(src_tts_setup, os.path.join(runtime_parent, "setup_tts_suite.py"))

        # 将预置原生工作流同步到云盘 user/default/workflows（按哈希仅写入有变动文件，并清理已退役旧模板）
        src_wfs = os.path.join(unpack_tmp, "default_workflows")
        if os.path.isdir(src_wfs):
            drive_wf_dir = os.path.join(drive_comfy_dir, "user", "default", "workflows")
            os.makedirs(drive_wf_dir, exist_ok=True)
            for retired_wf in (
                "03_Pika_H3_6步_多图音视频全能参考(Ref2VA).json",
                "05_Google企业API_Veo3.1与Omni生视频(含首尾帧).json",
            ):
                rp = os.path.join(drive_wf_dir, retired_wf)
                if os.path.isfile(rp):
                    try:
                        os.remove(rp)
                    except OSError:
                        pass
            for fn in os.listdir(src_wfs):
                if not fn.endswith(".json"):
                    continue
                sf = os.path.join(src_wfs, fn)
                df = os.path.join(drive_wf_dir, fn)
                try:
                    if os.path.isfile(df) and os.path.getsize(df) == os.path.getsize(sf):
                        if hashlib.sha256(open(sf, "rb").read()).digest() == hashlib.sha256(open(df, "rb").read()).digest():
                            continue
                except OSError:
                    pass
                shutil.copy2(sf, df)

        if sha:
            _atomic_write_text(os.path.join(run_comfy_dir, ".enterprise_bundle.sha"), sha + "\n")
        return True
    finally:
        shutil.rmtree(unpack_tmp, ignore_errors=True)


def _cleanup_legacy_drive_loose_plugins(drive_cn: str) -> None:
    """后台清理云盘上旧版散落的托管插件目录和废弃 _comfytv_cache.tar，减少 Drive 碎片。"""
    targets = [
        os.path.join(drive_cn, "ComfyTV"),
        os.path.join(drive_cn, "ComfyUI-Director-Studio"),
        os.path.join(drive_cn, "ComfyUI-Google-Enterprise"),
        os.path.join(drive_cn, "_comfytv_cache.tar"),
        os.path.join(drive_cn, "_comfytv_cache.tar.tmp"),
    ]
    existing = [p for p in targets if os.path.exists(p)]
    if not existing:
        return

    def _worker():
        for p in existing:
            try:
                if os.path.isdir(p) and not os.path.islink(p):
                    shutil.rmtree(p, ignore_errors=True)
                elif os.path.exists(p):
                    os.remove(p)
            except OSError:
                pass

    threading.Thread(target=_worker, daemon=True).start()


def ensure_enterprise_bundle_ready(
    comfy_dir: str,
    run_comfy_dir: str,
    smart_ssd: bool,
    install: bool = True,
    update: bool = True,
    remote_sha: str = "",
) -> bool:
    """统一同步 ComfyTV + ComfyUI-Director-Studio + ComfyUI-Google-Enterprise + patches + workflows。"""
    if not install:
        return True

    drive_cn = os.path.join(comfy_dir, "custom_nodes")
    run_cn = os.path.join(run_comfy_dir, "custom_nodes")
    os.makedirs(drive_cn, exist_ok=True)
    os.makedirs(run_cn, exist_ok=True)

    drive_bundle = os.path.join(drive_cn, "_enterprise_bundle.tar")
    drive_sha_file = os.path.join(drive_cn, "_enterprise_bundle.sha")
    local_sha_file = os.path.join(run_comfy_dir, ".enterprise_bundle.sha")

    drive_sha = _read_text_stripped(drive_sha_file)
    local_sha = _read_text_stripped(local_sha_file)
    bundle_exists = os.path.isfile(drive_bundle)
    local_ok = not _missing_enterprise_local_files(run_comfy_dir)

    if update and not remote_sha:
        remote_sha = resolve_enterprise_remote_sha()

    # 情况 1：本地 NVMe 已经部署好且版本与远端（或云盘）一致 -> 0 秒秒过
    if local_ok and (
        (not update)
        or (remote_sha and local_sha == remote_sha)
        or (not remote_sha and local_sha and local_sha == drive_sha)
    ):
        tag = f" ({local_sha[:8]})" if local_sha else ""
        print(f"🎨 ComfyTV-H3-Enterprise 定制套件（含导演台与谷歌节点）已是最新{tag}，本地就绪！")
        if smart_ssd and bundle_exists:
            _cleanup_legacy_drive_loose_plugins(drive_cn)
        return True

    # 情况 2：云盘单包已存在且已是最新（或不要求更新） -> 1 秒直接解压到本地，无需 git clone
    if bundle_exists and (
        (not update)
        or (remote_sha and drive_sha == remote_sha)
    ):
        t0 = time.time()
        tag = f" ({drive_sha[:8]})" if drive_sha else ""
        print(f"🎨 云盘定制套件已是最新版{tag}，正在极速解压至本地 NVMe...")
        if _deploy_enterprise_bundle_tar(drive_bundle, run_comfy_dir, comfy_dir, sha=drive_sha):
            if smart_ssd:
                _cleanup_legacy_drive_loose_plugins(drive_cn)
            print(f"✅ 定制套件解压校验通过（ComfyTV + 导演工作台 + 谷歌企业节点，耗时 {time.time()-t0:.1f} 秒）！")
            return True
        print("⚠️ 云盘归档校验未通过，将自动从 GitHub 重新拉取最新定制套件...")

    # 情况 3：首次部署 / GitHub 有新提交 / 云盘归档缺失或损坏 -> 从 GitHub 极速克隆并更新云盘单包
    t0 = time.time()
    action_label = "更新" if bundle_exists else "拉取安装"
    short_remote = f" ({remote_sha[:8]})" if remote_sha else ""
    print(f"🎨 正在从 GitHub 极速{action_label} ComfyTV-H3-Enterprise 全家桶{short_remote}...")
    stage_dir = "/content/_enterprise_stage"
    tmp_tar = "/tmp/_enterprise_bundle.tar"
    shutil.rmtree(stage_dir, ignore_errors=True)
    if os.path.exists(tmp_tar):
        os.remove(tmp_tar)

    ret = subprocess.run(
        ["git", "clone", "--depth", "1", "--branch", ENTERPRISE_BRANCH, "-q", ENTERPRISE_REPO_URL, stage_dir]
    )
    missing = _missing_enterprise_stage_files(stage_dir) if ret.returncode == 0 else ["git clone failed"]

    if ret.returncode == 0 and not missing:
        actual_sha = remote_sha
        try:
            p_sha = subprocess.run(["git", "-C", stage_dir, "rev-parse", "HEAD"], capture_output=True, text=True)
            if p_sha.returncode == 0 and p_sha.stdout.strip():
                actual_sha = p_sha.stdout.strip()
        except Exception:
            pass

        # 顺手同步最新 colab_bootstrap.py 到云盘缓存，确保下次离线/秒启也是最新版
        stage_bs = os.path.join(stage_dir, "colab_bootstrap.py")
        if os.path.isfile(stage_bs):
            try:
                _atomic_copy_to_drive(stage_bs, os.path.join(drive_cn, "_colab_bootstrap.py"))
                if actual_sha:
                    _atomic_write_text(os.path.join(drive_cn, "_colab_bootstrap.sha"), actual_sha + "\n")
            except OSError:
                pass

        if _pack_enterprise_bundle_from_stage(stage_dir, tmp_tar):
            deployed = _deploy_enterprise_bundle_tar(tmp_tar, run_comfy_dir, comfy_dir, sha=actual_sha)
            if deployed:
                try:
                    _atomic_copy_to_drive(tmp_tar, drive_bundle)
                    if actual_sha:
                        _atomic_write_text(drive_sha_file, actual_sha + "\n")
                    if smart_ssd:
                        _cleanup_legacy_drive_loose_plugins(drive_cn)
                    print(
                        f"✅ ComfyTV-H3-Enterprise 全家桶{action_label}完成并已更新云盘单包"
                        f"（{actual_sha[:8] if actual_sha else 'HEAD'}，耗时 {time.time()-t0:.1f} 秒）！"
                    )
                except OSError as exc:
                    print(f"✅ 定制套件本地已就绪（云盘归档写回跳过：{exc}，耗时 {time.time()-t0:.1f} 秒）")
                if os.path.exists(tmp_tar):
                    os.remove(tmp_tar)
                shutil.rmtree(stage_dir, ignore_errors=True)
                return True

        if os.path.exists(tmp_tar):
            os.remove(tmp_tar)
        shutil.rmtree(stage_dir, ignore_errors=True)
    else:
        shutil.rmtree(stage_dir, ignore_errors=True)
        print(f"⚠️ GitHub 拉取或校验失败（原因: {', '.join(missing[:4])}）")

    # 容灾回退：GitHub 临时抽风时，绝不让 ComfyTV 消失——自动回退云盘已有归档！
    if bundle_exists:
        print("🔄 正在回退使用云盘已有定制套件归档继续启动...")
        if _deploy_enterprise_bundle_tar(drive_bundle, run_comfy_dir, comfy_dir, sha=drive_sha):
            print("✅ 已通过云盘归档恢复 ComfyTV + 导演工作台 + 谷歌企业节点！")
            return True
    if local_ok:
        print("ℹ️ 保留本地已有定制套件继续启动。")
        return True

    print("❌ ComfyTV-H3-Enterprise 未能就绪，请检查网络连接后重试。")
    return False


# ---------------------------------------------------------------------------
# 3. TTS 双引擎插件（复用仓库内 setup_tts_suite.py 的全部 17 个兼容与桥接补丁）
# ---------------------------------------------------------------------------
def _load_tts_setup_module(run_comfy_dir: str):
    cand = os.path.join(os.path.dirname(os.path.abspath(run_comfy_dir)), "setup_tts_suite.py")
    if not os.path.isfile(cand):
        return None
    try:
        spec = importlib.util.spec_from_file_location("comfytv_setup_tts_suite", cand)
        if spec is None or spec.loader is None:
            return None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    except Exception as exc:
        print(f"⚠️ 加载 setup_tts_suite.py 失败，改用基础加固：{exc}")
        return None


def _filter_tts_tar_member(ti: tarfile.TarInfo) -> tarfile.TarInfo | None:
    parts = ti.name.split("/")
    if "__pycache__" in parts or ".git" in parts:
        return None
    if ti.name.endswith((".pyc", ".pyo")):
        return None
    return ti


def _apply_tts_overlay_for_plugin(run_comfy_dir: str, plugin_name: str, drive_tar: str) -> bool:
    """用 setup_tts_suite.py 的 17 项官方验证补丁加固指定 TTS 插件，并按哈希决定是否更新云盘缓存包。"""
    run_cn = os.path.join(run_comfy_dir, "custom_nodes")
    plugin_dir = os.path.join(run_cn, plugin_name)
    if not os.path.isdir(plugin_dir):
        return False

    mod = _load_tts_setup_module(run_comfy_dir)
    if mod is None or not hasattr(mod, "apply_tts_overlays"):
        return False

    marker = os.path.join(plugin_dir, ".tts_overlay.sha")
    want_sha = mod.tts_overlay_sha256() if hasattr(mod, "tts_overlay_sha256") else "v1"
    if _read_text_stripped(marker) == want_sha:
        return False

    n = mod.apply_tts_overlays(run_cn, only_plugins={plugin_name})
    _atomic_write_text(marker, want_sha + "\n")
    print(f"🔧 已为 {plugin_name} 写入仓库同款 {n} 项兼容/桥接补丁（含 TimbreAudioRouter 与语速卡点）")

    # 回写云盘缓存包，下次启动秒解压即带最新补丁
    tmp_tar = f"/tmp/_{plugin_name.lower()}_repack.tar"
    try:
        if os.path.exists(tmp_tar):
            os.remove(tmp_tar)
        with tarfile.open(tmp_tar, "w") as tf:
            tf.add(plugin_dir, arcname=plugin_name, filter=_filter_tts_tar_member)
        _atomic_copy_to_drive(tmp_tar, drive_tar)
    except Exception:
        pass
    finally:
        if os.path.exists(tmp_tar):
            try:
                os.remove(tmp_tar)
            except OSError:
                pass
    return True


def _indextts_is_valid(tts_dir: str) -> bool:
    return (
        os.path.isfile(os.path.join(tts_dir, "__init__.py"))
        and os.path.isfile(os.path.join(tts_dir, "index_tts2_5_nodes.py"))
        and os.path.isdir(os.path.join(tts_dir, "indextts2_5"))
    )


def _qwentts_is_valid(q_dir: str) -> bool:
    return (
        os.path.isfile(os.path.join(q_dir, "__init__.py"))
        and os.path.isfile(os.path.join(q_dir, "AILab_QwenTTS.py"))
        and os.path.isdir(os.path.join(q_dir, "qwen_tts"))
    )


def _ensure_tts_plugin_ready(
    comfy_dir: str,
    run_comfy_dir: str,
    smart_ssd: bool,
    plugin_name: str,
    repo_url: str,
    cache_tar_name: str,
    validator,
    display_label: str,
    install: bool = True,
) -> None:
    if not install:
        return
    drive_cn = os.path.join(comfy_dir, "custom_nodes")
    run_cn = os.path.join(run_comfy_dir, "custom_nodes")
    os.makedirs(drive_cn, exist_ok=True)
    os.makedirs(run_cn, exist_ok=True)
    drive_tar = os.path.join(drive_cn, cache_tar_name)
    local_dir = os.path.join(run_cn, plugin_name)

    if validator(local_dir):
        _apply_tts_overlay_for_plugin(run_comfy_dir, plugin_name, drive_tar)
        return

    if smart_ssd and os.path.isfile(drive_tar):
        t0 = time.time()
        shutil.rmtree(local_dir, ignore_errors=True)
        if _safe_extract_tar(drive_tar, run_cn) and validator(local_dir):
            _apply_tts_overlay_for_plugin(run_comfy_dir, plugin_name, drive_tar)
            print(f"{display_label}已从云盘单包极速解压就绪（耗时 {time.time()-t0:.1f} 秒）！")
            return

    t0 = time.time()
    print(f"⬇️ 正在从 GitHub 拉取并加固 {plugin_name} 插件...")
    stage_dir = f"/content/_{plugin_name.lower()}_stage"
    shutil.rmtree(stage_dir, ignore_errors=True)
    ret = subprocess.run(["git", "clone", "--depth", "1", "-q", repo_url, stage_dir])
    if ret.returncode == 0 and validator(stage_dir):
        shutil.rmtree(os.path.join(stage_dir, ".git"), ignore_errors=True)
        shutil.rmtree(local_dir, ignore_errors=True)
        if smart_ssd:
            shutil.move(stage_dir, local_dir)
        else:
            shutil.copytree(stage_dir, local_dir)
            shutil.rmtree(stage_dir, ignore_errors=True)
        repacked = _apply_tts_overlay_for_plugin(run_comfy_dir, plugin_name, drive_tar)
        if not repacked:
            tmp_tar = f"/tmp/{cache_tar_name}"
            try:
                with tarfile.open(tmp_tar, "w") as tf:
                    tf.add(local_dir, arcname=plugin_name, filter=_filter_tts_tar_member)
                _atomic_copy_to_drive(tmp_tar, drive_tar)
            except Exception:
                pass
            finally:
                if os.path.exists(tmp_tar):
                    os.remove(tmp_tar)
        print(f"✅ {plugin_name} 部署并缓存完成（耗时 {time.time()-t0:.1f} 秒）！")
    else:
        shutil.rmtree(stage_dir, ignore_errors=True)
        print(f"⚠️ {plugin_name} 拉取失败，请检查网络后重试。")


def _ensure_aria2() -> bool:
    if shutil.which("aria2c"):
        return True
    try:
        subprocess.run(
            "apt-get update -o Acquire::http::Timeout=5 -qq && apt-get install -y -qq aria2",
            shell=True, timeout=25, check=False,
        )
    except Exception:
        pass
    return shutil.which("aria2c") is not None


def _is_tts_model_file_ready(path: str, min_binary_bytes: int = 1024) -> bool:
    """校验模型/配置文件是否已完整落地（兼容 76 字节小型 JSON 配置，同时拦住断链 .aria2/.tmp 残包）。"""
    if not os.path.isfile(path):
        return False
    if os.path.exists(path + ".aria2") or os.path.exists(path + ".tmp"):
        return False
    base = os.path.basename(path)
    is_small_meta = base == "Modelfile" or base.lower().endswith((".json", ".yaml", ".yml", ".jinja", ".txt"))
    min_sz = 2 if is_small_meta else min_binary_bytes
    try:
        return os.path.getsize(path) >= min_sz
    except OSError:
        return False


def _ensure_indextts25_models_on_drive(comfy_dir: str) -> None:
    m_root = os.path.join(comfy_dir, "models", "IndexTTS-2.5")
    os.makedirs(m_root, exist_ok=True)
    items = [
        ("config.yaml", "https://huggingface.co/IndexTeam/IndexTTS-2.5/resolve/main/config.yaml"),
        ("feat1.pt", "https://huggingface.co/IndexTeam/IndexTTS-2.5/resolve/main/feat1.pt"),
        ("feat2.pt", "https://huggingface.co/IndexTeam/IndexTTS-2.5/resolve/main/feat2.pt"),
        ("wav2vec2bert_stats.pt", "https://huggingface.co/IndexTeam/IndexTTS-2.5/resolve/main/wav2vec2bert_stats.pt"),
        ("multilingual_zh_ja_yue_char_del.tiktoken", "https://huggingface.co/IndexTeam/IndexTTS-2.5/resolve/main/multilingual_zh_ja_yue_char_del.tiktoken"),
        ("s2mel.pth", "https://huggingface.co/IndexTeam/IndexTTS-2.5/resolve/main/s2mel.pth"),
        ("codec.pth", "https://huggingface.co/IndexTeam/IndexTTS-2.5/resolve/main/codec.pth"),
        ("gpt.pth", "https://huggingface.co/IndexTeam/IndexTTS-2.5/resolve/main/gpt.pth"),
        ("campplus_cn_common.bin", "https://huggingface.co/funasr/campplus/resolve/main/campplus_cn_common.bin"),
        ("bigvgan/config.json", "https://huggingface.co/nvidia/bigvgan_v2_22khz_80band_256x/resolve/main/config.json"),
        ("bigvgan/bigvgan_generator.pt", "https://huggingface.co/nvidia/bigvgan_v2_22khz_80band_256x/resolve/main/bigvgan_generator.pt"),
        ("w2v-bert-2.0/config.json", "https://huggingface.co/facebook/w2v-bert-2.0/resolve/main/config.json"),
        ("w2v-bert-2.0/preprocessor_config.json", "https://huggingface.co/facebook/w2v-bert-2.0/resolve/main/preprocessor_config.json"),
        ("w2v-bert-2.0/model.safetensors", "https://huggingface.co/facebook/w2v-bert-2.0/resolve/main/model.safetensors"),
        ("qwen0.6bemo4-merge/Modelfile", "https://huggingface.co/IndexTeam/IndexTTS-2.5/resolve/main/qwen0.6bemo4-merge/Modelfile"),
        ("qwen0.6bemo4-merge/added_tokens.json", "https://huggingface.co/IndexTeam/IndexTTS-2.5/resolve/main/qwen0.6bemo4-merge/added_tokens.json"),
        ("qwen0.6bemo4-merge/chat_template.jinja", "https://huggingface.co/IndexTeam/IndexTTS-2.5/resolve/main/qwen0.6bemo4-merge/chat_template.jinja"),
        ("qwen0.6bemo4-merge/config.json", "https://huggingface.co/IndexTeam/IndexTTS-2.5/resolve/main/qwen0.6bemo4-merge/config.json"),
        ("qwen0.6bemo4-merge/generation_config.json", "https://huggingface.co/IndexTeam/IndexTTS-2.5/resolve/main/qwen0.6bemo4-merge/generation_config.json"),
        ("qwen0.6bemo4-merge/merges.txt", "https://huggingface.co/IndexTeam/IndexTTS-2.5/resolve/main/qwen0.6bemo4-merge/merges.txt"),
        ("qwen0.6bemo4-merge/special_tokens_map.json", "https://huggingface.co/IndexTeam/IndexTTS-2.5/resolve/main/qwen0.6bemo4-merge/special_tokens_map.json"),
        ("qwen0.6bemo4-merge/tokenizer.json", "https://huggingface.co/IndexTeam/IndexTTS-2.5/resolve/main/qwen0.6bemo4-merge/tokenizer.json"),
        ("qwen0.6bemo4-merge/tokenizer_config.json", "https://huggingface.co/IndexTeam/IndexTTS-2.5/resolve/main/qwen0.6bemo4-merge/tokenizer_config.json"),
        ("qwen0.6bemo4-merge/vocab.json", "https://huggingface.co/IndexTeam/IndexTTS-2.5/resolve/main/qwen0.6bemo4-merge/vocab.json"),
        ("qwen0.6bemo4-merge/model.safetensors", "https://huggingface.co/IndexTeam/IndexTTS-2.5/resolve/main/qwen0.6bemo4-merge/model.safetensors"),
    ]
    missing = [it for it in items if not _is_tts_model_file_ready(os.path.join(m_root, it[0]))]
    if not missing:
        return
    use_aria = _ensure_aria2()
    print(f"🎙️ 首次启用 IndexTTS-2.5：正在通过谷歌机房万兆带宽自动补齐 {len(missing)} 个配音模型文件至云盘（仅首次下载一次）...")
    failed: list[str] = []
    for rel, url in missing:
        dst = os.path.join(m_root, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if use_aria:
            ret = subprocess.run(["aria2c", "--console-log-level=warn", "--auto-file-renaming=false", "--allow-overwrite=true", "-c", "-x", "16", "-s", "16", "-k", "1M", "-d", os.path.dirname(dst), "-o", os.path.basename(dst), url], check=False)
        else:
            ret = subprocess.run(["wget", "-q", "-c", "-O", dst, url], check=False)
        if ret.returncode != 0 or not _is_tts_model_file_ready(dst):
            failed.append(rel)
    if failed:
        print(f"⚠️ IndexTTS-2.5 有 {len(failed)} 个文件未完整下载（下次启动会自动断点续传）：{', '.join(failed[:5])}")
    else:
        print("✅ IndexTTS-2.5 云盘模型套件已全部就绪！")


def _ensure_qwen3_tts_models_on_drive(comfy_dir: str) -> None:
    q_root = os.path.join(comfy_dir, "models", "TTS", "Qwen3-TTS")
    os.makedirs(q_root, exist_ok=True)
    repos = [
        "Qwen3-TTS-12Hz-1.7B-VoiceDesign",
        "Qwen3-TTS-12Hz-1.7B-Base",
        "Qwen3-TTS-12Hz-1.7B-CustomVoice",
    ]
    common_files = [
        "config.json", "generation_config.json", "merges.txt", "preprocessor_config.json",
        "tokenizer_config.json", "vocab.json", "model.safetensors",
        "speech_tokenizer/config.json", "speech_tokenizer/configuration.json",
        "speech_tokenizer/preprocessor_config.json",
    ]
    tasks = []
    for r in repos:
        for rel in common_files:
            dst = os.path.join(q_root, r, rel)
            if not _is_tts_model_file_ready(dst):
                tasks.append((f"{r}/{rel}", dst, f"https://huggingface.co/Qwen/{r}/resolve/main/{rel}"))
    tok_weights = [os.path.join(q_root, r, "speech_tokenizer", "model.safetensors") for r in repos]
    have_tok = next((p for p in tok_weights if _is_tts_model_file_ready(p, min_binary_bytes=100_000_000)), None)
    if not tasks and all(_is_tts_model_file_ready(p, min_binary_bytes=100_000_000) for p in tok_weights):
        return
    use_aria = _ensure_aria2()
    print("✨ 首次启用 Qwen3-TTS (许愿捏音色 + 零样本克隆 + 9大音色方言)：正在通过谷歌机房高速带宽补齐云盘模型（仅首次下载一次）...")
    failed: list[str] = []
    if have_tok is None:
        first_tok = tok_weights[0]
        os.makedirs(os.path.dirname(first_tok), exist_ok=True)
        tok_url = "https://huggingface.co/Qwen/Qwen3-TTS-Tokenizer-12Hz/resolve/main/model.safetensors"
        if use_aria:
            ret = subprocess.run(["aria2c", "--console-log-level=warn", "--auto-file-renaming=false", "--allow-overwrite=true", "-c", "-x", "16", "-s", "16", "-k", "1M", "-d", os.path.dirname(first_tok), "-o", "model.safetensors", tok_url], check=False)
        else:
            ret = subprocess.run(["wget", "-q", "-c", "-O", first_tok, tok_url], check=False)
        if ret.returncode == 0 and _is_tts_model_file_ready(first_tok, min_binary_bytes=100_000_000):
            have_tok = first_tok
        else:
            failed.append("Qwen3-TTS-Tokenizer-12Hz/model.safetensors")
    if have_tok:
        for p in tok_weights:
            if not _is_tts_model_file_ready(p, min_binary_bytes=100_000_000):
                os.makedirs(os.path.dirname(p), exist_ok=True)
                _atomic_copy_to_drive(have_tok, p)
    for label, dst, url in tasks:
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if use_aria:
            ret = subprocess.run(["aria2c", "--console-log-level=warn", "--auto-file-renaming=false", "--allow-overwrite=true", "-c", "-x", "16", "-s", "16", "-k", "1M", "-d", os.path.dirname(dst), "-o", os.path.basename(dst), url], check=False)
        else:
            ret = subprocess.run(["wget", "-q", "-c", "-O", dst, url], check=False)
        if ret.returncode != 0 or not _is_tts_model_file_ready(dst):
            failed.append(label)
    if failed:
        print(f"⚠️ Qwen3-TTS 有 {len(failed)} 个文件未完整下载（下次启动会自动断点续传）：{', '.join(failed[:5])}")
    else:
        print("✅ Qwen3-TTS 1.7B 全系列云盘模型已就绪！")


# ---------------------------------------------------------------------------
# 4. SQLite 安全快照回写 & 用户状态 / 非托管插件同步
# ---------------------------------------------------------------------------
def _db_fingerprint(db_path: str) -> tuple:
    fp = []
    for suf in ("", "-wal"):
        p = db_path + suf
        if os.path.exists(p):
            try:
                st = os.stat(p)
                fp.append((suf, st.st_size, int(st.st_mtime_ns)))
            except OSError:
                pass
    return tuple(fp)


def _backup_sqlite_to_drive(src_db: str, dst_db: str, force: bool = False) -> bool:
    if not os.path.isfile(src_db):
        return False
    try:
        if os.path.getsize(src_db) == 0:
            return False
    except OSError:
        return False
    cur_fp = _db_fingerprint(src_db)
    if (not force) and _SYNCED_DB_FP.get(src_db) == cur_fp and os.path.exists(dst_db):
        return False
    tmp_snap = f"/tmp/_sqlite_snap_{abs(hash(src_db))}.db"
    for stale in (tmp_snap, tmp_snap + "-wal", tmp_snap + "-shm", tmp_snap + "-journal"):
        if os.path.exists(stale):
            try:
                os.remove(stale)
            except OSError:
                pass
    src_conn = dst_conn = None
    try:
        src_conn = sqlite3.connect(src_db, timeout=15.0)
        dst_conn = sqlite3.connect(tmp_snap)
        src_conn.backup(dst_conn, pages=200, sleep=0.05)
    except Exception:
        return False
    finally:
        for conn in (dst_conn, src_conn):
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
    try:
        os.makedirs(os.path.dirname(dst_db), exist_ok=True)
        dst_tmp = dst_db + ".tmp_sync"
        with open(tmp_snap, "rb") as _in_f, open(dst_tmp, "wb") as _out_f:
            shutil.copyfileobj(_in_f, _out_f, 1024 * 1024)
            _out_f.flush()
            try:
                os.fsync(_out_f.fileno())
            except OSError:
                pass
        try:
            os.replace(dst_tmp, dst_db)
        except OSError:
            with open(tmp_snap, "rb") as _in_f, open(dst_db, "wb") as _out_f:
                shutil.copyfileobj(_in_f, _out_f, 1024 * 1024)
                _out_f.flush()
                try:
                    os.fsync(_out_f.fileno())
                except OSError:
                    pass
            if os.path.exists(dst_tmp):
                os.remove(dst_tmp)
        for suf in ("-wal", "-shm"):
            stale_drive = dst_db + suf
            if os.path.exists(stale_drive):
                try:
                    os.remove(stale_drive)
                except OSError:
                    pass
        _SYNCED_DB_FP[src_db] = cur_fp
        return True
    except OSError:
        return False
    finally:
        if os.path.exists(tmp_snap):
            try:
                os.remove(tmp_snap)
            except OSError:
                pass


def sync_user_state_to_drive(local_user: str, drive_user: str, force: bool = False) -> None:
    if not os.path.isdir(local_user) or os.path.islink(local_user) or not os.path.isdir("/content/drive/MyDrive"):
        return
    with _USER_SYNC_LOCK:
        os.makedirs(drive_user, exist_ok=True)
        for root, dirs, files in os.walk(local_user):
            rel = os.path.relpath(root, local_user)
            dirs[:] = [
                d for d in dirs
                if d != "__pycache__"
                and not (rel == "__manager" and d == "cache")
                and not os.path.islink(os.path.join(root, d))
            ]
            target_root = drive_user if rel == "." else os.path.join(drive_user, rel)
            os.makedirs(target_root, exist_ok=True)
            for fn in files:
                if fn == "comfyui.log" or fn.endswith((".pyc", "-wal", "-shm", "-journal", ".tmp_sync")):
                    continue
                src_f = os.path.join(root, fn)
                if os.path.islink(src_f):
                    continue
                dst_f = os.path.join(target_root, fn)
                if fn.endswith((".db", ".sqlite", ".sqlite3")):
                    _backup_sqlite_to_drive(src_f, dst_f, force=force)
                else:
                    try:
                        st_s = os.stat(src_f)
                        if not os.path.exists(dst_f):
                            shutil.copy2(src_f, dst_f)
                        else:
                            st_d = os.stat(dst_f)
                            if (st_s.st_mtime > st_d.st_mtime + 1.0 or st_s.st_size != st_d.st_size) and st_s.st_mtime >= st_d.st_mtime:
                                shutil.copy2(src_f, dst_f)
                    except OSError:
                        pass


def sync_custom_nodes_to_drive(local_cn: str, drive_cn: str) -> None:
    """只同步用户自己用 Manager 安装的第三方插件，跳过全部由本引擎单包托管的定制插件。"""
    if not os.path.isdir(local_cn) or not os.path.isdir("/content/drive/MyDrive"):
        return
    with _PLUGIN_SYNC_LOCK:
        os.makedirs(drive_cn, exist_ok=True)
        try:
            current_top = {x for x in os.listdir(local_cn) if x != "__pycache__" and x not in _MANAGED_CUSTOM_NODES}
        except OSError:
            return
        for root, dirs, files in os.walk(local_cn):
            rel = os.path.relpath(root, local_cn)
            if rel == ".":
                dirs[:] = [d for d in dirs if d != "__pycache__" and d not in _MANAGED_CUSTOM_NODES and not os.path.islink(os.path.join(root, d))]
            else:
                dirs[:] = [d for d in dirs if d != "__pycache__" and not os.path.islink(os.path.join(root, d))]
            target_root = drive_cn if rel == "." else os.path.join(drive_cn, rel)
            os.makedirs(target_root, exist_ok=True)
            for fn in files:
                if fn.endswith(".pyc") or (rel == "." and fn in _MANAGED_CUSTOM_NODES):
                    continue
                src_f = os.path.join(root, fn)
                if os.path.islink(src_f):
                    continue
                dst_f = os.path.join(target_root, fn)
                try:
                    st_s = os.stat(src_f)
                    if not os.path.exists(dst_f):
                        shutil.copy2(src_f, dst_f)
                    else:
                        st_d = os.stat(dst_f)
                        if (st_s.st_mtime > st_d.st_mtime + 1.0 or st_s.st_size != st_d.st_size) and st_s.st_mtime >= st_d.st_mtime:
                            shutil.copy2(src_f, dst_f)
                except OSError:
                    pass
        tracked = _STATE.get("tracked_plugins")
        if isinstance(tracked, set):
            removed = tracked - current_top
            for name in removed:
                if name in _MANAGED_CUSTOM_NODES:
                    continue
                d_rm = os.path.join(drive_cn, name)
                try:
                    if os.path.isdir(d_rm) and not os.path.islink(d_rm):
                        shutil.rmtree(d_rm, ignore_errors=True)
                    elif os.path.exists(d_rm):
                        os.remove(d_rm)
                except OSError:
                    pass
            tracked.clear()
            tracked.update(current_top)


# ---------------------------------------------------------------------------
# 5. Hybrid b30-49 硬件精度自动校准（直接校准 Director-Studio 正版预设，不再制造重复工作流）
# ---------------------------------------------------------------------------
_RETIRED_COMFYTV_WORKFLOWS = (
    "video/local-pika-h3-flex-t2v.json",
    "video/local-pika-h3-flex-t2v_preset.json",
    "video/local-pika-h3-flex-r2v.json",
    "video/local-pika-h3-flex-r2v_preset.json",
    "video/google-enterprise-veo31.json",
    "video/google-enterprise-veo31_preset.json",
    "video/local-minimax-h3-hybrid-b30-49-full-r2v.json",
    "video/local-minimax-h3-hybrid-b30-49-full-r2v_preset.json",
    "video/local-minimax-h3-hybrid-b30-49-pika-r2v.json",
    "video/local-minimax-h3-hybrid-b30-49-pika-r2v_preset.json",
)


def _prune_retired_comfytv_workflows(wf_root: str) -> int:
    """清理云盘/本地残留的已退役或旧版 Colab 生成的重复 ComfyTV 工作流文件。"""
    removed = 0
    for rel in _RETIRED_COMFYTV_WORKFLOWS:
        p = os.path.join(wf_root, *rel.split("/"))
        if os.path.isfile(p):
            try:
                os.remove(p)
                removed += 1
            except OSError:
                pass
    return removed


def _adapt_hybrid_b30_49_for_hardware(
    comfy_dir: str,
    run_comfy_dir: str,
    vram_gb: float,
    precision_mode: str,
    full_steps: int = 24,
    cc_major: int = 8,
) -> None:
    def _has_model(folder: str, fname: str) -> bool:
        p = os.path.join(comfy_dir, "models", folder, fname)
        return (
            os.path.isfile(p)
            and os.path.getsize(p) > 1024
            and not os.path.exists(p + ".aria2")
            and not os.path.exists(p + ".tmp")
        )

    mode_l = str(precision_mode or "").lower()
    if mode_l.startswith("bf16"):
        want_bf16 = True
    elif mode_l.startswith("int8"):
        want_bf16 = False
    else:
        want_bf16 = (vram_gb >= 45 and cc_major >= 8)

    unet_bf16 = "minimax_h3_hybrid_fl2va_ref2va_b30-49-bf16-pruned.safetensors"
    unet_int8 = "minimax_h3_hybrid_fl2va_ref2va_b30-49-int8.safetensors"
    unet_int8_convrot = "minimax_h3_hybrid_fl2va_ref2va_b30-49_int8_convrot.safetensors"
    clip_int8 = "qwen3vl_32b_minimax_h3_int8_convrot.safetensors"
    clip_nvfp4 = "qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors"
    vae_fp16 = "minimax_h3_video_vae_fp16.safetensors"
    vae_int8 = "minimax_h3_video_vae_int8_convrot.safetensors"
    pika_lora = "pika_h3_flex_hybrid_b30-49_bf16.safetensors"

    if want_bf16 and _has_model("diffusion_models", unet_bf16):
        unet_name = unet_bf16
    elif _has_model("diffusion_models", unet_int8):
        unet_name = unet_int8
    elif _has_model("diffusion_models", unet_int8_convrot):
        unet_name = unet_int8_convrot
    elif _has_model("diffusion_models", unet_bf16):
        unet_name = unet_bf16
    else:
        unet_name = unet_bf16 if want_bf16 else unet_int8

    if want_bf16 and _has_model("text_encoders", clip_int8):
        clip_name = clip_int8
    elif _has_model("text_encoders", clip_nvfp4):
        clip_name = clip_nvfp4
    elif _has_model("text_encoders", clip_int8):
        clip_name = clip_int8
    else:
        clip_name = clip_int8 if want_bf16 else clip_nvfp4

    if (want_bf16 or not _has_model("vae", vae_int8)) and _has_model("vae", vae_fp16):
        video_vae_name = vae_fp16
    elif _has_model("vae", vae_int8):
        video_vae_name = vae_int8
    else:
        video_vae_name = vae_fp16

    unet_meta = {
        "name": unet_name,
        "url": "https://huggingface.co/smhfacct/Minimax-H3-fl2va-ref2va-hybrid-models/resolve/main/minimax_h3_hybrid_fl2va_ref2va_b30-49-int8.safetensors" if unet_name == unet_int8 else "",
        "directory": "diffusion_models",
    }
    clip_meta = {
        "name": clip_name,
        "url": f"https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/text_encoders/{clip_name}",
        "directory": "text_encoders",
    }
    vae_meta = {
        "name": video_vae_name,
        "url": f"https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/vae/{video_vae_name}",
        "directory": "vae",
    }

    def _set_node_widgets(node, values, named_map=None, model_meta=None):
        node["widgets_values"] = list(values)
        if named_map is not None:
            if "widgets_values_named" in node or model_meta is not None:
                node["widgets_values_named"] = dict(named_map)
        elif "widgets_values_named" in node:
            del node["widgets_values_named"]
        if model_meta is not None:
            props = node.setdefault("properties", {})
            meta = dict(model_meta)
            if not meta.get("url"):
                prev_models = props.get("models")
                if isinstance(prev_models, list) and prev_models and isinstance(prev_models[0], dict):
                    if prev_models[0].get("name") == meta.get("name") and prev_models[0].get("url"):
                        meta["url"] = prev_models[0]["url"]
            props["models"] = [meta]

    def _patch_wf(wf_path: str, is_full: bool = False) -> bool:
        if not os.path.isfile(wf_path):
            return False
        try:
            orig_text = open(wf_path, "r", encoding="utf-8").read()
            wf = json.loads(orig_text)
            for n in wf.get("nodes", []):
                nid = n.get("id")
                if nid == 127:
                    _set_node_widgets(n, [unet_name, "default"], {"unet_name": unet_name, "weight_dtype": "default"}, unet_meta)
                elif nid == 128:
                    _set_node_widgets(n, [clip_name, "minimax", "default"], {"clip_name": clip_name, "type": "minimax", "device": "default"}, clip_meta)
                elif nid == 119:
                    _set_node_widgets(n, [video_vae_name], {"vae_name": video_vae_name}, vae_meta)
                elif is_full and nid == 124:
                    _set_node_widgets(n, ["simple", int(full_steps), 1], {"scheduler": "simple", "steps": int(full_steps), "denoise": 1})
            new_text = json.dumps(wf, indent=2, ensure_ascii=False) + "\n"
            if new_text != orig_text:
                _atomic_write_text(wf_path, new_text)
                return True
        except Exception:
            pass
        return False

    ds_video_dir = os.path.join(
        run_comfy_dir, "custom_nodes", "ComfyUI-Director-Studio", "presets_workflows", "video"
    )
    changed = 0
    for fn, is_full in (("local-hybrid-b30-49-full-r2v.json", True), ("local-hybrid-b30-49-pika-r2v.json", False)):
        if _patch_wf(os.path.join(ds_video_dir, fn), is_full=is_full):
            changed += 1
    if _patch_wf(
        os.path.join(comfy_dir, "user", "default", "workflows", "06_Hybrid_b30-49_Pika_6步_高画质全能参考(Ref2VA).json"),
        is_full=False,
    ):
        changed += 1

    tier_tag = "BF16 满血" if unet_name == unet_bf16 else "INT8 通用"
    status_tag = f"已按当前显卡校准 {changed} 个模板" if changed else "权重已是当前显卡最优"
    print(f"🎬 Hybrid b30-49 双模工作流已对齐 Director-Studio 预设（{status_tag} | {tier_tag}）：")
    print(f"   📦 绑定权重: UNET={unet_name} | CLIP={clip_name} | VAE={video_vae_name}")
    missing = [
        f"{fld}/{fnm}"
        for fld, fnm in (
            ("diffusion_models", unet_name),
            ("text_encoders", clip_name),
            ("vae", video_vae_name),
            ("vae", "minimax_h3_audio_vae_fp32.safetensors"),
            ("loras", pika_lora),
        )
        if not _has_model(fld, fnm)
    ]
    if missing:
        print("   ⚠️ 检测到以下配套权重尚未就绪，请先运行一次【步骤 2】补齐：" + ", ".join(missing))


# ---------------------------------------------------------------------------
# 6. Colab 运行时启动钩子脚本生成（SSD 极速模型缓存 + 四重防爆内存 + 公网门禁）
# ---------------------------------------------------------------------------
_LAUNCHER_TEMPLATE = r'''import os, sys, time, shutil, runpy, threading, subprocess, importlib.abc

_ENABLE_SSD_CACHE = __ENABLE_SSD_CACHE__
_TUNNEL_ACCESS_KEY = "__TUNNEL_ACCESS_KEY__"
_CACHE_ROOT = "/content/ssd_model_cache"
_MIN_SIZE = 50 * 1024 * 1024        # 仅缓存 >= 50MB 的模型文件
_RESERVE_FREE = 20 * (1024 ** 3)    # 始终为系统保留至少 20GB 本地剩余空间
_LOCK = threading.Lock()

_FAST_MIRRORS = {
    "minimax_h3_video_vae_int8_convrot.safetensors": "https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/vae/minimax_h3_video_vae_int8_convrot.safetensors",
    "minimax_h3_audio_vae_fp32.safetensors": "https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/vae/minimax_h3_audio_vae_fp32.safetensors",
    "qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors": "https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/text_encoders/qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors",
    "minimax_h3_fl2va_pruned_int8_convrot.safetensors": "https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/diffusion_models/minimax_h3_fl2va_pruned_int8_convrot.safetensors",
    "minimax_h3_ref2va_pruned_int8_convrot.safetensors": "https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/diffusion_models/minimax_h3_ref2va_pruned_int8_convrot.safetensors",
    "minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors": "https://huggingface.co/lightx2v/Minimax-h3-Turbo/resolve/main/minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors",
    "minimax_h3_fl2v_turbo_4step_v1.0_768p_comfyui_bf16.safetensors": "https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/loras/minimax_h3_fl2v_turbo_4step_v1.0_768p_comfyui_bf16.safetensors",
    "minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors": "https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/loras/minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors",
    "pika_h3_flex_fl2va_v1_bf16.safetensors": "https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/loras/pika_h3_flex_fl2va_v1_bf16.safetensors",
    "pika_h3_flex_ref2va_v1_bf16.safetensors": "https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/loras/pika_h3_flex_ref2va_v1_bf16.safetensors",
    "minimax_h3_hybrid_fl2va_ref2va_b30-49-int8.safetensors": "https://huggingface.co/smhfacct/Minimax-H3-fl2va-ref2va-hybrid-models/resolve/main/minimax_h3_hybrid_fl2va_ref2va_b30-49-int8.safetensors",
    "minimax_h3_hybrid_fl2va_ref2va_b30-49_int8_convrot.safetensors": "https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/diffusion_models/minimax_h3_hybrid_fl2va_ref2va_b30-49_int8_convrot.safetensors",
    "pika_h3_flex_hybrid_b30-49_bf16.safetensors": "https://huggingface.co/hyukudan/Pika-H3-Flex-Hybrid-b30-49/resolve/main/pika_h3_flex_hybrid_b30-49_bf16.safetensors",
    "minimax_h3_video_vae_fp16.safetensors": "https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/vae/minimax_h3_video_vae_fp16.safetensors",
    "qwen3vl_32b_minimax_h3_int8_convrot.safetensors": "https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/text_encoders/qwen3vl_32b_minimax_h3_int8_convrot.safetensors",
    "minimax_h3_fl2va_pruned_bf16.safetensors": "https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/diffusion_models/minimax_h3_fl2va_pruned_bf16.safetensors",
    "minimax_h3_ref2va_pruned_bf16.safetensors": "https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/diffusion_models/minimax_h3_ref2va_pruned_bf16.safetensors",
    "qwen3vl_32b_minimax_h3_bf16.safetensors": "https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/text_encoders/qwen3vl_32b_minimax_h3_bf16.safetensors",
    "minimax_h3_fl2va_bf16.safetensors": "https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/diffusion_models/minimax_h3_fl2va_bf16.safetensors",
    "qwen_3_4b.safetensors": "https://huggingface.co/Comfy-Org/z_image_turbo/resolve/main/split_files/text_encoders/qwen_3_4b.safetensors",
    "z_image_turbo_bf16.safetensors": "https://huggingface.co/Comfy-Org/z_image_turbo/resolve/main/split_files/diffusion_models/z_image_turbo_bf16.safetensors",
    "qwen_image_edit_2511_fp8mixed.safetensors": "https://huggingface.co/Comfy-Org/Qwen-Image-Edit_ComfyUI/resolve/main/split_files/diffusion_models/qwen_image_edit_2511_fp8mixed.safetensors",
    "qwen_image_edit_2509_fp8mixed.safetensors": "https://huggingface.co/Comfy-Org/Qwen-Image-Edit_ComfyUI/resolve/main/split_files/diffusion_models/qwen_image_edit_2509_fp8mixed.safetensors",
    "qwen_2.5_vl_7b_fp8_scaled.safetensors": "https://huggingface.co/Comfy-Org/Qwen-Image_ComfyUI/resolve/main/split_files/text_encoders/qwen_2.5_vl_7b_fp8_scaled.safetensors",
    "qwen_image_vae.safetensors": "https://huggingface.co/Comfy-Org/Qwen-Image_ComfyUI/resolve/main/split_files/vae/qwen_image_vae.safetensors",
    "Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors": "https://huggingface.co/lightx2v/Qwen-Image-Edit-2511-Lightning/resolve/main/Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors",
    "qwen-image-edit-2511-multiple-angles-lora.safetensors": "https://huggingface.co/fal/Qwen-Image-Edit-2511-Multiple-Angles-LoRA/resolve/main/qwen-image-edit-2511-multiple-angles-lora.safetensors",
    "Qwen-Image-Edit-2509-Lightning-4steps-V1.0-bf16.safetensors": "https://huggingface.co/lightx2v/Qwen-Image-Lightning/resolve/main/Qwen-Image-Edit-2509/Qwen-Image-Edit-2509-Lightning-4steps-V1.0-bf16.safetensors",
    "next-scene_lora-v2-3000.safetensors": "https://huggingface.co/lovis93/next-scene-qwen-image-lora-2509/resolve/main/next-scene_lora-v2-3000.safetensors",
    "qwen_3_8b_fp8mixed.safetensors": "https://huggingface.co/Comfy-Org/flux2-klein-9b/resolve/main/split_files/text_encoders/qwen_3_8b_fp8mixed.safetensors",
    "flux2-vae.safetensors": "https://huggingface.co/Comfy-Org/flux2-klein-9b/resolve/main/split_files/vae/flux2-vae.safetensors",
    "Sun_direction_LoRA_Flux_2_Klein_9b_v1.safetensors": "https://huggingface.co/eric-venti-seeds/Sun-Direction-Lora-Flux2Klein9B/resolve/main/Sun_direction_LoRA_Flux_2_Klein_9b_v1.safetensors",
    "birefnet.safetensors": "https://huggingface.co/Comfy-Org/BiRefNet/resolve/main/background_removal/birefnet.safetensors",
    "4x-UltraSharp.pth": "https://huggingface.co/Kim2091/UltraSharp/resolve/main/4x-UltraSharp.pth",
}

def _ensure_ssd_space(file_size):
    os.makedirs(_CACHE_ROOT, exist_ok=True)
    needed = file_size + _RESERVE_FREE
    if shutil.disk_usage("/content").free >= needed:
        return True
    entries = []
    for root, _, files in os.walk(_CACHE_ROOT):
        for fn in files:
            if fn.endswith(".part") or fn.endswith(".aria2"):
                continue
            fp = os.path.join(root, fn)
            try:
                st = os.stat(fp)
                entries.append((st.st_mtime, fp, st.st_size))
            except OSError:
                pass
    entries.sort(key=lambda x: x[0])
    for _, fp, fsz in entries:
        if shutil.disk_usage("/content").free >= needed:
            break
        try:
            os.remove(fp)
            print(f"🧹 [SSD 空间自动轮换] 已清理最早未用临时缓存: {os.path.basename(fp)} ({fsz/(1024**3):.1f} GB)，云盘原文件完好无损", flush=True)
        except OSError:
            pass
    return shutil.disk_usage("/content").free >= (file_size + 12 * (1024 ** 3))

def _install_ssd_cache(fp_mod):
    if not _ENABLE_SSD_CACHE:
        return
    orig_get_full_path = fp_mod.get_full_path

    def cached_get_full_path(folder_name, filename):
        raw_path = orig_get_full_path(folder_name, filename)
        if not raw_path or not isinstance(raw_path, str):
            return raw_path
        drive_path = os.path.realpath(raw_path)
        if not drive_path.startswith("/content/drive/"):
            return raw_path
        try:
            if not os.path.isfile(drive_path):
                return raw_path
            file_size = os.path.getsize(drive_path)
            if file_size < _MIN_SIZE:
                return raw_path
            rel = os.path.relpath(drive_path, "/content/drive")
            ssd_path = os.path.join(_CACHE_ROOT, rel)
            with _LOCK:
                if os.path.isfile(ssd_path) and abs(os.path.getsize(ssd_path) - file_size) < 1024:
                    os.utime(ssd_path, None)
                    print(f"⚡ [SSD 极速缓存命中] {os.path.basename(drive_path)} -> 本地高速盘秒加载", flush=True)
                    return ssd_path
                if not _ensure_ssd_space(file_size):
                    print(f"ℹ️ [SSD 缓存跳过] 本地剩余空间不足以容纳 {os.path.basename(drive_path)}，回退至云盘直读", flush=True)
                    return drive_path
                os.makedirs(os.path.dirname(ssd_path), exist_ok=True)
                part_path = ssd_path + ".part"
                for stale in (part_path, part_path + ".aria2"):
                    if os.path.exists(stale):
                        os.remove(stale)
                fname = os.path.basename(drive_path)
                size_gb = file_size / (1024 ** 3)
                t0 = time.time()
                mirror_url = _FAST_MIRRORS.get(fname)
                if mirror_url and shutil.which("aria2c"):
                    print(f"🚀 [SSD 极速拉取] 正在通过谷歌机房万兆通道将 {fname} ({size_gb:.2f} GB) 直拉至本地高速盘...", flush=True)
                    r = subprocess.run([
                        "aria2c", "--console-log-level=warn", "--summary-interval=5",
                        "--auto-file-renaming=false", "--allow-overwrite=true",
                        "-x", "16", "-s", "16", "-k", "1M",
                        "-d", os.path.dirname(part_path), "-o", os.path.basename(part_path), mirror_url
                    ])
                    if r.returncode == 0 and os.path.isfile(part_path) and abs(os.path.getsize(part_path) - file_size) < 1024:
                        os.replace(part_path, ssd_path)
                        print(f"✅ [SSD 缓存就绪] {fname} 已存入本地盘（耗时 {time.time()-t0:.0f} 秒），后续切换仅需数秒！", flush=True)
                        return ssd_path
                    for stale in (part_path, part_path + ".aria2"):
                        if os.path.exists(stale):
                            os.remove(stale)
                print(f"📦 [SSD 顺序预热] 正在将自定义模型 {fname} ({size_gb:.2f} GB) 大块连续拷入本地高速盘...", flush=True)
                copied = 0
                last_log = time.time()
                with open(drive_path, "rb") as src, open(part_path, "wb") as dst:
                    while True:
                        buf = src.read(16 * 1024 * 1024)
                        if not buf:
                            break
                        dst.write(buf)
                        copied += len(buf)
                        now = time.time()
                        if now - last_log >= 5.0:
                            pct = copied * 100.0 / file_size
                            print(f"   ⏳ 搬运进度 {fname}: {pct:.0f}% ({copied/(1024**3):.1f}/{size_gb:.1f} GB)", flush=True)
                            last_log = now
                os.replace(part_path, ssd_path)
                print(f"✅ [SSD 缓存就绪] {fname} 已存入本地盘（耗时 {time.time()-t0:.0f} 秒），后续切换仅需数秒！", flush=True)
                return ssd_path
        except Exception as e:
            print(f"⚠️ [SSD 缓存回退] {e}，改用云盘原路径读取", flush=True)
            return drive_path

    fp_mod.get_full_path = cached_get_full_path

def _install_fast_storage_patch(st_mod):
    orig_fast_storage = getattr(st_mod, "fast_storage", None)
    if orig_fast_storage is None:
        return

    def _colab_fast_storage(path):
        try:
            rp = os.path.realpath(path)
            if rp.startswith("/content/") and not rp.startswith("/content/drive/"):
                return True
        except (OSError, TypeError, ValueError):
            pass
        return orig_fast_storage(path)

    st_mod.fast_storage = _colab_fast_storage

def _install_ram_guard(mm_mod):
    try:
        ram_bytes = int(mm_mod.get_total_memory(mm_mod.torch.device("cpu")))
    except Exception:
        ram_bytes = 0
    if ram_bytes <= 0 or ram_bytes >= 80 * (1024 ** 3):
        return

    is_small_ram = ram_bytes < 24 * (1024 ** 3)
    old_max_pin = getattr(mm_mod, "MAX_PINNED_MEMORY", -1)
    if old_max_pin > 0:
        if is_small_ram:
            safe_cap = max(512 * (1024 ** 2), int(ram_bytes * 0.20))
        else:
            safe_cap = max(int(ram_bytes * 0.38), ram_bytes - 30 * (1024 ** 3))
        if safe_cap < old_max_pin:
            mm_mod.MAX_PINNED_MEMORY = safe_cap
            tier_note = "小内存严格限流防爆" if is_small_ram else "为系统与视频解码保留安全余量"
            print(
                f"🛡️ [防爆内存加固] 已收紧 Pinned 锁页权重池上限: {old_max_pin // (1024 * 1024)} MB -> {safe_cap // (1024 * 1024)} MB（{tier_note}）",
                flush=True,
            )

    orig_ensure_pin_budget = getattr(mm_mod, "ensure_pin_budget", None)
    if orig_ensure_pin_budget is not None:
        floor_headroom = max(3584 * (1024 ** 2), int(ram_bytes * 0.32)) if is_small_ram else min(16 * (1024 ** 3), int(ram_bytes * 0.30))

        def _guarded_ensure_pin_budget(size, evict_active=False, loaded=False):
            try:
                if mm_mod.args.high_ram:
                    return True
                import comfy.memory_management as _mem_mod, comfy.system_memory as _sysmem_mod
                eff_headroom = max(int(_mem_mod.RAM_CACHE_HEADROOM // 2), floor_headroom, 2048 * (1024 ** 2))
                shortfall = size + eff_headroom - _sysmem_mod.virtual_memory_available()
                if shortfall <= 0:
                    return True
                to_free = shortfall + mm_mod.PIN_PRESSURE_HYSTERESIS
                return mm_mod.free_pins(to_free, evict_active=evict_active, loaded=loaded) >= shortfall
            except Exception:
                return orig_ensure_pin_budget(size, evict_active=evict_active, loaded=loaded)

        mm_mod.ensure_pin_budget = _guarded_ensure_pin_budget

    orig_load_models_gpu = getattr(mm_mod, "load_models_gpu", None)
    if orig_load_models_gpu is not None:
        release_trigger = int(ram_bytes * 0.65) if is_small_ram else min(28 * (1024 ** 3), int(ram_bytes * 0.52))

        def _guarded_load_models_gpu(models, *args, **kwargs):
            try:
                import comfy.system_memory as _sysmem_mod
                if _sysmem_mod.virtual_memory_available() < release_trigger:
                    keep_uuids = set()
                    keep_models = set()
                    for m in models:
                        if m is None:
                            continue
                        if getattr(m, "model", None) is not None:
                            keep_models.add(id(m.model))
                        u = getattr(m, "clone_base_uuid", None)
                        if u is not None:
                            keep_uuids.add(u)
                        pm_fn = getattr(m, "model_patches_models", None)
                        if pm_fn is not None:
                            for pm in pm_fn():
                                if getattr(pm, "model", None) is not None:
                                    keep_models.add(id(pm.model))
                                pu = getattr(pm, "clone_base_uuid", None)
                                if pu is not None:
                                    keep_uuids.add(pu)
                    stale = []
                    for lm in list(mm_mod.current_loaded_models):
                        mp = lm.model
                        if mp is not None and getattr(mp, "is_dynamic", lambda: False)():
                            if (
                                getattr(mp, "clone_base_uuid", None) not in keep_uuids
                                and id(getattr(mp, "model", None)) not in keep_models
                            ):
                                stale.append(mp)
                    if stale:
                        mm_mod.sync_all_offload_streams()
                        mm_mod.synchronize()
                        freed_b = 0
                        for mp in stale:
                            freed_b += mp.partially_unload_ram(10**18)
                        if freed_b >= 128 * (1024 ** 2):
                            print(f"🧹 [内存轮换回收] 切换模型前已自动释放闲置模型锁页缓存: {freed_b / (1024 ** 3):.2f} GB", flush=True)
            except Exception:
                pass
            return orig_load_models_gpu(models, *args, **kwargs)

        mm_mod.load_models_gpu = _guarded_load_models_gpu

def _install_vae_decode_guard(sd_mod):
    vae_cls = getattr(sd_mod, "VAE", None)
    if vae_cls is None:
        return

    orig_tiled_owned = getattr(vae_cls, "_decode_tiled_owned", None)
    if orig_tiled_owned is not None:
        def _lean_decode_tiled_owned(self, samples, **kwargs):
            out = self.first_stage_model.decode_tiled(samples.to(self.vae_dtype).to(self.device), **kwargs)
            need_copy = (
                (out.device != self.output_device)
                or (out.dtype != self.vae_output_dtype())
                or (not getattr(self.first_stage_model, "comfy_has_chunked_io", False))
            )
            return self.process_output(out.to(device=self.output_device, dtype=self.vae_output_dtype(), copy=need_copy))
        vae_cls._decode_tiled_owned = _lean_decode_tiled_owned

    orig_decode = getattr(vae_cls, "decode", None)
    if orig_decode is not None:
        def _guarded_vae_decode(self, samples_in, vae_options={}):
            is_video = getattr(samples_in, "ndim", 0) >= 5
            low_sys_ram = False
            if is_video:
                try:
                    import gc as _gc, comfy.model_management as _mm, comfy.memory_management as _mem, comfy.system_memory as _sysmem
                    _ram_tot = _sysmem.virtual_memory_total()
                    low_sys_ram = (0 < _ram_tot < 80 * (1024 ** 3))
                    if low_sys_ram:
                        _mm.sync_all_offload_streams()
                        _mm.synchronize()
                        _self_m_id = id(getattr(self.patcher, "model", None))
                        _self_uuid = getattr(self.patcher, "clone_base_uuid", None)
                        _freed = 0
                        for _lm in list(_mm.current_loaded_models):
                            _mp = _lm.model
                            if _mp is not None and getattr(_mp, "is_dynamic", lambda: False)():
                                if id(getattr(_mp, "model", None)) != _self_m_id and getattr(_mp, "clone_base_uuid", None) != _self_uuid:
                                    _freed += _mp.partially_unload_ram(10**18)
                        _mem.extra_ram_release(max(_mem.RAM_CACHE_HEADROOM, 24 * (1024 ** 3)), free_active=True)
                        _gc.collect()
                        _mm.soft_empty_cache()
                        if _freed >= 128 * (1024 ** 2):
                            _avail_gb = _sysmem.virtual_memory_available() / (1024 ** 3)
                            print(f"🎬 [视频解码前内存清场] 已释放 {_freed / (1024 ** 3):.2f} GB 锁页缓存，当前可用系统 RAM: {_avail_gb:.1f} GB", flush=True)
                except Exception:
                    pass
            try:
                return orig_decode(self, samples_in, vae_options=vae_options)
            finally:
                if is_video and low_sys_ram:
                    try:
                        import gc as _gc, comfy.model_management as _mm
                        if getattr(self.patcher, "is_dynamic", lambda: False)():
                            _mm.sync_all_offload_streams()
                            _mm.synchronize()
                            self.patcher.partially_unload_ram(10**18)
                        _gc.collect()
                    except Exception:
                        pass
        vae_cls.decode = _guarded_vae_decode

def _install_tunnel_auth_guard(srv_mod):
    if not _TUNNEL_ACCESS_KEY:
        return
    ps_cls = getattr(srv_mod, "PromptServer", None)
    if ps_cls is None:
        return
    import hmac, hashlib, urllib.parse
    from aiohttp import web

    _cookie_name = "_comfy_colab_auth"
    _cookie_sig = hashlib.sha256(("comfytv-colab:" + _TUNNEL_ACCESS_KEY).encode("utf-8")).hexdigest()

    @web.middleware
    async def _colab_tunnel_gate(request, handler):
        host_only = (request.host or "").split(":")[0].lower()
        if (
            host_only in ("127.0.0.1", "localhost", "::1")
            and not request.headers.get("Cf-Connecting-Ip")
            and not request.headers.get("X-Forwarded-Host")
            and not request.headers.get("X-Forwarded-For")
        ):
            return await handler(request)
        if request.method == "OPTIONS":
            return await handler(request)

        def _is_https_req(req):
            return (
                req.scheme == "https"
                or "https" in req.headers.get("X-Forwarded-Proto", "").lower()
                or bool(req.headers.get("Cf-Visitor"))
            )

        q_key = request.query.get("comfy_key", "")
        if q_key and hmac.compare_digest(q_key, _TUNNEL_ACCESS_KEY):
            clean_q = [(k, v) for k, v in request.query.items() if k != "comfy_key"]
            clean_url = request.path + ("?" + urllib.parse.urlencode(clean_q) if clean_q else "")
            resp = web.HTTPFound(location=clean_url or "/")
            resp.set_cookie(
                _cookie_name, _cookie_sig, httponly=True,
                secure=_is_https_req(request), samesite="Lax", path="/", max_age=86400,
            )
            return resp

        if request.path == "/__comfy_unlock" and request.method == "POST":
            data = await request.post()
            submitted = str(data.get("key") or "").strip()
            if submitted and hmac.compare_digest(submitted, _TUNNEL_ACCESS_KEY):
                resp = web.HTTPFound(location="/")
                resp.set_cookie(
                    _cookie_name, _cookie_sig, httponly=True,
                    secure=_is_https_req(request), samesite="Lax", path="/", max_age=86400,
                )
                return resp

        c_val = request.cookies.get(_cookie_name, "")
        if c_val and hmac.compare_digest(c_val, _cookie_sig):
            return await handler(request)

        accept = request.headers.get("Accept", "")
        if request.method == "GET" and "text/html" in accept and not request.headers.get("Upgrade"):
            html = (
                "<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
                "<title>ComfyTV Colab 安全门禁</title>"
                "<style>body{background:#0f1115;color:#e5e7eb;font-family:system-ui,sans-serif;display:flex;align-items:center;justify-content:center;height:100vh;margin:0}"
                ".box{background:#181b22;padding:28px 32px;border-radius:14px;border:1px solid #2a2f3a;max-width:380px;width:90%;box-shadow:0 12px 32px rgba(0,0,0,.45)}"
                "h3{margin:0 0 10px;font-size:18px}p{margin:0 0 16px;font-size:13px;color:#9ca3af;line-height:1.5}"
                "input{width:100%;box-sizing:border-box;padding:10px 12px;border-radius:8px;border:1px solid #374151;background:#0f1115;color:#fff;margin-bottom:12px}"
                "button{width:100%;padding:10px;border:0;border-radius:8px;background:#3b82f6;color:#fff;font-weight:600;cursor:pointer}</style></head>"
                "<body><form class='box' method='post' action='/__comfy_unlock'>"
                "<h3>🔒 ComfyTV 公网隧道门禁</h3>"
                "<p>请直接点击 Colab 输出框里带 <code>?comfy_key=...</code> 的专属链接进入，或在下方粘贴本次访问口令：</p>"
                "<input type='password' name='key' placeholder='粘贴 comfy_key 口令' autofocus required>"
                "<button type='submit'>解锁进入工作台</button></form></body></html>"
            )
            return web.Response(text=html, status=401, content_type="text/html")
        return web.json_response({"error": "Unauthorized tunnel access"}, status=401)

    orig_init = ps_cls.__init__
    def _guarded_ps_init(self, *args, **kwargs):
        orig_init(self, *args, **kwargs)
        try:
            self.app.middlewares.insert(0, _colab_tunnel_gate)
            print("🔒 [公网防盗刷门禁] 已在隧道入口激活一次性会话锁（本人点专属链接秒进，外人访问 401 拦截）！", flush=True)
        except Exception as e:
            print(f"⚠️ [公网门禁挂载提示] {e}", flush=True)
    ps_cls.__init__ = _guarded_ps_init

_HOOK_TARGETS = {
    "folder_paths": _install_ssd_cache,
    "comfy.storage": _install_fast_storage_patch,
    "comfy.model_management": _install_ram_guard,
    "comfy.sd": _install_vae_decode_guard,
    "server": _install_tunnel_auth_guard,
}

class _ColabRuntimeHooks(importlib.abc.MetaPathFinder):
    def __init__(self):
        self._busy = set()
        self._patched = set()

    def find_spec(self, fullname, path, target=None):
        if fullname not in _HOOK_TARGETS or fullname in self._patched or fullname in self._busy:
            return None
        self._busy.add(fullname)
        try:
            for finder in list(sys.meta_path):
                if finder is self:
                    continue
                fn = getattr(finder, "find_spec", None)
                if fn:
                    spec = fn(fullname, path, target)
                    if spec is not None and spec.loader is not None:
                        orig_exec = spec.loader.exec_module
                        hook_fn = _HOOK_TARGETS[fullname]
                        def _wrapped_exec(module, _orig=orig_exec, _hook=hook_fn, _name=fullname):
                            _orig(module)
                            self._patched.add(_name)
                            _hook(module)
                            if len(self._patched) >= len(_HOOK_TARGETS) and self in sys.meta_path:
                                sys.meta_path.remove(self)
                        spec.loader.exec_module = _wrapped_exec
                        return spec
        finally:
            self._busy.discard(fullname)
        return None

comfy_cwd = os.getcwd()
if comfy_cwd not in sys.path:
    sys.path.insert(0, comfy_cwd)
sys.meta_path.insert(0, _ColabRuntimeHooks())
main_py = os.path.join(comfy_cwd, "main.py")
sys.argv[0] = main_py
runpy.run_path(main_py, run_name="__main__")
'''


# ---------------------------------------------------------------------------
# 7. Step 1 / Step 3 / Step 4 统一入口
# ---------------------------------------------------------------------------
def _stop_comfy_processes(wait_sec: float = 5.0) -> None:
    """优雅终止残留的 ComfyUI 启动进程并等待其真正退出，避免端口冲突或写盘竞态。"""
    subprocess.run("pkill -f 'launch_comfy_ssd.py' || true", shell=True)
    deadline = time.time() + max(0.0, wait_sec)
    while time.time() < deadline:
        chk = subprocess.run(
            "pgrep -f 'launch_comfy_ssd.py'",
            shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        if chk.returncode != 0:
            return
        time.sleep(0.25)
    subprocess.run("pkill -9 -f 'launch_comfy_ssd.py' || true", shell=True)
    time.sleep(0.3)


def _detect_comfytv_version(run_comfy_dir: str) -> tuple[int, int, int] | None:
    if not run_comfy_dir:
        return None
    tv_dir = os.path.join(run_comfy_dir, "custom_nodes", "ComfyTV")
    for fn, pattern in (
        ("pyproject.toml", r'(?m)^\s*version\s*=\s*"(\d+)\.(\d+)\.(\d+)"'),
        ("package.json", r'"version"\s*:\s*"(\d+)\.(\d+)\.(\d+)"'),
    ):
        txt = _read_text_stripped(os.path.join(tv_dir, fn))
        if txt:
            m = re.search(pattern, txt)
            if m:
                return (int(m.group(1)), int(m.group(2)), int(m.group(3)))
    return None


def _align_frontend_to_comfyui_reqs(run_comfy_dir: str) -> None:
    if not run_comfy_dir:
        return
    req_path = os.path.join(run_comfy_dir, "requirements.txt")
    if not os.path.isfile(req_path):
        return
    try:
        import importlib.metadata as im

        cur_fe = im.version("comfyui-frontend-package")
    except Exception:
        cur_fe = ""
    try:
        req_fe_m = re.search(
            r"comfyui-frontend-package==([0-9.]+)",
            open(req_path, encoding="utf-8", errors="ignore").read(),
        )
        if req_fe_m and cur_fe != req_fe_m.group(1):
            want_fe = req_fe_m.group(1)
            print(f"🔄 正在对齐 ComfyUI 官方推荐前端包: {cur_fe or '未安装'} -> {want_fe}...")
            pkg = f"comfyui-frontend-package=={want_fe}"
            r_align = subprocess.run(["uv", "pip", "install", "--system", "-q", pkg])
            if r_align.returncode != 0:
                subprocess.run([sys.executable, "-m", "pip", "install", "-q", pkg], check=True)
    except Exception:
        pass


def _ensure_comfytv_safe_frontend(
    install_comfytv: bool,
    run_comfy_dir: str = "",
    comfytv_ver: tuple[int, int, int] | None = None,
) -> None:
    if not install_comfytv or not COMFYTV_SAFE_FRONTEND_VERSION:
        _align_frontend_to_comfyui_reqs(run_comfy_dir)
        return
    ver = comfytv_ver if comfytv_ver is not None else _detect_comfytv_version(run_comfy_dir)
    if ver is not None and ver >= COMFYTV_FRONTEND_161_FIXED_MIN_VERSION:
        ver_str = ".".join(str(x) for x in ver)
        print(f"✅ [ComfyTV 界面兼容] 检测到 ComfyTV v{ver_str}（已原生支持前端 1.61+），自动解除 1.59.15 锁定！")
        _align_frontend_to_comfyui_reqs(run_comfy_dir)
        return
    try:
        import importlib.metadata as im

        cur_fe = im.version("comfyui-frontend-package")
    except Exception:
        cur_fe = ""
    if cur_fe == COMFYTV_SAFE_FRONTEND_VERSION:
        return
    ver_note = f"ComfyTV v{'.'.join(str(x) for x in ver)}" if ver else "当前 ComfyTV"
    print(
        f"🛡️ [ComfyTV 界面兼容锁定] 检测到 {ver_note} (< 1.18.10)，正在将前端包校准为 comfyui-frontend-package=={COMFYTV_SAFE_FRONTEND_VERSION}"
        f"（当前 {cur_fe or '未安装'}；保留 ComfyUI v0.48+ 后端降显存与加速，升级到 ComfyTV v1.18.10+ 后将自动解锁）..."
    )
    pkg = f"comfyui-frontend-package=={COMFYTV_SAFE_FRONTEND_VERSION}"
    ret = subprocess.run(["uv", "pip", "install", "--system", "-q", pkg])
    if ret.returncode != 0:
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", pkg], check=True)


def run_step1(
    drive_folder_name: str = "ComfyUI_Ultra",
    install_comfytv: bool = True,
    restore_custom_node_deps: bool = True,
    update_comfytv: bool = True,
    update_comfyui: bool = True,
    remote_sha: str = "",
) -> None:
    import psutil

    os.environ.pop("UV_CACHE_DIR", None)

    print("=" * 56)
    ram_gb = psutil.virtual_memory().total / (1024 ** 3)
    has_gpu = False
    if shutil.which("nvidia-smi"):
        gpu_check = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"],
            capture_output=True, text=True,
        )
        if gpu_check.returncode == 0:
            has_gpu = True
            print(f"✅ GPU: {gpu_check.stdout.strip()} | RAM: {ram_gb:.1f} GB")
    if not has_gpu:
        print(f"ℹ️ 当前为 CPU 维护模式（RAM: {ram_gb:.1f} GB）：可正常安装/更新云盘中的 ComfyUI 与定制套件；跑图时再切 L4 / A100 / G4。")

    ensure_drive_mounted()
    base_dir = f"/content/drive/MyDrive/{drive_folder_name}"
    comfy_dir = f"{base_dir}/ComfyUI"
    os.makedirs(base_dir, exist_ok=True)

    if not shutil.which("uv"):
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "uv"], check=True)

    if not os.path.exists(f"{comfy_dir}/main.py"):
        sync_comfyui_via_nvme(comfy_dir, action_label="安装")
    elif update_comfyui:
        sync_comfyui_via_nvme(comfy_dir, action_label="更新")
    else:
        print(f"✅ ComfyUI 本体已就绪：{comfy_dir}")

    manager_dir = f"{comfy_dir}/custom_nodes/ComfyUI-Manager"
    if os.path.exists(manager_dir):
        shutil.rmtree(manager_dir, ignore_errors=True)

    comfytv_ver: tuple[int, int, int] | None = None
    if install_comfytv:
        target_run_dir = "/content/ComfyUI_local" if os.path.isdir("/content/ComfyUI_local") else "/content/_step1_enterprise_tmp"
        os.makedirs(target_run_dir, exist_ok=True)
        ensure_enterprise_bundle_ready(
            comfy_dir=comfy_dir,
            run_comfy_dir=target_run_dir,
            smart_ssd=True,
            install=True,
            update=update_comfytv,
            remote_sha=remote_sha,
        )
        comfytv_ver = _detect_comfytv_version(target_run_dir)
        if target_run_dir == "/content/_step1_enterprise_tmp":
            shutil.rmtree(target_run_dir, ignore_errors=True)

    os.makedirs(f"{comfy_dir}/user/default/workflows", exist_ok=True)

    if has_gpu:
        print("⚡ 正在校验并安装 Python 依赖...")
        req_src_dir = "/content/ComfyUI_local" if os.path.isfile("/content/ComfyUI_local/requirements.txt") else comfy_dir
        req_args = ["-r", f"{req_src_dir}/requirements.txt"]
        if os.path.exists(f"{req_src_dir}/manager_requirements.txt"):
            req_args += ["-r", f"{req_src_dir}/manager_requirements.txt"]
        ret = subprocess.run(["uv", "pip", "install", "--system", "-q", *req_args])
        if ret.returncode != 0:
            subprocess.run([sys.executable, "-m", "pip", "install", "-q", *req_args], check=True)
        subprocess.run(["uv", "pip", "install", "--system", "-q", "-U", "google-genai>=3.5.0", "google-auth", "httpx", "requests"], check=False)

        if restore_custom_node_deps:
            for req in glob.glob(f"{comfy_dir}/custom_nodes/*/requirements.txt"):
                subprocess.run(["uv", "pip", "install", "--system", "-q", "-r", req], check=False)
        _ensure_comfytv_safe_frontend(install_comfytv, req_src_dir, comfytv_ver=comfytv_ver)
    else:
        print("⏭️ CPU 维护模式跳过临时 Python 依赖安装（切回 GPU 跑【步骤 3】时会自动恢复依赖）。")

    print("=" * 56)
    print("🎉 环境就绪，" + ("请直接运行【步骤 3】启动！" if has_gpu else "云盘更新完成，切回 GPU 后运行【步骤 3】启动！"))


def _build_comfy_cli_tokens(
    raw_extra: str,
    cli_txt: str | None,
    has_cuda: bool,
    cc_major: int,
    vram_gb: float,
    rec_cache_act: float,
    rec_cache_inact: float,
) -> list[str]:
    def _fmt_gb(val):
        return str(int(val)) if float(val).is_integer() else f"{float(val):.1f}"

    raw_tokens = shlex.split(raw_extra or "")
    out: list[str] = []
    want_cache_ram = False
    i = 0
    while i < len(raw_tokens):
        tok = raw_tokens[i]
        if tok == "--cache-ram" or tok.startswith("--cache-ram="):
            want_cache_ram = True
            i += 1
            while i < len(raw_tokens) and re.match(r"^\d+(?:\.\d+)?$", raw_tokens[i]):
                i += 1
            continue
        if (not has_cuda or cc_major < 8) and tok in (
            "--bf16-unet", "--bf16-vae", "--fp8_e4m3fn-unet", "--fp8_e5m2-unet",
            "--fp8_e4m3fn-text-enc", "--fp8_e5m2-text-enc",
        ):
            i += 1
            continue
        out.append(tok)
        i += 1

    vram_flags = {"--highvram", "--gpu-only", "--normalvram", "--lowvram", "--novram", "--cpu"}
    if not any(t in vram_flags for t in out):
        if not has_cuda:
            out.append("--cpu")
        elif vram_gb < 20.0 and (cli_txt is None or "--lowvram" in cli_txt):
            out.append("--lowvram")

    if cli_txt is not None and "--enable-compress-response-body" in cli_txt and "--enable-compress-response-body" not in out:
        out.append("--enable-compress-response-body")

    if want_cache_ram and (cli_txt is None or "--cache-ram" in cli_txt):
        out.extend(["--cache-ram", _fmt_gb(rec_cache_act), _fmt_gb(rec_cache_inact)])

    return out


def run_step3(config: dict[str, Any]) -> None:
    import psutil
    import torch

    os.environ.pop("UV_CACHE_DIR", None)

    drive_folder_name = str(config.get("DRIVE_FOLDER_NAME", "ComfyUI_Ultra"))
    smart_ssd_cache = bool(config.get("SMART_SSD_CACHE", True))
    install_comfytv = bool(config.get("INSTALL_COMFYTV", True))
    update_comfytv = bool(config.get("UPDATE_COMFYTV", True))
    install_indextts = bool(config.get("INSTALL_INDEXTTS", True))
    auto_dl_indextts = bool(config.get("AUTO_DOWNLOAD_INDEXTTS_MODELS", True))
    install_qwentts = bool(config.get("INSTALL_QWENTTS", True))
    auto_dl_qwentts = bool(config.get("AUTO_DOWNLOAD_QWENTTS_MODELS", True))
    enable_google_ent = bool(config.get("ENABLE_GOOGLE_ENTERPRISE", True))
    protect_public_tunnel = bool(config.get("PROTECT_PUBLIC_TUNNEL", True))
    enable_hybrid_adapt = bool(config.get("ENABLE_HYBRID_B30_49_WORKFLOWS", True))
    hybrid_full_steps = int(config.get("HYBRID_FULL_STEPS", 24))
    hybrid_precision_mode = str(config.get("HYBRID_PRECISION_MODE", "auto (G4用BF16 / L4用INT8)"))
    auto_shutdown_minutes = int(config.get("AUTO_SHUTDOWN_MINUTES", 0))
    auto_restart_on_crash = bool(config.get("AUTO_RESTART_ON_CRASH", True))
    restore_deps_on_start = bool(config.get("RESTORE_CUSTOM_NODE_DEPS_ON_START", True))
    auto_renew_lhr = bool(config.get("AUTO_RENEW_LHR_BACKUP", False))
    extra_args = str(config.get("EXTRA_ARGS", "--enable-cors-header --enable-manager --cache-ram 24 38"))
    remote_sha = str(config.get("REMOTE_SHA", ""))

    # 1. 挂载云盘
    ensure_drive_mounted()
    comfy_dir = f"/content/drive/MyDrive/{drive_folder_name}/ComfyUI"
    if not os.path.exists(f"{comfy_dir}/main.py"):
        raise RuntimeError("❌ 云盘中尚未安装 ComfyUI，首次使用请先运行一次【步骤 1】！")

    # 2. 全机型硬件档位识别
    has_cuda = torch.cuda.is_available()
    gpu_name = "CPU"
    vram_gb = 0.0
    cc_major, cc_minor = 0, 0
    sys_ram_gb = psutil.virtual_memory().total / (1024 ** 3)
    if has_cuda:
        props = torch.cuda.get_device_properties(0)
        gpu_name = props.name
        vram_gb = props.total_memory / (1024 ** 3)
        cc_major, cc_minor = props.major, props.minor

    if not has_cuda:
        gpu_tier, gpu_tier_label = "cpu", "CPU 零算力画布编排档"
    elif vram_gb >= 45.0 and cc_major >= 8:
        gpu_tier, gpu_tier_label = "flagship", "旗舰满血智能显存档 (G4/H100/A100-80G)"
    elif vram_gb >= 20.0 and cc_major >= 8:
        gpu_tier, gpu_tier_label = "mainstream", "主力动态显存档 (L4/A100-40G)"
    else:
        gpu_tier, gpu_tier_label = "compat_low", "小显存/旧架构兼容档 (T4 等轻量测试模式)"

    if sys_ram_gb < 20.0:
        ram_tier_label = f"小内存防爆档 ({sys_ram_gb:.1f} GB)"
        rec_cache_act = max(2.5, round(sys_ram_gb * 0.35, 1))
        rec_cache_inact = min(round(sys_ram_gb * 0.80, 1), max(rec_cache_act + 1.5, round(sys_ram_gb * 0.65, 1)))
    elif sys_ram_gb < 40.0:
        ram_tier_label = f"中等内存均衡档 ({sys_ram_gb:.1f} GB)"
        rec_cache_act = round(sys_ram_gb * 0.32, 1)
        rec_cache_inact = round(sys_ram_gb * 0.62, 1)
    elif sys_ram_gb < 80.0:
        ram_tier_label = f"高内存主力档 ({sys_ram_gb:.1f} GB)"
        rec_cache_act = min(24.0, round(sys_ram_gb * 0.45, 1)) if sys_ram_gb < 50.0 else 24
        rec_cache_inact = min(38.0, round(sys_ram_gb * 0.72, 1)) if sys_ram_gb < 50.0 else 38
    elif sys_ram_gb < 120.0:
        ram_tier_label = f"大内存旗舰档 ({sys_ram_gb:.1f} GB)"
        rec_cache_act, rec_cache_inact = 24, 48
    else:
        ram_tier_label = f"超大内存旗舰档 ({sys_ram_gb:.1f} GB)"
        rec_cache_act, rec_cache_inact = 36, 72

    print("=" * 68)
    if gpu_tier == "cpu":
        print(f"💡 硬件识别：未分配 GPU（纯 CPU 运行时） | 系统内存: {sys_ram_gb:.1f} GB")
        print(f"🧭 自动分流：【{gpu_tier_label}】+【{ram_tier_label}】")
        print("   • 已自动切换 --cpu 零算力模式：可正常进入 ComfyTV 搭分镜、改提示词与管理素材。")
    elif gpu_tier == "flagship":
        print(f"🚀 硬件识别：{gpu_name} ({vram_gb:.1f} GB 显存, sm_{cc_major}{cc_minor}) | 系统内存: {sys_ram_gb:.1f} GB")
        print(f"🧭 自动分流：【{gpu_tier_label}】+【{ram_tier_label}】")
        print(f"   • 已启用 BF16 满血画质 + 智能动态显存 (comfy-aimdo) + 内存热缓存 (--cache-ram {rec_cache_act}/{rec_cache_inact} GB)！")
    elif gpu_tier == "mainstream":
        print(f"✅ 硬件识别：{gpu_name} ({vram_gb:.1f} GB 显存, sm_{cc_major}{cc_minor}) | 系统内存: {sys_ram_gb:.1f} GB")
        print(f"🧭 自动分流：【{gpu_tier_label}】+【{ram_tier_label}】")
        print("   • 已启用原生动态显存 + 本地高速盘零拷贝 + 四重防爆内存守护！")
    else:
        print(f"⚠️ 硬件识别：{gpu_name} ({vram_gb:.1f} GB 显存, sm_{cc_major}{cc_minor}) | 系统内存: {sys_ram_gb:.1f} GB")
        print(f"🧭 自动分流：【{gpu_tier_label}】+【{ram_tier_label}】")
        arch_tip = "（旧架构不支持原生 BF16/FP8/NVFP4）" if cc_major < 8 else ""
        print(f"   • 已自动启用小显存流式模式 (--lowvram){arch_tip} + 内存缓存校准 ({rec_cache_act}/{rec_cache_inact} GB)。")
    print("=" * 68)

    # 3. 构建本地高速 NVMe 运行镜像 + 单包托管同步 + SQLite 安全持久化
    legacy_mgr = f"{comfy_dir}/custom_nodes/ComfyUI-Manager"
    if os.path.exists(legacy_mgr):
        shutil.rmtree(legacy_mgr, ignore_errors=True)

    run_comfy_dir = comfy_dir
    if smart_ssd_cache:
        run_comfy_dir = "/content/ComfyUI_local"
        if os.path.isdir(f"{run_comfy_dir}/custom_nodes"):
            sync_custom_nodes_to_drive(f"{run_comfy_dir}/custom_nodes", f"{comfy_dir}/custom_nodes")
        if os.path.isdir(f"{run_comfy_dir}/user") and not os.path.islink(f"{run_comfy_dir}/user"):
            sync_user_state_to_drive(f"{run_comfy_dir}/user", f"{comfy_dir}/user", force=True)

        t_sync = time.time()
        print("⚡ 正在将 ComfyUI 核心与定制套件镜像至本地高速固态盘...")
        os.makedirs(run_comfy_dir, exist_ok=True)
        os.makedirs(os.path.join(run_comfy_dir, "temp"), exist_ok=True)
        os.makedirs(os.path.join(comfy_dir, "custom_nodes"), exist_ok=True)

        for persist_dir in ("models", "output", "input"):
            d_target = os.path.join(comfy_dir, persist_dir)
            os.makedirs(d_target, exist_ok=True)
            _ensure_symlink(os.path.join(run_comfy_dir, persist_dir), d_target)

        # 混合加速 user 目录：
        # - user/default 与 user/comfytv/skills 软链云盘实时同步
        # - user/comfytv/data.db 与 user/comfytv/workflows 放在本地 NVMe（杜绝 SQLite 锁死 + 消除 DirectorStudio 20 秒 Drive I/O 卡顿）
        drive_user_dir = os.path.join(comfy_dir, "user")
        local_user_dir = os.path.join(run_comfy_dir, "user")
        os.makedirs(os.path.join(drive_user_dir, "default", "workflows"), exist_ok=True)
        os.makedirs(os.path.join(drive_user_dir, "comfytv", "workflows"), exist_ok=True)
        os.makedirs(os.path.join(drive_user_dir, "comfytv", "skills"), exist_ok=True)
        if os.path.islink(local_user_dir):
            os.unlink(local_user_dir)
        os.makedirs(os.path.join(local_user_dir, "comfytv"), exist_ok=True)

        for entry in os.listdir(drive_user_dir):
            if entry == "comfytv" or entry.endswith(".tmp_sync"):
                continue
            src_e = os.path.join(drive_user_dir, entry)
            dst_e = os.path.join(local_user_dir, entry)
            if entry.endswith((".db", ".sqlite", ".sqlite3")):
                if not os.path.exists(dst_e):
                    shutil.copy2(src_e, dst_e)
                    for suf in ("-wal", "-shm"):
                        if os.path.exists(src_e + suf):
                            shutil.copy2(src_e + suf, dst_e + suf)
                    _SYNCED_DB_FP[dst_e] = _db_fingerprint(dst_e)
            elif entry.endswith(("-wal", "-shm", "-journal")):
                continue
            else:
                _ensure_symlink(dst_e, src_e)

        drive_tv_user = os.path.join(drive_user_dir, "comfytv")
        local_tv_user = os.path.join(local_user_dir, "comfytv")
        _pruned_drive_wfs = _prune_retired_comfytv_workflows(os.path.join(drive_tv_user, "workflows"))
        _prune_retired_comfytv_workflows(os.path.join(local_tv_user, "workflows"))
        if _pruned_drive_wfs:
            print(f"🧹 已自动清理云盘中 {_pruned_drive_wfs} 个旧版/重复 ComfyTV 视频工作流文件")
        wf_copy_pairs: list[tuple[str, str]] = []
        for entry in os.listdir(drive_tv_user):
            if entry.endswith(".tmp_sync"):
                continue
            src_e = os.path.join(drive_tv_user, entry)
            dst_e = os.path.join(local_tv_user, entry)
            if entry == "workflows" and os.path.isdir(src_e):
                if os.path.islink(dst_e):
                    os.unlink(dst_e)
                os.makedirs(dst_e, exist_ok=True)
                for r, ds, fs in os.walk(src_e):
                    ds[:] = [d for d in ds if d != "__pycache__"]
                    rel_w = os.path.relpath(r, src_e)
                    t_dir = dst_e if rel_w == "." else os.path.join(dst_e, rel_w)
                    os.makedirs(t_dir, exist_ok=True)
                    for fn in fs:
                        if fn.endswith((".pyc", ".tmp_sync")):
                            continue
                        wf_copy_pairs.append((os.path.join(r, fn), os.path.join(t_dir, fn)))
            elif os.path.isdir(src_e):
                _ensure_symlink(dst_e, src_e)
            elif entry.endswith((".db", ".sqlite", ".sqlite3")):
                if not os.path.exists(dst_e):
                    shutil.copy2(src_e, dst_e)
                    for suf in ("-wal", "-shm"):
                        if os.path.exists(src_e + suf):
                            shutil.copy2(src_e + suf, dst_e + suf)
                    _SYNCED_DB_FP[dst_e] = _db_fingerprint(dst_e)
            elif entry.endswith(("-wal", "-shm", "-journal")):
                continue
            else:
                if not os.path.exists(dst_e):
                    shutil.copy2(src_e, dst_e)

        def _fast_mirror_file(pair):
            s, d = pair
            try:
                st = os.stat(s)
                if st.st_size >= 50 * 1024 * 1024:
                    if os.path.islink(d):
                        if os.readlink(d) == s:
                            return
                        os.unlink(d)
                    elif os.path.exists(d):
                        return
                    os.symlink(s, d)
                    return
                if os.path.islink(d):
                    os.unlink(d)
                elif os.path.exists(d):
                    dst_st = os.stat(d)
                    if dst_st.st_size == st.st_size and int(dst_st.st_mtime) >= int(st.st_mtime):
                        return
                shutil.copy2(s, d)
            except OSError:
                pass

        if wf_copy_pairs:
            with ThreadPoolExecutor(max_workers=16) as pool:
                list(pool.map(_fast_mirror_file, wf_copy_pairs))

        drive_core_tar = os.path.join(comfy_dir, "_comfyui_core.tar")
        core_ready = False
        if os.path.isfile(drive_core_tar):
            try:
                if os.path.getmtime(drive_core_tar) >= os.path.getmtime(os.path.join(comfy_dir, "main.py")) - 10:
                    local_main = os.path.join(run_comfy_dir, "main.py")
                    if os.path.isfile(local_main) and os.path.getmtime(local_main) >= os.path.getmtime(drive_core_tar) - 2:
                        core_ready = True
                    elif _safe_extract_tar(drive_core_tar, run_comfy_dir) and os.path.isfile(local_main):
                        core_ready = True
            except OSError:
                core_ready = False

        copy_tasks: list[tuple[str, str]] = []
        skip_top = {
            "models", "output", "input", "user", "temp", ".git", "__pycache__",
            "_comfyui_core.tar", "_comfyui_core.tar.tmp",
            "_comfyui_core_manifest.json", "_comfyui_core_manifest.json.tmp",
        }
        walk_base = os.path.join(comfy_dir, "custom_nodes") if core_ready else comfy_dir
        if os.path.isdir(walk_base):
            for root, dirs, files in os.walk(walk_base):
                rel = os.path.relpath(root, comfy_dir)
                if rel == ".":
                    dirs[:] = [d for d in dirs if d not in skip_top and not d.startswith("._git_trash")]
                elif rel == "custom_nodes":
                    dirs[:] = [d for d in dirs if d != "__pycache__" and d not in _MANAGED_CUSTOM_NODES]
                else:
                    dirs[:] = [d for d in dirs if d != "__pycache__"]
                dst_dir = run_comfy_dir if rel == "." else os.path.join(run_comfy_dir, rel)
                os.makedirs(dst_dir, exist_ok=True)
                for fn in files:
                    if fn.endswith(".pyc") or (rel == "." and fn in skip_top) or (rel == "custom_nodes" and fn in _MANAGED_CUSTOM_NODES):
                        continue
                    copy_tasks.append((os.path.join(root, fn), os.path.join(dst_dir, fn)))

        if copy_tasks:
            with ThreadPoolExecutor(max_workers=16) as pool:
                list(pool.map(_fast_mirror_file, copy_tasks))

        if not core_ready and os.path.isfile(os.path.join(run_comfy_dir, "main.py")):
            def _bg_pack_core(local_root: str, dst_tar: str, drive_root: str):
                tmp_t = "/tmp/_comfyui_core_bg.tar"
                excl = {"models", "output", "input", "user", "temp", "custom_nodes", ".git", "__pycache__"}
                try:
                    if os.path.exists(tmp_t):
                        os.remove(tmp_t)
                    with tarfile.open(tmp_t, "w") as tf:
                        for r, ds, fs in os.walk(local_root):
                            rd = os.path.relpath(r, local_root)
                            if rd == ".":
                                ds[:] = [d for d in ds if d not in excl and not d.startswith("._git_trash")]
                            else:
                                ds[:] = [d for d in ds if d != "__pycache__"]
                            for fn in fs:
                                if fn.endswith((".pyc", ".log")) or (rd == "." and fn in excl):
                                    continue
                                sf = os.path.join(r, fn)
                                if not os.path.islink(sf):
                                    tf.add(sf, arcname=os.path.relpath(sf, local_root).replace(os.sep, "/"))
                    _atomic_copy_to_drive(tmp_t, dst_tar)
                    lg = os.path.join(drive_root, ".git")
                    if os.path.isdir(lg):
                        shutil.rmtree(lg, ignore_errors=True)
                except Exception:
                    pass
                finally:
                    if os.path.exists(tmp_t):
                        try:
                            os.remove(tmp_t)
                        except OSError:
                            pass

            threading.Thread(target=_bg_pack_core, args=(run_comfy_dir, drive_core_tar, comfy_dir), daemon=True).start()

        # 统一部署/按 SHA 极速更新：ComfyTV + ComfyUI-Director-Studio + ComfyUI-Google-Enterprise + patches
        ensure_enterprise_bundle_ready(
            comfy_dir, run_comfy_dir, smart_ssd=True,
            install=install_comfytv, update=update_comfytv, remote_sha=remote_sha,
        )
        # 同步部署双 TTS 引擎并自动写入仓库同款 17 项兼容/桥接补丁
        _ensure_tts_plugin_ready(
            comfy_dir, run_comfy_dir, True,
            plugin_name="ComfyUI-Index-TTS",
            repo_url="https://github.com/chenpipi0807/ComfyUI-Index-TTS.git",
            cache_tar_name="_indextts_cache.tar",
            validator=_indextts_is_valid,
            display_label="🎙️ IndexTTS-2.5 配音插件",
            install=install_indextts,
        )
        _ensure_tts_plugin_ready(
            comfy_dir, run_comfy_dir, True,
            plugin_name="ComfyUI-QwenTTS",
            repo_url="https://github.com/1038lab/ComfyUI-QwenTTS.git",
            cache_tar_name="_qwentts_cache.tar",
            validator=_qwentts_is_valid,
            display_label="✨ Qwen3-TTS 许愿捏音色与克隆插件",
            install=install_qwentts,
        )

        os.makedirs(f"{run_comfy_dir}/custom_nodes", exist_ok=True)
        _STATE["tracked_plugins"] = {
            x for x in os.listdir(f"{run_comfy_dir}/custom_nodes")
            if x != "__pycache__" and x not in _MANAGED_CUSTOM_NODES
        }
        print(f"✅ 本地 SSD 运行环境就绪（耗时 {time.time()-t_sync:.1f} 秒）")
    else:
        _prune_retired_comfytv_workflows(os.path.join(comfy_dir, "user", "comfytv", "workflows"))
        ensure_enterprise_bundle_ready(
            comfy_dir, comfy_dir, smart_ssd=False,
            install=install_comfytv, update=update_comfytv, remote_sha=remote_sha,
        )
        _ensure_tts_plugin_ready(
            comfy_dir, comfy_dir, False,
            plugin_name="ComfyUI-Index-TTS",
            repo_url="https://github.com/chenpipi0807/ComfyUI-Index-TTS.git",
            cache_tar_name="_indextts_cache.tar",
            validator=_indextts_is_valid,
            display_label="🎙️ IndexTTS-2.5 配音插件",
            install=install_indextts,
        )
        _ensure_tts_plugin_ready(
            comfy_dir, comfy_dir, False,
            plugin_name="ComfyUI-QwenTTS",
            repo_url="https://github.com/1038lab/ComfyUI-QwenTTS.git",
            cache_tar_name="_qwentts_cache.tar",
            validator=_qwentts_is_valid,
            display_label="✨ Qwen3-TTS 许愿捏音色与克隆插件",
            install=install_qwentts,
        )
        if install_comfytv:
            print("ℹ️ 提示：建议保持勾选 SMART_SSD_CACHE，可让 ComfyTV 单包秒开并避免 SQLite 在云盘锁死。")

    if install_comfytv and enable_hybrid_adapt:
        _adapt_hybrid_b30_49_for_hardware(
            comfy_dir, run_comfy_dir, vram_gb, hybrid_precision_mode,
            full_steps=hybrid_full_steps, cc_major=cc_major,
        )

    # 4. 校验 Python 依赖与 ffmpeg
    if not shutil.which("uv"):
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "uv"], check=True)

    if install_comfytv and not shutil.which("ffmpeg"):
        print("🎬 正在安装 ffmpeg（ComfyTV 视频/音频时间轴导出依赖）...")
        try:
            subprocess.run(
                "apt-get update -o Acquire::http::Timeout=5 -qq && apt-get install -y -qq ffmpeg",
                shell=True, timeout=45, check=False,
            )
        except subprocess.TimeoutExpired:
            print("⚠️ apt 响应超时，跳过 ffmpeg 自动安装。")

    need_install = False
    try:
        import comfy_aimdo  # noqa: F401
        import comfyui_manager  # noqa: F401
    except ImportError:
        need_install = True

    if need_install:
        print("⚡ 正在使用 uv 极速恢复 Python 核心依赖（约 8~15 秒）...")
        core_reqs = ["-r", f"{run_comfy_dir}/requirements.txt"]
        if os.path.exists(f"{run_comfy_dir}/manager_requirements.txt"):
            core_reqs += ["-r", f"{run_comfy_dir}/manager_requirements.txt"]
        ret = subprocess.run(["uv", "pip", "install", "--system", "-q", *core_reqs])
        if ret.returncode != 0:
            subprocess.run([sys.executable, "-m", "pip", "install", "-q", *core_reqs], check=True)

    if install_indextts and auto_dl_indextts and has_cuda:
        _ensure_indextts25_models_on_drive(comfy_dir)
    if install_qwentts and auto_dl_qwentts and has_cuda:
        _ensure_qwen3_tts_models_on_drive(comfy_dir)

    if restore_deps_on_start:
        for req in sorted(glob.glob(f"{run_comfy_dir}/custom_nodes/*/requirements.txt")):
            subprocess.run(["uv", "pip", "install", "--system", "-q", "-r", req], check=False)

    if install_comfytv:
        need_genai = False
        try:
            import google.genai as gg_mod
            import google.oauth2.service_account  # noqa: F401
            import httpx  # noqa: F401

            gv = [int(x) for x in re.findall(r"\d+", getattr(gg_mod, "__version__", "0.0"))[:2]]
            if (gv + [0, 0])[:2] < [3, 5]:
                need_genai = True
        except Exception:
            need_genai = True
        if need_genai:
            print("☁️ 正在安装新版 Google Enterprise SDK (google-genai>=3.5.0)...")
            ge_ret = subprocess.run(["uv", "pip", "install", "--system", "-q", "-U", "google-genai>=3.5.0", "google-auth", "httpx", "requests"])
            if ge_ret.returncode != 0:
                subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-U", "google-genai>=3.5.0", "google-auth", "httpx", "requests"], check=True)

    # 放在全部核心与第三方插件依赖安装完毕后最终校准前端版本，避免被 custom_nodes/*/requirements.txt 意外覆盖
    _ensure_comfytv_safe_frontend(install_comfytv, run_comfy_dir)

    # 5. 零落盘企业凭证加载（纯内存盘 /dev/shm，显式通过 GOOGLE_ENTERPRISE_CONFIG_PATH 注入）
    shm_sa_path = "/dev/shm/.comfytv_vertex_sa.json"
    ephemeral_ge_cfg = "/content/google_enterprise_config.json"
    comfy_env = os.environ.copy()

    def _purge_ephemeral_creds():
        for p in (shm_sa_path, ephemeral_ge_cfg):
            if os.path.exists(p):
                try:
                    os.remove(p)
                except OSError:
                    pass

    _purge_ephemeral_creds()
    if enable_google_ent:
        def _get_colab_secret(names):
            try:
                from google.colab import userdata  # type: ignore
            except Exception:
                return "", ""
            for nm in names:
                try:
                    v = userdata.get(nm)
                    if v and str(v).strip():
                        return nm, str(v).strip()
                except Exception:
                    continue
            return "", ""

        sa_secret_name, sa_raw = _get_colab_secret(("GOOGLE_VERTEX_SA_JSON", "VERTEX_SA_JSON"))
        key_secret_name, api_key_raw = _get_colab_secret(("GOOGLE_ENTERPRISE_API_KEY", "VERTEX_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY"))
        _, proj_override = _get_colab_secret(("GOOGLE_CLOUD_PROJECT", "VERTEX_PROJECT"))
        cred_loaded = False

        if sa_raw:
            try:
                sa_obj = json.loads(sa_raw)
                if isinstance(sa_obj, dict) and sa_obj.get("private_key"):
                    fd_sa = os.open(shm_sa_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                    with os.fdopen(fd_sa, "w", encoding="utf-8") as sf:
                        json.dump(sa_obj, sf)
                    proj_id = proj_override or str(sa_obj.get("project_id") or "").strip()
                    ge_payload = {
                        "auth_mode": "vertex_sa",
                        "service_account_json_path": shm_sa_path,
                        "vertex_project": proj_id,
                        "vertex_location": "global",
                        "proxy_url": "none",
                    }
                    fd_cfg = os.open(ephemeral_ge_cfg, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                    with os.fdopen(fd_cfg, "w", encoding="utf-8") as cf:
                        json.dump(ge_payload, cf, indent=2)
                    comfy_env["GOOGLE_ENTERPRISE_CONFIG_PATH"] = ephemeral_ge_cfg
                    comfy_env["GOOGLE_APPLICATION_CREDENTIALS"] = shm_sa_path
                    if proj_id:
                        comfy_env["GOOGLE_CLOUD_PROJECT"] = proj_id
                    cred_loaded = True
                    print(f"🔐 已从 Colab 密钥库 [{sa_secret_name}] 将企业服务账号安全载入纯内存盘 /dev/shm（权限 600，云盘零残留、关机即焚）！")
                else:
                    print(f"⚠️ Colab 密钥 [{sa_secret_name}] 不是包含 private_key 的有效服务账号 JSON，请检查粘贴内容。")
            except Exception:
                print(f"⚠️ 解析 Colab 密钥 [{sa_secret_name}] 的 JSON 格式失败，请确认完整复制了 .json 内容。")
        elif api_key_raw:
            ge_payload = {
                "auth_mode": "auto",
                "api_key": api_key_raw,
                "vertex_project": proj_override,
                "vertex_location": "global",
                "proxy_url": "none",
            }
            fd_cfg = os.open(ephemeral_ge_cfg, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd_cfg, "w", encoding="utf-8") as cf:
                json.dump(ge_payload, cf, indent=2)
            comfy_env["GOOGLE_ENTERPRISE_CONFIG_PATH"] = ephemeral_ge_cfg
            if api_key_raw.startswith("AQ."):
                comfy_env["VERTEX_API_KEY"] = api_key_raw
            else:
                comfy_env["GEMINI_API_KEY"] = api_key_raw
            cred_loaded = True
            print(f"🔐 已从 Colab 密钥库 [{key_secret_name}] 将企业 API Key 安全载入内存配置（权限 600，云盘零残留）！")
        else:
            drive_cfg_cand = f"/content/drive/MyDrive/{drive_folder_name}/google_enterprise_config.json"
            if os.path.isfile(drive_cfg_cand):
                try:
                    dcfg = json.load(open(drive_cfg_cand, encoding="utf-8"))
                    if isinstance(dcfg, dict):
                        dcfg["proxy_url"] = "none"
                        sa_p = str(dcfg.get("service_account_json_path") or "").strip()
                        if sa_p and os.path.isfile(sa_p):
                            fd_sa = os.open(shm_sa_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                            with os.fdopen(fd_sa, "wb") as sf:
                                sf.write(open(sa_p, "rb").read())
                            dcfg["service_account_json_path"] = shm_sa_path
                        fd_cfg = os.open(ephemeral_ge_cfg, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                        with os.fdopen(fd_cfg, "w", encoding="utf-8") as cf:
                            json.dump(dcfg, cf, indent=2)
                        comfy_env["GOOGLE_ENTERPRISE_CONFIG_PATH"] = ephemeral_ge_cfg
                        cred_loaded = True
                        print("🔐 已加载云盘私有目录中的 google_enterprise_config.json（建议后续迁移至 Colab 左侧 🔑 密钥库）。")
                except Exception:
                    pass
        if not cred_loaded:
            print("ℹ️ 提示：尚未配置 Colab 密钥 GOOGLE_VERTEX_SA_JSON / GOOGLE_ENTERPRISE_API_KEY（本地 H3 视频照常运行）。")
    else:
        print("🛡️ 已按开关禁用谷歌企业凭证注入（本次会话仅运行本地工作流）。")

    # 6. 启动参数校准
    cli_py = os.path.join(run_comfy_dir, "comfy", "cli_args.py")
    cli_text = open(cli_py, "r", encoding="utf-8", errors="ignore").read() if os.path.exists(cli_py) else None
    comfy_cli_tokens = _build_comfy_cli_tokens(
        extra_args, cli_text, has_cuda, cc_major, vram_gb, rec_cache_act, rec_cache_inact
    )

    # 7. 准备隧道组件（同时清理可能残留的旧 ComfyUI 启动进程防止 8188 端口冲突）
    _stop_comfy_processes(wait_sec=5.0)
    subprocess.run("pkill -f 'cloudflared tunnel' || true", shell=True)
    subprocess.run("pkill -f 'pinggy.io' || true", shell=True)
    subprocess.run("pkill -f 'localhost.run' || true", shell=True)
    if not os.path.exists("/usr/local/bin/cloudflared"):
        print("🌐 正在下载 Cloudflare Tunnel 组件...")
        subprocess.run(
            "wget -q https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64 "
            "-O /usr/local/bin/cloudflared && chmod +x /usr/local/bin/cloudflared",
            shell=True, check=True,
        )
    if not os.path.exists(os.path.expanduser("~/.ssh/id_ed25519")):
        subprocess.run('mkdir -p ~/.ssh && ssh-keygen -t ed25519 -N "" -f ~/.ssh/id_ed25519 -q', shell=True, check=False)

    # 8. 后台同步守护 + 防忘关定时器
    timer_token = time.time()
    _STATE["active_shutdown_token"] = timer_token
    _STATE["active_run_token"] = timer_token

    if smart_ssd_cache:
        def _bg_plugin_sync_loop(token: float):
            tick = 0
            while _STATE.get("active_run_token") == token:
                for _ in range(10):
                    if _STATE.get("active_run_token") != token:
                        return
                    time.sleep(1)
                tick += 1
                try:
                    sync_user_state_to_drive(f"{run_comfy_dir}/user", f"{comfy_dir}/user")
                    if tick % 30 == 0:
                        sync_custom_nodes_to_drive(f"{run_comfy_dir}/custom_nodes", f"{comfy_dir}/custom_nodes")
                except Exception:
                    pass

        threading.Thread(target=_bg_plugin_sync_loop, args=(timer_token,), daemon=True).start()

    if auto_shutdown_minutes > 0:
        def _auto_shutdown_timer(minutes: int, token: float):
            time.sleep(minutes * 60)
            if _STATE.get("active_shutdown_token") == token:
                _STATE["active_run_token"] = None
                _STATE["active_shutdown_token"] = None
                _stop_comfy_processes(wait_sec=5.0)
                _purge_ephemeral_creds()
                if smart_ssd_cache:
                    sync_user_state_to_drive(f"{run_comfy_dir}/user", f"{comfy_dir}/user", force=True)
                    sync_custom_nodes_to_drive(f"{run_comfy_dir}/custom_nodes", f"{comfy_dir}/custom_nodes")
                print(f"\n⏰ 已达到设定的 {minutes} 分钟防忘关上限，正在自动断开 Colab 运行时以保护算力...")
                from google.colab import runtime  # type: ignore

                runtime.unassign()

        threading.Thread(target=_auto_shutdown_timer, args=(auto_shutdown_minutes, timer_token), daemon=True).start()
        print(f"🛡️ 防忘关保护已激活：将在 {auto_shutdown_minutes} 分钟后自动断开停止计费。")

    # 9. 并行启动 3 条公网访问隧道
    print_lock = threading.Lock()
    header_printed = {"v": False}
    cf_ready = threading.Event()
    pinggy_url_re = re.compile(r"https://[-a-zA-Z0-9.]+\.(?:pinggy(?:-free)?\.(?:link|online)|a\.pinggy\.io)")
    tunnel_access_key = secrets.token_hex(12) if protect_public_tunnel else ""

    def _find_free_port() -> int:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            return s.getsockname()[1]

    def _cleanup_proc(proc) -> None:
        if proc is None:
            return
        try:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=2)
            else:
                proc.wait(timeout=1)
        except Exception:
            pass
        for stream in (getattr(proc, "stdin", None), getattr(proc, "stdout", None), getattr(proc, "stderr", None)):
            if stream is not None:
                try:
                    stream.close()
                except Exception:
                    pass

    def _announce_url(label: str, url: str, renewed: bool = False, primary: bool = False) -> None:
        if (not primary) and (not renewed):
            cf_ready.wait(timeout=8.0)
        full_url = f"{url.rstrip('/')}/?comfy_key={tunnel_access_key}" if tunnel_access_key else url
        with print_lock:
            if not header_printed["v"]:
                print("\n" + "★" * 68)
                print("✅ ComfyUI + ComfyTV-H3-Enterprise 已完全就绪！以下 3 条线路会陆续弹出，优先点【线路 1】：")
                if install_comfytv:
                    print("🎨 画布入口：进入网页后点左侧栏 ComfyTV 图标，顶栏右侧点【🎬 导演工作台】可打开拆镜台/扩写/补丁抽屉！")
                if tunnel_access_key:
                    print("🔒 公网门禁已开启：请直接点击下方带 ?comfy_key= 的专属链接进入（自动种下加密 Cookie 防盗刷）。")
                print("💡 提示：线路 1 (Cloudflare) 最稳不易掉线；线路 2/3 为免费备用，换链不影响 ComfyUI 运行。")
                header_printed["v"] = True
            prefix = ("🔄 [主力线路自动续期] " if primary else "🔄 [备用线路自动换链·不影响ComfyUI] ") if renewed else "👉 "
            print(f"{prefix}{label}: {full_url}", flush=True)

    def _wait_for_port(port: int, token: float) -> bool:
        while _STATE.get("active_run_token") == token:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
                sock.settimeout(1.0)
                if sock.connect_ex(("127.0.0.1", port)) == 0:
                    return True
            time.sleep(1)
        return False

    def _start_cf_tunnel(token: float, port: int = 8188):
        renewed = False
        while _STATE.get("active_run_token") == token:
            p = None
            try:
                if not _wait_for_port(port, token):
                    return
                p = subprocess.Popen(
                    ["/usr/local/bin/cloudflared", "tunnel", "--protocol", "http2", "--url", f"http://127.0.0.1:{port}"],
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                )
                printed = False
                for line in p.stdout:
                    if _STATE.get("active_run_token") != token:
                        return
                    if not printed:
                        m = re.search(r"https://[-a-zA-Z0-9]+\.trycloudflare\.com", line)
                        if m:
                            _announce_url("线路 1 (Cloudflare 主力推荐·长稳不掉线)", m.group(0), renewed=renewed, primary=True)
                            cf_ready.set()
                            printed = True
                            renewed = True
            except Exception:
                pass
            finally:
                _cleanup_proc(p)
            time.sleep(5)

    def _start_pinggy_backup(token: float, port: int = 8188):
        renewed = False
        ssh_env = os.environ.copy()
        echo_bin = shutil.which("echo")
        if echo_bin:
            ssh_env["SSH_ASKPASS"] = echo_bin
            ssh_env["SSH_ASKPASS_REQUIRE"] = "force"
            ssh_env.setdefault("DISPLAY", ":0")
        while _STATE.get("active_run_token") == token:
            p2 = None
            announced = threading.Event()
            announce_lock = threading.Lock()
            try:
                if not _wait_for_port(port, token):
                    return
                dbg_port = _find_free_port()
                p2 = subprocess.Popen(
                    [
                        "ssh", "-T", "-p", "443",
                        "-R", f"0:127.0.0.1:{port}",
                        "-L", f"127.0.0.1:{dbg_port}:localhost:4300",
                        "-o", "StrictHostKeyChecking=no",
                        "-o", "UserKnownHostsFile=/dev/null",
                        "-o", "ServerAliveInterval=30",
                        "-o", "ServerAliveCountMax=3",
                        "-o", "ConnectTimeout=15",
                        "free.pinggy.io",
                    ],
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    text=True, env=ssh_env,
                )

                def _emit_pinggy(url: str):
                    nonlocal renewed
                    with announce_lock:
                        if announced.is_set() or _STATE.get("active_run_token") != token:
                            return
                        announced.set()
                        was_renewed = renewed
                        renewed = True
                    _announce_url("线路 2 (Pinggy 高速备用·每60分钟换链)", url, renewed=was_renewed)

                def _poll_pinggy_api(proc, api_port: int):
                    for _ in range(30):
                        if announced.is_set() or proc.poll() is not None or _STATE.get("active_run_token") != token:
                            return
                        time.sleep(0.5)
                        try:
                            with urllib.request.urlopen(f"http://127.0.0.1:{api_port}/urls", timeout=1.5) as resp:
                                data = json.loads(resp.read().decode("utf-8", errors="ignore"))
                                urls = data.get("urls", []) if isinstance(data, dict) else []
                                https_urls = [u for u in urls if isinstance(u, str) and u.startswith("https://") and "dashboard." not in u]
                                if https_urls:
                                    _emit_pinggy(https_urls[0])
                                    return
                        except Exception:
                            pass

                threading.Thread(target=_poll_pinggy_api, args=(p2, dbg_port), daemon=True).start()
                for line in p2.stdout:
                    if _STATE.get("active_run_token") != token:
                        return
                    if not announced.is_set():
                        clean = re.sub(r"\x1b\[[0-9;]*[a-zA-Z]", "", line)
                        m = pinggy_url_re.search(clean)
                        if m and "dashboard." not in m.group(0):
                            _emit_pinggy(m.group(0))
            except Exception:
                pass
            finally:
                announced.set()
                _cleanup_proc(p2)
            time.sleep(5)

    def _start_lhr_backup(token: float, port: int = 8188):
        renewed = False
        startup_retries = 0
        while _STATE.get("active_run_token") == token:
            p3 = None
            printed = False
            try:
                if not _wait_for_port(port, token):
                    return
                p3 = subprocess.Popen(
                    [
                        "ssh", "-T",
                        "-R", f"80:127.0.0.1:{port}",
                        "-o", "StrictHostKeyChecking=no",
                        "-o", "UserKnownHostsFile=/dev/null",
                        "-o", "ServerAliveInterval=30",
                        "-o", "ServerAliveCountMax=3",
                        "-o", "ConnectTimeout=15",
                        "nokey@localhost.run",
                    ],
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                )
                for line in p3.stdout:
                    if _STATE.get("active_run_token") != token:
                        return
                    if not printed:
                        clean = re.sub(r"\x1b\[[0-9;]*[a-zA-Z]", "", line)
                        m = re.search(r"https://[-a-zA-Z0-9.]+\.lhr\.life", clean)
                        if m:
                            _announce_url("线路 3 (Localhost 应急备用·需全局代理)", m.group(0), renewed=renewed)
                            printed = True
                            renewed = True
            except Exception:
                pass
            finally:
                _cleanup_proc(p3)
            if printed and not auto_renew_lhr:
                return
            if not printed:
                startup_retries += 1
                if startup_retries >= 3 and not auto_renew_lhr:
                    return
            time.sleep(5)

    threading.Thread(target=_start_cf_tunnel, args=(timer_token,), daemon=True).start()
    threading.Thread(target=_start_pinggy_backup, args=(timer_token,), daemon=True).start()
    threading.Thread(target=_start_lhr_backup, args=(timer_token,), daemon=True).start()

    # 10. 写出并运行带四重防爆守护的启动器
    if smart_ssd_cache:
        _ensure_aria2()
        ssd_free_gb = shutil.disk_usage("/content").free / (1024 ** 3)
        print(f"⚡ 按需本地 SSD 模型缓存 + 四重防爆内存守护已就绪（当前本地高速盘可用空间: {ssd_free_gb:.1f} GB）！")

    launch_script = "/content/launch_comfy_ssd.py"
    launcher_code = (
        _LAUNCHER_TEMPLATE
        .replace("__ENABLE_SSD_CACHE__", "True" if smart_ssd_cache else "False")
        .replace("__TUNNEL_ACCESS_KEY__", tunnel_access_key)
    )
    with open(launch_script, "w", encoding="utf-8") as lf:
        lf.write(launcher_code)

    print(f"⚙️ 启动参数已按当前硬件校准: {' '.join(comfy_cli_tokens)}")
    print("🚀 正在启动 ComfyUI 主程序...")
    os.chdir(run_comfy_dir)
    comfy_cmd = [sys.executable, "-u", launch_script, *comfy_cli_tokens]
    comfy_proc = None
    crash_times: list[float] = []
    try:
        while _STATE.get("active_run_token") == timer_token:
            comfy_proc = subprocess.Popen(
                comfy_cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                bufsize=0,
                env=comfy_env,
            )
            decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
            fd = comfy_proc.stdout.fileno()
            while True:
                if _STATE.get("active_run_token") != timer_token:
                    _cleanup_proc(comfy_proc)
                    break
                ready, _, _ = select.select([fd], [], [], 0.5)
                if ready:
                    chunk = os.read(fd, 4096)
                    if not chunk:
                        break
                    txt = decoder.decode(chunk, final=False)
                    if txt:
                        sys.stdout.write(txt)
                        sys.stdout.flush()
                elif comfy_proc.poll() is not None:
                    while True:
                        r2, _, _ = select.select([fd], [], [], 0.05)
                        if not r2:
                            break
                        chunk = os.read(fd, 4096)
                        if not chunk:
                            break
                        txt = decoder.decode(chunk, final=False)
                        if txt:
                            sys.stdout.write(txt)
                            sys.stdout.flush()
                    break
            tail = decoder.decode(b"", final=True)
            if tail:
                sys.stdout.write(tail)
                sys.stdout.flush()
            rc = comfy_proc.wait()
            _cleanup_proc(comfy_proc)
            comfy_proc = None

            if _STATE.get("active_run_token") != timer_token or rc in (0, -2, 130):
                break

            if smart_ssd_cache:
                sync_user_state_to_drive(f"{run_comfy_dir}/user", f"{comfy_dir}/user", force=True)

            if rc == 2:
                print("\n❌ [启动中止] ComfyUI 命令行参数校验未通过（退出码 2），请检查 EXTRA_ARGS 参数！", flush=True)
                break
            if not auto_restart_on_crash:
                print(f"\n⚠️ ComfyUI 异常退出（退出码 {rc}），已立即将画布数据同步回云盘。", flush=True)
                break

            now = time.time()
            crash_times = [t for t in crash_times if now - t < 90]
            crash_times.append(now)
            reason = "系统 RAM 不足触发 OOM 强杀" if rc in (-9, 137) else "进程异常崩溃"
            if len(crash_times) >= 3:
                print(f"\n❌ [自动守护] 90 秒内连续异常退出 3 次（最近一次：{reason}，退出码 {rc}），已停止自动重启。", flush=True)
                break

            print(f"\n⚠️ [自动守护] 检测到 ComfyUI {reason}（退出码 {rc}）！", flush=True)
            print("💾 已立即将画布数据同步回云盘；原 Cloudflare 链接保持不变，3 秒后原地重启...", flush=True)
            gc.collect()
            for _ in range(3):
                if _STATE.get("active_run_token") != timer_token:
                    break
                time.sleep(1)
    except KeyboardInterrupt:
        print("\n🛑 已收到手动停止指令，正在安全关闭 ComfyUI 并同步画布数据到云盘...", flush=True)
    finally:
        _STATE["active_run_token"] = None
        _STATE["active_shutdown_token"] = None
        _cleanup_proc(comfy_proc)
        _purge_ephemeral_creds()
        subprocess.run("pkill -f 'cloudflared tunnel' || true", shell=True)
        subprocess.run("pkill -f 'pinggy.io' || true", shell=True)
        subprocess.run("pkill -f 'localhost.run' || true", shell=True)
        if smart_ssd_cache:
            sync_user_state_to_drive(f"{run_comfy_dir}/user", f"{comfy_dir}/user", force=True)
            sync_custom_nodes_to_drive(f"{run_comfy_dir}/custom_nodes", f"{comfy_dir}/custom_nodes")


def run_step4(drive_folder_name: str = "ComfyUI_Ultra") -> None:
    _STATE["active_run_token"] = None
    _STATE["active_shutdown_token"] = None
    _stop_comfy_processes(wait_sec=5.0)
    subprocess.run("pkill -f 'cloudflared tunnel' || true", shell=True)
    subprocess.run("pkill -f 'pinggy.io' || true", shell=True)
    subprocess.run("pkill -f 'localhost.run' || true", shell=True)
    for tmp_cred in ("/dev/shm/.comfytv_vertex_sa.json", "/content/google_enterprise_config.json"):
        if os.path.exists(tmp_cred):
            try:
                os.remove(tmp_cred)
            except OSError:
                pass

    comfy_dir = f"/content/drive/MyDrive/{drive_folder_name}/ComfyUI"
    if os.path.isdir("/content/drive/MyDrive") and os.path.isdir(comfy_dir):
        if os.path.isdir("/content/ComfyUI_local/user") and not os.path.islink("/content/ComfyUI_local/user"):
            print("💾 正在保存 ComfyTV 画布数据库与用户状态...")
            sync_user_state_to_drive("/content/ComfyUI_local/user", f"{comfy_dir}/user", force=True)
        if os.path.isdir("/content/ComfyUI_local/custom_nodes"):
            print("💾 正在同步第三方插件目录...")
            sync_custom_nodes_to_drive("/content/ComfyUI_local/custom_nodes", f"{comfy_dir}/custom_nodes")

    print("🛑 正在释放 GPU 实例并停止计费...")
    from google.colab import runtime  # type: ignore

    runtime.unassign()
