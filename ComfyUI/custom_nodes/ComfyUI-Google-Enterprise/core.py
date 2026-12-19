"""
Shared core utilities for ComfyUI-Google-Enterprise.

Provides credential/proxy loading, google-genai client creation (Vertex AI SA,
Vertex Express AQ. key, Gemini Developer AIza key, ADC), transient retries,
media upload/download, image/RGBA tensor conversions, and response extractors.
"""

from __future__ import annotations

import base64
import io
import json
import logging
import math
import os
import re
import shutil
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

try:
    import httpx
except ImportError:  # pragma: no cover
    import httpx2 as httpx  # type: ignore[no-redef]

import numpy as np
import torch
from PIL import Image

from comfy_api.latest import io as IO
from google import genai

try:
    import folder_paths
except Exception:  # pragma: no cover
    folder_paths = None

try:
    from google.oauth2 import service_account as google_service_account
    import google.auth as google_auth
    import google.auth.transport.requests as google_auth_requests
except Exception:  # pragma: no cover
    google_service_account = None
    google_auth = None
    google_auth_requests = None


_log = logging.getLogger(__name__)

CATEGORY_ROOT: str = "Google Enterprise (Vertex AI & Gemini)"
GOOGLE_ENT_CONFIG_TYPE = IO.Custom("GOOGLE_ENT_CONFIG")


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


ROOT_CONFIG_PATH: Path = _default_root_config_path()

_TRANSIENT_ERR_KEYS = (
    "499",
    "cancelled",
    "canceled",
    "500 internal",
    "internal error",
    "503",
    "unavailable",
    "overloaded",
    "resource_exhausted",
    "429",
    "connection reset",
    "connecterror",
    "connection refused",
    "remoteprotocolerror",
    "server disconnected",
    "eof occurred",
)
# 超时类错误：只有「几秒内就失败」（代理/握手抖动）才值得重试；
# 已经等满 240 秒的读超时不再重试，避免卡片转圈十几分钟。
_TIMEOUT_ERR_KEYS = ("timed out", "timeout", "deadline", "504")
_FAST_FAIL_SECONDS = 60.0

_IMAGEN_ASPECTS = ("1:1", "3:4", "4:3", "9:16", "16:9")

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

# Max payload size (bytes) eligible for inline base64 fallback when Files API upload fails
_MAX_INLINE_FALLBACK_BYTES = 15 * 1024 * 1024


def _get_field(obj: Any, name: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def sanitize_err(err: Any) -> str:
    """Redact Google API keys, OAuth tokens, and service-account private keys from error text."""
    s = str(err)
    s = re.sub(r"AIza[0-9A-Za-z_\-]{16,}", "AIza***REDACTED***", s)
    s = re.sub(r"AQ\.[0-9A-Za-z._\-]{16,}", "AQ.***REDACTED***", s)
    s = re.sub(r"ya29\.[0-9A-Za-z._\-]+", "ya29.***REDACTED***", s)
    s = re.sub(r"(Bearer\s+)[A-Za-z0-9._\-]{16,}", r"\1***REDACTED***", s, flags=re.IGNORECASE)
    s = re.sub(
        r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----",
        "***PRIVATE_KEY_REDACTED***",
        s,
    )
    s = re.sub(r'("private_key"\s*:\s*")[^"]*(")', r"\1***REDACTED***\2", s)
    return s


def is_timeout_err(exc: Any) -> bool:
    s = str(exc).lower()
    return any(k in s for k in _TIMEOUT_ERR_KEYS)


def is_transient_err(exc: Any, elapsed: float | None = None) -> bool:
    s = str(exc).lower()
    if any(k in s for k in _TRANSIENT_ERR_KEYS):
        return True
    if is_timeout_err(exc):
        return elapsed is not None and elapsed < _FAST_FAIL_SECONDS
    return False


def with_transient_retry(fn, label: str = "", attempts: int = 3, base_delay: float = 3.0):
    """Retry Google API calls on transient errors (499 CANCELLED / 503 / 429 / quick connection drops)."""
    last_exc: Exception | None = None
    for i in range(attempts):
        t0 = time.monotonic()
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            elapsed = time.monotonic() - t0
            if i >= attempts - 1 or not is_transient_err(exc, elapsed):
                raise
            delay = base_delay * (2 ** i)
            _log.warning(
                "[GoogleEnterprise] %s transient error after %.0fs (attempt %d/%d), retry in %.0fs: %s",
                label,
                elapsed,
                i + 1,
                attempts,
                delay,
                sanitize_err(exc),
            )
            time.sleep(delay)
    if last_exc:
        raise last_exc
    return None


def nearest_imagen_aspect(ar: str) -> str:
    """Imagen 3/4 only accept 1:1 / 3:4 / 4:3 / 9:16 / 16:9; map anything else to the closest one."""
    if ar in _IMAGEN_ASPECTS:
        return ar
    try:
        a, b = (float(x) for x in str(ar).split(":"))
        target = math.log(a / b)
    except Exception:
        return "16:9"

    def _dist(cand: str) -> float:
        ca, cb = (float(x) for x in cand.split(":"))
        return abs(math.log(ca / cb) - target)

    return min(_IMAGEN_ASPECTS, key=_dist)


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


def resolve_proxy(cfg: dict[str, str]) -> str:
    proxy_setting = str(cfg.get("proxy_url", "auto") or "auto").strip()
    if proxy_setting.lower() in ("none", "off", "false", "direct"):
        return ""
    if proxy_setting.lower() == "auto" or proxy_setting == "":
        return _detect_system_http_proxy()
    return proxy_setting


def load_merged_config(override: dict[str, Any] | None = None) -> dict[str, str]:
    cfg: dict[str, str] = {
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
                fixed_txt = re.sub(r'\\(?![/\\"bfnrtu])', r"\\\\", raw_txt)
                disk_cfg = json.loads(fixed_txt)
            if isinstance(disk_cfg, dict):
                for k in cfg:
                    if disk_cfg.get(k) is not None and str(disk_cfg.get(k)).strip() != "":
                        cfg[k] = str(disk_cfg[k]).strip()
        except Exception as exc:
            raise RuntimeError(f"读取 {ROOT_CONFIG_PATH} 失败，请检查 JSON 格式：{sanitize_err(exc)}") from None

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
    try:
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
    except FileNotFoundError:
        raise
    except Exception as exc:
        raise RuntimeError(f"加载服务账号凭证失败：{sanitize_err(exc)}") from None


def build_client(
    cfg: dict[str, str],
    timeout_s: float = 300.0,
    api_version: str | None = None,
) -> tuple[genai.Client, bool]:
    """Build a google-genai Client. Returns (client, is_vertex)."""
    proxy = resolve_proxy(cfg)
    client_args: dict[str, Any] = {"timeout": float(timeout_s)}
    if proxy:
        client_args["proxy"] = proxy

    def _make_http_opts(is_vertex: bool) -> dict[str, Any]:
        opts: dict[str, Any] = {
            "timeout": int(timeout_s * 1000),
            "client_args": dict(client_args),
        }
        if api_version and str(api_version).strip():
            ver = str(api_version).strip()
            # Vertex AI endpoints serve v1beta1 (not v1beta, which 404s on Vertex)
            if is_vertex and ver == "v1beta":
                ver = "v1beta1"
            opts["api_version"] = ver
        if cfg.get("base_url"):
            opts["base_url"] = cfg["base_url"].rstrip("/")
        return opts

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
                http_options=_make_http_opts(True),
            ),
            True,
        )

    # 2. Vertex AI Express / Enterprise API Key (AQ.xxx or forced vertex mode)
    if api_key and (mode in ("vertex", "vertex_key") or (mode == "auto" and api_key.startswith("AQ."))):
        return genai.Client(vertexai=True, api_key=api_key, http_options=_make_http_opts(True)), True

    # 3. Gemini API Key / Enterprise Gateway
    if api_key:
        return genai.Client(api_key=api_key, http_options=_make_http_opts(False)), False

    # 4. ADC fallback if vertex_project is set
    if mode != "gemini_api" and cfg.get("vertex_project"):
        return (
            genai.Client(
                vertexai=True,
                project=cfg["vertex_project"],
                location=loc,
                http_options=_make_http_opts(True),
            ),
            True,
        )

    raise RuntimeError(
        f"未检测到谷歌企业 API 凭证！请打开 {ROOT_CONFIG_PATH} 填入 "
        "service_account_json_path（服务账号 JSON 路径）或 api_key（AQ. / AIza 开头），或连接 GoogleEnterpriseConfig 节点。"
    )


def download_uri_bytes(
    client: genai.Client,
    is_vertex: bool,
    cfg: dict[str, str],
    file_or_uri: Any,
    timeout_s: float = 300.0,
) -> bytes:
    """Download generated media safely across both Gemini Developer API and Vertex AI."""
    raw_uri = (
        _get_field(file_or_uri, "uri", None)
        or _get_field(file_or_uri, "gcs_uri", None)
        or (file_or_uri if isinstance(file_or_uri, str) else "")
    )
    raw_uri = str(raw_uri or "").strip()

    if not is_vertex:
        try:
            data = client.files.download(file=file_or_uri)
            if data:
                return bytes(data)
        except Exception as exc:
            if not raw_uri.startswith(("https://", "http://")):
                raise
            _log.warning(
                "[GoogleEnterprise] client.files.download fallback to direct HTTP GET: %s",
                sanitize_err(exc),
            )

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
        raise RuntimeError(f"无法直接下载非 HTTP/GCS 资源：{raw_uri}")

    headers: dict[str, str] = {}
    sa_input = cfg.get("service_account_json_path", "").strip()
    api_key = cfg.get("api_key", "").strip()
    proxy = resolve_proxy(cfg)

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
    elif is_vertex and google_auth is not None and google_auth_requests is not None:
        try:
            adc_creds, _ = google_auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
            if proxy:
                import requests as std_requests

                sess = std_requests.Session()
                sess.proxies = {"http": proxy, "https": proxy}
                adc_creds.refresh(google_auth_requests.Request(session=sess))
            else:
                adc_creds.refresh(google_auth_requests.Request())
            if adc_creds.token:
                headers["Authorization"] = f"Bearer {adc_creds.token}"
        except Exception:
            pass

    client_kwargs: dict[str, Any] = {"timeout": timeout_s, "follow_redirects": True}
    if proxy:
        client_kwargs["proxy"] = proxy
    with httpx.Client(**client_kwargs) as hc:
        resp = hc.get(fetch_url, headers=headers)
        resp.raise_for_status()
        return resp.content


def tensor_to_png_bytes(img_tensor: torch.Tensor, keep_alpha: bool = False) -> bytes:
    """Convert a ComfyUI IMAGE/MASK tensor to PNG bytes, optionally preserving alpha."""
    t = img_tensor
    if t.ndim == 4:
        t = t[0]
    arr = np.clip(t.detach().cpu().numpy() * 255.0, 0, 255).astype(np.uint8)
    if arr.ndim == 2:
        pil_img = Image.fromarray(arr, mode="L")
    elif arr.ndim == 3 and arr.shape[2] == 4:
        if keep_alpha:
            pil_img = Image.fromarray(arr, mode="RGBA")
        else:
            pil_img = Image.fromarray(arr[:, :, :3], mode="RGB")
    elif arr.ndim == 3 and arr.shape[2] == 3:
        pil_img = Image.fromarray(arr, mode="RGB")
    elif arr.ndim == 3 and arr.shape[2] == 1:
        pil_img = Image.fromarray(arr[:, :, 0], mode="L")
    else:
        pil_img = Image.fromarray(arr)
    buf = io.BytesIO()
    pil_img.save(buf, format="PNG")
    return buf.getvalue()


def _pil_has_alpha(pil_img: Image.Image) -> bool:
    if pil_img.mode in ("RGBA", "LA", "PA", "RGBa", "La"):
        return True
    return "transparency" in pil_img.info


def bytes_to_comfy_tensor(
    img_bytes: bytes,
    target_hw: tuple[int, int] | None = None,
    keep_alpha: bool = False,
) -> torch.Tensor:
    """Decode image bytes into a ComfyUI float32 tensor: (1, H, W, 4) if keep_alpha & alpha present, else (1, H, W, 3)."""
    with Image.open(io.BytesIO(img_bytes)) as opened:
        if keep_alpha and _pil_has_alpha(opened):
            pil_img = opened.convert("RGBA")
        else:
            pil_img = opened.convert("RGB")
    if target_hw is not None and (pil_img.height, pil_img.width) != target_hw:
        pil_img = pil_img.resize((target_hw[1], target_hw[0]), Image.Resampling.LANCZOS)
    arr = np.array(pil_img).astype(np.float32) / 255.0
    return torch.from_numpy(arr).unsqueeze(0)


def stack_image_bytes(images_bytes: list[bytes], keep_alpha: bool = False) -> torch.Tensor:
    """Stack image bytes into a ComfyUI batch tensor, padding RGB->RGBA when mixed channels occur."""
    if not images_bytes:
        raise RuntimeError("未获取到任何生成的图像字节数据。")
    first = bytes_to_comfy_tensor(images_bytes[0], keep_alpha=keep_alpha)
    if len(images_bytes) == 1:
        return first
    target_hw = (int(first.shape[1]), int(first.shape[2]))
    tensors = [first] + [
        bytes_to_comfy_tensor(b, target_hw=target_hw, keep_alpha=keep_alpha)
        for b in images_bytes[1:]
    ]
    if any(t.shape[-1] == 4 for t in tensors):
        padded: list[torch.Tensor] = []
        for t in tensors:
            if t.shape[-1] == 3:
                alpha = torch.ones((*t.shape[:-1], 1), dtype=t.dtype, device=t.device)
                padded.append(torch.cat([t, alpha], dim=-1))
            else:
                padded.append(t)
        tensors = padded
    return torch.cat(tensors, dim=0)


def probe_image_wh(img_bytes: bytes) -> tuple[int, int]:
    try:
        with Image.open(io.BytesIO(img_bytes)) as im:
            return int(im.width), int(im.height)
    except Exception:
        return (0, 0)


def pick_best_image_bytes(candidates_bytes: list[bytes]) -> bytes | None:
    if not candidates_bytes:
        return None
    if len(candidates_bytes) == 1:
        return candidates_bytes[0]
    best_idx = 0
    best_area = -1
    for idx, b in enumerate(candidates_bytes):
        w, h = probe_image_wh(b)
        area = w * h
        # Prefer higher pixel count; on equal resolution prefer the latest (final) output part
        if area >= best_area:
            best_area = area
            best_idx = idx
    return candidates_bytes[best_idx]


def _decode_raw_media_bytes(raw: Any) -> bytes:
    if isinstance(raw, (bytes, bytearray, memoryview)):
        return bytes(raw)
    if isinstance(raw, str):
        stripped = raw.lstrip()
        if stripped.startswith(("<svg", "<?xml")):
            return raw.encode("utf-8")
        try:
            return base64.b64decode(raw)
        except Exception:
            return raw.encode("utf-8")
    return bytes(raw)


def _guess_image_mime(data: bytes) -> str:
    head = data.lstrip()[:16]
    if head.startswith((b"<svg", b"<?xml")):
        return "image/svg+xml"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return "image/png"


def _active_interaction_steps(interaction: Any) -> list[Any]:
    """Return interaction steps belonging to the latest turn (after any trailing user_input)."""
    steps = _get_field(interaction, "steps", None) or []
    if not isinstance(steps, (list, tuple)):
        return []
    last_user_idx = -1
    for idx, step in enumerate(steps):
        if str(_get_field(step, "type", "") or "").lower() == "user_input":
            last_user_idx = idx
    if last_user_idx >= 0:
        return list(steps[last_user_idx + 1 :])
    return list(steps)


def _extract_image_part(
    part: Any,
    client: genai.Client,
    is_vertex: bool,
    cfg: dict[str, str],
) -> tuple[bytes, str] | None:
    mime = str(_get_field(part, "mime_type", "") or "").strip()
    raw_data = _get_field(part, "data", None)
    uri = _get_field(part, "uri", None)
    if raw_data:
        b = _decode_raw_media_bytes(raw_data)
        return (b, mime or _guess_image_mime(b))
    if uri:
        b = download_uri_bytes(client, is_vertex, cfg, uri)
        return (b, mime or _guess_image_mime(b))
    return None


def extract_interaction_images(
    interaction: Any,
    client: genai.Client,
    is_vertex: bool,
    cfg: dict[str, str],
) -> list[tuple[bytes, str]]:
    """Extract generated [(raw_bytes, mime_type), ...] from an Interaction, skipping thought steps."""
    found: list[tuple[bytes, str]] = []
    for step in _active_interaction_steps(interaction):
        step_type = str(_get_field(step, "type", "") or "").lower()
        if step_type in ("thought", "user_input", "system_input"):
            continue
        for part in _get_field(step, "content", None) or []:
            if str(_get_field(part, "type", "") or "").lower() == "image":
                extracted = _extract_image_part(part, client, is_vertex, cfg)
                if extracted is not None:
                    found.append(extracted)

    if not found:
        for item in _get_field(interaction, "outputs", None) or []:
            if str(_get_field(item, "type", "") or "").lower() == "image":
                extracted = _extract_image_part(item, client, is_vertex, cfg)
                if extracted is not None:
                    found.append(extracted)

    if not found:
        out_img = _get_field(interaction, "output_image", None)
        if out_img is not None:
            extracted = _extract_image_part(out_img, client, is_vertex, cfg)
            if extracted is not None:
                found.append(extracted)

    return found


def extract_interaction_text(interaction: Any) -> str:
    """Extract non-thought model output text from an Interaction response."""
    texts: list[str] = []
    for step in _active_interaction_steps(interaction):
        step_type = str(_get_field(step, "type", "") or "").lower()
        if step_type in ("thought", "user_input", "system_input"):
            continue
        for part in _get_field(step, "content", None) or []:
            if str(_get_field(part, "type", "") or "").lower() == "text":
                t = _get_field(part, "text", None)
                if isinstance(t, str) and t.strip():
                    texts.append(t.strip())
    if texts:
        return "\n".join(texts)

    for item in _get_field(interaction, "outputs", None) or []:
        if str(_get_field(item, "type", "") or "").lower() == "text":
            t = _get_field(item, "text", None)
            if isinstance(t, str) and t.strip():
                texts.append(t.strip())
    if texts:
        return "\n".join(texts)

    out_text = _get_field(interaction, "output_text", None)
    return str(out_text).strip() if isinstance(out_text, str) else ""


def extract_generate_content_images(resp: Any) -> tuple[list[tuple[bytes, str]], str]:
    """Extract non-thought [(bytes, mime_type), ...] and joined text from GenerateContentResponse.

    Falls back to thought images only when no non-thought images are present.
    """
    non_thought: list[tuple[bytes, str]] = []
    thought_only: list[tuple[bytes, str]] = []
    texts: list[str] = []

    candidates = _get_field(resp, "candidates", None) or []
    for cand in candidates:
        content = _get_field(cand, "content", None)
        for part in _get_field(content, "parts", None) or []:
            is_thought = bool(_get_field(part, "thought", False))
            inline = _get_field(part, "inline_data", None) or _get_field(part, "inlineData", None)
            if inline is not None and _get_field(inline, "data", None):
                b = _decode_raw_media_bytes(_get_field(inline, "data"))
                mime = str(_get_field(inline, "mime_type", "") or _get_field(inline, "mimeType", "") or "").strip()
                pair = (b, mime or _guess_image_mime(b))
                if is_thought:
                    thought_only.append(pair)
                else:
                    non_thought.append(pair)
            txt = _get_field(part, "text", None)
            if isinstance(txt, str) and txt.strip() and not is_thought:
                texts.append(txt.strip())

    images = non_thought if non_thought else thought_only
    joined_text = "\n".join(texts)
    if not joined_text and not candidates:
        raw_t = _get_field(resp, "text", None)
        if isinstance(raw_t, str):
            joined_text = raw_t.strip()
    return images, joined_text


def infer_aspect_from_wh(width: int, height: int) -> str:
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


def _file_state_name(file_obj: Any) -> str:
    st = _get_field(file_obj, "state", None)
    if st is None:
        return "ACTIVE"
    name = getattr(st, "name", None)
    s = str(name if name is not None else st).upper()
    if "." in s:
        s = s.rsplit(".", 1)[-1]
    return s


def upload_media_file(
    client: genai.Client,
    is_vertex: bool,
    data_bytes: bytes,
    mime_type: str,
    suffix: str = ".mp4",
    cleanup_paths: list[str] | None = None,
) -> dict[str, str]:
    """Upload media via Gemini Files API (polling until ACTIVE) or return inline base64 on Vertex/fallback."""
    inline_payload = {
        "data": base64.b64encode(data_bytes).decode("ascii"),
        "mime_type": mime_type,
    }
    if is_vertex:
        return inline_payload

    temp_dir: str | None = None
    if folder_paths is not None:
        try:
            temp_dir = folder_paths.get_temp_directory()
            os.makedirs(temp_dir, exist_ok=True)
        except Exception:
            temp_dir = None

    tmp_path = ""
    try:
        fd, tmp_path = tempfile.mkstemp(prefix="google_ent_upload_", suffix=suffix, dir=temp_dir)
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(data_bytes)
        except Exception:
            try:
                os.close(fd)
            except Exception:
                pass
            raise

        def _do_upload():
            try:
                return client.files.upload(file=tmp_path, config={"mime_type": mime_type})
            except TypeError:
                return client.files.upload(file=tmp_path)

        try:
            uploaded = with_transient_retry(_do_upload, label=f"files.upload {suffix}")
        except Exception as upload_exc:
            if len(data_bytes) <= _MAX_INLINE_FALLBACK_BYTES:
                _log.warning(
                    "[GoogleEnterprise] Files API upload failed (%d bytes), falling back to inline base64: %s",
                    len(data_bytes),
                    sanitize_err(upload_exc),
                )
                return inline_payload
            raise

        file_name = _get_field(uploaded, "name", None)
        state = _file_state_name(uploaded)
        deadline = time.monotonic() + 300.0
        while state == "PROCESSING":
            if time.monotonic() > deadline:
                raise RuntimeError("Gemini Files API 等待上传媒体文件处理超时。")
            time.sleep(2.0)
            if not file_name:
                break
            uploaded = with_transient_retry(
                lambda: client.files.get(name=file_name),
                label=f"files.get {file_name}",
            )
            state = _file_state_name(uploaded)

        if state == "FAILED":
            err_detail = _get_field(uploaded, "error", None) or "FAILED"
            raise RuntimeError(f"Gemini Files API 媒体处理失败：{sanitize_err(err_detail)}")

        uri = _get_field(uploaded, "uri", None)
        if not uri:
            if len(data_bytes) <= _MAX_INLINE_FALLBACK_BYTES:
                return inline_payload
            raise RuntimeError("Gemini Files API 上传成功但未返回有效 URI。")

        resolved_mime = str(_get_field(uploaded, "mime_type", None) or mime_type)
        return {"uri": str(uri), "mime_type": resolved_mime}
    finally:
        if tmp_path:
            try:
                os.unlink(tmp_path)
            except OSError:
                if cleanup_paths is not None:
                    cleanup_paths.append(tmp_path)


def find_ffmpeg_exe() -> str | None:
    """Locate an ffmpeg binary from system PATH or imageio_ffmpeg."""
    found = shutil.which("ffmpeg")
    if found and os.path.isfile(found):
        return found
    try:
        import imageio_ffmpeg

        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and os.path.isfile(exe):
            return str(exe)
    except Exception:
        pass
    return None
