import { computed, ref } from 'vue'

const STORAGE_KEY = 'comfytv.uiFontScale'

export const UI_FONT_SCALES = [
  { value: 1.0,  short: 'A',   key: 'directorStudio.scaleCompact' },
  { value: 1.2,  short: 'A+',  key: 'directorStudio.scaleLarge' },
  { value: 1.38, short: 'A++', key: 'directorStudio.scaleXLarge' },
] as const

const scaleIdx = ref(1) // Default: 1.2x (舒适大字)
let hydrated = false

function applyDomScale(val: number) {
  if (typeof document !== 'undefined') {
    document.documentElement.style.setProperty('--ctv-font-scale', String(val))
  }
}

export function hydrateUiFontScale() {
  if (hydrated) return
  hydrated = true
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (raw != null) {
      const saved = Number(raw)
      const found = UI_FONT_SCALES.findIndex(s => Math.abs(s.value - saved) < 0.03)
      if (found >= 0) scaleIdx.value = found
    }
  } catch { }
  applyDomScale(UI_FONT_SCALES[scaleIdx.value].value)
}

export function useUiFontScale() {
  hydrateUiFontScale()

  const currentSpec = computed(() => UI_FONT_SCALES[scaleIdx.value])

  function cycleFontScale() {
    scaleIdx.value = (scaleIdx.value + 1) % UI_FONT_SCALES.length
    const next = UI_FONT_SCALES[scaleIdx.value].value
    applyDomScale(next)
    try { localStorage.setItem(STORAGE_KEY, String(next)) } catch { }
  }

  return {
    scaleIdx,
    currentSpec,
    cycleFontScale,
  }
}
