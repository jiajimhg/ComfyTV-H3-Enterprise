"""
ComfyUI v0.47.0 V3 (IO.ComfyNode) direct Google API nodes for Nano Banana 3
(gemini-nano-banana-3) and the Gemini image model family.

Unlocks ALL Nano Banana 3 capabilities directly via the user's Google Cloud
Vertex AI or Gemini Developer API credentials (through `core.py`):
- GoogleEnterpriseNanoBanana3:
    * Dynamic 0..14 reference images (IO.Autogrow.Input)
    * Dynamic resolution selector: 2K / 1K / 4K / 8K + aspect_ratio, or custom WxH (IO.DynamicCombo.Input)
    * Hard mask editing on image_1 (base_image + binarized lossless PNG mask via image_metadata)
    * Native RGBA alpha transparency (background="transparent" auto-enforcing image/png) + alpha_mask output
    * Multi-layer full-canvas PNG layer decomposition output
    * Google Web Search & Google Image Search grounding
    * Multi-turn conversational editing via previous_interaction_id
    * Thinking level (minimal / medium / high), input_detail, response_modalities, system_prompt
    * Seamless Gemini Developer API (v1beta Interactions) + Vertex AI (v1beta1 Interactions -> generate_content)
- GoogleEnterpriseNanoBanana3Upscale:
    * Direct image-only upscaling of 1..14 images to 2K / 4K / 8K (task="upscale" / "UPSCALE")
- GoogleEnterpriseNanoBanana3SVG:
    * Single-turn layered vector SVG generation & design vectorization (task="svg_layering" / "SVG_LAYERING")
    * Outputs ComfyUI IO.SVG, flattened PNG preview_image, and raw svg_code string
"""

from __future__ import annotations

import asyncio
import base64
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import logging
import math
import re
import time
from typing import Any

from PIL import Image
import torch

from comfy.utils import common_upscale
from comfy_api.latest import io as IO
from comfy_api_nodes.util import (
    convert_mask_to_image,
    pad_images_to_common_channels,
    resize_mask_to_image,
)
from google import genai
from google.genai import types as genai_types

try:
    from comfy_api_nodes.util.svg_layering import (
        embed_fonts as _comfy_embed_fonts,
        embed_matched_layers as _comfy_embed_matched_layers,
        image_references as _comfy_image_references,
    )
except Exception:  # pragma: no cover
    _comfy_embed_fonts = None
    _comfy_embed_matched_layers = None
    _comfy_image_references = None

from . import core

_log = logging.getLogger(__name__)

NANO_BANANA_3_MODELS: list[str] = [
    "gemini-nano-banana-3",
    "gemini-nano-banana-2.1",
    "gemini-3-pro-image",
    "gemini-3.1-flash-lite-image",
]

NANO_BANANA_3_ASPECT_RATIOS: list[str] = [
    "auto",
    "1:1",
    "2:3",
    "3:2",
    "3:4",
    "4:3",
    "4:5",
    "5:4",
    "9:16",
    "16:9",
    "21:9",
    "1:4",
    "4:1",
    "1:8",
    "8:1",
]

VERTEX_NB3_CANDIDATES: dict[str, list[str]] = {
    "gemini-nano-banana-3": [
        "gemini-nano-banana-3",
        "gemini-nano-banana-pro-3",
        "gemini-nano-banana-3-preview",
    ],
    "gemini-nano-banana-2.1": [
        "gemini-nano-banana-2.1",
        "gemini-nano-banana-2.1-preview",
        "gemini-3.1-flash-image",
        "gemini-3.1-flash-image-preview",
    ],
    "gemini-3-pro-image": [
        "gemini-3-pro-image",
        "gemini-3-pro-image-preview",
    ],
    "gemini-3.1-flash-lite-image": [
        "gemini-3.1-flash-lite-image",
        "gemini-3.1-flash-lite-image-preview",
    ],
}

# Process-local cache remembering whether Vertex Interactions API endpoint is available for a model
_VERTEX_INTERACTIONS_OK: dict[str, bool] = {}

_NB3_TIMEOUT_S = 360.0
_MAX_REF_IMAGES = 14


def _get_field(obj: Any, name: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _slot_sort_key(key: str) -> tuple[int, str]:
    m = re.search(r"(\d+)$", str(key))
    return (int(m.group(1)) if m else 9999, str(key))


def _extract_autogrow_images(
    images: dict[str, Any] | None,
    max_images: int = _MAX_REF_IMAGES,
) -> list[torch.Tensor]:
    """Flatten IO.Autogrow image inputs in deterministic slot order into [(1, H, W, C), ...]."""
    if not images:
        return []
    frames: list[torch.Tensor] = []
    for k in sorted(images.keys(), key=_slot_sort_key):
        t = images[k]
        if t is None:
            continue
        if not isinstance(t, torch.Tensor):
            continue
        if t.ndim == 3:
            frames.append(t.unsqueeze(0))
        elif t.ndim == 4:
            for idx in range(int(t.shape[0])):
                frames.append(t[idx : idx + 1])
        else:
            raise ValueError(f"参考图 {k} 张量维度异常：{tuple(t.shape)}，期望 (B, H, W, C)。")
    if len(frames) > max_images:
        raise ValueError(
            f"Nano Banana 3 单次最多支持 {max_images} 张输入图片，当前共传入 {len(frames)} 张（含批次展开），请减少输入数量。"
        )
    return frames


def _standard_aspect_ratio(image: torch.Tensor) -> str | None:
    height, width = int(image.shape[1]), int(image.shape[2])
    if height <= 0 or width <= 0:
        return None
    ratio = width / float(height)
    for name in NANO_BANANA_3_ASPECT_RATIOS[1:]:
        w_s, h_s = name.split(":")
        if abs(ratio * int(h_s) / int(w_s) - 1.0) < 0.01:
            return name
    return None


def _fit_nano_banana_3_mask_base(image: torch.Tensor) -> torch.Tensor:
    """Fit mask base image into Nano Banana 3's 256..4096 tile range (~512x512..2048x2048)."""
    image = image[..., :3]
    height, width = int(image.shape[1]), int(image.shape[2])
    tiles = math.ceil(width / 32) * math.ceil(height / 32)
    if tiles > 4096:
        scale = math.sqrt(4096 * 32 * 32 / (width * height))
        new_width = max(32, int(width * scale) // 32 * 32)
        new_height = max(32, int(height * scale) // 32 * 32)
        new_width = min(new_width, 8 * new_height)
        new_height = min(new_height, 8 * new_width)
    elif tiles < 256:
        scale = math.sqrt(256 * 32 * 32 / (width * height))
        new_width = math.ceil(width * scale)
        new_height = math.ceil(height * scale)
    else:
        return image
    return common_upscale(
        image.movedim(-1, 1), new_width, new_height, "lanczos", "disabled"
    ).movedim(1, -1)


def _nano_banana_3_batches(images: list[torch.Tensor]) -> list[torch.Tensor]:
    """Pack same-size image tensors into one batch (padding RGB->RGBA when mixed); keep differing sizes separate."""
    if not images:
        return []
    padded = pad_images_to_common_channels(images)
    first_size = padded[0].shape[1:3]
    if len(padded) > 1 and all(img.shape[1:3] == first_size for img in padded):
        return [torch.cat(padded, dim=0)]
    return padded


def _alpha_masks_for_batches(image_batches: list[torch.Tensor]) -> list[torch.Tensor]:
    """Extract matching (B, H, W) alpha masks (channel 3 if RGBA, else solid 1.0) for each image batch."""
    masks: list[torch.Tensor] = []
    for batch in image_batches:
        if batch.shape[-1] == 4:
            masks.append(batch[..., 3].contiguous().float())
        else:
            b, h, w = int(batch.shape[0]), int(batch.shape[1]), int(batch.shape[2])
            masks.append(torch.ones((b, h, w), dtype=torch.float32, device=batch.device))
    return masks


def _nano_banana_3_preset(name: str) -> IO.DynamicCombo.Option:
    return IO.DynamicCombo.Option(
        name,
        [
            IO.Combo.Input(
                "aspect_ratio",
                options=NANO_BANANA_3_ASPECT_RATIOS,
                default="auto",
                tooltip="画面比例。auto 由模型自动决定（2K 及以上且有输入图时，若首图比例在标准列表内则自动沿用）。",
            ),
        ],
    )


def _validate_thinking_level(level: str, allowed: tuple[str, ...]) -> str:
    norm = str(level or "medium").strip().lower()
    if norm == "low" or norm not in allowed:
        allowed_str = " / ".join(allowed)
        raise ValueError(
            f"Nano Banana 3 不支持 thinking_level='{level}'（API 禁用 low 并返回 400），请使用：{allowed_str}。"
        )
    return norm


def _build_interaction_search_tools(google_search: bool, image_search: bool) -> list[dict[str, Any]] | None:
    if not google_search and not image_search:
        return None
    if google_search and not image_search:
        return [{"type": "google_search"}]
    search_types: list[str] = []
    if google_search:
        search_types.append("web_search")
    if image_search:
        search_types.append("image_search")
    return [{"type": "google_search", "search_types": search_types}]


def _build_gc_search_tools(google_search: bool, image_search: bool) -> list[genai_types.Tool] | None:
    if not google_search and not image_search:
        return None
    if google_search and not image_search:
        return [genai_types.Tool(google_search=genai_types.GoogleSearch())]
    st_kw: dict[str, Any] = {}
    if google_search:
        st_kw["web_search"] = genai_types.WebSearch()
    if image_search:
        st_kw["image_search"] = genai_types.ImageSearch()
    return [
        genai_types.Tool(
            google_search=genai_types.GoogleSearch(
                search_types=genai_types.SearchTypes(**st_kw),
            )
        )
    ]


def _is_endpoint_unavailable_err(exc: Exception) -> bool:
    err_l = str(exc).lower()
    return any(
        k in err_l
        for k in ("404", "not found", "405", "501", "not supported", "unimplemented")
    )


def _is_bad_request_err(exc: Exception) -> bool:
    err_l = str(exc).lower()
    return any(k in err_l for k in ("400", "invalid_argument", "invalid argument", "invalid"))


def _format_nb3_error(
    exc: Exception,
    *,
    is_vertex: bool,
    cfg: dict[str, str],
    action: str,
    resolution: str = "",
) -> str:
    msg = core.sanitize_err(exc)
    low = msg.lower()
    hints: list[str] = []
    if is_vertex and any(k in low for k in ("404", "not found", "unimplemented", "not supported", "permission")):
        loc = cfg.get("vertex_location", "global")
        hints.append(
            f"当前为 Vertex AI 模式（location={loc}）：Nano Banana 3 仅在 Vertex AI global 端点或已开通权限的 GCP 项目中可用；"
            "若当前区域未开放此 v1beta1 能力，请将 vertex_location 改为 global，或在 GoogleEnterpriseConfig 中切换为 Gemini Developer API 付费 Key（AIza...）。"
        )
    if resolution == "8K" and any(k in low for k in ("400", "invalid", "size", "resolution", "small", "upscale")):
        hints.append("提示：8K 超分需要输入图达到约 2K / 200 万像素以上（或长边 >= 4096px），建议先超分到 2K/4K 或换用更高清原图。")
    if "low" in low and "thinking" in low:
        hints.append("提示：Nano Banana 3 禁用 thinking_level='low'，请改用 minimal / medium / high。")
    if "billing" in low or "paid" in low or "quota" in low or "429" in low:
        hints.append("提示：gemini-nano-banana-3 仅支持付费层级（Paid Tier / GCP 结算项目），请检查配额或结算状态。")
    suffix = f"\n{' '.join(hints)}" if hints else ""
    return f"Google Nano Banana 3 {action}失败：{msg}{suffix}"


def _is_svg_pair(data: bytes, mime: str) -> bool:
    if "svg" in (mime or "").lower():
        return True
    head = data.lstrip()[:256]
    return head.startswith((b"<svg", b"<?xml")) and b"<svg" in head


def _view_box(svg: str) -> str:
    m = re.search(r'viewBox\s*=\s*["\']([^"\']+)', svg)
    return m.group(1) if m else ""


def _pair_renders_to_svgs(documents: list[str], renders: list[Image.Image]) -> list[Image.Image | None]:
    if not renders:
        return [None] * len(documents)
    if len(documents) == 1:
        return [renders[-1]]
    remaining = list(range(len(renders)))
    paired: list[Image.Image | None] = []
    for svg in documents:
        parts = re.split(r"[\s,]+", _view_box(svg).strip())[2:4]
        ratio: float | None = None
        if len(parts) == 2:
            try:
                h_val = float(parts[1])
                if h_val > 0:
                    ratio = float(parts[0]) / h_val
            except ValueError:
                ratio = None
        pool = remaining if remaining else list(range(len(renders)))
        index = min(
            pool,
            key=lambda i, r=ratio: abs(renders[i].width / max(1, renders[i].height) - r) if r else 0.0,
        )
        if index in remaining:
            remaining.remove(index)
        paired.append(renders[index])
    return paired


def _run_embed_fonts_sync(svg: str) -> str:
    if _comfy_embed_fonts is None or "fonts.googleapis.com" not in svg:
        return svg
    try:
        try:
            asyncio.get_running_loop()
            with ThreadPoolExecutor(max_workers=1) as pool:
                return pool.submit(asyncio.run, _comfy_embed_fonts(svg)).result(timeout=60)
        except RuntimeError:
            return asyncio.run(_comfy_embed_fonts(svg))
    except Exception as exc:  # noqa: BLE001
        _log.warning("[GoogleEnterpriseNanoBanana3SVG] Font embedding skipped: %s", core.sanitize_err(exc))
        return svg


def _bytes_to_pil(raw: bytes) -> Image.Image:
    im = Image.open(BytesIO(raw))
    im.load()
    return im


def _pil_to_comfy_tensor(im: Image.Image) -> torch.Tensor:
    buf = BytesIO()
    if im.mode in ("RGBA", "LA", "PA") or "transparency" in im.info:
        im.convert("RGBA").save(buf, format="PNG")
    else:
        im.convert("RGB").save(buf, format="PNG")
    return core.bytes_to_comfy_tensor(buf.getvalue(), keep_alpha=True)


def _tensor_to_pil_raw(t: torch.Tensor) -> Image.Image:
    return _bytes_to_pil(core.tensor_to_png_bytes(t, keep_alpha=True))


def _extract_svg_from_interaction(
    interaction: Any,
    client: genai.Client,
    is_vertex: bool,
    cfg: dict[str, str],
) -> tuple[list[str], list[bytes], list[bytes]]:
    """Return (svg_documents, pre_svg_candidate_rasters, post_svg_render_rasters) from an Interaction."""
    extracted = core.extract_interaction_images(interaction, client, is_vertex, cfg)
    svg_docs: list[str] = []
    pre_rasters: list[bytes] = []
    post_rasters: list[bytes] = []
    seen_svg = False

    for raw_bytes, mime in extracted:
        if _is_svg_pair(raw_bytes, mime):
            seen_svg = True
            svg_docs.append(raw_bytes.decode("utf-8", errors="replace"))
        else:
            if seen_svg:
                post_rasters.append(raw_bytes)
            else:
                pre_rasters.append(raw_bytes)

    # Fallback: check if SVG markup was returned inside model text output
    if not svg_docs:
        txt = core.extract_interaction_text(interaction)
        matches = re.findall(r"<svg\b[^>]*>[\s\S]*?</svg>", txt, flags=re.IGNORECASE)
        if matches:
            svg_docs.extend(matches)
            # When SVG came from text, any extracted rasters serve as preview renders
            post_rasters = pre_rasters + post_rasters
            pre_rasters = []

    # If an SVG appeared after the only raster preview (e.g. PNG first, SVG second), promote raster to preview
    if svg_docs and not post_rasters and pre_rasters:
        post_rasters = [pre_rasters[-1]]
        pre_rasters = pre_rasters[:-1]

    return svg_docs, pre_rasters, post_rasters


def _extract_svg_from_generate_content(
    resp: Any,
    client: genai.Client,
    is_vertex: bool,
    cfg: dict[str, str],
) -> tuple[list[str], list[bytes], list[bytes], str]:
    """Return (svg_documents, candidate_rasters, render_rasters, detail_text) from GenerateContentResponse."""
    ordered: list[Any] = []
    for cand in _get_field(resp, "candidates", None) or []:
        content = _get_field(cand, "content", None)
        for part in _get_field(content, "parts", None) or []:
            ordered.append(part)

    svg_indices: list[tuple[int, str]] = []
    tool_svg_indices: list[tuple[int, str]] = []
    raster_indices: list[tuple[int, bytes]] = []
    texts: list[str] = []

    for idx, part in enumerate(ordered):
        is_thought = bool(_get_field(part, "thought", False))
        txt = _get_field(part, "text", None)
        if isinstance(txt, str) and txt.strip() and not is_thought:
            texts.append(txt.strip())

        tool_call = _get_field(part, "tool_call", None) or _get_field(part, "toolCall", None)
        if tool_call is not None:
            args = _get_field(tool_call, "args", None) or {}
            if isinstance(args, dict) and isinstance(args.get("svg_code"), str) and args["svg_code"].strip():
                tool_svg_indices.append((idx, args["svg_code"]))

        if is_thought:
            continue

        inline = _get_field(part, "inline_data", None) or _get_field(part, "inlineData", None)
        file_data = _get_field(part, "file_data", None) or _get_field(part, "fileData", None)

        raw_bytes: bytes | None = None
        mime = ""
        if inline is not None and _get_field(inline, "data", None):
            raw_d = _get_field(inline, "data")
            raw_bytes = base64.b64decode(raw_d) if isinstance(raw_d, str) else bytes(raw_d)
            mime = str(_get_field(inline, "mime_type", "") or _get_field(inline, "mimeType", "") or "")
        elif file_data is not None and (_get_field(file_data, "file_uri", None) or _get_field(file_data, "fileUri", None)):
            f_uri = _get_field(file_data, "file_uri", None) or _get_field(file_data, "fileUri", None)
            raw_bytes = core.download_uri_bytes(client, is_vertex, cfg, f_uri, timeout_s=_NB3_TIMEOUT_S)
            mime = str(_get_field(file_data, "mime_type", "") or _get_field(file_data, "mimeType", "") or "")

        if raw_bytes:
            if _is_svg_pair(raw_bytes, mime):
                svg_indices.append((idx, raw_bytes.decode("utf-8", errors="replace")))
            else:
                raster_indices.append((idx, raw_bytes))

    detail_text = "\n".join(texts)

    if svg_indices:
        boundary = svg_indices[0][0]
        passes = [s for _, s in svg_indices]
    elif tool_svg_indices:
        boundary = tool_svg_indices[-1][0]
        passes = [s for _, s in tool_svg_indices]
    else:
        matches = re.findall(r"<svg\b[^>]*>[\s\S]*?</svg>", detail_text, flags=re.IGNORECASE)
        if not matches:
            return [], [], [], detail_text
        return matches, [], [b for _, b in raster_indices], detail_text

    pre_rasters = [b for i, b in raster_indices if i < boundary]
    post_rasters = [b for i, b in raster_indices if i > boundary]
    if not post_rasters and pre_rasters:
        post_rasters = [pre_rasters[-1]]
        pre_rasters = pre_rasters[:-1]

    if post_rasters and len(passes) > len(post_rasters):
        picked: list[int] = []
        seen_vb: set[str] = set()
        for i in reversed(range(len(passes))):
            vb = _view_box(passes[i])
            if len(picked) < len(post_rasters) and vb not in seen_vb:
                seen_vb.add(vb)
                picked.append(i)
        for i in reversed(range(len(passes))):
            if len(picked) < len(post_rasters) and i not in picked:
                picked.append(i)
        docs = [passes[i] for i in sorted(picked)]
    else:
        docs = passes

    return docs, pre_rasters, post_rasters, detail_text


def _finalize_svg_outputs(
    documents: list[str],
    candidate_bytes: list[bytes],
    render_bytes: list[bytes],
    input_images: list[torch.Tensor],
) -> tuple[IO.SVG.Type, list[torch.Tensor], str]:
    candidates_pil = [_bytes_to_pil(b) for b in candidate_bytes]
    renders_pil = [_bytes_to_pil(b) for b in render_bytes]

    if _comfy_image_references is not None:
        needed_refs = 0
        for doc in documents:
            try:
                needed_refs += len(_comfy_image_references(doc))
            except Exception:
                pass
        if needed_refs > len(candidates_pil) and input_images:
            candidates_pil.extend(_tensor_to_pil_raw(t) for t in input_images)

    paired_renders = _pair_renders_to_svgs(documents, renders_pil)
    final_docs: list[str] = []
    preview_tensors: list[torch.Tensor] = []

    for doc, render_im in zip(documents, paired_renders):
        svg_str = doc
        if (
            _comfy_image_references is not None
            and _comfy_embed_matched_layers is not None
            and render_im is not None
            and candidates_pil
        ):
            try:
                if _comfy_image_references(svg_str):
                    svg_str = _comfy_embed_matched_layers(svg_str, candidates_pil, render_im)
            except Exception as exc:  # noqa: BLE001
                _log.warning("[GoogleEnterpriseNanoBanana3SVG] Layer embedding skipped: %s", core.sanitize_err(exc))
        svg_str = _run_embed_fonts_sync(svg_str)
        final_docs.append(svg_str)
        if render_im is not None:
            preview_tensors.append(_pil_to_comfy_tensor(render_im))

    if not preview_tensors:
        # Provide a clean placeholder preview if a response returned SVG without a flattened PNG render
        preview_tensors = [torch.zeros((1, 64, 64, 3), dtype=torch.float32)]

    svg_obj = IO.SVG.Type([BytesIO(s.encode("utf-8")) for s in final_docs])
    preview_batches = _nano_banana_3_batches(preview_tensors)
    return svg_obj, preview_batches, "\n\n".join(final_docs)


class GoogleEnterpriseNanoBanana3(IO.ComfyNode):
    """Full-featured direct Google API node for Nano Banana 3 & Gemini image models."""

    @classmethod
    def define_schema(cls) -> IO.Schema:
        return IO.Schema(
            node_id="GoogleEnterpriseNanoBanana3",
            display_name="🍌 Google 直连 Nano Banana 3 (全能力动态版)",
            category=core.CATEGORY_ROOT,
            description=(
                "直连 Google Nano Banana 3（支持 Vertex AI 与 Gemini Developer API），"
                "支持动态 1-14 张参考图、1K/2K/4K/8K 与自定义像素、原生透明 RGBA 与 alpha_mask、"
                "图层拆解、蒙版硬编辑、Google 网页/识图搜索增强与多轮 interaction_id 连续改图。"
            ),
            inputs=[
                core.GOOGLE_ENT_CONFIG_TYPE.Input(
                    "config_override",
                    optional=True,
                    tooltip="可选：连接 GoogleEnterpriseConfig 覆盖凭证、区域或代理配置；留空读取根目录 google_enterprise_config.json。",
                ),
                IO.Autogrow.Input(
                    "images",
                    template=IO.Autogrow.TemplateNames(
                        IO.Image.Input("image"),
                        names=[f"image_{i}" for i in range(1, _MAX_REF_IMAGES + 1)],
                        min=0,
                    ),
                    tooltip="动态参考图插槽（0-14 张，拖入一张自动长出下一槽位）。接入 mask 时 image_1 作为被编辑底图。",
                ),
                IO.Mask.Input(
                    "mask",
                    optional=True,
                    tooltip=(
                        "可选硬蒙版编辑（作用于 image_1）：白色(>127)为重绘区、黑色为严格保留区。"
                        "节点自动将底图缩放到 512..2048 瓦片范围并将蒙版二值化为同尺寸无损 PNG；启用时忽略 resolution、system_prompt 与搜索工具。"
                    ),
                ),
                IO.Combo.Input(
                    "model",
                    options=NANO_BANANA_3_MODELS,
                    default="gemini-nano-banana-3",
                    tooltip="选择生图模型（默认最新付费旗舰 gemini-nano-banana-3）。",
                ),
                IO.String.Input(
                    "prompt",
                    multiline=True,
                    default="电影级实拍画面，柔和体积光，细腻光影质感，无黑边无文字",
                    tooltip="生图、改图、蒙版局部重绘、透明抠图或图层拆解提示词。",
                ),
                IO.DynamicCombo.Input(
                    "resolution",
                    options=[
                        _nano_banana_3_preset("2K"),
                        _nano_banana_3_preset("1K"),
                        _nano_banana_3_preset("4K"),
                        _nano_banana_3_preset("8K"),
                        IO.DynamicCombo.Option(
                            "custom",
                            [
                                IO.Int.Input(
                                    "width",
                                    default=1536,
                                    min=512,
                                    max=5632,
                                    step=32,
                                    tooltip="自定义输出宽度（步长 32，总像素 width×height <= 2048×2048，长宽比 <= 8:1）。",
                                ),
                                IO.Int.Input(
                                    "height",
                                    default=1024,
                                    min=512,
                                    max=5632,
                                    step=32,
                                    tooltip="自定义输出高度（步长 32，总像素 width×height <= 2048×2048，长宽比 <= 8:1）。",
                                ),
                            ],
                        ),
                    ],
                    tooltip="动态分辨率选择：支持 2K/1K/4K/8K 档位（联动画面比例）或 custom 自定义像素尺寸。",
                ),
                IO.Combo.Input(
                    "background",
                    options=["auto", "opaque", "transparent"],
                    default="auto",
                    tooltip="背景透明模式：transparent 返回原生 RGBA 透明图（自动强制 image/png）；图层拆解建议保持 auto。",
                ),
                IO.Combo.Input(
                    "mime_type",
                    options=["image/png", "image/jpeg"],
                    default="image/png",
                    tooltip="输出编码格式（当 background=transparent 时自动强制 image/png 避免 400 错误）。",
                ),
                IO.Combo.Input(
                    "thinking_level",
                    options=["minimal", "medium", "high"],
                    default="medium",
                    tooltip="推理深度（minimal/medium/high；API 禁用 low）。复杂排版、图层拆解、深度/法线图建议 high。",
                ),
                IO.Boolean.Input(
                    "google_search",
                    default=False,
                    tooltip="启用 Google 实时网页搜索增强（接入 mask 时自动关闭）。",
                ),
                IO.Boolean.Input(
                    "image_search",
                    default=False,
                    tooltip="启用 Google 识图/图像搜索增强（接入 mask 时自动关闭）。",
                ),
                IO.Int.Input(
                    "batch_size",
                    default=1,
                    min=1,
                    max=8,
                    step=1,
                    tooltip="一次并发抽卡张数（1-8）。",
                ),
                IO.Int.Input(
                    "seed",
                    default=42,
                    min=0,
                    max=2147483647,
                    control_after_generate=True,
                    tooltip="用于触发 ComfyUI 重新生成（Nano Banana 3 模型本身不使用随机种子）。",
                ),
                IO.String.Input(
                    "previous_interaction_id",
                    default="",
                    optional=True,
                    tooltip="可选：填入上一轮输出的 interaction_id 进行多轮对话式连续改图。",
                ),
                IO.Combo.Input(
                    "input_detail",
                    options=["auto", "low", "medium", "high", "ultra_high"],
                    default="auto",
                    optional=True,
                    advanced=True,
                    tooltip="参考图视觉读取精度（auto 使用默认 high；接入 mask 时 image_1 始终使用默认精度）。",
                ),
                IO.Combo.Input(
                    "response_modalities",
                    options=["IMAGE+TEXT", "IMAGE"],
                    default="IMAGE+TEXT",
                    optional=True,
                    advanced=True,
                    tooltip="响应模态：IMAGE+TEXT 同时返回说明文字与图像，IMAGE 仅返回图像。",
                ),
                IO.String.Input(
                    "system_prompt",
                    multiline=True,
                    default="",
                    optional=True,
                    advanced=True,
                    tooltip="可选系统提示词（高级；接入 mask 时自动省略以符合 API 规范）。",
                ),
            ],
            outputs=[
                IO.Image.Output(
                    display_name="images",
                    is_output_list=True,
                    tooltip="生成的图像列表（透明模式保留 4 通道 RGBA；多图层拆解自动按同尺寸批处理输出）。",
                ),
                IO.Mask.Output(
                    display_name="alpha_mask",
                    is_output_list=True,
                    tooltip="与 images 一一对应的 Alpha 蒙版（RGBA 提取真实 Alpha 通道，RGB 输出全白 1.0 蒙版）。",
                ),
                IO.String.Output(
                    display_name="text",
                    tooltip="模型返回的说明文字或检索摘要。",
                ),
                IO.String.Output(
                    display_name="interaction_id",
                    tooltip="本轮 Interactions API 会话 ID，可连到下一节点的 previous_interaction_id 实现多轮连续改图。",
                ),
            ],
        )

    @classmethod
    def execute(
        cls,
        model: str,
        prompt: str,
        resolution: dict[str, Any],
        background: str,
        mime_type: str,
        thinking_level: str,
        google_search: bool,
        image_search: bool,
        batch_size: int,
        seed: int,
        images: dict[str, Any] | None = None,
        config_override: dict[str, Any] | None = None,
        mask: torch.Tensor | None = None,
        previous_interaction_id: str = "",
        input_detail: str = "auto",
        response_modalities: str = "IMAGE+TEXT",
        system_prompt: str = "",
    ) -> IO.NodeOutput:
        prompt_clean = str(prompt or "").strip()
        if not prompt_clean:
            raise ValueError("提示词 prompt 不能为空，请输入生图或编辑指令。")

        thinking_norm = _validate_thinking_level(thinking_level, ("minimal", "medium", "high"))
        bg_norm = str(background or "auto").strip().lower()
        if bg_norm not in ("auto", "opaque", "transparent"):
            bg_norm = "auto"

        # Auto-enforce lossless PNG when requesting transparent RGBA output
        effective_mime = "image/png" if bg_norm == "transparent" else str(mime_type or "image/png").strip().lower()
        if effective_mime not in ("image/png", "image/jpeg"):
            effective_mime = "image/png"

        detail_norm = str(input_detail or "auto").strip().lower()
        if detail_norm not in ("auto", "low", "medium", "high", "ultra_high"):
            detail_norm = "auto"

        modalities_mode = str(response_modalities or "IMAGE+TEXT").strip().upper()
        interactions_modalities = ["image"] if modalities_mode == "IMAGE" else ["text", "image"]
        gc_modalities = ["IMAGE"] if modalities_mode == "IMAGE" else ["TEXT", "IMAGE"]

        prev_id = str(previous_interaction_id or "").strip()
        sys_text = str(system_prompt or "").strip()
        count = max(1, min(8, int(batch_size or 1)))
        is_nb3 = model == "gemini-nano-banana-3"

        image_tensors = _extract_autogrow_images(images, max_images=_MAX_REF_IMAGES)

        # Resolve mask vs resolution configuration
        has_mask = mask is not None
        base_png: bytes | None = None
        mask_png: bytes | None = None
        extra_pngs: list[bytes] = []
        ref_pngs: list[bytes] = []

        target_image_size: str | None = None
        target_aspect_ratio: str | None = None
        is_custom_res = False
        res_mode = str((resolution or {}).get("resolution", "2K"))

        if has_mask:
            if not image_tensors:
                raise ValueError("使用蒙版编辑 (mask) 时，必须先在 images.image_1 接入底图。")
            h0, w0 = int(image_tensors[0].shape[1]), int(image_tensors[0].shape[2])
            if max(w0, h0) > 8 * min(w0, h0):
                raise ValueError(f"底图 image_1 ({w0}x{h0}) 长宽比超过 8:1 上限，无法执行蒙版编辑。")
            fitted_base = _fit_nano_banana_3_mask_base(image_tensors[0][:1])
            mask_t = mask.unsqueeze(0) if mask.ndim == 2 else mask
            mask_bin = resize_mask_to_image(mask_t[:1], fitted_base, allow_gradient=False)
            if not bool(mask_bin.any()):
                raise ValueError("蒙版为空（全黑）：请将需要编辑的区域涂成白色（灰度 > 127）。")
            mask_rgb = convert_mask_to_image(mask_bin)
            base_png = core.tensor_to_png_bytes(fitted_base, keep_alpha=False)
            mask_png = core.tensor_to_png_bytes(mask_rgb, keep_alpha=False)
            extra_pngs = [core.tensor_to_png_bytes(t, keep_alpha=True) for t in image_tensors[1:]]
            # Google mask edits forbid system_prompt and search tools; resolution follows base_image
            sys_text = ""
            eff_google_search = False
            eff_image_search = False
        else:
            ref_pngs = [core.tensor_to_png_bytes(t, keep_alpha=True) for t in image_tensors]
            eff_google_search = bool(google_search)
            eff_image_search = bool(image_search)
            if res_mode == "custom":
                is_custom_res = True
                w_custom = int((resolution or {}).get("width", 1536))
                h_custom = int((resolution or {}).get("height", 1024))
                if w_custom < 512 or h_custom < 512 or w_custom > 5632 or h_custom > 5632:
                    raise ValueError(f"自定义分辨率 {w_custom}x{h_custom} 超出 512..5632 像素范围。")
                if w_custom * h_custom > 2048 * 2048:
                    raise ValueError(
                        f"自定义分辨率 {w_custom}x{h_custom} 总像素超过 2048×2048 上限，请调小宽高或改用 2K/4K/8K 档位。"
                    )
                if max(w_custom, h_custom) > 8 * min(w_custom, h_custom):
                    raise ValueError(
                        f"自定义分辨率 {w_custom}x{h_custom} 长宽比超过 8:1 上限。"
                    )
                target_image_size = f"{w_custom}x{h_custom}"
                target_aspect_ratio = None
            else:
                target_image_size = res_mode
                ar_choice = str((resolution or {}).get("aspect_ratio", "auto") or "auto")
                if ar_choice != "auto":
                    target_aspect_ratio = ar_choice
                elif image_tensors and target_image_size != "1K":
                    target_aspect_ratio = _standard_aspect_ratio(image_tensors[0])

        cfg = core.load_merged_config(config_override)
        client, is_vertex = core.build_client(cfg, timeout_s=_NB3_TIMEOUT_S, api_version="v1beta")

        # Build Interactions API input payload
        if has_mask:
            assert base_png is not None and mask_png is not None
            interaction_input: Any = [
                {
                    "type": "image",
                    "mime_type": "image/png",
                    "data": base64.b64encode(base_png).decode("ascii"),
                    "annotations": [{"type": "image_metadata", "reference_type": "base_image"}],
                },
                {
                    "type": "image",
                    "mime_type": "image/png",
                    "data": base64.b64encode(mask_png).decode("ascii"),
                    "annotations": [{"type": "image_metadata", "reference_type": "mask"}],
                },
            ]
            for extra_b in extra_pngs:
                item: dict[str, Any] = {
                    "type": "image",
                    "mime_type": "image/png",
                    "data": base64.b64encode(extra_b).decode("ascii"),
                }
                if detail_norm != "auto":
                    item["resolution"] = detail_norm
                interaction_input.append(item)
            interaction_input.append({"type": "text", "text": prompt_clean})
        elif ref_pngs:
            interaction_input = []
            for ref_b in ref_pngs:
                item = {
                    "type": "image",
                    "mime_type": "image/png",
                    "data": base64.b64encode(ref_b).decode("ascii"),
                }
                if detail_norm != "auto":
                    item["resolution"] = detail_norm
                interaction_input.append(item)
            interaction_input.append({"type": "text", "text": prompt_clean})
        else:
            interaction_input = prompt_clean

        interaction_tools = _build_interaction_search_tools(eff_google_search, eff_image_search)
        gc_tools = _build_gc_search_tools(eff_google_search, eff_image_search)

        def _build_interaction_kwargs(model_name: str) -> dict[str, Any]:
            resp_fmt: dict[str, Any] = {"type": "image"}
            if is_nb3 or effective_mime == "image/png":
                resp_fmt["mime_type"] = effective_mime
            if is_nb3:
                resp_fmt["background"] = bg_norm
            elif bg_norm != "auto":
                resp_fmt["background"] = bg_norm
            if target_image_size is not None:
                resp_fmt["image_size"] = target_image_size
            if target_aspect_ratio is not None:
                resp_fmt["aspect_ratio"] = target_aspect_ratio
            if is_vertex:
                resp_fmt["delivery"] = "inline"

            gen_cfg: dict[str, Any] = {"thinking_level": thinking_norm}
            # NEVER send max_output_tokens; NEVER send seed for gemini-nano-banana-3

            kw: dict[str, Any] = {
                "model": model_name,
                "input": interaction_input,
                "response_modalities": interactions_modalities,
                "response_format": resp_fmt,
                "generation_config": gen_cfg,
            }
            if prev_id:
                kw["previous_interaction_id"] = prev_id
            if interaction_tools:
                kw["tools"] = interaction_tools
            if sys_text:
                kw["system_instruction"] = sys_text
            return kw

        def _build_gc_parts() -> list[genai_types.Part]:
            parts: list[genai_types.Part] = [genai_types.Part.from_text(text=prompt_clean)]
            if has_mask:
                assert base_png is not None and mask_png is not None
                parts.append(
                    genai_types.Part(
                        inline_data=genai_types.Blob(mime_type="image/png", data=base_png),
                        image_metadata=genai_types.ImageMetadata(reference_type="BASE_IMAGE"),
                    )
                )
                parts.append(
                    genai_types.Part(
                        inline_data=genai_types.Blob(mime_type="image/png", data=mask_png),
                        image_metadata=genai_types.ImageMetadata(reference_type="MASK"),
                    )
                )
                for extra_b in extra_pngs:
                    p_kw: dict[str, Any] = {
                        "inline_data": genai_types.Blob(mime_type="image/png", data=extra_b),
                    }
                    if detail_norm != "auto":
                        p_kw["media_resolution"] = genai_types.PartMediaResolution(
                            level=f"MEDIA_RESOLUTION_{detail_norm.upper()}"
                        )
                    parts.append(genai_types.Part(**p_kw))
            else:
                for ref_b in ref_pngs:
                    p_kw = {
                        "inline_data": genai_types.Blob(mime_type="image/png", data=ref_b),
                    }
                    if detail_norm != "auto":
                        p_kw["media_resolution"] = genai_types.PartMediaResolution(
                            level=f"MEDIA_RESOLUTION_{detail_norm.upper()}"
                        )
                    parts.append(genai_types.Part(**p_kw))
            return parts

        def _call_generate_content(local_client: genai.Client) -> tuple[list[bytes], str, str]:
            if prev_id:
                raise RuntimeError(
                    "当前请求指定了 previous_interaction_id（多轮对话改图），仅支持 Interactions API；"
                    "若同时使用了 custom 自定义像素，请改用 1K/2K/4K/8K 档位或切换到支持 Interactions 的端点。"
                )
            parts = _build_gc_parts()
            candidates = VERTEX_NB3_CANDIDATES.get(model, [model]) if is_vertex else [model]
            last_exc: Exception | None = None
            resp = None

            for cand_m in candidates:
                for modalities_try in (
                    [gc_modalities, ["TEXT", "IMAGE"]] if gc_modalities != ["TEXT", "IMAGE"] else [gc_modalities]
                ):
                    img_cfg_kw: dict[str, Any] = {}
                    if is_nb3 or bg_norm != "auto":
                        img_cfg_kw["background"] = bg_norm.upper()
                    if target_image_size is not None:
                        img_cfg_kw["image_size"] = target_image_size
                    if target_aspect_ratio is not None:
                        img_cfg_kw["aspect_ratio"] = target_aspect_ratio
                    if is_vertex:
                        img_cfg_kw["image_output_options"] = genai_types.ImageConfigImageOutputOptions(
                            mime_type=effective_mime,
                            compression_quality=95 if effective_mime == "image/jpeg" else None,
                        )

                    cfg_kw: dict[str, Any] = {
                        "response_modalities": modalities_try,
                        "image_config": genai_types.ImageConfig(**img_cfg_kw),
                        "thinking_config": genai_types.ThinkingConfig(thinking_level=thinking_norm.upper()),
                    }
                    if gc_tools:
                        cfg_kw["tools"] = gc_tools
                    if sys_text:
                        cfg_kw["system_instruction"] = sys_text

                    gen_cfg = genai_types.GenerateContentConfig(**cfg_kw)
                    try:
                        resp = core.with_transient_retry(
                            lambda cm=cand_m, gc=gen_cfg: local_client.models.generate_content(
                                model=cm,
                                contents=parts,
                                config=gc,
                            ),
                            label=f"NB3 generate_content {cand_m}",
                        )
                        break
                    except Exception as exc:  # noqa: BLE001
                        last_exc = exc
                        err_l = str(exc).lower()
                        # Retry once without thinking_config on older non-NB3 models if rejected
                        if not is_nb3 and "thinking" in err_l and "thinking_config" in cfg_kw:
                            cfg_kw.pop("thinking_config", None)
                            try:
                                resp = core.with_transient_retry(
                                    lambda cm=cand_m, gc=genai_types.GenerateContentConfig(**cfg_kw): local_client.models.generate_content(
                                        model=cm,
                                        contents=parts,
                                        config=gc,
                                    ),
                                    label=f"NB3 generate_content(no-think) {cand_m}",
                                )
                                break
                            except Exception as exc2:  # noqa: BLE001
                                last_exc = exc2
                                err_l = str(exc2).lower()
                        if modalities_try == ["IMAGE"] and ("modalit" in err_l or "400" in err_l or "invalid" in err_l):
                            continue
                        if _is_endpoint_unavailable_err(exc):
                            break
                        raise
                if resp is not None:
                    break

            if resp is None:
                raise last_exc or RuntimeError(f"未能调用模型 {model}。")

            pairs, out_text = core.extract_generate_content_images(resp)
            rasters = [b for b, m in pairs if not _is_svg_pair(b, m)]
            if not rasters:
                raise RuntimeError(f"模型未返回图像数据。{out_text[:300]}".strip())
            return rasters, out_text, ""

        def _call_interaction_once(local_client: genai.Client) -> tuple[list[bytes], str, str]:
            candidates = VERTEX_NB3_CANDIDATES.get(model, [model]) if is_vertex else [model]
            last_exc: Exception | None = None
            interaction = None

            for cand_m in candidates:
                create_kw = _build_interaction_kwargs(cand_m)
                try:
                    interaction = core.with_transient_retry(
                        lambda kw=create_kw: local_client.interactions.create(**kw),
                        label=f"NB3 interactions {cand_m}",
                    )
                    break
                except Exception as exc:  # noqa: BLE001
                    last_exc = exc
                    err_l = str(exc).lower()
                    # Non-NB3 models may reject thinking_level on Interactions API
                    if not is_nb3 and "thinking" in err_l and "generation_config" in create_kw:
                        retry_kw = dict(create_kw)
                        retry_kw.pop("generation_config", None)
                        try:
                            interaction = core.with_transient_retry(
                                lambda kw=retry_kw: local_client.interactions.create(**kw),
                                label=f"NB3 interactions(no-think) {cand_m}",
                            )
                            break
                        except Exception as exc2:  # noqa: BLE001
                            last_exc = exc2
                    if is_vertex and _is_endpoint_unavailable_err(exc):
                        continue
                    raise

            if interaction is None:
                raise last_exc or RuntimeError(f"Interactions API 未找到模型 {model}。")

            pairs = core.extract_interaction_images(interaction, local_client, is_vertex, cfg)
            rasters = [b for b, m in pairs if not _is_svg_pair(b, m)]
            out_text = core.extract_interaction_text(interaction)
            inter_id = str(_get_field(interaction, "id", "") or "")
            if not rasters:
                raise RuntimeError(f"Interactions API 未返回图像数据。{out_text[:300]}".strip())
            return rasters, out_text, inter_id

        def _run_one(call_idx: int) -> tuple[list[bytes], str, str]:
            local_client, _ = (
                core.build_client(cfg, timeout_s=_NB3_TIMEOUT_S, api_version="v1beta")
                if count > 1
                else (client, is_vertex)
            )
            # Route via Interactions API first; fall back cleanly to models.generate_content on Vertex or custom WxH 400
            try_interactions = True if (not is_vertex or prev_id) else _VERTEX_INTERACTIONS_OK.get(model, True)
            if try_interactions:
                t0 = time.monotonic()
                try:
                    res = _call_interaction_once(local_client)
                    if is_vertex:
                        _VERTEX_INTERACTIONS_OK[model] = True
                    return res
                except Exception as i_exc:  # noqa: BLE001
                    elapsed = time.monotonic() - t0
                    # Custom pixel dimensions (WxH) on Interactions API return 400 -> fall back to generate_content
                    if is_custom_res and not prev_id and (_is_bad_request_err(i_exc) or _is_endpoint_unavailable_err(i_exc)):
                        _log.info(
                            "[GoogleEnterpriseNanoBanana3] Interactions rejected custom size %s, falling back to generate_content: %s",
                            target_image_size,
                            core.sanitize_err(i_exc),
                        )
                        return _call_generate_content(local_client)
                    if is_vertex and not prev_id:
                        if _is_endpoint_unavailable_err(i_exc):
                            _VERTEX_INTERACTIONS_OK[model] = False
                            _log.info(
                                "[GoogleEnterpriseNanoBanana3] Vertex Interactions unavailable for %s, falling back to generate_content: %s",
                                model,
                                core.sanitize_err(i_exc),
                            )
                            return _call_generate_content(local_client)
                        if _is_bad_request_err(i_exc) or core.is_transient_err(i_exc, elapsed):
                            _log.info(
                                "[GoogleEnterpriseNanoBanana3] Vertex Interactions failed on this request, falling back to generate_content: %s",
                                core.sanitize_err(i_exc),
                            )
                            return _call_generate_content(local_client)
                    raise
            return _call_generate_content(local_client)

        try:
            if count == 1:
                results = [_run_one(0)]
            else:
                with ThreadPoolExecutor(max_workers=min(4, count)) as pool:
                    results = list(pool.map(_run_one, range(count)))
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(
                _format_nb3_error(
                    exc,
                    is_vertex=is_vertex,
                    cfg=cfg,
                    action="生图/编辑",
                    resolution=res_mode,
                )
            ) from None

        all_img_tensors: list[torch.Tensor] = []
        texts: list[str] = []
        interaction_id_out = ""
        for rasters, txt, inter_id in results:
            for b in rasters:
                all_img_tensors.append(core.bytes_to_comfy_tensor(b, keep_alpha=True))
            if txt:
                texts.append(txt)
            if inter_id and not interaction_id_out:
                interaction_id_out = inter_id

        if not all_img_tensors:
            raise RuntimeError("Google Nano Banana 3 未返回任何可用图像。")

        img_batches = _nano_banana_3_batches(all_img_tensors)
        alpha_batches = _alpha_masks_for_batches(img_batches)
        joined_text = "\n\n".join(texts)
        return IO.NodeOutput(img_batches, alpha_batches, joined_text, interaction_id_out)


class GoogleEnterpriseNanoBanana3Upscale(IO.ComfyNode):
    """Direct 2K/4K/8K upscaling of 1..14 images with Nano Banana 3."""

    @classmethod
    def define_schema(cls) -> IO.Schema:
        return IO.Schema(
            node_id="GoogleEnterpriseNanoBanana3Upscale",
            display_name="🔍 Google 直连 Nano Banana 3 超分 (2K/4K/8K)",
            category=core.CATEGORY_ROOT,
            description=(
                "使用 Nano Banana 3 原生超分任务（task=upscale）对 1-14 张图像直接放大到 2K/4K/8K，"
                "自动保持构图与比例（纯图输入、无提示词）。"
            ),
            inputs=[
                IO.Autogrow.Input(
                    "images",
                    template=IO.Autogrow.TemplateNames(
                        IO.Image.Input("image"),
                        names=[f"image_{i}" for i in range(1, _MAX_REF_IMAGES + 1)],
                        min=1,
                    ),
                    tooltip="待超分的输入图片（1-14 张，拖入自动扩展下一个槽位）。",
                ),
                IO.Combo.Input(
                    "resolution",
                    options=["2K", "4K", "8K"],
                    default="4K",
                    tooltip="目标超分档位：2K（约 4MP）、4K（约 16.7MP）、8K（约 67MP，需输入图 >= 2K / 约 2MP）。",
                ),
                IO.Combo.Input(
                    "mime_type",
                    options=["image/png", "image/jpeg"],
                    default="image/png",
                    tooltip="输出编码格式（无损 PNG 或 JPEG）。",
                ),
                IO.Int.Input(
                    "seed",
                    default=42,
                    min=0,
                    max=2147483647,
                    control_after_generate=True,
                    tooltip="用于触发 ComfyUI 重新执行（超分模型本身不使用随机种子）。",
                ),
                core.GOOGLE_ENT_CONFIG_TYPE.Input(
                    "config_override",
                    optional=True,
                    tooltip="可选：连接 GoogleEnterpriseConfig 覆盖凭证、区域或代理配置。",
                ),
            ],
            outputs=[
                IO.Image.Output(
                    display_name="images",
                    is_output_list=True,
                    tooltip="超分后的高清图像列表（同尺寸自动合并为批次）。",
                ),
            ],
        )

    @classmethod
    def execute(
        cls,
        images: dict[str, Any],
        resolution: str,
        mime_type: str,
        seed: int,
        config_override: dict[str, Any] | None = None,
    ) -> IO.NodeOutput:
        frames = _extract_autogrow_images(images, max_images=_MAX_REF_IMAGES)
        if not frames:
            raise ValueError("超分节点至少需要输入 1 张图片（请连接 images.image_1）。")

        res_norm = str(resolution or "4K").strip().upper()
        if res_norm not in ("2K", "4K", "8K"):
            raise ValueError(f"不支持的超分分辨率：{resolution}，仅支持 2K / 4K / 8K。")

        mime_norm = str(mime_type or "image/png").strip().lower()
        if mime_norm not in ("image/png", "image/jpeg"):
            mime_norm = "image/png"

        png_list: list[bytes] = []
        for idx, frame in enumerate(frames, 1):
            h, w = int(frame.shape[1]), int(frame.shape[2])
            if max(w, h) > 8 * min(w, h):
                raise ValueError(f"第 {idx} 张输入图 ({w}x{h}) 长宽比超过 8:1 上限，无法执行超分。")
            png_list.append(core.tensor_to_png_bytes(frame, keep_alpha=True))

        cfg = core.load_merged_config(config_override)
        client, is_vertex = core.build_client(cfg, timeout_s=_NB3_TIMEOUT_S, api_version="v1beta")
        model = "gemini-nano-banana-3"

        def _call_interactions_upscale() -> list[bytes]:
            # Strict NB3 upscale rule: image-only input, NO text prompt, NO aspect_ratio, NO tools, NO max_output_tokens
            input_items = [
                {
                    "type": "image",
                    "mime_type": "image/png",
                    "data": base64.b64encode(b).decode("ascii"),
                }
                for b in png_list
            ]
            resp_fmt: dict[str, Any] = {
                "type": "image",
                "image_size": res_norm,
                "mime_type": mime_norm,
            }
            if is_vertex:
                resp_fmt["delivery"] = "inline"

            candidates = VERTEX_NB3_CANDIDATES.get(model, [model]) if is_vertex else [model]
            last_exc: Exception | None = None
            interaction = None
            for cand_m in candidates:
                create_kw: dict[str, Any] = {
                    "model": cand_m,
                    "input": input_items,
                    "response_modalities": ["image"],
                    "generation_config": {"image_config": {"task": "upscale"}},
                    "response_format": resp_fmt,
                }
                try:
                    interaction = core.with_transient_retry(
                        lambda kw=create_kw: client.interactions.create(**kw),
                        label=f"NB3 upscale interactions {cand_m}",
                    )
                    break
                except Exception as exc:  # noqa: BLE001
                    last_exc = exc
                    if is_vertex and _is_endpoint_unavailable_err(exc):
                        continue
                    raise

            if interaction is None:
                raise last_exc or RuntimeError("Interactions API 未找到 Nano Banana 3 超分模型。")

            pairs = core.extract_interaction_images(interaction, client, is_vertex, cfg)
            rasters = [b for b, m in pairs if not _is_svg_pair(b, m)]
            if not rasters:
                txt = core.extract_interaction_text(interaction)
                raise RuntimeError(f"超分接口未返回图像。{txt[:300]}".strip())
            return rasters

        def _call_gc_upscale_one(png_bytes: bytes) -> list[bytes]:
            local_client, _ = (
                core.build_client(cfg, timeout_s=_NB3_TIMEOUT_S, api_version="v1beta")
                if len(png_list) > 1
                else (client, is_vertex)
            )
            candidates = VERTEX_NB3_CANDIDATES.get(model, [model]) if is_vertex else [model]
            img_cfg_kw: dict[str, Any] = {
                "task": "UPSCALE",
                "image_size": res_norm,
            }
            if is_vertex:
                img_cfg_kw["image_output_options"] = genai_types.ImageConfigImageOutputOptions(
                    mime_type=mime_norm,
                    compression_quality=95 if mime_norm == "image/jpeg" else None,
                )
            gen_cfg = genai_types.GenerateContentConfig(
                response_modalities=["IMAGE"],
                image_config=genai_types.ImageConfig(**img_cfg_kw),
            )
            contents = [genai_types.Part.from_bytes(data=png_bytes, mime_type="image/png")]

            last_exc: Exception | None = None
            resp = None
            for cand_m in candidates:
                try:
                    resp = core.with_transient_retry(
                        lambda cm=cand_m: local_client.models.generate_content(
                            model=cm,
                            contents=contents,
                            config=gen_cfg,
                        ),
                        label=f"NB3 upscale generate_content {cand_m}",
                    )
                    break
                except Exception as exc:  # noqa: BLE001
                    last_exc = exc
                    if _is_endpoint_unavailable_err(exc):
                        continue
                    raise
            if resp is None:
                raise last_exc or RuntimeError("Vertex AI 未找到 Nano Banana 3 超分模型。")
            pairs, txt = core.extract_generate_content_images(resp)
            rasters = [b for b, m in pairs if not _is_svg_pair(b, m)]
            if not rasters:
                raise RuntimeError(f"超分未返回图像。{txt[:300]}".strip())
            return rasters

        def _call_gc_upscale_all() -> list[bytes]:
            if len(png_list) == 1:
                return _call_gc_upscale_one(png_list[0])
            with ThreadPoolExecutor(max_workers=min(4, len(png_list))) as pool:
                nested = list(pool.map(_call_gc_upscale_one, png_list))
            return [b for sub in nested for b in sub]

        try:
            try_interactions = True if not is_vertex else _VERTEX_INTERACTIONS_OK.get(model, True)
            if try_interactions:
                t0 = time.monotonic()
                try:
                    out_bytes_list = _call_interactions_upscale()
                    if is_vertex:
                        _VERTEX_INTERACTIONS_OK[model] = True
                except Exception as i_exc:  # noqa: BLE001
                    elapsed = time.monotonic() - t0
                    if is_vertex:
                        if _is_endpoint_unavailable_err(i_exc):
                            _VERTEX_INTERACTIONS_OK[model] = False
                            out_bytes_list = _call_gc_upscale_all()
                        elif _is_bad_request_err(i_exc) or core.is_transient_err(i_exc, elapsed):
                            out_bytes_list = _call_gc_upscale_all()
                        else:
                            raise
                    else:
                        raise
            else:
                out_bytes_list = _call_gc_upscale_all()
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(
                _format_nb3_error(
                    exc,
                    is_vertex=is_vertex,
                    cfg=cfg,
                    action=f"超分 ({res_norm})",
                    resolution=res_norm,
                )
            ) from None

        out_tensors = [core.bytes_to_comfy_tensor(b, keep_alpha=True) for b in out_bytes_list]
        return IO.NodeOutput(_nano_banana_3_batches(out_tensors))


class GoogleEnterpriseNanoBanana3SVG(IO.ComfyNode):
    """Single-turn layered editable vector SVG generation with Nano Banana 3."""

    @classmethod
    def define_schema(cls) -> IO.Schema:
        return IO.Schema(
            node_id="GoogleEnterpriseNanoBanana3SVG",
            display_name="📐 Google 直连 Nano Banana 3 分层矢量 SVG",
            category=core.CATEGORY_ROOT,
            description=(
                "使用 Nano Banana 3 分层矢量任务（task=svg_layering）从提示词或参考设计图生成"
                "含可编辑文字与分组的 SVG 矢量文件及渲染预览图（单轮模式，不启用工具）。"
            ),
            inputs=[
                IO.Autogrow.Input(
                    "images",
                    template=IO.Autogrow.TemplateNames(
                        IO.Image.Input("image"),
                        names=[f"image_{i}" for i in range(1, _MAX_REF_IMAGES + 1)],
                        min=0,
                    ),
                    tooltip="可选：输入要转矢量或参考的设计图（0-14 张，拖入自动扩展下一槽位）。",
                ),
                IO.String.Input(
                    "prompt",
                    multiline=True,
                    default="Minimalist mid-century modern poster design with clean editable vector shapes and crisp typography.",
                    tooltip="描述要生成的分层矢量 SVG，或说明对输入图的矢量化与修改要求。",
                ),
                IO.Combo.Input(
                    "resolution",
                    options=["1K", "2K"],
                    default="2K",
                    tooltip="嵌入 SVG 内的光栅素材清晰度（1K 或 2K）。",
                ),
                IO.Combo.Input(
                    "aspect_ratio",
                    options=NANO_BANANA_3_ASPECT_RATIOS,
                    default="auto",
                    tooltip="输出 SVG 画幅比例（auto 自动选择）。",
                ),
                IO.Combo.Input(
                    "thinking_level",
                    options=["medium", "high"],
                    default="medium",
                    tooltip="SVG 分层推理深度（仅支持 medium / high；high 矢量层次更细腻但耗时更长）。",
                ),
                IO.Int.Input(
                    "seed",
                    default=42,
                    min=0,
                    max=2147483647,
                    control_after_generate=True,
                    tooltip="用于触发 ComfyUI 重新执行（模型本身不使用随机种子）。",
                ),
                IO.String.Input(
                    "system_prompt",
                    multiline=True,
                    default="",
                    optional=True,
                    advanced=True,
                    tooltip="可选系统提示词（高级）。",
                ),
                core.GOOGLE_ENT_CONFIG_TYPE.Input(
                    "config_override",
                    optional=True,
                    tooltip="可选：连接 GoogleEnterpriseConfig 覆盖凭证、区域或代理配置。",
                ),
            ],
            outputs=[
                IO.SVG.Output(
                    display_name="svg",
                    tooltip="分层矢量 SVG 对象（可直接连入 SaveSVGNode 保存为 .svg 文件）。",
                ),
                IO.Image.Output(
                    display_name="preview_image",
                    is_output_list=True,
                    tooltip="Google 渲染的扁平化 PNG 预览图。",
                ),
                IO.String.Output(
                    display_name="svg_code",
                    tooltip="完整 SVG XML 源码文本，可直接预览或下游处理。",
                ),
            ],
        )

    @classmethod
    def execute(
        cls,
        prompt: str,
        resolution: str,
        aspect_ratio: str,
        thinking_level: str,
        seed: int,
        images: dict[str, Any] | None = None,
        system_prompt: str = "",
        config_override: dict[str, Any] | None = None,
    ) -> IO.NodeOutput:
        prompt_clean = str(prompt or "").strip()
        if not prompt_clean:
            raise ValueError("SVG 生成提示词 prompt 不能为空。")

        res_norm = str(resolution or "2K").strip().upper()
        if res_norm not in ("1K", "2K"):
            raise ValueError(f"SVG 分层分辨率仅支持 1K 或 2K，当前为：{resolution}。")

        thinking_norm = _validate_thinking_level(thinking_level, ("medium", "high"))
        image_tensors = _extract_autogrow_images(images, max_images=_MAX_REF_IMAGES)
        ref_pngs = [core.tensor_to_png_bytes(t, keep_alpha=True) for t in image_tensors]

        target_ar: str | None = None
        ar_choice = str(aspect_ratio or "auto").strip()
        if ar_choice != "auto":
            target_ar = ar_choice
        elif image_tensors and res_norm != "1K":
            target_ar = _standard_aspect_ratio(image_tensors[0])

        sys_text = str(system_prompt or "").strip()
        cfg = core.load_merged_config(config_override)
        client, is_vertex = core.build_client(cfg, timeout_s=_NB3_TIMEOUT_S, api_version="v1beta")
        model = "gemini-nano-banana-3"

        def _call_interactions_svg() -> tuple[list[str], list[bytes], list[bytes]]:
            # Strict NB3 svg_layering rule: single-turn (no previous_interaction_id, no tools, no max_output_tokens)
            if ref_pngs:
                input_payload: Any = [
                    {
                        "type": "image",
                        "mime_type": "image/png",
                        "data": base64.b64encode(b).decode("ascii"),
                    }
                    for b in ref_pngs
                ]
                input_payload.append({"type": "text", "text": prompt_clean})
            else:
                input_payload = prompt_clean

            resp_fmt: dict[str, Any] = {
                "type": "image",
                "image_size": res_norm,
            }
            if target_ar is not None:
                resp_fmt["aspect_ratio"] = target_ar
            if is_vertex:
                resp_fmt["delivery"] = "inline"

            candidates = VERTEX_NB3_CANDIDATES.get(model, [model]) if is_vertex else [model]
            last_exc: Exception | None = None
            interaction = None
            for cand_m in candidates:
                create_kw: dict[str, Any] = {
                    "model": cand_m,
                    "input": input_payload,
                    "response_modalities": ["text", "image"],
                    "generation_config": {
                        "image_config": {"task": "svg_layering"},
                        "thinking_level": thinking_norm,
                    },
                    "response_format": resp_fmt,
                }
                if sys_text:
                    create_kw["system_instruction"] = sys_text
                try:
                    interaction = core.with_transient_retry(
                        lambda kw=create_kw: client.interactions.create(**kw),
                        label=f"NB3 svg interactions {cand_m}",
                    )
                    break
                except Exception as exc:  # noqa: BLE001
                    last_exc = exc
                    if is_vertex and _is_endpoint_unavailable_err(exc):
                        continue
                    raise

            if interaction is None:
                raise last_exc or RuntimeError("Interactions API 未找到 Nano Banana 3 SVG 模型。")

            docs, cand_rasters, render_rasters = _extract_svg_from_interaction(interaction, client, is_vertex, cfg)
            if not docs:
                txt = core.extract_interaction_text(interaction)
                raise RuntimeError(f"模型未返回 SVG 矢量内容。{txt[:300]}".strip())
            return docs, cand_rasters, render_rasters

        def _call_gc_svg() -> tuple[list[str], list[bytes], list[bytes]]:
            parts: list[genai_types.Part] = [genai_types.Part.from_text(text=prompt_clean)]
            for b in ref_pngs:
                parts.append(genai_types.Part.from_bytes(data=b, mime_type="image/png"))

            img_cfg_kw: dict[str, Any] = {
                "task": "SVG_LAYERING",
                "image_size": res_norm,
            }
            if target_ar is not None:
                img_cfg_kw["aspect_ratio"] = target_ar

            cfg_kw: dict[str, Any] = {
                "response_modalities": ["TEXT", "IMAGE"],
                "image_config": genai_types.ImageConfig(**img_cfg_kw),
                "thinking_config": genai_types.ThinkingConfig(thinking_level=thinking_norm.upper()),
            }
            if sys_text:
                cfg_kw["system_instruction"] = sys_text
            gen_cfg = genai_types.GenerateContentConfig(**cfg_kw)

            candidates = VERTEX_NB3_CANDIDATES.get(model, [model]) if is_vertex else [model]
            last_exc: Exception | None = None
            resp = None
            for cand_m in candidates:
                try:
                    resp = core.with_transient_retry(
                        lambda cm=cand_m: client.models.generate_content(
                            model=cm,
                            contents=parts,
                            config=gen_cfg,
                        ),
                        label=f"NB3 svg generate_content {cand_m}",
                    )
                    break
                except Exception as exc:  # noqa: BLE001
                    last_exc = exc
                    if _is_endpoint_unavailable_err(exc):
                        continue
                    raise

            if resp is None:
                raise last_exc or RuntimeError("Vertex AI 未找到 Nano Banana 3 SVG 模型。")

            docs, cand_rasters, render_rasters, detail_txt = _extract_svg_from_generate_content(
                resp, client, is_vertex, cfg
            )
            if not docs:
                raise RuntimeError(f"模型未返回 SVG 矢量内容。{detail_txt[:300]}".strip())
            return docs, cand_rasters, render_rasters

        try:
            try_interactions = True if not is_vertex else _VERTEX_INTERACTIONS_OK.get(model, True)
            if try_interactions:
                t0 = time.monotonic()
                try:
                    docs, cand_rasters, render_rasters = _call_interactions_svg()
                    if is_vertex:
                        _VERTEX_INTERACTIONS_OK[model] = True
                except Exception as i_exc:  # noqa: BLE001
                    elapsed = time.monotonic() - t0
                    if is_vertex:
                        if _is_endpoint_unavailable_err(i_exc):
                            _VERTEX_INTERACTIONS_OK[model] = False
                            docs, cand_rasters, render_rasters = _call_gc_svg()
                        elif _is_bad_request_err(i_exc) or core.is_transient_err(i_exc, elapsed):
                            docs, cand_rasters, render_rasters = _call_gc_svg()
                        else:
                            raise
                    else:
                        raise
            else:
                docs, cand_rasters, render_rasters = _call_gc_svg()
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(
                _format_nb3_error(
                    exc,
                    is_vertex=is_vertex,
                    cfg=cfg,
                    action="分层矢量 SVG 生成",
                    resolution=res_norm,
                )
            ) from None

        svg_obj, preview_batches, svg_code = _finalize_svg_outputs(
            docs, cand_rasters, render_rasters, image_tensors
        )
        return IO.NodeOutput(svg_obj, preview_batches, svg_code)


NANO_BANANA_3_NODES: list[type[IO.ComfyNode]] = [
    GoogleEnterpriseNanoBanana3,
    GoogleEnterpriseNanoBanana3Upscale,
    GoogleEnterpriseNanoBanana3SVG,
]
