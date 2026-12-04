<template>
  <div class="ctv:flex ctv:flex-col ctv:gap-3 ctv:p-4 ctv:text-xs ctv:text-base-foreground">
    <div class="ctv:px-3 ctv:py-2 ctv:rounded ctv:bg-primary-background/10 ctv:border ctv:border-primary-background/30 ctv:leading-relaxed">
      <div class="ctv:font-semibold ctv:text-primary-background ctv:mb-0.5">
        {{ $t('directorStudio.bannerTitle') }}
      </div>
      <div class="ctv:text-2xs ctv:text-muted-foreground">
        {{ $t('directorStudio.bannerDesc') }}
      </div>
    </div>

    <!-- 示例灵感一键填入 -->
    <div class="ctv:flex ctv:flex-wrap ctv:items-center ctv:gap-1.5">
      <span class="ctv:text-2xs ctv:text-muted-foreground">{{ $t('directorStudio.quickDemo') }}</span>
      <button
        v-for="d in demos"
        :key="d.label"
        type="button"
        class="ctv:px-2 ctv:py-0.5 ctv:rounded-full ctv:text-2xs ctv:cursor-pointer
               ctv:bg-secondary-background ctv:border ctv:border-border-default
               ctv:text-muted-foreground ctv:hover:text-base-foreground ctv:hover:border-primary-background/50"
        @click="applyDemo(d)"
      >{{ d.label }}</button>
    </div>

    <!-- 剧本输入 -->
    <div class="ctv:flex ctv:flex-col ctv:gap-1">
      <label class="ctv:font-medium ctv:text-xs">{{ $t('directorStudio.scriptLabel') }}</label>
      <textarea
        v-model="script"
        rows="4"
        class="ctv:w-full ctv:box-border ctv:p-2.5 ctv:rounded ctv:text-xs ctv:leading-relaxed ctv:[font-family:inherit]
               ctv:bg-secondary-background ctv:border ctv:border-border-default ctv:text-base-foreground
               ctv:focus:outline-none ctv:focus:border-primary-background ctv:resize-y"
        :placeholder="$t('directorStudio.scriptPlaceholder')"
        @keydown.stop
      />
    </div>

    <!-- 参数控制网格 -->
    <div class="ctv:grid ctv:grid-cols-2 ctv:gap-3.5">
      <div class="ctv:flex ctv:flex-col ctv:gap-1.5">
        <label class="ctv:text-2xs ctv:text-muted-foreground">{{ $t('directorStudio.shotCount') }}</label>
        <div class="ctv:flex ctv:flex-wrap ctv:gap-1.5">
          <button
            v-for="n in [2, 3, 4, 5, 6]"
            :key="n"
            type="button"
            :class="pillClass(shotCount === n)"
            @click="shotCount = n"
          >{{ n }} {{ $t('directorStudio.shotUnit') }}</button>
        </div>
      </div>

      <div class="ctv:flex ctv:flex-col ctv:gap-1.5">
        <label class="ctv:text-2xs ctv:text-muted-foreground">{{ $t('directorStudio.aspectRatio') }}</label>
        <div class="ctv:flex ctv:flex-wrap ctv:gap-1.5">
          <button
            v-for="r in ['16:9', '9:16', '21:9', '1:1', '3:4']"
            :key="r"
            type="button"
            :class="pillClass(aspectRatio === r)"
            @click="aspectRatio = r"
          >{{ r }}</button>
        </div>
      </div>

      <div class="ctv:flex ctv:flex-col ctv:gap-1.5">
        <label class="ctv:text-2xs ctv:text-muted-foreground">{{ $t('directorStudio.durationPerShot') }}</label>
        <div class="ctv:flex ctv:flex-wrap ctv:gap-1.5">
          <button
            v-for="d in [4, 5, 6, 8]"
            :key="d"
            type="button"
            :class="pillClass(durationS === d)"
            @click="durationS = d"
          >{{ d }}s</button>
        </div>
      </div>

      <div class="ctv:flex ctv:flex-col ctv:gap-1.5">
        <label class="ctv:text-2xs ctv:text-muted-foreground">{{ $t('directorStudio.videoEngine') }}</label>
        <select
          v-model="videoEngine"
          class="ctv:py-1.5 ctv:min-h-[34px] ctv:px-2.5 ctv:rounded ctv:text-xs ctv:[font-family:inherit]
                 ctv:bg-secondary-background ctv:border ctv:border-border-default ctv:text-base-foreground"
        >
          <option value="h3-pika">⚡ 本地 Pika H3 Flex 6步 · 768P 极速音画 (FLF2V)</option>
          <option value="h3-full">🎞️ 本地 MiniMax H3 · 768P 20步精修 (FLF2V)</option>
          <option value="veo31">☁️ Google Enterprise · Veo 3.1 云端生视频 (支持原生4K)</option>
          <option value="omni12">🌐 Google Enterprise · Gemini Omni 1.2 Flash (3-15s / 原生4K / 首尾帧与参考图)</option>
        </select>
      </div>

      <div class="ctv:flex ctv:flex-col ctv:gap-1.5 ctv:col-span-2">
        <label class="ctv:text-2xs ctv:text-muted-foreground">{{ $t('directorStudio.llmModelLabel') }}</label>
        <select
          v-model="llmModel"
          class="ctv:py-1.5 ctv:min-h-[34px] ctv:px-2.5 ctv:rounded ctv:text-xs ctv:[font-family:inherit]
                 ctv:bg-secondary-background ctv:border ctv:border-border-default ctv:text-base-foreground"
        >
          <option value="gemini-4-carbon">👑 Gemini 4 Carbon（超大杯 Ultra 旗舰 · 默认优先，高峰繁忙自动顺延 Hydrogen）</option>
          <option value="gemini-4-hydrogen">🧠 Gemini 4 Hydrogen（均衡旗舰 Pro · 响应稳、质量高）</option>
          <option value="gemini-4-argon">🔬 Gemini 4 Argon（深度慢思考旗舰 · 适合复杂长剧本）</option>
          <option value="gemini-4-neon">⚡ Gemini 4 Neon（第四代高速创作模型）</option>
          <option value="gemini-3.1-pro-preview">🎯 Gemini 3.1 Pro（高稳健专业剧本模型）</option>
          <option value="gemini-3.5-flash-lite">🚀 Gemini 3.5 Flash-Lite（0.7秒级超高速轻量模型）</option>
        </select>
      </div>
    </div>

    <!-- 视觉风格基调 -->
    <div class="ctv:flex ctv:flex-col ctv:gap-1.5">
      <label class="ctv:text-2xs ctv:text-muted-foreground">{{ $t('directorStudio.styleLabel') }}</label>
      <div class="ctv:flex ctv:flex-wrap ctv:gap-1.5 ctv:mb-0.5">
        <button
          v-for="st in stylePresets"
          :key="st"
          type="button"
          :class="pillClass(styleText === st)"
          @click="styleText = st"
        >{{ st }}</button>
      </div>
      <input
        v-model="styleText"
        type="text"
        class="ctv:py-1.5 ctv:min-h-[34px] ctv:box-border ctv:px-2.5 ctv:rounded ctv:text-xs ctv:[font-family:inherit]
               ctv:bg-secondary-background ctv:border ctv:border-border-default ctv:text-base-foreground"
        @keydown.stop
      />
    </div>

    <!-- 工业级流水线开关 -->
    <div class="ctv:flex ctv:flex-col ctv:gap-1.5 ctv:p-2.5 ctv:rounded ctv:bg-secondary-background/60 ctv:border ctv:border-border-default">
      <label class="ctv:flex ctv:items-center ctv:gap-2 ctv:cursor-pointer">
        <input v-model="lockCharacter" type="checkbox" class="ctv:accent-indigo-500" />
        <span class="ctv:text-xs">{{ $t('directorStudio.lockCharacterToggle') }}</span>
      </label>
      <label class="ctv:flex ctv:items-center ctv:gap-2 ctv:cursor-pointer">
        <input v-model="addConcatNode" type="checkbox" class="ctv:accent-indigo-500" />
        <span class="ctv:text-xs">{{ $t('directorStudio.concatToggle') }}</span>
      </label>
    </div>

    <div
      v-if="errorMsg"
      class="ctv:px-3 ctv:py-2 ctv:rounded ctv:text-xs ctv:bg-destructive-background/15 ctv:border ctv:border-destructive-background/40 ctv:text-destructive-background"
    >
      {{ errorMsg }}
    </div>

    <div class="ctv:flex ctv:flex-wrap ctv:items-center ctv:justify-between ctv:gap-4 ctv:pt-2.5 ctv:border-t ctv:border-border-subtle">
      <span class="ctv:flex-1 ctv:min-w-[240px] ctv:text-2xs ctv:leading-relaxed ctv:text-muted-foreground">
        {{ loading ? $t('directorStudio.generatingStatus') : $t('directorStudio.footerHint') }}
      </span>
      <div class="ctv:flex ctv:items-center ctv:gap-3 ctv:shrink-0 ctv:ml-auto">
        <button
          type="button"
          class="ctv:py-2 ctv:px-4 ctv:rounded-md ctv:text-xs ctv:leading-snug ctv:whitespace-nowrap ctv:shrink-0 ctv:cursor-pointer
                 ctv:bg-secondary-background ctv:border ctv:border-border-default ctv:text-muted-foreground ctv:hover:text-base-foreground"
          :disabled="loading"
          @click="dialogStore.close()"
        >{{ $t('directorStudio.cancel') }}</button>
        <button
          type="button"
          class="ctv:py-2 ctv:px-5 ctv:rounded-md ctv:text-xs ctv:font-semibold ctv:leading-snug ctv:whitespace-nowrap ctv:shrink-0 ctv:cursor-pointer ctv:border-none
                 ctv:bg-primary-background ctv:text-white ctv:hover:bg-primary-background-hover
                 ctv:disabled:opacity-60 ctv:disabled:cursor-wait ctv:inline-flex ctv:items-center ctv:gap-2"
          :disabled="loading || !script.trim()"
          @click="onBuildCanvas"
        >
          <i :class="loading ? 'pi pi-spin pi-spinner' : 'pi pi-sitemap'" />
          <span>{{ loading ? $t('directorStudio.buildingBtn') : $t('directorStudio.buildBtn') }}</span>
        </button>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'

import {
  applyPromptToSpawnedNode,
  findFirstAutogrowSlot,
  findNamedSlot,
  pickPreferredWorkflow,
  PREFERRED_IMAGE_WORKFLOWS,
  setWidget,
} from '@/composables/stages/spawnFollowUp'
import { useAiModelPref } from '@/composables/useAiModelPref'
import { app } from '@/lib/comfyApp'
import { useDialogStore } from '@/stores/dialogStore'
import { useStageStore } from '@/stores/stageStore'

const { t } = useI18n()
const dialogStore = useDialogStore()
const stageStore = useStageStore()
const { breakdownModel: llmModel } = useAiModelPref()

const script = ref('')
const shotCount = ref(4)
const aspectRatio = ref('16:9')
const durationS = ref(5)
const videoEngine = ref<'h3-pika' | 'h3-full' | 'veo31' | 'omni12'>('h3-pika')
const styleText = ref('ARRI 电影摄影机实拍胶片质感，自然冷暖体积光')
const lockCharacter = ref(true)
const addConcatNode = ref(true)

const loading = ref(false)
const errorMsg = ref('')

const stylePresets = [
  'ARRI 电影摄影机实拍胶片质感，自然冷暖体积光',
  '王家卫 90 年代港风霓虹胶片美学',
  '东方新武侠电影水墨意境实拍',
  '新海诚式高通透剧场版动画电影',
  '高奢商业 TVC 广告精密布光质感',
]

interface DemoItem {
  label: string
  script: string
  style: string
  ratio: string
}

const demos: DemoItem[] = [
  {
    label: '🌃 雨夜赛博追缉',
    script: '霓虹闪烁的雨夜老街，穿黑色皮风衣的年轻女特工撑着透明伞快步穿行；她突然察觉身后异样停下脚步，缓缓回头凝视镜头并低声说：“别躲了，我看到你了”；随后她果断收伞迈步冲入深巷光影之中。',
    style: '赛博朋克黑色电影实拍质感，潮湿路面粉蓝霓虹倒影，35mm变形宽银幕镜头',
    ratio: '16:9',
  },
  {
    label: '⚔️ 竹林风雪拔剑',
    script: '漫天飞雪的幽深翠竹林，头戴斗笠身披素白大氅的孤傲剑客静立雪中；一片落雪轻触剑柄，剑客骤然抬眼露出一双凌厉双眸；右手拇指顶开剑锷寒光一闪，劲风卷起满地积雪与竹叶。',
    style: '东方古典武侠电影实拍美学，冷冽晨雾丁达尔光束，胶片浅景深质感',
    ratio: '21:9',
  },
  {
    label: '☕ 深夜便利店治愈短片',
    script: '凌晨飘雪的城市街头，加班后的年轻女孩推开暖光融融的24小时便利店玻璃门，风铃轻响；她在货架前拿起一罐热咖啡贴在微凉脸颊取暖，露出释然微笑；走出店门站在路灯雪花下喝了一口热气腾腾的咖啡。',
    style: '日系治愈电影实拍质感，室内暖钨丝灯与室外蓝调雪夜冷暖对比，50mm定焦镜头',
    ratio: '16:9',
  },
]

function applyDemo(d: DemoItem) {
  script.value = d.script
  styleText.value = d.style
  aspectRatio.value = d.ratio
}

function pillClass(active: boolean): string {
  return 'ctv:px-2.5 ctv:py-1 ctv:rounded ctv:text-2xs ctv:whitespace-nowrap ctv:cursor-pointer ctv:border ctv:transition-colors '
    + (active
      ? 'ctv:bg-primary-background/25 ctv:border-primary-background/70 ctv:text-primary-background ctv:font-semibold'
      : 'ctv:bg-secondary-background ctv:border-border-default ctv:text-muted-foreground ctv:hover:text-base-foreground')
}

function createStageRaw(targetClass: string, pos: [number, number], title?: string): any | null {
  const win = window as any
  if (!win.LiteGraph?.createNode) return null
  const node = win.LiteGraph.createNode(targetClass)
  if (!node) return null
  const graph = (app as any)?.graph
  graph?.add(node)
  node.pos = [pos[0], pos[1]]
  if (title) node.title = title
  return node
}

function videoWorkflowCandidates(): string[] {
  if (videoEngine.value === 'omni12') {
    return ['Google Enterprise · Gemini Omni 1.2 Flash 云端生视频 (3-15s/4K)', 'Omni 1.2', 'Veo 3.1']
  }
  if (videoEngine.value === 'veo31') {
    return ['Google Enterprise · Veo 3.1 云端生视频/首尾帧', 'Veo 3.1']
  }
  if (videoEngine.value === 'h3-full') {
    return ['Local MiniMax H3 · 20步精修 图生与首尾帧 (FLF2V)', '20步精修', 'FLF2V']
  }
  return ['Local Pika H3 Flex 6步 · 图生与首尾帧 (FLF2V)', 'FLF2V']
}

async function wireVideosIntoConcat(videoNodes: any[], concatNode: any) {
  for (let i = 0; i < videoNodes.length; i++) {
    const vNode = videoNodes[i]
    let slotName = `videos.video${i}`
    let slotIdx = findNamedSlot(concatNode, slotName)
    if (slotIdx < 0 && i === 0) {
      slotIdx = findFirstAutogrowSlot(concatNode, 'videos')
    }
    for (let retry = 0; slotIdx < 0 && retry < 8; retry++) {
      await new Promise(r => setTimeout(r, 40))
      slotIdx = findNamedSlot(concatNode, slotName)
    }
    if (slotIdx >= 0) {
      vNode.connect(0, concatNode, slotIdx)
    }
  }
}

function centerCanvasOnRect(x: number, y: number, w: number, h: number) {
  try {
    const canvas = (app as any)?.canvas
    const ds = canvas?.ds
    const el = canvas?.canvas as HTMLCanvasElement | undefined
    if (!ds || !el) return
    const viewW = el.clientWidth || window.innerWidth
    const viewH = el.clientHeight || window.innerHeight
    const scale = Math.max(0.28, Math.min(0.85, Math.min((viewW * 0.84) / w, (viewH * 0.84) / h)))
    ds.scale = scale
    ds.offset[0] = (viewW / scale - w) / 2 - x
    ds.offset[1] = (viewH / scale - h) / 2 - y
    canvas.setDirty(true, true)
  } catch { }
}

async function onBuildCanvas() {
  if (loading.value || !script.value.trim()) return
  errorMsg.value = ''
  loading.value = true

  try {
    const wfCandidates = videoWorkflowCandidates()
    const resp: Response = await (app as any).api.fetchApi('/comfytv/ai/breakdown_script', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        script: script.value.trim(),
        shot_count: shotCount.value,
        aspect_ratio: aspectRatio.value,
        duration_s: durationS.value,
        style: styleText.value.trim(),
        lock_character: lockCharacter.value,
        video_workflow: wfCandidates[0],
        model: llmModel.value,
      }),
    })
    const data = await resp.json().catch(() => ({}))
    if (!resp.ok || !data?.ok || !Array.isArray(data?.shots) || data.shots.length === 0) {
      throw new Error(data?.error || `拆镜失败 (HTTP ${resp.status})`)
    }

    const graph = (app as any)?.graph
    const existingNodes = (graph?._nodes ?? []) as any[]
    let baseX = 140
    let baseY = 140
    if (existingNodes.length > 0) {
      let maxRight = -Infinity
      let minTop = Infinity
      for (const n of existingNodes) {
        const r = (n.pos?.[0] ?? 0) + (n.size?.[0] ?? 360)
        const top = n.pos?.[1] ?? 0
        if (r > maxRight) maxRight = r
        if (top < minTop) minTop = top
      }
      baseX = Math.round(maxRight + 180)
      baseY = Math.round(Number.isFinite(minTop) ? minTop : 140)
    }

    const isPortrait = ['9:16', '3:4', '2:3', '4:5'].includes(aspectRatio.value)
    const isSquare = aspectRatio.value === '1:1'
    const COL_GAP = 540
    const ROW_GAP = isPortrait ? 920 : isSquare ? 780 : 680
    const shots = data.shots as Array<{
      shot_no: number
      title: string
      duration_s: number
      image_prompt: string
      video_prompt: string
    }>

    const useCharCard = lockCharacter.value
      && Boolean(data.has_recurring_character)
      && Boolean(String(data.character_sheet_prompt || '').trim())

    let charNode: any = null
    if (useCharCard) {
      const charY = baseY + Math.round(((shots.length - 1) * ROW_GAP) / 2)
      charNode = createStageRaw(
        'ComfyTV.ImageStage',
        [baseX, charY],
        String(data.character_anchor_name || '🎭 主角一致性设定总卡'),
      )
      if (charNode) {
        pickPreferredWorkflow(charNode, PREFERRED_IMAGE_WORKFLOWS)
        setWidget(charNode, 'aspect_ratio', '16:9')
        setWidget(charNode, 'resolution', '2K')
        applyPromptToSpawnedNode(charNode, String(data.character_sheet_prompt))
      }
    }

    const imgColX = charNode ? baseX + COL_GAP : baseX
    const vidColX = imgColX + COL_GAP
    const spawnedVideos: any[] = []

    for (let i = 0; i < shots.length; i++) {
      const s = shots[i]
      const rowY = baseY + i * ROW_GAP
      const shotLabel = s.title || `镜${i + 1}`

      const imgNode = createStageRaw('ComfyTV.ImageStage', [imgColX, rowY], `🖼️ ${shotLabel} · 首帧`)
      if (imgNode) {
        if (charNode) {
          const inSlot = findFirstAutogrowSlot(imgNode, 'images')
          if (inSlot >= 0) charNode.connect(1, imgNode, inSlot)
        }
        pickPreferredWorkflow(imgNode, PREFERRED_IMAGE_WORKFLOWS)
        setWidget(imgNode, 'aspect_ratio', aspectRatio.value)
        setWidget(imgNode, 'resolution', '2K')
        applyPromptToSpawnedNode(imgNode, String(s.image_prompt || ''))
      }

      const vidNode = createStageRaw('ComfyTV.VideoStage', [vidColX, rowY], `🎬 ${shotLabel} · 视频`)
      if (vidNode) {
        if (imgNode) {
          const vInSlot = findFirstAutogrowSlot(vidNode, 'images')
          if (vInSlot >= 0) imgNode.connect(1, vidNode, vInSlot)
        }
        pickPreferredWorkflow(vidNode, wfCandidates)
        const isCloudVideo = videoEngine.value === 'veo31' || videoEngine.value === 'omni12'
        const targetVidRatio = isCloudVideo
          ? (['9:16', '3:4', '2:3', '4:5'].includes(aspectRatio.value) ? '9:16' : '16:9')
          : 'Auto'
        setWidget(vidNode, 'aspect_ratio', targetVidRatio)
        setWidget(vidNode, 'resolution', isCloudVideo ? '1080P' : '768P')
        setWidget(vidNode, 'duration_s', Number(s.duration_s) || durationS.value)
        applyPromptToSpawnedNode(vidNode, String(s.video_prompt || ''))
        spawnedVideos.push(vidNode)
      }
    }

    let totalCols = charNode ? 3 : 2
    if (addConcatNode.value && spawnedVideos.length >= 2) {
      const concatX = vidColX + COL_GAP
      const concatY = baseY + Math.round(((shots.length - 1) * ROW_GAP) / 2)
      const concatNode = createStageRaw('ComfyTV.VideoConcatStage', [concatX, concatY], '🎞️ 全片一键拼接成片')
      if (concatNode) {
        totalCols += 1
        await wireVideosIntoConcat(spawnedVideos, concatNode)
      }
    }

    stageStore.notifyDownstream()
    const totalW = totalCols * COL_GAP
    const totalH = Math.max(600, shots.length * ROW_GAP)
    centerCanvasOnRect(baseX, baseY, totalW, totalH)

    ;(app as any)?.extensionManager?.toast?.add?.({
      severity: 'info',
      summary: t('directorStudio.toastTitle'),
      detail: t('directorStudio.toastDetail', { n: shots.length }),
      life: 6000,
    })

    dialogStore.close()
  } catch (err: any) {
    errorMsg.value = err?.message || String(err)
  } finally {
    loading.value = false
  }
}
</script>
