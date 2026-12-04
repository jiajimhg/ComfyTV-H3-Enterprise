import type { PromptMediaScope } from './promptModules/types'

export interface PromptTemplate {
  id: string
  labelKey?: string
  label?: string
  mediaScope: PromptMediaScope
  template: string
}

export const PROMPT_TEMPLATES: PromptTemplate[] = [
  // ==================== 图像阶段专属模板 (Image Only) ====================
  {
    id: 'char-turnaround-16x9',
    labelKey: 'promptHelper.template.charTurnaround16x9',
    label: '🎭 16:9 全套角色三视图卡',
    mediaScope: 'image',
    template: `工业级影视角色全套设定卡（16:9 横构图）：{subject}。画面左半幅为角色胸部以上高清特写主图，下方整齐并排 3 个核心微表情小图（沉静冷峻、专注凝视、克制浅笑）；画面右半幅等高并排展示同一角色的全身正面、正侧面、正背面标准站姿三视图。所有视角中的面部骨相五官、发型发色、全身服装剪裁结构、材质纹理与鞋靴配饰严格 100% 统一，纯白干净无杂物背景，柔和均匀影棚漫射光，全画幅满铺无黑边，严禁出现任何文字标注、字母、水印或分割边框。`,
  },
  {
    id: 'char-h3-gray-3x4',
    labelKey: 'promptHelper.template.charH3Gray3x4',
    label: '🧍 3:4 H3锁脸单人灰底卡',
    mediaScope: 'image',
    template: `MiniMax H3 视频专用单人定妆参考卡（3:4 竖构图）：{subject}。画面中仅单人居中半身至七分身构图，正面微侧 15 度自然站姿，眼神清澈聚焦镜头，面部骨相与五官立体清晰，皮肤真实毛孔与服装织物纹理细腻逼真。背景为绝对干净纯粹的 #808080 中性灰无缝影棚背景，柔光箱立体三点布光，严禁出现多格分屏、严禁出现重复人物克隆、无任何文字水印与外框。`,
  },
  {
    id: 'storyboard-grid',
    labelKey: 'promptHelper.template.storyboardGrid',
    label: '🎞️ 3×3 连续电影九宫格分镜',
    mediaScope: 'image',
    template: `好莱坞电影连续叙事 3×3 九宫格分镜板（整图精确等分为 3 行 × 3 列共 9 个画面，由极细纯黑直线整齐分隔，严禁错位拼贴以便一键宫格切分）：围绕核心剧情「{subject}」，按第 1 格至第 9 格时间顺序依次呈现：1.大远景定场空间 → 2.中景主角入画 → 3.近景神态反应 → 4.手部/关键道具特写 → 5.过肩视角对峙互动 → 6.低角度动态推进 → 7.面部情绪高潮大特写 → 8.中远景动作结果 → 9.意境余韵收尾。全 9 格严格锁死同一角色五官服装、同一空间轴线方向与统一电影主光色温，无任何字幕、序号、文字或水印。`,
  },
  {
    id: 'tail-frame-5s',
    labelKey: 'promptHelper.template.tailFrame5s',
    label: '⏭️ 首帧推演 5 秒后尾帧',
    mediaScope: 'image',
    template: `严格保持参考图 @image_1 中人物的面部骨相五官、发型服装、道具结构、场景空间透视与主光色温方向完全不变，将画面时间自然向后推演约 5 秒后的连贯动作定格尾帧：{subject}。仅发生符合真实物理惯性的姿态推进、神态变化与光影微移，ARRI 电影摄影机实拍质感，全画幅满铺构图，无上下黑边，无文字水印。`,
  },
  {
    id: 'multi-ref-fusion',
    labelKey: 'promptHelper.template.multiRefFusion',
    label: '👗 多图融合 · 换装/入景',
    mediaScope: 'image',
    template: `严格保留 @image_1 中人物的面部五官骨相、神态气质与发型特征，结合并融入 @image_2 中的服装造型/场景环境光影：{subject}。自然匹配实景主光方向、环境色温反光与真实接触阴影，35mm 电影定焦镜头光学浅景深，全画幅满铺无生硬抠图拼接痕迹，无黑边无文字水印。`,
  },
  {
    id: 'product-sheet',
    labelKey: 'promptHelper.template.productSheet',
    label: '📦 商业产品多角度设定卡',
    mediaScope: 'image',
    template: `高端商业工业设计产品标准设定图：{subject}。同一件产品在画面中整齐展示正面、45度斜侧面、正侧面及局部材质工艺微距特写，金属/玻璃/皮革表面高光反射与结构比例严格一致，纯白无影棚拍背景，商业级柔光箱精密布光，8K 锐利画质，无任何文字标注与水印。`,
  },
  {
    id: 'upscale',
    labelKey: 'promptHelper.template.upscale',
    label: '🔍 像素级无损超清精修',
    mediaScope: 'image',
    template: `严格遵循原图 @image_1 的构图、人物五官、服装颜色与光影结构进行超高清细节重塑与光学锐化：{subject}。不改变原有画面内容与透视比例，重点修复边缘清晰度、真实皮肤纹理、织物纤维与微距光影质感，8K 电影母带级纯净画质，无涂抹感，无新增文字水印。`,
  },

  // ==================== 视频阶段专属模板 (Video / MiniMax H3 / Veo Only) ====================
  {
    id: 'h3-i2v-standard',
    labelKey: 'promptHelper.template.h3I2vStandard',
    label: '🎬 H3 图生视频 · 标准音画同步',
    mediaScope: 'video',
    template: `For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) is fully referenced.

integrated_multimodal_description: [Shot 1] 电影级实拍质感，严格承接首帧 <Picture 1> 的人物五官外貌、服装与空间光影。{subject}。摄像机缓慢平稳向前推近（slow push in），焦点始终锁定主体眼神与细腻微表情变化，发丝与衣摆随动作惯性及微风产生自然物理摆动。保持人物骨相五官与服装全程稳定一致，无多余肢体，无随机文字水印。

overall_soundscape: 真实自然的空间立体声环境底噪，伴随清晰的衣物摩擦声、呼吸声与动作同步物理拟音（Foley）。

non_diegetic_music: 克制低沉的大提琴与环境氛围合成器轻柔铺底，情绪细腻递进。`,
  },
  {
    id: 'h3-flf2v-bridge',
    labelKey: 'promptHelper.template.h3Flf2vBridge',
    label: '🔗 H3 首尾帧过渡 · 丝滑动作衔接',
    mediaScope: 'video',
    template: `How the reference pictures align with the target video — Picture 1 (from Shot 1) aligns with the 0.00-second mark of the target video; Picture 2 (from Shot 1) aligns with the 5.00-second mark of the target video.

integrated_multimodal_description: [Shot 1] 连续一镜到底实拍镜头，从第 0.00 秒首帧 <Picture 1> 的起始姿态符合真实物理规律地平滑运动过渡至第 5.00 秒尾帧 <Picture 2> 的最终构图：{subject}。机位随主体运动轨迹自然跟移，光影反射、重心转移与衣料垂坠连贯丝滑，严禁中途突兀硬切或人物身份漂移。

overall_soundscape: 与主体连续动作节奏严格同步的脚步声、衣料摩擦及真实空间环境立体声效。

non_diegetic_music: N/A`,
  },
  {
    id: 'h3-cn-dialogue',
    labelKey: 'promptHelper.template.h3CnDialogue',
    label: '🗣️ H3 中文口型对白 · 原声表演',
    mediaScope: 'video',
    template: `For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) is fully referenced.

integrated_multimodal_description: [Shot 1] 电影 50mm 中近景实拍镜头，承接 <Picture 1> 中的人物形象与现场光影。镜头极缓推近，人物眼神微动并自然张口说话，唇齿开合口型与面部肌肉牵动真实准确：(S1) 主角开口说道：<d>[Chinese] {subject}</d>。话音落下后双唇自然轻合，眼神流露克制余韵，胸腔呼吸起伏真实自然。保持人物五官与服装稳定一致。

overall_soundscape: 干净克制的现场微弱空气环境底噪与轻微衣料摩擦声，清晰衬托对白人声质感。

non_diegetic_music: N/A`,
  },
  {
    id: 'h3-r2v-lockface',
    labelKey: 'promptHelper.template.h3R2vLockface',
    label: '🧩 H3 多图锁脸 · 剥离灰底入实景(R2V)',
    mediaScope: 'video',
    template: `subject_definitions:
<Subject 1> 提取 <Picture 1> 中人物的面部骨相、五官比例、发型与全套服装特征（彻底剥离参考图原有的纯灰/纯白影棚背景，严禁把影棚纯色背景带入目标场景）。

summary:
[reference generation] 将 <Subject 1> 自然融入真实电影实景并完成音画同步镜头表演。

retention_analysis:
<Subject 1> (appears in [Shot 1]): fully_preserved - 全程严格锁死人物五官身份与服装细节一致。

detailed_description:
电影级 35mm 实拍质感。[Shot 1] <Subject 1> 置身于真实立体的目标环境之中：{subject}。现场环境主光与轮廓逆光自然包裹人物皮肤与衣料表面，摄像机平稳侧向跟拍主体动作全过程，重心转移与衣摆发丝动态符合真实物理惯性，无身份漂移，无分屏或重复克隆人物。

overall_soundscape:
层次分明的现场立体环境声场与主体动作严格同步的物理拟音（Foley）。

non_diegetic_music:
富有电影叙事张力的克制器乐铺底。`,
  },
  {
    id: 'h3-t2v-multishot',
    labelKey: 'promptHelper.template.h3T2vMultishot',
    label: '🎥 H3 纯文生视频 · 双镜切镜叙事',
    mediaScope: 'video',
    template: `integrated_multimodal_description: [Shot 1] 电影宽银幕实拍画面，中远景建立空间纵深与光影氛围：{subject}，摄像机缓慢横移（slow truck right）展现前中后景层次。[Shot 2] At 00:02.600, the camera cuts to 85mm 近景面部与关键动作特写，浅景深虚化背景，捕捉主体细腻的眼神转折与发力瞬间，主光方向、服装细节与上一镜严格保持轴线连贯。

overall_soundscape: 跨镜头自然延续的环境空间声底，叠加第二镜近距离清晰的动作细节拟音（Foley）。

non_diegetic_music: 简约深邃的电影钢琴与弦乐氛围配乐。`,
  },
  {
    id: 'veo31-cinematic',
    labelKey: 'promptHelper.template.veo31Cinematic',
    label: '☁️ Veo 3.1 云端电影实拍音画模板',
    mediaScope: 'video',
    template: `好莱坞电影摄影机实拍画面，自然承接起始帧人物形象与空间光影：{subject}。采用丝滑稳定的电影级推轨运镜，真实细腻的物理运动惯性、衣摆发丝随风动态与冷暖体积光流转；同步生成清晰立体的现场环境声效与真实动作拟音（Foley），全画幅无黑边无文字水印。`,
  },
]
