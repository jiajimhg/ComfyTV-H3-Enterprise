"""
ComfyUI-Google-Enterprise
Official google-genai >= 3.8.0 ComfyUI V3 extension for Google Cloud Vertex AI
(Enterprise) & Gemini Developer API:
- Legacy-compatible V3 nodes:
  - GoogleEnterpriseConfig
  - GoogleEnterpriseImage
  - GoogleEnterpriseVideo
- Dynamic V3 Nano Banana 3 suite:
  - GoogleEnterpriseNanoBanana3
  - GoogleEnterpriseNanoBanana3Upscale
  - GoogleEnterpriseNanoBanana3SVG
- Dynamic V3 Gemini Omni 1.2 Flash video suite:
  - GoogleEnterpriseOmniVideo
"""

from __future__ import annotations

from typing_extensions import override

from comfy_api.latest import ComfyExtension, io as IO

from .legacy_nodes import LEGACY_NODES
from .node_nano_banana3 import NANO_BANANA_3_NODES
from .node_omni_video import OMNI_VIDEO_NODES


class GoogleEnterpriseExtension(ComfyExtension):
    @override
    async def get_node_list(self) -> list[type[IO.ComfyNode]]:
        return [
            *LEGACY_NODES,
            *NANO_BANANA_3_NODES,
            *OMNI_VIDEO_NODES,
        ]


async def comfy_entrypoint() -> ComfyExtension:
    return GoogleEnterpriseExtension()
