import { ENHANCE_TAGS, QUICK_PROMPTS } from '../promptHelperCatalog'
import { PROMPT_TEMPLATES } from '../promptTemplateCatalog'
import { CAMERA_BUILDER } from './builders'
import type { PromptModule } from './types'

export const QUICK_GROUP = 'promptHelper.quickStart'
export const IMAGE_QUICK_GROUP = QUICK_GROUP
export const TEMPLATE_GROUP = 'promptHelper.imageTemplates'
export const IMAGE_TEMPLATE_GROUP = 'promptHelper.imageTemplates'
export const VIDEO_TEMPLATE_GROUP = 'promptHelper.videoTemplates'

function quickModules(): PromptModule[] {
  return QUICK_PROMPTS.map((q, i): PromptModule => ({
    id: `quick:${q.id || i}`,
    source: 'builtin',
    kind: 'tag',
    labelKey: q.labelKey,
    label: q.label,
    body: q.prompt,
    apply: 'toggle',
    resolveAt: 'edit',
    surfaces: ['panel'],
    mediaScope: q.mediaScope,
    group: IMAGE_QUICK_GROUP,
    order: i,
  }))
}

function enhanceModules(): PromptModule[] {
  const out: PromptModule[] = []
  let order = 0
  for (const cat of ENHANCE_TAGS) {
    cat.tags.forEach((tag, idx) => {
      out.push({
        id: `tag:${cat.categoryKey.split('.').pop()}-${idx}`,
        source: 'builtin',
        kind: 'tag',
        label: tag,
        body: tag,
        apply: 'toggle',
        resolveAt: 'edit',
        surfaces: ['panel'],
        mediaScope: cat.mediaScope,
        group: cat.categoryKey,
        order: order++,
      })
    })
  }
  return out
}

function templateModules(): PromptModule[] {
  return PROMPT_TEMPLATES.map((t, i): PromptModule => {
    const hasSubject = t.template.includes('{subject}')
    return {
      id: `template:${t.id}`,
      source: 'builtin',
      kind: 'template',
      labelKey: t.labelKey,
      label: t.label,
      body: t.template,
      apply: hasSubject ? 'wrap' : 'append',
      resolveAt: 'edit',
      surfaces: ['panel'],
      mediaScope: t.mediaScope,
      group: t.mediaScope === 'video' ? VIDEO_TEMPLATE_GROUP : IMAGE_TEMPLATE_GROUP,
      separator: hasSubject ? undefined : '\n\n',
      order: i,
    }
  })
}

export const BUILTIN_MODULES: PromptModule[] = [
  ...templateModules(),
  ...quickModules(),
  ...enhanceModules(),
  CAMERA_BUILDER,
]

export function builtinModules(): PromptModule[] {
  return BUILTIN_MODULES
}
