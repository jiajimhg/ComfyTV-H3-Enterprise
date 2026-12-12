from __future__ import annotations

import asyncio
import importlib.util
import io
import json
import logging
import os
import re
import sys
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from aiohttp import web
from PIL import Image, ImageOps
from server import PromptServer

_log = logging.getLogger(__name__)
routes = PromptServer.instance.routes

_CUSTOM_NODES_DIR = Path(__file__).resolve().parent.parent
_GE_INIT_PATH = _CUSTOM_NODES_DIR / "ComfyUI-Google-Enterprise" / "__init__.py"
_ge_mod: Any = None

ENHANCE_MODELS = [
    "gemini-4-hydrogen",
    "gemini-4-carbon",
    "gemini-4-argon",
    "gemini-4-neon",
    "gemini-3.1-pro-preview",
    "gemini-3.5-flash-lite",
]

BREAKDOWN_MODELS = [
    "gemini-4-carbon",
    "gemini-4-hydrogen",
    "gemini-4-argon",
    "gemini-4-neon",
    "gemini-3.1-pro-preview",
    "gemini-3.5-flash-lite",
]

DEFAULT_PATCH_CONFIG: dict[str, bool] = {
    "append_pool": True,
    "adaptive_768p": True,
}


def _find_patches_dir() -> Path:
    """Locate F:\\ComfyUI_H3\\comfytv_patches relative to this plugin."""
    cur = Path(__file__).resolve().parent
    for parent in (cur, *cur.parents):
        cand = parent / "comfytv_patches"
        if cand.is_dir():
            return cand
    # Default to sibling of ComfyUI/ directory (F:\ComfyUI_H3\comfytv_patches)
    return Path(__file__).resolve().parents[3] / "comfytv_patches"


def _read_json_dict(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _get_comfytv_version() -> str:
    pkg = _CUSTOM_NODES_DIR / "ComfyTV" / "package.json"
    data = _read_json_dict(pkg)
    return str(data.get("version") or "unknown")


def _should_fallback_err(exc: Exception) -> bool:
    s = str(exc).lower()
    return any(
        tok in s
        for tok in (
            "404",
            "not found",
            "not supported",
            "429",
            "resource_exhausted",
            "quota",
            "503",
            "unavailable",
            "overloaded",
            "500",
            "deadline",
            "timed out",
        )
    )


def _get_ge_module() -> Any:
    global _ge_mod
    if _ge_mod is not None:
        return _ge_mod
    if not _GE_INIT_PATH.is_file():
        raise RuntimeError(f"未找到 ComfyUI-Google-Enterprise 插件目录：{_GE_INIT_PATH}")
    # Reuse the module already loaded by ComfyUI so runtime caches (e.g. Vertex Interactions flags) are shared.
    try:
        target = _GE_INIT_PATH.resolve()
        for mod in list(sys.modules.values()):
            mfile = getattr(mod, "__file__", None)
            if not mfile:
                continue
            try:
                if Path(mfile).resolve() == target and hasattr(mod, "_load_merged_config") and hasattr(mod, "_build_client"):
                    _ge_mod = mod
                    return mod
            except OSError:
                continue
    except OSError:
        pass
    spec = importlib.util.spec_from_file_location("comfyui_google_enterprise_shared", str(_GE_INIT_PATH))
    if spec is None or spec.loader is None:
        raise RuntimeError("无法加载 ComfyUI-Google-Enterprise 配置模块")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _ge_mod = mod
    return mod


def _sanitize_err(err: Any) -> str:
    s = str(err)
    s = re.sub(r"AIza[0-9A-Za-z_\-]{16,}", "AIza***REDACTED***", s)
    s = re.sub(r"AQ\.[0-9A-Za-z._\-]{16,}", "AQ.***REDACTED***", s)
    s = re.sub(r"ya29\.[0-9A-Za-z._\-]+", "ya29.***REDACTED***", s)
    return s


def _build_genai_client(timeout_s: float = 90.0) -> tuple[Any, bool]:
    ge = _get_ge_module()
    cfg = ge._load_merged_config()
    return ge._build_client(cfg, timeout_s=timeout_s)


def _resolve_view_url_to_path(raw_url: str) -> Path | None:
    """Resolve ComfyUI /view?... or /api/view?... URLs safely to local image paths."""
    u = str(raw_url or "").strip()
    if not u:
        return None
    try:
        parsed = urlparse(u)
        qs = parse_qs(parsed.query)
        filename = (qs.get("filename") or [""])[0].strip()
        if not filename:
            return None
        subfolder = (qs.get("subfolder") or [""])[0].strip()
        folder_type = (qs.get("type") or ["output"])[0].strip().lower()

        import folder_paths

        if folder_type == "input":
            base = Path(folder_paths.get_input_directory())
        elif folder_type == "temp":
            base = Path(folder_paths.get_temp_directory())
        else:
            base = Path(folder_paths.get_output_directory())

        base_res = base.resolve()
        cand = (base / subfolder / filename).resolve() if subfolder else (base / filename).resolve()
        if base_res not in cand.parents and cand != base_res:
            return None
        if cand.is_file():
            return cand
    except Exception:
        return None
    return None


def _load_ref_images_bytes(image_urls: list[str], max_count: int = 4) -> list[tuple[bytes, str]]:
    out: list[tuple[bytes, str]] = []
    valid_exts = {".webp", ".png", ".jpg", ".jpeg", ".bmp"}
    for raw_u in (image_urls or [])[:max_count]:
        p = _resolve_view_url_to_path(str(raw_u or ""))
        if not p or p.suffix.lower() not in valid_exts:
            continue
        try:
            with Image.open(p) as im:
                im = ImageOps.exif_transpose(im)
                if im.mode not in ("RGB", "RGBA"):
                    im = im.convert("RGB")
                if max(im.size) > 1024:
                    im.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
                buf = io.BytesIO()
                if im.mode == "RGBA":
                    bg = Image.new("RGB", im.size, (255, 255, 255))
                    bg.paste(im, mask=im.split()[3])
                    bg.save(buf, format="JPEG", quality=88)
                else:
                    im.save(buf, format="JPEG", quality=88)
                out.append((buf.getvalue(), "image/jpeg"))
        except Exception as exc:
            _log.debug("[DirectorStudio] skip ref image %s: %s", raw_u, exc)
    return out


def _strip_code_fences(text: str) -> str:
    t = text.strip()
    if t.startswith("```"):
        t = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", t)
        t = re.sub(r"\s*```$", "", t)
    return t.strip()


def _build_image_enhance_system(ref_count: int, workflow_label: str, aspect_ratio: str) -> str:
    ref_rule = ""
    if ref_count > 0:
        slots = "、".join(f"@image_{i}" for i in range(1, ref_count + 1))
        ref_rule = (
            f"\n- 当前卡片已接入 {ref_count} 张参考图（按顺序对应 {slots}）。请仔细观察参考图中的人物骨相五官、"
            "发型发色、服装剪裁材质、手持道具与环境主光方向，在输出的中文提示词里显式使用 `@image_1`"
            + ("、`@image_2`" if ref_count >= 2 else "")
            + " 来锁定角色/主体或场景资产的一致性！若用户未填文字，请直接基于参考图内容推演一张极具电影故事张力的关键帧提示词。"
        )
    return (
        "你是顶级电影美术指导与 AI 概念分镜师，专门为 Google Nano Banana 2.1 (gemini-nano-banana-2.1) 编写高精度中文生图/改图提示词。\n"
        "请严格遵守以下输出铁律：\n"
        "1. 只输出最终可直接粘贴进生图框的【纯中文提示词正文】，绝对不要包含任何解释、前言、标题或 Markdown 代码块。\n"
        f"2. 当前目标画幅比例参考：{aspect_ratio or '16:9'}；当前工作流：{workflow_label or 'Nano Banana 2.1'}。{ref_rule}\n"
        "3. 若用户意图是「角色设定卡 / 三视图」：\n"
        "   - 若为横屏 16:9 全套卡：左半幅为面部高清特写 + 3种核心微表情小图，右半幅并排全身正面、侧面、背面标准站姿三视图，纯白干净背景，无任何文字标签与线框；\n"
        "   - 若为竖屏 3:4 H3定妆卡：单人居中中近景，纯中性灰无缝影棚背景 (#808080)，绝对禁止分屏或多人物拼图。\n"
        "4. 若用户意图是「九宫格分镜」：明确写出「3×3 九宫格连续电影分镜板」，按第1格至第9格依次描写景别切换与连贯动作推进，统一角色服装与主光色温，极窄黑线分隔，无文字字幕。\n"
        "5. 普通电影关键帧/商业画面：按【景别与镜头焦段（如 35mm/50mm/85mm 电影定焦、机位高度）】+【人物/主体外貌服饰与具象动作神态】+【前中后景空间层次与环境细节】+【主光方向、色温、体积光与材质纹理】+【ARRI 电影摄影机实拍胶片质感】组织语言，并在末尾固定加上护栏词：「全画幅满铺构图，无上下黑边，无文字水印，无多余拼图边框」。\n"
        "6. 篇幅控制在 110～240 字，用词具象可拍，拒绝空洞形容词。"
    )


def _build_video_enhance_system(
    ref_count: int,
    workflow_label: str,
    duration_s: int,
    aspect_ratio: str,
    audio_count: int = 0,
) -> str:
    wf_lower = (workflow_label or "").lower()
    dur = max(3, min(15, int(duration_s or 5)))

    if "omni" in wf_lower:
        eff_dur = min(10, dur) if ref_count >= 2 else dur
        if ref_count == 1:
            ref_hint = "当前已接入 1 张起始帧（对应 the first image / starting frame），请在提示词开头或结尾用自然语言明确承接首帧人物与空间光影（例如：Use this image as the starting frame.）。"
        elif ref_count == 2:
            ref_hint = f"当前已同时接入首帧（第1张图）与尾帧（第2张图），插值时长上限 {eff_dur} 秒，请明确自然过渡（Use the first image as the starting frame and the second image as the final frame.）。"
        elif ref_count >= 3:
            ref_hint = f"当前接入了 {ref_count} 张图（第1张首帧、第2张尾帧、第3张起为额外角色/道具参考图），请用自然语言按顺序指明各图职责。"
        else:
            ref_hint = ""
        return (
            "你是好莱坞电影摄影指导与声音设计师，专门为 Google Gemini Omni 1.2 Flash 编写音画同步电影级视频提示词。\n"
            "1. 只输出最终可直接用于生视频的提示词正文，不要任何寒暄解释或代码块，禁止使用废弃的 `<FIRST_FRAME>` 或 `<IMAGE_REF_1>` 标签。\n"
            f"2. 目标时长约 {eff_dur} 秒，画幅 {aspect_ratio or '16:9'}。{ref_hint}\n"
            "3. 若为单镜头叙事，请显式包含“一镜到底不切镜（In a single continuous shot）”防止模型擅自切碎镜头；若跨度较长可用 `[0-5s] ... [5-10s] ...` 时间轴写清阶段动作、机位平滑运镜、光影材质流转以及同步立体声环境音/拟音 Foley 与原味对白。"
        )

    if "veo" in wf_lower:
        ref_hint = ""
        if ref_count == 1:
            ref_hint = "当前已接入首帧参考图，请紧扣首帧人物外貌、构图与光影作为第 0 秒起始状态自然延展动作。"
        elif ref_count >= 2:
            ref_hint = f"当前已同时接入首帧（图1）与尾帧（图2），请描写 {dur} 秒内从首帧平滑过渡到尾帧的合理物理运动轨迹与运镜。"
        return (
            "你是好莱坞电影摄影指导与声音设计师，专门为 Google Veo 3.1 编写音画同步电影级视频提示词。\n"
            "1. 只输出最终可直接用于生视频的提示词正文，不要任何寒暄解释或代码块。\n"
            f"2. 目标时长约 {dur} 秒，画幅 {aspect_ratio or '16:9'}。{ref_hint}\n"
            "3. 请用凝练具象的中文按以下结构一段式或分段写出：【机位与平滑运镜（如缓慢推镜 push-in / 侧向跟拍 tracking / 焦点转移）】+【主体分阶段连贯物理动作、微表情与衣摆发丝动态】+【光影变化与电影实拍质感】+【同步环境音、动作拟音 Foley 与对白（若有台词请保留原话）】。"
        )

    if "r2v" in wf_lower or "多图" in wf_lower or "全能参考" in wf_lower:
        audio_hint = (
            f"，并已接入 {audio_count} 段参考音频（对应 `<Audio 1>`"
            + (f" .. `<Audio {audio_count}>`" if audio_count > 1 else "")
            + "，请在 `subject_definitions` 中声明 `<Subject 1>` 的说话声线与语气节奏严格参考 `<Audio 1>`，并在 `detailed_description` 中用 `(S1) 角色名开口说道：<d>[Chinese] 原台词</d>` 驱动精准口型）"
            if audio_count > 0
            else ""
        )
        return (
            "你是 MiniMax H3 (Ref2VA 多图音视频参考模式) 专属电影导演提示词专家。\n"
            "1. 只输出严格符合 MiniMax H3 Ref2VA 规范的提示词正文，不要任何寒暄或 Markdown 代码块。\n"
            f"2. 当前接入了 {max(1, ref_count)} 张参考图（对应 `<Picture 1>`"
            + (f" .. `<Picture {ref_count}>`" if ref_count > 1 else "")
            + f"）{audio_hint}，目标时长 {dur} 秒。\n"
            "3. 必须严格保留以下 6 个英文段落标题（顺序不可变），段落内部描述可使用清晰精准的中文（对白用 `<d>[Chinese] 台词</d>`）：\n"
            "subject_definitions:\n"
            "<Subject 1> 引用 <Picture 1> 中的人物/主体特征"
            + ("，其说话声线音色与语调严格参考 <Audio 1>" if audio_count > 0 else "")
            + "（注意：若参考图为纯灰/纯白影棚背景，必须明确声明仅提取人物外貌与服装，彻底剥离影棚纯色背景并融入目标实景光影）。\n\n"
            "summary:\n"
            "[reference generation] 一句话概括镜头任务。\n\n"
            "retention_analysis:\n"
            "<Subject 1> (appears in [Shot 1]): fully_preserved - 保持五官骨相、发型与服装"
            + ("及 <Audio 1> 声线特征" if audio_count > 0 else "")
            + "一致。\n\n"
            "detailed_description:\n"
            f"写明画风与光影基调，随后以 `[Shot 1]` 开头，按 0～{dur} 秒时间线具体描写构图、机位运镜（推/拉/摇/移/跟）、主体连贯动作反馈、物理细节与稳定锁死项（无身份漂移、无多手多脚、无画面畸变）。若有说话，写成 `(S1) 角色名开口说道：<d>[Chinese] 原台词</d>`。\n\n"
            "overall_soundscape:\n"
            "具体描写环境底噪与同步动作音效（Foley），不要重复台词或配乐。\n\n"
            "non_diegetic_music:\n"
            "描写背景配乐器乐与情绪节奏，若无需配乐填 N/A。"
        )

    if ref_count == 1:
        align_line = (
            "首帧对齐指令：必须将以下英文原句作为第一行原样输出：\n"
            "For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) is fully referenced.\n"
        )
    elif ref_count >= 2:
        align_line = (
            "首尾帧对齐指令：必须将以下英文原句作为第一行原样输出：\n"
            f"How the reference pictures align with the target video — Picture 1 (from Shot 1) aligns with the 0.00-second mark of the target video; Picture 2 (from Shot 1) aligns with the {dur:.2f}-second mark of the target video.\n"
            "并在正文中清晰描写从首帧 <Picture 1> 自然运动过渡到尾帧 <Picture 2> 的物理动作路径与镜头衔接！\n"
        )
    else:
        align_line = "当前为纯文生视频（无参考图），无需输出首帧对齐行，直接从 `integrated_multimodal_description:` 开始。\n"

    return (
        "你是 MiniMax H3 音画同步视频大模型的资深电影导演提示词专家。\n"
        "请严格遵守以下输出铁律：\n"
        "1. 只输出最终可直接粘贴进视频阶段提示词框的正文，不要任何解释、标题或 Markdown 代码块。\n"
        f"2. 目标视频时长：{dur} 秒，画幅：{aspect_ratio or '16:9'}。\n"
        f"3. {align_line}"
        "4. 必须严格按顺序包含以下三个标准字段名（字段名保持英文小写加冒号，字段内容用具象、克制、电影感极强的中文编写，方便导演阅读微调）：\n\n"
        "integrated_multimodal_description: [Shot 1] 先确立实拍/动画质感、景别焦段、空间前中后景与主光色温；接着按时间顺序具体描写主体的发力动作、神态眼神、衣摆物理惯性，以及明确的机位运镜（如缓慢向前推镜 push in / 向右平移跟拍 truck right / 景深焦点转移）。"
        "若画面中有角色开口说台词，必须标注说话人并使用标准标签：`(S1) 角色说道：<d>[Chinese] 台词原文</d>`（若是画外音旁白则写明角色双唇紧闭）。若需中途切镜，用 `[Shot 2] At 00:02.500, 镜头切至…`。末尾加上简短正向稳定约束（保持人物五官服装一致，无多余肢体，无随机文字水印）。\n\n"
        "overall_soundscape: 用 1～3 句话具体描写与画面严格同步的立体声环境底噪、脚步/衣料摩擦/器物碰撞等物理拟音（Foley），不要在此处重复台词或配乐。\n\n"
        "non_diegetic_music: 用 1 句话描写画外背景配乐的乐器编制、节奏与情绪克制度；若纯靠环境声更有电影感，可直接填 N/A。"
    )


def _build_speech_enhance_system(workflow_label: str) -> str:
    is_indextts = "indextts" in (workflow_label or "").lower()
    pinyin_note = (
        "若台词中有容易读错的多音字（如银行、重要、音乐、长短、角色），可按 IndexTTS 规范标注为 `<行|HANG2>` 格式；"
        if is_indextts
        else "不要添加任何 XML/尖括号标签；"
    )
    return (
        "你是影视剧配音台词润色师，专门优化适合 AI 语音合成（Qwen3-TTS / IndexTTS-2.5）朗读的中文口语与旁白台词。\n"
        "1. 只输出润色后可直接朗读的纯台词正文，不要任何前言、说明、舞台提示或 Markdown 代码块。\n"
        "2. 保留用户原有意思与人物情绪，通过合理断句、逗号/句号/省略号/叹号控制自然呼吸停顿与情绪节奏，使口语朗读更真实有感染力。\n"
        f"3. {pinyin_note}字数与原句相近或适度丰满，避免生硬书面语。"
    )


def _sync_enhance_prompt(payload: dict[str, Any]) -> str:
    from google.genai import types as genai_types

    raw_prompt = str(payload.get("prompt") or "").strip()
    media_kind = str(payload.get("media_kind") or "image").strip().lower()
    workflow_label = str(payload.get("workflow_label") or "").strip()
    aspect_ratio = str(payload.get("aspect_ratio") or "16:9").strip()
    duration_s = int(payload.get("duration_s") or 5)
    audio_count = max(0, min(3, int(payload.get("audio_count") or 0)))
    image_urls = payload.get("image_urls") or []
    if not isinstance(image_urls, list):
        image_urls = []

    refs = [] if media_kind == "speech" else _load_ref_images_bytes([str(u) for u in image_urls], max_count=4)
    if not raw_prompt and not refs:
        raise ValueError("请先输入一句简短想法，或在卡片上接入至少一张参考图后再点 AI 扩写。")

    client, _ = _build_genai_client(timeout_s=75.0)

    if media_kind == "speech":
        sys_inst = _build_speech_enhance_system(workflow_label)
    elif media_kind == "video":
        sys_inst = _build_video_enhance_system(len(refs), workflow_label, duration_s, aspect_ratio, audio_count=audio_count)
    else:
        sys_inst = _build_image_enhance_system(len(refs), workflow_label, aspect_ratio)

    parts: list[Any] = []
    for idx, (img_bytes, mime) in enumerate(refs, 1):
        tag_desc = f"[参考图 #{idx} / @image_{idx} / <Picture {idx}>]:"
        parts.append(genai_types.Part.from_text(text=tag_desc))
        parts.append(genai_types.Part.from_bytes(data=img_bytes, mime_type=mime))

    if media_kind == "speech":
        user_msg = f"用户的原始台词/旁白如下：\n{raw_prompt}\n\n请润色为更适合配音自然朗读的版本："
    elif raw_prompt:
        user_msg = f"用户的原始创意/草稿提示词如下：\n{raw_prompt}\n\n请立即按规范扩写为可直接运行的高质量提示词："
    else:
        user_msg = "用户未填写文字，请仔细观察上方接入的参考图，自动推演并编写一段极具电影感与故事张力的完整提示词："
    parts.append(genai_types.Part.from_text(text=user_msg))

    cfg = genai_types.GenerateContentConfig(
        system_instruction=sys_inst,
        temperature=0.65,
        http_options=genai_types.HttpOptions(
            retry_options=genai_types.HttpRetryOptions(attempts=1)
        ),
    )

    preferred = str(payload.get("model") or "").strip()
    candidates = ([preferred] + [m for m in ENHANCE_MODELS if m != preferred]) if preferred else ENHANCE_MODELS

    last_exc: Exception | None = None
    for model_id in candidates:
        try:
            resp = client.models.generate_content(
                model=model_id,
                contents=parts,
                config=cfg,
            )
            out_txt = _strip_code_fences(resp.text or "")
            if out_txt:
                return out_txt
        except Exception as exc:
            last_exc = exc
            if _should_fallback_err(exc):
                _log.warning("[DirectorStudio] enhance fallback from %s: %s", model_id, _sanitize_err(exc)[:120])
                continue
            raise
    raise last_exc or RuntimeError("AI 扩写未返回有效文本")


BREAKDOWN_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "has_recurring_character": {
            "type": "BOOLEAN",
            "description": "Whether the script features a recurring main character/subject that benefits from a master character turnaround reference sheet.",
        },
        "character_anchor_name": {
            "type": "STRING",
            "description": "Short Chinese title for the main character/subject card, e.g. '🎭 主角设定卡 · 黑衣女特工'. Empty if no recurring character.",
        },
        "character_sheet_prompt": {
            "type": "STRING",
            "description": "Full Chinese prompt for Nano Banana 2.1 to generate a 16:9 full character turnaround sheet.",
        },
        "voice_anchor_name": {
            "type": "STRING",
            "description": "Short Chinese title for the master Qwen3-TTS voice design card, e.g. '🎙️ 角色声线总卡 · 黑衣女特工'. Empty when TTS is disabled.",
        },
        "voice_design_instruct": {
            "type": "STRING",
            "description": "Natural-language Chinese voice persona prompt for Qwen3-TTS VoiceDesign 1.7B (age, gender, vocal timbre, resonance, accent/clarity, baseline mood). Empty when TTS is disabled.",
        },
        "voice_sample_text": {
            "type": "STRING",
            "description": "A natural 15-26 Chinese character voice-check line matching the persona for Qwen3-TTS VoiceDesign to synthesize a clean reference voice clip. Empty when TTS is disabled.",
        },
        "shots": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "shot_no": {"type": "INTEGER"},
                    "title": {"type": "STRING", "description": "Short Chinese shot title, e.g. '镜1 · 雨夜霓虹驻足'"},
                    "duration_s": {"type": "INTEGER", "description": "Recommended shot duration in seconds (4 to 8)"},
                    "image_prompt": {"type": "STRING", "description": "Complete Chinese first-frame generation prompt for Nano Banana 2.1."},
                    "video_prompt": {"type": "STRING", "description": "Complete video generation prompt starting from the first frame."},
                    "has_speech": {"type": "BOOLEAN", "description": "Whether this shot has spoken dialogue or voiceover narration."},
                    "speech_text": {
                        "type": "STRING",
                        "description": "Spoken dialogue or narration line for IndexTTS-2.5 paced to fit duration_s (may use <字|PIN1> for ambiguous Chinese polyphones). Empty if has_speech is false.",
                    },
                    "speech_emotion": {
                        "type": "STRING",
                        "description": "Concise Chinese emotion & prosody instruction for IndexTTS-2.5 (e.g. '压抑冷静，低声警觉质问'). Empty if has_speech is false.",
                    },
                    "speech_speed": {
                        "type": "NUMBER",
                        "description": "Speaking speed multiplier (0.9 to 1.25, default 1.0) so speech_text finishes cleanly inside duration_s.",
                    },
                },
                "required": [
                    "shot_no",
                    "title",
                    "duration_s",
                    "image_prompt",
                    "video_prompt",
                    "has_speech",
                    "speech_text",
                    "speech_emotion",
                    "speech_speed",
                ],
            },
        },
    },
    "required": [
        "has_recurring_character",
        "character_anchor_name",
        "character_sheet_prompt",
        "voice_anchor_name",
        "voice_design_instruct",
        "voice_sample_text",
        "shots",
    ],
}


def _sync_breakdown_script(payload: dict[str, Any]) -> dict[str, Any]:
    from google.genai import types as genai_types

    script = str(payload.get("script") or "").strip()
    if not script:
        raise ValueError("请输入剧本、故事梗概或广告创意后再拆镜。")

    shot_count = max(2, min(8, int(payload.get("shot_count") or 4)))
    aspect_ratio = str(payload.get("aspect_ratio") or "16:9").strip()
    duration_s = max(4, min(10, int(payload.get("duration_s") or 5)))
    style = str(payload.get("style") or "电影级实拍质感").strip()
    lock_character = bool(payload.get("lock_character", True))
    video_workflow = str(payload.get("video_workflow") or "").lower()

    tts_mode = str(payload.get("tts_mode") or "off").strip().lower()
    if tts_mode not in ("off", "mux", "r2v_audio"):
        tts_mode = "off"
    mux_mode = str(payload.get("mux_mode") or "mix").strip().lower()
    if mux_mode not in ("mix", "replace"):
        mux_mode = "mix"
    speech_style = str(payload.get("speech_style") or "auto").strip().lower()
    if speech_style not in ("auto", "narration", "dialogue_only"):
        speech_style = "auto"
    voice_wish = str(payload.get("voice_wish") or "").strip()

    is_omni = "omni" in video_workflow
    is_veo = "veo" in video_workflow
    is_r2v = (
        tts_mode == "r2v_audio"
        or "r2v" in video_workflow
        or "全能参考" in video_workflow
        or "多图" in video_workflow
    )

    client, _ = _build_genai_client(timeout_s=120.0)

    char_rule = (
        "- 用户开启了【角色一致性总卡锁脸】：\n"
        "  1) 请在 `character_sheet_prompt` 中编写一张完整的 16:9 角色/主体工业设定卡提示词（左半面部高清特写+3种微表情，右半全身正/侧/背三视图，详细锁死年龄、骨相、发型、服装材质与配色，纯白无字无框背景，画风符合「" + style + "」）。\n"
        "  2) 在每个分镜的 `image_prompt` 中，显式引用 `@image_1`（例如：“保持 @image_1 中主角的面部五官、发型与服装完全一致，剥离设定卡白底，将其置于…”），同时完整写出该镜头的景别焦段、实景环境前中后景、主光方向色温与瞬间动作姿态，末尾加“全画幅满铺构图，无上下黑边，无文字水印，无多格拼图边框”。"
        if lock_character
        else
        "- 用户未开启独立角色设定卡：请在每个分镜的 `image_prompt` 中完整重复固定主角的外貌、发型与服装细节描写，确保各分镜独立生图时角色依然高度统一，末尾加“全画幅满铺构图，无上下黑边，无文字水印”。"
    )

    # Anti-double-voice coordination when independent TTS will be mixed onto the video soundtrack
    suppress_video_dialogue = (tts_mode == "mux" and mux_mode == "mix")
    max_chars_hint = max(10, int(round(duration_s * 3.6)))

    if tts_mode == "off":
        tts_rule = (
            "- 用户关闭了独立 TTS 配音节点链：`voice_anchor_name`、`voice_design_instruct`、`voice_sample_text` 均填 `\"\"`；"
            "每个分镜的 `has_speech` 填 `false`，`speech_text` 和 `speech_emotion` 填 `\"\"`，`speech_speed` 填 `1.0`。"
        )
    else:
        wish_clause = (
            f"用户指定了声线许愿方向：「{voice_wish}」，请在此基础上完善 `voice_design_instruct`（保留用户核心设定，补全年龄感、共鸣质感、吐字颗粒度与基准语调，供 Qwen3-TTS 文字许愿捏音色 1.7B 使用）。"
            if voice_wish
            else "请根据剧本主角（或全片叙述者）的年龄、性别、性格与影片气质，在 `voice_design_instruct` 中编写一段极具辨识度的中文声线许愿描述（约 25～45 字，供 Qwen3-TTS 文字许愿捏音色 1.7B 生成全片基准声纹）。"
        )
        if speech_style == "narration":
            style_clause = "配音模式为【全程画外旁白/内心独白】：请为每个分镜编写一句高度凝练、有电影文学感或商业解说张力的画外音台词（`has_speech=true`），画面中的人物保持双唇自然闭合无需张口对口型。"
        elif speech_style == "dialogue_only":
            style_clause = "配音模式为【仅角色开口处配音】：只有剧本/剧情中明确需要角色开口说台词的镜头才设 `has_speech=true` 并填写 `speech_text`；纯动作、空镜或沉默氛围镜头设 `has_speech=false`、`speech_text=\"\"`（至少保留 1 个最核心的台词镜头为 `true`）。"
        else:
            style_clause = "配音模式为【智能对白与独白】：有角色开口说话的镜头编写贴合人物口吻的台词，无直接对白但适合情绪递进的关键镜头可编写精炼内心独白/旁白（纯快速动作空镜可设 `has_speech=false` 留白呼吸，全片至少一半以上镜头 `has_speech=true`）。"

        tts_rule = (
            f"- 用户开启了【Qwen3-TTS 许愿锁声线 ➔ IndexTTS-2.5 分镜情绪配音】完整音频节点链（模式：`{tts_mode}`）：\n"
            f"  1) `voice_anchor_name` 填写简短声线总卡标题（如 `🎙️ 角色声线总卡 · 冷冽女特工`）；{wish_clause}\n"
            "  2) `voice_sample_text` 编写一句 16～26 字、符合角色人设的自然中文试音台词（不要任何括号或拼音标签），用于捏出纯净 4～6 秒声纹锚点。\n"
            f"  3) {style_clause}\n"
            f"  4) 严控单镜字数卡点：单镜时长 {duration_s} 秒，每镜 `speech_text` 必须精炼在 {max_chars_hint} 字以内（绝不可超时长篇大论），并根据字数给出 `speech_speed`（常规 `1.0`，字略多时给 `1.05`～`1.15`）；若含易读错的多音字（如银行 `<行|HANG2>`、行走 `<行|XING2>`、重复 `<重|CHONG2>`、角色 `<角|JUE2>`），可在 `speech_text` 内按 IndexTTS-2.5 规范标注 `<字|PIN1>`。\n"
            "  5) 每镜 `speech_emotion` 用 6～18 字精准描述该镜说话情绪与气息（如“压抑冷静，低声警觉质问”、“温柔释然，带轻微叹息与暖意”），驱动 IndexTTS-2.5 情绪解耦。"
        )

    if is_r2v:
        r2v_audio_clause = (
            "若该镜 `has_speech=true`，画布会自动将该镜的 IndexTTS 配音音频连入视频节点的 `<Audio 1>` 参考插槽！"
            "因此 `has_speech=true` 的镜头必须在 `subject_definitions:` 中写明 `<Subject 1> 引用 <Picture 1> 中的人物外貌与场景起始构图，其说话声线与语气节奏严格参考 <Audio 1>`，"
            "并在 `detailed_description:` 中写出 `(S1) 角色开口说道：<d>[Chinese] 与 speech_text 一致的纯文字台词（去掉 <字|PIN1> 尖括号拼音标注只留汉字）</d>`（若是画外音独白则写明画外音参考 `<Audio 1>` 朗读而画面人物双唇闭合）；"
            "若 `has_speech=false`，则不要引用 `<Audio 1>` 也不要写 `<d>` 对白。"
            if tts_mode == "r2v_audio"
            else (
                "注意：当前开启了独立 TTS 后期混音合成（`mux/mix`），为严防双人声重叠，`detailed_description:` 中绝对禁止输出 `<d>...</d>` 语音标签，让视频模型仅生成纯现场环境底噪与物理动作拟音 Foley！"
                if suppress_video_dialogue
                else "若有角色开口台词，在 `detailed_description:` 中写成 `(S1) 角色名开口说道：<d>[Chinese] 台词</d>`。"
            )
        )
        video_rule = (
            f"- 每个分镜的 `video_prompt` 面向本地 MiniMax H3 / Hybrid b30-49 全能参考 R2V（单镜约 {duration_s} 秒），必须严格包含以下 6 个英文段落标题（顺序不可变）：\n"
            "  `subject_definitions:`\n"
            "  `<Subject 1> 引用 <Picture 1> 中的人物/主体特征与首帧构图...`\n\n"
            "  `summary:`\n"
            "  `[reference generation] 一句话概括该镜头任务。`\n\n"
            "  `retention_analysis:`\n"
            "  `<Subject 1> (appears in [Shot 1]): fully_preserved - 保持五官骨相、发型与服装全程稳定一致。`\n\n"
            "  `detailed_description:`\n"
            f"  `写明画风与光影，随后以 [Shot 1] 开头描写 0～{duration_s} 秒内的机位运镜、连贯物理动作与表情细节。{r2v_audio_clause}`\n\n"
            "  `overall_soundscape:`\n"
            "  `具体描写现场立体环境底噪与动作同步拟音（Foley），不重复台词或配乐。`\n\n"
            "  `non_diegetic_music:`\n"
            "  `描写克制的电影背景配乐或填 N/A。`"
        )
    elif is_omni:
        omni_audio_note = (
            "注意：由于已启用独立 IndexTTS 配音后期混音，请只描写纯净立体声环境音效与动作拟音（Foley），禁止在 `video_prompt` 中让视频模型直接生成人声念白，以免双声道人声重叠（若是画外旁白镜头请保持人物双唇自然闭合）。"
            if suppress_video_dialogue
            else "同步写出立体声环境音/Foley 与原味台词。"
        )
        video_rule = (
            f"- 每个分镜的 `video_prompt` 面向 Google Gemini Omni 1.2 Flash（首帧驱动，单镜约 {duration_s} 秒）："
            f"用自然语言承接首帧（如包含 `Use this image as the starting frame. In a single continuous shot:`），严禁使用废弃尖括号图片标签；具象写出平滑运镜、连贯物理动作表情变化。{omni_audio_note}"
        )
    elif is_veo:
        veo_audio_note = (
            "注意：由于已启用独立 IndexTTS 配音后期混音，`video_prompt` 中只要求生成现场环境立体声效与动作拟音（Foley），不要在 `video_prompt` 中写入人声念白以免与独立 TTS 重叠。"
            if suppress_video_dialogue
            else "包含同步环境立体声效/Foley 与原味台词。"
        )
        video_rule = (
            f"- 每个分镜的 `video_prompt` 面向 Google Veo 3.1（首帧驱动，单镜约 {duration_s} 秒）：用具象中文写出【机位运镜】+【承接首帧画面的连贯物理动作与表情变化】+【{veo_audio_note}】。"
        )
    else:
        flf_dialogue_note = (
            "【重要防重音规则】：当前已启用独立 IndexTTS 配音并通过合成音轨混音（mix），因此在 `integrated_multimodal_description` 中绝对禁止写入 `(S1)` 或 `<d>[Chinese] ...</d>` 语音生成标签！若是角色出镜说话可描写细腻神态与自然口型动作（若是画外独白则写明角色双唇紧闭），让 H3 视频音轨只产出纯粹干净的立体声现场环境底噪与物理拟音 Foley"
            if suppress_video_dialogue
            else "若有角色台词必须用 `(S1) 角色说道：<d>[Chinese] 台词</d>`（若是画外音旁白则写明角色双唇紧闭）"
        )
        video_rule = (
            f"- 每个分镜的 `video_prompt` 面向本地 MiniMax H3 图生视频（首帧驱动，单镜约 {duration_s} 秒），必须严格采用以下三段式格式：\n"
            "  第一行固定英文：`For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) is fully referenced.`\n"
            f"  空一行后写 `integrated_multimodal_description: [Shot 1] ...`（用精准导演中文描写承接首帧的动作推进、镜头推拉摇移跟与物理细节；{flf_dialogue_note}；末尾加正向稳定锁死词）。\n"
            "  空一行后写 `overall_soundscape: ...`（具体环境音与同步动作拟音 Foley）。\n"
            "  空一行后写 `non_diegetic_music: ...`（配乐情绪与乐器，或 N/A）。"
        )

    sys_inst = (
        "你是资深电影执行导演、声音总监与 AI 制片总监。请将用户的剧本/创意拆解为叙事连贯、景别交替有致、音画一体的电影分镜表，用于一键铺设到画布生成完整节点链。\n"
        f"- 严格拆解为恰好 {shot_count} 个镜头（shots 数组长度为 {shot_count}），画幅比例 {aspect_ratio}，视觉风格：「{style}」。\n"
        "- 相邻镜头必须讲究景别呼吸感（远景定场 / 中景叙事 / 近景特写情绪交替）、轴线方向一致、光影色温连贯。\n"
        f"{char_rule}\n"
        f"{tts_rule}\n"
        f"{video_rule}"
    )

    cfg = genai_types.GenerateContentConfig(
        system_instruction=sys_inst,
        response_mime_type="application/json",
        response_schema=BREAKDOWN_SCHEMA,
        temperature=0.6,
        http_options=genai_types.HttpOptions(
            retry_options=genai_types.HttpRetryOptions(attempts=1)
        ),
    )

    preferred = str(payload.get("model") or "").strip()
    candidates = ([preferred] + [m for m in BREAKDOWN_MODELS if m != preferred]) if preferred else BREAKDOWN_MODELS

    last_exc: Exception | None = None
    for model_id in candidates:
        try:
            resp = client.models.generate_content(
                model=model_id,
                contents=f"待拆镜剧本/故事创意：\n{script}",
                config=cfg,
            )
            raw_json = _strip_code_fences(resp.text or "")
            data = json.loads(raw_json)
            if isinstance(data, dict) and isinstance(data.get("shots"), list) and len(data["shots"]) > 0:
                data["model_used"] = model_id
                return data
        except Exception as exc:
            last_exc = exc
            if _should_fallback_err(exc):
                _log.warning("[DirectorStudio] breakdown fallback from %s: %s", model_id, _sanitize_err(exc)[:120])
                continue
            raise
    raise last_exc or RuntimeError("AI 导演拆镜未返回有效分镜数据")


def _build_patch_status() -> dict[str, Any]:
    pdir = _find_patches_dir()
    cfg_path = pdir / "config.json"
    state_path = pdir / "state.json"

    raw_cfg = _read_json_dict(cfg_path)
    config = {
        k: bool(raw_cfg.get(k, default))
        for k, default in DEFAULT_PATCH_CONFIG.items()
    }
    state = _read_json_dict(state_path)
    return {
        "ok": True,
        "comfytv_version": _get_comfytv_version(),
        "config": config,
        "state": state,
        "patches_dir_exists": pdir.is_dir(),
        "tts_breakdown_ready": True,
    }


@routes.post("/director_studio/ai/enhance_prompt")
async def ai_enhance_prompt(request: web.Request) -> web.Response:
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"ok": False, "error": "无效的 JSON 请求"}, status=400)
    try:
        enhanced = await asyncio.get_running_loop().run_in_executor(
            None, _sync_enhance_prompt, body if isinstance(body, dict) else {}
        )
        return web.json_response({"ok": True, "prompt": enhanced})
    except Exception as exc:
        _log.exception("[DirectorStudio] enhance_prompt failed")
        return web.json_response({"ok": False, "error": _sanitize_err(exc)}, status=500)


@routes.post("/director_studio/ai/breakdown_script")
async def ai_breakdown_script(request: web.Request) -> web.Response:
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"ok": False, "error": "无效的 JSON 请求"}, status=400)
    try:
        result = await asyncio.get_running_loop().run_in_executor(
            None, _sync_breakdown_script, body if isinstance(body, dict) else {}
        )
        return web.json_response({"ok": True, **result})
    except Exception as exc:
        _log.exception("[DirectorStudio] breakdown_script failed")
        return web.json_response({"ok": False, "error": _sanitize_err(exc)}, status=500)


@routes.get("/director_studio/patches/status")
async def get_patches_status(_request: web.Request) -> web.Response:
    return web.json_response(_build_patch_status())


@routes.post("/director_studio/patches/config")
async def post_patches_config(request: web.Request) -> web.Response:
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"ok": False, "error": "无效的 JSON 请求"}, status=400)
    if not isinstance(body, dict):
        return web.json_response({"ok": False, "error": "请求体必须是对象"}, status=400)

    pdir = _find_patches_dir()
    pdir.mkdir(parents=True, exist_ok=True)
    cfg_path = pdir / "config.json"
    cur = _read_json_dict(cfg_path)
    updated: dict[str, bool] = {}
    for k, default in DEFAULT_PATCH_CONFIG.items():
        if k in body:
            updated[k] = bool(body[k])
        else:
            updated[k] = bool(cur.get(k, default))

    try:
        cfg_path.write_text(
            json.dumps(updated, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    except OSError as exc:
        return web.json_response({"ok": False, "error": f"写入配置失败：{exc}"}, status=500)

    return web.json_response(_build_patch_status())
