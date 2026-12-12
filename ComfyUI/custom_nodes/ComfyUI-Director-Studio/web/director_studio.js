import { app } from '../../scripts/app.js'
import { api } from '../../scripts/api.js'
import {
  DIRECTOR_DEMOS,
  DIRECTOR_MUX_MODES,
  DIRECTOR_SPEECH_STYLES,
  DIRECTOR_STYLE_PRESETS,
  DIRECTOR_TTS_MODES,
  GEMINI_TEXT_MODELS,
  IMAGE_ENHANCE_CATEGORIES,
  IMAGE_QUICK_PROMPTS,
  IMAGE_TEMPLATES,
  SPEECH_CLONE_KEYWORDS,
  SPEECH_DESIGN_PRESETS,
  SPEECH_EMOTION_PRESETS,
  SPEECH_PINYIN_SNIPPETS,
  SPEECH_QWEN_VOICES,
  SPEECH_WORKFLOW_GUIDES,
  VIDEO_ENGINES,
  VIDEO_ENHANCE_CATEGORIES,
  VIDEO_TEMPLATES,
} from './lib/catalogs.js'
import {
  applyTemplateToText,
  buildBreakdownOnCanvas,
  collectConnectedImageUrls,
  countConnectedAudioSlots,
  detectNodeScope,
  findPromptWidget,
  getSelectedNode,
  hasTagInText,
  installSpeechPlaceholderEnhancer,
  isR2vEngine,
  linkSpeechAndVideoMuxOnCanvas,
  linkSpeechToR2vVideoOnCanvas,
  readWidgetStr,
  spawnSpeechChainOnCanvas,
  toggleTagInText,
  videoWorkflowCandidates,
  writePromptToNode,
  writeWidget,
} from './lib/nodeBridge.js'
import { FONT_SCALES, prefs } from './lib/prefs.js'
import { applyAllThemePatches } from './lib/themePatch.js'

function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag)
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === undefined || v === null || v === false) continue
    if (k === 'className') el.className = v
    else if (k === 'dataset' && typeof v === 'object') {
      for (const [dk, dv] of Object.entries(v)) {
        if (dv !== undefined && dv !== null) el.dataset[dk] = String(dv)
      }
    } else if (k.startsWith('on') && typeof v === 'function') {
      el.addEventListener(k.slice(2).toLowerCase(), v)
    } else if (k in el && k !== 'list' && k !== 'type' && k !== 'role') {
      el[k] = v
    } else {
      el.setAttribute(k, v === true ? '' : String(v))
    }
  }
  for (const c of children.flat()) {
    if (c === undefined || c === null || c === false) continue
    el.appendChild(typeof c === 'string' || typeof c === 'number' ? document.createTextNode(String(c)) : c)
  }
  return el
}

class DirectorStudioApp {
  constructor() {
    this.open = prefs.drawerOpen
    this.activeTab = prefs.activeTab
    this.targetNode = null
    this.manualScope = null
    this.draftPrompt = ''
    this.prevPromptBeforeAi = null
    this.aiEnhancing = false
    this.aiMsg = null // { type: 'ok'|'err'|'info', text: string }

    // Breakdown tab state
    this.bdScript = ''
    this.bdShots = 4
    this.bdRatio = '16:9'
    this.bdDuration = 5
    this.bdEngine = prefs.breakdownTtsMode === 'r2v_audio' ? 'h3-hybrid-pika-r2v' : 'h3-pika'
    this.bdStyle = DIRECTOR_STYLE_PRESETS[0]
    this.bdLockChar = true
    this.bdConcat = true
    this.bdTtsMode = prefs.breakdownTtsMode
    this.bdMuxMode = prefs.breakdownMuxMode
    this.bdSpeechStyle = prefs.breakdownSpeechStyle
    this.bdVoiceWish = ''
    this.bdLoading = false
    this.bdMsg = null

    // Patches status from backend
    this.patchStatus = null
    this.patchMsg = null

    this.drawerEl = null
    this.nodeBarEl = null
    this.fontBtnEl = null
    this.lightBtnEl = null
    this.tabBtns = {}
    this.tabPanels = {}
    this.placeholderEnhancer = null
  }

  mount() {
    applyAllThemePatches()
    this.placeholderEnhancer = installSpeechPlaceholderEnhancer(app)

    this.drawerEl = h('aside', {
      className: 'ds-drawer',
      'aria-label': '导演工作台',
      dataset: { open: this.open ? '1' : '0' },
    })
    this.drawerEl.style.setProperty('--ds-drawer-w', `${prefs.drawerWidth}px`)

    // Stop canvas zoom/drag propagation inside drawer
    this.drawerEl.addEventListener('pointerdown', (e) => e.stopPropagation())
    this.drawerEl.addEventListener('wheel', (e) => e.stopPropagation(), { passive: true })

    // Left resize handle
    const resizer = h('div', { className: 'ds-resizer', title: '拖动调整工作台宽度' })
    resizer.addEventListener('pointerdown', (e) => {
      e.preventDefault()
      e.stopPropagation()
      const startX = e.clientX
      const startW = this.drawerEl.getBoundingClientRect().width
      const onMove = (ev) => {
        const nextW = Math.max(350, Math.min(680, Math.round(startW + (startX - ev.clientX))))
        this.drawerEl.style.setProperty('--ds-drawer-w', `${nextW}px`)
        prefs.drawerWidth = nextW
      }
      const onUp = () => {
        window.removeEventListener('pointermove', onMove)
        window.removeEventListener('pointerup', onUp)
      }
      window.addEventListener('pointermove', onMove)
      window.addEventListener('pointerup', onUp)
    })

    // Header
    this.fontBtnEl = h('button', {
      type: 'button',
      className: 'ds-icon-btn',
      title: '切换护眼字号（A 标准 / A+ 舒适大 / A++ 超大）',
      onClick: () => this.cycleFontScale(),
    }, `${prefs.fontScaleSpec.short}`)

    this.lightBtnEl = h('button', {
      type: 'button',
      className: 'ds-icon-btn',
      title: '快捷开关 ComfyTV 浅色模式补丁',
      dataset: { active: prefs.lightModePatch ? '1' : '0' },
      onClick: () => {
        prefs.lightModePatch = !prefs.lightModePatch
        this.lightBtnEl.dataset.active = prefs.lightModePatch ? '1' : '0'
        applyAllThemePatches()
        if (this.activeTab === 'settings') this.renderSettingsTab()
      },
    }, '☀️')

    const closeBtn = h('button', {
      type: 'button',
      className: 'ds-icon-btn',
      title: '收起导演工作台',
      onClick: () => this.setOpen(false),
    }, '✕')

    const header = h('div', { className: 'ds-header' },
      h('div', { className: 'ds-title-wrap' },
        h('span', {}, '🎬'),
        h('span', { className: 'ds-title' }, '导演工作台'),
      ),
      h('div', { className: 'ds-header-actions' }, this.fontBtnEl, this.lightBtnEl, closeBtn),
    )

    // Selected node tracker bar
    this.nodeBarEl = h('div', { className: 'ds-node-bar' })

    // Accessible single-row tablist
    const tablist = h('div', { className: 'ds-tablist', role: 'tablist', 'aria-label': '导演工作台功能页签' })
    const tabDefs = [
      { id: 'helper', label: '✨ 提示词与AI扩写' },
      { id: 'breakdown', label: '🎬 导演拆镜台' },
      { id: 'settings', label: '⚙️ 外观与补丁' },
    ]
    for (const def of tabDefs) {
      const btn = h('button', {
        type: 'button',
        id: `ds-tab-${def.id}`,
        className: 'ds-tab',
        role: 'tab',
        'aria-selected': this.activeTab === def.id ? 'true' : 'false',
        onClick: () => this.switchTab(def.id),
      }, def.label)
      this.tabBtns[def.id] = btn
      tablist.appendChild(btn)
    }

    // Tab panels container
    const body = h('div', { className: 'ds-body' })
    for (const def of tabDefs) {
      const panel = h('div', {
        role: 'tabpanel',
        'aria-labelledby': `ds-tab-${def.id}`,
        hidden: this.activeTab !== def.id,
      })
      this.tabPanels[def.id] = panel
      body.appendChild(panel)
    }

    this.drawerEl.append(resizer, header, this.nodeBarEl, tablist, body)
    document.body.appendChild(this.drawerEl)

    this.renderNodeBar()
    this.renderActiveTab()
    this.startNodeSelectionWatcher()
    void this.fetchPatchStatus()
  }

  toggleDrawer() {
    this.setOpen(!this.open)
  }

  setOpen(val) {
    this.open = !!val
    prefs.drawerOpen = this.open
    if (this.drawerEl) this.drawerEl.dataset.open = this.open ? '1' : '0'
    if (this.open) {
      this.syncSelectedNode(true)
      if (this.activeTab === 'settings') void this.fetchPatchStatus()
    }
  }

  cycleFontScale() {
    prefs.fontScaleIndex = prefs.fontScaleIndex + 1
    applyAllThemePatches()
    if (this.fontBtnEl) this.fontBtnEl.textContent = prefs.fontScaleSpec.short
    if (this.activeTab === 'settings') this.renderSettingsTab()
  }

  switchTab(id) {
    this.activeTab = id
    prefs.activeTab = id
    for (const [k, btn] of Object.entries(this.tabBtns)) {
      btn.setAttribute('aria-selected', k === id ? 'true' : 'false')
    }
    for (const [k, panel] of Object.entries(this.tabPanels)) {
      panel.hidden = k !== id
    }
    if (id === 'settings') void this.fetchPatchStatus()
    this.renderActiveTab()
  }

  startNodeSelectionWatcher() {
    let lastSig = ''
    window.setInterval(() => {
      if (!this.open) return
      const sel = getSelectedNode(app)
      if (sel) {
        const w = findPromptWidget(sel)
        const wf = readWidgetStr(sel, 'workflow')
        const sig = `${sel.id}|${sel.title || ''}|${wf}|${w ? String(w.value ?? '') : ''}`
        const nodeChanged = this.targetNode !== sel
        if (nodeChanged) {
          this.targetNode = sel
          this.manualScope = null
          this.prevPromptBeforeAi = null
          this.aiMsg = null
        }
        if (sig !== lastSig) {
          lastSig = sig
          if (w) this.draftPrompt = String(w.value ?? '')
          this.renderNodeBar()
          if (this.activeTab === 'helper') this.renderHelperTab(nodeChanged)
        }
      } else if (this.targetNode && !app?.graph?.getNodeById?.(this.targetNode.id)) {
        this.targetNode = null
        lastSig = ''
        this.renderNodeBar()
        if (this.activeTab === 'helper') this.renderHelperTab(true)
      }
    }, 320)
  }

  syncSelectedNode(forceRender = false) {
    const sel = getSelectedNode(app)
    if (sel) {
      this.targetNode = sel
      const w = findPromptWidget(sel)
      if (w) this.draftPrompt = String(w.value ?? '')
    }
    if (forceRender) {
      this.renderNodeBar()
      this.renderActiveTab()
    }
  }

  getActiveScope() {
    if (this.manualScope) return this.manualScope
    const detected = detectNodeScope(this.targetNode)
    if (detected === 'speech' || detected === 'video' || detected === 'image') return detected
    return 'image'
  }

  renderNodeBar() {
    if (!this.nodeBarEl) return
    const node = this.targetNode
    const scope = detectNodeScope(node)
    const icons = { image: '🖼️', video: '🎬', speech: '🎙️', native: '🧩', none: '📝' }
    const label = node
      ? `${icons[scope] || '🎯'} ${node.title || node.comfyClass || '节点'} (#${node.id})`
      : '📝 未选中画布节点（自由草稿模式）'
    const refs = node && (scope === 'image' || scope === 'video') ? collectConnectedImageUrls(app, node) : []
    const audCount = node && scope === 'video' ? countConnectedAudioSlots(app, node) : 0
    const statusParts = []
    if (refs.length > 0) statusParts.push(`📎 ${refs.length}图`)
    if (audCount > 0) statusParts.push(`🔊 ${audCount}音频`)
    const statusText = statusParts.length > 0
      ? `已连 ${statusParts.join(' · ')}`
      : (node ? '已联动' : '点选节点联动')

    this.nodeBarEl.replaceChildren(
      h('span', {
        className: 'ds-node-pill',
        dataset: { scope },
        title: node ? `类型：${node.comfyClass || node.type} | 点击画布任意节点自动切换目标` : '点选画布节点即可实时联动写入',
      }, label),
      h('span', { style: 'color: var(--ds-text-muted); font-size: 11px; white-space: nowrap;' }, statusText),
    )
  }

  renderActiveTab() {
    if (this.activeTab === 'helper') this.renderHelperTab(true)
    else if (this.activeTab === 'breakdown') this.renderBreakdownTab()
    else if (this.activeTab === 'settings') this.renderSettingsTab()
  }

  commitPrompt(text) {
    this.draftPrompt = text
    if (this.targetNode) {
      writePromptToNode(app, this.targetNode, text)
    }
    const ta = this.tabPanels.helper?.querySelector('#ds-helper-prompt')
    if (ta && ta.value !== text) ta.value = text
  }

  // =========================================================================
  // Tab 1: Prompt Helper + Gemini AI Enhance + Speech TTS Guide
  // =========================================================================
  renderHelperTab(fullRebuild = true) {
    const panel = this.tabPanels.helper
    if (!panel) return

    // Preserve textarea focus if user is actively typing inside it
    const activeTa = document.activeElement?.id === 'ds-helper-prompt'
    if (!fullRebuild && activeTa) return

    const scope = this.getActiveScope()
    const node = this.targetNode
    const refUrls = node && scope !== 'speech' ? collectConnectedImageUrls(app, node) : []
    const currentWf = readWidgetStr(node, 'workflow')

    const scopeBar = h('div', { className: 'ds-scope-bar' },
      ...[
        { id: 'image', label: '🖼️ 图像提示词' },
        { id: 'video', label: '🎬 视频提示词' },
        { id: 'speech', label: '🎙️ 语音配音' },
      ].map((s) => h('button', {
        type: 'button',
        className: 'ds-scope-btn',
        dataset: { scope: s.id, active: scope === s.id ? '1' : '0' },
        onClick: () => {
          this.manualScope = s.id
          this.renderHelperTab(true)
        },
      }, s.label)),
    )

    // Prompt editor + AI enhance bar
    const promptTa = h('textarea', {
      id: 'ds-helper-prompt',
      className: 'ds-textarea',
      rows: 4,
      value: this.draftPrompt,
      placeholder: scope === 'speech'
        ? '输入配音台词（与当前选中语音节点双向同步，IndexTTS 支持 <行|XING2> 拼音纠错）…'
        : (scope === 'video'
          ? '输入镜头创意或选中画布视频节点后点击下方词条/模板/AI扩写…'
          : '输入画面创意或选中画布图像节点后点击下方词条/模板/AI扩写…'),
      onInput: (e) => {
        this.draftPrompt = e.target.value
        if (this.targetNode) writePromptToNode(app, this.targetNode, this.draftPrompt)
      },
      onKeydown: (e) => e.stopPropagation(),
    })

    const modelSelect = h('select', {
      id: 'ds-helper-model',
      className: 'ds-select',
      style: 'flex: 1 1 150px; min-width: 130px; padding: 5px 8px;',
      onChange: (e) => { prefs.enhanceModel = e.target.value },
    }, ...GEMINI_TEXT_MODELS.map((m) => h('option', {
      value: m.id,
      selected: prefs.enhanceModel === m.id,
    }, m.short)))

    const aiBtnLabel = this.aiEnhancing
      ? '⏳ 扩写中…'
      : (scope === 'speech'
        ? '⚡ AI 润色台词'
        : (refUrls.length > 0
          ? (scope === 'video' ? `⚡ 识图写视频 (${refUrls.length}图)` : `⚡ 识图写生图 (${refUrls.length}图)`)
          : '⚡ AI 扩写'))

    const aiBtn = h('button', {
      type: 'button',
      className: 'ds-btn ds-btn--primary',
      disabled: this.aiEnhancing,
      onClick: () => void this.onAiEnhance(scope, refUrls, currentWf),
    }, aiBtnLabel)

    const undoBtn = this.prevPromptBeforeAi !== null && !this.aiEnhancing
      ? h('button', {
          type: 'button',
          className: 'ds-btn',
          title: '撤销刚才的 AI 扩写',
          onClick: () => {
            this.commitPrompt(this.prevPromptBeforeAi)
            this.prevPromptBeforeAi = null
            this.aiMsg = null
            this.renderHelperTab(true)
          },
        }, '↩ 撤销')
      : null

    const copyBtn = h('button', {
      type: 'button',
      className: 'ds-btn',
      title: '复制当前提示词到剪贴板',
      onClick: async () => {
        try {
          await navigator.clipboard.writeText(this.draftPrompt || '')
          this.aiMsg = { type: 'ok', text: '已复制到剪贴板！' }
          this.renderHelperTab(true)
        } catch {
          this.aiMsg = { type: 'err', text: '浏览器限制复制，请手动全选复制。' }
          this.renderHelperTab(true)
        }
      },
    }, '📋 复制')

    const clearBtn = h('button', {
      type: 'button',
      className: 'ds-btn',
      title: '清空当前输入框',
      onClick: () => {
        this.commitPrompt('')
        this.renderHelperTab(true)
      },
    }, '清空')

    const editorCard = h('div', { className: 'ds-card' },
      h('label', { className: 'ds-label', for: 'ds-helper-prompt' },
        h('span', {}, node ? '📝 实时同步提示词框' : '📝 草稿提示词框（点选画布节点可自动写入）'),
        h('span', { style: 'font-weight:400; color: var(--ds-text-muted);' }, `${this.draftPrompt.length} 字`),
      ),
      promptTa,
      h('div', { className: 'ds-row' }, aiBtn, undoBtn, copyBtn, clearBtn),
      h('div', { className: 'ds-row' },
        h('label', { for: 'ds-helper-model', style: 'font-size: 11px; color: var(--ds-text-muted); white-space: nowrap;' }, '扩写模型：'),
        modelSelect,
      ),
      this.aiMsg
        ? h('div', {
            className: `ds-msg ds-msg--${this.aiMsg.type}`,
            role: this.aiMsg.type === 'err' ? 'alert' : 'status',
            'aria-live': 'polite',
          }, this.aiMsg.text)
        : null,
    )

    const inner = h('div', { className: 'ds-panel-inner' }, scopeBar, editorCard)

    if (scope === 'image') {
      inner.append(
        this.buildQuickPromptSection(IMAGE_QUICK_PROMPTS),
        ...IMAGE_ENHANCE_CATEGORIES.map((cat) => this.buildTagCategory(cat)),
        this.buildTemplateSection('📋 工业级生图模板（自动保留你已写的主体）', IMAGE_TEMPLATES),
      )
    } else if (scope === 'video') {
      inner.append(
        this.buildAudioVideoQuickLinkCard(node, 'video'),
        ...VIDEO_ENHANCE_CATEGORIES.map((cat) => this.buildTagCategory(cat)),
        this.buildTemplateSection('🎬 H3 / Omni 视频工业模板（点击套用）', VIDEO_TEMPLATES),
      )
    } else {
      inner.append(
        this.buildAudioVideoQuickLinkCard(node, 'speech'),
        ...this.buildSpeechHelperSections(node, currentWf),
      )
    }

    panel.replaceChildren(inner)
  }

  buildAudioVideoQuickLinkCard(node, scope) {
    const isVideoSel = node?.comfyClass === 'ComfyTV.VideoStage'
    const isSpeechSel = node?.comfyClass === 'ComfyTV.SpeechStage'
    const hintText = isVideoSel
      ? `当前已联动视频节点「${node.title || '视频阶段'} (#${node.id})」：若画布已有语音卡将自动复用连线，若无语音卡将自动创建「捏音色 ➔ IndexTTS配音」并连好！`
      : (isSpeechSel
        ? `当前已联动语音节点「${node.title || '语音阶段'} (#${node.id})」：一键将它与画布视频节点自动连线！`
        : '无需手拖连线：自动识别画布已有语音/视频节点（或新建缺失节点）并完成插槽绑定。')

    return h('div', { className: 'ds-link-box' },
      h('div', { className: 'ds-label', style: 'color: var(--ds-speech-fg);' },
        h('span', {}, '🔗 音画节点一键出线连接'),
        h('span', { style: 'font-weight: 400; font-size: 11px;' }, '全自动插槽连线'),
      ),
      h('div', { style: 'font-size: 11px; color: var(--ds-text-mid); line-height: 1.45;' }, hintText),
      h('button', {
        type: 'button',
        className: 'ds-btn ds-btn--primary',
        style: 'width: 100%;',
        onClick: () => {
          const res = linkSpeechAndVideoMuxOnCanvas(app, this.targetNode, {
            muxMode: 'mix',
            speechText: scope === 'speech' ? this.draftPrompt : '',
          })
          this.aiMsg = res.ok
            ? {
                type: 'ok',
                text: `已自动连线：${res.speechTitle} + ${res.videoTitle} ➔ ${res.muxTitle}（混音模式，保留视频环境声效并叠加清晰配音）！`,
              }
            : { type: 'err', text: res.error || '创建合成音轨连线失败' }
          this.renderNodeBar()
          this.renderHelperTab(true)
        },
      }, '🔊 一键连入「合成音轨」节点 (配音 + 视频混音)'),
      h('div', { className: 'ds-row' },
        h('button', {
          type: 'button',
          className: 'ds-btn',
          style: 'flex: 1 1 170px;',
          title: '将语音节点直接连入 R2V 视频节点的 audio 参考插槽 (<Audio 1>)，驱动 Hybrid b30-49 / MiniMax H3 原生对口型',
          onClick: () => {
            const res = linkSpeechToR2vVideoOnCanvas(app, this.targetNode, {
              speechText: scope === 'speech' ? this.draftPrompt : '',
            })
            if (res.ok) {
              const extra = [
                res.switchedWorkflow ? `已自动切换为「${res.switchedWorkflow}」` : '',
                res.filledPrompt ? '已自动填入 <Audio 1> 口型对白提示词' : '',
              ].filter(Boolean).join('，')
              this.aiMsg = {
                type: 'ok',
                text: `已直连声纹口型：${res.speechTitle} ➔ ${res.videoTitle} 的 audio 插槽${extra ? `（${extra}）` : ''}！`,
              }
              if (this.targetNode?.comfyClass === 'ComfyTV.VideoStage' && res.filledPrompt) {
                this.draftPrompt = readWidgetStr(this.targetNode, 'main_prompt')
              }
            } else {
              this.aiMsg = { type: 'err', text: res.error || '直连 R2V 音频插槽失败' }
            }
            this.renderNodeBar()
            this.renderHelperTab(true)
          },
        }, '👄 直连 R2V 视频口型 (@audio_1)'),
        h('button', {
          type: 'button',
          className: 'ds-btn',
          style: 'flex: 1 1 140px;',
          title: '单独在画布新建「Qwen3 许愿捏音色 ➔ IndexTTS-2.5 锁音色情绪配音」双节点串联',
          onClick: () => {
            const ok = spawnSpeechChainOnCanvas(app, {
              speechText: scope === 'speech' ? this.draftPrompt : '',
            })
            this.aiMsg = ok
              ? { type: 'ok', text: '已在画布创建「许愿捏音色 ➔ IndexTTS 锁音色情绪配音」双卡串联！' }
              : { type: 'err', text: '未检测到 ComfyTV.SpeechStage 节点，请确认 ComfyTV 已正常加载。' }
            this.renderHelperTab(true)
          },
        }, '🎙️ 新建捏音色双卡链'),
      ),
    )
  }

  buildQuickPromptSection(items) {
    return h('div', { className: 'ds-card' },
      h('div', { className: 'ds-label' }, '🎨 电影风格快捷起步（点击追加 / 再点移除）'),
      h('div', { className: 'ds-row' }, ...items.map((item) => h('button', {
        type: 'button',
        className: 'ds-chip',
        title: item.prompt,
        dataset: { active: hasTagInText(this.draftPrompt, item.prompt) ? '1' : '0' },
        onClick: () => {
          this.commitPrompt(toggleTagInText(this.draftPrompt, item.prompt))
          this.renderHelperTab(true)
        },
      }, item.label))),
    )
  }

  buildTagCategory(cat) {
    return h('div', { className: 'ds-card' },
      h('div', { className: 'ds-label' }, cat.title),
      h('div', { className: 'ds-row' }, ...cat.tags.map((tag) => h('button', {
        type: 'button',
        className: 'ds-chip',
        dataset: { active: hasTagInText(this.draftPrompt, tag) ? '1' : '0' },
        onClick: () => {
          this.commitPrompt(toggleTagInText(this.draftPrompt, tag))
          this.renderHelperTab(true)
        },
      }, tag))),
    )
  }

  buildTemplateSection(title, templates) {
    return h('div', { className: 'ds-card' },
      h('div', { className: 'ds-label' }, title),
      h('div', { className: 'ds-row' }, ...templates.map((tpl) => h('button', {
        type: 'button',
        className: 'ds-tpl',
        title: tpl.template,
        onClick: () => {
          this.commitPrompt(applyTemplateToText(this.draftPrompt, tpl.template))
          this.renderHelperTab(true)
        },
      }, tpl.label))),
    )
  }

  buildSpeechHelperSections(node, currentWf) {
    const isSpeechNode = node?.comfyClass === 'ComfyTV.SpeechStage'
    const curVoice = isSpeechNode ? readWidgetStr(node, 'voice') : ''
    const curRef = isSpeechNode ? readWidgetStr(node, 'reference_text') : ''
    const wfLow = (currentWf || '').toLowerCase()

    const fillSpeechField = (fieldName, val, mode = 'replace') => {
      if (!isSpeechNode) {
        this.aiMsg = { type: 'info', text: `请先在画布上点选一个「语音阶段」节点，再一键写入 ${fieldName}（已同时复制到剪贴板）。` }
        navigator.clipboard?.writeText?.(val).catch(() => {})
        this.renderHelperTab(true)
        return
      }
      const next = mode === 'append' ? `${readWidgetStr(node, fieldName)}${val}` : val
      writeWidget(app, node, fieldName, next)
      this.aiMsg = { type: 'ok', text: `已写入当前语音节点的「${fieldName === 'voice' ? '音色' : '参考文本/指令'}」` }
      this.renderHelperTab(true)
    }

    // 1. Voice quick fill card
    const voiceCard = h('div', { className: 'ds-card' },
      h('div', { className: 'ds-label' },
        h('span', {}, '🎤 一键填入「音色 (voice)」'),
        curVoice ? h('span', { style: 'color: var(--ds-accent-text);' }, `当前：${curVoice}`) : null,
      ),
      h('div', { style: 'font-size: 11px; color: var(--ds-text-muted);' }, 'Qwen3 CustomVoice 官方 9 大精品音色：'),
      h('div', { className: 'ds-row' }, ...SPEECH_QWEN_VOICES.map((v) => h('button', {
        type: 'button',
        className: 'ds-chip',
        dataset: { active: curVoice === v.value ? '1' : '0' },
        onClick: () => fillSpeechField('voice', v.value),
      }, v.label))),
      h('div', { style: 'font-size: 11px; color: var(--ds-text-muted); margin-top: 4px;' }, '内置克隆音色库关键词（未接参考音频时生效）：'),
      h('div', { className: 'ds-row' },
        ...SPEECH_CLONE_KEYWORDS.map((kw) => h('button', {
          type: 'button',
          className: 'ds-chip',
          dataset: { active: curVoice === kw ? '1' : '0' },
          onClick: () => fillSpeechField('voice', kw),
        }, kw)),
        h('button', {
          type: 'button',
          className: 'ds-chip',
          onClick: () => fillSpeechField('voice', ''),
        }, '清空音色'),
      ),
    )

    // 2. Reference text / Instruct quick fill card
    const instructCard = h('div', { className: 'ds-card' },
      h('div', { className: 'ds-label' },
        h('span', {}, '✨ 一键填入「参考文本 / 指令 (reference_text)」'),
      ),
      curRef ? h('div', { style: 'font-size: 11px; color: var(--ds-text-muted); word-break: break-all;' }, `当前内容：${curRef}`) : null,
      h('div', { style: 'font-size: 11px; color: var(--ds-text-muted);' }, '① Qwen3 许愿捏音色（人设声线描述）：'),
      h('div', { className: 'ds-row' }, ...SPEECH_DESIGN_PRESETS.map((p) => h('button', {
        type: 'button',
        className: 'ds-tpl',
        title: p.text,
        onClick: () => fillSpeechField('reference_text', p.text),
      }, p.label))),
      h('div', { style: 'font-size: 11px; color: var(--ds-text-muted); margin-top: 4px;' }, '② Qwen3 内置音色 / IndexTTS 情绪与方言指令：'),
      h('div', { className: 'ds-row' }, ...SPEECH_EMOTION_PRESETS.map((p) => h('button', {
        type: 'button',
        className: 'ds-chip',
        title: p.text,
        onClick: () => fillSpeechField('reference_text', p.text),
      }, p.label))),
    )

    // 3. IndexTTS polyphone pinyin helper
    const pinyinCard = h('div', { className: 'ds-card' },
      h('div', { className: 'ds-label' }, '🔤 IndexTTS-2.5 多音字拼音纠错（点击插入台词框）'),
      h('div', { className: 'ds-row' }, ...SPEECH_PINYIN_SNIPPETS.map((sn) => h('button', {
        type: 'button',
        className: 'ds-chip',
        onClick: () => {
          this.commitPrompt(`${this.draftPrompt}${sn.text}`)
          this.renderHelperTab(true)
        },
      }, sn.label))),
    )

    // 4. 5-Workflow cheat sheet (highlights current active workflow)
    const guidesCard = h('div', { className: 'ds-card' },
      h('div', { className: 'ds-label' }, '📖 5 套语音工作流填法速查（语言选 Auto 或 Mandarin Chinese）'),
      ...SPEECH_WORKFLOW_GUIDES.map((g) => {
        const matched = wfLow && g.match.some((m) => wfLow.includes(m))
        return h('div', { className: 'ds-guide-card', dataset: { active: matched ? '1' : '0' } },
          h('div', { className: 'ds-guide-card__title' }, `${matched ? '👉 ' : ''}${g.title}`),
          h('div', { className: 'ds-guide-card__row' }, h('b', {}, '音色：'), g.voiceTip),
          h('div', { className: 'ds-guide-card__row' }, h('b', {}, '指令/参考文本：'), g.refTip),
          h('div', { className: 'ds-guide-card__row' }, h('b', {}, '台词：'), g.promptTip),
        )
      }),
    )

    return [voiceCard, instructCard, pinyinCard, guidesCard]
  }

  async onAiEnhance(scope, refUrls, workflowLabel) {
    if (this.aiEnhancing) return
    const current = this.draftPrompt.trim()
    if (!current && refUrls.length === 0) {
      this.aiMsg = { type: 'err', text: '请先输入一句简短想法，或选中已连参考图的节点后再点 AI 扩写。' }
      this.renderHelperTab(true)
      return
    }
    this.aiEnhancing = true
    this.aiMsg = null
    this.renderHelperTab(true)

    try {
      const aspectRatio = readWidgetStr(this.targetNode, 'aspect_ratio') || '16:9'
      const durationVal = Number(readWidgetStr(this.targetNode, 'duration_s')) || 5
      const audioCount = scope === 'video' ? countConnectedAudioSlots(app, this.targetNode) : 0
      const resp = await api.fetchApi('/director_studio/ai/enhance_prompt', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          prompt: current,
          media_kind: scope,
          workflow_label: workflowLabel,
          aspect_ratio: aspectRatio,
          duration_s: durationVal,
          audio_count: audioCount,
          image_urls: refUrls.slice(0, 4),
          model: prefs.enhanceModel,
        }),
      })
      const data = await resp.json().catch(() => ({}))
      if (!resp.ok || !data?.ok || !data?.prompt) {
        throw new Error(data?.error || `HTTP ${resp.status}`)
      }
      this.prevPromptBeforeAi = this.draftPrompt
      this.commitPrompt(String(data.prompt))
      this.aiMsg = { type: 'ok', text: this.targetNode ? '扩写完成并已同步写入当前节点（可点「撤销」还原）' : '扩写完成（未选节点，可一键复制或点选节点后同步）' }
    } catch (err) {
      this.aiMsg = { type: 'err', text: err?.message || String(err) }
    } finally {
      this.aiEnhancing = false
      this.renderHelperTab(true)
    }
  }

  // =========================================================================
  // Tab 2: AI Director Breakdown Studio
  // =========================================================================
  renderBreakdownTab() {
    const panel = this.tabPanels.breakdown
    if (!panel) return

    const bannerDesc = this.bdTtsMode === 'mux'
      ? 'Gemini 导演自动拆解分镜与台词，一键生成并连线【角色锁脸 + Qwen3许愿声线总卡 → 各镜首帧 + 视频 + IndexTTS情绪配音 → 🔊 合成音轨 → 全片拼接】完整节点链。'
      : (this.bdTtsMode === 'r2v_audio'
        ? 'Gemini 导演自动拆解分镜与台词，一键生成并连线【角色锁脸 + Qwen3许愿声线总卡 → 各镜首帧 + IndexTTS声纹台词 → 🎬 R2V口型视频 (<Audio 1>) → 全片拼接】完整节点链。'
        : 'Gemini 导演自动拆解连贯分镜，生成【角色锁脸总卡 → 各镜首帧图 → 视频生成 → 一键拼接成片】完整工作流节点链。')

    const banner = h('div', { className: 'ds-banner' },
      h('strong', {}, '🎬 一句话剧本 ➔ 自动拆镜并铺满音画节点链'),
      bannerDesc,
    )

    const demosRow = h('div', { className: 'ds-row' },
      h('span', { style: 'font-size: 11px; color: var(--ds-text-muted);' }, '灵感示例：'),
      ...DIRECTOR_DEMOS.map((d) => h('button', {
        type: 'button',
        className: 'ds-chip',
        onClick: () => {
          this.bdScript = d.script
          this.bdStyle = d.style
          this.bdRatio = d.ratio
          if (d.voiceWish) this.bdVoiceWish = d.voiceWish
          this.renderBreakdownTab()
        },
      }, d.label)),
    )

    const scriptTa = h('textarea', {
      id: 'ds-bd-script',
      className: 'ds-textarea',
      rows: 4,
      value: this.bdScript,
      placeholder: '输入故事梗概、短视频脚本、广告创意或分场剧情…',
      onInput: (e) => { this.bdScript = e.target.value },
      onKeydown: (e) => e.stopPropagation(),
    })

    const shotPills = h('div', { className: 'ds-row', role: 'radiogroup', 'aria-label': '分镜数量' },
      ...[2, 3, 4, 5, 6].map((n) => h('button', {
        type: 'button',
        role: 'radio',
        'aria-checked': this.bdShots === n ? 'true' : 'false',
        className: 'ds-chip',
        dataset: { active: this.bdShots === n ? '1' : '0' },
        onClick: () => { this.bdShots = n; this.renderBreakdownTab() },
      }, `${n} 镜`)),
    )

    const ratioPills = h('div', { className: 'ds-row', role: 'radiogroup', 'aria-label': '目标画幅比例' },
      ...['16:9', '9:16', '21:9', '1:1', '3:4'].map((r) => h('button', {
        type: 'button',
        role: 'radio',
        'aria-checked': this.bdRatio === r ? 'true' : 'false',
        className: 'ds-chip',
        dataset: { active: this.bdRatio === r ? '1' : '0' },
        onClick: () => { this.bdRatio = r; this.renderBreakdownTab() },
      }, r)),
    )

    const durPills = h('div', { className: 'ds-row', role: 'radiogroup', 'aria-label': '单镜时长' },
      ...[4, 5, 6, 8].map((d) => h('button', {
        type: 'button',
        role: 'radio',
        'aria-checked': this.bdDuration === d ? 'true' : 'false',
        className: 'ds-chip',
        dataset: { active: this.bdDuration === d ? '1' : '0' },
        onClick: () => { this.bdDuration = d; this.renderBreakdownTab() },
      }, `${d}s`)),
    )

    const engineSel = h('select', {
      id: 'ds-bd-engine',
      className: 'ds-select',
      onChange: (e) => {
        this.bdEngine = e.target.value
        if (this.bdTtsMode === 'r2v_audio' && !isR2vEngine(this.bdEngine)) {
          this.bdTtsMode = 'mux'
          prefs.breakdownTtsMode = 'mux'
          this.renderBreakdownTab()
        }
      },
    }, ...VIDEO_ENGINES.map((eng) => h('option', {
      value: eng.id,
      selected: this.bdEngine === eng.id,
    }, eng.label)))

    const modelSel = h('select', {
      id: 'ds-bd-model',
      className: 'ds-select',
      onChange: (e) => { prefs.breakdownModel = e.target.value },
    }, ...GEMINI_TEXT_MODELS.map((m) => h('option', {
      value: m.id,
      selected: prefs.breakdownModel === m.id,
    }, m.full)))

    // TTS Audio Node Chain Card
    const activeTtsSpec = DIRECTOR_TTS_MODES.find((m) => m.id === this.bdTtsMode) || DIRECTOR_TTS_MODES[0]
    const ttsModeBtns = h('div', { className: 'ds-tts-mode-bar', role: 'radiogroup', 'aria-label': 'AI配音节点连线模式' },
      ...DIRECTOR_TTS_MODES.map((m) => h('button', {
        type: 'button',
        role: 'radio',
        'aria-checked': this.bdTtsMode === m.id ? 'true' : 'false',
        className: 'ds-scope-btn',
        dataset: { scope: m.id === 'off' ? 'none' : 'speech', active: this.bdTtsMode === m.id ? '1' : '0' },
        onClick: () => {
          this.bdTtsMode = m.id
          prefs.breakdownTtsMode = m.id
          if (m.id === 'r2v_audio' && !isR2vEngine(this.bdEngine)) {
            this.bdEngine = 'h3-hybrid-pika-r2v'
          }
          this.renderBreakdownTab()
        },
      }, m.short)),
    )

    const voiceWishInput = h('input', {
      id: 'ds-bd-voice-wish',
      type: 'text',
      className: 'ds-input',
      value: this.bdVoiceWish,
      placeholder: '留空由 Gemini 导演根据角色自动捏音色，或点选上方声线预设…',
      onInput: (e) => { this.bdVoiceWish = e.target.value },
      onKeydown: (e) => {
        if (e.isComposing) return
        e.stopPropagation()
      },
    })

    const ttsSubControls = this.bdTtsMode !== 'off'
      ? [
          h('div', {},
            h('div', { className: 'ds-label', style: 'margin-bottom: 5px;' }, '台词分配策略'),
            h('div', { className: 'ds-row', role: 'radiogroup', 'aria-label': '台词分配策略' },
              ...DIRECTOR_SPEECH_STYLES.map((st) => h('button', {
                type: 'button',
                role: 'radio',
                'aria-checked': this.bdSpeechStyle === st.id ? 'true' : 'false',
                className: 'ds-chip',
                dataset: { active: this.bdSpeechStyle === st.id ? '1' : '0' },
                onClick: () => {
                  this.bdSpeechStyle = st.id
                  prefs.breakdownSpeechStyle = st.id
                  this.renderBreakdownTab()
                },
              }, st.label)),
            ),
          ),
          this.bdTtsMode === 'mux'
            ? h('div', {},
                h('label', { className: 'ds-label', for: 'ds-bd-mux-mode', style: 'margin-bottom: 5px;' }, '合成音轨混音方式'),
                h('select', {
                  id: 'ds-bd-mux-mode',
                  className: 'ds-select',
                  onChange: (e) => {
                    this.bdMuxMode = e.target.value
                    prefs.breakdownMuxMode = this.bdMuxMode
                  },
                }, ...DIRECTOR_MUX_MODES.map((mm) => h('option', {
                  value: mm.id,
                  selected: this.bdMuxMode === mm.id,
                }, mm.label))),
              )
            : null,
          h('div', {},
            h('label', { className: 'ds-label', for: 'ds-bd-voice-wish', style: 'margin-bottom: 5px;' },
              h('span', {}, '角色声线人设（Qwen3 许愿锁声线）'),
              this.bdVoiceWish
                ? h('button', {
                    type: 'button',
                    className: 'ds-chip',
                    style: 'padding: 1px 7px; font-size: 10.5px;',
                    onClick: () => { this.bdVoiceWish = ''; this.renderBreakdownTab() },
                  }, '🤖 改由AI自动设计')
                : h('span', { style: 'font-weight: 400; font-size: 11px; color: var(--ds-text-muted);' }, '当前：AI自动设计'),
            ),
            h('div', { className: 'ds-row', style: 'margin-bottom: 6px;' },
              ...SPEECH_DESIGN_PRESETS.map((p) => h('button', {
                type: 'button',
                className: 'ds-chip',
                title: p.text,
                dataset: { active: this.bdVoiceWish === p.text ? '1' : '0' },
                onClick: () => {
                  this.bdVoiceWish = this.bdVoiceWish === p.text ? '' : p.text
                  this.renderBreakdownTab()
                },
              }, p.label)),
            ),
            voiceWishInput,
          ),
          (this.patchStatus && !this.patchStatus.tts_breakdown_ready)
            ? h('div', { className: 'ds-msg ds-msg--info', role: 'status' },
                '💡 检测到 ComfyUI 控制台尚未重启加载最新配音拆镜协议：建议重启一次 ComfyUI 窗口以激活 AI 分镜写台词与自动捏声线（未重启前点击拆镜也会自动提取对白并完成全套配音连线）。',
              )
            : null,
        ]
      : []

    const ttsCard = h('div', { className: 'ds-card' },
      h('div', { className: 'ds-label' },
        h('span', {}, '🎙️ AI 配音与音色锁死节点链（Qwen3-TTS + IndexTTS-2.5）'),
      ),
      ttsModeBtns,
      h('div', { style: 'font-size: 11px; color: var(--ds-text-muted); line-height: 1.45;' }, activeTtsSpec.desc),
      ...ttsSubControls,
    )

    const styleInput = h('input', {
      id: 'ds-bd-style',
      type: 'text',
      className: 'ds-input',
      value: this.bdStyle,
      onInput: (e) => { this.bdStyle = e.target.value },
      onKeydown: (e) => {
        if (e.isComposing) return
        e.stopPropagation()
      },
    })

    const lockCb = h('input', {
      id: 'ds-bd-lock-char',
      type: 'checkbox',
      checked: this.bdLockChar,
      onChange: (e) => { this.bdLockChar = e.target.checked },
    })
    const concatCb = h('input', {
      id: 'ds-bd-concat',
      type: 'checkbox',
      checked: this.bdConcat,
      onChange: (e) => { this.bdConcat = e.target.checked },
    })

    const buildBtnLabel = this.bdLoading
      ? '⏳ Gemini 正在拆解剧本与配音台词并铺设连线…'
      : (this.bdTtsMode === 'off'
        ? '🎬 一键拆镜并铺满画布'
        : '🎬🎙️ 一键拆镜 + 自动生成配音节点链')

    const buildBtn = h('button', {
      type: 'button',
      className: 'ds-btn ds-btn--primary',
      style: 'width: 100%; padding: 10px 14px;',
      disabled: this.bdLoading,
      onClick: () => void this.onRunBreakdown(),
    }, buildBtnLabel)

    const inner = h('div', { className: 'ds-panel-inner' },
      banner,
      demosRow,
      h('div', { className: 'ds-card' },
        h('label', { className: 'ds-label', for: 'ds-bd-script' }, '剧本 / 创意梗概'),
        scriptTa,
      ),
      h('div', { className: 'ds-card' },
        h('div', { className: 'ds-grid-2' },
          h('div', {}, h('div', { className: 'ds-label', style: 'margin-bottom:5px;' }, '分镜数量'), shotPills),
          h('div', {}, h('div', { className: 'ds-label', style: 'margin-bottom:5px;' }, '单镜时长'), durPills),
        ),
        h('div', {}, h('div', { className: 'ds-label', style: 'margin-bottom:5px;' }, '目标画幅比例'), ratioPills),
        h('div', {}, h('label', { className: 'ds-label', for: 'ds-bd-engine', style: 'margin-bottom:5px;' }, '视频生成引擎'), engineSel),
        h('div', {}, h('label', { className: 'ds-label', for: 'ds-bd-model', style: 'margin-bottom:5px;' }, '拆镜大模型'), modelSel),
      ),
      ttsCard,
      h('div', { className: 'ds-card' },
        h('label', { className: 'ds-label', for: 'ds-bd-style' }, '视觉风格基调'),
        h('div', { className: 'ds-row' }, ...DIRECTOR_STYLE_PRESETS.map((st) => h('button', {
          type: 'button',
          className: 'ds-chip',
          dataset: { active: this.bdStyle === st ? '1' : '0' },
          onClick: () => { this.bdStyle = st; this.renderBreakdownTab() },
        }, st.slice(0, 14) + (st.length > 14 ? '…' : '')))),
        styleInput,
      ),
      h('div', { className: 'ds-card' },
        h('div', { style: 'display:flex; align-items:center; gap:8px;' },
          lockCb,
          h('label', { for: 'ds-bd-lock-char', style: 'cursor:pointer;' }, '自动创建【主角一致性设定总卡】并连线锁脸'),
        ),
        h('div', { style: 'display:flex; align-items:center; gap:8px;' },
          concatCb,
          h('label', { for: 'ds-bd-concat', style: 'cursor:pointer;' }, '末尾自动挂载【全片拼接成片】节点'),
        ),
      ),
      this.bdMsg
        ? h('div', {
            className: `ds-msg ds-msg--${this.bdMsg.type}`,
            role: this.bdMsg.type === 'err' ? 'alert' : 'status',
            'aria-live': 'polite',
          }, this.bdMsg.text)
        : null,
      buildBtn,
    )

    panel.replaceChildren(inner)
  }

  async onRunBreakdown() {
    if (this.bdLoading) return
    if (!this.bdScript.trim()) {
      this.bdMsg = { type: 'err', text: '请先输入剧本或点击上方灵感示例。' }
      this.renderBreakdownTab()
      return
    }
    this.bdLoading = true
    this.bdMsg = null
    this.renderBreakdownTab()

    try {
      const effectiveEngine = (this.bdTtsMode === 'r2v_audio' && !isR2vEngine(this.bdEngine))
        ? 'h3-hybrid-pika-r2v'
        : this.bdEngine
      const wfCandidates = videoWorkflowCandidates(effectiveEngine)
      const resp = await api.fetchApi('/director_studio/ai/breakdown_script', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          script: this.bdScript.trim(),
          shot_count: this.bdShots,
          aspect_ratio: this.bdRatio,
          duration_s: this.bdDuration,
          style: this.bdStyle.trim(),
          lock_character: this.bdLockChar,
          video_workflow: wfCandidates[0],
          tts_mode: this.bdTtsMode,
          mux_mode: this.bdMuxMode,
          speech_style: this.bdSpeechStyle,
          voice_wish: this.bdVoiceWish.trim(),
          model: prefs.breakdownModel,
        }),
      })
      const data = await resp.json().catch(() => ({}))
      if (!resp.ok || !data?.ok || !Array.isArray(data?.shots) || data.shots.length === 0) {
        throw new Error(data?.error || `拆镜失败 (HTTP ${resp.status})`)
      }

      const summary = await buildBreakdownOnCanvas(app, data, {
        aspectRatio: this.bdRatio,
        durationS: this.bdDuration,
        videoEngine: effectiveEngine,
        lockCharacter: this.bdLockChar,
        addConcatNode: this.bdConcat,
        ttsMode: this.bdTtsMode,
        muxMode: this.bdMuxMode,
        voiceWish: this.bdVoiceWish.trim(),
      })
      const shotCount = typeof summary === 'number' ? summary : summary.shotCount
      const speechCount = typeof summary === 'object' ? summary.speechCount : 0
      const runGuide = this.bdTtsMode === 'mux' && speechCount > 0
        ? `（含 1 张声线总卡 + ${speechCount} 镜 IndexTTS 配音与合成音轨；从左向右依次点击运行：锁脸/声线总卡 → 首帧/视频/配音 → 合成音轨 → 全片拼接）`
        : (this.bdTtsMode === 'r2v_audio' && speechCount > 0
          ? `（含 1 张声线总卡 + ${speechCount} 镜 IndexTTS 声纹直连 R2V 视频口型；从左向右依次点击运行：锁脸/声线总卡 → 首帧与声纹台词 → R2V口型视频 → 全片拼接）`
          : '！可直接从左向右依次点击运行。')

      this.bdMsg = {
        type: 'ok',
        text: `已铺设 ${shotCount} 组分镜节点并完成自动连线（模型：${data.model_used || prefs.breakdownModel}）${runGuide}`,
      }
      app?.extensionManager?.toast?.add?.({
        severity: 'info',
        summary: '🎬 导演拆镜与音画连线完成',
        detail: speechCount > 0
          ? `已铺设 ${shotCount} 镜画面 + ${speechCount} 镜锁音色配音节点链`
          : `已生成 ${shotCount} 组分镜工作流并自动连线`,
        life: 5500,
      })
    } catch (err) {
      this.bdMsg = { type: 'err', text: err?.message || String(err) }
    } finally {
      this.bdLoading = false
      this.renderBreakdownTab()
    }
  }

  // =========================================================================
  // Tab 3: Appearance, Light Mode CSS Patch & Switchable ComfyTV Source Patches
  // =========================================================================
  async fetchPatchStatus() {
    try {
      const resp = await api.fetchApi('/director_studio/patches/status')
      const data = await resp.json().catch(() => null)
      if (data?.ok) {
        this.patchStatus = data
        if (this.activeTab === 'settings') this.renderSettingsTab()
        else if (this.activeTab === 'breakdown') this.renderBreakdownTab()
      }
    } catch {}
  }

  async saveSourcePatchConfig(key, value) {
    this.patchMsg = null
    try {
      const resp = await api.fetchApi('/director_studio/patches/config', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ [key]: !!value }),
      })
      const data = await resp.json().catch(() => null)
      if (!resp.ok || !data?.ok) throw new Error(data?.error || `HTTP ${resp.status}`)
      this.patchStatus = data
      this.patchMsg = {
        type: 'info',
        text: '已保存补丁开关到 comfytv_patches/config.json。请打开根目录「维护工具箱.bat」选择 [3] 离线重新应用补丁开关（或 [1] 更新原作者版本）立即生效。',
      }
    } catch (err) {
      this.patchMsg = { type: 'err', text: err?.message || String(err) }
    }
    this.renderSettingsTab()
  }

  renderSettingsTab() {
    const panel = this.tabPanels.settings
    if (!panel) return

    const makeToggle = (title, desc, checked, onChange, badgeEl = null) => h('label', { className: 'ds-toggle-row', style: 'cursor:pointer;' },
      h('div', { className: 'ds-toggle-row__info' },
        h('div', { className: 'ds-toggle-row__title', style: 'display:flex; align-items:center; gap:6px; flex-wrap:wrap;' }, title, badgeEl),
        h('div', { className: 'ds-toggle-row__desc' }, desc),
      ),
      h('input', { type: 'checkbox', checked, onChange: (e) => onChange(e.target.checked) }),
    )

    const scalePills = h('div', { className: 'ds-row' },
      ...FONT_SCALES.map((s, idx) => h('button', {
        type: 'button',
        className: 'ds-chip',
        dataset: { active: prefs.fontScaleIndex === idx ? '1' : '0' },
        onClick: () => {
          prefs.fontScaleIndex = idx
          applyAllThemePatches()
          if (this.fontBtnEl) this.fontBtnEl.textContent = prefs.fontScaleSpec.short
          this.renderSettingsTab()
        },
      }, `${s.short} ${s.label}`)),
    )

    // Source patch state tags
    const st = this.patchStatus
    const cfg = st?.config ?? { append_pool: true, adaptive_768p: true }
    const applied = st?.state?.patches ?? {}

    const statusBadge = (id) => {
      const item = applied[id]
      if (!item) return h('span', { className: 'ds-status-tag ds-status-tag--off' }, '尚未写入记录')
      if (item.applied) return h('span', { className: 'ds-status-tag ds-status-tag--on' }, '已写入生效')
      if (item.skipped) return h('span', { className: 'ds-status-tag ds-status-tag--warn' }, '锚点冲突已跳过')
      return h('span', { className: 'ds-status-tag ds-status-tag--off' }, '未写入（原版）')
    }

    const inner = h('div', { className: 'ds-panel-inner' },
      h('div', { className: 'ds-card' },
        h('div', { className: 'ds-label' }, '☀️ 外挂样式与即时开关（零改动原版，立刻生效）'),
        makeToggle(
          'ComfyTV 浅色模式完整修复补丁',
          '修复原版在浅色主题下弹窗/下拉框发黑、@ComfyTV 暗底、警告红黄字发浅等问题。',
          prefs.lightModePatch,
          (v) => {
            prefs.lightModePatch = v
            if (this.lightBtnEl) this.lightBtnEl.dataset.active = v ? '1' : '0'
            applyAllThemePatches()
          },
        ),
        makeToggle(
          '语音阶段卡片占位提示增强',
          '自动为语音阶段空白的「音色 / 参考文本」框补上简明中文填写提示。',
          prefs.speechPlaceholders,
          (v) => { prefs.speechPlaceholders = v; if (v) this.placeholderEnhancer?.refresh() },
        ),
        makeToggle(
          '隐藏 ComfyTV 节点原生 Badge 残留',
          '保持 V2 卡片简洁无多余边框徽章。',
          prefs.hideNativeBadges,
          (v) => { prefs.hideNativeBadges = v; applyAllThemePatches() },
        ),
        h('div', { style: 'padding: 6px 2px 2px;' },
          h('div', { className: 'ds-label', style: 'margin-bottom: 6px;' }, '🔤 界面护眼字号缩放'),
          scalePills,
        ),
      ),

      h('div', { className: 'ds-card' },
        h('div', { className: 'ds-label' }, '⚡ 补丁运行期行为控制（立即生效，无需重启）'),
        makeToggle(
          '新节点默认开启「追加攒图 / 攒片」',
          '控制未单独设置的图像/视频阶段默认是追加保留历史还是单轮覆盖。',
          prefs.appendPoolDefault,
          (v) => { prefs.appendPoolDefault = v },
        ),
        makeToggle(
          '预览框按参考图/成图比例自动伸缩',
          '关闭后恢复原版固定预览高度，方便排查或自定义自由拉高。',
          prefs.adaptiveAspectRuntime,
          (v) => { prefs.adaptiveAspectRuntime = v },
        ),
      ),

      h('div', { className: 'ds-card' },
        h('div', { className: 'ds-label' },
          h('span', {}, '🧩 ComfyTV 源码写入补丁开关（随原版更新自动重写）'),
          st?.comfytv_version ? h('span', { className: 'ds-status-tag ds-status-tag--on' }, `ComfyTV v${st.comfytv_version}`) : null,
        ),
        h('div', { style: 'font-size: 11px; color: var(--ds-text-muted); line-height: 1.5;' },
          '以下两个开关保存在根目录 comfytv_patches/config.json。通过「维护工具箱.bat」选 [1] 更新原作者版本或 [3] 重新应用补丁开关都会先还原纯净原版，再按此处开关自动写入；若全关则自动还原为 100% 纯净原版。',
        ),
        makeToggle(
          '补丁 ①：单卡内置追加攒图 / 攒片池',
          'ImageStage & VideoStage 单卡最多攒 48 条结果、左右翻页、缩略图抽屉单删/清空/切覆盖模式。',
          !!cfg.append_pool,
          (v) => void this.saveSourcePatchConfig('append_pool', v),
          statusBadge('append_pool'),
        ),
        makeToggle(
          '补丁 ②：768P 档位 + Auto 自适应比例 + 预览按比例伸缩',
          '新增 768P、Auto 自动跟随上游参考图宽高比、视频默认开启伴音与卡片预览高度贴合。',
          !!cfg.adaptive_768p,
          (v) => void this.saveSourcePatchConfig('adaptive_768p', v),
          statusBadge('adaptive_768p'),
        ),
        this.patchMsg ? h('div', { className: `ds-msg ds-msg--${this.patchMsg.type}` }, this.patchMsg.text) : null,
      ),
    )

    panel.replaceChildren(inner)
  }
}

const studio = new DirectorStudioApp()

app.registerExtension({
  name: 'ComfyUI.DirectorStudio',

  actionBarButtons: [
    {
      icon: 'icon-[lucide--clapperboard]',
      label: '导演工作台',
      tooltip: '打开/收起右侧导演工作台（提示词助手 · AI扩写 · 拆镜台 · 语音指引 · 浅色与补丁设置）',
      onClick: () => studio.toggleDrawer(),
    },
  ],

  setup() {
    studio.mount()
  },
})
