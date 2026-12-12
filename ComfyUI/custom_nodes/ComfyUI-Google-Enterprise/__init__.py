"""
ComfyUI-Google-Enterprise
Official google-genai >= 3.5.0 custom nodes for Google Cloud Vertex AI (Enterprise) & Gemini API:
- GoogleEnterpriseConfig: Optional credential/region/proxy override node
- GoogleEnterpriseImage: Nano Banana 2.1 / Nano Banana Pro / Imagen 4 / Imagen 3 (T2I + up to 4 reference images + batch)
- GoogleEnterpriseVideo: Veo 3.1 / Veo 3.1 Fast / Gemini Omni 1.2 Flash (T2V + First/Last Frame + Reference Images)
"""

from __future__ import annotations

import base64
from concurrent.futures import ThreadPoolExecutor
import io
import json
import logging
import os
import re
import time
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import torch
from PIL import Image

import folder_paths
from comfy_api.latest import InputImpl
from google import genai
from google.genai import types as genai_types

try:
    from google.oauth2 import service_account as google_service_account
    import google.auth.transport.requests as google_auth_requests
except Exception:
    google_service_account = None
    google_auth_requests = None


_log = logging.getLogger(__name__)


def _default_root_config_path() -> Path:
    env_path = os.environ.get("GOOGLE_ENTERPRISE_CONFIG_PATH", "").strip()
    if env_path:
        return Path(env_path)
    here = Path(__file__).resolve()
    candidates = [
        here.parents[3] / "google_enterprise_config.json" if len(here.parents) > 3 else None,
        here.parents[2] / "google_enterprise_config.json" if len(here.parents) > 2 else None,
        Path("/content/google_enterprise_config.json"),
        Path(r"F:\ComfyUI_H3\google_enterprise_config.json"),
        Path(r"C:\ComfyUI_H3\google_enterprise_config.json"),
    ]
    for p in candidates:
        if p is not None and p.is_file():
            return p
    return candidates[0] or Path("google_enterprise_config.json")


ROOT_CONFIG_PATH = _default_root_config_path()

_TRANSIENT_ERR_KEYS = (
    "499", "cancelled", "canceled", "500 internal", "internal error", "503", "unavailable",
    "overloaded", "resource_exhausted", "429", "connection reset", "connecterror",
    "connection refused", "remoteprotocolerror", "server disconnected", "eof occurred",
)
# 超时类错误：只有「几秒内就失败」（代理/握手抖动）才值得重试；
# 已经等满 240 秒的读超时不再重试，避免卡片转圈十几分钟。
_TIMEOUT_ERR_KEYS = ("timed out", "timeout", "deadline", "504")
_FAST_FAIL_SECONDS = 60.0


def _is_timeout_err(exc: Any) -> bool:
    s = str(exc).lower()
    return any(k in s for k in _TIMEOUT_ERR_KEYS)


def _is_transient_err(exc: Any, elapsed: float | None = None) -> bool:
    s = str(exc).lower()
    if any(k in s for k in _TRANSIENT_ERR_KEYS):
        return True
    if _is_timeout_err(exc):
        return elapsed is not None and elapsed < _FAST_FAIL_SECONDS
    return False


def _with_transient_retry(fn, label: str = "", attempts: int = 3, base_delay: float = 3.0):
    """Retry Google API calls on transient errors (499 CANCELLED / 503 / 429 / quick connection drops)."""
    last_exc: Exception | None = None
    for i in range(attempts):
        t0 = time.monotonic()
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            elapsed = time.monotonic() - t0
            if i >= attempts - 1 or not _is_transient_err(exc, elapsed):
                raise
            delay = base_delay * (2 ** i)
            _log.warning(
                "[GoogleEnterprise] %s transient error after %.0fs (attempt %d/%d), retry in %.0fs: %s",
                label, elapsed, i + 1, attempts, delay, _sanitize_err(exc),
            )
            time.sleep(delay)
    if last_exc:
        raise last_exc
    return None


_IMAGEN_ASPECTS = ("1:1", "3:4", "4:3", "9:16", "16:9")


def _nearest_imagen_aspect(ar: str) -> str:
    """Imagen 3/4 only accept 1:1 / 3:4 / 4:3 / 9:16 / 16:9; map anything else to the closest one."""
    if ar in _IMAGEN_ASPECTS:
        return ar
    import math

    try:
        a, b = (float(x) for x in str(ar).split(":"))
        target = math.log(a / b)
    except Exception:
        return "16:9"

    def _dist(cand: str) -> float:
        ca, cb = (float(x) for x in cand.split(":"))
        return abs(math.log(ca / cb) - target)

    return min(_IMAGEN_ASPECTS, key=_dist)


_VERTEX_INTERACTIONS_IMAGE_OK: dict[str, bool] = {}

VERTEX_IMAGE_FALLBACKS: dict[str, list[str]] = {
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


def _sanitize_err(err: Any) -> str:
    s = str(err)
    s = re.sub(r"AIza[0-9A-Za-z_\-]{16,}", "AIza***REDACTED***", s)
    s = re.sub(r"AQ\.[0-9A-Za-z._\-]{16,}", "AQ.***REDACTED***", s)
    s = re.sub(r"ya29\.[0-9A-Za-z._\-]+", "ya29.***REDACTED***", s)
    return s


def _detect_system_http_proxy() -> str:
    for env_k in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy"):
        val = os.environ.get(env_k, "").strip()
        if val:
            if val.startswith("https://127.0.0.1") or val.startswith("https://localhost"):
                return "http://" + val[len("https://") :]
            return val
    try:
        proxies = urllib.request.getproxies()
        for k in ("https", "http", "all"):
            val = (proxies.get(k) or "").strip()
            if val:
                if val.startswith("https://127.0.0.1") or val.startswith("https://localhost"):
                    return "http://" + val[len("https://") :]
                if not val.startswith(("http://", "https://", "socks")):
                    return "http://" + val
                return val
    except Exception:
        pass
    return ""


def _resolve_proxy(cfg: dict[str, str]) -> str:
    proxy_setting = cfg.get("proxy_url", "auto").strip()
    if proxy_setting.lower() in ("none", "off", "false", "direct"):
        return ""
    if proxy_setting.lower() == "auto" or proxy_setting == "":
        return _detect_system_http_proxy()
    return proxy_setting


def _load_merged_config(override: dict[str, Any] | None = None) -> dict[str, str]:
    cfg: dict[str, Any] = {
        "auth_mode": "auto",
        "api_key": "",
        "vertex_project": "",
        "vertex_location": "global",
        "service_account_json_path": "",
        "proxy_url": "auto",
        "base_url": "",
    }
    if ROOT_CONFIG_PATH.is_file():
        try:
            raw_txt = ROOT_CONFIG_PATH.read_text(encoding="utf-8")
            try:
                disk_cfg = json.loads(raw_txt)
            except json.JSONDecodeError:
                fixed_txt = re.sub(r'\\(?![/\\"bfnrtu])', r'\\\\', raw_txt)
                disk_cfg = json.loads(fixed_txt)
            if isinstance(disk_cfg, dict):
                for k in cfg:
                    if disk_cfg.get(k) is not None and str(disk_cfg.get(k)).strip() != "":
                        cfg[k] = str(disk_cfg[k]).strip()
        except Exception as exc:
            raise RuntimeError(f"读取 {ROOT_CONFIG_PATH} 失败，请检查 JSON 格式：{_sanitize_err(exc)}")

    sa_candidate = cfg.get("service_account_json_path", "").strip()
    search_dirs: list[Path] = []
    if sa_candidate and not sa_candidate.startswith("{"):
        p_cand = Path(sa_candidate)
        if p_cand.is_dir():
            search_dirs.append(p_cand)
            cfg["service_account_json_path"] = ""
    if not cfg.get("service_account_json_path") and not cfg.get("api_key"):
        search_dirs.append(ROOT_CONFIG_PATH.parent)

    for sdir in search_dirs:
        if sdir.is_dir():
            for jf in sorted(sdir.glob("*.json")):
                if jf.name.lower() == ROOT_CONFIG_PATH.name.lower():
                    continue
                try:
                    jd = json.loads(jf.read_text(encoding="utf-8"))
                    if isinstance(jd, dict) and jd.get("type") == "service_account" and jd.get("private_key"):
                        cfg["service_account_json_path"] = str(jf)
                        break
                except Exception:
                    continue
            if cfg.get("service_account_json_path"):
                break

    if override:
        for k in cfg:
            v = override.get(k)
            if v is not None and str(v).strip() != "":
                cfg[k] = str(v).strip()

    if not cfg["api_key"]:
        cfg["api_key"] = (
            os.environ.get("VERTEX_API_KEY", "").strip()
            or os.environ.get("GOOGLE_API_KEY", "").strip()
            or os.environ.get("GEMINI_API_KEY", "").strip()
        )
    if not cfg["service_account_json_path"]:
        cfg["service_account_json_path"] = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS", "").strip()
    if not cfg["vertex_project"]:
        cfg["vertex_project"] = os.environ.get("GOOGLE_CLOUD_PROJECT", "").strip()

    return cfg


def _load_service_account_creds(sa_input: str):
    if google_service_account is None:
        raise RuntimeError("缺少 google-auth 依赖，无法加载服务账号 JSON。")
    if sa_input.startswith("{"):
        info = json.loads(sa_input)
    else:
        sa_path = Path(sa_input)
        if not sa_path.is_file():
            raise FileNotFoundError(f"找不到服务账号 JSON 文件：{sa_path}")
        info = json.loads(sa_path.read_text(encoding="utf-8"))
    creds = google_service_account.Credentials.from_service_account_info(
        info,
        scopes=["https://www.googleapis.com/auth/cloud-platform"],
    )
    return creds, info


def _build_client(cfg: dict[str, str], timeout_s: float = 300.0) -> tuple[genai.Client, bool]:
    """Returns (genai.Client, is_vertex)."""
    proxy = _resolve_proxy(cfg)
    client_args: dict[str, Any] = {"timeout": float(timeout_s)}
    if proxy:
        client_args["proxy"] = proxy

    http_opts: dict[str, Any] = {
        "timeout": int(timeout_s * 1000),
        "client_args": client_args,
    }
    if cfg.get("base_url"):
        http_opts["base_url"] = cfg["base_url"].rstrip("/")

    mode = cfg.get("auth_mode", "auto").lower()
    sa_input = cfg.get("service_account_json_path", "").strip()
    api_key = cfg.get("api_key", "").strip()
    loc = cfg.get("vertex_location", "global").strip() or "global"

    # 1. Service Account JSON (file path or inline JSON string)
    if mode in ("auto", "vertex_sa", "vertex") and sa_input:
        creds, info = _load_service_account_creds(sa_input)
        proj = cfg.get("vertex_project") or str(info.get("project_id") or "").strip()
        if not proj:
            raise ValueError("Vertex AI 服务账号模式需要填写 vertex_project（GCP 项目 ID）。")
        return (
            genai.Client(
                vertexai=True,
                project=proj,
                location=loc,
                credentials=creds,
                http_options=http_opts,
            ),
            True,
        )

    # 2. Vertex AI Express / Enterprise API Key (AQ.xxx or forced vertex mode)
    if api_key and (mode in ("vertex", "vertex_key") or (mode == "auto" and api_key.startswith("AQ."))):
        return genai.Client(vertexai=True, api_key=api_key, http_options=http_opts), True

    # 3. Gemini API Key / Enterprise Gateway
    if api_key:
        return genai.Client(api_key=api_key, http_options=http_opts), False

    # 4. ADC fallback if vertex_project is set
    if cfg.get("vertex_project"):
        return (
            genai.Client(
                vertexai=True,
                project=cfg["vertex_project"],
                location=loc,
                http_options=http_opts,
            ),
            True,
        )

    raise RuntimeError(
        f"未检测到谷歌企业 API 凭证！请打开 {ROOT_CONFIG_PATH} 填入 "
        "service_account_json_path（服务账号 JSON 路径）或 api_key（AQ. / AIza 开头），或连接 GoogleEnterpriseConfig 节点。"
    )


def _download_uri_bytes(
    client: genai.Client,
    is_vertex: bool,
    cfg: dict[str, str],
    file_or_uri: Any,
    timeout_s: float = 300.0,
) -> bytes:
    """Downloads generated media safely across both Gemini Developer API and Vertex AI."""
    if not is_vertex:
        data = client.files.download(file=file_or_uri)
        if data:
            return bytes(data)

    raw_uri = (
        getattr(file_or_uri, "uri", None)
        or getattr(file_or_uri, "gcs_uri", None)
        or (file_or_uri if isinstance(file_or_uri, str) else "")
    )
    raw_uri = str(raw_uri or "").strip()
    if not raw_uri:
        raise RuntimeError("返回媒体缺少可下载的 URI 或内联字节数据。")

    if raw_uri.startswith("gs://"):
        without_scheme = raw_uri[len("gs://") :]
        bucket, _, obj_path = without_scheme.partition("/")
        if not bucket or not obj_path:
            raise RuntimeError(f"无效的 GCS URI：{raw_uri}")
        encoded_obj = urllib.parse.quote(obj_path, safe="")
        fetch_url = f"https://storage.googleapis.com/storage/v1/b/{bucket}/o/{encoded_obj}?alt=media"
    elif raw_uri.startswith(("https://", "http://")):
        fetch_url = raw_uri
    else:
        raise RuntimeError(f"无法在 Vertex AI 模式下直接下载非 HTTP/GCS 资源：{raw_uri}")

    headers: dict[str, str] = {}
    sa_input = cfg.get("service_account_json_path", "").strip()
    api_key = cfg.get("api_key", "").strip()
    proxy = _resolve_proxy(cfg)

    if sa_input and google_auth_requests is not None:
        creds, _ = _load_service_account_creds(sa_input)
        if proxy:
            import requests as std_requests

            sess = std_requests.Session()
            sess.proxies = {"http": proxy, "https": proxy}
            creds.refresh(google_auth_requests.Request(session=sess))
        else:
            creds.refresh(google_auth_requests.Request())
        if creds.token:
            headers["Authorization"] = f"Bearer {creds.token}"
    elif api_key:
        headers["x-goog-api-key"] = api_key

    client_kwargs: dict[str, Any] = {"timeout": timeout_s, "follow_redirects": True}
    if proxy:
        client_kwargs["proxy"] = proxy
    with httpx.Client(**client_kwargs) as hc:
        resp = hc.get(fetch_url, headers=headers)
        resp.raise_for_status()
        return resp.content


def _tensor_to_png_bytes(img_tensor: torch.Tensor) -> bytes:
    if img_tensor.ndim == 4:
        img_tensor = img_tensor[0]
    arr = np.clip(img_tensor.detach().cpu().numpy() * 255.0, 0, 255).astype(np.uint8)
    pil_img = Image.fromarray(arr)
    buf = io.BytesIO()
    pil_img.save(buf, format="PNG")
    return buf.getvalue()


def _bytes_to_comfy_tensor(img_bytes: bytes, target_hw: tuple[int, int] | None = None) -> torch.Tensor:
    pil_img = Image.open(io.BytesIO(img_bytes)).convert("RGB")
    if target_hw is not None and (pil_img.height, pil_img.width) != target_hw:
        pil_img = pil_img.resize((target_hw[1], target_hw[0]), Image.Resampling.LANCZOS)
    arr = np.array(pil_img).astype(np.float32) / 255.0
    return torch.from_numpy(arr).unsqueeze(0)


def _stack_image_bytes(images_bytes: list[bytes]) -> torch.Tensor:
    if not images_bytes:
        raise RuntimeError("未获取到任何生成的图像字节数据。")
    first = _bytes_to_comfy_tensor(images_bytes[0])
    if len(images_bytes) == 1:
        return first
    target_hw = (int(first.shape[1]), int(first.shape[2]))
    tensors = [first] + [_bytes_to_comfy_tensor(b, target_hw=target_hw) for b in images_bytes[1:]]
    return torch.cat(tensors, dim=0)


def _probe_image_wh(img_bytes: bytes) -> tuple[int, int]:
    try:
        with Image.open(io.BytesIO(img_bytes)) as im:
            return int(im.width), int(im.height)
    except Exception:
        return (0, 0)


def _pick_best_image_bytes(candidates_bytes: list[bytes]) -> bytes | None:
    if not candidates_bytes:
        return None
    if len(candidates_bytes) == 1:
        return candidates_bytes[0]
    best_idx = 0
    best_area = -1
    for idx, b in enumerate(candidates_bytes):
        w, h = _probe_image_wh(b)
        area = w * h
        # Prefer higher pixel count; on equal resolution prefer the latest (final) output part
        if area >= best_area:
            best_area = area
            best_idx = idx
    return candidates_bytes[best_idx]


def _extract_generate_content_image(resp: Any) -> tuple[bytes | None, int, int]:
    """Extracts final generated image from GenerateContentResponse, skipping interim `thought` draft images."""
    non_thought: list[bytes] = []
    thought_only: list[bytes] = []
    for cand in getattr(resp, "candidates", None) or []:
        for part in getattr(getattr(cand, "content", None), "parts", None) or []:
            inline = getattr(part, "inline_data", None)
            if inline is None or not getattr(inline, "data", None):
                continue
            raw = inline.data
            b = base64.b64decode(raw) if isinstance(raw, str) else bytes(raw)
            if bool(getattr(part, "thought", False)):
                thought_only.append(b)
            else:
                non_thought.append(b)
    chosen = _pick_best_image_bytes(non_thought) or _pick_best_image_bytes(thought_only)
    return chosen, len(non_thought), len(thought_only)


def _extract_interaction_image(
    interaction: Any,
    local_client: genai.Client,
    is_vertex: bool,
    cfg: dict[str, str],
) -> bytes | None:
    """Extracts final generated image from Interaction response, skipping `thought` steps."""
    found: list[bytes] = []
    for step in getattr(interaction, "steps", None) or []:
        step_type = str(getattr(step, "type", "") or "").lower()
        if step_type == "thought":
            continue
        for part in getattr(step, "content", None) or []:
            if getattr(part, "type", None) == "image":
                if getattr(part, "data", None):
                    raw = part.data
                    found.append(base64.b64decode(raw) if isinstance(raw, str) else bytes(raw))
                elif getattr(part, "uri", None):
                    found.append(_download_uri_bytes(local_client, is_vertex, cfg, part.uri))
    out_img = getattr(interaction, "output_image", None)
    if out_img is not None:
        if getattr(out_img, "data", None):
            raw = out_img.data
            found.append(base64.b64decode(raw) if isinstance(raw, str) else bytes(raw))
        elif getattr(out_img, "uri", None):
            found.append(_download_uri_bytes(local_client, is_vertex, cfg, out_img.uri))
    return _pick_best_image_bytes(found)


def _infer_aspect_from_wh(width: int, height: int) -> str:
    if width <= 0 or height <= 0:
        return "16:9"
    target = width / float(height)
    candidates = [
        ("21:9", 21 / 9),
        ("16:9", 16 / 9),
        ("3:2", 3 / 2),
        ("4:3", 4 / 3),
        ("5:4", 5 / 4),
        ("1:1", 1.0),
        ("4:5", 4 / 5),
        ("3:4", 3 / 4),
        ("2:3", 2 / 3),
        ("9:16", 9 / 16),
    ]
    return min(candidates, key=lambda x: abs(x[1] - target))[0]


class GoogleEnterpriseConfig:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "auth_mode": (["auto", "vertex", "gemini_api"], {"default": "auto"}),
                "api_key": ("STRING", {"default": "", "multiline": False, "placeholder": "留空则读取 google_enterprise_config.json"}),
                "vertex_project": ("STRING", {"default": "", "multiline": False, "placeholder": "GCP Project ID (服务账号可自动读取)"}),
                "vertex_location": ("STRING", {"default": "global", "multiline": False, "placeholder": "global 或 us-central1"}),
                "service_account_json_path": ("STRING", {"default": "", "multiline": False, "placeholder": "服务账号 .json 路径 (可选)"}),
                "proxy_url": ("STRING", {"default": "auto", "multiline": False, "placeholder": "auto / none / http://127.0.0.1:7890"}),
                "base_url": ("STRING", {"default": "", "multiline": False, "placeholder": "可选自定义企业网关 Base URL"}),
            }
        }

    RETURN_TYPES = ("GOOGLE_ENT_CONFIG",)
    RETURN_NAMES = ("config_override",)
    FUNCTION = "make_config"
    CATEGORY = "Google Enterprise (Vertex AI & Gemini)"

    def make_config(self, **kwargs):
        return (kwargs,)


class GoogleEnterpriseImage:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "model": (
                    [
                        "gemini-nano-banana-2.1",
                        "gemini-3-pro-image",
                        "gemini-3.1-flash-lite-image",
                        "imagen-4.0-generate-001",
                        "imagen-3.0-generate-002",
                    ],
                    {"default": "gemini-nano-banana-2.1"},
                ),
                "prompt": ("STRING", {"default": "电影级实拍画面，柔和体积光，细腻光影质感，无黑边无文字", "multiline": True}),
                "aspect_ratio": (
                    ["auto_from_wh", "16:9", "9:16", "21:9", "1:1", "3:2", "2:3", "4:3", "3:4", "4:5", "5:4"],
                    {"default": "16:9"},
                ),
                "image_size": (["2K", "1K", "4K"], {"default": "2K"}),
                "width_hint": ("INT", {"default": 1344, "min": 256, "max": 16384, "step": 8}),
                "height_hint": ("INT", {"default": 768, "min": 256, "max": 16384, "step": 8}),
                "seed": ("INT", {"default": 0, "min": 0, "max": 2147483647}),
            },
            "optional": {
                "ref_image_1": ("IMAGE",),
                "ref_image_2": ("IMAGE",),
                "ref_image_3": ("IMAGE",),
                "ref_image_4": ("IMAGE",),
                "config_override": ("GOOGLE_ENT_CONFIG",),
                "batch_size": ("INT", {"default": 1, "min": 1, "max": 8, "step": 1}),
            },
        }

    RETURN_TYPES = ("IMAGE",)
    RETURN_NAMES = ("image",)
    FUNCTION = "generate_image"
    CATEGORY = "Google Enterprise (Vertex AI & Gemini)"

    def generate_image(
        self,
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
    ):
        cfg = _load_merged_config(config_override)
        if model.startswith("imagen-") and cfg.get("vertex_location", "global") == "global":
            cfg = dict(cfg, vertex_location="us-central1")

        client, is_vertex = _build_client(cfg, timeout_s=240.0)
        if aspect_ratio == "auto_from_wh":
            ar = _infer_aspect_from_wh(width_hint, height_hint)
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
                refs_bytes.append(_tensor_to_png_bytes(t))

        try:
            # Route 1: Vertex AI Imagen family
            if model.startswith("imagen-"):
                collected: list[bytes] = []
                remaining = count
                imagen_ar = _nearest_imagen_aspect(ar)
                if imagen_ar != ar:
                    _log.info("[GoogleEnterpriseImage] Imagen does not support %s, using nearest %s", ar, imagen_ar)
                while remaining > 0:
                    req_n = min(4, remaining)
                    res = _with_transient_retry(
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
                return (_stack_image_bytes(collected),)

            # Prepare Interactions API input items (used by Gemini API and Vertex AI Interactions)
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
                chosen = _extract_interaction_image(interaction, local_client, is_vertex, cfg)
                if chosen is not None:
                    w, h = _probe_image_wh(chosen)
                    _log.info(
                        "[GoogleEnterpriseImage] interactions.create model=%s target=%s@%s -> %dx%d",
                        model, ar, image_size, w, h,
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
                        parts.append(genai_types.Part.from_text(text=f"[Reference Image #{idx} / @image_{idx} / @图{idx}]:"))
                        parts.append(genai_types.Part.from_bytes(data=b, mime_type="image/png"))
                parts.append(genai_types.Part.from_text(text=prompt))

                candidates = VERTEX_IMAGE_FALLBACKS.get(model, [model])

                def _call_vertex_once(call_idx: int) -> bytes:
                    local_client, _ = _build_client(cfg, timeout_s=240.0) if count > 1 else (client, True)

                    # Try modern Interactions API first when supported (honors native 2K/4K response_format cleanly)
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
                                # 接口在该模型/区域不存在：本次运行期间不再尝试
                                _VERTEX_INTERACTIONS_IMAGE_OK[model] = False
                                _log.info(
                                    "[GoogleEnterpriseImage] Vertex Interactions API unavailable, use generate_content (%s): %s",
                                    model, _sanitize_err(i_exc),
                                )
                            elif "400" in err_l or "invalid" in err_l:
                                # 可能只是这次的参考图/提示词不被新接口接受：只本次改走传统接口
                                _log.info(
                                    "[GoogleEnterpriseImage] Vertex Interactions rejected this request, retry once via generate_content (%s): %s",
                                    model, _sanitize_err(i_exc),
                                )
                            elif _is_transient_err(i_exc, elapsed_i):
                                _log.warning(
                                    "[GoogleEnterpriseImage] Vertex Interactions transient error, retry via generate_content (%s): %s",
                                    model, _sanitize_err(i_exc),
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
                                resp = _with_transient_retry(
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
                                if modalities == ["IMAGE"] and ("modalit" in err_s or "400" in err_s or "invalid" in err_s):
                                    continue
                                if "404" in err_s or "not found" in err_s:
                                    break
                                raise
                        if resp is not None:
                            break

                    if resp is None:
                        raise last_exc or RuntimeError("Vertex AI 未找到对应生图模型")

                    chosen, n_final, n_thought = _extract_generate_content_image(resp)
                    if chosen is not None:
                        w, h = _probe_image_wh(chosen)
                        _log.info(
                            "[GoogleEnterpriseImage] generate_content model=%s target=%s@%s -> %dx%d (non_thought=%d, thought=%d)",
                            used_cand, ar, image_size, w, h, n_final, n_thought,
                        )
                        return chosen
                    raise RuntimeError("Vertex AI 响应中未包含图像数据，请检查提示词或配额。")

                if count == 1:
                    return (_stack_image_bytes([_call_vertex_once(0)]),)
                with ThreadPoolExecutor(max_workers=min(4, count)) as pool:
                    out_list = list(pool.map(_call_vertex_once, range(count)))
                return (_stack_image_bytes(out_list),)

            # Route 3: Gemini API Interactions API (Current SDK >= 3.5)
            def _call_mldev_once(call_idx: int) -> bytes:
                local_client, _ = _build_client(cfg, timeout_s=240.0) if count > 1 else (client, False)
                return _with_transient_retry(
                    lambda: _call_interaction_image_once(call_idx, local_client),
                    label=f"interactions {model}",
                )

            if count == 1:
                return (_stack_image_bytes([_call_mldev_once(0)]),)
            with ThreadPoolExecutor(max_workers=min(4, count)) as pool:
                out_list = list(pool.map(_call_mldev_once, range(count)))
            return (_stack_image_bytes(out_list),)
        except Exception as exc:
            raise RuntimeError(f"Google 企业 API 生图失败：{_sanitize_err(exc)}") from None


class GoogleEnterpriseVideo:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "model": (
                    [
                        "veo-3.1-generate-001",
                        "veo-3.1-fast-generate-001",
                        "veo-2.0-generate-001",
                        "gemini-omni-1.2-flash",
                    ],
                    {"default": "veo-3.1-generate-001"},
                ),
                "prompt": ("STRING", {"default": "电影感镜头推进，自然光影流转，环境立体声自然真实", "multiline": True}),
                "aspect_ratio": (["auto_from_wh", "16:9", "9:16"], {"default": "16:9"}),
                "duration_seconds": ("INT", {"default": 6, "min": 3, "max": 15, "step": 1}),
                "resolution": (["360p", "720p", "1080p", "4k"], {"default": "720p"}),
                "generate_audio": ("BOOLEAN", {"default": True}),
                "width_hint": ("INT", {"default": 1280, "min": 256, "max": 16384, "step": 8}),
                "height_hint": ("INT", {"default": 720, "min": 256, "max": 16384, "step": 8}),
                "seed": ("INT", {"default": 0, "min": 0, "max": 2147483647}),
            },
            "optional": {
                "first_frame": ("IMAGE",),
                "last_frame": ("IMAGE",),
                "ref_image_1": ("IMAGE",),
                "config_override": ("GOOGLE_ENT_CONFIG",),
                "ref_image_2": ("IMAGE",),
            },
        }

    RETURN_TYPES = ("VIDEO",)
    RETURN_NAMES = ("video",)
    FUNCTION = "generate_video"
    CATEGORY = "Google Enterprise (Vertex AI & Gemini)"

    def generate_video(
        self,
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
    ):
        cfg = _load_merged_config(config_override)
        if model.startswith("veo-") and cfg.get("vertex_location", "global") == "global":
            cfg = dict(cfg, vertex_location="us-central1")

        client, is_vertex = _build_client(cfg, timeout_s=1200.0)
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
                        image_bytes=_tensor_to_png_bytes(first_frame),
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
                        image_bytes=_tensor_to_png_bytes(last_frame),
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
                    v_bytes = _download_uri_bytes(client, is_vertex, cfg, vid_obj, timeout_s=600.0)
                    mp4_path.write_bytes(v_bytes)
                else:
                    raise RuntimeError("Veo 视频对象缺少 video_bytes 或可下载 URI。")

                return (InputImpl.VideoFromFile(str(mp4_path)),)

            # Route 2: Gemini Omni 1.2 Flash via Interactions API (works on both Vertex AI & Gemini API)
            input_parts: list[Any] = []

            def _inline_image_part(t: torch.Tensor) -> dict[str, str]:
                b64 = base64.b64encode(_tensor_to_png_bytes(t)).decode("ascii")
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
                prompt_txt = f"{prompt_txt}{sep} Use the first image as the starting frame and the second image as the final frame."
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
                return (InputImpl.VideoFromFile(str(mp4_path)),)

            vid_uri = getattr(out_vid, "uri", None) if out_vid else None
            if not vid_uri:
                for step in getattr(interaction, "steps", None) or []:
                    if str(getattr(step, "type", "") or "").lower() == "thought":
                        continue
                    for part in getattr(step, "content", None) or []:
                        if getattr(part, "type", None) == "video":
                            if getattr(part, "data", None):
                                raw_d = part.data
                                v_bytes = base64.b64decode(raw_d) if isinstance(raw_d, str) else bytes(raw_d)
                                mp4_path.write_bytes(v_bytes)
                                return (InputImpl.VideoFromFile(str(mp4_path)),)
                            if getattr(part, "uri", None):
                                vid_uri = part.uri
                                break
            if not vid_uri:
                raise RuntimeError("Gemini Omni 1.2 Flash 未返回视频数据，请检查提示词或区域配额限制。")
            v_bytes = _download_uri_bytes(client, is_vertex, cfg, vid_uri, timeout_s=600.0)
            mp4_path.write_bytes(v_bytes)
            return (InputImpl.VideoFromFile(str(mp4_path)),)
        except Exception as exc:
            raise RuntimeError(f"Google 企业 API 生视频失败：{_sanitize_err(exc)}") from None


NODE_CLASS_MAPPINGS = {
    "GoogleEnterpriseConfig": GoogleEnterpriseConfig,
    "GoogleEnterpriseImage": GoogleEnterpriseImage,
    "GoogleEnterpriseVideo": GoogleEnterpriseVideo,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "GoogleEnterpriseConfig": "🔑 Google 企业 API 凭证配置 (Vertex/Gemini)",
    "GoogleEnterpriseImage": "🎨 Google 企业 API 生图/改图 (Nano Banana / Imagen)",
    "GoogleEnterpriseVideo": "🎬 Google 企业 API 生视频 (Veo 3.1 / Omni Flash)",
}
