from __future__ import annotations

import hashlib
import json
import logging
import shutil
from pathlib import Path

_log = logging.getLogger(__name__)
_PRESETS_DIR = Path(__file__).resolve().parent / "presets_workflows"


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
    return {"copied": copied, "updated": updated}
