<template>
  <div class="ctv-scroll-thin ctv:flex ctv:flex-col ctv:gap-2.5 ctv:mt-1 ctv:p-3 ctv:rounded-lg ctv:text-xs
              ctv:max-h-[440px] ctv:overflow-y-auto
              ctv:bg-interface-menu-surface ctv:text-base-foreground
              ctv:border ctv:border-border-default">
    <div
      class="ctv-scope-badge"
      :class="mediaScope === 'video' ? 'ctv-scope-badge--video' : 'ctv-scope-badge--image'"
    >
      <span class="ctv:font-semibold ctv:text-2xs">
        {{ mediaScope === 'video' ? $t('promptHelper.badgeVideo') : $t('promptHelper.badgeImage') }}
      </span>
      <button
        type="button"
        class="ctv:text-3xs ctv:px-2 ctv:py-0.5 ctv:rounded ctv:cursor-pointer ctv:shrink-0
               ctv:bg-interface-menu-surface/85 ctv:border ctv:border-border-default
               ctv:text-base-foreground ctv:hover:bg-secondary-background-hover"
        :title="$t('promptHelper.switchScopeHint')"
        @click.stop="$emit('switchScope', mediaScope === 'video' ? 'image' : 'video')"
      >
        {{ mediaScope === 'video' ? $t('promptHelper.switchToImage') : $t('promptHelper.switchToVideo') }}
      </button>
    </div>

    <div class="ctv:flex ctv:items-center ctv:justify-between ctv:gap-2 ctv:px-0.5">
      <span class="ctv:text-3xs ctv:text-muted-foreground ctv:shrink-0">⚡ AI扩写模型：</span>
      <select
        v-model="enhanceModel"
        class="ctv:h-6 ctv:flex-1 ctv:min-w-0 ctv:px-1.5 ctv:rounded ctv:text-3xs ctv:[font-family:inherit]
               ctv:bg-secondary-background ctv:border ctv:border-border-default ctv:text-base-foreground"
      >
        <option v-for="m in models" :key="m.id" :value="m.id">{{ m.short }}</option>
      </select>
    </div>

    <div class="ctv:text-3xs ctv:text-muted-foreground ctv:leading-relaxed ctv:px-0.5">
      {{ $t('promptHelper.usageHint') }}
    </div>

    <div
      v-for="group in groups"
      :key="group.key"
      class="ctv:flex ctv:flex-col ctv:gap-1.5"
    >
      <span class="ctv:text-2xs ctv:font-semibold ctv:tracking-wide ctv:text-muted-foreground">
        {{ $t(group.key) }}
      </span>
      <div class="ctv:flex ctv:flex-wrap ctv:gap-1.5">
        <button
          v-for="m in group.modules"
          :key="m.id"
          type="button"
          :class="m.kind === 'template' ? templateClass : chipClass(isActive(m))"
          :title="m.body"
          @click="$emit('apply', m)"
        >{{ m.labelKey ? $t(m.labelKey) : m.label }}</button>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import type { PromptModule } from '@/composables/stages/promptModules/types'
import type { PanelGroup } from '@/composables/stages/usePromptModules'
import { useAiModelPref } from '@/composables/useAiModelPref'

const { enhanceModel, models } = useAiModelPref()

defineProps<{
  groups: PanelGroup[]
  mediaScope: 'image' | 'video'
  isActive: (m: PromptModule) => boolean
}>()

defineEmits<{
  apply: [module: PromptModule]
  switchScope: [scope: 'image' | 'video']
}>()

const CHIP_BASE = 'ctv:inline-flex ctv:items-center ctv:cursor-pointer ctv:[font-family:inherit]'
  + ' ctv:rounded-full ctv:border ctv:py-1 ctv:px-2.5 ctv:text-2xs ctv:transition-colors ctv:text-left'

function chipClass(active: boolean): string {
  return CHIP_BASE + (active
    ? ' ctv:bg-primary-background/20 ctv:border-primary-background ctv:text-base-foreground ctv:font-medium'
    : ' ctv:bg-secondary-background ctv:border-border-default ctv:text-base-foreground/85'
      + ' ctv:hover:bg-secondary-background-hover ctv:hover:text-base-foreground')
}

const templateClass = 'ctv:inline-flex ctv:items-center ctv:cursor-pointer ctv:[font-family:inherit]'
  + ' ctv:rounded-md ctv:border ctv:py-1.5 ctv:px-2.5 ctv:text-2xs ctv:font-medium ctv:transition-colors ctv:text-left'
  + ' ctv:bg-secondary-background ctv:border-border-default ctv:text-base-foreground'
  + ' ctv:hover:bg-primary-background/15 ctv:hover:border-primary-background/60'
</script>

<style>
.ctv-scope-badge {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 6px 10px;
  border-radius: 6px;
  border: 1px solid transparent;
}
.ctv-scope-badge--video {
  background: rgba(245, 158, 11, 0.14);
  border-color: rgba(245, 158, 11, 0.38);
  color: #fcd34d;
}
.ctv-scope-badge--image {
  background: rgba(16, 185, 129, 0.14);
  border-color: rgba(16, 185, 129, 0.38);
  color: #6ee7b7;
}
html[style*="color-scheme: light"] .ctv-scope-badge--video {
  background: #fef3c7;
  border-color: #f59e0b;
  color: #92400e;
}
html[style*="color-scheme: light"] .ctv-scope-badge--image {
  background: #d1fae5;
  border-color: #10b981;
  color: #065f46;
}
</style>
