<template>
  <Teleport to="body">
    <div class="comfytv-director-dock">
      <button
        type="button"
        class="comfytv-director-dock__scale"
        :title="$t('directorStudio.fontScaleTip')"
        @pointerdown.stop
        @click.stop="cycleFontScale"
      >
        <span class="comfytv-director-dock__badge">{{ currentSpec.short }}</span>
        <span>{{ $t(currentSpec.key) }}</span>
      </button>

      <button
        type="button"
        class="comfytv-director-dock__btn"
        :title="$t('directorStudio.fabTooltip')"
        @pointerdown.stop
        @click.stop="openStudio"
      >
        <span class="comfytv-director-dock__icon">🎬</span>
        <span>{{ $t('directorStudio.fabLabel') }}</span>
      </button>
    </div>
  </Teleport>
</template>

<script setup lang="ts">
import { onMounted } from 'vue'
import { useI18n } from 'vue-i18n'
import DirectorBreakdownPanel from '@/components/dialog/DirectorBreakdownPanel.vue'
import { useUiFontScale } from '@/composables/useUiFontScale'
import { useDialogStore } from '@/stores/dialogStore'

const { t } = useI18n()
const dialogStore = useDialogStore()
const { currentSpec, cycleFontScale } = useUiFontScale()

onMounted(() => {
  // Ensure CSS scale var is active on initial mount
})

function openStudio() {
  dialogStore.show({
    title: t('directorStudio.modalTitle'),
    component: DirectorBreakdownPanel,
    width: '860px',
  })
}
</script>

<style>
.comfytv-director-dock {
  position: fixed !important;
  left: 50% !important;
  bottom: 22px !important;
  transform: translateX(-50%) !important;
  z-index: 9990 !important;
  display: inline-flex !important;
  align-items: center;
  gap: 10px;
  padding: 6px 8px;
  border-radius: 999px;
  background: rgba(24, 24, 30, 0.88);
  border: 1px solid rgba(255, 255, 255, 0.14);
  box-shadow: 0 10px 30px rgba(0, 0, 0, 0.42);
  backdrop-filter: blur(12px);
  pointer-events: auto !important;
}

html[style*="color-scheme: light"] .comfytv-director-dock {
  background: rgba(255, 255, 255, 0.95);
  border-color: rgba(15, 23, 42, 0.14);
  box-shadow: 0 10px 28px rgba(15, 23, 42, 0.14), 0 2px 6px rgba(15, 23, 42, 0.06);
}

.comfytv-director-dock__scale {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 7px 13px;
  border-radius: 999px;
  border: 1px solid rgba(255, 255, 255, 0.14);
  background: rgba(255, 255, 255, 0.07);
  color: #f4f4f5;
  font: 600 calc(12.5px * var(--ctv-font-scale, 1.2))/1 system-ui, -apple-system, sans-serif;
  cursor: pointer;
  transition: background 0.15s ease, border-color 0.15s ease;
}

.comfytv-director-dock__scale:hover {
  background: rgba(255, 255, 255, 0.15);
  border-color: rgba(167, 139, 250, 0.65);
}

html[style*="color-scheme: light"] .comfytv-director-dock__scale {
  background: #f4f5f8;
  color: #18181b;
  border-color: rgba(15, 23, 42, 0.14);
}

html[style*="color-scheme: light"] .comfytv-director-dock__scale:hover {
  background: #ede9fe;
  border-color: #6d4ae8;
  color: #4c2ec2;
}

.comfytv-director-dock__badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding: 2px 6px;
  border-radius: 999px;
  background: rgba(139, 92, 246, 0.28);
  color: #ddd6fe;
  font-size: 11px;
  font-weight: 700;
}

html[style*="color-scheme: light"] .comfytv-director-dock__badge {
  background: rgba(109, 74, 232, 0.16);
  color: #5b3fc4;
}

.comfytv-director-dock__btn {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 8px 16px;
  border-radius: 999px;
  border: none;
  background: linear-gradient(135deg, #5b3fc4, #4f46e5);
  color: #ffffff;
  font: 600 calc(12.5px * var(--ctv-font-scale, 1.2))/1 system-ui, -apple-system, sans-serif;
  box-shadow: 0 4px 14px rgba(79, 70, 229, 0.38);
  cursor: pointer;
  transition: transform 0.15s ease, filter 0.15s ease;
}

.comfytv-director-dock__btn:hover {
  transform: translateY(-1px);
  filter: brightness(1.08);
}

.comfytv-director-dock__icon {
  font-size: calc(13.5px * var(--ctv-font-scale, 1.2));
  line-height: 1;
}
</style>
