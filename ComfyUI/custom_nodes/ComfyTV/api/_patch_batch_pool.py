from __future__ import annotations

import json
from typing import Any, Optional

from aiohttp import web

from .. import db
from ..db import Output
from ..storage.outputs import _output_to_dict
from ._common import routes


def _update_output_batch_pool(
    output_id: int,
    payload_json_obj: Any,
    picked_index: Optional[int] = None,
) -> Optional[dict]:
    with db.get_session() as s:
        out = s.get(Output, int(output_id))
        if out is None:
            return None
        out.payload_json = json.dumps(payload_json_obj) if payload_json_obj is not None else None
        if picked_index is not None:
            out.picked_index = int(picked_index)
        s.commit()
        return _output_to_dict(out)


@routes.post("/comfytv/outputs/{oid}/batch_pool")
async def patch_output_batch_pool(request: web.Request) -> web.Response:
    try:
        oid = int(request.match_info["oid"])
    except ValueError:
        return web.json_response({"error": "invalid output id"}, status=400)
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"error": "invalid JSON body"}, status=400)

    pool_raw = body.get("payload_json")
    picked = body.get("picked_index")
    if isinstance(pool_raw, str):
        try:
            pool_obj = json.loads(pool_raw) if pool_raw.strip() else {"images": []}
        except Exception:
            return web.json_response({"error": "invalid payload_json"}, status=400)
    elif isinstance(pool_raw, dict):
        pool_obj = pool_raw
    else:
        pool_obj = {"images": []}

    picked_int = int(picked) if isinstance(picked, (int, float)) else None
    row = _update_output_batch_pool(oid, pool_obj, picked_index=picked_int)
    if row is None:
        return web.json_response({"error": "output not found"}, status=404)
    return web.json_response({"output": row})
