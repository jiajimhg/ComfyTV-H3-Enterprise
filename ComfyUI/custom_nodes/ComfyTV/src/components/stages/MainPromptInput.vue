<template>
  <div v-if="widget" ref="rootEl" class="ctv:relative ctv:pt-1 ctv:px-2 ctv:pb-1">
    <div
      v-if="upstreamTexts.length"
      class="ctv:mb-1 ctv:px-2 ctv:py-1 ctv:box-border ctv:rounded
             ctv:bg-primary-background/10 ctv:border ctv:border-dashed ctv:border-primary-background/40
             ctv:text-2xs ctv:leading-snug"
      :title="upstreamTextPreview"
    >
      <div class="ctv:flex ctv:items-center ctv:gap-1 ctv:text-primary-background ctv:font-medium">
        <i class="pi pi-link ctv:text-2xs" />
        <span>{{ $t('promptUpstream.connected', { n: upstreamTexts.length }) }}</span>
      </div>
      <div class="ctv:text-muted-foreground ctv:whitespace-pre-wrap ctv:break-words ctv:line-clamp-2">{{ upstreamTextPreview }}</div>
    </div>
    <EditorContent :editor="editor" class="comfytv-prompt-editor" />
    <div class="ctv:flex ctv:flex-wrap ctv:items-center ctv:gap-1.5 ctv:mt-1.5">
      <ComfyTVPopover v-model:open="helperOpen" width="460px">
        <template #trigger>
          <button
            type="button"
            :class="[iconBtnClass, helperOpen
              ? 'ctv:bg-primary-background/20 ctv:border-primary-background/60 ctv:text-primary-background'
              : 'ctv:bg-secondary-background ctv:border-border-default ctv:text-muted-foreground ctv:hover:bg-secondary-background-hover ctv:hover:text-base-foreground']"
            :title="$t('promptHelper.open')"
          ><i class="pi pi-sparkles" /></button>
        </template>
        <PromptHelperPanel
          :groups="helper.groupsRef.value"
          :media-scope="activeScope"
          :is-active="helper.isActive"
          @apply="helper.apply"
          @switch-scope="s => scopeOverride = s"
        />
      </ComfyTVPopover>

      <button
        type="button"
        :disabled="aiEnhancing"
        :class="[aiBtnClass, aiEnhancing
          ? 'ctv:opacity-70 ctv:cursor-wait'
          : 'ctv:hover:bg-primary-background/25 ctv:hover:border-primary-background/70']"
        :title="connectedImageUrls.length
          ? $t('promptHelper.aiEnhanceVisionTip', { n: connectedImageUrls.length })
          : $t('promptHelper.aiEnhanceTip')"
        @click="onAiEnhance"
      >
        <i :class="aiEnhancing ? 'pi pi-spin pi-spinner ctv:text-2xs' : 'pi pi-bolt ctv:text-2xs'" />
        <span>{{ aiEnhanceLabel }}</span>
      </button>

      <button
        v-if="prevPromptBeforeAi !== null && !aiEnhancing"
        type="button"
        :class="[iconBtnClass,
          'ctv:bg-secondary-background ctv:border-border-default ctv:text-muted-foreground ctv:hover:bg-secondary-background-hover ctv:hover:text-base-foreground']"
        :title="$t('promptHelper.aiUndoTip')"
        @click="onUndoAiEnhance"
      ><i class="pi pi-undo" /></button>

      <ComfyTVPopover v-model:open="cameraOpen" width="380px">
        <template #trigger>
          <button
            type="button"
            :class="[iconBtnClass, cameraOpen
              ? 'ctv:bg-primary-background/20 ctv:border-primary-background/60 ctv:text-primary-background'
              : 'ctv:bg-secondary-background ctv:border-border-default ctv:text-muted-foreground ctv:hover:bg-secondary-background-hover ctv:hover:text-base-foreground']"
            :title="$t('cameraPrompt.open')"
          ><i class="pi pi-video" /></button>
        </template>
        <CameraPromptPanel @insert="onCameraInsert" />
      </ComfyTVPopover>
      <button
        type="button"
        :class="[iconBtnClass,
          'ctv:bg-secondary-background ctv:border-border-default ctv:text-muted-foreground ctv:hover:bg-secondary-background-hover ctv:hover:text-base-foreground']"
        :title="$t('mention.parse')"
        @click="onParseMentions"
      ><i class="pi pi-at" /></button>
      <ComfyTVPopover v-model:open="saveOpen" width="310px" @update:open="onSaveToggle">
        <template #trigger>
          <button
            type="button"
            :class="[iconBtnClass, saveOpen
              ? 'ctv:bg-primary-background/20 ctv:border-primary-background/60 ctv:text-primary-background'
              : 'ctv:bg-secondary-background ctv:border-border-default ctv:text-muted-foreground ctv:hover:bg-secondary-background-hover ctv:hover:text-base-foreground']"
            :title="$t('promptSave.open')"
          ><i class="pi pi-bookmark" /></button>
        </template>
        <div class="ctv:p-2.5 ctv:flex ctv:flex-col ctv:gap-2
                    ctv:bg-interface-menu-surface ctv:border ctv:border-border-default ctv:rounded-lg">
          <span class="ctv:text-2xs ctv:text-muted-foreground">{{ $t('promptSave.hint') }}</span>
          <input
            v-model="saveLabel"
            class="ctv:h-7 ctv:box-border ctv:px-2.5 ctv:rounded ctv:text-xs ctv:[font-family:inherit]
                   ctv:bg-secondary-background ctv:border ctv:border-border-default ctv:text-base-foreground
                   ctv:placeholder:text-muted-foreground ctv:focus-visible:outline-none ctv:focus:border-primary-background"
            :placeholder="$t('promptSave.labelPlaceholder')"
            @keydown.stop
            @keydown.enter.prevent="onSavePrompt"
            @keydown.escape="saveOpen = false"
          />
          <span v-if="saveError" class="ctv:text-2xs ctv:text-destructive-background">{{ saveError }}</span>
          <div class="ctv:flex ctv:justify-end ctv:gap-1.5">
            <button :class="saveBtnClass" :disabled="!canSavePrompt" @click="onSavePrompt">
              {{ $t('promptSave.save') }}
            </button>
          </div>
        </div>
      </ComfyTVPopover>
      <ComfyTVPopover v-model:open="entriesOpen" width="420px">
        <template #trigger>
          <button
            type="button"
            :class="[iconBtnClass, entriesOpen
              ? 'ctv:bg-primary-background/20 ctv:border-primary-background/50 ctv:text-primary-background'
              : 'ctv:bg-secondary-background ctv:border-border-default ctv:text-muted-foreground ctv:hover:bg-secondary-background-hover ctv:hover:text-base-foreground']"
            :title="$t('promptEntries.open')"
          ><i class="pi pi-book" /></button>
        </template>
        <EntriesQuickPanel @insert="onEntryInsert" />
      </ComfyTVPopover>
      <button
        type="button"
        :class="[scaleBtnClass,
          'ctv:bg-secondary-background ctv:border-border-default ctv:text-muted-foreground ctv:hover:bg-secondary-background-hover ctv:hover:text-base-foreground']"
        :title="$t('directorStudio.fontScaleTip') + '（当前：' + $t(fontScaleSpec.key) + '）'"
        @click="cycleFontScale"
      >{{ fontScaleSpec.short }}</button>
    </div>
    <div
      v-if="aiError"
      class="ctv:mt-1 ctv:px-2 ctv:py-1 ctv:rounded ctv:text-2xs ctv:bg-destructive-background/15 ctv:border ctv:border-destructive-background/40 ctv:text-destructive-background"
    >
      {{ aiError }}
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { EditorContent } from '@tiptap/vue-3'
import 'tippy.js/dist/tippy.css'

import type { Entry } from '@/api/schemas'
import type { CameraSelection } from '@/composables/stages/cameraControlCatalog'
import { CAMERA_BUILDER } from '@/composables/stages/promptModules/builders'
import { nonSlotMentionLabels, normalizeMentionText } from '@/composables/stages/imageSlotMentions'
import { inlineContentFromText, upstreamTextInputs, useMainPromptInput } from '@/composables/stages/useMainPromptInput'
import { useMediaStrip } from '@/composables/stages/useMediaStrip'
import { usePromptModules } from '@/composables/stages/usePromptModules'
import { useAiModelPref } from '@/composables/useAiModelPref'
import { useUiFontScale } from '@/composables/useUiFontScale'
import { app, type LGraphNode } from '@/lib/comfyApp'
import { useEntryStore } from '@/stores/entryStore'
import { useProjectStore } from '@/stores/projectStore'
import { isValidLabel } from '@/utils/labelRegex'
import { getWidget } from '@/utils/widget'

import ComfyTVPopover from '@/components/widgets/ComfyTVPopover.vue'

import CameraPromptPanel from './CameraPromptPanel.vue'
import EntriesQuickPanel from './EntriesQuickPanel.vue'
import MentionList from './MentionList.vue'
import PromptHelperPanel from './PromptHelperPanel.vue'

const props = defineProps<{ node?: LGraphNode }>()

const { t } = useI18n()

const rootEl = ref<HTMLElement | null>(null)

const { widget, editor, promptText, applyPromptText, stageState } = useMainPromptInput(
  () => props.node,
  MentionList,
)

const { currentSpec: fontScaleSpec, cycleFontScale } = useUiFontScale()
const { enhanceModel } = useAiModelPref()

const mediaStrip = useMediaStrip(() => props.node, { types: ['image'] })

const detectedScope = computed<'image' | 'video'>(() => {
  const cls = String(props.node?.comfyClass ?? '')
  const kind = stageState.value?.kind
  if (cls === 'ComfyTV.VideoStage' || kind === 'video' || kind === 'video-picker') {
    return 'video'
  }
  return 'image'
})

const scopeOverride = ref<'image' | 'video' | null>(null)
const activeScope = computed<'image' | 'video'>(() => scopeOverride.value ?? detectedScope.value)

const connectedImageUrls = computed<string[]>(() => {
  const fromStrip = mediaStrip.items.value
    .filter(it => it.type === 'image' && !!it.url)
    .map(it => String(it.url))
  if (fromStrip.length > 0) return fromStrip

  return (stageState.value?.inputs ?? [])
    .filter(inp => (inp.type === 'COMFYTV_IMAGE' || inp.slot.includes('image')) && !!inp.content)
    .map(inp => String(inp.content))
})

const upstreamTexts = computed(() => upstreamTextInputs(stageState.value?.inputs))
const upstreamTextPreview = computed(() =>
  upstreamTexts.value
    .map(i => String(i.content ?? '').trim() || t('promptUpstream.pending'))
    .join('\n'))

const helperOpen = ref(false)
const helper = usePromptModules(
  () => promptText.value,
  applyPromptText,
  () => activeScope.value,
)

const aiEnhancing = ref(false)
const aiError = ref('')
const prevPromptBeforeAi = ref<string | null>(null)

const aiEnhanceLabel = computed(() => {
  if (aiEnhancing.value) return t('promptHelper.aiEnhancing')
  if (connectedImageUrls.value.length > 0) {
    return activeScope.value === 'video'
      ? t('promptHelper.aiVisionVideo')
      : t('promptHelper.aiVisionImage')
  }
  return t('promptHelper.aiEnhance')
})

async function onAiEnhance() {
  if (aiEnhancing.value) return
  aiError.value = ''
  const current = promptText.value.trim()
  if (!current && connectedImageUrls.value.length === 0) {
    aiError.value = t('promptHelper.aiNeedInput')
    return
  }

  aiEnhancing.value = true
  try {
    const workflowLabel = String(getWidget(props.node, 'workflow')?.value ?? '')
    const aspectRatio = String(getWidget(props.node, 'aspect_ratio')?.value ?? '16:9')
    const durationVal = Number(getWidget(props.node, 'duration_s')?.value ?? 5)

    const resp: Response = await (app as any).api.fetchApi('/comfytv/ai/enhance_prompt', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        prompt: current,
        media_kind: activeScope.value,
        workflow_label: workflowLabel,
        aspect_ratio: aspectRatio,
        duration_s: Number.isFinite(durationVal) ? durationVal : 5,
        image_urls: connectedImageUrls.value.slice(0, 4),
        model: enhanceModel.value,
      }),
    })
    const data = await resp.json().catch(() => ({}))
    if (!resp.ok || !data?.ok || !data?.prompt) {
      throw new Error(data?.error || `HTTP ${resp.status}`)
    }
    prevPromptBeforeAi.value = promptText.value
    applyPromptText(normalizeMentionText(String(data.prompt)))
  } catch (err: any) {
    aiError.value = err?.message || String(err)
  } finally {
    aiEnhancing.value = false
  }
}

function onUndoAiEnhance() {
  if (prevPromptBeforeAi.value === null) return
  applyPromptText(prevPromptBeforeAi.value)
  prevPromptBeforeAi.value = null
}

const cameraOpen = ref(false)
function onCameraInsert(selection: CameraSelection) {
  helper.apply(CAMERA_BUILDER, selection as Record<string, string>)
}

const entriesOpen = ref(false)
function onEntryInsert(entry: Entry) {
  const ed = editor.value
  if (!ed) return
  const content = entry.kind === 'prompt'
    ? inlineContentFromText(normalizeMentionText(entry.content))
    : [
        { type: 'mention', attrs: { id: entry.label, label: entry.label } },
        { type: 'text', text: ' ' },
      ]
  ed.chain().focus().insertContent(content).run()
}

function onParseMentions() {
  applyPromptText(normalizeMentionText(promptText.value))
}

const entryStore = useEntryStore()
const projectStore = useProjectStore()

const saveOpen = ref(false)
const saveLabel = ref('')
const saveDone = ref(false)

const saveError = computed(() => {
  if (saveDone.value) return ''
  const bad = nonSlotMentionLabels(normalizeMentionText(promptText.value))
  if (bad.length) {
    return t('promptSave.entryRefsError', { tokens: bad.map(l => `@${l}`).join(' ') })
  }
  if (saveLabel.value && !isValidLabel(saveLabel.value)) return t('entries.labelError')
  return ''
})

const canSavePrompt = computed(() =>
  !!promptText.value.trim()
  && isValidLabel(saveLabel.value)
  && nonSlotMentionLabels(normalizeMentionText(promptText.value)).length === 0,
)

function onSaveToggle(open: boolean) {
  saveDone.value = false
  if (open) saveLabel.value = ''
}

async function onSavePrompt() {
  if (!canSavePrompt.value) return
  const row = await entryStore.upsert(projectStore.currentProjectId || '', {
    kind: 'prompt',
    label: saveLabel.value,
    content: normalizeMentionText(promptText.value).trim(),
  })
  if (row) {
    saveDone.value = true
    saveOpen.value = false
  }
}

const iconBtnClass = 'ctv:inline-flex ctv:items-center ctv:justify-center ctv:size-7 ctv:cursor-pointer'
  + ' ctv:rounded-md ctv:border ctv:text-xs ctv:leading-none ctv:[font-family:inherit] ctv:transition-colors'

const scaleBtnClass = 'ctv:inline-flex ctv:items-center ctv:justify-center ctv:h-7 ctv:px-2 ctv:cursor-pointer'
  + ' ctv:rounded-md ctv:border ctv:text-2xs ctv:font-bold ctv:leading-none ctv:[font-family:inherit] ctv:transition-colors'

const aiBtnClass = 'ctv:inline-flex ctv:items-center ctv:justify-center ctv:gap-1 ctv:h-7 ctv:px-2.5 ctv:cursor-pointer'
  + ' ctv:rounded-md ctv:border ctv:text-2xs ctv:font-semibold ctv:leading-none ctv:[font-family:inherit] ctv:transition-colors'
  + ' ctv:bg-primary-background/15 ctv:border-primary-background/50 ctv:text-primary-background'

const saveBtnClass = 'ctv:inline-flex ctv:items-center ctv:justify-center ctv:gap-1 ctv:cursor-pointer'
  + ' ctv:h-7 ctv:rounded-md ctv:px-3 ctv:text-xs ctv:font-medium ctv:border-none ctv:transition-colors'
  + ' ctv:bg-primary-background ctv:text-white ctv:hover:bg-primary-background-hover'
  + ' ctv:disabled:pointer-events-none ctv:disabled:opacity-50'
</script>

<style>
.comfytv-prompt-prosemirror {
  scrollbar-width: thin;
  scrollbar-color: rgba(128, 128, 140, 0.45) transparent;
}
.comfytv-prompt-prosemirror::-webkit-scrollbar {
  width: 10px;
}
.comfytv-prompt-prosemirror::-webkit-scrollbar-track {
  background: transparent;
}
.comfytv-prompt-prosemirror::-webkit-scrollbar-thumb {
  background-color: rgba(128, 128, 140, 0.42);
  border-radius: 5px;
  border: 2px solid transparent;
  background-clip: content-box;
}
.comfytv-prompt-prosemirror:hover::-webkit-scrollbar-thumb {
  background-color: rgba(128, 128, 140, 0.65);
}

.tippy-box[data-theme~='comfytv-transparent'] {
  background: transparent;
  box-shadow: none;
}
.tippy-box[data-theme~='comfytv-transparent'] > .tippy-content { padding: 0; }

.tippy-box[data-theme~='comfytv-tooltip'] {
  background: var(--interface-menu-surface, var(--card, #232323));
  border: 1px solid var(--border-default, #3a3a3a);
  color: var(--base-foreground, #e0e0e0);
  font-size: calc(12px * var(--ctv-font-scale, 1.2));
  line-height: 1.5;
  border-radius: 6px;
  box-shadow: 0 6px 20px rgba(0, 0, 0, 0.25);
}
html[style*="color-scheme: light"] .tippy-box[data-theme~='comfytv-tooltip'] {
  background: #ffffff;
  border-color: rgba(15, 23, 42, 0.16);
  color: #18181b;
  box-shadow: 0 8px 24px rgba(15, 23, 42, 0.14);
}
.tippy-box[data-theme~='comfytv-tooltip'] > .tippy-content {
  padding: 6px 8px;
  white-space: pre-wrap;
  word-break: break-word;
}
.tippy-box[data-theme~='comfytv-tooltip'][data-placement^='top']    > .tippy-arrow::before { border-top-color: var(--border-default, #3a3a3a); }
.tippy-box[data-theme~='comfytv-tooltip'][data-placement^='bottom'] > .tippy-arrow::before { border-bottom-color: var(--border-default, #3a3a3a); }
.tippy-box[data-theme~='comfytv-tooltip'][data-placement^='left']   > .tippy-arrow::before { border-left-color: var(--border-default, #3a3a3a); }
.tippy-box[data-theme~='comfytv-tooltip'][data-placement^='right']  > .tippy-arrow::before { border-right-color: var(--border-default, #3a3a3a); }
</style>

<style scoped>
.comfytv-prompt-editor :deep(p) { margin: 0; }
.comfytv-prompt-editor :deep(p.is-editor-empty:first-child::before) {
  content: attr(data-placeholder);
  color: var(--muted-foreground, #888);
  opacity: 0.65;
  float: left;
  height: 0;
  pointer-events: none;
}
</style>
