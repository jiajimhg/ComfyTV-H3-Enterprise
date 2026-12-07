import { prefs } from './prefs.js'

const PREFERRED_IMAGE_WORKFLOWS = [
  'Google Enterprise · Nano Banana 2.1 生图/多图融合',
  'Nano Banana 2.1',
  'Nano Banana',
]

export function videoWorkflowCandidates(engineId) {
  if (engineId === 'omni12') {
    return ['Google Enterprise · Gemini Omni 1.2 Flash 云端生视频 (3-15s/4K)', 'Omni 1.2', 'Veo 3.1']
  }
  if (engineId === 'veo31') {
    return ['Google Enterprise · Veo 3.1 云端生视频/首尾帧', 'Veo 3.1']
  }
  if (engineId === 'h3-full') {
    return ['Local MiniMax H3 · 20步精修 图生与首尾帧 (FLF2V)', '20步精修', 'FLF2V']
  }
  return ['Local Pika H3 Flex 6步 · 图生与首尾帧 (FLF2V)', 'FLF2V']
}

export function getSelectedNode(app) {
  const sel = app?.canvas?.selected_nodes
  if (!sel) return null
  const nodes = Object.values(sel).filter(Boolean)
  return nodes.length > 0 ? nodes[nodes.length - 1] : null
}

export function detectNodeScope(node) {
  if (!node) return 'none'
  const cls = String(node.comfyClass || node.type || '')
  if (cls === 'ComfyTV.SpeechStage') return 'speech'
  if (cls === 'ComfyTV.VideoStage' || cls === 'ComfyTV.VideoPickerStage') return 'video'
  if (
    cls === 'ComfyTV.ImageStage'
    || cls === 'ComfyTV.ImageEditStage'
    || cls === 'ComfyTV.ImagePickerStage'
    || cls === 'ComfyTV.CutoutStage'
    || cls === 'ComfyTV.StoryboardStage'
  ) {
    return 'image'
  }
  if (cls.startsWith('ComfyTV.')) return 'image'
  return findPromptWidget(node) ? 'native' : 'none'
}

export function getWidget(node, name) {
  return node?.widgets?.find((w) => w?.name === name) ?? null
}

export function findPromptWidget(node) {
  if (!node?.widgets?.length) return null
  const preferred = ['main_prompt', 'prompt', 'text', 'positive', 'clip_l', 't5xxl']
  for (const name of preferred) {
    const w = node.widgets.find((wi) => wi?.name === name)
    if (w) return w
  }
  return node.widgets.find((wi) => wi?.type === 'customtext' || (wi?.type === 'string' && typeof wi.value === 'string')) ?? null
}

export function readWidgetStr(node, name) {
  const w = getWidget(node, name)
  return w ? String(w.value ?? '') : ''
}

export function writeWidget(app, node, name, value) {
  const w = getWidget(node, name)
  if (!w) return false
  w.value = value
  try {
    w.callback?.(value, app?.canvas, node)
  } catch {}
  try {
    node.setDirtyCanvas?.(true, true)
    app?.graph?.setDirtyCanvas?.(true, true)
  } catch {}
  return true
}

export function writePromptToNode(app, node, text) {
  const w = findPromptWidget(node)
  if (!w) return false
  w.value = text
  try {
    w.callback?.(text, app?.canvas, node)
  } catch {}
  try {
    node.setDirtyCanvas?.(true, true)
    app?.graph?.setDirtyCanvas?.(true, true)
  } catch {}
  return true
}

export function hasTagInText(text, token) {
  const norm = String(text || '').trim()
  const tok = String(token || '').trim()
  if (!norm || !tok) return false
  return norm.includes(tok)
}

export function toggleTagInText(text, token) {
  const raw = String(text || '').trim()
  const tok = String(token || '').trim()
  if (!tok) return raw
  if (raw.includes(tok)) {
    return raw
      .replace(new RegExp(`([，,\\s]*)${tok.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}([，,\\s]*)`, 'g'), (m, a, b) => (a && b ? '，' : ''))
      .replace(/^[，,\s]+|[，,\s]+$/g, '')
  }
  if (!raw) return tok
  const sep = /[，,。；;\n]$/.test(raw) ? '' : '，'
  return `${raw}${sep}${tok}`
}

export function applyTemplateToText(currentText, template) {
  const subject = String(currentText || '').trim() || '主角在电影级光影环境中完成关键动作'
  return template.includes('{subject}')
    ? template.replaceAll('{subject}', subject)
    : (currentText ? `${currentText.trim()}\n\n${template}` : template)
}

function extractUrlFromOutputObj(outObj, pickedIndex = 1) {
  if (!outObj || typeof outObj !== 'object') return ''
  // ComfyTV stage outputs
  const picked = Array.isArray(outObj.picked) ? outObj.picked[0] : outObj.picked
  if (typeof picked === 'string' && picked.includes('/view?')) return picked
  const out0 = Array.isArray(outObj.output) ? outObj.output[0] : outObj.output
  if (typeof out0 === 'string') {
    if (out0.includes('/view?')) return out0
    if (out0.trim().startsWith('{')) {
      try {
        const parsed = JSON.parse(out0)
        const arr = parsed?.images
        if (Array.isArray(arr) && arr.length > 0) {
          const idx = Math.max(0, Math.min(arr.length - 1, (Number(pickedIndex) || 1) - 1))
          return String(arr[idx]?.image_url || arr[0]?.image_url || '')
        }
      } catch {}
    }
  }
  // Standard ComfyUI SaveImage / PreviewImage outputs
  if (Array.isArray(outObj.images) && outObj.images.length > 0) {
    const im = outObj.images[0]
    if (im?.filename) {
      const qs = new URLSearchParams({
        filename: String(im.filename),
        type: String(im.type || 'output'),
      })
      if (im.subfolder) qs.set('subfolder', String(im.subfolder))
      return `/view?${qs.toString()}`
    }
  }
  return ''
}

function extractUrlFromNode(app, srcNode) {
  if (!srcNode) return ''
  // 1. Check node.properties pool (accumulating ImageStage)
  const poolRaw = srcNode.properties?.comfytv_image_pool
  if (typeof poolRaw === 'string' && poolRaw.trim().startsWith('{')) {
    try {
      const parsed = JSON.parse(poolRaw)
      const arr = parsed?.images
      if (Array.isArray(arr) && arr.length > 0) {
        const selIdx = Number(getWidget(srcNode, 'selected_index')?.value) || 1
        const idx = Math.max(0, Math.min(arr.length - 1, selIdx - 1))
        const u = String(arr[idx]?.image_url || arr[0]?.image_url || '')
        if (u) return u
      }
    } catch {}
  }
  // 2. Check app.nodeOutputs
  const outObj = app?.nodeOutputs?.[String(srcNode.id)] ?? app?.nodeOutputs?.[srcNode.id]
  const selIdx = Number(getWidget(srcNode, 'selected_index')?.value) || 1
  const fromOut = extractUrlFromOutputObj(outObj, selIdx)
  if (fromOut) return fromOut
  // 3. Check LoadImage / ImageLoader widget
  const imgW = getWidget(srcNode, 'image')
  if (imgW && typeof imgW.value === 'string' && imgW.value.trim()) {
    const val = imgW.value.trim()
    const slash = val.lastIndexOf('/')
    const qs = new URLSearchParams({
      filename: slash >= 0 ? val.slice(slash + 1) : val,
      type: 'input',
    })
    if (slash >= 0) qs.set('subfolder', val.slice(0, slash))
    return `/view?${qs.toString()}`
  }
  // 4. Check rendered <img> elements inside node DOM or node.imgs
  if (Array.isArray(srcNode.imgs) && srcNode.imgs.length > 0) {
    const s = String(srcNode.imgs[0]?.src || '')
    const m = s.match(/(\/view\?[^#]+)/)
    if (m) return m[1]
  }
  const dom = document.querySelector(`.lg-node[data-node-id="${srcNode.id}"] img`)
  if (dom?.src) {
    const m = String(dom.src).match(/(\/view\?[^#]+)/)
    if (m) return m[1]
  }
  return ''
}

export function collectConnectedImageUrls(app, node) {
  const graph = app?.graph
  if (!graph || !node?.inputs?.length) return []
  const urls = []
  for (const inp of node.inputs) {
    if (inp?.link == null) continue
    const name = String(inp.name || '').toLowerCase()
    const type = String(inp.type || '').toUpperCase()
    if (!type.includes('IMAGE') && !name.includes('image')) continue
    const link = typeof graph.links?.get === 'function'
      ? graph.links.get(inp.link)
      : (graph.links?.[inp.link] ?? graph.getLink?.(inp.link))
    if (!link) continue
    const srcNode = graph.getNodeById?.(link.origin_id)
    const url = extractUrlFromNode(app, srcNode)
    if (url && !urls.includes(url)) urls.push(url)
    if (urls.length >= 4) break
  }
  return urls
}

function findFirstAutogrowSlot(node, groupPrefix) {
  if (!node?.inputs) return -1
  for (let i = 0; i < node.inputs.length; i++) {
    if (String(node.inputs[i].name || '').startsWith(groupPrefix + '.')) return i
  }
  return -1
}

function findNamedSlot(node, name) {
  if (!node?.inputs) return -1
  for (let i = 0; i < node.inputs.length; i++) {
    if (String(node.inputs[i].name || '') === name) return i
  }
  return -1
}

function pickPreferredWorkflow(app, node, candidates) {
  const w = getWidget(node, 'workflow')
  if (!w) return null
  const vals = Array.isArray(w.options?.values) ? w.options.values.map(String) : []
  for (const cand of candidates) {
    const exact = vals.find((v) => v === cand)
    if (exact) {
      writeWidget(app, node, 'workflow', exact)
      return exact
    }
    const sub = vals.find((v) => v.toLowerCase().includes(cand.toLowerCase()))
    if (sub) {
      writeWidget(app, node, 'workflow', sub)
      return sub
    }
  }
  return w.value ? String(w.value) : null
}

function pickValidComboValue(app, node, widgetName, preferredValues) {
  const w = getWidget(node, widgetName)
  if (!w) return
  const vals = Array.isArray(w.options?.values) ? w.options.values.map(String) : []
  for (const cand of preferredValues) {
    if (vals.length === 0 || vals.includes(cand)) {
      writeWidget(app, node, widgetName, cand)
      return
    }
  }
}

function createNodeRaw(app, targetClass, pos, title) {
  const lg = window.LiteGraph
  if (!lg?.createNode) return null
  const node = lg.createNode(targetClass)
  if (!node) return null
  app?.graph?.add(node)
  node.pos = [pos[0], pos[1]]
  if (title) node.title = title
  return node
}

function centerCanvasOnRect(app, x, y, w, h) {
  try {
    const canvas = app?.canvas
    const ds = canvas?.ds
    const el = canvas?.canvas
    if (!ds || !el) return
    const viewW = el.clientWidth || window.innerWidth
    const viewH = el.clientHeight || window.innerHeight
    const scale = Math.max(0.28, Math.min(0.85, Math.min((viewW * 0.8) / w, (viewH * 0.82) / h)))
    ds.scale = scale
    ds.offset[0] = (viewW / scale - w) / 2 - x
    ds.offset[1] = (viewH / scale - h) / 2 - y
    canvas.setDirty(true, true)
  } catch {}
}

async function wireVideosIntoConcat(videoNodes, concatNode) {
  for (let i = 0; i < videoNodes.length; i++) {
    const vNode = videoNodes[i]
    const slotName = `videos.video${i}`
    let slotIdx = findNamedSlot(concatNode, slotName)
    if (slotIdx < 0 && i === 0) slotIdx = findFirstAutogrowSlot(concatNode, 'videos')
    for (let retry = 0; slotIdx < 0 && retry < 10; retry++) {
      await new Promise((r) => setTimeout(r, 45))
      slotIdx = findNamedSlot(concatNode, slotName)
    }
    if (slotIdx >= 0) vNode.connect(0, concatNode, slotIdx)
  }
}

function computeBasePos(app) {
  const nodes = app?.graph?._nodes ?? []
  if (nodes.length === 0) return [140, 140]
  let maxRight = -Infinity
  let minTop = Infinity
  for (const n of nodes) {
    const r = (n.pos?.[0] ?? 0) + (n.size?.[0] ?? 360)
    const top = n.pos?.[1] ?? 0
    if (r > maxRight) maxRight = r
    if (top < minTop) minTop = top
  }
  return [Math.round(maxRight + 180), Math.round(Number.isFinite(minTop) ? minTop : 140)]
}

export async function buildBreakdownOnCanvas(app, data, opts) {
  const { aspectRatio, durationS, videoEngine, lockCharacter, addConcatNode } = opts
  const [baseX, baseY] = computeBasePos(app)
  const isPortrait = ['9:16', '3:4', '2:3', '4:5'].includes(aspectRatio)
  const isSquare = aspectRatio === '1:1'
  const COL_GAP = 540
  const ROW_GAP = isPortrait ? 900 : isSquare ? 760 : 660
  const shots = Array.isArray(data.shots) ? data.shots : []
  const wfCandidates = videoWorkflowCandidates(videoEngine)
  const isCloudVideo = videoEngine === 'veo31' || videoEngine === 'omni12'

  const useCharCard = lockCharacter
    && Boolean(data.has_recurring_character)
    && Boolean(String(data.character_sheet_prompt || '').trim())

  let charNode = null
  if (useCharCard) {
    const charY = baseY + Math.round(((shots.length - 1) * ROW_GAP) / 2)
    charNode = createNodeRaw(
      app,
      'ComfyTV.ImageStage',
      [baseX, charY],
      String(data.character_anchor_name || '🎭 主角一致性设定总卡'),
    )
    if (charNode) {
      pickPreferredWorkflow(app, charNode, PREFERRED_IMAGE_WORKFLOWS)
      pickValidComboValue(app, charNode, 'aspect_ratio', ['16:9'])
      pickValidComboValue(app, charNode, 'resolution', ['2K', '1080P'])
      writePromptToNode(app, charNode, String(data.character_sheet_prompt))
    }
  }

  const imgColX = charNode ? baseX + COL_GAP : baseX
  const vidColX = imgColX + COL_GAP
  const spawnedVideos = []

  for (let i = 0; i < shots.length; i++) {
    const s = shots[i]
    const rowY = baseY + i * ROW_GAP
    const shotLabel = s.title || `镜${i + 1}`

    const imgNode = createNodeRaw(app, 'ComfyTV.ImageStage', [imgColX, rowY], `🖼️ ${shotLabel} · 首帧`)
    if (imgNode) {
      if (charNode) {
        const inSlot = findFirstAutogrowSlot(imgNode, 'images')
        if (inSlot >= 0) charNode.connect(1, imgNode, inSlot)
      }
      pickPreferredWorkflow(app, imgNode, PREFERRED_IMAGE_WORKFLOWS)
      pickValidComboValue(app, imgNode, 'aspect_ratio', [aspectRatio, '16:9'])
      pickValidComboValue(app, imgNode, 'resolution', ['2K', '1080P'])
      writePromptToNode(app, imgNode, String(s.image_prompt || ''))
    }

    const vidNode = createNodeRaw(app, 'ComfyTV.VideoStage', [vidColX, rowY], `🎬 ${shotLabel} · 视频`)
    if (vidNode) {
      if (imgNode) {
        const vInSlot = findFirstAutogrowSlot(vidNode, 'images')
        if (vInSlot >= 0) imgNode.connect(1, vidNode, vInSlot)
      }
      pickPreferredWorkflow(app, vidNode, wfCandidates)
      const cloudRatio = isPortrait ? '9:16' : '16:9'
      pickValidComboValue(app, vidNode, 'aspect_ratio', isCloudVideo ? [cloudRatio] : ['Auto', aspectRatio, '16:9'])
      pickValidComboValue(app, vidNode, 'resolution', isCloudVideo ? ['1080P', '720P'] : ['768P', '720P'])
      writeWidget(app, vidNode, 'duration_s', Number(s.duration_s) || durationS)
      writePromptToNode(app, vidNode, String(s.video_prompt || ''))
      spawnedVideos.push(vidNode)
    }
  }

  let totalCols = charNode ? 3 : 2
  if (addConcatNode && spawnedVideos.length >= 2) {
    const concatX = vidColX + COL_GAP
    const concatY = baseY + Math.round(((shots.length - 1) * ROW_GAP) / 2)
    const concatNode = createNodeRaw(app, 'ComfyTV.VideoConcatStage', [concatX, concatY], '🎞️ 全片一键拼接成片')
    if (concatNode) {
      totalCols += 1
      await wireVideosIntoConcat(spawnedVideos, concatNode)
    }
  }

  centerCanvasOnRect(app, baseX, baseY, totalCols * COL_GAP, Math.max(600, shots.length * ROW_GAP))
  app?.graph?.setDirtyCanvas?.(true, true)
  return shots.length
}

export function spawnSpeechChainOnCanvas(app) {
  const [baseX, baseY] = computeBasePos(app)
  const designNode = createNodeRaw(app, 'ComfyTV.SpeechStage', [baseX, baseY], '🎙️ 1. 许愿捏专属音色')
  if (!designNode) return false
  pickPreferredWorkflow(app, designNode, ['文字许愿捏音色', 'Voice Design', 'voice-design'])
  writePromptToNode(app, designNode, '各位观众晚上好，欢迎来到深夜故事电台，今天想和你聊聊那座海边小城。')
  writeWidget(app, designNode, 'reference_text', '25岁温柔清亮的知性女主播，吐字清晰圆润，语调亲切自然带柔和呼吸感')

  const emoNode = createNodeRaw(app, 'ComfyTV.SpeechStage', [baseX + 480, baseY], '🎭 2. 锁音色情绪配音 (IndexTTS)')
  if (emoNode) {
    pickPreferredWorkflow(app, emoNode, ['影视级情绪解耦', 'emotion', 'IndexTTS-2.5'])
    const refSlot = findNamedSlot(emoNode, 'reference_audio')
    if (refSlot >= 0) designNode.connect(0, emoNode, refSlot)
    writePromptToNode(app, emoNode, '别躲了，我早就看到你了。这次无论如何，我都要带走真相。')
    writeWidget(app, emoNode, 'reference_text', '压抑冷静，低沉克制但暗藏锋芒')
  }
  centerCanvasOnRect(app, baseX, baseY, 960, 560)
  return true
}

/**
 * Non-invasively adds concise Chinese placeholders onto SpeechStage V2 inputs
 * (fixes blank inputs caused by ComfyUI Frontend 1.59 dropping widget.options.placeholder).
 */
export function installSpeechPlaceholderEnhancer(app) {
  const applyToDom = () => {
    if (!prefs.speechPlaceholders) return
    const graph = app?.graph
    if (!graph) return
    for (const node of graph._nodes ?? []) {
      if (node?.comfyClass !== 'ComfyTV.SpeechStage') continue
      const el = document.querySelector(`.lg-node[data-node-id="${node.id}"]`)
      if (!el) continue
      const voiceInput = el.querySelector('.v2-ctl input[type="text"]')
      if (voiceInput && !voiceInput.placeholder) {
        voiceInput.placeholder = 'Vivian / Serena / 御姐'
      }
      const refTextarea = el.querySelector('.v2-ctl textarea')
      if (refTextarea && !refTextarea.placeholder) {
        refTextarea.placeholder = '捏音色填人设；情绪填语气/方言；克隆填原文或留空'
      }
    }
  }

  let timer = 0
  const schedule = () => {
    if (timer) return
    timer = window.setTimeout(() => {
      timer = 0
      applyToDom()
    }, 280)
  }

  const mo = new MutationObserver(schedule)
  mo.observe(document.body, { childList: true, subtree: true })
  schedule()
  return { refresh: applyToDom, disconnect: () => mo.disconnect() }
}
