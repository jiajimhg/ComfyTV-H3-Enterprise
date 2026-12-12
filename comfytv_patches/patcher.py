"""
ComfyTV 模块化可开关源码补丁引擎（comfytv_patches/patcher.py）

架构原则：
1. ComfyUI/custom_nodes/ComfyTV 始终先重置/同步为原作者 jtydhr88/ComfyTV 纯净原版；
2. 读取 comfytv_patches/config.json 中的布尔开关，依次执行对应补丁；
3. 每个补丁采用「独立 payload 新文件 + 极薄锚点钩子」与原子事务回滚：
   - 任何单处锚点因原作者重构未命中时，自动完整回滚该单个补丁并清晰报告原因；
   - 绝不破坏原版 ComfyTV 或另一个补丁的可用性；
4. 记录写入结果到 comfytv_patches/state.json，供独立插件「导演工作台 -> ⚙️ 外观与补丁」展示。
"""

from __future__ import annotations

import json
import shutil
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

PATCHES_DIR = Path(__file__).resolve().parent
ROOT_DIR = PATCHES_DIR.parent
COMFYTV_DIR = ROOT_DIR / "ComfyUI" / "custom_nodes" / "ComfyTV"
CONFIG_PATH = PATCHES_DIR / "config.json"
STATE_PATH = PATCHES_DIR / "state.json"
PAYLOADS_DIR = PATCHES_DIR / "payloads"

DEFAULT_CONFIG: dict[str, bool] = {
    "append_pool": True,
    "adaptive_768p": True,
}


class PatchAnchorError(Exception):
    pass


@dataclass(frozen=True)
class AnchorEdit:
    rel_path: str
    desc: str
    marker: str
    old: str
    new: str


@dataclass(frozen=True)
class PatchSpec:
    patch_id: str
    title: str
    touches_frontend: bool
    payload_files: tuple[str, ...]
    edits: tuple[AnchorEdit, ...]


# =============================================================================
# 补丁 ①：append_pool —— ImageStage & VideoStage 单卡追加攒图 / 攒片池
# =============================================================================
PATCH_APPEND_POOL = PatchSpec(
    patch_id="append_pool",
    title="单卡内置追加攒图 / 攒片池 (ImageStage & VideoStage)",
    touches_frontend=True,
    payload_files=(
        "api/_patch_batch_pool.py",
        "src/v2/_patch_append_pool.ts",
    ),
    edits=(
        # 1. Backend route hook (1 line in api/__init__.py)
        AnchorEdit(
            rel_path="api/__init__.py",
            desc="register batch_pool API route",
            marker="_patch_batch_pool",
            old="from . import view_patch  # noqa: F401",
            new="from . import view_patch  # noqa: F401\nfrom . import _patch_batch_pool  # noqa: F401",
        ),
        # 2. stageStore.ts: accumulate pool on execute + expose set/clear helpers + 48-item cap
        AnchorEdit(
            rel_path="src/stores/stageStore.ts",
            desc="stageStore accumulate pool on applyExecutedPayload",
            marker="isAccumulatingImageStage",
            old=(
                "    if (payload == null) return\n"
                "    const s = typeof payload === 'string' ? payload : String(payload)\n"
                "    state.output = s\n"
                "    while (state.outputs.length < 1) state.outputs.push(null)\n"
                "    state.outputs[0] = s\n"
                "    if (state.outputType === 'COMFYTV_VIDEO' && !isPoolPickerKind(state.kind)\n"
                "        && state.variant !== 'loader'\n"
                "        && !state.inputs.some((i) => i.content === s)) {\n"
                "      void autoProxyOutput(s)\n"
                "    }\n"
                "    if (picked !== undefined && picked !== null) {\n"
                "      const p = typeof picked === 'string' ? picked : String(picked)\n"
                "      while (state.outputs.length < 2) state.outputs.push(null)\n"
                "      state.outputs[1] = p\n"
                "    }\n"
                "    if (pickedIdxRaw != null && pickedIdxRaw !== '') {\n"
                "      const idx = Number(pickedIdxRaw)\n"
                "      if (Number.isFinite(idx) && idx >= 1) state.pickedIndex = idx\n"
                "    }"
            ),
            new=(
                "    if (payload == null) return\n"
                "    let s = typeof payload === 'string' ? payload : String(payload)\n"
                "    let effectivePicked = picked\n"
                "    let effectivePickedIdx = pickedIdxRaw\n"
                "    const ownerNode = nodeOf.get(state)\n"
                "    const defaultAppend = (() => {\n"
                "      try { return typeof localStorage !== 'undefined' ? localStorage.getItem('directorStudio.patch.appendPoolDefault') !== '0' : true }\n"
                "      catch { return true }\n"
                "    })()\n"
                "    const nodeAppendOn = (n: any) => (n?.properties?.comfytv_append_results === false ? false : (n?.properties?.comfytv_append_results === true ? true : defaultAppend))\n"
                "    const isAccumulatingImageStage = state.kind === 'image-batch' && ownerNode?.comfyClass === 'ComfyTV.ImageStage'\n"
                "    const isAccumulatingVideoStage = state.kind === 'video' && ownerNode?.comfyClass === 'ComfyTV.VideoStage'\n"
                "    if (isAccumulatingImageStage) {\n"
                "      const props = (ownerNode.properties ??= {})\n"
                "      const append = nodeAppendOn(ownerNode)\n"
                "      const wasCleared = props.comfytv_image_pool === '__cleared__'\n"
                "      const existingRaw = wasCleared ? null : (state.pool || (state.output ? toImagePoolJson(state.output) : null))\n"
                "      const incomingPool = toImagePoolJson(s)\n"
                "      if (append && existingRaw && imagePoolCount(existingRaw) > 0) {\n"
                "        s = mergeImagePool(existingRaw, incomingPool)\n"
                "        effectivePickedIdx = 1\n"
                "        effectivePicked = computePickedFromBatch(s, 1)\n"
                "      } else {\n"
                "        s = imagePoolCount(incomingPool) > 0 ? incomingPool : s\n"
                "      }\n"
                "      state.pool = s\n"
                "      props.comfytv_image_pool = s\n"
                "      if (outId != null && outId !== '') {\n"
                "        const numOid = Number(outId)\n"
                "        props.comfytv_pool_oid = numOid\n"
                "        if (append && existingRaw && imagePoolCount(existingRaw) > 0 && Number.isFinite(numOid) && numOid > 0) {\n"
                "          void import('@/v2/_patch_append_pool').then(m => m.postBatchPool(numOid, s, 1)).catch(() => {})\n"
                "        }\n"
                "      }\n"
                "      const idxW = ownerNode.widgets?.find((w: any) => w.name === 'selected_index')\n"
                "      if (idxW && effectivePickedIdx != null) idxW.value = Number(effectivePickedIdx) || 1\n"
                "    } else if (isAccumulatingVideoStage) {\n"
                "      const props = (ownerNode.properties ??= {})\n"
                "      const append = nodeAppendOn(ownerNode)\n"
                "      const wasCleared = props.comfytv_video_pool === '__cleared__'\n"
                "      const savedPropPool = typeof props.comfytv_video_pool === 'string' && props.comfytv_video_pool.trim().startsWith('{') ? props.comfytv_video_pool : null\n"
                "      const existingRaw = wasCleared ? null : (state.pool || savedPropPool || (state.output ? toImagePoolJson(state.output) : null))\n"
                "      const incomingPool = toImagePoolJson(s)\n"
                "      const poolJson = (append && existingRaw && imagePoolCount(existingRaw) > 0)\n"
                "        ? mergeImagePool(existingRaw, incomingPool)\n"
                "        : (imagePoolCount(incomingPool) > 0 ? incomingPool : toImagePoolJson(s))\n"
                "      state.pool = poolJson\n"
                "      props.comfytv_video_pool = poolJson\n"
                "      effectivePickedIdx = 1\n"
                "      s = computePickedFromBatch(poolJson, 1) ?? s\n"
                "      if (outId != null && outId !== '') {\n"
                "        const numOid = Number(outId)\n"
                "        props.comfytv_pool_oid = numOid\n"
                "        if (Number.isFinite(numOid) && numOid > 0) {\n"
                "          void import('@/v2/_patch_append_pool').then(m => m.postBatchPool(numOid, poolJson, 1)).catch(() => {})\n"
                "        }\n"
                "      }\n"
                "    }\n"
                "    state.output = s\n"
                "    while (state.outputs.length < 1) state.outputs.push(null)\n"
                "    state.outputs[0] = s\n"
                "    if (state.outputType === 'COMFYTV_VIDEO' && !isPoolPickerKind(state.kind)\n"
                "        && state.variant !== 'loader'\n"
                "        && !state.inputs.some((i) => i.content === s)) {\n"
                "      void autoProxyOutput(s)\n"
                "    }\n"
                "    if (effectivePicked !== undefined && effectivePicked !== null) {\n"
                "      const p = typeof effectivePicked === 'string' ? effectivePicked : String(effectivePicked)\n"
                "      while (state.outputs.length < 2) state.outputs.push(null)\n"
                "      state.outputs[1] = p\n"
                "    }\n"
                "    if (effectivePickedIdx != null && effectivePickedIdx !== '') {\n"
                "      const idx = Number(effectivePickedIdx)\n"
                "      if (Number.isFinite(idx) && idx >= 1) state.pickedIndex = idx\n"
                "    }"
            ),
        ),
        AnchorEdit(
            rel_path="src/stores/stageStore.ts",
            desc="stageStore add setImageBatchPool/clearImageBatchPool/setVideoStagePool/clearVideoStagePool",
            marker="function setImageBatchPool(",
            old=(
                "  function clearPickerPool(node: any, state: StageState) {\n"
                "    setPickerPool(node, state, '')\n"
                "    state.pickedIndex = 1\n"
                "    const idx = node?.widgets?.find((x: any) => x.name === 'selected_index')\n"
                "    if (idx) idx.value = 1\n"
                "    setOutputSlot(state, 0, null)\n"
                "  }"
            ),
            new=(
                "  function clearPickerPool(node: any, state: StageState) {\n"
                "    setPickerPool(node, state, '')\n"
                "    state.pickedIndex = 1\n"
                "    const idx = node?.widgets?.find((x: any) => x.name === 'selected_index')\n"
                "    if (idx) idx.value = 1\n"
                "    setOutputSlot(state, 0, null)\n"
                "  }\n\n"
                "  function setImageBatchPool(node: any, state: StageState, poolJson: string, pickedIdx = 1) {\n"
                "    const count = imagePoolCount(poolJson)\n"
                "    if (count <= 0) { clearImageBatchPool(node, state); return }\n"
                "    const clampedIdx = Math.max(1, Math.min(count, Math.floor(pickedIdx || 1)))\n"
                "    state.pool = poolJson\n"
                "    state.pickedIndex = clampedIdx\n"
                "    const idxW = node?.widgets?.find((x: any) => x.name === 'selected_index')\n"
                "    if (idxW) idxW.value = clampedIdx\n"
                "    if (node) {\n"
                "      const props = (node.properties ??= {})\n"
                "      props.comfytv_image_pool = poolJson\n"
                "      if (state.outputId != null && state.outputId > 0) props.comfytv_pool_oid = state.outputId\n"
                "    }\n"
                "    const pickedUrl = computePickedFromBatch(poolJson, clampedIdx)\n"
                "    while (state.outputs.length < 2) state.outputs.push(null)\n"
                "    state.output = poolJson\n"
                "    state.outputs[0] = poolJson\n"
                "    state.outputs[1] = pickedUrl\n"
                "    notifyConsumers(state)\n"
                "    if (state.outputId != null && state.outputId > 0) {\n"
                "      const oid = state.outputId\n"
                "      void import('@/v2/_patch_append_pool').then(m => m.postBatchPool(oid, poolJson, clampedIdx)).catch(() => {})\n"
                "    }\n"
                "  }\n\n"
                "  function clearImageBatchPool(node: any, state: StageState, persist = true) {\n"
                "    state.pool = null\n"
                "    state.pickedIndex = 1\n"
                "    const idxW = node?.widgets?.find((x: any) => x.name === 'selected_index')\n"
                "    if (idxW) idxW.value = 1\n"
                "    if (node) {\n"
                "      const props = (node.properties ??= {})\n"
                "      props.comfytv_image_pool = '__cleared__'\n"
                "      if (state.outputId != null && state.outputId > 0) props.comfytv_pool_oid = state.outputId\n"
                "    }\n"
                "    while (state.outputs.length < 2) state.outputs.push(null)\n"
                "    state.output = null\n"
                "    state.outputs[0] = null\n"
                "    state.outputs[1] = null\n"
                "    notifyConsumers(state)\n"
                "    if (persist && state.outputId != null && state.outputId > 0) {\n"
                "      const oid = state.outputId\n"
                "      void import('@/v2/_patch_append_pool').then(m => m.postBatchPool(oid, JSON.stringify({ images: [] }), 1)).catch(() => {})\n"
                "    }\n"
                "  }\n\n"
                "  function setVideoStagePool(node: any, state: StageState, poolJson: string, pickedIdx = 1) {\n"
                "    const count = imagePoolCount(poolJson)\n"
                "    if (count <= 0) { clearVideoStagePool(node, state); return }\n"
                "    const clampedIdx = Math.max(1, Math.min(count, Math.floor(pickedIdx || 1)))\n"
                "    state.pool = poolJson\n"
                "    state.pickedIndex = clampedIdx\n"
                "    if (node) {\n"
                "      const props = (node.properties ??= {})\n"
                "      props.comfytv_video_pool = poolJson\n"
                "      if (state.outputId != null && state.outputId > 0) props.comfytv_pool_oid = state.outputId\n"
                "    }\n"
                "    const pickedUrl = computePickedFromBatch(poolJson, clampedIdx)\n"
                "    while (state.outputs.length < 1) state.outputs.push(null)\n"
                "    state.output = pickedUrl\n"
                "    state.outputs[0] = pickedUrl\n"
                "    notifyConsumers(state)\n"
                "    if (state.outputId != null && state.outputId > 0) {\n"
                "      const oid = state.outputId\n"
                "      void import('@/v2/_patch_append_pool').then(m => m.postBatchPool(oid, poolJson, clampedIdx)).catch(() => {})\n"
                "    }\n"
                "  }\n\n"
                "  function clearVideoStagePool(node: any, state: StageState, persist = true) {\n"
                "    state.pool = null\n"
                "    state.pickedIndex = 1\n"
                "    if (node) {\n"
                "      const props = (node.properties ??= {})\n"
                "      props.comfytv_video_pool = '__cleared__'\n"
                "      if (state.outputId != null && state.outputId > 0) props.comfytv_pool_oid = state.outputId\n"
                "    }\n"
                "    while (state.outputs.length < 1) state.outputs.push(null)\n"
                "    state.output = null\n"
                "    state.outputs[0] = null\n"
                "    notifyConsumers(state)\n"
                "    if (persist && state.outputId != null && state.outputId > 0) {\n"
                "      const oid = state.outputId\n"
                "      void import('@/v2/_patch_append_pool').then(m => m.postBatchPool(oid, JSON.stringify({ images: [] }), 1)).catch(() => {})\n"
                "    }\n"
                "  }"
            ),
        ),
        AnchorEdit(
            rel_path="src/stores/stageStore.ts",
            desc="stageStore export new pool helpers",
            marker="setImageBatchPool,\n    clearImageBatchPool,",
            old=(
                "    setPickerPool,\n"
                "    clearPickerPool,\n"
                "  }"
            ),
            new=(
                "    setPickerPool,\n"
                "    clearPickerPool,\n"
                "    setImageBatchPool,\n"
                "    clearImageBatchPool,\n"
                "    setVideoStagePool,\n"
                "    clearVideoStagePool,\n"
                "  }"
            ),
        ),
        AnchorEdit(
            rel_path="src/stores/stageStore.ts",
            desc="stageStore cap mergeImagePool to POOL_MAX_ITEMS=48",
            marker="export const POOL_MAX_ITEMS = 48",
            old=(
                "export function mergeImagePool(\n"
                "  existingPoolJson: string | null | undefined,\n"
                "  incomingJson: string | null | undefined,\n"
                "): string {"
            ),
            new=(
                "export const POOL_MAX_ITEMS = 48\n\n"
                "export function mergeImagePool(\n"
                "  existingPoolJson: string | null | undefined,\n"
                "  incomingJson: string | null | undefined,\n"
                "  maxItems: number = POOL_MAX_ITEMS,\n"
                "): string {"
            ),
        ),
        AnchorEdit(
            rel_path="src/stores/stageStore.ts",
            desc="stageStore slice merged pool to maxItems",
            marker="if (maxItems > 0 && merged.length > maxItems)",
            old=(
                "  const merged = [...fresh, ...existing]\n"
                "  merged.forEach((im, i) => { im.index = String(i + 1) })"
            ),
            new=(
                "  let merged = [...fresh, ...existing]\n"
                "  if (maxItems > 0 && merged.length > maxItems) merged = merged.slice(0, maxItems)\n"
                "  merged.forEach((im, i) => { im.index = String(i + 1) })"
            ),
        ),
        # 3. stageRestore.ts
        AnchorEdit(
            rel_path="src/composables/stages/stageRestore.ts",
            desc="stageRestore import imagePoolCount and mergeImagePool",
            marker="mergeImagePool,",
            old=(
                "import {\n"
                "  computePickedFromBatch,\n"
                "  isPoolPickerKind,\n"
                "  toImagePoolJson,"
            ),
            new=(
                "import {\n"
                "  computePickedFromBatch,\n"
                "  imagePoolCount,\n"
                "  isPoolPickerKind,\n"
                "  mergeImagePool,\n"
                "  toImagePoolJson,"
            ),
        ),
        AnchorEdit(
            rel_path="src/composables/stages/stageRestore.ts",
            desc="stageRestore restore ImageStage and VideoStage pools",
            marker="comfytv_video_pool",
            old=(
                "    const pj = latest.payload_json\n"
                "    const restored = latest.payload_url\n"
                "      ? String(latest.payload_url)\n"
                "      : typeof pj === 'string'\n"
                "        ? pj\n"
                "        : (pj != null ? JSON.stringify(pj) : '')\n"
                "    if (latest.id != null && state.outputId !== latest.id) {\n"
                "      state.outputId = Number(latest.id)\n"
                "    }\n"
                "    state.durationMs = latest.duration_ms != null ? Number(latest.duration_ms) : null\n"
                "    state.textEdited = !!latest.params_json?.edited\n"
                "    if (restored && restored !== state.output) {"
            ),
            new=(
                "    const pj = latest.payload_json\n"
                "    let restored = latest.payload_url\n"
                "      ? String(latest.payload_url)\n"
                "      : typeof pj === 'string'\n"
                "        ? pj\n"
                "        : (pj != null ? JSON.stringify(pj) : '')\n"
                "    if (latest.id != null && state.outputId !== latest.id) {\n"
                "      state.outputId = Number(latest.id)\n"
                "    }\n"
                "    state.durationMs = latest.duration_ms != null ? Number(latest.duration_ms) : null\n"
                "    state.textEdited = !!latest.params_json?.edited\n"
                "    if (kind === 'image-batch' && node?.comfyClass === 'ComfyTV.ImageStage') {\n"
                "      const props = node.properties ?? {}\n"
                "      const savedPool = props.comfytv_image_pool\n"
                "      const savedOid = Number(props.comfytv_pool_oid)\n"
                "      const latestId = Number(latest.id)\n"
                "      if (savedPool === '__cleared__' && savedOid === latestId) { store.clearImageBatchPool(node, state, false); return }\n"
                "      if (typeof savedPool === 'string' && savedPool.trim().startsWith('{')) {\n"
                "        if (savedOid === latestId) restored = savedPool\n"
                "        else if (restored && props.comfytv_append_results !== false) restored = mergeImagePool(savedPool, toImagePoolJson(restored))\n"
                "      }\n"
                "      if (restored) {\n"
                "        const poolJson = toImagePoolJson(restored)\n"
                "        if (imagePoolCount(poolJson) === 0) { store.clearImageBatchPool(node, state, false); return }\n"
                "        state.pool = poolJson\n"
                "        ;(node.properties ??= {}).comfytv_image_pool = poolJson\n"
                "        if (Number.isFinite(latestId) && latestId > 0) node.properties.comfytv_pool_oid = latestId\n"
                "        restored = poolJson\n"
                "      }\n"
                "    } else if (kind === 'video' && node?.comfyClass === 'ComfyTV.VideoStage') {\n"
                "      const props = node.properties ?? {}\n"
                "      const savedPool = props.comfytv_video_pool\n"
                "      const savedOid = Number(props.comfytv_pool_oid)\n"
                "      const latestId = Number(latest.id)\n"
                "      const dbPool = pj && typeof pj === 'object' && Array.isArray((pj as any).images)\n"
                "        ? JSON.stringify(pj)\n"
                "        : (typeof pj === 'string' && pj.trim().startsWith('{') ? pj : null)\n"
                "      if ((savedPool === '__cleared__' && savedOid === latestId) || (dbPool !== null && imagePoolCount(dbPool) === 0 && (!savedPool || savedOid === latestId))) {\n"
                "        store.clearVideoStagePool(node, state, false); return\n"
                "      }\n"
                "      const basePool = dbPool && imagePoolCount(dbPool) > 0 ? dbPool : (restored ? toImagePoolJson(restored) : '')\n"
                "      let poolJson = basePool\n"
                "      if (typeof savedPool === 'string' && savedPool.trim().startsWith('{')) {\n"
                "        if (savedOid === latestId) poolJson = savedPool\n"
                "        else if (basePool && props.comfytv_append_results !== false) poolJson = mergeImagePool(savedPool, basePool)\n"
                "      }\n"
                "      const count = imagePoolCount(poolJson)\n"
                "      if (count > 0) {\n"
                "        const fromDb = Number(latest.picked_index)\n"
                "        const fromState = Number(state.pickedIndex)\n"
                "        const rawIdx = Number.isFinite(fromDb) && fromDb >= 1 ? Math.floor(fromDb) : (Number.isFinite(fromState) && fromState >= 1 ? Math.floor(fromState) : 1)\n"
                "        const idx = Math.max(1, Math.min(count, rawIdx))\n"
                "        state.pool = poolJson\n"
                "        state.pickedIndex = idx\n"
                "        ;(node.properties ??= {}).comfytv_video_pool = poolJson\n"
                "        if (Number.isFinite(latestId) && latestId > 0) node.properties.comfytv_pool_oid = latestId\n"
                "        const pickedUrl = computePickedFromBatch(poolJson, idx)\n"
                "        if (pickedUrl) restored = pickedUrl\n"
                "      }\n"
                "    }\n"
                "    if (restored && restored !== state.output) {"
            ),
        ),
        AnchorEdit(
            rel_path="src/composables/stages/stageRestore.ts",
            desc="stageRestore clamp image-batch picked_index to pool bounds",
            marker="const poolCount = imagePoolCount(batchJson)",
            old=(
                "    if (kind === 'image-batch' && restored) {\n"
                "      const widget = node.widgets?.find((wi: any) => wi.name === 'selected_index')\n"
                "      const fromDb = Number(latest.picked_index)\n"
                "      const fromWidget = Number(widget?.value)\n"
                "      const idx = Number.isFinite(fromDb) && fromDb >= 1 ? Math.floor(fromDb)\n"
                "                : Number.isFinite(fromWidget) && fromWidget >= 1 ? Math.floor(fromWidget)\n"
                "                : 1\n"
                "      state.pickedIndex = idx\n"
                "      if (widget && widget.value !== idx) widget.value = idx\n"
                "      const picked = computePickedFromBatch(toImagePoolJson(restored), idx)\n"
                "      store.setOutputSlot(state, 1, picked ?? null)\n"
                "    }"
            ),
            new=(
                "    if (kind === 'image-batch' && restored) {\n"
                "      const widget = node.widgets?.find((wi: any) => wi.name === 'selected_index')\n"
                "      const batchJson = toImagePoolJson(restored)\n"
                "      const poolCount = imagePoolCount(batchJson)\n"
                "      const fromDb = Number(latest.picked_index)\n"
                "      const fromWidget = Number(widget?.value)\n"
                "      const rawIdx = Number.isFinite(fromDb) && fromDb >= 1 ? Math.floor(fromDb)\n"
                "                : Number.isFinite(fromWidget) && fromWidget >= 1 ? Math.floor(fromWidget)\n"
                "                : 1\n"
                "      const idx = poolCount > 0 ? Math.max(1, Math.min(poolCount, rawIdx)) : 1\n"
                "      state.pickedIndex = idx\n"
                "      if (widget && widget.value !== idx) widget.value = idx\n"
                "      const picked = computePickedFromBatch(batchJson, idx)\n"
                "      store.setOutputSlot(state, 1, picked ?? null)\n"
                "    }"
            ),
        ),
        # 4. stageNodeActions.ts
        AnchorEdit(
            rel_path="src/composables/stages/stageNodeActions.ts",
            desc="stageNodeActions import toImagePoolJson",
            marker="toImagePoolJson,",
            old=(
                "  isPoolPickerKind,\n"
                "  removeImageFromPool,"
            ),
            new=(
                "  isPoolPickerKind,\n"
                "  removeImageFromPool,\n"
                "  toImagePoolJson,"
            ),
        ),
        AnchorEdit(
            rel_path="src/composables/stages/stageNodeActions.ts",
            desc="stageNodeActions handle clear-pool/remove-pool-item/pick-item for ImageStage & VideoStage",
            marker="store.clearVideoStagePool(",
            old=(
                "    if (actionId === 'clear-pool' && isPoolPickerKind(kind)) {\n"
                "      store.clearPickerPool(node, state)\n"
                "      return\n"
                "    }\n"
                "    if (actionId === 'remove-pool-item' && context && isPoolPickerKind(kind)) {\n"
                "      const removedIndex = Number(context.index) || 0\n"
                "      const merged = removeImageFromPool(state.pool, context.imageUrl ?? '')\n"
                "      const count = imagePoolCount(merged)\n"
                "      if (count === 0) {\n"
                "        store.clearPickerPool(node, state)\n"
                "        return\n"
                "      }\n"
                "      store.setPickerPool(node, state, merged)\n"
                "      let idx = state.pickedIndex ?? 1\n"
                "      if (removedIndex && removedIndex < idx) idx -= 1\n"
                "      idx = Math.max(1, Math.min(count, idx))\n"
                "      state.pickedIndex = idx\n"
                "      setWidget(node, 'selected_index', idx)\n"
                "      const out = computePickedImageUrl(state)\n"
                "      if (out !== state.output) store.setOutputSlot(state, 0, out)\n"
                "      return\n"
                "    }\n"
                "    if (actionId === 'pick-item' && context && (isPoolPickerKind(kind) || kind === 'image-batch')) {"
            ),
            new=(
                "    if (actionId === 'clear-pool') {\n"
                "      if (isPoolPickerKind(kind)) { store.clearPickerPool(node, state); return }\n"
                "      if (kind === 'image-batch') { store.clearImageBatchPool(node, state); return }\n"
                "      if (kind === 'video' && node?.comfyClass === 'ComfyTV.VideoStage') { store.clearVideoStagePool(node, state); return }\n"
                "    }\n"
                "    if (actionId === 'remove-pool-item' && context) {\n"
                "      if (isPoolPickerKind(kind)) {\n"
                "        const removedIndex = Number(context.index) || 0\n"
                "        const merged = removeImageFromPool(state.pool, context.imageUrl ?? '')\n"
                "        const count = imagePoolCount(merged)\n"
                "        if (count === 0) { store.clearPickerPool(node, state); return }\n"
                "        store.setPickerPool(node, state, merged)\n"
                "        let idx = state.pickedIndex ?? 1\n"
                "        if (removedIndex && removedIndex < idx) idx -= 1\n"
                "        idx = Math.max(1, Math.min(count, idx))\n"
                "        state.pickedIndex = idx\n"
                "        setWidget(node, 'selected_index', idx)\n"
                "        const out = computePickedImageUrl(state)\n"
                "        if (out !== state.output) store.setOutputSlot(state, 0, out)\n"
                "        return\n"
                "      }\n"
                "      if (kind === 'image-batch') {\n"
                "        const removedIndex = Number(context.index) || 0\n"
                "        const currentPool = toImagePoolJson(state.pool || state.output)\n"
                "        const merged = removeImageFromPool(currentPool, context.imageUrl ?? '')\n"
                "        const count = imagePoolCount(merged)\n"
                "        if (count === 0) { store.clearImageBatchPool(node, state); return }\n"
                "        let idx = state.pickedIndex ?? 1\n"
                "        if (removedIndex && removedIndex < idx) idx -= 1\n"
                "        idx = Math.max(1, Math.min(count, idx))\n"
                "        store.setImageBatchPool(node, state, merged, idx)\n"
                "        return\n"
                "      }\n"
                "      if (kind === 'video' && node?.comfyClass === 'ComfyTV.VideoStage') {\n"
                "        const removedIndex = Number(context.index) || 0\n"
                "        const currentPool = state.pool || toImagePoolJson(state.output)\n"
                "        const merged = removeImageFromPool(currentPool, context.imageUrl ?? '')\n"
                "        const count = imagePoolCount(merged)\n"
                "        if (count === 0) { store.clearVideoStagePool(node, state); return }\n"
                "        let idx = state.pickedIndex ?? 1\n"
                "        if (removedIndex && removedIndex < idx) idx -= 1\n"
                "        idx = Math.max(1, Math.min(count, idx))\n"
                "        store.setVideoStagePool(node, state, merged, idx)\n"
                "        return\n"
                "      }\n"
                "    }\n"
                "    if (actionId === 'pick-item' && context && (isPoolPickerKind(kind) || kind === 'image-batch' || (kind === 'video' && node?.comfyClass === 'ComfyTV.VideoStage'))) {"
            ),
        ),
        # 5. useStageNode.ts
        AnchorEdit(
            rel_path="src/composables/stages/useStageNode.ts",
            desc="useStageNode applyPickedIndex for VideoStage",
            marker="kind === 'video' && node?.comfyClass === 'ComfyTV.VideoStage'",
            old=(
                "      if (state.outputId != null && state.outputId > 0) {\n"
                "        void postPickedIndex(state.outputId, idx)\n"
                "      }\n"
                "    }\n"
                "  }"
            ),
            new=(
                "      if (state.outputId != null && state.outputId > 0) {\n"
                "        void postPickedIndex(state.outputId, idx)\n"
                "      }\n"
                "    } else if (kind === 'video' && node?.comfyClass === 'ComfyTV.VideoStage') {\n"
                "      const poolRaw = state.pool || (state.output ? toImagePoolJson(state.output) : '')\n"
                "      const picked = computePickedFromBatch(poolRaw, idx)\n"
                "      if (picked) store.setOutputSlot(state, 0, picked)\n"
                "      if (state.outputId != null && state.outputId > 0) {\n"
                "        void postPickedIndex(state.outputId, idx)\n"
                "      }\n"
                "    }\n"
                "  }"
            ),
        ),
        # 6. imageBatchShell.ts: delegate strip rendering to _patch_append_pool.ts
        AnchorEdit(
            rel_path="src/v2/imageBatchShell.ts",
            desc="imageBatchShell import renderImageAccumulatingStrip",
            marker="renderImageAccumulatingStrip",
            old="import { V2_SHELLS } from '@/v2/registry'",
            new="import { renderImageAccumulatingStrip } from '@/v2/_patch_append_pool'\nimport { V2_SHELLS } from '@/v2/registry'",
        ),
        AnchorEdit(
            rel_path="src/v2/imageBatchShell.ts",
            desc="imageBatchShell wire accumulating strip UI",
            marker="isAccumulatingStage",
            old=(
                "  let batchList: Array<{ index: string; url: string }> = []\n"
                "  let pickedIdx = 1\n\n"
                "  const renderStrip = () => {\n"
                "    strip.replaceChildren()\n"
                "    for (let i = 0; i < batchList.length; i++) {\n"
                "      const cell = el('button', 'v2-strip__cell') as HTMLButtonElement\n"
                "      if (i + 1 === pickedIdx) cell.dataset.current = '1'\n"
                "      const im = document.createElement('img')\n"
                "      im.src = (app as any).api.apiURL(batchList[i].url.replace(/^\\/api/, ''))\n"
                "      im.loading = 'lazy'\n"
                "      cell.appendChild(im)\n"
                "      cell.addEventListener('pointerdown', (e) => e.stopPropagation())\n"
                "      cell.addEventListener('click', (e) => {\n"
                "        e.stopPropagation()\n"
                "        applyPick(i + 1)\n"
                "        strip.dataset.open = ''\n"
                "      })\n"
                "      strip.appendChild(cell)\n"
                "    }\n"
                "  }\n\n"
                "  const refreshBatchUi = () => {\n"
                "    const n = batchList.length\n"
                "    const label = chip.querySelector('.v2-chip__n')\n"
                "    if (label) {\n"
                "      label.textContent = n > 1\n"
                "        ? t('v2.batchPos', { i: pickedIdx, n })\n"
                "        : t('v2.batchCount', { n: Math.max(n, 1) })\n"
                "    }\n"
                "    chip.dataset.multi = n > 1 ? '1' : ''\n"
                "    preview.dataset.multi = n > 1 ? '1' : ''\n"
                "    preview.dataset.stack = n >= 3 ? '2' : n === 2 ? '1' : ''\n"
                "    renderStrip()\n"
                "  }"
            ),
            new=(
                "  const isAccumulatingStage = node.comfyClass === 'ComfyTV.ImageStage'\n"
                "  let batchList: Array<{ index: string; url: string }> = []\n"
                "  let pickedIdx = 1\n\n"
                "  const renderStrip = () => {\n"
                "    renderImageAccumulatingStrip({\n"
                "      node, strip, batchList, pickedIdx, isAccumulatingStage,\n"
                "      applyPick, onAction, rerender: renderStrip,\n"
                "    })\n"
                "  }\n\n"
                "  const refreshBatchUi = () => {\n"
                "    const n = batchList.length\n"
                "    const label = chip.querySelector('.v2-chip__n')\n"
                "    if (label) {\n"
                "      label.textContent = n > 1\n"
                "        ? t('v2.batchPos', { i: pickedIdx, n })\n"
                "        : t('v2.batchCount', { n: Math.max(n, 1) })\n"
                "    }\n"
                "    chip.dataset.multi = (n > 1 || (isAccumulatingStage && n >= 1)) ? '1' : ''\n"
                "    preview.dataset.multi = n > 1 ? '1' : ''\n"
                "    preview.dataset.stack = n >= 3 ? '2' : n === 2 ? '1' : ''\n"
                "    renderStrip()\n"
                "  }"
            ),
        ),
        AnchorEdit(
            rel_path="src/v2/imageBatchShell.ts",
            desc="imageBatchShell allow opening strip with 1+ items on ImageStage",
            marker="if (batchList.length < 1 || (!isAccumulatingStage",
            old=(
                "  chip.addEventListener('click', (e) => {\n"
                "    if (batchList.length < 2) return\n"
                "    e.stopPropagation()\n"
                "    strip.dataset.open = strip.dataset.open === '1' ? '' : '1'\n"
                "  })"
            ),
            new=(
                "  chip.addEventListener('click', (e) => {\n"
                "    if (batchList.length < 1 || (!isAccumulatingStage && batchList.length < 2)) return\n"
                "    e.stopPropagation()\n"
                "    strip.dataset.open = strip.dataset.open === '1' ? '' : '1'\n"
                "  })\n"
                "  preview.addEventListener('click', () => {\n"
                "    if (strip.dataset.open === '1') strip.dataset.open = ''\n"
                "  })"
            ),
        ),
        # 7. generatorV2.ts: attachVideoAccumulatingStrip on VideoStage
        AnchorEdit(
            rel_path="src/v2/generatorV2.ts",
            desc="generatorV2 import attachVideoAccumulatingStrip",
            marker="attachVideoAccumulatingStrip",
            old="import { attachOutputToolbar } from '@/v2/outputToolbar'",
            new="import { attachVideoAccumulatingStrip } from '@/v2/_patch_append_pool'\nimport { attachOutputToolbar } from '@/v2/outputToolbar'",
        ),
        AnchorEdit(
            rel_path="src/v2/generatorV2.ts",
            desc="generatorV2 enable accumulating strip on VideoStage",
            marker="attachVideoAccumulatingStrip({",
            old=(
                "    const busyPct = busy.querySelector('.v2-preview__busytext span') as HTMLElement\n"
                "    const busyLabel = busy.querySelector('.v2-preview__busytext small') as HTMLElement"
            ),
            new=(
                "    if (node.comfyClass === 'ComfyTV.VideoStage') {\n"
                "      attachVideoAccumulatingStrip({ node, scope, preview, cornerAnchor, stageState, onAction })\n"
                "    }\n"
                "    const busyPct = busy.querySelector('.v2-preview__busytext span') as HTMLElement\n"
                "    const busyLabel = busy.querySelector('.v2-preview__busytext small') as HTMLElement"
            ),
        ),
        # 8. shellCssPanels.ts: strip grid & action bar styles
        AnchorEdit(
            rel_path="src/v2/shellCssPanels.ts",
            desc="shellCssPanels add v2-strip__grid and v2-strip__bar styles",
            marker=".v2-strip__bar {",
            old=(
                ".v2-strip {\n"
                "  position: absolute;\n"
                "  top: 34px;\n"
                "  right: 8px;\n"
                "  z-index: 5;\n"
                "  display: none;\n"
                "  gap: 6px;\n"
                "  padding: 8px;\n"
                "  border-radius: 12px;\n"
                "  background: var(--v2-slab-bg);\n"
                "  border: 1px solid var(--v2-chip-border);\n"
                "  box-shadow: var(--v2-slab-shadow);\n"
                "  max-width: 262px;\n"
                "  flex-wrap: wrap;\n"
                "}\n"
                ".v2-strip[data-open=\"1\"] { display: flex; }"
            ),
            new=(
                ".v2-strip {\n"
                "  position: absolute;\n"
                "  top: 34px;\n"
                "  right: 8px;\n"
                "  z-index: 5;\n"
                "  display: none;\n"
                "  flex-direction: column;\n"
                "  gap: 7px;\n"
                "  padding: 8px;\n"
                "  border-radius: 12px;\n"
                "  background: var(--v2-slab-bg);\n"
                "  border: 1px solid var(--v2-chip-border);\n"
                "  box-shadow: var(--v2-slab-shadow);\n"
                "  max-width: 268px;\n"
                "}\n"
                ".v2-strip[data-open=\"1\"] { display: flex; }\n"
                ".v2-strip__grid {\n"
                "  display: flex;\n"
                "  gap: 6px;\n"
                "  flex-wrap: wrap;\n"
                "  max-height: 196px;\n"
                "  overflow-y: auto;\n"
                "  overscroll-behavior: contain;\n"
                "}\n"
                ".v2-strip__bar {\n"
                "  display: flex;\n"
                "  align-items: center;\n"
                "  justify-content: space-between;\n"
                "  gap: 6px;\n"
                "  padding-top: 6px;\n"
                "  border-top: 1px solid var(--v2-chip-border);\n"
                "}\n"
                ".v2-strip__btn {\n"
                "  border: none;\n"
                "  padding: 4px 8px;\n"
                "  border-radius: 7px;\n"
                "  background: var(--v2-chip-bg);\n"
                "  color: var(--v2-text-mid);\n"
                "  font: 500 10.5px/1.1 system-ui, sans-serif;\n"
                "  cursor: pointer;\n"
                "  white-space: nowrap;\n"
                "}\n"
                ".v2-strip__btn:hover { background: var(--v2-hover-bg); color: var(--v2-text-strong); }\n"
                ".v2-strip__btn[data-active=\"1\"] { background: var(--v2-accent-soft); color: var(--v2-accent-text); }\n"
                ".v2-strip__btn--danger:hover { background: rgba(239, 68, 68, 0.22); color: #fca5a5; }"
            ),
        ),
    ),
)


# =============================================================================
# 补丁 ②：adaptive_768p —— 768P 档位 + Auto 自适应比例 + 预览框按图比例自动伸缩
# =============================================================================
PATCH_ADAPTIVE_768P = PatchSpec(
    patch_id="adaptive_768p",
    title="768P 档位 + Auto 自适应比例 + 预览框按图比例自动伸缩",
    touches_frontend=True,
    payload_files=(
        "runners/_patch_adaptive_768p.py",
        "src/v2/_patch_adaptive_aspect.ts",
    ),
    edits=(
        # 1. Python constants & exports
        AnchorEdit(
            rel_path="nodes/stages/common/constants.py",
            desc="add 768P resolution and ADAPTIVE_ASPECT_RATIOS",
            marker="ADAPTIVE_ASPECT_RATIOS",
            old=(
                'RESOLUTIONS = ["480P", "720P", "1K", "1080P", "1440P", "2K", "2160P", "4K"]\n'
                'ASPECT_RATIOS = [\n'
                '    "1:1", "9:16", "16:9", "3:4", "4:3", "3:2", "2:3", "4:5", "5:4", "21:9",\n'
                ']'
            ),
            new=(
                'RESOLUTIONS = ["480P", "720P", "768P", "1K", "1080P", "1440P", "2K", "2160P", "4K"]\n'
                'ASPECT_RATIOS = [\n'
                '    "1:1", "9:16", "16:9", "3:4", "4:3", "3:2", "2:3", "4:5", "5:4", "21:9",\n'
                ']\n'
                'ADAPTIVE_ASPECT_RATIOS = ["Auto", *ASPECT_RATIOS]'
            ),
        ),
        AnchorEdit(
            rel_path="nodes/stages/common/__init__.py",
            desc="export ADAPTIVE_ASPECT_RATIOS in common/__init__.py",
            marker="ADAPTIVE_ASPECT_RATIOS",
            old="    RESOLUTIONS, ASPECT_RATIOS,",
            new="    RESOLUTIONS, ASPECT_RATIOS, ADAPTIVE_ASPECT_RATIOS,",
        ),
        AnchorEdit(
            rel_path="nodes/stages/common/__init__.py",
            desc="add ADAPTIVE_ASPECT_RATIOS to __all__",
            marker='"ADAPTIVE_ASPECT_RATIOS"',
            old='    "RESOLUTIONS", "ASPECT_RATIOS",',
            new='    "RESOLUTIONS", "ASPECT_RATIOS", "ADAPTIVE_ASPECT_RATIOS",',
        ),
        # 2. generators.py defaults
        AnchorEdit(
            rel_path="nodes/stages/generators.py",
            desc="ImageStage default 2K and Auto aspect ratio",
            marker='io.Combo.Input("aspect_ratio", options=ADAPTIVE_ASPECT_RATIOS, default="Auto"',
            old=(
                '                io.Combo.Input("resolution", options=RESOLUTIONS, default="1K",\n'
                '                               tooltip="Target output resolution tier (the short side, in px). Combined with the aspect ratio to compute (w, h)."),\n'
                '                io.Combo.Input("aspect_ratio", options=ASPECT_RATIOS, default="1:1",\n'
                '                               tooltip="Target output aspect ratio. Combined with resolution to compute actual (w, h) downstream."),'
            ),
            new=(
                '                io.Combo.Input("resolution", options=RESOLUTIONS, default="2K",\n'
                '                               tooltip="Target output resolution tier (the short side, in px). Combined with the aspect ratio to compute (w, h)."),\n'
                '                io.Combo.Input("aspect_ratio", options=ADAPTIVE_ASPECT_RATIOS, default="Auto",\n'
                '                               tooltip="Target output aspect ratio (\'Auto\' matches connected reference image or defaults to 16:9)."),'
            ),
        ),
        AnchorEdit(
            rel_path="nodes/stages/generators.py",
            desc="VideoStage default 768P, Auto aspect ratio, generate_audio=True",
            marker='io.Combo.Input("resolution", options=RESOLUTIONS, default="768P"',
            old=(
                '                io.Combo.Input("resolution", options=RESOLUTIONS, default="720P",\n'
                '                               tooltip="Target output resolution tier (the short side, in px). Combined with the aspect ratio to compute (w, h)."),\n'
                '                io.Combo.Input("aspect_ratio", options=ASPECT_RATIOS, default="16:9",\n'
                '                               tooltip="Target output aspect ratio. Combined with resolution to compute actual (w, h) downstream."),\n'
                '                io.Int.Input("duration_s", default=VIDEO_DURATION_DEFAULT_S,\n'
                '                             min=VIDEO_DURATION_MIN_S, max=VIDEO_DURATION_MAX_S, step=1,\n'
                '                             display_mode=io.NumberDisplay.slider,\n'
                '                             tooltip="Target clip duration in seconds. The wrapped workflow picks fps and frame count."),\n'
                '                io.Boolean.Input("generate_audio", default=False,'
            ),
            new=(
                '                io.Combo.Input("resolution", options=RESOLUTIONS, default="768P",\n'
                '                               tooltip="Target output resolution tier (the short side, in px). Combined with the aspect ratio to compute (w, h)."),\n'
                '                io.Combo.Input("aspect_ratio", options=ADAPTIVE_ASPECT_RATIOS, default="Auto",\n'
                '                               tooltip="Target output aspect ratio (\'Auto\' matches connected first-frame image or defaults to 16:9)."),\n'
                '                io.Int.Input("duration_s", default=VIDEO_DURATION_DEFAULT_S,\n'
                '                             min=VIDEO_DURATION_MIN_S, max=VIDEO_DURATION_MAX_S, step=1,\n'
                '                             display_mode=io.NumberDisplay.slider,\n'
                '                             tooltip="Target clip duration in seconds. The wrapped workflow picks fps and frame count."),\n'
                '                io.Boolean.Input("generate_audio", default=True,'
            ),
        ),
        AnchorEdit(
            rel_path="nodes/stages/generators.py",
            desc="VideoStage.execute default generate_audio=True",
            marker="generate_audio=True, main_prompt=\"\",",
            old=(
                '                aspect_ratio="", duration_s=VIDEO_DURATION_DEFAULT_S,\n'
                '                generate_audio=False, main_prompt="",'
            ),
            new=(
                '                aspect_ratio="", duration_s=VIDEO_DURATION_DEFAULT_S,\n'
                '                generate_audio=True, main_prompt="",'
            ),
        ),
        # 3. _workflow_resolve.py: add 768P and delegate Auto AR resolution to _patch_adaptive_768p.py
        AnchorEdit(
            rel_path="runners/_workflow_resolve.py",
            desc="add 768P to _SHORT_SIDE_BY_TIER",
            marker='"768P": 768',
            old='    "480P": 480, "720P": 720, "1K": 1024, "1080P": 1080,',
            new='    "480P": 480, "720P": 720, "768P": 768, "1K": 1024, "1080P": 1080,',
        ),
        AnchorEdit(
            rel_path="runners/_workflow_resolve.py",
            desc="resolve Auto aspect_ratio from upstream first image",
            marker="resolve_wh_adaptive",
            old=(
                "    def _wh_cached(self) -> tuple[int, int]:\n"
                "        if self._wh is None:\n"
                "            self._wh = _resolve_wh(self.sizing, self.ctx.options)\n"
                "        return self._wh"
            ),
            new=(
                "    def _wh_cached(self) -> tuple[int, int]:\n"
                "        if self._wh is None:\n"
                "            from ._patch_adaptive_768p import resolve_wh_adaptive, upstream_first_image_ar\n"
                "            raw_ar = str(self.ctx.options.get('aspect_ratio') or '').strip()\n"
                "            up_ar = upstream_first_image_ar(self.ctx, _view_url_to_annotated) if (not raw_ar or raw_ar.lower() == 'auto') else None\n"
                "            self._wh = resolve_wh_adaptive(self.sizing, self.ctx.options, up_ar, _aspect_ratio_value, _SHORT_SIDE_BY_TIER)\n"
                "        return self._wh"
            ),
        ),
        # 4. Frontend sizing.ts
        AnchorEdit(
            rel_path="src/utils/sizing.ts",
            desc="sizing.ts add 768P",
            marker="'768P'",
            old=(
                "export const RESOLUTIONS = [\n"
                "  '480P', '720P', '1K', '1080P', '1440P', '2K', '2160P', '4K',\n"
                "] as const"
            ),
            new=(
                "export const RESOLUTIONS = [\n"
                "  '480P', '720P', '768P', '1K', '1080P', '1440P', '2K', '2160P', '4K',\n"
                "] as const"
            ),
        ),
        AnchorEdit(
            rel_path="src/utils/sizing.ts",
            desc="sizing.ts add 768P short side",
            marker="'768P': 768",
            old="  '720P': 720,\n  '1K': 1024,",
            new="  '720P': 720,\n  '768P': 768,\n  '1K': 1024,",
        ),
        # 5. GenOptionsV2.vue: Auto option chip & full-row dashed pill
        AnchorEdit(
            rel_path="src/v2/GenOptionsV2.vue",
            desc="GenOptionsV2 widen popover and style Auto ratio cell",
            marker="v2-genopt__cell--auto",
            old=(
                '  <ComfyTVPopover v-model:open="open" side="top" width="292px">'
            ),
            new=(
                '  <ComfyTVPopover v-model:open="open" side="top" width="368px">'
            ),
        ),
        AnchorEdit(
            rel_path="src/v2/GenOptionsV2.vue",
            desc="GenOptionsV2 render Auto cell full-width with label",
            marker="ratioCellLabel(r)",
            old=(
                '            :class="[\'v2-genopt__cell\', r === ratio && \'v2-genopt__opt--on\']"\n'
                '            @click="pick(\'aspect_ratio\', r)"\n'
                '          >\n'
                '            <span class="v2-genopt__icon v2-genopt__icon--cell"><span :style="ratioBoxStyle(r)" /></span>\n'
                '            <span>{{ r }}</span>'
            ),
            new=(
                '            :class="[\'v2-genopt__cell\', String(r).toLowerCase() === \'auto\' && \'v2-genopt__cell--auto\', r === ratio && \'v2-genopt__opt--on\']"\n'
                '            @click="pick(\'aspect_ratio\', r)"\n'
                '          >\n'
                '            <span class="v2-genopt__icon v2-genopt__icon--cell"><span :style="ratioBoxStyle(r)" /></span>\n'
                '            <span>{{ ratioCellLabel(r) }}</span>'
            ),
        ),
        AnchorEdit(
            rel_path="src/v2/GenOptionsV2.vue",
            desc="GenOptionsV2 add Auto display helpers and dashed icon",
            marker="function ratioCellLabel(",
            old=(
                "const chipLabel = computed(() => [\n"
                "  props.ratio,\n"
                "  props.resolution,\n"
                "  props.batch != null ? t('v2.batchCount', { n: props.batch }) : null,\n"
                "].filter(Boolean).join(' · '))\n\n"
                "function ratioBoxStyle(r: string): Record<string, string> {\n"
                "  const [a, b] = String(r).split(':').map(Number)"
            ),
            new=(
                "const chipLabel = computed(() => [\n"
                "  props.ratio ? ratioDisplay(props.ratio) : null,\n"
                "  props.resolution,\n"
                "  props.batch != null ? t('v2.batchCount', { n: props.batch }) : null,\n"
                "].filter(Boolean).join(' · '))\n\n"
                "function ratioDisplay(r: string): string {\n"
                "  return String(r).toLowerCase() === 'auto' ? '自适应' : r\n"
                "}\n\n"
                "function ratioCellLabel(r: string): string {\n"
                "  return String(r).toLowerCase() === 'auto' ? '自适应（跟随参考图 / 默认 16:9）' : r\n"
                "}\n\n"
                "function ratioBoxStyle(r: string): Record<string, string> {\n"
                "  if (String(r).toLowerCase() === 'auto') {\n"
                "    return { width: '12px', height: '10px', borderStyle: 'dashed' }\n"
                "  }\n"
                "  const [a, b] = String(r).split(':').map(Number)"
            ),
        ),
        AnchorEdit(
            rel_path="src/v2/GenOptionsV2.vue",
            desc="GenOptionsV2 add .v2-genopt__cell--auto CSS",
            marker=".v2-genopt__cell--auto {",
            old=(
                ".v2-genopt__opt--on,\n"
                ".v2-genopt__cell.v2-genopt__opt--on {"
            ),
            new=(
                ".v2-genopt__cell--auto {\n"
                "  grid-column: 1 / -1;\n"
                "  flex-direction: row;\n"
                "  justify-content: center;\n"
                "  gap: 7px;\n"
                "  padding: 8px 10px;\n"
                "}\n"
                ".v2-genopt__opt--on,\n"
                ".v2-genopt__cell.v2-genopt__opt--on {"
            ),
        ),
        # 6. shellChrome.ts: delegate to _patch_adaptive_aspect.ts
        AnchorEdit(
            rel_path="src/v2/shellChrome.ts",
            desc="shellChrome import adaptive aspect helpers",
            marker="bindAdaptivePreviewAspect",
            old="import { bindCardHeight, el, stopNativeAutoGrow } from '@/v2/shellCommon'",
            new=(
                "import { el, stopNativeAutoGrow } from '@/v2/shellCommon'\n"
                "import { bindAdaptiveCardHeight, bindAdaptivePreviewAspect, isUserPointerActive, onNextPointerRelease } from '@/v2/_patch_adaptive_aspect'"
            ),
        ),
        AnchorEdit(
            rel_path="src/v2/shellChrome.ts",
            desc="shellChrome use bindAdaptiveCardHeight + skipMeta option",
            marker="skipMeta?: boolean",
            old=(
                "  media?: { source: MediaSource; host?: HTMLElement }\n"
                "  lod?: boolean\n"
                "  manageHeight?: { min: number }\n"
                "}) {\n"
                "  const anyNode = node as any\n"
                "  const { scope, card, socketAnchor } = opts\n"
                "  const socketY = opts.socketY ?? 'center'\n\n"
                "  stopNativeAutoGrow(node)\n"
                "  if (opts.manageHeight) {\n"
                "    anyNode.__comfytvSyncHeight = bindCardHeight(node, {\n"
                "      scope, card, flexible: socketAnchor, min: opts.manageHeight.min, state: opts.state,\n"
                "    })\n"
                "  }"
            ),
            new=(
                "  media?: { source: MediaSource; host?: HTMLElement }\n"
                "  skipMeta?: boolean\n"
                "  lod?: boolean\n"
                "  manageHeight?: { min: number }\n"
                "}) {\n"
                "  const anyNode = node as any\n"
                "  const { scope, card, socketAnchor } = opts\n"
                "  const socketY = opts.socketY ?? 'center'\n"
                "  const resolveAnchor = () =>\n"
                "    socketAnchor.classList.contains('v2-al-host')\n"
                "      ? (socketAnchor.querySelector<HTMLElement>('.v2-al__preview') ?? socketAnchor)\n"
                "      : socketAnchor\n\n"
                "  stopNativeAutoGrow(node)\n"
                "  if (opts.manageHeight) {\n"
                "    anyNode.__comfytvSyncHeight = bindAdaptiveCardHeight(node, {\n"
                "      scope, card, flexible: socketAnchor, resolveFlexible: resolveAnchor, min: opts.manageHeight.min,\n"
                "    })\n"
                "  }"
            ),
        ),
        AnchorEdit(
            rel_path="src/v2/shellChrome.ts",
            desc="shellChrome attach bindAdaptivePreviewAspect",
            marker="bindAdaptivePreviewAspect(node,",
            old=(
                "    bindMediaMeta(state, opts.media, socketAnchor, scope)\n"
                "    if (opts.lod && opts.media) bindLodPoster(card, socketAnchor, state, opts.media.source, scope)"
            ),
            new=(
                "    if (!opts.skipMeta) bindMediaMeta(state, opts.media, socketAnchor, scope)\n"
                "    if (opts.lod && opts.media) bindLodPoster(card, socketAnchor, state, opts.media.source, scope)\n"
                "    if (opts.manageHeight && opts.media) bindAdaptivePreviewAspect(node, state, opts.media.source, socketAnchor, resolveAnchor, scope)"
            ),
        ),
        AnchorEdit(
            rel_path="src/v2/shellChrome.ts",
            desc="shellChrome resolveAnchor + defer slot nudge during pointer drag",
            marker="nudgeDeferred",
            old=(
                "  const syncSocketY = () => {\n"
                "    if (!root) return\n"
                "    scheduleMeasure(card, () => {\n"
                "      const r = root\n"
                "      if (!r || !card.isConnected) return null\n"
                "      const rootBox = r.getBoundingClientRect()\n"
                "      const box = socketAnchor.getBoundingClientRect()\n"
                "      if (!(rootBox.height > 0 && box.height > 0)) return null\n"
                "      const scale = rootBox.height / (r.offsetHeight || rootBox.height)\n"
                "      const mid = socketY === 'center'\n"
                "        ? box.height / 2\n"
                "        : Math.min(box.height * socketY.frac, socketY.cap)\n"
                "      const y = Math.round((box.top + mid - rootBox.top) / (scale || 1))\n"
                "      return () => {\n"
                "        r.style.setProperty('--v2-socket-y', `${y}px`)\n"
                "        if (Math.abs(y - nudgedY) >= 2) {\n"
                "          nudgedY = y\n"
                "          nudgeSlotAnchors(r)\n"
                "        }\n"
                "      }\n"
                "    })\n"
                "  }"
            ),
            new=(
                "  let nudgeDeferred = false\n"
                "  const syncSocketY = () => {\n"
                "    if (!root) return\n"
                "    scheduleMeasure(card, () => {\n"
                "      const r = root\n"
                "      if (!r || !card.isConnected) return null\n"
                "      const rootBox = r.getBoundingClientRect()\n"
                "      const box = resolveAnchor().getBoundingClientRect()\n"
                "      if (!(rootBox.height > 0 && box.height > 0)) return null\n"
                "      const scale = rootBox.height / (r.offsetHeight || rootBox.height)\n"
                "      const mid = socketY === 'center'\n"
                "        ? box.height / 2\n"
                "        : Math.min(box.height * socketY.frac, socketY.cap)\n"
                "      const y = Math.round((box.top + mid - rootBox.top) / (scale || 1))\n"
                "      return () => {\n"
                "        r.style.setProperty('--v2-socket-y', `${y}px`)\n"
                "        if (Math.abs(y - nudgedY) >= 2) {\n"
                "          if (isUserPointerActive()) {\n"
                "            if (!nudgeDeferred) {\n"
                "              nudgeDeferred = true\n"
                "              onNextPointerRelease(() => {\n"
                "                nudgeDeferred = false\n"
                "                if (r.isConnected) { nudgedY = y; nudgeSlotAnchors(r) }\n"
                "              })\n"
                "            }\n"
                "          } else {\n"
                "            nudgedY = y\n"
                "            nudgeSlotAnchors(r)\n"
                "          }\n"
                "        }\n"
                "      }\n"
                "    })\n"
                "  }"
            ),
        ),
        # 7. shellCssPreview.ts: exact fit cover & 92px floor (moved out of shellCss.ts in v1.18.9)
        AnchorEdit(
            rel_path="src/v2/shellCssPreview.ts",
            desc="shellCssPreview allow 92px floor and data-fit=exact cover",
            marker='[data-fit="exact"]',
            old=(
                ".v2-card[data-v2-height] .v2-preview { min-height: 0; }\n"
                ".v2-preview {\n"
                "  position: relative;\n"
                "  flex: 1 1 auto;\n"
                "  min-height: 170px;\n"
                "  border-radius: 12px;\n"
                "  overflow: visible;\n"
                "  cursor: grab;\n"
                "}"
            ),
            new=(
                ".v2-card[data-v2-height] .v2-preview { min-height: 92px; }\n"
                ".v2-preview {\n"
                "  position: relative;\n"
                "  flex: 1 1 auto;\n"
                "  min-height: 92px;\n"
                "  border-radius: 12px;\n"
                "  overflow: visible;\n"
                "  cursor: grab;\n"
                "}\n"
                '.v2-preview[data-fit="exact"] .v2-preview__img,\n'
                '.v2-preview[data-fit="exact"] .v2-mp__img,\n'
                '.v2-preview[data-fit="exact"] .v2-mp video,\n'
                '.v2-al__preview[data-fit="exact"] .v2-mp__img,\n'
                '.v2-al__preview[data-fit="exact"] .v2-mp video {\n'
                "  object-fit: cover;\n"
                "}"
            ),
        ),
        # 8. Enable 92px min height & adaptive aspect on Image/Video/AssetLoader/Picker shells
        AnchorEdit(
            rel_path="src/v2/imageBatchShell.ts",
            desc="imageBatchShell adaptive min height 92",
            marker="manageHeight: { min: 92 },",
            old=(
                "  bindShellChrome(node, {\n"
                "    scope, card, socketAnchor: preview, state: stageState, media: { source: 'batch' }, lod: true,\n"
                "    manageHeight: { min: 170 },\n"
                "  })"
            ),
            new=(
                "  bindShellChrome(node, {\n"
                "    scope, card, socketAnchor: preview, state: stageState, media: { source: 'batch' }, lod: true,\n"
                "    manageHeight: { min: 92 },\n"
                "  })"
            ),
        ),
        AnchorEdit(
            rel_path="src/v2/generatorV2.ts",
            desc="generatorV2 adaptive min height 92 for media",
            marker="manageHeight: { min: config.preview === 'text' ? 170 : 92 },",
            old=(
                "    bindShellChrome(node, {\n"
                "      scope, card, socketAnchor: preview, state: stageState,\n"
                "      media: config.preview === 'text' ? undefined : { source: 'batch' },\n"
                "      lod: true,\n"
                "      manageHeight: { min: 170 },\n"
                "    })"
            ),
            new=(
                "    bindShellChrome(node, {\n"
                "      scope, card, socketAnchor: preview, state: stageState,\n"
                "      media: config.preview === 'text' ? undefined : { source: 'batch' },\n"
                "      lod: true,\n"
                "      manageHeight: { min: config.preview === 'text' ? 170 : 92 },\n"
                "    })"
            ),
        ),
        AnchorEdit(
            rel_path="src/v2/AssetLoaderV2.vue",
            desc="AssetLoaderV2 expose media dimensions for adaptive preview",
            marker=":data-media-w=",
            old='        <div class="v2-al__preview" @pointerdown.stop @click="mediaType !== \'model\' && (open = true)">',
            new=(
                '        <div\n'
                '          class="v2-al__preview"\n'
                '          :data-has-media="previewUrl ? \'1\' : undefined"\n'
                '          :data-media-w="selectedAsset?.width || undefined"\n'
                '          :data-media-h="selectedAsset?.height || undefined"\n'
                '          @pointerdown.stop\n'
                '          @click="mediaType !== \'model\' && (open = true)"\n'
                '        >'
            ),
        ),
        AnchorEdit(
            rel_path="src/v2/loadersV2.ts",
            desc="loadersV2 enable adaptive height on image/video loaders",
            marker="manageHeight: cfg.kind === 'audio' ? undefined : { min: 92 },",
            old=(
                "    bindShellChrome(node, {\n"
                "      scope, card, socketAnchor: preview, state: stageState, media: { source: 'batch' },\n"
                "    })"
            ),
            new=(
                "    bindShellChrome(node, {\n"
                "      scope, card, socketAnchor: preview, state: stageState, media: { source: 'batch' },\n"
                "      manageHeight: cfg.kind === 'audio' ? undefined : { min: 92 },\n"
                "    })"
            ),
        ),
        AnchorEdit(
            rel_path="src/v2/loadersV2.ts",
            desc="loadersV2 enable adaptive height on asset image/video loaders",
            marker="const adaptiveVisual = mediaKind === 'image' || mediaKind === 'video'",
            old="  bindShellChrome(node, { scope, card, socketAnchor: embedAnchor, state: stageState })",
            new=(
                "  const adaptiveVisual = mediaKind === 'image' || mediaKind === 'video'\n"
                "  bindShellChrome(node, {\n"
                "    scope, card, socketAnchor: embedAnchor, state: stageState,\n"
                "    skipMeta: true,\n"
                "    media: adaptiveVisual ? { source: 'batch' } : undefined,\n"
                "    manageHeight: adaptiveVisual ? { min: 92 } : undefined,\n"
                "  })"
            ),
        ),
        AnchorEdit(
            rel_path="src/v2/poolPickersV2.ts",
            desc="poolPickersV2 enable adaptive height on image/video pickers",
            marker="manageHeight: previewKind === 'audio' ? undefined : { min: 92 },",
            old=(
                "    bindShellChrome(node, {\n"
                "      scope, card, socketAnchor: preview, state: stageState, media: { source: 'pool' }, lod: true,\n"
                "    })"
            ),
            new=(
                "    bindShellChrome(node, {\n"
                "      scope, card, socketAnchor: preview, state: stageState, media: { source: 'pool' }, lod: true,\n"
                "      manageHeight: previewKind === 'audio' ? undefined : { min: 92 },\n"
                "    })"
            ),
        ),
    ),
)

ALL_PATCHES: tuple[PatchSpec, ...] = (PATCH_APPEND_POOL, PATCH_ADAPTIVE_768P)


def load_config() -> dict[str, bool]:
    raw: dict[str, Any] = {}
    if CONFIG_PATH.is_file():
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                raw = data
        except Exception:
            raw = {}
    return {k: bool(raw.get(k, default)) for k, default in DEFAULT_CONFIG.items()}


def comfytv_version(target_dir: Path = COMFYTV_DIR) -> str:
    pkg = target_dir / "package.json"
    try:
        return str(json.loads(pkg.read_text(encoding="utf-8")).get("version") or "?")
    except Exception:
        return "?"


def _ensure_gitignore_keeps_init(target_dir: Path) -> None:
    """Ensure ComfyTV/.gitignore never hides __init__.py when synced via parent git repo."""
    gi = target_dir / ".gitignore"
    if not gi.is_file():
        return
    raw = gi.read_text(encoding="utf-8")
    if "!/__init__.py" in raw:
        return
    if "/_*.py" in raw:
        eol = "\r\n" if "\r\n" in raw else "\n"
        norm = raw.replace("\r\n", "\n").replace("\r", "\n").replace("/_*.py", "/_*.py\n!/__init__.py", 1)
        gi.write_bytes(norm.replace("\n", eol).encode("utf-8"))


def _apply_one_patch(spec: PatchSpec, target_dir: Path, dry_run: bool = False) -> dict[str, Any]:
    snapshots: dict[Path, bytes] = {}
    created_files: list[Path] = []
    applied_edits = 0
    already_present = 0

    try:
        # 1. Copy payload files
        payload_src_root = PAYLOADS_DIR / spec.patch_id
        for rel in spec.payload_files:
            src = payload_src_root / rel
            if not src.is_file():
                raise PatchAnchorError(f"缺少 payload 文件：{src}")
            dst = target_dir / rel
            if not dry_run:
                if dst.exists():
                    snapshots.setdefault(dst, dst.read_bytes())
                else:
                    created_files.append(dst)
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)

        # 2. Apply anchor edits
        in_memory: dict[Path, tuple[str, str]] = {}
        for edit in spec.edits:
            fpath = target_dir / edit.rel_path
            if not fpath.is_file():
                raise PatchAnchorError(f"{edit.rel_path} 不存在（{edit.desc}）")
            if fpath not in in_memory:
                raw_bytes = fpath.read_bytes()
                snapshots.setdefault(fpath, raw_bytes)
                raw_txt = raw_bytes.decode("utf-8")
                eol = "\r\n" if "\r\n" in raw_txt else "\n"
                in_memory[fpath] = (raw_txt.replace("\r\n", "\n").replace("\r", "\n"), eol)

            norm_txt, eol = in_memory[fpath]
            if edit.marker in norm_txt:
                already_present += 1
                continue
            count = norm_txt.count(edit.old)
            if count != 1:
                raise PatchAnchorError(
                    f"{edit.rel_path} 锚点匹配数={count}（期望 1），项：{edit.desc}"
                )
            in_memory[fpath] = (norm_txt.replace(edit.old, edit.new, 1), eol)
            applied_edits += 1

        if not dry_run:
            for fpath, (norm_txt, eol) in in_memory.items():
                fpath.write_bytes(norm_txt.replace("\n", eol).encode("utf-8"))

        return {
            "enabled": True,
            "applied": True,
            "skipped": False,
            "edits_applied": applied_edits,
            "edits_already_present": already_present,
            "touches_frontend": spec.touches_frontend,
            "error": "",
        }
    except Exception as exc:
        if not dry_run:
            for fpath, orig_bytes in snapshots.items():
                try:
                    fpath.write_bytes(orig_bytes)
                except OSError:
                    pass
            for created in created_files:
                try:
                    if created.exists():
                        created.unlink()
                except OSError:
                    pass
        return {
            "enabled": True,
            "applied": False,
            "skipped": True,
            "edits_applied": 0,
            "edits_already_present": 0,
            "touches_frontend": False,
            "error": str(exc),
        }


def apply_configured(
    target_dir: Path = COMFYTV_DIR,
    config_override: dict[str, bool] | None = None,
    dry_run: bool = False,
    write_state: bool = True,
) -> dict[str, Any]:
    cfg = dict(load_config())
    if config_override:
        for k, v in config_override.items():
            if k in DEFAULT_CONFIG:
                cfg[k] = bool(v)

    if not dry_run:
        _ensure_gitignore_keeps_init(target_dir)

    results: dict[str, Any] = {}
    needs_frontend_build = False
    any_skipped = False

    for spec in ALL_PATCHES:
        enabled = bool(cfg.get(spec.patch_id, False))
        if not enabled:
            results[spec.patch_id] = {
                "enabled": False,
                "applied": False,
                "skipped": False,
                "touches_frontend": False,
                "error": "",
            }
            continue
        res = _apply_one_patch(spec, target_dir, dry_run=dry_run)
        results[spec.patch_id] = res
        if res["applied"] and res["touches_frontend"]:
            needs_frontend_build = True
        if res["skipped"]:
            any_skipped = True

    state = {
        "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "comfytv_version": comfytv_version(target_dir),
        "needs_frontend_build": needs_frontend_build,
        "any_skipped": any_skipped,
        "patches": results,
    }
    if write_state and not dry_run:
        STATE_PATH.write_text(
            json.dumps(state, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    return state


def main(argv: list[str]) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    cmd = (argv[1] if len(argv) > 1 else "apply").lower()
    if cmd == "status":
        print(json.dumps({"config": load_config(), "state": json.loads(STATE_PATH.read_text(encoding="utf-8")) if STATE_PATH.is_file() else {}}, indent=2, ensure_ascii=False))
        return 0
    if cmd in ("apply", "check"):
        dry = cmd == "check"
        state = apply_configured(dry_run=dry, write_state=not dry)
        print(f"ComfyTV v{state['comfytv_version']} ({'dry-run check' if dry else 'apply'}):")
        for pid, info in state["patches"].items():
            if not info["enabled"]:
                print(f"  - [{pid}] 关闭（保持原版）")
            elif info["applied"]:
                print(f"  - [{pid}] ✅ 成功（新增钩子 {info['edits_applied']} 处，已有 {info['edits_already_present']} 处）")
            else:
                print(f"  - [{pid}] ⚠️ 锚点未命中已安全跳过：{info['error']}")
        return 1 if state["any_skipped"] else 0

    print("用法：python comfytv_patches/patcher.py apply|check|status")
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
