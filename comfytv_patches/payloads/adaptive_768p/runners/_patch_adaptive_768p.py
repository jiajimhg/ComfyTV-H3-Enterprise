from __future__ import annotations

from typing import Callable


def upstream_first_image_ar(ctx, view_url_to_annotated: Callable[[str], str]) -> float | None:
    imgs = ctx.upstream.get("images") or []
    if not imgs or not isinstance(imgs, list):
        return None
    first_url = str(imgs[0] or "").strip()
    if not first_url.startswith("/view?"):
        return None
    try:
        import folder_paths
        from PIL import Image, ImageOps

        ann = view_url_to_annotated(first_url)
        img_path = folder_paths.get_annotated_filepath(ann)
        with Image.open(img_path) as im:
            im = ImageOps.exif_transpose(im)
            w, h = im.size
            if w > 0 and h > 0:
                return float(w) / float(h)
    except Exception:
        return None
    return None


def resolve_wh_adaptive(
    sizing: dict,
    options: dict,
    upstream_ar: float | None,
    aspect_ratio_value: Callable[[str], float],
    short_side_by_tier: dict[str, int],
) -> tuple[int, int]:
    snap = int(sizing.get("snap") or 8)
    tiers = sizing.get("short_side_by_tier") or short_side_by_tier
    short = int(
        tiers.get(options.get("resolution"))
        or sizing.get("base")
        or next(iter(tiers.values()), 512)
    )
    raw_ar = str(options.get("aspect_ratio") or "").strip()
    if not raw_ar or raw_ar.lower() == "auto":
        ar = upstream_ar if (upstream_ar is not None and upstream_ar > 0) else (16.0 / 9.0)
    else:
        ar = aspect_ratio_value(raw_ar)
    if ar >= 1.0:
        h = short
        w = int(round(short * ar))
    else:
        w = short
        h = int(round(short / ar))
    floor = max(snap, 16)
    return max(floor, (w // snap) * snap), max(floor, (h // snap) * snap)
