import { useResizeObserver, useTimeoutFn } from '@vueuse/core'
import { effectScope, watch, type EffectScope } from 'vue'

import { t } from '@/i18n'
import { app, type ComfyNode } from '@/lib/comfyApp'
import { useServerStore } from '@/stores/serverStore'

const RING_FADE_MS = 400

let activePointerButtons = 0
let pointerListenersReady = false
const pointerReleaseQueue = new Set<() => void>()

function ensurePointerTracking() {
  if (pointerListenersReady || typeof window === 'undefined') return
  pointerListenersReady = true
  window.addEventListener('pointerdown', (e: PointerEvent) => {
    activePointerButtons = e.buttons || 1
  }, { capture: true, passive: true })
  window.addEventListener('pointermove', (e: PointerEvent) => {
    activePointerButtons = e.buttons
  }, { capture: true, passive: true })
  const flushRelease = () => {
    if (activePointerButtons === 0 && pointerReleaseQueue.size === 0) return
    activePointerButtons = 0
    const pending = [...pointerReleaseQueue]
    pointerReleaseQueue.clear()
    for (const fn of pending) {
      try { fn() } catch { }
    }
  }
  window.addEventListener('pointerup', flushRelease, { capture: true, passive: true })
  window.addEventListener('pointercancel', flushRelease, { capture: true, passive: true })
  window.addEventListener('blur', flushRelease, { passive: true })
}

export function isUserPointerActive(): boolean {
  ensurePointerTracking()
  return activePointerButtons !== 0
}

export function onNextPointerRelease(fn: () => void): void {
  ensurePointerTracking()
  pointerReleaseQueue.add(fn)
}

export const I = (d: string, sw = 1.7) =>
  `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="${sw}">${d}</svg>`
export const ICON_STOP = `<svg viewBox="0 0 24 24" fill="currentColor" stroke="none"><rect x="7" y="7" width="10" height="10" rx="2"/></svg>`
export const RUN_BUTTON_HTML = `<span class="v2-run__up">${I(`<path d="M12 19V5M5.5 11.5L12 5l6.5 6.5"/>`, 2.4)}</span><span class="v2-run__stop">${ICON_STOP}</span>`

export const ICON_GRIP = `<svg class="v2-grip" viewBox="0 0 24 24" fill="currentColor"><circle cx="8" cy="5" r="1.7"/><circle cx="16" cy="5" r="1.7"/><circle cx="8" cy="12" r="1.7"/><circle cx="16" cy="12" r="1.7"/><circle cx="8" cy="19" r="1.7"/><circle cx="16" cy="19" r="1.7"/></svg>`

export function el(tag: string, cls: string, html?: string) {
  const e = document.createElement(tag)
  e.className = cls
  if (html != null) e.innerHTML = html
  return e
}

function growNodeHeight(node: ComfyNode, delta: number) {
  if (Math.abs(delta) <= 1) return
  node.setSize([node.size[0], node.size[1] + delta])
  ;(app as any).graph?.setDirtyCanvas?.(true, true)
}

export function stopNativeAutoGrow(node: ComfyNode) {
  // V2 slots float outside layout, so litegraph's natural size would only fight the card.
  // Both core auto-size paths read computeSize(), so pinning it here covers them all.
  ;(node as any).computeSize = () => [node.size[0], node.size[1]]
}

// The card owns the node height: height = chrome + the flexible block's wanted height,
// where chrome is every fixed block measured together. Absolute, so calling it twice is a
// no-op and no trigger can double-count a chrome change. Nothing is persisted: litegraph
// already saves the node height and wanted is derived back out of it.
export function bindCardHeight(node: ComfyNode, opts: {
  scope: EffectScope
  card: HTMLElement
  flexible: HTMLElement
  resolveFlexible?: () => HTMLElement
  min: number
}): () => void {
  const anyNode = node as any
  const { card, min } = opts
  const flexEl = () => opts.resolveFlexible ? opts.resolveFlexible() : opts.flexible
  const laidOut = () => card.offsetHeight > 0
  const measurable = () => laidOut() && flexEl().offsetHeight > 0
  const chromeOf = () => {
    const f = flexEl()
    const totalNatural = Math.max(card.offsetHeight, card.scrollHeight)
    return Math.max(0, totalNatural - f.offsetHeight)
  }

  let chrome = -1
  let applied = -1
  let wanted = min
  let offset = 0
  let offsetReady = false
  let live = false

  const calibrateOffset = () => {
    if (!laidOut() || !(node.size[1] > 0)) return
    // Only calibrate wrapper title-row delta when card is not overflowing its container
    if (card.scrollHeight <= card.offsetHeight + 2) {
      const raw = card.offsetHeight - node.size[1]
      if (raw >= -100 && raw <= 100) {
        offset = raw
        offsetReady = true
      }
    } else if (!offsetReady) {
      offset = 0
    }
  }

  const sample = () => {
    calibrateOffset()
    chrome = chromeOf()
    wanted = Math.max(min, flexEl().offsetHeight)
    applied = node.size[1]
  }

  const goLive = () => {
    if (live || !laidOut()) return
    live = true
    if (measurable()) {
      sample()
    } else {
      calibrateOffset()
      chrome = chromeOf()
      wanted = Math.max(min, wanted)
      applied = node.size[1]
    }
  }

  const commitNodeHeight = (targetDomH: number) => {
    const h = Math.round(targetDomH - offset)
    applied = h
    if (Math.abs(h - node.size[1]) < 1) return
    node.setSize([node.size[0], h])
    ;(app as any).graph?.setDirtyCanvas?.(true, true)
  }

  const enforceFloor = () => {
    if (!laidOut()) return
    const nextChrome = chromeOf()
    if (!offsetReady || Math.abs(nextChrome - chrome) < 2) {
      calibrateOffset()
    }
    chrome = nextChrome
    const minDomH = chrome + min
    const minNodeH = Math.round(minDomH - offset)
    if (node.size[1] < minNodeH - 1) {
      wanted = min
      applied = minNodeH
      node.setSize([node.size[0], minNodeH])
      ;(app as any).graph?.setDirtyCanvas?.(true, true)
    } else if (measurable()) {
      sample()
    }
  }

  const apply = () => {
    goLive()
    if (!live || !laidOut()) return
    chrome = chromeOf()
    commitNodeHeight(chrome + Math.max(min, wanted))
  }

  ;(apply as any).setWanted = (px: number): boolean => {
    if (!laidOut() || !(px > 0)) return false
    if (!live) {
      live = true
      calibrateOffset()
    }
    chrome = chromeOf()
    wanted = Math.max(min, Math.round(px))
    commitNodeHeight(chrome + wanted)
    return true
  }

  ;(apply as any).enforceFloor = enforceFloor

  card.dataset.v2Height = '1'
  card.addEventListener('pointerdown', goLive, { capture: true })
  const prevConn = anyNode.onConnectionsChange
  anyNode.onConnectionsChange = function (...args: unknown[]) {
    if (!anyNode.__comfytvRelinking) goLive()
    return prevConn?.apply(this, args)
  }

  let releaseScheduled = false
  opts.scope.run(() => {
    let rafId = 0
    const onResize = () => {
      if (rafId) return
      rafId = requestAnimationFrame(() => {
        rafId = 0
        if (!laidOut()) return
        const nextChrome = chromeOf()
        if (!live) {
          calibrateOffset()
          chrome = nextChrome
          // Even before going live, never allow content panels to overflow or crush the preview below min
          if (flexEl().offsetHeight < min - 2 || card.scrollHeight > card.offsetHeight + 4) {
            goLive()
            apply()
          }
          return
        }
        if (Math.abs(nextChrome - chrome) >= 2) {
          chrome = nextChrome
          apply()
          return
        }
        if (isUserPointerActive()) {
          if (!releaseScheduled) {
            releaseScheduled = true
            onNextPointerRelease(() => {
              releaseScheduled = false
              enforceFloor()
            })
          }
          return
        }
        if (measurable() && Math.abs(node.size[1] - applied) >= 1) {
          enforceFloor()
        }
      })
    }
    useResizeObserver(card, onResize)
    useResizeObserver(opts.flexible, onResize)
    for (const child of Array.from(card.children)) {
      if (child instanceof HTMLElement && child !== opts.flexible) {
        useResizeObserver(child, onResize)
      }
    }
  })
  return apply
}

export function bindPromptResize(node: ComfyNode, promptAnchor: HTMLElement, scope: EffectScope) {
  scope.run(() => {
    let last = -1
    useResizeObserver(promptAnchor, (entries) => {
      const h = entries[0]?.contentRect.height ?? 0
      if (h <= 0) return
      if (last >= 0) {
        const delta = h - last
        growNodeHeight(node, delta)
      }
      last = h
    })
  })
}

export function hideNativeWidgets(node: ComfyNode) {
  for (const w of (node.widgets ?? []) as any[]) {
    if (w.type === 'v2') continue
    ;(w.options ??= {}).hidden = true
    w.hidden = true
  }
}

export function ensureMinSize(node: ComfyNode, minW: number, minH: number) {
  if ((node as any).__comfytvConfigured) return
  const [w0, h0] = node.size
  node.setSize([Math.max(w0, minW), Math.max(h0, minH)])
}

export function createNodeScope(node: ComfyNode): EffectScope {
  const scope = effectScope(true)
  const anyNode = node as any
  const prev = anyNode.onRemoved
  anyNode.onRemoved = function (...args: unknown[]) {
    scope.stop()
    prev?.apply(this, args)
  }
  return scope
}

export function bindLivePreview(
  node: ComfyNode,
  busy: HTMLElement,
  state: { running?: boolean; livePreview?: string | null },
) {
  const img = el('img', 'v2-preview__live') as HTMLImageElement
  img.alt = ''
  busy.before(img)
  const note = el('div', 'v2-preview__note', t('v2.livePreviewLocalOnly'))
  busy.append(note)
  const servers = useServerStore()
  watch(
    () => [state.livePreview, state.running] as const,
    ([url, running]) => {
      if (url) img.src = url
      else img.removeAttribute('src')
      img.dataset.on = url ? '1' : ''
      busy.dataset.live = url ? '1' : ''
      note.hidden = !running
        || servers.resolveSelection((node as any).properties?.comfytv_server) == null
    },
    { immediate: true },
  )
}

export function bindProgressRing(
  card: HTMLElement,
  state: { running?: boolean; progress?: { value: number; max: number; text?: string } | null },
) {
  let ring: HTMLDivElement | null = null
  const remove = useTimeoutFn(() => {
    ring?.remove()
    ring = null
    delete card.dataset.v2Running
  }, RING_FADE_MS, { immediate: false })
  watch(
    () => [state.running, state.progress?.value, state.progress?.max] as const,
    ([running, v, m]) => {
      if (!running) {
        if (ring) { ring.dataset.on = ''; remove.start() }
        return
      }
      remove.stop()
      if (!ring) {
        ring = document.createElement('div')
        ring.className = 'v2-ring'
        card.appendChild(ring)
      }
      card.dataset.v2Running = '1'
      const value = Number(v) || 0
      const max = Number(m) || 0
      const p = max > 0 ? Math.min(1, Math.max(0, value / max)) : 0
      ring.style.setProperty('--v2-p', p.toFixed(4))
      ring.dataset.on = '1'
      ring.dataset.indeterminate = p <= 0 ? '1' : ''
    },
    { immediate: true },
  )
}
