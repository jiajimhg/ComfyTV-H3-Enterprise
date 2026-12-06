import { useResizeObserver } from '@vueuse/core'
import { computed, h, onScopeDispose, watch, type EffectScope } from 'vue'

import { useMediaInfo } from '@/composables/stages/useMediaInfo'
import { t } from '@/i18n'
import { app, type ComfyNode } from '@/lib/comfyApp'
import { isPoolPickerKind, useStageStore, type StageState } from '@/stores/stageStore'
import { createIslandGroup } from '@/v2/islands'
import { pickedMediaItem, type MediaSource } from '@/v2/mediaItems'
import MediaMetaV2 from '@/v2/MediaMetaV2.vue'
import { bindClusterHoverIntent, nudgeSlotAnchors } from '@/v2/nodeDrag'
import { observeProperty } from '@/v2/observeProps'
import { bindLodPoster, registerCull } from '@/v2/lodV2'
import { cancelMeasure, scheduleMeasure } from '@/v2/measureBatch'
import {
  bindCardHeight,
  el,
  isUserPointerActive,
  onNextPointerRelease,
  stopNativeAutoGrow,
} from '@/v2/shellCommon'
import { useWidgetValues } from '@/v2/useWidgetValues'

export function bindShellChrome(node: ComfyNode, opts: {
  scope: EffectScope
  card: HTMLElement
  socketAnchor: HTMLElement
  socketY?: 'center' | { frac: number; cap: number }
  state?: StageState
  media?: { source: MediaSource; host?: HTMLElement }
  skipMeta?: boolean
  lod?: boolean
  manageHeight?: { min: number }
}) {
  const anyNode = node as any
  const { scope, card, socketAnchor } = opts
  const socketY = opts.socketY ?? 'center'
  const resolveAnchor = () =>
    socketAnchor.classList.contains('v2-al-host')
      ? (socketAnchor.querySelector<HTMLElement>('.v2-al__preview') ?? socketAnchor)
      : socketAnchor

  stopNativeAutoGrow(node)
  anyNode.badges = []
  anyNode.drawBadges = () => {}
  if (opts.manageHeight) {
    anyNode.__comfytvSyncHeight = bindCardHeight(node, {
      scope,
      card,
      flexible: socketAnchor,
      resolveFlexible: resolveAnchor,
      min: opts.manageHeight.min,
    })
  }

  const warnStrip = el('div', 'v2-warn')
  socketAnchor.after(warnStrip)
  let lastWarnKey = ''
  const syncWarnings = (root: HTMLElement) => {
    const map = (anyNode._comfytvSlotWarnings ?? {}) as Record<string, { message: string }>
    const msgs = [...new Set(Object.values(map).map((w) => String(w?.message ?? '')).filter(Boolean))]
    const key = msgs.join('\n')
    root.toggleAttribute('data-v2-warn', msgs.length > 0)
    if (key === lastWarnKey) return
    lastWarnKey = key
    warnStrip.dataset.show = msgs.length ? '1' : ''
    warnStrip.replaceChildren(...msgs.slice(0, 4).map((m) => {
      const row = el('div', 'v2-warn__row')
      row.textContent = m
      return row
    }))
  }

  if (opts.state) {
    const state = opts.state
    const strip = el('div', 'v2-error')
    const msg = el('div', 'v2-error__msg')
    const x = el('button', 'v2-error__x', '×') as HTMLButtonElement
    strip.append(msg, x)
    warnStrip.after(strip)
    x.addEventListener('pointerdown', (e) => e.stopPropagation())
    x.addEventListener('click', (e) => {
      e.stopPropagation()
      useStageStore().clearError(state as any)
    })
    scope.run(() => {
      watch(
        () => state.error,
        (err) => {
          strip.dataset.show = err ? '1' : ''
          const text = String(err?.message ?? '').trim()
          msg.textContent = text
          msg.title = String(err?.traceback ?? '').trim() || text
        },
        { immediate: true },
      )
    })
    if (!opts.skipMeta) {
      bindMediaMeta(state, opts.media, socketAnchor, scope)
    }
    if (opts.lod && opts.media) bindLodPoster(card, socketAnchor, state, opts.media.source, scope)
    if (opts.manageHeight && opts.media) {
      bindAdaptivePreviewAspect(node, state, opts.media.source, socketAnchor, resolveAnchor, scope)
    }
  }

  const titleEl = card.querySelector<HTMLElement>('.v2-handle span')
  const typeLabel = titleEl?.textContent ?? ''
  const defaultTitle = String((node.constructor as any)?.title ?? '')
  const customTitle = () => {
    const raw = String(anyNode.title ?? '').trim()
    return raw && raw !== defaultTitle ? raw : ''
  }
  const syncTitle = () => {
    if (!titleEl || titleEl.isContentEditable) return
    const want = customTitle() || typeLabel
    if (titleEl.textContent !== want) titleEl.textContent = want
  }
  if (titleEl) {
    titleEl.title = t('v2.renameHint')
    titleEl.addEventListener('pointerdown', (e) => {
      if (titleEl.isContentEditable) e.stopPropagation()
    })
    titleEl.addEventListener('dblclick', (e) => {
      e.stopPropagation()
      titleEl.contentEditable = 'plaintext-only'
      titleEl.textContent = customTitle()
      titleEl.focus()
      const range = document.createRange()
      range.selectNodeContents(titleEl)
      const sel = window.getSelection()
      sel?.removeAllRanges()
      sel?.addRange(range)
    })
    const commit = (cancel: boolean) => {
      if (!titleEl.isContentEditable) return
      const text = (titleEl.textContent ?? '').trim()
      titleEl.contentEditable = 'false'
      if (!cancel) anyNode.title = text || defaultTitle
      syncTitle()
    }
    titleEl.addEventListener('keydown', (e) => {
      if (!titleEl.isContentEditable) return
      e.stopPropagation()
      if (e.key === 'Enter') { e.preventDefault(); commit(false) }
      else if (e.key === 'Escape') { e.preventDefault(); commit(true) }
    })
    titleEl.addEventListener('blur', () => commit(false))
    syncTitle()
  }

  const ID_SETTING = 'Comfy.NodeBadge.NodeIdBadgeMode'
  const idEl = el('span', 'v2-id')
  titleEl?.parentElement?.appendChild(idEl)
  const syncId = () => {
    const mode = (app as any).ui?.settings?.getSettingValue?.(ID_SETTING)
    const show = !!mode && mode !== 'None' && anyNode.id != null && anyNode.id !== -1
    idEl.textContent = show ? `#${anyNode.id}` : ''
    idEl.dataset.show = show ? '1' : ''
  }
  const settingsBus = (app as any).ui?.settings as EventTarget | undefined
  settingsBus?.addEventListener(`${ID_SETTING}.change`, syncId)
  scope.run(() => {
    onScopeDispose(() => settingsBus?.removeEventListener(`${ID_SETTING}.change`, syncId))
  })

  const syncSelected = () => {
    const root = card.closest('[data-node-id]') as HTMLElement | null
    if (!root) return
    root.toggleAttribute('data-v2-selected', !!anyNode.selected)
    queueMicrotask(() => {
      document.body.toggleAttribute(
        'data-v2-toolbar',
        !!document.querySelector('.lg-node[data-v2-selected]'),
      )
    })
  }
  const prevSel = anyNode.onSelected
  anyNode.onSelected = function (...args: unknown[]) {
    prevSel?.apply(this, args)
    syncSelected()
  }
  const prevDesel = anyNode.onDeselected
  anyNode.onDeselected = function (...args: unknown[]) {
    prevDesel?.apply(this, args)
    syncSelected()
  }

  let root: HTMLElement | null = null
  let unregisterCull: (() => void) | null = null
  let nudgedY = Number.NEGATIVE_INFINITY

  let nudgeDeferred = false
  const syncSocketY = () => {
    if (!root) return
    scheduleMeasure(card, () => {
      const r = root
      if (!r || !card.isConnected) return null
      const anchorEl = resolveAnchor()
      const rootBox = r.getBoundingClientRect()
      const box = anchorEl.getBoundingClientRect()
      if (!(rootBox.height > 0 && box.height > 0)) return null
      const scale = rootBox.height / (r.offsetHeight || rootBox.height)
      const mid = socketY === 'center'
        ? box.height / 2
        : Math.min(box.height * socketY.frac, socketY.cap)
      const y = Math.round((box.top + mid - rootBox.top) / (scale || 1))
      return () => {
        r.style.setProperty('--v2-socket-y', `${y}px`)
        if (Math.abs(y - nudgedY) >= 2) {
          if (isUserPointerActive()) {
            if (!nudgeDeferred) {
              nudgeDeferred = true
              onNextPointerRelease(() => {
                nudgeDeferred = false
                if (r.isConnected) {
                  nudgedY = y
                  nudgeSlotAnchors(r)
                }
              })
            }
          } else {
            nudgedY = y
            nudgeSlotAnchors(r)
          }
        }
      }
    })
  }

  const syncAll = () => {
    if (!card.isConnected) return
    const r = card.closest('[data-node-id]') as HTMLElement | null
    if (!r) return
    if (r !== root) {
      root = r
      bindClusterHoverIntent(root, scope)
      unregisterCull?.()
      unregisterCull = registerCull(node, root)
    }
    if (!root.hasAttribute('data-v2-shell')) root.setAttribute('data-v2-shell', '')
    syncSelected()
    syncTitle()
    syncId()
    syncWarnings(root)
    syncSocketY()
  }

  scope.run(() => {
    useResizeObserver(card, syncAll)
    useResizeObserver(socketAnchor, syncSocketY)
  })

  const disposers = [
    observeProperty(anyNode, 'selected', syncSelected),
    observeProperty(anyNode, 'title', syncTitle),
    observeProperty(anyNode, 'id', syncId),
    observeProperty(anyNode, '_comfytvSlotWarnings', () => { if (root) syncWarnings(root) }),
  ]
  scope.run(() => {
    onScopeDispose(() => {
      cancelMeasure(card)
      unregisterCull?.()
      for (const d of disposers) d()
    })
  })

  const prevConf = anyNode.onConfigure
  anyNode.onConfigure = function (...args: unknown[]) {
    prevConf?.apply(this, args)
    queueMicrotask(syncAll)
  }

  queueMicrotask(syncAll)
}

function bindMediaMeta(
  state: StageState,
  media: { source: MediaSource; host?: HTMLElement } | undefined,
  socketAnchor: HTMLElement,
  scope: EffectScope,
) {
  let host = media?.host
  if (!host) {
    host = el('div', 'v2-meta-host')
    socketAnchor.after(host)
  }
  const showGenTime = state.variant !== 'loader' && !isPoolPickerKind(state.kind)
  const islands = createIslandGroup()
  islands.mount(host, {
    render: () => h(MediaMetaV2, {
      url: media ? pickedMediaItem(state, media.source)?.url ?? null : null,
      durationMs: showGenTime && state.output ? state.durationMs ?? null : null,
    }),
  })
  scope.run(() => onScopeDispose(() => islands.unmountAll()))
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

function bindAdaptivePreviewAspect(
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
      if (!ratio || !(ratio > 0) || anchor.dataset.grid === '1') {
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
      if (anchor.dataset.grid === '1') {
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
        requestAnimationFrame(() => syncAspectHeight(true))
      },
      { immediate: true },
    )

    useResizeObserver(socketAnchor, () => {
      const anchor = resolveAnchor()
      const ratio = targetRatio.value ?? readAttrRatio()
      if (isUserPointerActive()) {
        // Never fight user pointer resize mid-drag; keep contain fit if stretched freely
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
