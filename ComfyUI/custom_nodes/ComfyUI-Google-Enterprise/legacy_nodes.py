"""
Backward-compatible ComfyUI V3 (IO.ComfyNode) implementations of the original
Google Enterprise nodes:
- GoogleEnterpriseConfig
- GoogleEnterpriseImage
- GoogleEnterpriseVideo

Preserves exact node_ids, input/widget names, ordering, defaults, and behavior
so existing workflows (04_..., 05_...) remain 100% compatible.
"""

from __future__ import annotations

import base64
from concurrent.futures import ThreadPoolExecutor
import logging
from pathlib import Path
import time
from typing import Any
import uuid

import torch

import folder_paths
from comfy_api.latest import InputImpl, io as IO
from google import genai
from google.genai import types as genai_types

from . import core

_log = logging.getLogger(__name__)
_VERTEX_INTERACTIONS_IMAGE_OK: dict[str, bool] = {}


class GoogleEnterpriseConfig(IO.ComfyNode):
    @classmethod
    def define_schema(cls) -> IO.Schema:
        return IO.Schema(
            node_id="GoogleEnterpriseConfig",
            display_name="🔑 Google 企业 API 凭证配置 (Vertex/Gemini)",
            category=core.CATEGORY_ROOT,
            inputs=[
                IO.Combo.Input("auth_mode", options=["auto", "vertex", "gemini_api"], default="auto"),
                IO.String.Input(
                    "api_key",
                    default="",
                    multiline=False,
                    placeholder="留空则读取 google_enterprise_config.json",
                ),
                IO.String.Input(
                    "vertex_project",
                    default="",
                    multiline=False,
                    placeholder="GCP Project ID (服务账号可自动读取)",
                ),
                IO.String.Input(
                    "vertex_location",
                    default="global",
                    multiline=False,
                    placeholder="global 或 us-central1",
                ),
                IO.String.Input(
                    "service_account_json_path",
                    default="",
                    multiline=False,
                    placeholder="服务账号 .json 路径 (可选)",
                ),
                IO.String.Input(
                    "proxy_url",
                    default="auto",
                    multiline=False,
                    placeholder="auto / none / http://127.0.0.1:7890",
                ),
                IO.String.Input(
                    "base_url",
                    default="",
                    multiline=False,
                    placeholder="可选自定义企业网关 Base URL",
                ),
            ],
            outputs=[
                core.GOOGLE_ENT_CONFIG_TYPE.Output(display_name="config_override"),
            ],
        )

    @classmethod
    def execute(
        cls,
        auth_mode: str,
        api_key: str,
        vertex_project: str,
        vertex_location: str,
        service_account_json_path: str,
        proxy_url: str,
        base_url: str,
    ) -> IO.NodeOutput:
        return IO.NodeOutput(
            {
                "auth_mode": auth_mode,
                "api_key": api_key,
                "vertex_project": vertex_project,
                "vertex_location": vertex_location,
                "service_account_json_path": service_account_json_path,
                "proxy_url": proxy_url,
                "base_url": base_url,
            }
        )


class GoogleEnterpriseImage(IO.ComfyNode):
    @classmethod
    def define_schema(cls) -> IO.Schema:
        return IO.Schema(
            node_id="GoogleEnterpriseImage",
            display_name="🎨 Google 企业 API 生图/改图 (Nano Banana / Imagen)",
            category=core.CATEGORY_ROOT,
            inputs=[
                IO.Combo.Input(
                    "model",
                    options=[
                        "gemini-nano-banana-2.1",
                        "gemini-3-pro-image",
                        "gemini-3.1-flash-lite-image",
                        "imagen-4.0-generate-001",
                        "imagen-3.0-generate-002",
                    ],
                    default="gemini-nano-banana-2.1",
                ),
                IO.String.Input(
                    "prompt",
                    default="电影级实拍画面，柔和体积光，细腻光影质感，无黑边无文字",
                    multiline=True,
                ),
                IO.Combo.Input(
                    "aspect_ratio",
                    options=["auto_from_wh", "16:9", "9:16", "21:9", "1:1", "3:2", "2:3", "4:3", "3:4", "4:5", "5:4"],
                    default="16:9",
                ),
                IO.Combo.Input("image_size", options=["2K", "1K", "4K"], default="2K"),
                IO.Int.Input("width_hint", default=1344, min=256, max=16384, step=8),
                IO.Int.Input("height_hint", default=768, min=256, max=16384, step=8),
                IO.Int.Input("seed", default=0, min=0, max=2147483647),
                IO.Image.Input("ref_image_1", optional=True),
                IO.Image.Input("ref_image_2", optional=True),
                IO.Image.Input("ref_image_3", optional=True),
                IO.Image.Input("ref_image_4", optional=True),
                core.GOOGLE_ENT_CONFIG_TYPE.Input("config_override", optional=True),
                IO.Int.Input("batch_size", default=1, min=1, max=8, step=1, optional=True),
            ],
            outputs=[
                IO.Image.Output(display_name="image"),
            ],
        )

    @classmethod
    def execute(
        cls,
        model: str,
        prompt: str,
        aspect_ratio: str,
        image_size: str,
        width_hint: int,
        height_hint: int,
        seed: int,
        ref_image_1: torch.Tensor | None = None,
        ref_image_2: torch.Tensor | None = None,
        ref_image_3: torch.Tensor | None = None,
        ref_image_4: torch.Tensor | None = None,
        config_override: dict[str, Any] | None = None,
        batch_size: int = 1,
    ) -> IO.NodeOutput:
        cfg = core.load_merged_config(config_override)
        if model.startswith("imagen-") and cfg.get("vertex_location", "global") == "global":
            cfg = dict(cfg, vertex_location="us-central1")

        client, is_vertex = core.build_client(cfg, timeout_s=240.0)
        if aspect_ratio == "auto_from_wh":
            ar = core.infer_aspect_from_wh(width_hint, height_hint)
            short_side = min(int(width_hint), int(height_hint))
            if short_side >= 2100:
                image_size = "4K"
            elif short_side >= 1050:
                image_size = "2K"
            else:
                image_size = "1K"
        else:
            ar = aspect_ratio

        count = max(1, min(8, int(batch_size or 1)))

        refs_bytes: list[bytes] = []
        for t in (ref_image_1, ref_image_2, ref_image_3, ref_image_4):
            if t is not None:
                refs_bytes.append(core.tensor_to_png_bytes(t))

        try:
            # Route 1: Vertex AI Imagen family
            if model.startswith("imagen-"):
                collected: list[bytes] = []
                remaining = count
                imagen_ar = core.nearest_imagen_aspect(ar)
                if imagen_ar != ar:
                    _log.info("[GoogleEnterpriseImage] Imagen does not support %s, using nearest %s", ar, imagen_ar)
                while remaining > 0:
                    req_n = min(4, remaining)
                    res = core.with_transient_retry(
                        lambda: client.models.generate_images(
                            model=model,
                            prompt=prompt,
                            config=genai_types.GenerateImagesConfig(
                                number_of_images=req_n,
                                aspect_ratio=imagen_ar,
                                image_size=image_size if image_size in ("1K", "2K") else "2K",
                            ),
                        ),
                        label=f"generate_images {model}",
                    )
                    for gi in getattr(res, "generated_images", None) or []:
                        ib = getattr(getattr(gi, "image", None), "image_bytes", None)
                        if ib:
                            collected.append(base64.b64decode(ib) if isinstance(ib, str) else bytes(ib))
                    remaining -= req_n
                return IO.NodeOutput(core.stack_image_bytes(collected))

            # Prepare Interactions API input items
            input_items: list[Any] = []
            for idx, b in enumerate(refs_bytes, 1):
                input_items.append({"type": "text", "text": f"[Reference Image #{idx} / @image_{idx} / @图{idx}]:"})
                input_items.append(
                    {"type": "image", "data": base64.b64encode(b).decode("ascii"), "mime_type": "image/png"}
                )
            input_items.append({"type": "text", "text": prompt})

            def _call_interaction_image_once(call_idx: int, local_client: genai.Client) -> bytes:
                create_kw: dict[str, Any] = {
                    "model": model,
                    "input": input_items if refs_bytes else prompt,
                    "response_format": {
                        "type": "image",
                        "aspect_ratio": ar,
                        "image_size": image_size,
                        "delivery": "inline",
                    },
                }
                if seed > 0:
                    create_kw["generation_config"] = {"seed": int((seed + call_idx) % 2147483647)}
                try:
                    interaction = local_client.interactions.create(**create_kw)
                except Exception as seed_exc:
                    if "generation_config" in create_kw and any(
                        k in str(seed_exc).lower() for k in ("seed", "generation_config", "400", "invalid")
                    ):
                        create_kw.pop("generation_config", None)
                        interaction = local_client.interactions.create(**create_kw)
                    else:
                        raise
                extracted = core.extract_interaction_images(interaction, local_client, is_vertex, cfg)
                chosen = core.pick_best_image_bytes([b for b, _ in extracted])
                if chosen is not None:
                    w, h = core.probe_image_wh(chosen)
                    _log.info(
                        "[GoogleEnterpriseImage] interactions.create model=%s target=%s@%s -> %dx%d",
                        model,
                        ar,
                        image_size,
                        w,
                        h,
                    )
                    return chosen
                raise RuntimeError("Interactions API 未返回图像数据，请检查提示词或模型权限。")

            # Route 2: Vertex AI Gemini Image (Nano Banana 2.1 / Pro / Lite)
            if is_vertex:
                parts: list[Any] = []
                if refs_bytes:
                    parts.append(
                        genai_types.Part.from_text(
                            text="Below are the numbered reference images (@image_1 / @图1 / <Picture 1> etc.):"
                        )
                    )
                    for idx, b in enumerate(refs_bytes, 1):
                        parts.append(
                            genai_types.Part.from_text(text=f"[Reference Image #{idx} / @image_{idx} / @图{idx}]:")
                        )
                        parts.append(genai_types.Part.from_bytes(data=b, mime_type="image/png"))
                parts.append(genai_types.Part.from_text(text=prompt))

                candidates = core.VERTEX_IMAGE_FALLBACKS.get(model, [model])

                def _call_vertex_once(call_idx: int) -> bytes:
                    local_client, _ = core.build_client(cfg, timeout_s=240.0) if count > 1 else (client, True)

                    if _VERTEX_INTERACTIONS_IMAGE_OK.get(model, True):
                        t_i = time.monotonic()
                        try:
                            out_b = _call_interaction_image_once(call_idx, local_client)
                            _VERTEX_INTERACTIONS_IMAGE_OK[model] = True
                            return out_b
                        except Exception as i_exc:
                            err_l = str(i_exc).lower()
                            elapsed_i = time.monotonic() - t_i
                            if any(
                                k in err_l
                                for k in ("404", "not found", "405", "501", "not supported", "unimplemented")
                            ):
                                _VERTEX_INTERACTIONS_IMAGE_OK[model] = False
                                _log.info(
                                    "[GoogleEnterpriseImage] Vertex Interactions API unavailable, use generate_content (%s): %s",
                                    model,
                                    core.sanitize_err(i_exc),
                                )
                            elif "400" in err_l or "invalid" in err_l:
                                _log.info(
                                    "[GoogleEnterpriseImage] Vertex Interactions rejected this request, retry once via generate_content (%s): %s",
                                    model,
                                    core.sanitize_err(i_exc),
                                )
                            elif core.is_transient_err(i_exc, elapsed_i):
                                _log.warning(
                                    "[GoogleEnterpriseImage] Vertex Interactions transient error, retry via generate_content (%s): %s",
                                    model,
                                    core.sanitize_err(i_exc),
                                )
                            else:
                                raise

                    resp = None
                    used_cand = model
                    last_exc = None
                    for cand_m in candidates:
                        for modalities in (["IMAGE"], ["TEXT", "IMAGE"]):
                            cfg_kw: dict[str, Any] = {
                                "response_modalities": modalities,
                                "image_config": genai_types.ImageConfig(aspect_ratio=ar, image_size=image_size),
                            }
                            if seed > 0:
                                cfg_kw["seed"] = int((seed + call_idx) % 2147483647)
                            gen_cfg = genai_types.GenerateContentConfig(**cfg_kw)
                            try:
                                resp = core.with_transient_retry(
                                    lambda: local_client.models.generate_content(
                                        model=cand_m, contents=parts, config=gen_cfg
                                    ),
                                    label=f"generate_content {cand_m}",
                                )
                                used_cand = cand_m
                                break
                            except Exception as exc:
                                last_exc = exc
                                err_s = str(exc).lower()
                                if modalities == ["IMAGE"] and (
                                    "modalit" in err_s or "400" in err_s or "invalid" in err_s
                                ):
                                    continue
                                if "404" in err_s or "not found" in err_s:
                                    break
                                raise
                        if resp is not None:
                            break

                    if resp is None:
                        raise last_exc or RuntimeError("Vertex AI 未找到对应生图模型")

                    imgs, _ = core.extract_generate_content_images(resp)
                    chosen = core.pick_best_image_bytes([b for b, _ in imgs])
                    if chosen is not None:
                        w, h = core.probe_image_wh(chosen)
                        _log.info(
                            "[GoogleEnterpriseImage] generate_content model=%s target=%s@%s -> %dx%d (images=%d)",
                            used_cand,
                            ar,
                            image_size,
                            w,
                            h,
                            len(imgs),
                        )
                        return chosen
                    raise RuntimeError("Vertex AI 响应中未包含图像数据，请检查提示词或配额。")

                if count == 1:
                    return IO.NodeOutput(core.stack_image_bytes([_call_vertex_once(0)]))
                with ThreadPoolExecutor(max_workers=min(4, count)) as pool:
                    out_list = list(pool.map(_call_vertex_once, range(count)))
                return IO.NodeOutput(core.stack_image_bytes(out_list))

            # Route 3: Gemini API Interactions API
            def _call_mldev_once(call_idx: int) -> bytes:
                local_client, _ = core.build_client(cfg, timeout_s=240.0) if count > 1 else (client, False)
                return core.with_transient_retry(
                    lambda: _call_interaction_image_once(call_idx, local_client),
                    label=f"interactions {model}",
                )

            if count == 1:
                return IO.NodeOutput(core.stack_image_bytes([_call_mldev_once(0)]))
            with ThreadPoolExecutor(max_workers=min(4, count)) as pool:
                out_list = list(pool.map(_call_mldev_once, range(count)))
            return IO.NodeOutput(core.stack_image_bytes(out_list))
        except Exception as exc:
            raise RuntimeError(f"Google 企业 API 生图失败：{core.sanitize_err(exc)}") from None


class GoogleEnterpriseVideo(IO.ComfyNode):
    @classmethod
    def define_schema(cls) -> IO.Schema:
        return IO.Schema(
            node_id="GoogleEnterpriseVideo",
            display_name="🎬 Google 企业 API 生视频 (Veo 3.1 / Omni Flash)",
            category=core.CATEGORY_ROOT,
            inputs=[
                IO.Combo.Input(
                    "model",
                    options=[
                        "veo-3.1-generate-001",
                        "veo-3.1-fast-generate-001",
                        "veo-2.0-generate-001",
                        "gemini-omni-1.2-flash",
                    ],
                    default="veo-3.1-generate-001",
                ),
                IO.String.Input(
                    "prompt",
                    default="电影感镜头推进，自然光影流转，环境立体声自然真实",
                    multiline=True,
                ),
                IO.Combo.Input("aspect_ratio", options=["auto_from_wh", "16:9", "9:16"], default="16:9"),
                IO.Int.Input("duration_seconds", default=6, min=3, max=15, step=1),
                IO.Combo.Input("resolution", options=["360p", "720p", "1080p", "4k"], default="720p"),
                IO.Boolean.Input("generate_audio", default=True),
                IO.Int.Input("width_hint", default=1280, min=256, max=16384, step=8),
                IO.Int.Input("height_hint", default=720, min=256, max=16384, step=8),
                IO.Int.Input("seed", default=0, min=0, max=2147483647),
                IO.Image.Input("first_frame", optional=True),
                IO.Image.Input("last_frame", optional=True),
                IO.Image.Input("ref_image_1", optional=True),
                core.GOOGLE_ENT_CONFIG_TYPE.Input("config_override", optional=True),
                IO.Image.Input("ref_image_2", optional=True),
            ],
            outputs=[
                IO.Video.Output(display_name="video"),
            ],
        )

    @classmethod
    def execute(
        cls,
        model: str,
        prompt: str,
        aspect_ratio: str,
        duration_seconds: int,
        resolution: str,
        generate_audio: bool,
        width_hint: int,
        height_hint: int,
        seed: int,
        first_frame: torch.Tensor | None = None,
        last_frame: torch.Tensor | None = None,
        ref_image_1: torch.Tensor | None = None,
        config_override: dict[str, Any] | None = None,
        ref_image_2: torch.Tensor | None = None,
    ) -> IO.NodeOutput:
        cfg = core.load_merged_config(config_override)
        if model.startswith("veo-") and cfg.get("vertex_location", "global") == "global":
            cfg = dict(cfg, vertex_location="us-central1")

        client, is_vertex = core.build_client(cfg, timeout_s=1200.0)
        if aspect_ratio == "auto_from_wh":
            ar = "9:16" if height_hint > width_hint else "16:9"
            short_side = min(int(width_hint), int(height_hint))
            if short_side >= 2000:
                resolution = "4k"
            elif short_side >= 1000:
                resolution = "1080p"
            elif short_side <= 480 and not model.startswith("veo-"):
                resolution = "360p"
            else:
                resolution = "720p"
        else:
            ar = aspect_ratio

        out_dir = Path(folder_paths.get_temp_directory())
        out_dir.mkdir(parents=True, exist_ok=True)
        mp4_path = out_dir / f"google_ent_video_{uuid.uuid4().hex[:10]}.mp4"

        try:
            # Route 1: Veo 3.1 / Veo 2 via generate_videos
            if model.startswith("veo-"):
                veo_dur = min([4, 6, 8], key=lambda d: abs(d - int(duration_seconds)))
                src_kwargs: dict[str, Any] = {"prompt": prompt}
                if first_frame is not None:
                    src_kwargs["image"] = genai_types.Image(
                        image_bytes=core.tensor_to_png_bytes(first_frame),
                        mime_type="image/png",
                    )

                veo_res = resolution.lower() if str(resolution).lower() in ("720p", "1080p", "4k") else "1080p"
                if "veo-2" in model and veo_res == "4k":
                    veo_res = "1080p"

                cfg_kwargs: dict[str, Any] = {
                    "number_of_videos": 1,
                    "duration_seconds": veo_dur,
                    "aspect_ratio": ar,
                    "resolution": veo_res,
                }
                if "veo-3" in model:
                    cfg_kwargs["generate_audio"] = bool(generate_audio)
                if seed > 0:
                    cfg_kwargs["seed"] = int(seed)
                if last_frame is not None:
                    cfg_kwargs["last_frame"] = genai_types.Image(
                        image_bytes=core.tensor_to_png_bytes(last_frame),
                        mime_type="image/png",
                    )

                operation = client.models.generate_videos(
                    model=model,
                    source=genai_types.GenerateVideosSource(**src_kwargs),
                    config=genai_types.GenerateVideosConfig(**cfg_kwargs),
                )
                while not operation.done:
                    time.sleep(8)
                    operation = client.operations.get(operation)

                gen_vids = getattr(getattr(operation, "response", None), "generated_videos", None) or []
                if not gen_vids:
                    err_detail = getattr(operation, "error", None)
                    raise RuntimeError(f"Veo 未返回视频结果：{err_detail or '可能触发安全过滤或配额限制'}")

                vid_obj = gen_vids[0].video
                if getattr(vid_obj, "video_bytes", None):
                    raw_v = vid_obj.video_bytes
                    v_bytes = base64.b64decode(raw_v) if isinstance(raw_v, str) else bytes(raw_v)
                    mp4_path.write_bytes(v_bytes)
                elif getattr(vid_obj, "uri", None) or getattr(vid_obj, "gcs_uri", None):
                    v_bytes = core.download_uri_bytes(client, is_vertex, cfg, vid_obj, timeout_s=600.0)
                    mp4_path.write_bytes(v_bytes)
                else:
                    raise RuntimeError("Veo 视频对象缺少 video_bytes 或可下载 URI。")

                return IO.NodeOutput(InputImpl.VideoFromFile(str(mp4_path)))

            # Route 2: Gemini Omni 1.2 Flash via Interactions API (works on both Vertex AI & Gemini API)
            input_parts: list[Any] = []

            def _inline_image_part(t: torch.Tensor) -> dict[str, str]:
                b64 = base64.b64encode(core.tensor_to_png_bytes(t)).decode("ascii")
                return {"type": "image", "data": b64, "mime_type": "image/png"}

            extra_refs = [t for t in (ref_image_1, ref_image_2) if t is not None]

            if first_frame is not None:
                input_parts.append(_inline_image_part(first_frame))
            if last_frame is not None:
                if first_frame is None:
                    raise ValueError("使用尾帧 (last_frame) 时必须同时提供首帧 (first_frame)")
                input_parts.append(_inline_image_part(last_frame))
            for rt in extra_refs:
                input_parts.append(_inline_image_part(rt))

            prompt_txt = prompt.strip()
            lower_p = prompt_txt.lower()
            is_explicit_r2v = any(
                kw in lower_p or kw in prompt_txt
                for kw in ("reference image", "as a reference", "参考图", "作为参考")
            )
            if (
                first_frame is not None
                and last_frame is not None
                and "first" not in lower_p
                and "starting frame" not in lower_p
            ):
                sep = "" if (not prompt_txt or prompt_txt[-1] in ".!?。！？") else "."
                prompt_txt = (
                    f"{prompt_txt}{sep} Use the first image as the starting frame and the second image as the final frame."
                )
            elif (
                first_frame is not None
                and not is_explicit_r2v
                and "starting frame" not in lower_p
                and "first frame" not in lower_p
            ):
                first_ref = "the first image" if extra_refs else "this image"
                sep = "" if (not prompt_txt or prompt_txt[-1] in ".!?。！？") else "."
                prompt_txt = f"{prompt_txt}{sep} Use {first_ref} as the starting frame."

            if not generate_audio and "no audio" not in lower_p and "silent" not in lower_p and "静音" not in prompt_txt:
                sep = "" if (not prompt_txt or prompt_txt[-1] in ".!?。！？") else "."
                prompt_txt = f"{prompt_txt}{sep} No dialogue, no background music, silent ambient track."

            input_parts.append({"type": "text", "text": prompt_txt})
            max_dur = 10 if (first_frame is not None and last_frame is not None) else 15
            dur_int = max(3, min(max_dur, int(duration_seconds or 6)))
            omni_res = str(resolution).lower() if str(resolution).lower() in ("360p", "720p", "1080p", "4k") else "720p"

            resp_fmt: dict[str, Any] = {
                "type": "video",
                "aspect_ratio": ar,
                "duration": f"{dur_int}s",
                "resolution": omni_res,
            }
            if is_vertex:
                resp_fmt["delivery"] = "inline"

            interaction = client.interactions.create(
                model=model,
                input=input_parts if len(input_parts) > 1 else prompt_txt,
                response_format=resp_fmt,
            )
            out_vid = getattr(interaction, "output_video", None)
            if out_vid is not None and getattr(out_vid, "data", None):
                raw_d = out_vid.data
                v_bytes = base64.b64decode(raw_d) if isinstance(raw_d, str) else bytes(raw_d)
                mp4_path.write_bytes(v_bytes)
                return IO.NodeOutput(InputImpl.VideoFromFile(str(mp4_path)))

            vid_uri = getattr(out_vid, "uri", None) if out_vid else None
            if not vid_uri:
                for step in getattr(interaction, "steps", None) or []:
                    if str(getattr(step, "type", "") or "").lower() in ("thought", "user_input", "system_input"):
                        continue
                    for part in getattr(step, "content", None) or []:
                        if getattr(part, "type", None) == "video":
                            if getattr(part, "data", None):
                                raw_d = part.data
                                v_bytes = base64.b64decode(raw_d) if isinstance(raw_d, str) else bytes(raw_d)
                                mp4_path.write_bytes(v_bytes)
                                return IO.NodeOutput(InputImpl.VideoFromFile(str(mp4_path)))
                            if getattr(part, "uri", None):
                                vid_uri = part.uri
                                break
            if not vid_uri:
                raise RuntimeError("Gemini Omni 1.2 Flash 未返回视频数据，请检查提示词或区域配额限制。")
            v_bytes = core.download_uri_bytes(client, is_vertex, cfg, vid_uri, timeout_s=600.0)
            mp4_path.write_bytes(v_bytes)
            return IO.NodeOutput(InputImpl.VideoFromFile(str(mp4_path)))
        except Exception as exc:
            raise RuntimeError(f"Google 企业 API 生视频失败：{core.sanitize_err(exc)}") from None


LEGACY_NODES: list[type[IO.ComfyNode]] = [
    GoogleEnterpriseConfig,
    GoogleEnterpriseImage,
    GoogleEnterpriseVideo,
]
