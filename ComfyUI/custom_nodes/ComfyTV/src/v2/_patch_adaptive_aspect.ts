import { useResizeObserver } from '@vueuse/core'
import { computed, watch, type EffectScope } from 'vue'

import { useMediaInfo } from '@/composables/stages/useMediaInfo'
import { app, type ComfyNode } from '@/lib/comfyApp'
import type { StageState } from '@/stores/stageStore'
import { pickedMediaItem, type MediaSource } from '@/v2/mediaItems'
import { useWidgetValues } from '@/v2/useWidgetValues'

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

export function isAdaptiveAspectRuntimeEnabled(): boolean {
  try {
    return localStorage.getItem('directorStudio.patch.adaptiveAspect') !== '0'
  } catch {
    return true
  }
}

export function bindAdaptiveCardHeight(node: ComfyNode, opts: {
  scope: EffectScope
  card: HTMLElement
  flexible: HTMLElement
  resolveFlexible?: () => HTMLElement
  min: number
}): () => void {
  const anyNode = node as any
  const { card, min } = opts
  const flexEl = () => (opts.resolveFlexible ? opts.resolveFlexible() : opts.flexible)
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

function parseRatioString(raw: unknown): number | null {
  const s = String(raw ?? '').trim()
  if (!s || s.toLowerCase() === 'auto') return null
  const [a, b] = s.split(':').map(Number)
  if (Number.isFinite(a) && Number.isFinite(b) && a > 0 && b > 0) {
    return a / b
  }
  return null
}

export function bindAdaptivePreviewAspect(
  node: ComfyNode,
  state: StageState,
  source: MediaSource,
  socketAnchor: HTMLElement,
  resolveAnchor: () => HTMLElement,
  scope: EffectScope,
) {
  const anyNode = node as any
  scope.run(() => {
    const { values } = useWidgetValues(() => node, ['aspect_ratio'])

    const outUrl = computed(() => pickedMediaItem(state, source)?.url ?? '')
    const outInfo = useMediaInfo(outUrl)

    const upstreamImgUrl = computed(() => {
      const fromInputs = (state.inputs ?? []).find(
        inp => (inp.type === 'COMFYTV_IMAGE' || inp.slot.includes('image')) && !!inp.content,
      )?.content
      return fromInputs ? String(fromInputs) : ''
    })
    const upInfo = useMediaInfo(upstreamImgUrl)

    const explicitLockedRatio = computed<number | null>(() => parseRatioString(values.aspect_ratio))

    const readAttrRatio = (): number | null => {
      const anchor = resolveAnchor()
      const aw = Number(anchor.dataset.mediaW)
      const ah = Number(anchor.dataset.mediaH)
      return aw > 0 && ah > 0 ? aw / ah : null
    }

    const targetRatio = computed<number | null>(() => {
      const ow = Number(outInfo.value?.width)
      const oh = Number(outInfo.value?.height)
      if (ow > 0 && oh > 0) return ow / oh

      const attrR = readAttrRatio()
      if (attrR) return attrR

      if (outUrl.value) return null
      if (explicitLockedRatio.value) return explicitLockedRatio.value

      const uw = Number(upInfo.value?.width)
      const uh = Number(upInfo.value?.height)
      if (uw > 0 && uh > 0) return uw / uh

      return values.aspect_ratio != null ? 16 / 9 : null
    })

    let lastAppliedW = 0
    let lastAppliedRatio = 0
    let idleNodeSize: [number, number] = [node.size[0], node.size[1]]
    let dragReleasePending = false

    const updateFitAttr = (anchor: HTMLElement, ratio: number | null) => {
      if (!isAdaptiveAspectRuntimeEnabled() || !ratio || !(ratio > 0) || anchor.dataset.grid === '1') {
        delete anchor.dataset.fit
        return
      }
      const w = anchor.clientWidth
      const h = anchor.clientHeight
      if (!(w > 40 && h > 40)) return
      const expectedH = w / ratio
      anchor.dataset.fit = Math.abs(h - expectedH) <= 6 ? 'exact' : ''
    }

    const syncAspectHeight = (force = false) => {
      const anchor = resolveAnchor()
      if (!isAdaptiveAspectRuntimeEnabled() || anchor.dataset.grid === '1') {
        delete anchor.dataset.fit
        return
      }
      const ratio = targetRatio.value ?? readAttrRatio()
      if (!ratio || !(ratio > 0)) {
        delete anchor.dataset.fit
        return
      }
      const w = anchor.clientWidth
      if (!(w > 40)) return
      if (!force && Math.abs(w - lastAppliedW) < 2 && Math.abs(ratio - lastAppliedRatio) < 0.005) {
        updateFitAttr(anchor, ratio)
        return
      }
      const rawH = Math.round(w / ratio)
      const clampedH = Math.max(92, Math.min(680, rawH))
      const syncFn = anyNode.__comfytvSyncHeight as any
      if (typeof syncFn?.setWanted === 'function') {
        const applied = syncFn.setWanted(clampedH)
        if (applied === false) return
      }
      lastAppliedW = w
      lastAppliedRatio = ratio
      anchor.dataset.fit = Math.abs(clampedH - rawH) <= 5 ? 'exact' : ''
      idleNodeSize = [node.size[0], node.size[1]]
    }

    watch(
      () => [targetRatio.value, outUrl.value] as const,
      () => {
        if (!isAdaptiveAspectRuntimeEnabled()) return
        requestAnimationFrame(() => syncAspectHeight(true))
      },
      { immediate: true },
    )

    useResizeObserver(socketAnchor, () => {
      const anchor = resolveAnchor()
      const ratio = targetRatio.value ?? readAttrRatio()
      if (!isAdaptiveAspectRuntimeEnabled()) {
        delete anchor.dataset.fit
        return
      }
      if (isUserPointerActive()) {
        updateFitAttr(anchor, ratio)
        if (!dragReleasePending) {
          const [w0, h0] = idleNodeSize
          dragReleasePending = true
          onNextPointerRelease(() => {
            dragReleasePending = false
            const dw = Math.abs(node.size[0] - w0)
            const dh = Math.abs(node.size[1] - h0)
            idleNodeSize = [node.size[0], node.size[1]]
            const locked = explicitLockedRatio.value != null
            const horizontalResize = dw >= 6 && dh < 14
            if (locked || horizontalResize) {
              syncAspectHeight(true)
            } else {
              ;(anyNode.__comfytvSyncHeight as any)?.enforceFloor?.()
              updateFitAttr(resolveAnchor(), targetRatio.value ?? readAttrRatio())
            }
          })
        }
        return
      }
      idleNodeSize = [node.size[0], node.size[1]]
      const w = anchor.clientWidth
      if (w > 40 && Math.abs(w - lastAppliedW) >= 2) {
        syncAspectHeight(false)
      } else {
        updateFitAttr(anchor, ratio)
      }
    })
  })
}
