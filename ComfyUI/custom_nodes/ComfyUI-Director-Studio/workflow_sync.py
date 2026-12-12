from __future__ import annotations

import hashlib
import json
import logging
import shutil
import sqlite3
import sys
from pathlib import Path

_log = logging.getLogger(__name__)
_PRESETS_DIR = Path(__file__).resolve().parent / "presets_workflows"

# Unified precision/bit-width labels synced across machines (excluding local-only 8G W4A8 presets).
# Format: workflow_rel_path -> (known_legacy_default_labels, target_label)
_PRECISION_LABEL_MIGRATIONS: dict[str, tuple[tuple[str, ...], str]] = {
    # Video - MiniMax H3 (INT8 19.5G)
    "video/local-pika-h3-flex-t2v.json": (
        ("Local Pika H3 Flex 6步 · 文生视频 (T2V)",),
        "Local Pika H3 Flex 6步 · 文生视频 (T2V) [INT8 · 19.5G]",
    ),
    "video/local-pika-h3-flex-flf2v.json": (
        ("Local Pika H3 Flex 6步 · 图生与首尾帧 (FLF2V)",),
        "Local Pika H3 Flex 6步 · 图生与首尾帧 (FLF2V) [INT8 · 19.5G]",
    ),
    "video/local-hybrid-b30-49-pika-r2v.json": (
        ("Local Hybrid b30-49 · Pika 6步 高画质全能参考 (R2V)",),
        "Local Hybrid b30-49 · Pika 6步 高画质全能参考 (R2V) [INT8 · 19.5G]",
    ),
    "video/local-pika-h3-flex-r2v.json": (
        ("Local Pika H3 Flex 6步 · 全能多图音视频参考 (R2V)",),
        "Local Pika H3 Flex 6步 · 全能多图音视频参考 (R2V) [INT8 · 19.5G]",
    ),
    "video/local-hybrid-b30-49-full-r2v.json": (
        ("Local Hybrid b30-49 · 24步精修 高画质全能参考 (R2V)",),
        "Local Hybrid b30-49 · 24步精修 高画质全能参考 (R2V) [INT8 · 19.5G]",
    ),
    "video/local-minimax-h3-t2v.json": (
        ("Local MiniMax H3 · 20步精修 文生视频 (T2V)", "Local MiniMax H3 T2V"),
        "Local MiniMax H3 · 20步精修 文生视频 (T2V) [INT8 · 19.5G]",
    ),
    "video/local-minimax-h3-flf2v.json": (
        ("Local MiniMax H3 · 20步精修 图生与首尾帧 (FLF2V)", "Local MiniMax H3 FLF2V"),
        "Local MiniMax H3 · 20步精修 图生与首尾帧 (FLF2V) [INT8 · 19.5G]",
    ),
    "video/local-minimax-h3-r2v.json": (
        ("Local MiniMax H3 · 20步精修 全能参考 (R2V)", "Local MiniMax H3 R2V"),
        "Local MiniMax H3 · 20步精修 全能参考 (R2V) [INT8 · 19.5G]",
    ),
    # Video - LTX 2.3 (FP8)
    "video/local-ltx-2.3-t2v.json": (("Local LTX 2.3 T2V",), "Local LTX 2.3 T2V [FP8]"),
    "video/local-ltx-2.3-i2v.json": (("Local LTX 2.3 I2V",), "Local LTX 2.3 I2V [FP8]"),
    "video/local-ltx-2.3-flf2v.json": (("Local LTX 2.3 FLF2V",), "Local LTX 2.3 FLF2V [FP8]"),
    "video/local-ltx-2.3-ia2v.json": (("Local LTX 2.3 IA2V",), "Local LTX 2.3 IA2V [FP8]"),
    # Image
    "image/minimax-h3-image-t2i.json": (("MiniMax H3 Image T2I",), "MiniMax H3 Image T2I [INT8]"),
    "image/flux3-klein-t2i.json": (("FLUX.3 Klein T2I",), "FLUX.3 Klein T2I [INT8]"),
    "image/moss-image-t2i.json": (("MOSS-Image T2I",), "MOSS-Image T2I [INT8]"),
    "image/qwen-image-2.1-t2i.json": (("Qwen Image 2.1 T2I",), "Qwen Image 2.1 T2I [INT8]"),
    "image/qwen-image-2.1-rgba.json": (
        ("Qwen Image 2.1 Transparent (RGBA)",),
        "Qwen Image 2.1 Transparent (RGBA) [INT8]",
    ),
    "image/qwen-image-2.1-multi-ref-edit.json": (
        ("Qwen Image 2.1 Multi-Ref Edit",),
        "Qwen Image 2.1 Multi-Ref Edit [INT8]",
    ),
    "image/image_ideogram4_t2i.json": (("Image Ideogram4 T2I",), "Image Ideogram4 T2I [FP8]"),
    "image/flux2klein-relight.json": (("Flux2 Klein Relight",), "Flux2 Klein Relight [NVFP4]"),
    "image/local-sd15.json": (("Local SD1.5",), "Local SD1.5 [FP16]"),
    "image/local-sd15-i2i.json": (("Local SD1.5 I2I",), "Local SD1.5 I2I [FP16]"),
    # Image-Edit
    "image-edit/minimax-h3-image-edit.json": (("MiniMax H3 Image Edit",), "MiniMax H3 Image Edit [INT8]"),
    "image-edit/flux3-klein-edit.json": (("FLUX.3 Klein Edit",), "FLUX.3 Klein Edit [INT8]"),
    "image-edit/qwen-image-2.1-edit.json": (("Qwen Image 2.1 Edit",), "Qwen Image 2.1 Edit [INT8]"),
    "image-edit/qwen-edit-2511.json": (("Qwen Edit 2511",), "Qwen Edit 2511 [FP8]"),
    # Cutout / Audio / Speech
    "cutout/qwen-image-2.1-cutout.json": (("Qwen Image 2.1 Cutout",), "Qwen Image 2.1 Cutout [INT8]"),
    "audio/minimax-music3.json": (("MiniMax Music 3",), "MiniMax Music 3 [FP16]"),
    "speech/qwen3-tts-voice-design.json": (
        ("⭐ Qwen3-TTS · 文字许愿捏音色 (Voice Design 1.7B)",),
        "⭐ Qwen3-TTS · 文字许愿捏音色 (Voice Design 1.7B) [BF16]",
    ),
    "speech/qwen3-tts-voice-clone.json": (
        ("⭐ Qwen3-TTS · 3秒零样本声音克隆 (Base 1.7B)",),
        "⭐ Qwen3-TTS · 3秒零样本声音克隆 (Base 1.7B) [BF16]",
    ),
    "speech/qwen3-tts-custom-voice.json": (
        ("⭐ Qwen3-TTS · 9大内置音色与方言语气指令 (CustomVoice 1.7B)",),
        "⭐ Qwen3-TTS · 9大内置音色与方言语气指令 (CustomVoice 1.7B) [BF16]",
    ),
}


def _sha256(path: Path) -> str | None:
    try:
        h = hashlib.sha256()
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def _user_comfytv_workflows_dir() -> Path | None:
    try:
        import folder_paths

        return Path(folder_paths.get_user_directory()) / "comfytv" / "workflows"
    except Exception:
        comfy_root = Path(__file__).resolve().parents[2]
        if (comfy_root / "main.py").is_file():
            return comfy_root / "user" / "comfytv" / "workflows"
        return None


def _read_manifest(path: Path) -> dict[str, str]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def sync_preset_workflows() -> dict[str, list[str]]:
    """Mirror Director Studio preset workflows into ComfyUI/user/comfytv/workflows/.

    Safe one-way sync:
    - Copies missing workflow/preset JSON files.
    - Updates files when destination matches our last synced hash OR matches ComfyTV's
      unmodified upstream `.legacy-sync.json` hash (so local int8_convrot overrides win
      over upstream fp16 defaults and remain protected from future upstream overwrites).
    - Never overwrites files manually edited by the user.
    """
    if not _PRESETS_DIR.is_dir():
        return {"copied": [], "updated": []}
    dst_root = _user_comfytv_workflows_dir()
    if dst_root is None:
        return {"copied": [], "updated": []}

    dst_root.mkdir(parents=True, exist_ok=True)
    manifest_path = dst_root / ".director-studio-sync.json"
    legacy_manifest_path = dst_root / ".legacy-sync.json"

    manifest = _read_manifest(manifest_path)
    legacy_manifest = _read_manifest(legacy_manifest_path)

    copied: list[str] = []
    updated: list[str] = []
    dirty = False

    for src in sorted(_PRESETS_DIR.rglob("*.json")):
        if not src.is_file():
            continue
        rel = src.relative_to(_PRESETS_DIR)
        if any(part.startswith(".") for part in rel.parts):
            continue
        rel_key = rel.as_posix()
        src_hash = _sha256(src)
        if not src_hash:
            continue

        dst = dst_root / rel
        if not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            copied.append(rel_key)
            manifest[rel_key] = src_hash
            dirty = True
            continue

        dst_hash = _sha256(dst)
        if dst_hash == src_hash:
            if manifest.get(rel_key) != src_hash:
                manifest[rel_key] = src_hash
                dirty = True
            continue

        # Safe to apply our override if destination is still our previous synced copy
        # OR an unmodified upstream ComfyTV legacy-synced default.
        if manifest.get(rel_key) == dst_hash or legacy_manifest.get(rel_key) == dst_hash:
            shutil.copy2(src, dst)
            updated.append(rel_key)
            manifest[rel_key] = src_hash
            dirty = True

    if dirty:
        try:
            manifest_path.write_text(
                json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=False),
                encoding="utf-8",
            )
        except OSError as exc:
            _log.warning("[DirectorStudio] Failed to write sync manifest: %s", exc)

    if copied or updated:
        _log.info(
            "[DirectorStudio] Synced preset workflows to %s (copied=%d, updated=%d)",
            dst_root,
            len(copied),
            len(updated),
        )

    migrated = _sync_precision_labels(dst_root)
    if copied or updated or migrated.get("label_json_updated") or migrated.get("label_db_updated"):
        _refresh_loaded_comfytv_registry()
    return {"copied": copied, "updated": updated, **migrated}


def _refresh_loaded_comfytv_registry() -> bool:
    """If ComfyTV was imported before Director Studio, re-seed & refresh its in-memory runner registry.

    Prevents custom_nodes os.listdir() order from hiding newly synced workflows or updated labels
    until a second ComfyUI restart.
    """
    try:
        comfytv_runners_init = (
            Path(__file__).resolve().parent.parent / "ComfyTV" / "runners" / "__init__.py"
        ).resolve()
        for mod in list(sys.modules.values()):
            mfile = getattr(mod, "__file__", None)
            if not mfile:
                continue
            try:
                if Path(mfile).resolve() != comfytv_runners_init:
                    continue
            except OSError:
                continue
            seed_fn = getattr(mod, "seed_workflows", None)
            if callable(seed_fn):
                res = seed_fn()
                _log.info(
                    "[DirectorStudio] Refreshed already-loaded ComfyTV workflow registry (total=%s)",
                    res.get("total") if isinstance(res, dict) else "?",
                )
                return True
            refresh_fn = getattr(mod, "refresh_registry", None)
            if callable(refresh_fn):
                refresh_fn()
                _log.info("[DirectorStudio] Refreshed already-loaded ComfyTV runner registry")
                return True
    except Exception as exc:
        _log.debug("[DirectorStudio] ComfyTV registry refresh skipped: %s", exc)
    return False


def _sync_precision_labels(dst_root: Path) -> dict[str, int]:
    """Safely upgrade untouched default ComfyTV preset labels to include precision bit-width tags.

    Updates both `*_preset.json` under `user/comfytv/workflows/` and existing rows in
    `user/comfytv/data.db` (`comfytv_workflows.label`) ONLY when the current label matches a known
    legacy default, preserving any manual user renames.
    """
    json_updated = 0
    db_updated = 0

    for wf_rel, (legacy_labels, target_label) in _PRECISION_LABEL_MIGRATIONS.items():
        preset_path = dst_root / (wf_rel[:-5] + "_preset.json")
        if not preset_path.is_file():
            continue
        try:
            data = json.loads(preset_path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("label") in legacy_labels:
                data["label"] = target_label
                preset_path.write_text(
                    json.dumps(data, indent=2, ensure_ascii=False),
                    encoding="utf-8",
                )
                json_updated += 1
        except Exception as exc:
            _log.warning("[DirectorStudio] Failed updating label in %s: %s", preset_path.name, exc)

    db_path = dst_root.parent / "data.db"
    if db_path.is_file():
        conn = None
        try:
            conn = sqlite3.connect(str(db_path), timeout=5.0)
            has_tbl = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='comfytv_workflows'"
            ).fetchone()
            if has_tbl:
                rows = conn.execute(
                    "SELECT id, kind, label, file_path FROM comfytv_workflows"
                ).fetchall()
                existing_by_kind: dict[str, set[str]] = {}
                for _rid, kind, lbl, _fp in rows:
                    existing_by_kind.setdefault(str(kind or ""), set()).add(str(lbl or ""))

                for rid, kind, lbl, fp in rows:
                    if not fp or not lbl:
                        continue
                    norm_fp = str(fp).replace("\\", "/").lower()
                    for wf_rel, (legacy_labels, target_label) in _PRECISION_LABEL_MIGRATIONS.items():
                        if norm_fp.endswith("/" + wf_rel.lower()) and lbl in legacy_labels:
                            kind_key = str(kind or "")
                            if target_label not in existing_by_kind.get(kind_key, set()):
                                conn.execute(
                                    "UPDATE comfytv_workflows SET label = ? WHERE id = ?",
                                    (target_label, rid),
                                )
                                existing_by_kind.setdefault(kind_key, set()).discard(lbl)
                                existing_by_kind[kind_key].add(target_label)
                                db_updated += 1
                            break
                if db_updated:
                    conn.commit()
        except Exception as exc:
            _log.warning("[DirectorStudio] Failed syncing precision labels into data.db: %s", exc)
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass

    if json_updated or db_updated:
        _log.info(
            "[DirectorStudio] Applied precision labels (preset_json=%d, db_rows=%d)",
            json_updated,
            db_updated,
        )
    return {"label_json_updated": json_updated, "label_db_updated": db_updated}
