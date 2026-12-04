import type { PromptMediaScope } from './promptModules/types'

export interface QuickPrompt {
  id: string
  labelKey?: string
  label: string
  mediaScope: PromptMediaScope
  prompt: string
}

export interface EnhanceCategory {
  categoryKey: string
  mediaScope: PromptMediaScope
  tags: string[]
}

export const QUICK_PROMPTS: QuickPrompt[] = [
  // ==================== 图像阶段快速起步 ====================
  {
    id: 'img-cinema-still',
    labelKey: 'promptHelper.quick.cinemaStill',
    label: '🎞️ 电影实拍剧照',
    mediaScope: 'image',
    prompt: 'ARRI Alexa 65电影摄影机实拍剧照，35mm定焦镜头，自然浅景深，细腻胶片颗粒质感，全画幅满铺无黑边',
  },
  {
    id: 'img-wuxia',
    labelKey: 'promptHelper.quick.wuxia',
    label: '⚔️ 东方武侠美学',
    mediaScope: 'image',
    prompt: '东方古典武侠电影美学，水墨意境空气透视，冷冽晨雾与丁达尔体积光，衣袂飘逸织物纹理清晰',
  },
  {
    id: 'img-cyber-neon',
    labelKey: 'promptHelper.quick.scifi',
    label: '🌃 赛博雨夜霓虹',
    mediaScope: 'image',
    prompt: '赛博朋克雨夜街头实拍，潮湿柏油路水洼倒映粉蓝霓虹招牌，冷暖色温强烈碰撞，迷雾体积光',
  },
  {
    id: 'img-portrait',
    labelKey: 'promptHelper.quick.portrait',
    label: '👤 85mm电影人像',
    mediaScope: 'image',
    prompt: '85mm f/1.4人像大师定焦特写，眼神光清澈深邃，真实皮肤毛孔质感，伦勃朗柔和侧逆光，奶油焦外虚化',
  },
  {
    id: 'img-wkw-film',
    labelKey: 'promptHelper.quick.wkwFilm',
    label: '🏮 港风复古胶片',
    mediaScope: 'image',
    prompt: '90年代复古港风王家卫电影美学，浓郁暗绿与暖黄钨丝灯光影，微妙抽帧情绪氛围，柯达胶片色彩',
  },
  {
    id: 'img-anime',
    labelKey: 'promptHelper.quick.anime',
    label: '✨ 剧场版动画光影',
    mediaScope: 'image',
    prompt: '新海诚式剧场版动画电影画质，通透绚丽云层光影，精细赛璐璐角色线稿与唯美环境空气感',
  },
  {
    id: 'img-product',
    labelKey: 'promptHelper.quick.product',
    label: '💎 高奢商业棚拍',
    mediaScope: 'image',
    prompt: '高奢商业广告静物棚拍，精密柔光箱轮廓高光，微距级材质反光纹理，干净高级极简构图',
  },
  {
    id: 'img-fantasy',
    labelKey: 'promptHelper.quick.fantasy',
    label: '🐉 史诗奇幻概念',
    mediaScope: 'image',
    prompt: '好莱坞暗黑史诗奇幻电影概念实拍，宏大空间尺度对比，神圣破云丁达尔光束，极致细节纹理',
  },
]

export const ENHANCE_TAGS: EnhanceCategory[] = [
  // ==================== 图像阶段专属词条 ====================
  {
    categoryKey: 'promptHelper.category.imgFraming',
    mediaScope: 'image',
    tags: [
      '大远景定场构图',
      '中近景人物叙事',
      '面部情绪大特写',
      '过肩视角构图',
      '低角度仰拍张力',
      '高机位俯拍纵深',
      '前虚后实三层空间景深',
    ],
  },
  {
    categoryKey: 'promptHelper.category.imgLighting',
    mediaScope: 'image',
    tags: [
      '伦勃朗立体侧逆光',
      '丁达尔柔和体积光束',
      '黄金时刻夕阳暖逆光',
      '冷暖双色温戏剧对比',
      '潮湿地面环境光反射',
      '柔光箱均匀无影棚拍光',
    ],
  },
  {
    categoryKey: 'promptHelper.category.imgGuardrail',
    mediaScope: 'image',
    tags: [
      '全画幅满铺无上下黑边',
      '纯净画面无任何文字水印',
      '单幅完整构图无拼图分屏',
      '真实光学浅景深胶片质感',
      '8K超清锐利材质纹理',
    ],
  },

  // ==================== 视频阶段专属词条 ====================
  {
    categoryKey: 'promptHelper.category.vidCamera',
    mediaScope: 'video',
    tags: [
      '摄像机缓慢平稳向前推近 (slow push in)',
      '镜头平稳向后拉远揭示空间 (slow pull out)',
      '侧向平行移动跟拍主体 (smooth truck tracking)',
      '围绕主体微幅环绕运镜 (subtle arc shot)',
      '斯坦尼康手持微呼吸感跟拍',
      '焦点从前景平滑移至主体眼神 (rack focus)',
      '固定机位克制长镜头 (locked-off static shot)',
    ],
  },
  {
    categoryKey: 'promptHelper.category.vidMotion',
    mediaScope: 'video',
    tags: [
      '发丝与衣摆随风及动作自然摆动',
      '眼神细腻流转与真实胸腔呼吸起伏',
      '唇齿口型自然清晰与台词同步',
      '符合真实重力惯性的脚步重心转移',
      '高帧率丝滑流体水花与粒子动态',
      '全程严格锁定人物五官服装一致无漂移',
    ],
  },
  {
    categoryKey: 'promptHelper.category.vidSound',
    mediaScope: 'video',
    tags: [
      '清晰真实的脚步声与衣物摩擦拟音 (Foley)',
      '雨滴敲打与潮湿街道立体环境声场',
      '微风吹拂树叶与远处空间空气底噪',
      '器物触碰与环境混响立体声同步',
      '克制深沉的大提琴电影氛围配乐',
      '纯现场真实环境音无画外配乐',
    ],
  },
]
