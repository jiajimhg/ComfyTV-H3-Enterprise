import { ref, watch } from 'vue'

const ENHANCE_KEY = 'comfytv.aiEnhanceModel'
const BREAKDOWN_KEY = 'comfytv.aiBreakdownModel'

export const GEMINI_TEXT_MODELS = [
  { id: 'gemini-4-hydrogen', short: 'Gemini 4 Hydrogen (均衡稳快)', full: '🧠 Gemini 4 Hydrogen（均衡旗舰 Pro · 响应稳、质量高）' },
  { id: 'gemini-4-carbon', short: 'Gemini 4 Carbon (超大杯旗舰)', full: '👑 Gemini 4 Carbon（超大杯 Ultra 旗舰 · 高峰繁忙自动顺延 Hydrogen）' },
  { id: 'gemini-4-argon', short: 'Gemini 4 Argon (深度思考)', full: '🔬 Gemini 4 Argon（深度慢思考旗舰 · 适合复杂长剧本）' },
  { id: 'gemini-4-neon', short: 'Gemini 4 Neon (高速创作)', full: '⚡ Gemini 4 Neon（第四代高速创作模型）' },
  { id: 'gemini-3.1-pro-preview', short: 'Gemini 3.1 Pro (专业稳健)', full: '🎯 Gemini 3.1 Pro（高稳健专业剧本模型）' },
  { id: 'gemini-3.5-flash-lite', short: 'Gemini 3.5 Flash-Lite (极速)', full: '🚀 Gemini 3.5 Flash-Lite（0.7秒级超高速轻量模型）' },
] as const

const validIds = new Set<string>(GEMINI_TEXT_MODELS.map(m => m.id))

function readStored(key: string, fallback: string): string {
  try {
    const raw = localStorage.getItem(key)
    if (raw && validIds.has(raw)) return raw
  } catch { }
  return fallback
}

const enhanceModel = ref<string>(readStored(ENHANCE_KEY, 'gemini-4-hydrogen'))
const breakdownModel = ref<string>(readStored(BREAKDOWN_KEY, 'gemini-4-carbon'))

watch(enhanceModel, (val) => {
  try { localStorage.setItem(ENHANCE_KEY, val) } catch { }
})

watch(breakdownModel, (val) => {
  try { localStorage.setItem(BREAKDOWN_KEY, val) } catch { }
})

export function useAiModelPref() {
  return {
    enhanceModel,
    breakdownModel,
    models: GEMINI_TEXT_MODELS,
  }
}
