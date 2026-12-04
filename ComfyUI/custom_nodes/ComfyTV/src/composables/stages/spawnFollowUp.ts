import { IMAGE_VARIANT_PRESETS, type ImagePreset } from '@/composables/stages/imagePresets'
import { IMAGE_EDIT_PRESETS } from '@/composables/stages/imageEditPresets'
import { VIDEO_CHANGE_PRESETS } from '@/composables/stages/videoChangePresets'
import { AUDIO_CHANGE_PRESETS } from '@/composables/stages/audioChangePresets'
import { syncMediaTable } from '@/composables/stages/mediaOrderSync'
import { useStageStore, type StageKind, type ImagePickContext } from '@/stores/stageStore'
import { useAssetStore } from '@/stores/assetStore'
import { createAssetLoaderNode } from '@/composables/stages/assetLoaderNode'
import { app } from '@/lib/comfyApp'
import { findFreePos } from '@/composables/stages/placeFree'
import { extractFilenameFromUrl } from '@/utils/download'

const STAGE_CLASS_BY_KIND: Record<StageKind, string> = {
  text:           'ComfyTV.TextStage',
  image:          'ComfyTV.ImageStage',
  video:          'ComfyTV.VideoStage',
  audio:          'ComfyTV.AudioStage',
  panorama:       'ComfyTV.PanoramaStage',
  storyboard:     'ComfyTV.StoryboardStage',
  'image-batch':  'ComfyTV.ShotImagesStage',
  'image-picker': 'ComfyTV.ImagePickerStage',
  'audio-picker': 'ComfyTV.AudioPickerStage',
  'video-picker': 'ComfyTV.VideoPickerStage',
  timeline:       'ComfyTV.DirectorTimelineStage',
  model:          'ComfyTV.Model3DStage',
  material:       'ComfyTV.MaterialStage',
  custom:         'ComfyTV.CustomStage',
}

const TARGET_GROUP_BY_KIND: Record<StageKind, 'texts' | 'images' | 'videos' | 'models'> = {
  text:           'texts',
  image:          'images',
  video:          'videos',
  audio:          'videos',
  panorama:       'images',
  storyboard:     'texts',
  'image-batch':  'images',
  'image-picker': 'images',
  'audio-picker': 'videos',
  'video-picker': 'videos',
  timeline:       'images',
  model:          'models',
  material:       'images',
  custom:         'images',
}

export const PREFERRED_IMAGE_WORKFLOWS = [
  'Google Enterprise · Nano Banana 2.1 生图/多图融合',
  'Nano Banana 2.1',
  'Nano Banana',
]

export const PREFERRED_VIDEO_I2V_WORKFLOWS = [
  'Local Pika H3 Flex 6步 · 图生与首尾帧 (FLF2V)',
  'FLF2V',
  'Google Enterprise · Veo 3.1 云端生视频/首尾帧',
]

export function findFirstAutogrowSlot(node: any, groupPrefix: string): number {
  if (!node.inputs) return -1
  for (let i = 0; i < node.inputs.length; i++) {
    const n = String(node.inputs[i].name || '')
    if (n.startsWith(groupPrefix + '.')) return i
  }
  return -1
}

export function findNamedSlot(node: any, name: string): number {
  if (!node.inputs) return -1
  for (let i = 0; i < node.inputs.length; i++) {
    if (String(node.inputs[i].name || '') === name) return i
  }
  return -1
}

export function outputHasLinks(node: any, idx: number): boolean {
  const out = node?.outputs?.[idx]
  return !!(out?.links && out.links.length > 0)
}

export function createNodeAt(targetClass: string, pos: [number, number]): any | null {
  const win = window as any
  if (!win.LiteGraph?.createNode) {
    console.error('[ComfyTV/action] LiteGraph.createNode not available')
    return null
  }
  const node = win.LiteGraph.createNode(targetClass)
  if (!node) {
    console.error('[ComfyTV/action] createNode returned null for', targetClass)
    return null
  }
  const graph = (app as any)?.graph
  graph?.add(node)
  node.pos = findFreePos(graph, pos, [node.size?.[0] || 280, node.size?.[1] || 260], node)
  return node
}

function posRightOf(srcNode: any, dx: number = 60): [number, number] {
  return [
    (srcNode.pos?.[0] || 0) + (srcNode.size?.[0] || 280) + dx,
    srcNode.pos?.[1] || 0,
  ]
}

export function setWidget(node: any, name: string, value: any, fireCallback: boolean = true) {
  const w = node?.widgets?.find((wi: any) => wi.name === name)
  if (!w) return
  w.value = value
  if (fireCallback && name !== 'main_prompt') {
    try { w.callback?.(value) } catch { }
  }
}

export function pickPreferredWorkflow(node: any, candidates: string[]): string | null {
  const w = node?.widgets?.find((wi: any) => wi.name === 'workflow')
  if (!w) return null
  const rawVals = Array.isArray(w.options?.values) ? w.options.values.map(String) : []
  for (const cand of candidates) {
    const exact = rawVals.find((v: string) => v === cand)
    if (exact) {
      setWidget(node, 'workflow', exact)
      return exact
    }
    const sub = rawVals.find((v: string) => v.toLowerCase().includes(cand.toLowerCase()))
    if (sub) {
      setWidget(node, 'workflow', sub)
      return sub
    }
  }
  return w.value ? String(w.value) : null
}

export function applyPromptToSpawnedNode(newNode: any, prompt: string) {
  try { syncMediaTable(newNode) } catch { }
  setWidget(newNode, 'main_prompt', prompt, false)
  const store = useStageStore()
  const state = store.getStage(newNode)
  if (state) state.mainPrompt = prompt
}

function inheritAspectRatioIfValid(srcNode: any, dstNode: any) {
  const srcRatio = srcNode?.widgets?.find((wi: any) => wi.name === 'aspect_ratio')?.value
  if (!srcRatio) return
  const dstW = dstNode?.widgets?.find((wi: any) => wi.name === 'aspect_ratio')
  if (!dstW) return
  const vals = Array.isArray(dstW.options?.values) ? dstW.options.values.map(String) : []
  if (vals.length === 0 || vals.includes(String(srcRatio))) {
    setWidget(dstNode, 'aspect_ratio', String(srcRatio))
  }
}

function stampLineage(srcNode: any, newNode: any) {
  const store = useStageStore()
  const srcState = store.getStage(srcNode)
  const parentId = srcState?.outputId
  if (parentId != null && parentId > 0) {
    setWidget(newNode, 'parent_output_id', parentId, false)
  }
}

function wireAndSeed(srcNode: any, newNode: any, preset: ImagePreset, srcSlot: number = 0) {
  let slot = -1
  if (preset.inputSocket) {
    slot = findNamedSlot(newNode, preset.inputSocket)
  } else if (preset.inputAutogrowGroup) {
    slot = findFirstAutogrowSlot(newNode, preset.inputAutogrowGroup)
  }
  if (slot < 0) {
    console.warn('[ComfyTV/preset]', preset.id, 'no target slot on',
                 newNode.comfyClass, 'inputs=', newNode.inputs?.map((i: any) => i.name))
  } else {
    srcNode.connect(srcSlot, newNode, slot)
  }

  if (preset.widgets) {
    for (const [name, value] of Object.entries(preset.widgets)) {
      if (name === 'main_prompt') continue
      setWidget(newNode, name, value)
    }
    if ('main_prompt' in preset.widgets) {
      applyPromptToSpawnedNode(newNode, String(preset.widgets.main_prompt ?? ''))
    }
  }

  stampLineage(srcNode, newNode)
}

function spawnImagePreset(srcNode: any, preset: ImagePreset, srcSlot: number = 0) {
  const store = useStageStore()

  if (preset.multiTargetClasses && preset.multiTargetClasses.length) {
    const baseX = (srcNode.pos?.[0] || 0) + (srcNode.size?.[0] || 280) + 60
    const baseY = srcNode.pos?.[1] || 0
    const rowGap = 60
    let rowY = baseY
    preset.multiTargetClasses.forEach((cls) => {
      const newNode = createNodeAt(cls, [baseX, rowY])
      if (!newNode) return
      wireAndSeed(srcNode, newNode, preset, srcSlot)
      rowY += (newNode.size?.[1] || 260) + rowGap
    })
    store.notifyDownstream()
    return
  }

  const targetClass = preset.targetClass ?? STAGE_CLASS_BY_KIND.image
  const newNode = createNodeAt(targetClass, posRightOf(srcNode))
  if (!newNode) return
  wireAndSeed(srcNode, newNode, preset, srcSlot)
  store.notifyDownstream()
}

export function spawnConsumingNode(srcNode: any, targetClass: string, inputSlotName: string, srcSlot: number = 0) {
  const newNode = createNodeAt(targetClass, posRightOf(srcNode))
  if (!newNode) return null
  const slot = findNamedSlot(newNode, inputSlotName)
  if (slot < 0) {
    console.warn('[ComfyTV/action] target', targetClass, 'has no', inputSlotName, 'slot',
                 'inputs=', newNode.inputs?.map((i: any) => i.name))
    return newNode
  }
  srcNode.connect(srcSlot, newNode, slot)
  stampLineage(srcNode, newNode)
  return newNode
}

function spawnQuickToVideo(srcNode: any, srcSlot: number = 0) {
  const store = useStageStore()
  const vid = createNodeAt('ComfyTV.VideoStage', posRightOf(srcNode))
  if (!vid) return
  const slot = findFirstAutogrowSlot(vid, 'images')
  if (slot >= 0) srcNode.connect(srcSlot, vid, slot)
  pickPreferredWorkflow(vid, PREFERRED_VIDEO_I2V_WORKFLOWS)
  inheritAspectRatioIfValid(srcNode, vid)
  setWidget(vid, 'resolution', '768P')
  setWidget(vid, 'duration_s', 5)
  applyPromptToSpawnedNode(
    vid,
    `For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) is fully referenced.\n\n`
    + `integrated_multimodal_description: [Shot 1] 电影级实拍质感，严格承接首帧 <Picture 1> 的人物五官、服装与空间光影。摄像机缓慢平稳向前推近（slow push in），主体眼神微动并完成连贯自然的动作反馈，发丝与衣摆随动作惯性微微摆动，保持人物身份与服装全程一致无漂移。\n\n`
    + `overall_soundscape: 真实自然的空间立体声环境底噪与动作同步物理拟音（Foley）。\n\n`
    + `non_diegetic_music: N/A`,
  )
  stampLineage(srcNode, vid)
  store.notifyDownstream()
}

function spawnQuickTailFrame(srcNode: any, srcSlot: number = 0) {
  const store = useStageStore()
  const img = createNodeAt('ComfyTV.ImageStage', posRightOf(srcNode))
  if (!img) return
  const slot = findFirstAutogrowSlot(img, 'images')
  if (slot >= 0) srcNode.connect(srcSlot, img, slot)
  pickPreferredWorkflow(img, PREFERRED_IMAGE_WORKFLOWS)
  inheritAspectRatioIfValid(srcNode, img)
  setWidget(img, 'resolution', '2K')
  applyPromptToSpawnedNode(
    img,
    `严格保持 @image_1 中人物的面部骨相五官、发型服装、场景空间透视与主光色温方向完全不变，将画面时间自然向后推演约 5 秒后的连贯动作定格尾帧：主体顺势推进完成下一阶段动作并自然定格，ARRI 电影摄影机实拍质感，全画幅满铺构图，无上下黑边，无文字水印。`,
  )
  stampLineage(srcNode, img)
  store.notifyDownstream()
}

function spawnQuickCharSheet(srcNode: any, srcSlot: number = 0) {
  const store = useStageStore()
  const img = createNodeAt('ComfyTV.ImageStage', posRightOf(srcNode))
  if (!img) return
  const slot = findFirstAutogrowSlot(img, 'images')
  if (slot >= 0) srcNode.connect(srcSlot, img, slot)
  pickPreferredWorkflow(img, PREFERRED_IMAGE_WORKFLOWS)
  setWidget(img, 'aspect_ratio', '16:9')
  setWidget(img, 'resolution', '2K')
  applyPromptToSpawnedNode(
    img,
    `工业级影视角色全套设定卡（16:9 横构图）：严格提取并锁死 @image_1 中角色的面部骨相五官、发型发色与全身服装配饰特征。画面左半幅为胸部以上高清特写主图，下方整齐并排 3 个微表情小图（沉静冷峻、专注凝视、克制浅笑）；右半幅等高并排展示同一角色的全身正面、正侧面、正背面标准站姿三视图。纯白干净无杂物影棚背景，全画幅满铺无黑边，严禁出现任何文字标注、字母、水印或分割边框。`,
  )
  stampLineage(srcNode, img)
  store.notifyDownstream()
}

const RELIGHT_WORKFLOW_LABEL = 'Flux2 Klein Relight'

function spawnRelightPair(srcNode: any, srcSlot: number) {
  const store = useStageStore()

  const relight = createNodeAt('ComfyTV.RelightStage', posRightOf(srcNode))
  if (!relight) return

  const img = createNodeAt('ComfyTV.ImageStage', posRightOf(relight))
  if (!img) return
  setWidget(img, 'workflow', RELIGHT_WORKFLOW_LABEL)

  const s0 = findFirstAutogrowSlot(img, 'images')
  if (s0 >= 0) {
    srcNode.connect(srcSlot, img, s0)
  } else {
    console.warn('[ComfyTV/relight] new ImageStage has no images autogrow slot')
  }

  const wireSecond = (attempt = 0) => {
    const s1 = findNamedSlot(img, 'images.image1')
    if (s1 >= 0) {
      relight.connect(0, img, s1)
      store.notifyDownstream()
      return
    }
    if (attempt < 10) setTimeout(() => wireSecond(attempt + 1), 50)
    else console.warn('[ComfyTV/relight] images.image1 never appeared on new ImageStage')
  }
  wireSecond()

  stampLineage(srcNode, img)
  store.notifyDownstream()
}

function spawnExtendVideo(srcNode: any) {
  const store = useStageStore()
  const extract = createNodeAt('ComfyTV.VideoExtractFrameStage', posRightOf(srcNode))
  if (!extract) return
  const extractInSlot = findNamedSlot(extract, 'video')
  if (extractInSlot >= 0) srcNode.connect(0, extract, extractInSlot)
  stampLineage(srcNode, extract)

  const newVideo = createNodeAt('ComfyTV.VideoStage', posRightOf(extract))
  if (!newVideo) return
  const imageSlot = findFirstAutogrowSlot(newVideo, 'images')
  if (imageSlot >= 0) extract.connect(0, newVideo, imageSlot)
  pickPreferredWorkflow(newVideo, PREFERRED_VIDEO_I2V_WORKFLOWS)
  inheritAspectRatioIfValid(srcNode, newVideo)
  setWidget(newVideo, 'resolution', '768P')
  setWidget(newVideo, 'duration_s', 5)
  applyPromptToSpawnedNode(
    newVideo,
    `For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) is fully referenced.\n\n`
    + `integrated_multimodal_description: [Shot 1] 无缝承接上一段镜头末帧 <Picture 1> 的画面构图、人物动态与光影方向，动作自然连贯向后延续推进，机位平稳跟随，保持人物五官与服装完全一致。\n\n`
    + `overall_soundscape: 自然延续上一镜头的现场环境底噪与动作同步拟音（Foley）。\n\n`
    + `non_diegetic_music: N/A`,
  )
  stampLineage(srcNode, newVideo)

  store.notifyDownstream()
}

function spawnExtendImage(srcNode: any) {
  const store = useStageStore()
  const extract = createNodeAt('ComfyTV.VideoExtractFrameStage', posRightOf(srcNode))
  if (!extract) return
  const extractInSlot = findNamedSlot(extract, 'video')
  if (extractInSlot >= 0) srcNode.connect(0, extract, extractInSlot)
  stampLineage(srcNode, extract)

  const newImg = createNodeAt('ComfyTV.ImageStage', posRightOf(extract))
  if (!newImg) return
  const imageSlot = findFirstAutogrowSlot(newImg, 'images')
  if (imageSlot >= 0) extract.connect(0, newImg, imageSlot)
  pickPreferredWorkflow(newImg, PREFERRED_IMAGE_WORKFLOWS)
  inheritAspectRatioIfValid(srcNode, newImg)
  setWidget(newImg, 'resolution', '2K')
  applyPromptToSpawnedNode(
    newImg,
    `严格承接上一段视频末帧 @image_1 的人物外貌、服装与场景空间光影，在此基础上调整构图/推进新动作瞬间以作为下一镜起始帧：全画幅满铺构图，无上下黑边，无文字水印。`,
  )
  stampLineage(srcNode, newImg)

  store.notifyDownstream()
}

function spawnPanoramaView(srcNode: any, mode: 'current' | 'four' | 'twelve') {
  if (mode === 'current') {
    spawnConsumingNode(srcNode, 'ComfyTV.PanoramaCurrentViewStage', 'panorama')
    return
  }
  const node = spawnConsumingNode(srcNode, 'ComfyTV.PanoramaMultiViewStage', 'panorama')
  if (!node) return
  setWidget(node, 'view_count', mode === 'four' ? 4 : 12)
}

export async function spawnAssetImageLoader(srcNode: any, url: string, label?: string, mediaType: string = 'image') {
  const assetStore = useAssetStore()
  await assetStore.hydrate()
  let asset = assetStore.byPayloadUrl(url) ?? null
  if (!asset) {
    asset = await assetStore.create({
      name: extractFilenameFromUrl(url)?.replace(/\.[^.]+$/, '') || label || mediaType,
      payload_url: url,
      media_type: mediaType,
      category_ids: [],
    })
  }
  if (!asset) {
    console.error('[ComfyTV/action] load-asset: could not add', mediaType, 'to library', url)
    return
  }
  const newNode = createAssetLoaderNode(asset, posRightOf(srcNode))
  if (!newNode) return
  useStageStore().notifyDownstream()
}

type SpawnHandler = (srcNode: any, context?: ImagePickContext) => void

function makeImageActionHandlers(srcSlot: number): Record<string, SpawnHandler> {
  return {
    'quick:to-video':   src => spawnQuickToVideo(src, srcSlot),
    'quick:tail-frame': src => spawnQuickTailFrame(src, srcSlot),
    'quick:char-sheet': src => spawnQuickCharSheet(src, srcSlot),
    'panorama':   src => spawnConsumingNode(src, 'ComfyTV.PanoramaStage',   'image', srcSlot),
    'multiangle': src => spawnConsumingNode(src, 'ComfyTV.MultiangleStage', 'image', srcSlot),
    'relight':    src => spawnRelightPair(src, srcSlot),
    'material':   src => spawnConsumingNode(src, 'ComfyTV.MaterialStage',   'image', srcSlot),
    ...Object.fromEntries(
      IMAGE_VARIANT_PRESETS.map(p => [
        `preset:${p.id}`,
        (src: any) => spawnImagePreset(src, p, srcSlot),
      ]),
    ),
    ...Object.fromEntries(
      IMAGE_EDIT_PRESETS.map(p => [
        `edit:${p.id}`,
        (src: any) => spawnImagePreset(src, p, srcSlot),
      ]),
    ),
  }
}

const imageActionHandlers      = makeImageActionHandlers(0)
const imageBatchActionHandlers = makeImageActionHandlers(1)

const PRODUCT_SHOT_PRESET: ImagePreset = {
  id: 'product-shot',
  icon: 'pi pi-camera',
  category: 'imageVariant',
  targetClass: 'ComfyTV.ImageEditStage',
  inputAutogrowGroup: 'images',
  widgets: {
    workflow: 'Qwen Edit 2511',
    main_prompt: "Turn this 3D viewport render into a professional product "
      + 'photograph on a clean light-gray studio backdrop with soft diffused '
      + "lighting and a subtle ground reflection. Keep the subject's colors, "
      + 'materials and pose exactly as they are.',
  },
}

const videoActionHandlers: Record<string, SpawnHandler> = {
  'extend': src => spawnExtendVideo(src),
  'extend-image': src => spawnExtendImage(src),
  ...Object.fromEntries(
    VIDEO_CHANGE_PRESETS.map(p => [
      `change:${p.id}`,
      (src: any) => spawnImagePreset(src, p),
    ]),
  ),
}

const audioActionHandlers: Record<string, SpawnHandler> = Object.fromEntries(
  AUDIO_CHANGE_PRESETS.map(p => [
    `change:${p.id}`,
    (src: any) => spawnImagePreset(src, p),
  ]),
)

const SPAWN_HANDLERS: Partial<Record<StageKind, Record<string, SpawnHandler>>> = {
  image: imageActionHandlers,
  'image-picker': imageActionHandlers,
  'image-batch': imageBatchActionHandlers,
  model: {
    'product-shot': src => spawnImagePreset(src, PRODUCT_SHOT_PRESET, 1),
  },
  video: videoActionHandlers,
  'video-picker': videoActionHandlers,
  audio: audioActionHandlers,
  'audio-picker': audioActionHandlers,
  panorama: {
    'view-current': src => spawnPanoramaView(src, 'current'),
    'view-four':    src => spawnPanoramaView(src, 'four'),
    'view-twelve':  src => spawnPanoramaView(src, 'twelve'),
  },
}

export function spawnFollowUpStage(
  srcNode: any,
  srcKind: StageKind,
  actionId: string,
  context?: ImagePickContext,
) {
  const handler = SPAWN_HANDLERS[srcKind]?.[actionId]
  if (handler) {
    handler(srcNode, context)
    return
  }

  const targetClass = STAGE_CLASS_BY_KIND[srcKind]
  const targetGroup = TARGET_GROUP_BY_KIND[srcKind]

  const newNode = createNodeAt(targetClass, posRightOf(srcNode))
  if (!newNode) return

  const targetSlot = findFirstAutogrowSlot(newNode, targetGroup)
  if (targetSlot < 0) {
    console.warn('[ComfyTV/action] no autogrow slot for', targetGroup,
                 'on new', targetClass,
                 'inputs=', newNode.inputs?.map((i: any) => i.name))
    return
  }
  srcNode.connect(0, newNode, targetSlot)
  stampLineage(srcNode, newNode)
}
