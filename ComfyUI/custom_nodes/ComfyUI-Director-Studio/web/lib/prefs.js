export const FONT_SCALES = [
  { value: 1.0,  short: 'A',   label: '紧凑标准' },
  { value: 1.2,  short: 'A+',  label: '舒适大字' },
  { value: 1.38, short: 'A++', label: '超大护眼' },
]

const KEYS = {
  lightModePatch: 'directorStudio.lightModePatch',
  hideNativeBadges: 'directorStudio.hideNativeBadges',
  speechPlaceholders: 'directorStudio.speechPlaceholders',
  fontScale: 'comfytv.uiFontScale',
  drawerOpen: 'directorStudio.drawerOpen',
  drawerWidth: 'directorStudio.drawerWidth',
  activeTab: 'directorStudio.activeTab',
  enhanceModel: 'comfytv.aiEnhanceModel',
  breakdownModel: 'comfytv.aiBreakdownModel',
  breakdownTtsMode: 'directorStudio.bdTtsMode',
  breakdownMuxMode: 'directorStudio.bdMuxMode',
  breakdownSpeechStyle: 'directorStudio.bdSpeechStyle',
  patchAppendPoolRuntime: 'directorStudio.patch.appendPoolDefault',
  patchAdaptiveAspectRuntime: 'directorStudio.patch.adaptiveAspect',
}

function readBool(key, fallback) {
  try {
    const v = localStorage.getItem(key)
    if (v === null) return fallback
    return v !== '0' && v !== 'false'
  } catch {
    return fallback
  }
}

function writeBool(key, val) {
  try {
    localStorage.setItem(key, val ? '1' : '0')
  } catch {}
}

function readStr(key, fallback) {
  try {
    const v = localStorage.getItem(key)
    return v !== null && v !== '' ? v : fallback
  } catch {
    return fallback
  }
}

function writeStr(key, val) {
  try {
    localStorage.setItem(key, String(val))
  } catch {}
}

export const prefs = {
  get lightModePatch() { return readBool(KEYS.lightModePatch, true) },
  set lightModePatch(v) { writeBool(KEYS.lightModePatch, !!v) },

  get hideNativeBadges() { return readBool(KEYS.hideNativeBadges, true) },
  set hideNativeBadges(v) { writeBool(KEYS.hideNativeBadges, !!v) },

  get speechPlaceholders() { return readBool(KEYS.speechPlaceholders, true) },
  set speechPlaceholders(v) { writeBool(KEYS.speechPlaceholders, !!v) },

  get fontScaleIndex() {
    const raw = Number(readStr(KEYS.fontScale, '1.2'))
    const idx = FONT_SCALES.findIndex((s) => Math.abs(s.value - raw) < 0.04)
    return idx >= 0 ? idx : 1
  },
  set fontScaleIndex(idx) {
    const spec = FONT_SCALES[((idx % FONT_SCALES.length) + FONT_SCALES.length) % FONT_SCALES.length]
    writeStr(KEYS.fontScale, spec.value)
  },
  get fontScaleSpec() {
    return FONT_SCALES[this.fontScaleIndex]
  },

  get drawerOpen() { return readBool(KEYS.drawerOpen, false) },
  set drawerOpen(v) { writeBool(KEYS.drawerOpen, !!v) },

  get drawerWidth() {
    const n = Number(readStr(KEYS.drawerWidth, '440'))
    return Number.isFinite(n) ? Math.max(350, Math.min(680, Math.round(n))) : 440
  },
  set drawerWidth(v) {
    const clamped = Math.max(350, Math.min(680, Math.round(Number(v) || 440)))
    writeStr(KEYS.drawerWidth, clamped)
  },

  get activeTab() {
    const v = readStr(KEYS.activeTab, 'helper')
    return ['breakdown', 'helper', 'settings'].includes(v) ? v : 'helper'
  },
  set activeTab(v) { writeStr(KEYS.activeTab, v) },

  get enhanceModel() { return readStr(KEYS.enhanceModel, 'gemini-4-hydrogen') },
  set enhanceModel(v) { writeStr(KEYS.enhanceModel, v) },

  get breakdownModel() { return readStr(KEYS.breakdownModel, 'gemini-4-carbon') },
  set breakdownModel(v) { writeStr(KEYS.breakdownModel, v) },

  get breakdownTtsMode() {
    const v = readStr(KEYS.breakdownTtsMode, 'mux')
    return ['mux', 'r2v_audio', 'off'].includes(v) ? v : 'mux'
  },
  set breakdownTtsMode(v) { writeStr(KEYS.breakdownTtsMode, v) },

  get breakdownMuxMode() {
    const v = readStr(KEYS.breakdownMuxMode, 'mix')
    return ['mix', 'replace'].includes(v) ? v : 'mix'
  },
  set breakdownMuxMode(v) { writeStr(KEYS.breakdownMuxMode, v) },

  get breakdownSpeechStyle() {
    const v = readStr(KEYS.breakdownSpeechStyle, 'auto')
    return ['auto', 'narration', 'dialogue_only'].includes(v) ? v : 'auto'
  },
  set breakdownSpeechStyle(v) { writeStr(KEYS.breakdownSpeechStyle, v) },

  get appendPoolDefault() { return readBool(KEYS.patchAppendPoolRuntime, true) },
  set appendPoolDefault(v) { writeBool(KEYS.patchAppendPoolRuntime, !!v) },

  get adaptiveAspectRuntime() { return readBool(KEYS.patchAdaptiveAspectRuntime, true) },
  set adaptiveAspectRuntime(v) { writeBool(KEYS.patchAdaptiveAspectRuntime, !!v) },
}
