import { prefs } from './prefs.js'

const PREFERRED_IMAGE_WORKFLOWS = [
  'Google Enterprise · Nano Banana 2.1 生图/多图融合',
  'Nano Banana 2.1',
  'Nano Banana',
]

const R2V_ENGINE_IDS = new Set([
  'h3-hybrid-pika-r2v',
  'h3-hybrid-full-r2v',
  'h3-pika-r2v',
])

export function isR2vEngine(engineId) {
  return R2V_ENGINE_IDS.has(String(engineId || ''))
}

export function isAudioCapableVideoWorkflow(wfLabel) {
  return /r2v|全能参考|多图音视频|ia2v/i.test(String(wfLabel || ''))
}

export function videoWorkflowCandidates(engineId) {
  if (engineId === 'h3-hybrid-pika-r2v') {
    return [
      'Local Hybrid b30-49 · Pika 6步 高画质全能参考 (R2V)',
      'Local Pika H3 Flex 6步 · 全能多图音视频参考 (R2V)',
      'Hybrid b30-49',
      'R2V',
    ]
  }
  if (engineId === 'h3-hybrid-full-r2v') {
    return [
      'Local Hybrid b30-49 · 24步精修 高画质全能参考 (R2V)',
      'Local MiniMax H3 · 20步精修 全能参考 (R2V)',
      '24步精修',
      'R2V',
    ]
  }
  if (engineId === 'h3-pika-r2v') {
    return [
      'Local Pika H3 Flex 6步 · 全能多图音视频参考 (R2V)',
      'Local Hybrid b30-49 · Pika 6步 高画质全能参考 (R2V)',
      '全能多图音视频参考',
      'R2V',
    ]
  }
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
  if (
    cls === 'ComfyTV.VideoStage'
    || cls === 'ComfyTV.VideoPickerStage'
    || cls === 'ComfyTV.VideoMuxAudioStage'
    || cls === 'ComfyTV.VideoConcatStage'
  ) {
    return 'video'
  }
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

export function countConnectedAudioSlots(app, node) {
  if (!node?.inputs?.length) return 0
  let count = 0
  for (const inp of node.inputs) {
    if (inp?.link == null) continue
    const name = String(inp.name || '').toLowerCase()
    const type = String(inp.type || '').toUpperCase()
    if (type.includes('AUDIO') || name.includes('audio')) count += 1
  }
  return count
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

function stripPinyinTags(text) {
  return String(text || '').replace(/<([^|>]+)\|[A-Za-z0-9]+>/g, '$1')
}

function extractFallbackSpeechFromPrompt(videoPrompt) {
  const raw = String(videoPrompt || '')
  const dMatch = raw.match(/<d>\s*(?:\[[^\]]+\]\s*)?([^<]+)<\/d>/i)
  if (dMatch && dMatch[1]?.trim()) return dMatch[1].trim()
  const qMatch = raw.match(/[“"「]([^”"」]{2,48})[”"」]/)
  if (qMatch && qMatch[1]?.trim()) return qMatch[1].trim()
  return ''
}

function computeRecommendedSpeed(speechText, durationS, rawSpeed) {
  const clean = stripPinyinTags(speechText).replace(/[\s，,。！？!?、；;：:“”"'‘’…—\-]/g, '')
  const chars = clean.length
  const dur = Math.max(3, Number(durationS) || 5)
  const minNeeded = chars > 0 ? chars / (dur * 3.7) : 1.0
  const base = Number.isFinite(Number(rawSpeed)) && Number(rawSpeed) > 0 ? Number(rawSpeed) : 1.0
  const merged = Math.max(base, minNeeded)
  return Math.round(Math.max(0.85, Math.min(1.35, merged)) * 20) / 20
}

function configureVoiceDesignNode(app, node, voiceInstruct, voiceSample) {
  pickPreferredWorkflow(app, node, ['文字许愿捏音色', 'Voice Design', 'voice-design'])
  pickValidComboValue(app, node, 'language', ['Chinese', 'Mandarin Chinese', 'Auto'])
  writeWidget(app, node, 'voice', '')
  writeWidget(app, node, 'speed', 1.0)
  writeWidget(
    app,
    node,
    'reference_text',
    String(voiceInstruct || '').trim() || '26岁电影感清晰主角声线，普通话自然真实，富有戏剧表现力与呼吸感',
  )
  writePromptToNode(
    app,
    node,
    String(voiceSample || '').trim() || '声音已就位，接下来的每一镜情绪都会锁定这条声线。',
  )
}

function configureIndexTtsEmotionNode(app, node, speechText, speechEmotion, speed = 1.0) {
  pickPreferredWorkflow(app, node, ['影视级情绪解耦', 'emotion', 'IndexTTS-2.5'])
  pickValidComboValue(app, node, 'language', ['Chinese', 'Mandarin Chinese', 'Auto'])
  writeWidget(app, node, 'voice', '')
  writeWidget(app, node, 'speed', speed)
  writeWidget(app, node, 'reference_text', String(speechEmotion || '').trim())
  writePromptToNode(app, node, String(speechText || '').trim())
}

export async function buildBreakdownOnCanvas(app, data, opts) {
  const {
    aspectRatio,
    durationS,
    videoEngine,
    lockCharacter,
    addConcatNode,
    ttsMode = 'off',
    muxMode = 'mix',
    voiceWish = '',
  } = opts

  const [baseX, baseY] = computeBasePos(app)
  const isPortrait = ['9:16', '3:4', '2:3', '4:5'].includes(aspectRatio)
  const isSquare = aspectRatio === '1:1'
  const COL_GAP = 540
  const ROW_GAP = isPortrait ? 900 : isSquare ? 780 : 720
  const shots = Array.isArray(data.shots) ? data.shots : []

  const effectiveEngine = (ttsMode === 'r2v_audio' && !isR2vEngine(videoEngine))
    ? 'h3-hybrid-pika-r2v'
    : videoEngine
  const wfCandidates = videoWorkflowCandidates(effectiveEngine)
  const isCloudVideo = effectiveEngine === 'veo31' || effectiveEngine === 'omni12'

  const useCharCard = lockCharacter
    && Boolean(data.has_recurring_character)
    && Boolean(String(data.character_sheet_prompt || '').trim())
  const useVoiceAnchor = ttsMode === 'mux' || ttsMode === 'r2v_audio'

  const midY = baseY + Math.round(((Math.max(1, shots.length) - 1) * ROW_GAP) / 2)
  const ANCHOR_GAP = 760

  let charNode = null
  let voiceAnchorNode = null
  let totalNodes = 0

  if (useCharCard) {
    const charY = useVoiceAnchor
      ? Math.max(baseY - 60, Math.round(midY - ANCHOR_GAP / 2))
      : midY
    charNode = createNodeRaw(
      app,
      'ComfyTV.ImageStage',
      [baseX, charY],
      String(data.character_anchor_name || '🎭 主角一致性设定总卡'),
    )
    if (charNode) {
      totalNodes += 1
      pickPreferredWorkflow(app, charNode, PREFERRED_IMAGE_WORKFLOWS)
      pickValidComboValue(app, charNode, 'aspect_ratio', ['16:9'])
      pickValidComboValue(app, charNode, 'resolution', ['2K', '1080P'])
      writePromptToNode(app, charNode, String(data.character_sheet_prompt))
    }
  }

  if (useVoiceAnchor) {
    const voiceY = charNode ? (charNode.pos[1] + ANCHOR_GAP) : midY
    const anchorTitle = String(data.voice_anchor_name || '').trim() || '🎙️ 角色声线总卡 · 许愿捏音色'
    const anchorInstruct = String(data.voice_design_instruct || '').trim() || String(voiceWish || '').trim()
    const anchorSample = String(data.voice_sample_text || '').trim()
    voiceAnchorNode = createNodeRaw(app, 'ComfyTV.SpeechStage', [baseX, voiceY], anchorTitle)
    if (voiceAnchorNode) {
      totalNodes += 1
      configureVoiceDesignNode(app, voiceAnchorNode, anchorInstruct, anchorSample)
    }
  }

  // Pre-resolve per-shot speech lines (with fallback extraction if backend wasn't restarted yet)
  const shotSpeechMeta = shots.map((s) => {
    if (!useVoiceAnchor) return { hasSpeech: false, text: '', emotion: '', speed: 1.0 }
    let text = String(s.speech_text || '').trim()
    let hasSpeech = typeof s.has_speech === 'boolean' ? s.has_speech : Boolean(text)
    if (!text && s.has_speech === undefined) {
      const extracted = extractFallbackSpeechFromPrompt(s.video_prompt)
      if (extracted) {
        text = extracted
        hasSpeech = true
      }
    }
    if (!text) hasSpeech = false
    const shotDur = Number(s.duration_s) || durationS
    return {
      hasSpeech,
      text,
      emotion: String(s.speech_emotion || '').trim() || '自然贴合剧情氛围，吐字清晰富有电影情绪感染力',
      speed: computeRecommendedSpeed(text, shotDur, s.speech_speed),
    }
  })

  const anyShotSpeech = shotSpeechMeta.some((m) => m.hasSpeech)
  const hasAnchorCol = Boolean(charNode || voiceAnchorNode)
  const imgColX = hasAnchorCol ? baseX + COL_GAP : baseX

  // Column topology:
  // - off:       [Anchor?] -> [Image] -> [Video] -> [Concat?]
  // - mux:       [Anchor]  -> [Image] -> [Video] -> [IndexTTS] -> [MuxAudio] -> [Concat?]
  // - r2v_audio: [Anchor]  -> [Image] -> [IndexTTS] -> [R2V Video (image+audio)] -> [Concat?]
  const ttsColX = ttsMode === 'r2v_audio'
    ? imgColX + COL_GAP
    : imgColX + COL_GAP * 2
  const vidColX = (ttsMode === 'r2v_audio' && anyShotSpeech)
    ? imgColX + COL_GAP * 2
    : imgColX + COL_GAP
  const muxColX = ttsColX + COL_GAP

  const finalClipNodes = []
  let speechCount = 0

  for (let i = 0; i < shots.length; i++) {
    const s = shots[i]
    const sm = shotSpeechMeta[i]
    const rowY = baseY + i * ROW_GAP
    const shotLabel = s.title || `镜${i + 1}`
    const shotDur = Number(s.duration_s) || durationS

    const imgNode = createNodeRaw(app, 'ComfyTV.ImageStage', [imgColX, rowY], `🖼️ ${shotLabel} · 首帧`)
    if (imgNode) {
      totalNodes += 1
      if (charNode) {
        const inSlot = findFirstAutogrowSlot(imgNode, 'images')
        if (inSlot >= 0) charNode.connect(1, imgNode, inSlot)
      }
      pickPreferredWorkflow(app, imgNode, PREFERRED_IMAGE_WORKFLOWS)
      pickValidComboValue(app, imgNode, 'aspect_ratio', [aspectRatio, '16:9'])
      pickValidComboValue(app, imgNode, 'resolution', ['2K', '1080P'])
      writePromptToNode(app, imgNode, String(s.image_prompt || ''))
    }

    let shotSpeechNode = null
    if (useVoiceAnchor && sm.hasSpeech) {
      const ttsTitle = ttsMode === 'r2v_audio'
        ? `🎙️ ${shotLabel} · 声纹台词`
        : `🎙️ ${shotLabel} · 配音`
      shotSpeechNode = createNodeRaw(app, 'ComfyTV.SpeechStage', [ttsColX, rowY], ttsTitle)
      if (shotSpeechNode) {
        totalNodes += 1
        speechCount += 1
        configureIndexTtsEmotionNode(app, shotSpeechNode, sm.text, sm.emotion, sm.speed)
        if (voiceAnchorNode) {
          const refSlot = findNamedSlot(shotSpeechNode, 'reference_audio')
          if (refSlot >= 0) voiceAnchorNode.connect(0, shotSpeechNode, refSlot)
        }
      }
    }

    const vidTitle = (ttsMode === 'r2v_audio' && shotSpeechNode)
      ? `🎬 ${shotLabel} · R2V口型视频`
      : `🎬 ${shotLabel} · 视频`
    const vidNode = createNodeRaw(app, 'ComfyTV.VideoStage', [vidColX, rowY], vidTitle)
    if (vidNode) {
      totalNodes += 1
      if (imgNode) {
        const vInSlot = findFirstAutogrowSlot(vidNode, 'images')
        if (vInSlot >= 0) imgNode.connect(1, vidNode, vInSlot)
      }
      pickPreferredWorkflow(app, vidNode, wfCandidates)
      const cloudRatio = isPortrait ? '9:16' : '16:9'
      pickValidComboValue(app, vidNode, 'aspect_ratio', isCloudVideo ? [cloudRatio] : ['Auto', aspectRatio, '16:9'])
      pickValidComboValue(app, vidNode, 'resolution', isCloudVideo ? ['1080P', '720P'] : ['768P', '720P'])
      writeWidget(app, vidNode, 'duration_s', shotDur)
      if (ttsMode === 'mux' && muxMode === 'replace' && shotSpeechNode && isCloudVideo) {
        writeWidget(app, vidNode, 'generate_audio', false)
      }
      writePromptToNode(app, vidNode, String(s.video_prompt || ''))

      if (ttsMode === 'r2v_audio' && shotSpeechNode) {
        let audSlot = findFirstAutogrowSlot(vidNode, 'audio')
        if (audSlot < 0) audSlot = findNamedSlot(vidNode, 'audio.audio0')
        if (audSlot >= 0) shotSpeechNode.connect(0, vidNode, audSlot)
      }
    }

    if (ttsMode === 'mux' && vidNode && shotSpeechNode) {
      const muxNode = createNodeRaw(
        app,
        'ComfyTV.VideoMuxAudioStage',
        [muxColX, rowY],
        `🔊 ${shotLabel} · 合成音轨`,
      )
      if (muxNode) {
        totalNodes += 1
        writeWidget(app, muxNode, 'mode', muxMode === 'replace' ? 'replace' : 'mix')
        writeWidget(app, muxNode, 'offset_s', 0)
        const vSlot = findNamedSlot(muxNode, 'video')
        const aSlot = findNamedSlot(muxNode, 'audio')
        if (vSlot >= 0) vidNode.connect(0, muxNode, vSlot)
        if (aSlot >= 0) shotSpeechNode.connect(0, muxNode, aSlot)
        finalClipNodes.push(muxNode)
      } else {
        finalClipNodes.push(vidNode)
      }
    } else if (vidNode) {
      finalClipNodes.push(vidNode)
    }
  }

  let rightmostColX = vidColX
  if (ttsMode === 'mux' && speechCount > 0) {
    rightmostColX = muxColX
  }

  if (addConcatNode && finalClipNodes.length >= 2) {
    const concatX = rightmostColX + COL_GAP
    const concatNode = createNodeRaw(app, 'ComfyTV.VideoConcatStage', [concatX, midY], '🎞️ 全片一键拼接成片')
    if (concatNode) {
      totalNodes += 1
      rightmostColX = concatX
      await wireVideosIntoConcat(finalClipNodes, concatNode)
    }
  }

  const totalWidth = Math.max(COL_GAP * 2, rightmostColX - baseX + COL_GAP)
  const totalHeight = Math.max(useCharCard && useVoiceAnchor ? 1500 : 660, shots.length * ROW_GAP)
  centerCanvasOnRect(app, baseX, Math.min(baseY, charNode?.pos?.[1] ?? baseY), totalWidth, totalHeight)
  app?.graph?.setDirtyCanvas?.(true, true)
  return {
    shotCount: shots.length,
    speechCount,
    totalNodes,
    ttsMode,
    effectiveEngine,
  }
}

function findNearestNodeByClass(app, refPos, targetClass, preferUnlinkedOut = false) {
  const nodes = (app?.graph?._nodes ?? []).filter((n) => n?.comfyClass === targetClass)
  if (nodes.length === 0) return null
  if (!refPos) {
    if (preferUnlinkedOut) {
      const unlinked = nodes.filter((n) => !(n.outputs?.[0]?.links?.length))
      if (unlinked.length > 0) return unlinked[unlinked.length - 1]
    }
    return nodes[nodes.length - 1]
  }
  let best = null
  let bestScore = Infinity
  for (const n of nodes) {
    const dx = (n.pos?.[0] ?? 0) - refPos[0]
    const dy = (n.pos?.[1] ?? 0) - refPos[1]
    const dist = Math.hypot(dx, dy)
    const hasOutLinks = Boolean(n.outputs?.[0]?.links?.length)
    const penalty = (preferUnlinkedOut && hasOutLinks) ? 1800 : 0
    if (dist + penalty < bestScore) {
      bestScore = dist + penalty
      best = n
    }
  }
  return best
}

export function spawnSpeechChainOnCanvas(app, opts = {}) {
  const [baseX, baseY] = computeBasePos(app)
  const designNode = createNodeRaw(app, 'ComfyTV.SpeechStage', [baseX, baseY], '🎙️ 1. 许愿捏专属音色')
  if (!designNode) return false
  configureVoiceDesignNode(
    app,
    designNode,
    opts.voiceWish || '25岁温柔清亮的知性女主播，吐字清晰圆润，语调亲切自然带柔和呼吸感',
    '各位观众晚上好，欢迎来到深夜故事电台，今天想和你聊聊那座海边小城。',
  )

  const emoNode = createNodeRaw(app, 'ComfyTV.SpeechStage', [baseX + 520, baseY], '🎭 2. 锁音色情绪配音 (IndexTTS)')
  if (emoNode) {
    configureIndexTtsEmotionNode(
      app,
      emoNode,
      opts.speechText || '别躲了，我早就看到你了。这次无论如何，我都要带走真相。',
      opts.emotion || '压抑冷静，低沉克制但暗藏锋芒',
      1.0,
    )
    const refSlot = findNamedSlot(emoNode, 'reference_audio')
    if (refSlot >= 0) designNode.connect(0, emoNode, refSlot)
  }
  centerCanvasOnRect(app, baseX, baseY, 1080, 660)
  app?.graph?.setDirtyCanvas?.(true, true)
  return true
}

/**
 * Links an existing (or newly spawned) SpeechStage + VideoStage into a VideoMuxAudioStage node.
 */
export function linkSpeechAndVideoMuxOnCanvas(app, activeNode, opts = {}) {
  const muxMode = opts.muxMode === 'replace' ? 'replace' : 'mix'
  let vidNode = activeNode?.comfyClass === 'ComfyTV.VideoStage' ? activeNode : null
  let speechNode = activeNode?.comfyClass === 'ComfyTV.SpeechStage' ? activeNode : null
  let reusedVideo = false
  let reusedSpeech = false

  if (vidNode) {
    reusedVideo = true
    if (!opts.forceNewSpeech) {
      speechNode = findNearestNodeByClass(app, vidNode.pos, 'ComfyTV.SpeechStage', true)
      if (speechNode) reusedSpeech = true
    }
  } else if (speechNode) {
    reusedSpeech = true
    vidNode = findNearestNodeByClass(app, speechNode.pos, 'ComfyTV.VideoStage', false)
    if (vidNode) reusedVideo = true
  } else {
    vidNode = findNearestNodeByClass(app, null, 'ComfyTV.VideoStage', false)
    if (vidNode) {
      reusedVideo = true
      speechNode = findNearestNodeByClass(app, vidNode.pos, 'ComfyTV.SpeechStage', true)
      if (speechNode) reusedSpeech = true
    }
  }

  const [fallbackX, fallbackY] = computeBasePos(app)

  if (!vidNode) {
    const vx = speechNode ? Math.round((speechNode.pos?.[0] ?? fallbackX)) : fallbackX + 540
    const vy = speechNode ? Math.round((speechNode.pos?.[1] ?? fallbackY) - 720) : fallbackY
    vidNode = createNodeRaw(app, 'ComfyTV.VideoStage', [vx, vy], '🎬 视频阶段')
    if (!vidNode) return { ok: false, error: '未检测到 ComfyTV.VideoStage 节点。' }
    pickPreferredWorkflow(app, vidNode, videoWorkflowCandidates('h3-pika'))
  }

  if (!speechNode) {
    const sx = Math.round((vidNode.pos?.[0] ?? fallbackX) - 520)
    const sy = Math.round((vidNode.pos?.[1] ?? fallbackY) + 720)
    const designNode = createNodeRaw(app, 'ComfyTV.SpeechStage', [sx, sy], '🎙️ 1. 许愿捏专属音色')
    speechNode = createNodeRaw(app, 'ComfyTV.SpeechStage', [sx + 520, sy], '🎭 2. 分镜情绪配音 (IndexTTS)')
    if (!speechNode) return { ok: false, error: '未检测到 ComfyTV.SpeechStage 节点。' }
    if (designNode) {
      configureVoiceDesignNode(
        app,
        designNode,
        opts.voiceWish || '26岁清亮有电影质感的角色声线，吐字自然真实带柔和呼吸感',
        '声音锚点已锁定，随时准备进入实拍配音。',
      )
      const refSlot = findNamedSlot(speechNode, 'reference_audio')
      if (refSlot >= 0) designNode.connect(0, speechNode, refSlot)
    }
    const fallbackLine = extractFallbackSpeechFromPrompt(readWidgetStr(vidNode, 'main_prompt'))
      || String(opts.speechText || '').trim()
      || '在这座霓虹闪烁的城市里，真相往往藏在最安静的角落。'
    configureIndexTtsEmotionNode(app, speechNode, fallbackLine, '克制沉稳，富有电影叙事张力', 1.0)
  }

  const muxX = Math.round(Math.max(vidNode.pos?.[0] ?? fallbackX, speechNode.pos?.[0] ?? fallbackX) + 540)
  const muxY = Math.round(vidNode.pos?.[1] ?? fallbackY)
  const muxNode = createNodeRaw(
    app,
    'ComfyTV.VideoMuxAudioStage',
    [muxX, muxY],
    muxMode === 'replace' ? '🔊 合成音轨 (纯配音替换)' : '🔊 合成音轨 (环境音+配音混音)',
  )
  if (!muxNode) return { ok: false, error: '未检测到 ComfyTV.VideoMuxAudioStage 节点。' }

  writeWidget(app, muxNode, 'mode', muxMode)
  writeWidget(app, muxNode, 'offset_s', 0)
  const vSlot = findNamedSlot(muxNode, 'video')
  const aSlot = findNamedSlot(muxNode, 'audio')
  if (vSlot >= 0) vidNode.connect(0, muxNode, vSlot)
  if (aSlot >= 0) speechNode.connect(0, muxNode, aSlot)

  const minX = Math.min(vidNode.pos?.[0] ?? muxX, speechNode.pos?.[0] ?? muxX)
  const minY = Math.min(vidNode.pos?.[1] ?? muxY, speechNode.pos?.[1] ?? muxY)
  centerCanvasOnRect(app, minX, minY, (muxX - minX) + 520, Math.abs((speechNode.pos?.[1] ?? muxY) - minY) + 740)
  app?.graph?.setDirtyCanvas?.(true, true)

  return {
    ok: true,
    reusedVideo,
    reusedSpeech,
    videoTitle: `${vidNode.title || '视频阶段'} (#${vidNode.id})`,
    speechTitle: `${speechNode.title || '语音阶段'} (#${speechNode.id})`,
    muxTitle: `${muxNode.title} (#${muxNode.id})`,
  }
}

/**
 * Directly wires a SpeechStage (existing or newly spawned) into a VideoStage's `audio.audio0`
 * input socket for MiniMax H3 / Hybrid b30-49 R2V native lip-sync (<Audio 1>).
 */
export function linkSpeechToR2vVideoOnCanvas(app, activeNode, opts = {}) {
  let vidNode = activeNode?.comfyClass === 'ComfyTV.VideoStage' ? activeNode : null
  let speechNode = activeNode?.comfyClass === 'ComfyTV.SpeechStage' ? activeNode : null
  let reusedVideo = false
  let reusedSpeech = false

  if (vidNode) {
    reusedVideo = true
    if (!opts.forceNewSpeech) {
      speechNode = findNearestNodeByClass(app, vidNode.pos, 'ComfyTV.SpeechStage', true)
        || findNearestNodeByClass(app, vidNode.pos, 'ComfyTV.SpeechStage', false)
      if (speechNode) reusedSpeech = true
    }
  } else if (speechNode) {
    reusedSpeech = true
    vidNode = findNearestNodeByClass(app, speechNode.pos, 'ComfyTV.VideoStage', false)
    if (vidNode) reusedVideo = true
  } else {
    vidNode = findNearestNodeByClass(app, null, 'ComfyTV.VideoStage', false)
    if (vidNode) {
      reusedVideo = true
      speechNode = findNearestNodeByClass(app, vidNode.pos, 'ComfyTV.SpeechStage', true)
      if (speechNode) reusedSpeech = true
    }
  }

  const [fallbackX, fallbackY] = computeBasePos(app)

  if (!speechNode) {
    const baseSx = vidNode ? Math.round((vidNode.pos?.[0] ?? fallbackX) - 1040) : fallbackX
    const baseSy = vidNode ? Math.round((vidNode.pos?.[1] ?? fallbackY) + 700) : fallbackY
    const designNode = createNodeRaw(app, 'ComfyTV.SpeechStage', [baseSx, baseSy], '🎙️ 1. 许愿捏专属音色')
    speechNode = createNodeRaw(app, 'ComfyTV.SpeechStage', [baseSx + 520, baseSy], '🎭 2. 声纹台词参考 (IndexTTS)')
    if (!speechNode) return { ok: false, error: '未检测到 ComfyTV.SpeechStage 节点。' }
    if (designNode) {
      configureVoiceDesignNode(
        app,
        designNode,
        opts.voiceWish || '26岁清冷果决的电影主角声线，吐字清晰自然带真实呼吸感',
        '声纹参考已就绪，即将驱动视频角色原声对口型表演。',
      )
      const refSlot = findNamedSlot(speechNode, 'reference_audio')
      if (refSlot >= 0) designNode.connect(0, speechNode, refSlot)
    }
    const line = String(opts.speechText || '').trim() || '别躲了，我早就看到你了。'
    configureIndexTtsEmotionNode(app, speechNode, line, '压抑冷静，眼神坚定低声开口', 1.0)
  }

  if (!vidNode) {
    const vx = Math.round((speechNode.pos?.[0] ?? fallbackX) + 540)
    const vy = Math.round(speechNode.pos?.[1] ?? fallbackY)
    vidNode = createNodeRaw(app, 'ComfyTV.VideoStage', [vx, vy], '🎬 R2V 声纹口型视频')
    if (!vidNode) return { ok: false, error: '未检测到 ComfyTV.VideoStage 节点。' }
  }

  const curWf = readWidgetStr(vidNode, 'workflow')
  let switchedWorkflow = ''
  if (!isAudioCapableVideoWorkflow(curWf)) {
    switchedWorkflow = pickPreferredWorkflow(app, vidNode, videoWorkflowCandidates('h3-hybrid-pika-r2v')) || ''
  }

  let audSlot = findFirstAutogrowSlot(vidNode, 'audio')
  if (audSlot < 0) audSlot = findNamedSlot(vidNode, 'audio.audio0')
  if (audSlot < 0) {
    return { ok: false, error: '当前视频节点未暴露 audio 参考插槽。' }
  }
  speechNode.connect(0, vidNode, audSlot)

  // If the video node prompt is currently empty, auto-populate an R2V <Picture 1> + <Audio 1> lip-sync prompt!
  const existingVidPrompt = readWidgetStr(vidNode, 'main_prompt').trim()
  let filledPrompt = false
  if (!existingVidPrompt) {
    const cleanLine = stripPinyinTags(readWidgetStr(speechNode, 'main_prompt')).trim() || '你好，终于等到这一刻了。'
    const r2vPrompt = [
      'subject_definitions:',
      '<Subject 1> 引用 <Picture 1> 中的人物五官外貌、发型服装与场景光影，其说话声线音色与语气节奏严格参考 <Audio 1>。',
      '',
      'summary:',
      '[reference generation] <Subject 1> 在实景光影中自然开口说出对白，声画口型精准同步。',
      '',
      'retention_analysis:',
      '<Subject 1> (appears in [Shot 1]): fully_preserved - 全程锁定人物骨相五官、服装细节及 <Audio 1> 声线特征一致。',
      '',
      'detailed_description:',
      `电影级 50mm 中近景实拍质感。[Shot 1] 承接 <Picture 1> 起始构图，摄像机极缓向前推近（slow push in），<Subject 1> 眼神微动并自然张口说话，唇齿口型开合与面部微表情真实自然：(S1) 主角开口说道：<d>[Chinese] ${cleanLine}</d>。话音落下后双唇自然轻合，胸腔呼吸与发丝微动符合真实物理规律，无身份漂移，无画面畸变。`,
      '',
      'overall_soundscape:',
      '干净真实的现场立体声空间环境底噪与轻微衣料摩擦拟音（Foley），清晰衬托人声对白质感。',
      '',
      'non_diegetic_music:',
      'N/A',
    ].join('\n')
    writePromptToNode(app, vidNode, r2vPrompt)
    filledPrompt = true
  }

  const minX = Math.min(vidNode.pos?.[0] ?? fallbackX, speechNode.pos?.[0] ?? fallbackX)
  const minY = Math.min(vidNode.pos?.[1] ?? fallbackY, speechNode.pos?.[1] ?? fallbackY)
  centerCanvasOnRect(
    app,
    minX,
    minY,
    Math.abs((vidNode.pos?.[0] ?? 0) - (speechNode.pos?.[0] ?? 0)) + 620,
    Math.abs((vidNode.pos?.[1] ?? 0) - (speechNode.pos?.[1] ?? 0)) + 760,
  )
  app?.graph?.setDirtyCanvas?.(true, true)

  return {
    ok: true,
    reusedVideo,
    reusedSpeech,
    switchedWorkflow,
    filledPrompt,
    videoTitle: `${vidNode.title || '视频阶段'} (#${vidNode.id})`,
    speechTitle: `${speechNode.title || '语音阶段'} (#${speechNode.id})`,
  }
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
