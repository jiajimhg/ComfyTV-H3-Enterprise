import { watch, type EffectScope } from 'vue'

import { t } from '@/i18n'
import { app } from '@/lib/comfyApp'
import type { StageState } from '@/stores/stageStore'
import { THUMB_TILE, thumbUrl } from '@/utils/thumbUrl'
import { el } from '@/v2/shellCommon'

export const POOL_MAX_ITEMS = 48

export function isDefaultAppendEnabled(): boolean {
  try {
    return localStorage.getItem('directorStudio.patch.appendPoolDefault') !== '0'
  } catch {
    return true
  }
}

export function isNodeAppendEnabled(node: any): boolean {
  const prop = node?.properties?.comfytv_append_results
  if (prop === false) return false
  if (prop === true) return true
  return isDefaultAppendEnabled()
}

export function trimPoolJson(poolJson: string, maxItems: number = POOL_MAX_ITEMS): string {
  if (maxItems <= 0) return poolJson
  try {
    const parsed = JSON.parse(poolJson)
    if (Array.isArray(parsed?.images) && parsed.images.length > maxItems) {
      const sliced = parsed.images.slice(0, maxItems)
      sliced.forEach((im: any, i: number) => { im.index = String(i + 1) })
      return JSON.stringify({ images: sliced })
    }
  } catch { }
  return poolJson
}

export async function postBatchPool(outputId: number, poolJson: string, pickedIndex: number): Promise<void> {
  try {
    const res = await (app as any).api?.fetchApi?.(`/comfytv/outputs/${outputId}/batch_pool`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ payload_json: poolJson, picked_index: pickedIndex }),
    })
    if (res && !res.ok && res.status !== 404) {
      console.warn('[ComfyTV/pool] persist batch_pool failed', res.status)
    }
  } catch { }
}

export function renderImageAccumulatingStrip(opts: {
  node: any
  strip: HTMLElement
  batchList: Array<{ index: string; url: string }>
  pickedIdx: number
  isAccumulatingStage: boolean
  applyPick: (idx: number) => void
  onAction: (actionId: string, context?: any) => void
  rerender: () => void
}) {
  const { node, strip, batchList, pickedIdx, isAccumulatingStage, applyPick, onAction, rerender } = opts
  const anyNode = node as any
  strip.replaceChildren()
  const grid = el('div', 'v2-strip__grid')

  for (let i = 0; i < batchList.length; i++) {
    const cell = el('button', 'v2-strip__cell') as HTMLButtonElement
    if (i + 1 === pickedIdx) cell.dataset.current = '1'
    const im = document.createElement('img')
    im.src = (app as any).api.apiURL(batchList[i].url.replace(/^\/api/, ''))
    im.loading = 'lazy'
    cell.appendChild(im)

    if (isAccumulatingStage) {
      const xBtn = el('span', 'v2-strip__x', '×')
      xBtn.title = t('stage.pool.removeFromPicker')
      xBtn.addEventListener('pointerdown', (e) => e.stopPropagation())
      xBtn.addEventListener('click', (e) => {
        e.stopPropagation()
        const targetUrl = batchList[i]?.url ?? ''
        onAction('remove-pool-item', { index: String(i + 1), imageUrl: targetUrl })
        if (batchList.length <= 1) strip.dataset.open = ''
      })
      cell.appendChild(xBtn)
    }

    cell.addEventListener('pointerdown', (e) => e.stopPropagation())
    cell.addEventListener('click', (e) => {
      e.stopPropagation()
      applyPick(i + 1)
      strip.dataset.open = ''
    })
    grid.appendChild(cell)
  }
  strip.appendChild(grid)

  if (isAccumulatingStage && batchList.length >= 1) {
    const bar = el('div', 'v2-strip__bar')
    const appendOn = isNodeAppendEnabled(anyNode)
    const modeBtn = el('button', 'v2-strip__btn', appendOn ? '追加攒图' : '单轮覆盖') as HTMLButtonElement
    modeBtn.dataset.active = appendOn ? '1' : ''
    modeBtn.title = appendOn
      ? '当前：每次点生成自动追加保留旧图（点击切换为覆盖）'
      : '当前：每次点生成替换旧图（点击切换为追加攒图）'
    modeBtn.addEventListener('pointerdown', (e) => e.stopPropagation())
    modeBtn.addEventListener('click', (e) => {
      e.stopPropagation()
      const props = (anyNode.properties ??= {})
      props.comfytv_append_results = !isNodeAppendEnabled(anyNode)
      rerender()
    })

    const clearBtn = el('button', 'v2-strip__btn v2-strip__btn--danger', t('v2.clear')) as HTMLButtonElement
    clearBtn.title = t('stage.pool.clearHint')
    clearBtn.addEventListener('pointerdown', (e) => e.stopPropagation())
    clearBtn.addEventListener('click', (e) => {
      e.stopPropagation()
      strip.dataset.open = ''
      onAction('clear-pool')
    })

    bar.append(modeBtn, clearBtn)
    strip.appendChild(bar)
  }
}

export function attachVideoAccumulatingStrip(opts: {
  node: any
  scope: EffectScope
  preview: HTMLElement
  cornerAnchor: HTMLElement
  stageState: StageState
  onAction: (actionId: string, context?: any) => void
}) {
  const { node, scope, preview, cornerAnchor, stageState, onAction } = opts
  const anyNode = node as any

  const chip = el('div', 'v2-chip', `<span>↗</span><span class="v2-chip__n"></span>`)
  const navPrev = el('button', 'v2-nav v2-nav--prev',
    `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4"><path d="M15 5l-7 7 7 7"/></svg>`) as HTMLButtonElement
  const navNext = el('button', 'v2-nav v2-nav--next',
    `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4"><path d="M9 5l7 7-7 7"/></svg>`) as HTMLButtonElement
  const strip = el('div', 'v2-strip')
  cornerAnchor.before(chip, navPrev, navNext, strip)

  let videoList: Array<{ index: string; url: string }> = []
  let pickedIdx = 1

  const applyPick = (idx: number) => {
    if (videoList.length === 0) return
    onAction('pick-item', { index: String(Math.min(Math.max(idx, 1), videoList.length)) })
  }

  const renderStrip = () => {
    strip.replaceChildren()
    const grid = el('div', 'v2-strip__grid')
    for (let i = 0; i < videoList.length; i++) {
      const cell = el('button', 'v2-strip__cell') as HTMLButtonElement
      if (i + 1 === pickedIdx) cell.dataset.current = '1'
      const fallback = el('span', '', `#${i + 1}`)
      fallback.style.cssText = 'display:none;width:100%;height:100%;align-items:center;justify-content:center;color:#b9b9c0;font:600 11px system-ui,sans-serif;'
      const im = document.createElement('img')
      const rawUrl = videoList[i].url.replace(/^\/api/, '')
      im.src = thumbUrl((app as any).api.apiURL(rawUrl), THUMB_TILE)
      im.loading = 'lazy'
      im.decoding = 'async'
      im.addEventListener('error', () => {
        im.style.display = 'none'
        fallback.style.display = 'flex'
      })
      cell.append(im, fallback)

      const xBtn = el('span', 'v2-strip__x', '×')
      xBtn.title = t('stage.pool.removeFromPicker')
      xBtn.addEventListener('pointerdown', (e) => e.stopPropagation())
      xBtn.addEventListener('click', (e) => {
        e.stopPropagation()
        const targetUrl = videoList[i]?.url ?? ''
        onAction('remove-pool-item', { index: String(i + 1), imageUrl: targetUrl })
        if (videoList.length <= 1) strip.dataset.open = ''
      })
      cell.appendChild(xBtn)

      cell.addEventListener('pointerdown', (e) => e.stopPropagation())
      cell.addEventListener('click', (e) => {
        e.stopPropagation()
        applyPick(i + 1)
        strip.dataset.open = ''
      })
      grid.appendChild(cell)
    }
    strip.appendChild(grid)

    if (videoList.length >= 1) {
      const bar = el('div', 'v2-strip__bar')
      const appendOn = isNodeAppendEnabled(anyNode)
      const modeBtn = el('button', 'v2-strip__btn', appendOn ? '追加攒片' : '单轮覆盖') as HTMLButtonElement
      modeBtn.dataset.active = appendOn ? '1' : ''
      modeBtn.title = appendOn
        ? '当前：每次点生成自动追加保留旧视频（点击切换为覆盖）'
        : '当前：每次点生成替换旧视频（点击切换为追加攒片）'
      modeBtn.addEventListener('pointerdown', (e) => e.stopPropagation())
      modeBtn.addEventListener('click', (e) => {
        e.stopPropagation()
        const props = (anyNode.properties ??= {})
        props.comfytv_append_results = !isNodeAppendEnabled(anyNode)
        renderStrip()
      })

      const clearBtn = el('button', 'v2-strip__btn v2-strip__btn--danger', t('v2.clear')) as HTMLButtonElement
      clearBtn.title = t('stage.pool.clearHint')
      clearBtn.addEventListener('pointerdown', (e) => e.stopPropagation())
      clearBtn.addEventListener('click', (e) => {
        e.stopPropagation()
        strip.dataset.open = ''
        onAction('clear-pool')
      })

      bar.append(modeBtn, clearBtn)
      strip.appendChild(bar)
    }
  }

  const projectVideoPool = () => {
    const poolRaw = String(stageState.pool ?? '').trim()
    const outRaw = String(stageState.output ?? '').trim()
    let parsed: any = null
    if (poolRaw.startsWith('{')) {
      try { parsed = JSON.parse(poolRaw) } catch { }
    }
    const items: any[] = Array.isArray(parsed?.images) ? parsed.images : []
    videoList = items
      .map((im) => ({ index: String(im?.index ?? ''), url: String(im?.image_url ?? '') }))
      .filter((c) => c.url)
    if (videoList.length === 0 && outRaw && !outRaw.startsWith('{')) {
      videoList = [{ index: '1', url: outRaw }]
    }
    const n = videoList.length
    const sIdx = Number(stageState.pickedIndex)
    pickedIdx = Math.min(
      Math.max(Number.isFinite(sIdx) && sIdx >= 1 ? sIdx : 1, 1),
      Math.max(n, 1),
    )
    const label = chip.querySelector('.v2-chip__n')
    if (label) {
      label.textContent = n > 1 ? `${pickedIdx}/${n} 片` : `${Math.max(n, 1)} 片`
    }
    chip.dataset.show = n >= 1 ? '1' : ''
    chip.dataset.multi = n >= 1 ? '1' : ''
    preview.dataset.multi = n > 1 ? '1' : ''
    preview.dataset.stack = n >= 3 ? '2' : n === 2 ? '1' : ''
    renderStrip()
  }

  scope.run(() => {
    watch(() => [stageState.pool, stageState.output, stageState.pickedIndex], projectVideoPool, { immediate: true })
  })

  navPrev.addEventListener('pointerdown', (e) => e.stopPropagation())
  navNext.addEventListener('pointerdown', (e) => e.stopPropagation())
  navPrev.addEventListener('click', (e) => {
    e.stopPropagation()
    applyPick(pickedIdx <= 1 ? videoList.length : pickedIdx - 1)
  })
  navNext.addEventListener('click', (e) => {
    e.stopPropagation()
    applyPick(pickedIdx >= videoList.length ? 1 : pickedIdx + 1)
  })
  chip.addEventListener('pointerdown', (e) => e.stopPropagation())
  chip.addEventListener('click', (e) => {
    if (videoList.length < 1) return
    e.stopPropagation()
    strip.dataset.open = strip.dataset.open === '1' ? '' : '1'
  })
  preview.addEventListener('click', (e) => {
    if (strip.dataset.open === '1' && !strip.contains(e.target as Node) && !chip.contains(e.target as Node)) {
      strip.dataset.open = ''
    }
  })
}
