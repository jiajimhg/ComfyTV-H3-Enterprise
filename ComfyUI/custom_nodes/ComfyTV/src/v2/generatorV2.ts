import { h, watch } from 'vue'

import MainPromptInput from '@/components/stages/MainPromptInput.vue'
import StagePresetBar from '@/components/stages/StagePresetBar.vue'
import { useStageNode } from '@/composables/stages/useStageNode'
import { t } from '@/i18n'
import { app, type ComfyNode } from '@/lib/comfyApp'
import { THUMB_TILE, thumbUrl } from '@/utils/thumbUrl'
import CustomParamsV2 from '@/v2/CustomParamsV2.vue'
import FooterSelectsV2, { type FooterExtra } from '@/v2/FooterSelectsV2.vue'
import { attachOutputToolbar } from '@/v2/outputToolbar'
import { createIslandGroup } from '@/v2/islands'
import { bindNodeDrag } from '@/v2/nodeDrag'
import { bindPanelCollapse, stageInfoLine } from '@/v2/panelCollapse'
import { bindShellChrome } from '@/v2/shellChrome'
import {
  bindLivePreview,
  bindProgressRing,
  createNodeScope,
  ensureMinSize,
  hideNativeWidgets,
  ICON_GRIP,
  RUN_BUTTON_HTML,
} from '@/v2/shellCommon'
import { installV2ShellCss } from '@/v2/shellCss'
import { bindWheelCapture } from '@/v2/wheelCapture'
import MediaCornerV2 from '@/v2/MediaCornerV2.vue'
import MediaPreviewV2 from '@/v2/MediaPreviewV2.vue'
import ParamsPanelV2 from '@/v2/ParamsPanelV2.vue'
import MediaStripV2 from '@/v2/MediaStripV2.vue'
import { V2_SHELLS } from '@/v2/registry'
import ServerSelectV2 from '@/v2/ServerSelectV2.vue'
import StageControlsV2, { type ControlSpec } from '@/v2/StageControlsV2.vue'
import TextCornerV2 from '@/v2/TextCornerV2.vue'
import TextOutputEditorV2 from '@/v2/TextOutputEditorV2.vue'
import type { StageKind, StageVariant } from '@/stores/stageStore'

const KIND_ICONS: Record<string, string> = {
  image: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><rect x="3" y="4" width="18" height="16" rx="2.5"/><circle cx="9" cy="10" r="1.6"/><path d="M4 18l5.2-5.2 3.4 3.4 3.2-3.2L21 18"/></svg>`,
  video: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><rect x="3" y="5" width="18" height="14" rx="2.5"/><path d="M10 9.5l5 2.5-5 2.5z"/></svg>`,
  audio: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M4 10v4M8 6v12M12 9v6M16 4v16M20 8v8"/></svg>`,
  text: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M4 6h16M4 12h16M4 18h10"/></svg>`,
  model: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M12 3l7.5 4.3v8.4L12 20l-7.5-4.3V7.3z"/><path d="M12 3v8.5M4.5 7.3l7.5 4.2 7.5-4.2" opacity=".6"/></svg>`,
}

interface GeneratorConfig {
  preview: 'image' | 'video' | 'audio' | 'text' | 'model'
  editableText?: boolean
  linkKind?: string | null
  refTypes?: string[]
  corner?: boolean
  footerExtra?: FooterExtra[]
  controls?: ControlSpec[]
}

const FOOTER_AUTO = ['aspect_ratio', 'resolution', 'batch_size']

function el(tag: string, cls: string, html?: string) {
  const e = document.createElement(tag)
  e.className = cls
  if (html != null) e.innerHTML = html
  return e
}

function makeGeneratorShell(config: GeneratorConfig) {
  return function attach(node: ComfyNode, kind: StageKind, variant: StageVariant) {
    installV2ShellCss()
    const anyNode = node as any
    const icon = KIND_ICONS[config.preview] ?? KIND_ICONS.image
    const title = String((node.constructor as any)?.title ?? node.comfyClass ?? '')

    const card = el('div', 'v2-card')
    bindWheelCapture(card)
    const handle = el('div', 'v2-label v2-handle', `${ICON_GRIP}${icon}<span>${title}</span>`)
    card.appendChild(handle)
    bindNodeDrag(node, handle)

    const isAccumulatingVideoStage = node.comfyClass === 'ComfyTV.VideoStage'
    const preview = el('div', 'v2-preview')
    const mediaAnchor = el('div', 'v2-mp-host')
    mediaAnchor.style.cssText = 'position:absolute;inset:0;'
    const busy = el('div', 'v2-preview__busy',
      `<div class="v2-preview__spinner"></div><div class="v2-preview__busytext"><span></span><small></small></div>`)
    const chip = el('div', 'v2-chip', `<span>↗</span><span class="v2-chip__n"></span>`)
    const navPrev = el('button', 'v2-nav v2-nav--prev',
      `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4"><path d="M15 5l-7 7 7 7"/></svg>`) as HTMLButtonElement
    const navNext = el('button', 'v2-nav v2-nav--next',
      `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4"><path d="M9 5l7 7-7 7"/></svg>`) as HTMLButtonElement
    const strip = el('div', 'v2-strip')
    const cornerAnchor = el('div', 'v2-corner-host')
    if (isAccumulatingVideoStage) {
      preview.append(mediaAnchor, busy, chip, navPrev, navNext, strip, cornerAnchor)
    } else {
      preview.append(mediaAnchor, busy, cornerAnchor)
    }

    const panel = el('div', 'v2-panel')
    const refsAnchor = el('div', 'v2-panel__refs')
    const promptAnchor = el('div', 'v2-panel__prompthost')
    const presetAnchor = el('div', 'v2-panel__presets')
    const controlsAnchor = el('div', 'v2-panel__controls')
    const customAnchor = el('div', 'v2-panel__custom')
    const paramsAnchor = el('div', 'v2-panel__params')
    const footer = el('div', 'v2-panel__footer')
    const wfAnchor = el('div', 'v2-panel__selects')
    const serverAnchor = el('div', 'v2-panel__server')
    const run = el('button', 'v2-run', RUN_BUTTON_HTML) as HTMLButtonElement
    footer.append(wfAnchor, serverAnchor, run)
    panel.append(refsAnchor, promptAnchor, presetAnchor, controlsAnchor, customAnchor, paramsAnchor, footer)
    card.append(preview, panel)

    node.addDOMWidget('v2_shell', 'v2', card, {
      getMinHeight: () => 180,
      hideOnZoom: false,
      serialize: false,
    })

    ensureMinSize(node, 368, 540)

    const stageApi = useStageNode(node as any, kind, variant)
    const { state: stageState, onRunRequest, onCancelRequest, onAction } = stageApi
    const scope = createNodeScope(node)
    scope.run(() => bindProgressRing(card, stageState))
    attachOutputToolbar(node, card, kind, stageState, onAction)

    const islands = createIslandGroup()
    const mountApps = () => {
      islands.unmountAll()
      const hint = t('v2.generatorHint')
      const promoted = [
        ...FOOTER_AUTO,
        ...(config.footerExtra ?? []).map(x => x.name),
        ...(config.controls ?? []).map(c => c.name),
      ]
      islands.mount(mediaAnchor, {
        render: () => stageState.textEditing ? h(TextOutputEditorV2, { state: stageState }) : h(MediaPreviewV2, {
          kind: config.preview,
          url: config.preview === 'text' ? null : stageState.output,
          text: config.preview === 'text' ? stageState.output : null,
          badge: stageState.textEdited ? t('stage.action.textEdited') : null,
          hint,
        }),
      })
      const specs: Array<[unknown, Record<string, unknown> | null, HTMLElement]> = [
        [MainPromptInput, { node }, promptAnchor],
        [StagePresetBar, { node }, presetAnchor],
        [CustomParamsV2, { node, state: stageState }, customAnchor],
        [ParamsPanelV2, { getNode: () => node, exclude: promoted }, paramsAnchor],
        [FooterSelectsV2, {
          getNode: () => node,
          linkKind: config.linkKind ?? null,
          extra: config.footerExtra ?? [],
        }, wfAnchor],
        [ServerSelectV2, { getNode: () => node, state: stageState }, serverAnchor],
      ]
      if (config.controls?.length) {
        specs.push([StageControlsV2, { getNode: () => node, controls: config.controls }, controlsAnchor])
      }
      if (config.refTypes?.length) {
        specs.push([MediaStripV2, { getNode: () => node, types: config.refTypes }, refsAnchor])
      }
      if (config.corner) {
        const mediaType = config.preview === 'video' ? 'video' : (config.preview === 'audio' ? 'audio' : 'image')
        specs.push([MediaCornerV2, { state: stageState, source: 'batch', mediaType, onAction }, cornerAnchor])
      } else if (config.preview === 'text') {
        specs.push([TextCornerV2, { state: stageState, editable: config.editableText }, cornerAnchor])
      }
      for (const [comp, props, anchor] of specs) {
        islands.mountWhenVisible(card, anchor, comp as any, props ?? {})
      }
    }
    mountApps()

    const prevConfigure = anyNode.onConfigure
    anyNode.onConfigure = function (...args: unknown[]) {
      prevConfigure?.apply(this, args)
      queueMicrotask(mountApps)
    }

    const busyPct = busy.querySelector('.v2-preview__busytext span') as HTMLElement
    const busyLabel = busy.querySelector('.v2-preview__busytext small') as HTMLElement

    if (isAccumulatingVideoStage) {
      let videoList: Array<{ index: string; url: string }> = []
      let pickedIdx = 1
      const isAppendEnabled = () => (anyNode.properties?.comfytv_append_results ?? true) !== false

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
          const appendOn = isAppendEnabled()
          const modeBtn = el('button', 'v2-strip__btn', appendOn ? '追加攒片' : '单轮覆盖') as HTMLButtonElement
          modeBtn.dataset.active = appendOn ? '1' : ''
          modeBtn.title = appendOn
            ? '当前：每次点生成自动追加保留旧视频（点击切换为覆盖）'
            : '当前：每次点生成替换旧视频（点击切换为追加攒片）'
          modeBtn.addEventListener('pointerdown', (e) => e.stopPropagation())
          modeBtn.addEventListener('click', (e) => {
            e.stopPropagation()
            const props = (anyNode.properties ??= {})
            props.comfytv_append_results = !isAppendEnabled()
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
          label.textContent = n > 1
            ? t('v2.videoPos', { i: pickedIdx, n })
            : t('v2.videoCount', { n: Math.max(n, 1) })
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
    scope.run(() => {
      bindLivePreview(node, busy, stageState)
      watch(
        () => [stageState.running, stageState.progress?.value, stageState.progress?.max, stageState.progress?.text] as const,
        ([running, v, m, text]) => {
          run.dataset.busy = running ? '1' : ''
          busy.dataset.show = running ? '1' : ''
          const max = Number(m) || 0
          const p = running && max > 0 ? Math.min(1, Math.max(0, (Number(v) || 0) / max)) : 0
          busyPct.textContent = p > 0 ? `${Math.round(p * 100)}%` : ''
          busyLabel.textContent = running && text ? String(text) : ''
        },
        { immediate: true },
      )
    })

    run.addEventListener('pointerdown', (e) => e.stopPropagation())
    run.addEventListener('click', (ev) => {
      ev.stopPropagation()
      if (stageState.running) void onCancelRequest()
      else void onRunRequest()
    })

    bindNodeDrag(node, preview)
    bindShellChrome(node, {
      scope, card, socketAnchor: preview, state: stageState,
      media: config.preview === 'text' ? undefined : { source: 'batch' },
      lod: true,
      manageHeight: { min: config.preview === 'text' ? 170 : 92 },
    })
    bindPanelCollapse(node, {
      scope, panel, footer, run,
      info: () => stageInfoLine(node, stageState),
    })

    const prevRemoved = anyNode.onRemoved
    anyNode.onRemoved = function (...args: unknown[]) {
      islands.unmountAll()
      prevRemoved?.apply(this, args)
    }

    hideNativeWidgets(node)
    return stageApi
  }
}

const GENERATORS: Record<string, GeneratorConfig> = {
  'ComfyTV.TextStage':             { preview: 'text',  linkKind: 'text', editableText: true },
  'ComfyTV.SubtitleGenStage':      { preview: 'text',  linkKind: 'speech-to-text' },
  'ComfyTV.UpscaleStage':          {
    preview: 'image', linkKind: 'upscale', corner: true,
    footerExtra: [{ name: 'scale' }],
  },
  'ComfyTV.ImageEditStage':        { preview: 'image', linkKind: 'image-edit', corner: true, refTypes: ['image'] },
  'ComfyTV.CutoutStage':           { preview: 'image', linkKind: 'cutout', corner: true },
  'ComfyTV.VideoStage':            {
    preview: 'video', linkKind: 'video', corner: true, refTypes: ['image', 'video', 'audio'],
    controls: [
      { name: 'duration_s', control: 'slider', labelKey: 'v2.ctl.duration' },
      { name: 'generate_audio', control: 'toggle', labelKey: 'v2.ctl.generateAudio' },
    ],
  },
  'ComfyTV.VideoUpscaleStage':     {
    preview: 'video', linkKind: 'upscale',
    footerExtra: [{ name: 'scale' }],
  },
  'ComfyTV.AudioStage':            {
    preview: 'audio', linkKind: 'audio',
    controls: [
      { name: 'lyrics', control: 'textarea', labelKey: 'v2.ctl.lyrics', wide: true },
      { name: 'duration_s', control: 'slider', labelKey: 'v2.ctl.duration' },
      { name: 'bpm', control: 'number', labelKey: 'v2.ctl.bpm' },
      { name: 'timesignature', control: 'select', labelKey: 'v2.ctl.timeSignature' },
      { name: 'keyscale', control: 'select', labelKey: 'v2.ctl.keyScale' },
      { name: 'language', control: 'select', labelKey: 'v2.ctl.language' },
    ],
  },
  'ComfyTV.SpeechStage':           {
    preview: 'audio', linkKind: 'speech',
    controls: [
      { name: 'voice', control: 'text', labelKey: 'v2.ctl.voice' },
      { name: 'language', control: 'select', labelKey: 'v2.ctl.language' },
      { name: 'speed', control: 'slider', labelKey: 'v2.ctl.speed', wide: true },
      { name: 'reference_text', control: 'textarea', labelKey: 'v2.ctl.referenceText', wide: true },
    ],
  },
  'ComfyTV.AudioExtractVocalStage': { preview: 'audio', linkKind: 'audio-vocal' },
  'ComfyTV.AudioExtractBgStage':   { preview: 'audio', linkKind: 'audio-bg' },
  'ComfyTV.Model3DStage':          { preview: 'model', linkKind: 'model' },
  'ComfyTV.TimelineVideoStage':    { preview: 'video', linkKind: 'timeline' },
}

for (const [cls, config] of Object.entries(GENERATORS)) {
  V2_SHELLS[cls] = makeGeneratorShell(config)
}
