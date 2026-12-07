from __future__ import annotations

import logging

from comfy_api.latest import ComfyExtension, io

_log = logging.getLogger(__name__)

WEB_DIRECTORY = "./web"

try:
    from .workflow_sync import sync_preset_workflows

    sync_preset_workflows()
except Exception as exc:
    _log.warning("[DirectorStudio] Preset workflow sync skipped: %s", exc)

try:
    from . import api_routes as _api_routes  # noqa: F401
except Exception as exc:
    _log.warning("[DirectorStudio] API routes registration skipped: %s", exc)


class DirectorStudioExtension(ComfyExtension):
    async def get_node_list(self) -> list[type[io.ComfyNode]]:
        return []


async def comfy_entrypoint() -> DirectorStudioExtension:
    return DirectorStudioExtension()


__all__ = ["WEB_DIRECTORY", "comfy_entrypoint"]
