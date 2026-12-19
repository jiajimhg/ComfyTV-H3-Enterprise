"""
ComfyUI v0.47.0 V3 IO.ComfyNode for Google Gemini Omni 1.2 Flash (`gemini-omni-1.2-flash`).

Unlocks ALL Gemini Omni 1.2 Flash capabilities via dynamic V3 loading
(`IO.DynamicCombo.Input` + `IO.Autogrow.Input`) using direct Google Cloud / Gemini API
credentials managed by `core.py`:
  1. 全能自由模式 (Auto / T2V / R2V): 3-15s, up to 6 ref images + up to 3 ref videos (1 for 11-15s)
  2. 首尾帧生视频 (I2V / FL2V / 循环): first frame + optional last frame (or 1-click seamless loop) + up to 4 extra ref images
  3. 视频编辑 / 风格化 / 局部替换 (Video Edit): <=15s source video + up to 6 ref images + ffmpeg audio stripping
  4. 视频续写 (Video Extend 3-10s / 累计30s): <=25s source video + up to 6 ref images (auto-omits task="extend" when ref images attached)
  5. 多轮对话续改 / 续写 (Previous Interaction ID): stateful multi-turn editing/extension + up to 6 ref images
"""

from __future__ import annotations

import base64
import io
import logging
import os
import re
import subprocess
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any

import torch

import folder_paths
from comfy_api.latest import IO, Input, InputImpl, Types

from . import core

_log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants & DynamicCombo mode keys
# ---------------------------------------------------------------------------

OMNI_MODELS = ["gemini-omni-1.2-flash"]
OMNI_ASPECT_RATIOS = ["16:9", "9:16"]
OMNI_RESOLUTIONS = ["360p", "720p", "1080p", "4k"]
OMNI_AUDIO_MODES = ["default_with_audio", "silent_no_audio"]
OMNI_FREE_TASK_OPTIONS = ["auto", "text_to_video", "reference_to_video"]

MODE_AUTO_R2V = "全能自由模式 (Auto / T2V / R2V)"
MODE_FL2V = "首尾帧生视频 (I2V / FL2V / 循环)"
MODE_EDIT = "视频编辑 / 风格化 / 局部替换 (Video Edit)"
MODE_EXTEND = "视频续写 (Video Extend 3-10s / 累计30s)"
MODE_PREV_INTERACTION = "多轮对话续改 / 续写 (Previous Interaction ID)"

MIN_DURATION_SECONDS = 3
MAX_DURATION_SECONDS = 15
MAX_FL2V_OR_EXTEND_SECONDS = 10
MAX_REF_IMAGES = 6
MAX_REF_VIDEOS_SHORT = 3
MAX_REF_VIDEOS_LONG = 1
MAX_EDIT_SOURCE_SECONDS = 15.1
MAX_EXTEND_SOURCE_SECONDS = 25.1
INLINE_IMAGE_UPLOAD_THRESHOLD_BYTES = 4 * 1024 * 1024  # >4MB PNG spills over to Files API on Gemini Developer API

_START_FRAME_TOKENS = ("starting frame", "first frame", "start frame", "首帧", "第一帧", "起始帧")
_END_FRAME_TOKENS = ("final frame", "last frame", "ending frame", "end frame", "尾帧", "结束帧", "最后一帧")
_EXTEND_TOKENS = ("extend", "continue", "continuation", "keep going", "续写", "延续", "继续")
_SINGLE_SHOT_TOKENS = (
    "single unbroken",
    "single continuous",
    "continuous shot",
    "unbroken shot",
    "no scene cuts",
    "no cuts",
    "one continuous",
    "一镜到底",
    "单镜头",
    "不切镜",
)
_SILENT_TOKENS = (
    "no audio",
    "no sound",
    "silent",
    "mute",
    "without audio",
    "without sound",
    "静音",
    "无声",
    "无配乐",
)

_REGIONAL_RESTRICTION_HINT = (
    "【重要区域限制提醒】Google 目前在 EEA（欧洲经济区）、瑞士、英国及部分美国州暂未开放"
    "「上传视频用于编辑/续写/参考」功能；若接口极快完成且返回空输出（total_output_tokens=0），"
    "通常由代理出口地区受限引起，请切换至受支持地区节点后重试。"
)


# ---------------------------------------------------------------------------
# Media conversion, validation & prompt binding helpers
# ---------------------------------------------------------------------------


def _flatten_image_tensors(tensors: list[torch.Tensor]) -> list[torch.Tensor]:
    """Expand any 4D batched image tensors [B, H, W, C] into single-frame tensors, preserving order."""
    frames: list[torch.Tensor] = []
    for t in tensors:
        if t is None:
            continue
        if isinstance(t, torch.Tensor) and t.ndim == 4:
            for i in range(int(t.shape[0])):
                frames.append(t[i : i + 1])
        else:
            frames.append(t)
    return frames


def _single_frame_tensor(tensor: torch.Tensor) -> torch.Tensor:
    """Take frame 0 if a batched tensor is passed to a single-frame socket."""
    if isinstance(tensor, torch.Tensor) and tensor.ndim == 4 and tensor.shape[0] > 1:
        return tensor[0:1]
    return tensor


def _tensors_equal(a: torch.Tensor | None, b: torch.Tensor | None) -> bool:
    if a is None or b is None:
        return False
    if a is b:
        return True
    try:
        if isinstance(a, torch.Tensor) and isinstance(b, torch.Tensor):
            return a.shape == b.shape and bool(torch.equal(a.detach().cpu(), b.detach().cpu()))
    except Exception:
        return False
    return False


def _collect_autogrow_items(group: dict[str, Any] | None) -> list[Any]:
    """Collect non-None values from an IO.Autogrow dict preserving insertion/slot order."""
    if not group or not isinstance(group, dict):
        return []
    return [v for v in group.values() if v is not None]


def _get_video_duration_safe(video: Input.Video) -> float | None:
    """Best-effort query of ComfyUI Input.Video duration in seconds."""
    if video is None:
        return None
    getter = getattr(video, "get_duration", None)
    if callable(getter):
        try:
            dur = getter()
            if dur is not None:
                return float(dur)
        except Exception as exc:
            _log.debug("[GoogleEnterpriseOmniVideo] get_duration skipped: %s", core.sanitize_err(exc))
    return None


def _video_input_to_mp4_bytes(video: Input.Video) -> bytes:
    """Convert any ComfyUI Input.Video (VideoFromFile / VideoFromComponents) into clean H.264 MP4 bytes."""
    if video is None:
        raise ValueError("缺少有效的输入视频（VIDEO）。")

    if isinstance(video, (bytes, bytearray)):
        return bytes(video)

    save_to = getattr(video, "save_to", None)
    if callable(save_to):
        try:
            buf = io.BytesIO()
            save_to(
                buf,
                format=Types.VideoContainer.MP4,
                codec=Types.VideoCodec.H264,
            )
            data = buf.getvalue()
            if data:
                return data
        except Exception as exc:
            _log.warning(
                "[GoogleEnterpriseOmniVideo] video.save_to(MP4/H264) failed, trying stream source fallback: %s",
                core.sanitize_err(exc),
            )

    get_stream = getattr(video, "get_stream_source", None)
    if callable(get_stream):
        src = get_stream()
        if isinstance(src, io.BytesIO):
            src.seek(0)
            data = src.read()
            if data:
                return data
        elif isinstance(src, (str, os.PathLike)):
            p = Path(src)
            if p.is_file():
                data = p.read_bytes()
                if data:
                    return data

    raise RuntimeError("无法从 ComfyUI VIDEO 输入对象读取有效 MP4 字节流。")


def _strip_audio_from_mp4_bytes(mp4_bytes: bytes) -> bytes:
    """Strip audio stream losslessly (`-c:v copy -an`) via ffmpeg so Omni regenerates audio from scratch."""
    ffmpeg_exe = core.find_ffmpeg_exe()
    if not ffmpeg_exe:
        raise RuntimeError(
            "已开启 strip_audio（剥离原声以从零重生音频），但当前环境未检测到 ffmpeg"
            "（已检查系统 PATH 与 imageio_ffmpeg）。请安装 ffmpeg 或关闭 strip_audio。"
        )

    with tempfile.TemporaryDirectory(prefix="omni_strip_audio_") as tmpdir:
        in_path = os.path.join(tmpdir, "input.mp4")
        out_path = os.path.join(tmpdir, "no_audio.mp4")
        Path(in_path).write_bytes(mp4_bytes)

        cmd = [ffmpeg_exe, "-y", "-i", in_path, "-c:v", "copy", "-an", out_path]
        try:
            proc = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=180,
            )
        except Exception as exc:
            raise RuntimeError(f"执行 ffmpeg 剥离视频音轨异常：{core.sanitize_err(exc)}") from None

        if proc.returncode != 0 or not os.path.isfile(out_path):
            err_detail = core.sanitize_err((proc.stderr or "").strip()) or f"returncode={proc.returncode}"
            raise RuntimeError(f"ffmpeg 剥离视频音轨失败：{err_detail}")

        stripped = Path(out_path).read_bytes()
        if not stripped:
            raise RuntimeError("ffmpeg 剥离音轨后输出视频为空。")
        return stripped


def _build_image_part(client: Any, is_vertex: bool, img_tensor: torch.Tensor) -> dict[str, str]:
    """Encode an image tensor as an Interactions API image part (spills >4MB PNGs to Files API on Gemini API)."""
    png_bytes = core.tensor_to_png_bytes(img_tensor, keep_alpha=False)
    if not is_vertex and len(png_bytes) > INLINE_IMAGE_UPLOAD_THRESHOLD_BYTES:
        uploaded = core.upload_media_file(
            client,
            is_vertex=False,
            data_bytes=png_bytes,
            mime_type="image/png",
            suffix=".png",
        )
        part = {"type": "image", **uploaded}
        part.setdefault("mime_type", "image/png")
        return part
    return {
        "type": "image",
        "data": base64.b64encode(png_bytes).decode("ascii"),
        "mime_type": "image/png",
    }


def _build_video_part(
    client: Any,
    is_vertex: bool,
    video: Input.Video,
    *,
    strip_audio: bool = False,
) -> dict[str, str]:
    """Convert ComfyUI Input.Video to MP4, optionally strip audio, and upload via core.upload_media_file."""
    mp4_bytes = _video_input_to_mp4_bytes(video)
    if strip_audio:
        mp4_bytes = _strip_audio_from_mp4_bytes(mp4_bytes)

    uploaded = core.upload_media_file(
        client,
        is_vertex=is_vertex,
        data_bytes=mp4_bytes,
        mime_type="video/mp4",
        suffix=".mp4",
    )
    part = {"type": "video", **uploaded}
    part.setdefault("mime_type", "video/mp4")
    return part


def _append_hint(text: str, hint: str) -> str:
    text = (text or "").strip()
    if not text:
        return hint
    sep = "" if text[-1] in ".!?。！？" else "."
    return f"{text}{sep} {hint}"


def _contains_any(text: str, tokens: tuple[str, ...]) -> bool:
    low = text.lower()
    return any((tok in low) or (tok in text) for tok in tokens)


def _apply_fl2v_prompt_binding(
    prompt_text: str,
    *,
    has_last_frame: bool,
    is_loop: bool,
    has_extra_refs: bool,
) -> str:
    """
    Bind uploaded start/end frames with clean natural language (NEVER deprecated
    <FIRST_FRAME>, <LAST_FRAME>, <IMAGE_REF_N>, or [# Sources ...] tags).
    """
    mentions_start = _contains_any(prompt_text, _START_FRAME_TOKENS)
    mentions_end = _contains_any(prompt_text, _END_FRAME_TOKENS)

    if is_loop:
        if not (mentions_start and mentions_end):
            if has_extra_refs:
                hint = (
                    "Use the first image as both the starting frame and the final frame for a seamless loop, "
                    "and use the remaining images as visual references."
                )
            else:
                hint = "Use this image as both the starting frame and the final frame for a seamless loop."
            return _append_hint(prompt_text, hint)
        return prompt_text

    if has_last_frame:
        if not (mentions_start and mentions_end):
            if has_extra_refs:
                hint = (
                    "Use the first image as the starting frame and the second image as the final frame, "
                    "smoothly transitioning between them. Use the remaining images as character, prop, or style references."
                )
            else:
                hint = "Use the first image as the starting frame and the second image as the final frame."
            return _append_hint(prompt_text, hint)
        return prompt_text

    if not mentions_start:
        if has_extra_refs:
            hint = (
                "Use the first image as the starting frame, "
                "and use the remaining images as character, prop, or style references."
            )
        else:
            hint = "Use this image as the starting frame."
        return _append_hint(prompt_text, hint)
    return prompt_text


def _apply_extend_prompt_binding(prompt_text: str) -> str:
    if not _contains_any(prompt_text, _EXTEND_TOKENS):
        return f"Extend this video. {prompt_text}".strip()
    return prompt_text


def _apply_shared_prompt_hints(
    prompt_text: str,
    *,
    audio_mode: str,
    single_unbroken_shot: bool,
) -> str:
    result = prompt_text.strip()
    if single_unbroken_shot and not _contains_any(result, _SINGLE_SHOT_TOKENS):
        result = _append_hint(result, "In a single continuous, unbroken shot with no scene cuts.")
    if audio_mode == "silent_no_audio" and not _contains_any(result, _SILENT_TOKENS):
        result = _append_hint(
            result,
            "No dialogue, no background music, no sound effects, completely silent audio.",
        )
    return result


# ---------------------------------------------------------------------------
# Interaction response polling & video extraction
# ---------------------------------------------------------------------------


def _get_field(obj: Any, name: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _poll_interaction_if_needed(client: Any, interaction: Any, timeout_s: float) -> Any:
    """If an interaction returns in_progress/queued, poll until terminal status within timeout_s."""
    status = str(_get_field(interaction, "status", "") or "").strip().lower()
    if status not in ("in_progress", "queued"):
        return interaction

    interaction_id = _get_field(interaction, "id", None)
    if not interaction_id or not hasattr(getattr(client, "interactions", None), "get"):
        return interaction

    deadline = time.monotonic() + max(30.0, float(timeout_s))
    while status in ("in_progress", "queued") and time.monotonic() < deadline:
        time.sleep(5.0)
        interaction = client.interactions.get(id=interaction_id)
        status = str(_get_field(interaction, "status", "") or "").strip().lower()
    return interaction


def _wait_for_gemini_output_file_ready(client: Any, uri: str, max_wait_s: float = 120.0) -> None:
    """
    On Gemini Developer API, newly generated URI-delivered videos may briefly report PROCESSING.
    Poll only while PROCESSING; treat ACTIVE or FAILED as ready to attempt download (Google may
    mark a finished downloadable output FAILED on Files API metadata).
    """
    if not uri or "generativelanguage.googleapis.com" not in uri or "/files/" not in uri:
        return
    match = re.search(r"/files/([A-Za-z0-9_\-]+)", uri)
    if not match:
        return
    files_api = getattr(client, "files", None)
    if files_api is None or not hasattr(files_api, "get"):
        return

    file_name = f"files/{match.group(1)}"
    deadline = time.monotonic() + max_wait_s
    while time.monotonic() < deadline:
        try:
            f_obj = files_api.get(name=file_name)
        except Exception:
            return
        state = _get_field(f_obj, "state", None)
        state_name = (getattr(state, "name", None) or str(state or "")).upper()
        if "PROCESSING" not in state_name:
            return
        time.sleep(3.0)


def _decode_inline_bytes(raw: Any) -> bytes:
    if isinstance(raw, (bytes, bytearray)):
        return bytes(raw)
    if isinstance(raw, str):
        return base64.b64decode(raw)
    return bytes(raw)


def _extract_interaction_video(
    interaction: Any,
    client: Any,
    is_vertex: bool,
    cfg: dict[str, str],
    *,
    timeout_s: float,
    has_input_video: bool,
) -> tuple[bytes, str, str]:
    """
    Validate interaction status and extract `(video_bytes, output_text, interaction_id)`
    supporting both inline `data` and URI delivery (`output_video.uri` / step content `uri`).
    """
    out_text = (core.extract_interaction_text(interaction) or "").strip()
    interaction_id = str(_get_field(interaction, "id", "") or "").strip()

    status = str(_get_field(interaction, "status", "") or "").strip().lower()
    if status and status != "completed":
        msg = f"Gemini Omni 1.2 Flash 交互未完成（status={status}）。"
        if out_text:
            msg += f" 模型回复：{core.sanitize_err(out_text)}"
        raise RuntimeError(msg)

    video_bytes: bytes | None = None
    video_ref: Any = None
    video_uri_str: str = ""

    # 1. Preferred SDK helper: interaction.output_video
    out_vid = _get_field(interaction, "output_video", None)
    if out_vid is not None:
        if _get_field(out_vid, "data", None):
            video_bytes = _decode_inline_bytes(_get_field(out_vid, "data"))
        elif _get_field(out_vid, "uri", None) or _get_field(out_vid, "gcs_uri", None):
            video_ref = out_vid
            video_uri_str = str(_get_field(out_vid, "uri", None) or _get_field(out_vid, "gcs_uri", None) or "")

    # 2. Fallback: scan interaction.steps (skipping thought & user_input steps)
    if video_bytes is None and video_ref is None:
        for step in reversed(_get_field(interaction, "steps", None) or []):
            step_type = str(_get_field(step, "type", "") or "").lower()
            if step_type in ("thought", "user_input"):
                continue
            for part in reversed(_get_field(step, "content", None) or []):
                if str(_get_field(part, "type", "") or "").lower() != "video":
                    continue
                if _get_field(part, "data", None):
                    video_bytes = _decode_inline_bytes(_get_field(part, "data"))
                    break
                if _get_field(part, "uri", None) or _get_field(part, "gcs_uri", None):
                    video_ref = part
                    video_uri_str = str(_get_field(part, "uri", None) or _get_field(part, "gcs_uri", None) or "")
                    break
            if video_bytes is not None or video_ref is not None:
                break

    # 3. Download URI if returned by URI delivery (1080p / 4k / Gemini API default)
    if video_bytes is None and video_ref is not None:
        if not is_vertex and video_uri_str:
            _wait_for_gemini_output_file_ready(client, video_uri_str, max_wait_s=min(180.0, float(timeout_s)))
        video_bytes = core.with_transient_retry(
            lambda: core.download_uri_bytes(client, is_vertex, cfg, video_ref, timeout_s=float(timeout_s)),
            label="download omni video",
        )

    # 4. Empty output handling (including official regional restriction warning)
    if not video_bytes:
        usage = _get_field(interaction, "usage", None)
        out_tokens = _get_field(usage, "total_output_tokens", None) if usage is not None else None
        err_parts = ["Gemini Omni 1.2 Flash 未返回视频数据。"]
        if out_tokens is not None:
            err_parts.append(f"(total_output_tokens={out_tokens})")
        if out_text:
            err_parts.append(f"模型回复：{core.sanitize_err(out_text)}")
        if has_input_video or out_tokens == 0:
            err_parts.append(_REGIONAL_RESTRICTION_HINT)
        else:
            err_parts.append("请检查提示词合规性、缩短时长、减少参考媒体数量或检查配额。")
        raise RuntimeError(" ".join(err_parts))

    return video_bytes, out_text, interaction_id


# ---------------------------------------------------------------------------
# DynamicCombo option definitions for all 5 Omni 1.2 Flash workflow modes
# ---------------------------------------------------------------------------


def _mode_auto_r2v_inputs() -> list[IO.Input]:
    return [
        IO.String.Input(
            "prompt",
            multiline=True,
            default="电影感镜头推进，自然光影流转，环境立体声自然真实",
            tooltip="描述想生成的视频画面、镜头运动、时间节点（如 [0-5s]...[5-10s]...）及音效/音乐。"
            "支持文生视频(T2V)及多图/多视频参考生成(R2V)。",
        ),
        IO.Autogrow.Input(
            "images",
            template=IO.Autogrow.TemplateNames(
                IO.Image.Input("image"),
                names=[f"image_{i}" for i in range(1, 7)],
                min=0,
            ),
            tooltip="可选参考图（动态自增，最多 6 张，支持 3-15 秒）。连入一张自动长出下一槽位。",
        ),
        IO.Autogrow.Input(
            "videos",
            template=IO.Autogrow.TemplateNames(
                IO.Video.Input("video"),
                names=[f"video_{i}" for i in range(1, 4)],
                min=0,
            ),
            tooltip="可选参考视频（动态自增；3-10 秒最多 3 个，11-15 秒最多 1 个；建议每段约 3 秒，最长 15 秒）。",
        ),
        IO.Int.Input(
            "duration_seconds",
            default=10,
            min=MIN_DURATION_SECONDS,
            max=MAX_DURATION_SECONDS,
            step=1,
            tooltip="生成视频时长（3-15 秒，默认 10 秒）。注意：11-15 秒时最多只能接入 1 个参考视频。",
        ),
        IO.Combo.Input(
            "aspect_ratio",
            options=OMNI_ASPECT_RATIOS,
            default="16:9",
            tooltip="输出画幅：16:9（横屏）或 9:16（竖屏）。",
        ),
        IO.Combo.Input(
            "resolution",
            options=OMNI_RESOLUTIONS,
            default="720p",
            tooltip="输出分辨率：360p / 720p / 1080p / 4k（4K 耗时较长，建议调大 timeout_seconds）。",
        ),
        IO.Combo.Input(
            "task_override",
            options=OMNI_FREE_TASK_OPTIONS,
            default="auto",
            advanced=True,
            tooltip="高级回退项：默认 auto（省略 video_config.task，遵循官方自然语言绑定规范）；"
            "仅在自然语言意图识别偏差时手动指定 text_to_video 或 reference_to_video。",
        ),
    ]


def _mode_fl2v_inputs() -> list[IO.Input]:
    return [
        IO.String.Input(
            "prompt",
            multiline=True,
            default="镜头丝滑过渡，人物与场景细节自然连贯，真实光影与环境音效",
            tooltip="描述从首帧出发（或从首帧平滑过渡到尾帧）的运动、运镜与声景。"
            "节点会自动用自然语言绑定首尾帧，无需手动写任何旧标签。",
        ),
        IO.Image.Input(
            "first_frame",
            tooltip="必填起始首帧图片（单首帧支持 3-15 秒）。",
        ),
        IO.Image.Input(
            "last_frame",
            optional=True,
            tooltip="可选结束尾帧图片（接入尾帧或开启一键循环时，时长自动限制在 3-10 秒内）。",
        ),
        IO.Autogrow.Input(
            "extra_ref_images",
            template=IO.Autogrow.TemplateNames(
                IO.Image.Input("ref_image"),
                names=[f"ref_image_{i}" for i in range(1, 5)],
                min=0,
            ),
            tooltip="可选额外角色/道具/风格参考图（最多 4 张，与首尾帧合计不超过 6 张）。",
        ),
        IO.Int.Input(
            "duration_seconds",
            default=8,
            min=MIN_DURATION_SECONDS,
            max=MAX_DURATION_SECONDS,
            step=1,
            tooltip="单首帧支持 3-15 秒；接了尾帧或开启 loop_video 时自动限制为 ≤10 秒。",
        ),
        IO.Combo.Input(
            "aspect_ratio",
            options=OMNI_ASPECT_RATIOS,
            default="16:9",
            tooltip="输出画幅：16:9（横屏）或 9:16（竖屏）。",
        ),
        IO.Combo.Input(
            "resolution",
            options=OMNI_RESOLUTIONS,
            default="720p",
            tooltip="输出分辨率：360p / 720p / 1080p / 4k。",
        ),
        IO.Boolean.Input(
            "loop_video",
            default=False,
            tooltip="一键无缝循环：开启且未连入 last_frame 时，自动复用 first_frame 作为尾帧（时长限制 ≤10 秒）。",
        ),
    ]


def _mode_edit_inputs() -> list[IO.Input]:
    return [
        IO.String.Input(
            "prompt",
            multiline=True,
            default="Transform the style to Japanese anime. Keep everything else the same.",
            tooltip="简洁明确地描述编辑指令（如风格转换、局部增删/替换物品）；建议附带 'Keep everything else the same.' 锁定其余画面。",
        ),
        IO.Video.Input(
            "source_video",
            tooltip="待编辑的源视频（最长 15 秒，编辑输出默认继承源视频画幅与时长）。",
        ),
        IO.Autogrow.Input(
            "ref_images",
            template=IO.Autogrow.TemplateNames(
                IO.Image.Input("ref_image"),
                names=[f"ref_image_{i}" for i in range(1, 7)],
                min=0,
            ),
            tooltip="可选参考图（最多 6 张），用于服装/物体替换或指定视觉风格。",
        ),
        IO.Boolean.Input(
            "strip_audio",
            default=False,
            tooltip="开启后使用 ffmpeg 无损剥离源视频音轨（-c:v copy -an），强制 Omni 从零重新生成全新配乐/音效；"
            "关闭则尽量保留原始音频。",
        ),
        IO.Combo.Input(
            "resolution",
            options=OMNI_RESOLUTIONS,
            default="720p",
            tooltip="输出分辨率：360p / 720p / 1080p / 4k。",
        ),
        IO.Boolean.Input(
            "use_explicit_task",
            default=False,
            advanced=True,
            tooltip="高级回退项：默认关闭以避免参考图触发严格单视频网关限制；开启则显式传 task='edit'。",
        ),
    ]


def _mode_extend_inputs() -> list[IO.Input]:
    return [
        IO.String.Input(
            "prompt",
            multiline=True,
            default="Extend this video: the scene continues smoothly with coherent character motion and evolving soundscape.",
            tooltip="描述续写剧情、镜头衔接及音频演变（时间戳相对于续写起点 0s）。",
        ),
        IO.Video.Input(
            "source_video",
            tooltip="待续写的源视频（最长 25 秒；Omni 使用末尾 10 秒作为上下文，累计输出上限 30 秒）。",
        ),
        IO.Autogrow.Input(
            "ref_images",
            template=IO.Autogrow.TemplateNames(
                IO.Image.Input("ref_image"),
                names=[f"ref_image_{i}" for i in range(1, 7)],
                min=0,
            ),
            tooltip="可选参考图（最多 6 张），可在续写片段中引入新角色、道具或风格（接入参考图时会自动省略 task='extend'）。",
        ),
        IO.Int.Input(
            "extend_seconds",
            default=8,
            min=MIN_DURATION_SECONDS,
            max=MAX_FL2V_OR_EXTEND_SECONDS,
            step=1,
            tooltip="单次续写新增时长（3-10 秒；与源视频累计不超过 30 秒）。",
        ),
        IO.Combo.Input(
            "resolution",
            options=OMNI_RESOLUTIONS,
            default="720p",
            tooltip="输出分辨率：360p / 720p / 1080p / 4k。",
        ),
        IO.Boolean.Input(
            "use_explicit_task",
            default=False,
            advanced=True,
            tooltip="高级回退项：仅在未接入参考图时生效（官方限制 task='extend' 会拦截参考图，接图时节点将自动忽略该开关）。",
        ),
    ]


def _mode_prev_interaction_inputs() -> list[IO.Input]:
    return [
        IO.String.Input(
            "previous_interaction_id",
            default="",
            tooltip="上一轮 Gemini Omni 输出的 interaction_id（可直接连线上游节点输出或粘贴 ID），无需重新上传原视频。",
        ),
        IO.String.Input(
            "prompt",
            multiline=True,
            default="Change the lighting to golden sunset. Keep everything else the same.",
            tooltip="输入二轮修改或续写指令（如 'Extend this video...' 或 'Change the setting to snow. Keep everything else the same.'）。",
        ),
        IO.Autogrow.Input(
            "ref_images",
            template=IO.Autogrow.TemplateNames(
                IO.Image.Input("ref_image"),
                names=[f"ref_image_{i}" for i in range(1, 7)],
                min=0,
            ),
            tooltip="可选参考图（最多 6 张），在多轮编辑或续写中引入新角色/服装/道具/风格。",
        ),
        IO.Int.Input(
            "duration_seconds",
            default=8,
            min=MIN_DURATION_SECONDS,
            max=MAX_FL2V_OR_EXTEND_SECONDS,
            step=1,
            tooltip="多轮续写/续改输出时长（3-10 秒）。",
        ),
        IO.Combo.Input(
            "resolution",
            options=OMNI_RESOLUTIONS,
            default="720p",
            tooltip="输出分辨率：360p / 720p / 1080p / 4k。",
        ),
    ]


# ---------------------------------------------------------------------------
# ComfyUI V3 Node: GoogleEnterpriseOmniVideo
# ---------------------------------------------------------------------------


class GoogleEnterpriseOmniVideo(IO.ComfyNode):
    """Full-capability ComfyUI v0.47.0 V3 node for Google Gemini Omni 1.2 Flash."""

    @classmethod
    def define_schema(cls) -> IO.Schema:
        return IO.Schema(
            node_id="GoogleEnterpriseOmniVideo",
            display_name="🎬 Google 直连 Gemini Omni 1.2 视频 (全能力动态版)",
            category=core.CATEGORY_ROOT,
            description=(
                "直连 Google Gemini Omni 1.2 Flash（gemini-omni-1.2-flash）Interactions API，"
                "动态切换 5 大工作流：全能自由(T2V/R2V 3-15s)、首尾帧/一键无缝循环(I2V/FL2V)、"
                "视频编辑+音轨剥离重生、视频续写(3-10s 累计30s)及多轮对话连续导演续改(Previous Interaction ID)，"
                "原生支持 360p/720p/1080p/4K 与立体声同步生成。"
            ),
            inputs=[
                core.GOOGLE_ENT_CONFIG_TYPE.Input(
                    "config_override",
                    optional=True,
                    tooltip="可选：连接 GoogleEnterpriseConfig 覆盖默认凭证、代理或区域。",
                ),
                IO.Combo.Input(
                    "model",
                    options=OMNI_MODELS,
                    default="gemini-omni-1.2-flash",
                    tooltip="Gemini Omni 视频生成模型。",
                ),
                IO.DynamicCombo.Input(
                    "mode",
                    options=[
                        IO.DynamicCombo.Option(MODE_AUTO_R2V, _mode_auto_r2v_inputs()),
                        IO.DynamicCombo.Option(MODE_FL2V, _mode_fl2v_inputs()),
                        IO.DynamicCombo.Option(MODE_EDIT, _mode_edit_inputs()),
                        IO.DynamicCombo.Option(MODE_EXTEND, _mode_extend_inputs()),
                        IO.DynamicCombo.Option(MODE_PREV_INTERACTION, _mode_prev_interaction_inputs()),
                    ],
                    tooltip="按任务动态展开对应插槽与参数，零界面杂乱。",
                ),
                IO.Combo.Input(
                    "audio_mode",
                    options=OMNI_AUDIO_MODES,
                    default="default_with_audio",
                    tooltip="default_with_audio：原生同步生成音效/对白/配乐；silent_no_audio：自动追加静音提示词。",
                ),
                IO.Boolean.Input(
                    "single_unbroken_shot",
                    default=False,
                    tooltip="开启后自动追加一镜到底自然语言约束，防止 Omni 默认自动切镜。",
                ),
                IO.Int.Input(
                    "seed",
                    default=42,
                    min=0,
                    max=2147483647,
                    control_after_generate=True,
                    tooltip="用于触发 ComfyUI 重新执行与缓存控制（Omni 云端视频生成本身非确定性）。",
                ),
                IO.Int.Input(
                    "timeout_seconds",
                    default=900,
                    min=120,
                    max=1800,
                    step=30,
                    advanced=True,
                    tooltip="单次请求及下载超时（秒）。生成 15s 4K 或 30s 续写建议 900-1200 秒。",
                ),
            ],
            outputs=[
                IO.Video.Output(display_name="video", tooltip="生成的 MP4 视频（含同步音频），可直接连 SaveVideo。"),
                IO.String.Output(display_name="text", tooltip="模型伴随输出的文本说明（如有）。"),
                IO.String.Output(
                    display_name="interaction_id",
                    tooltip="本次交互 ID，可直接连入下一轮 Omni 节点的 previous_interaction_id 实现无重传连续修改/续写。",
                ),
            ],
        )

    @classmethod
    def execute(
        cls,
        model: str,
        mode: dict[str, Any],
        audio_mode: str,
        single_unbroken_shot: bool,
        seed: int,
        timeout_seconds: int = 900,
        config_override: dict[str, Any] | None = None,
    ) -> IO.NodeOutput:
        if not isinstance(mode, dict) or not mode.get("mode"):
            raise ValueError("缺少有效的 mode 配置，请检查工作流节点参数。")

        selected_mode = str(mode["mode"])
        prompt_raw = str(mode.get("prompt") or "").strip()
        if not prompt_raw:
            raise ValueError("提示词 (prompt) 不能为空，请输入画面或编辑指令。")

        timeout_s = float(max(120, min(1800, int(timeout_seconds or 900))))
        resolution = str(mode.get("resolution") or "720p").strip().lower()
        if resolution not in OMNI_RESOLUTIONS:
            raise ValueError(f"不支持的分辨率 '{resolution}'，仅支持：{', '.join(OMNI_RESOLUTIONS)}。")

        # ------------------------------------------------------------------
        # 1. Validate mode-specific constraints BEFORE creating client/uploading
        # ------------------------------------------------------------------
        ref_image_tensors: list[torch.Tensor] = []
        ref_videos: list[Input.Video] = []
        first_frame_tensor: torch.Tensor | None = None
        last_frame_tensor: torch.Tensor | None = None
        is_loop = False
        source_video: Input.Video | None = None
        strip_audio = False
        previous_interaction_id: str | None = None

        aspect_ratio: str | None = None
        duration_int: int | None = None
        explicit_task: str | None = None
        has_input_video = False

        if selected_mode == MODE_AUTO_R2V:
            ref_image_tensors = _flatten_image_tensors(_collect_autogrow_items(mode.get("images")))
            ref_videos = _collect_autogrow_items(mode.get("videos"))
            duration_int = max(MIN_DURATION_SECONDS, min(MAX_DURATION_SECONDS, int(mode.get("duration_seconds", 10))))
            aspect_ratio = str(mode.get("aspect_ratio") or "16:9")
            if aspect_ratio not in OMNI_ASPECT_RATIOS:
                raise ValueError(f"画幅仅支持 16:9 或 9:16（当前：{aspect_ratio}）。")

            if len(ref_image_tensors) > MAX_REF_IMAGES:
                raise ValueError(f"全能自由模式最多支持 {MAX_REF_IMAGES} 张参考图（当前传入 {len(ref_image_tensors)} 张）。")

            max_ref_vids = MAX_REF_VIDEOS_LONG if duration_int > MAX_FL2V_OR_EXTEND_SECONDS else MAX_REF_VIDEOS_SHORT
            if len(ref_videos) > max_ref_vids:
                if duration_int > MAX_FL2V_OR_EXTEND_SECONDS:
                    raise ValueError(
                        f"11-15 秒视频生成最多仅支持 {MAX_REF_VIDEOS_LONG} 个参考视频（当前传入 {len(ref_videos)} 个）；"
                        "如需使用 2-3 个参考视频，请将 duration_seconds 设为 3-10 秒。"
                    )
                raise ValueError(f"最多支持 {MAX_REF_VIDEOS_SHORT} 个参考视频（当前传入 {len(ref_videos)} 个）。")

            for idx, vid in enumerate(ref_videos, 1):
                vdur = _get_video_duration_safe(vid)
                if vdur is not None and vdur > MAX_EDIT_SOURCE_SECONDS:
                    raise ValueError(
                        f"参考视频 video_{idx} 时长 {vdur:.1f}s 超过上限 15s，请先裁剪（建议约 3s 参考片段）。"
                    )

            task_override = str(mode.get("task_override") or "auto").strip()
            if task_override == "text_to_video":
                if ref_image_tensors or ref_videos:
                    raise ValueError(
                        "task_override='text_to_video' 不接受参考图或参考视频，请断开参考媒体或将 task_override 设为 auto / reference_to_video。"
                    )
                explicit_task = "text_to_video"
            elif task_override == "reference_to_video":
                if not ref_image_tensors and not ref_videos:
                    raise ValueError("task_override='reference_to_video' 需要至少连入 1 张参考图或 1 个参考视频。")
                explicit_task = "reference_to_video"
            else:
                explicit_task = None

            has_input_video = bool(ref_videos)
            prompt_text = prompt_raw

        elif selected_mode == MODE_FL2V:
            raw_first = mode.get("first_frame")
            if raw_first is None:
                raise ValueError("首尾帧模式必须连入首帧图片 (first_frame)。")
            first_frame_tensor = _single_frame_tensor(raw_first)

            raw_last = mode.get("last_frame")
            loop_flag = bool(mode.get("loop_video", False))
            if raw_last is not None:
                last_frame_tensor = _single_frame_tensor(raw_last)
                is_loop = _tensors_equal(first_frame_tensor, last_frame_tensor)
            elif loop_flag:
                last_frame_tensor = None
                is_loop = True

            has_last_frame = (last_frame_tensor is not None) or is_loop
            ref_image_tensors = _flatten_image_tensors(_collect_autogrow_items(mode.get("extra_ref_images")))

            total_images = 1 + (1 if has_last_frame else 0) + len(ref_image_tensors)
            if total_images > MAX_REF_IMAGES:
                raise ValueError(
                    f"首尾帧与额外参考图合计最多支持 {MAX_REF_IMAGES} 张（当前合计 {total_images} 张）。"
                )

            req_dur = int(mode.get("duration_seconds", 8))
            max_dur = MAX_FL2V_OR_EXTEND_SECONDS if has_last_frame else MAX_DURATION_SECONDS
            duration_int = max(MIN_DURATION_SECONDS, min(max_dur, req_dur))
            if has_last_frame and req_dur > MAX_FL2V_OR_EXTEND_SECONDS:
                _log.info(
                    "[GoogleEnterpriseOmniVideo] 首尾帧/循环模式最长支持 10s，已自动将请求时长 %ds 钳制为 10s。",
                    req_dur,
                )

            aspect_ratio = str(mode.get("aspect_ratio") or "16:9")
            if aspect_ratio not in OMNI_ASPECT_RATIOS:
                raise ValueError(f"画幅仅支持 16:9 或 9:16（当前：{aspect_ratio}）。")

            explicit_task = None  # Natural-language binding supports I2V/FL2V + extra refs seamlessly
            prompt_text = _apply_fl2v_prompt_binding(
                prompt_raw,
                has_last_frame=has_last_frame,
                is_loop=is_loop,
                has_extra_refs=bool(ref_image_tensors),
            )

        elif selected_mode == MODE_EDIT:
            source_video = mode.get("source_video")
            if source_video is None:
                raise ValueError("视频编辑模式必须连入源视频 (source_video)。")
            src_dur = _get_video_duration_safe(source_video)
            if src_dur is not None and src_dur > MAX_EDIT_SOURCE_SECONDS:
                raise ValueError(
                    f"视频编辑模式源视频最长支持 15 秒（当前 {src_dur:.1f}s），请先裁剪至 15 秒以内。"
                )

            ref_image_tensors = _flatten_image_tensors(_collect_autogrow_items(mode.get("ref_images")))
            if len(ref_image_tensors) > MAX_REF_IMAGES:
                raise ValueError(f"视频编辑模式最多支持 {MAX_REF_IMAGES} 张参考图（当前传入 {len(ref_image_tensors)} 张）。")

            strip_audio = bool(mode.get("strip_audio", False))
            use_explicit_task = bool(mode.get("use_explicit_task", False))
            if use_explicit_task:
                if ref_image_tensors:
                    _log.warning(
                        "[GoogleEnterpriseOmniVideo] 视频编辑模式同时开启 use_explicit_task 与参考图，"
                        "若网关严格拦截请关闭 use_explicit_task 改用自然语言编辑。"
                    )
                explicit_task = "edit"
            else:
                explicit_task = None

            has_input_video = True
            aspect_ratio = None  # Preserve input video aspect ratio
            duration_int = None  # Preserve input video duration
            prompt_text = prompt_raw

        elif selected_mode == MODE_EXTEND:
            source_video = mode.get("source_video")
            if source_video is None:
                raise ValueError("视频续写模式必须连入源视频 (source_video)。")
            src_dur = _get_video_duration_safe(source_video)
            if src_dur is not None and src_dur > MAX_EXTEND_SOURCE_SECONDS:
                raise ValueError(
                    f"视频续写模式源视频最长支持 25 秒（单次续写 3-10s，累计上限 30s；当前 {src_dur:.1f}s）。"
                )

            ref_image_tensors = _flatten_image_tensors(_collect_autogrow_items(mode.get("ref_images")))
            if len(ref_image_tensors) > MAX_REF_IMAGES:
                raise ValueError(f"视频续写模式最多支持 {MAX_REF_IMAGES} 张参考图（当前传入 {len(ref_image_tensors)} 张）。")

            req_ext = int(mode.get("extend_seconds", 8))
            duration_int = max(MIN_DURATION_SECONDS, min(MAX_FL2V_OR_EXTEND_SECONDS, req_ext))
            if src_dur is not None and (src_dur + duration_int) > 30.5:
                _log.warning(
                    "[GoogleEnterpriseOmniVideo] 源视频 %.1fs + 续写 %ds 预计超过 30s 累计上限，服务端可能截断或报错。",
                    src_dur,
                    duration_int,
                )

            use_explicit_task = bool(mode.get("use_explicit_task", False))
            # CRITICAL Omni rule: NEVER set task="extend" when reference images are connected!
            if use_explicit_task and not ref_image_tensors:
                explicit_task = "extend"
            else:
                if use_explicit_task and ref_image_tensors:
                    _log.warning(
                        "[GoogleEnterpriseOmniVideo] 续写模式接入了 %d 张参考图，已自动省略 task='extend'"
                        "（官方限制 task='extend' 会拦截参考图，已自动切换为自然语言续写）。",
                        len(ref_image_tensors),
                    )
                explicit_task = None

            has_input_video = True
            aspect_ratio = None  # Preserve input video aspect ratio
            prompt_text = _apply_extend_prompt_binding(prompt_raw)

        elif selected_mode == MODE_PREV_INTERACTION:
            previous_interaction_id = str(mode.get("previous_interaction_id") or "").strip()
            if not previous_interaction_id:
                raise ValueError(
                    "多轮对话续改/续写模式必须填写或连入上一轮的 previous_interaction_id。"
                )

            ref_image_tensors = _flatten_image_tensors(_collect_autogrow_items(mode.get("ref_images")))
            if len(ref_image_tensors) > MAX_REF_IMAGES:
                raise ValueError(f"多轮对话模式最多支持 {MAX_REF_IMAGES} 张参考图（当前传入 {len(ref_image_tensors)} 张）。")

            req_dur = int(mode.get("duration_seconds", 8))
            duration_int = max(MIN_DURATION_SECONDS, min(MAX_FL2V_OR_EXTEND_SECONDS, req_dur))
            explicit_task = None  # Never send video_config.task alongside previous_interaction_id
            has_input_video = True
            aspect_ratio = None  # Inherit from previous interaction
            prompt_text = prompt_raw

        else:
            raise ValueError(f"不支持的工作模式：{selected_mode}")

        # Apply top-level shared natural-language hints (single shot + silent audio)
        prompt_text = _apply_shared_prompt_hints(
            prompt_text,
            audio_mode=audio_mode,
            single_unbroken_shot=bool(single_unbroken_shot),
        )

        # ------------------------------------------------------------------
        # 2. Build Google GenAI client & prepare multimodal input parts
        # ------------------------------------------------------------------
        cfg = core.load_merged_config(config_override)
        client, is_vertex = core.build_client(cfg, timeout_s=timeout_s)

        try:
            input_parts: list[dict[str, Any]] = []

            # Order follows official Omni SDK convention:
            # 1) first_frame -> 2) last_frame (or loop reuse) -> 3) ref_images -> 4) source_video / ref_videos -> 5) text
            if first_frame_tensor is not None:
                first_part = _build_image_part(client, is_vertex, first_frame_tensor)
                input_parts.append(first_part)
                if last_frame_tensor is not None:
                    if is_loop:
                        input_parts.append(dict(first_part))
                    else:
                        input_parts.append(_build_image_part(client, is_vertex, last_frame_tensor))
                elif is_loop:
                    # 1-click seamless loop: reuse uploaded/encoded first frame as final frame
                    input_parts.append(dict(first_part))

            for img_t in ref_image_tensors:
                input_parts.append(_build_image_part(client, is_vertex, img_t))

            if source_video is not None:
                input_parts.append(_build_video_part(client, is_vertex, source_video, strip_audio=strip_audio))

            for rv in ref_videos:
                input_parts.append(_build_video_part(client, is_vertex, rv, strip_audio=False))

            input_parts.append({"type": "text", "text": prompt_text})

            # ------------------------------------------------------------------
            # 3. Build response_format & generation_config
            # ------------------------------------------------------------------
            response_format: dict[str, Any] = {
                "type": "video",
                "resolution": resolution,
                # Gemini Developer API prefers URI delivery (required for large 1080p/4k videos);
                # Vertex AI requires gcs_uri when delivery="uri", so default to "inline" on Vertex.
                "delivery": "inline" if is_vertex else "uri",
            }
            if aspect_ratio:
                response_format["aspect_ratio"] = aspect_ratio
            if duration_int is not None:
                response_format["duration"] = f"{duration_int}s"

            create_kwargs: dict[str, Any] = {
                "model": model,
                "input": input_parts,
                "response_format": response_format,
            }
            if explicit_task and not previous_interaction_id:
                create_kwargs["generation_config"] = {
                    "video_config": {
                        "task": explicit_task,
                    }
                }
            if previous_interaction_id:
                create_kwargs["previous_interaction_id"] = previous_interaction_id

            _log.info(
                "[GoogleEnterpriseOmniVideo] model=%s mode=%s res=%s ar=%s dur=%s task=%s prev_id=%s imgs=%d vids=%d strip_audio=%s seed=%d",
                model,
                selected_mode,
                resolution,
                aspect_ratio or "inherited",
                f"{duration_int}s" if duration_int is not None else "inherited",
                explicit_task or "auto",
                "yes" if previous_interaction_id else "no",
                len(ref_image_tensors) + (1 if first_frame_tensor is not None else 0) + (1 if (last_frame_tensor is not None or is_loop) else 0),
                len(ref_videos) + (1 if source_video is not None else 0),
                strip_audio,
                int(seed),
            )

            # ------------------------------------------------------------------
            # 4. Call Interactions API & extract/download resulting MP4
            # ------------------------------------------------------------------
            interaction = core.with_transient_retry(
                lambda: client.interactions.create(**create_kwargs),
                label=f"omni interactions.create ({model})",
            )
            interaction = _poll_interaction_if_needed(client, interaction, timeout_s=timeout_s)

            video_bytes, out_text, out_interaction_id = _extract_interaction_video(
                interaction,
                client,
                is_vertex,
                cfg,
                timeout_s=timeout_s,
                has_input_video=has_input_video,
            )

            out_dir = Path(folder_paths.get_temp_directory())
            out_dir.mkdir(parents=True, exist_ok=True)
            mp4_path = out_dir / f"google_ent_omni_{uuid.uuid4().hex[:12]}.mp4"
            mp4_path.write_bytes(video_bytes)

            return IO.NodeOutput(
                InputImpl.VideoFromFile(str(mp4_path)),
                out_text,
                out_interaction_id,
            )
        except ValueError:
            raise
        except RuntimeError:
            raise
        except Exception as exc:
            err_msg = core.sanitize_err(exc)
            if is_vertex and resolution in ("1080p", "4k") and ("delivery" in err_msg.lower() or "gcs" in err_msg.lower() or "size" in err_msg.lower()):
                err_msg += "（提示：Vertex AI 模式下 1080p/4K 内联返回可能受响应体积限制，建议切换为 720p 或使用 Gemini Developer API Key 走 URI 下载。）"
            raise RuntimeError(f"Gemini Omni 1.2 Flash 视频生成失败：{err_msg}") from None


OMNI_VIDEO_NODES = [GoogleEnterpriseOmniVideo]
