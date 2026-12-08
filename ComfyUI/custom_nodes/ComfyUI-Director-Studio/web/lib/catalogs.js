export const GEMINI_TEXT_MODELS = [
  { id: 'gemini-4-hydrogen', short: 'Gemini 4 Hydrogen (均衡稳快)', full: '🧠 Gemini 4 Hydrogen（均衡旗舰 Pro · 响应稳、质量高）' },
  { id: 'gemini-4-carbon', short: 'Gemini 4 Carbon (超大杯旗舰)', full: '👑 Gemini 4 Carbon（超大杯 Ultra 旗舰 · 默认优先，繁忙自动顺延）' },
  { id: 'gemini-4-argon', short: 'Gemini 4 Argon (深度思考)', full: '🔬 Gemini 4 Argon（深度慢思考旗舰 · 适合复杂长剧本）' },
  { id: 'gemini-4-neon', short: 'Gemini 4 Neon (高速创作)', full: '⚡ Gemini 4 Neon（第四代高速创作模型）' },
  { id: 'gemini-3.1-pro-preview', short: 'Gemini 3.1 Pro (专业稳健)', full: '🎯 Gemini 3.1 Pro（高稳健专业剧本模型）' },
  { id: 'gemini-3.5-flash-lite', short: 'Gemini 3.5 Flash-Lite (极速)', full: '🚀 Gemini 3.5 Flash-Lite（0.7秒级超高速轻量模型）' },
]

export const VIDEO_ENGINES = [
  { id: 'h3-pika', label: '⚡ 本地 Pika H3 Flex 6步 · 768P 极速音画 (FLF2V)', supportsAudioRef: false },
  { id: 'h3-hybrid-pika-r2v', label: '🧬 本地 Hybrid b30-49 · Pika 6步 全能参考 (R2V · 支持声纹口型)', supportsAudioRef: true },
  { id: 'h3-hybrid-full-r2v', label: '🎬 本地 Hybrid b30-49 · 24步精修 全能参考 (R2V · 支持声纹口型)', supportsAudioRef: true },
  { id: 'h3-pika-r2v', label: '🧩 本地 Pika H3 Flex 6步 · 多图音视频参考 (R2V · 支持声纹口型)', supportsAudioRef: true },
  { id: 'h3-full', label: '🎞️ 本地 MiniMax H3 · 768P 20步精修 (FLF2V)', supportsAudioRef: false },
  { id: 'veo31', label: '☁️ Google Enterprise · Veo 3.1 云端生视频 (原生4K)', supportsAudioRef: false },
  { id: 'omni12', label: '🌐 Google Enterprise · Gemini Omni 1.2 Flash (3-15s/4K)', supportsAudioRef: false },
]

export const DIRECTOR_TTS_MODES = [
  {
    id: 'mux',
    short: '🎙️ 捏音色 ➔ 配音+合成音轨',
    desc: '全引擎通用（推荐）：自动铺设并连线【Qwen3 许愿声线总卡 ➔ 各镜 IndexTTS-2.5 情绪卡点配音 ➔ 🔊 混音合成音轨 ➔ 全片拼接】，台词零乱读、全片音色锁死，同时保留视频立体声环境拟音。',
  },
  {
    id: 'r2v_audio',
    short: '👄 捏音色 ➔ 直连R2V口型',
    desc: 'R2V 专属音画一体：自动铺设【Qwen3 许愿声线总卡 ➔ 各镜 IndexTTS-2.5 声纹台词】并直接连入 R2V 视频节点的音频插槽 (<Audio 1>)，驱动 Hybrid b30-49 / H3 R2V 原生生成角色口型与环境声。',
  },
  {
    id: 'off',
    short: '🔇 关闭独立TTS',
    desc: '不生成语音阶段节点，仅生成画面节点链并使用视频模型原生伴音。',
  },
]

export const DIRECTOR_SPEECH_STYLES = [
  { id: 'auto', label: '🎭 智能对白/独白' },
  { id: 'narration', label: '🗣️ 全程画外旁白' },
  { id: 'dialogue_only', label: '💬 仅角色开口处' },
]

export const DIRECTOR_MUX_MODES = [
  { id: 'mix', label: '🔊 混音叠加（保留视频环境声效 + 清晰配音）' },
  { id: 'replace', label: '🎙️ 纯净替换（仅保留 TTS 配音音轨）' },
]

export const DIRECTOR_STYLE_PRESETS = [
  'ARRI 电影摄影机实拍胶片质感，自然冷暖体积光',
  '王家卫 90 年代港风霓虹胶片美学',
  '东方新武侠电影水墨意境实拍',
  '新海诚式高通透剧场版动画电影',
  '高奢商业 TVC 广告精密布光质感',
]

export const DIRECTOR_DEMOS = [
  {
    label: '🌃 雨夜赛博追缉',
    script: '霓虹闪烁的雨夜老街，穿黑色皮风衣的年轻女特工撑着透明伞快步穿行；她突然察觉身后异样停下脚步，缓缓回头凝视镜头并低声说：“别躲了，我看到你了”；随后她果断收伞迈步冲入深巷光影之中。',
    style: '赛博朋克黑色电影实拍质感，潮湿路面粉蓝霓虹倒影，35mm变形宽银幕镜头',
    ratio: '16:9',
    voiceWish: '28岁清冷果决的御姐女特工，声线微哑带距离感，咬字干脆克制充满压迫感',
  },
  {
    label: '⚔️ 竹林风雪拔剑',
    script: '漫天飞雪的幽深翠竹林，头戴斗笠身披素白大氅的孤傲剑客静立雪中；一片落雪轻触剑柄，剑客骤然抬眼露出一双凌厉双眸，沉声道：“这一剑，等了十年”；右手拇指顶开剑锷寒光一闪，劲风卷起满地积雪与竹叶。',
    style: '东方古典武侠电影实拍美学，冷冽晨雾丁达尔光束，胶片浅景深质感',
    ratio: '21:9',
    voiceWish: '30岁沉静孤傲的江湖剑客男声，声线冷峻带有轻微沧桑颗粒感，沉稳有力',
  },
  {
    label: '☕ 深夜便利店治愈短片',
    script: '凌晨飘雪的城市街头，加班后的年轻女孩推开暖光融融的24小时便利店玻璃门，风铃轻响；她在货架前拿起一罐热咖啡贴在微凉脸颊取暖，露出释然微笑；走出店门站在路灯雪花下喝了一口热气腾腾的咖啡。',
    style: '日系治愈电影实拍质感，室内暖钨丝灯与室外蓝调雪夜冷暖对比，50mm定焦镜头',
    ratio: '16:9',
    voiceWish: '24岁温柔清亮的治愈系女生独白，声线轻柔温暖带自然呼吸感，语调松弛亲切',
  },
]

export const IMAGE_QUICK_PROMPTS = [
  {
    id: 'img-cinema-still',
    label: '🎞️ 电影实拍剧照',
    prompt: 'ARRI Alexa 65电影摄影机实拍剧照，35mm定焦镜头，自然浅景深，细腻胶片颗粒质感，全画幅满铺无黑边',
  },
  {
    id: 'img-wuxia',
    label: '⚔️ 东方武侠美学',
    prompt: '东方古典武侠电影美学，水墨意境空气透视，冷冽晨雾与丁达尔体积光，衣袂飘逸织物纹理清晰',
  },
  {
    id: 'img-cyber-neon',
    label: '🌃 赛博雨夜霓虹',
    prompt: '赛博朋克雨夜街头实拍，潮湿柏油路水洼倒映粉蓝霓虹招牌，冷暖色温强烈碰撞，迷雾体积光',
  },
  {
    id: 'img-portrait',
    label: '👤 85mm电影人像',
    prompt: '85mm f/1.4人像大师定焦特写，眼神光清澈深邃，真实皮肤毛孔质感，伦勃朗柔和侧逆光，奶油焦外虚化',
  },
  {
    id: 'img-wkw-film',
    label: '🏮 港风复古胶片',
    prompt: '90年代复古港风王家卫电影美学，浓郁暗绿与暖黄钨丝灯光影，微妙抽帧情绪氛围，柯达胶片色彩',
  },
  {
    id: 'img-anime',
    label: '✨ 剧场版动画光影',
    prompt: '新海诚式剧场版动画电影画质，通透绚丽云层光影，精细赛璐璐角色线稿与唯美环境空气感',
  },
  {
    id: 'img-product',
    label: '💎 高奢商业棚拍',
    prompt: '高奢商业广告静物棚拍，精密柔光箱轮廓高光，微距级材质反光纹理，干净高级极简构图',
  },
  {
    id: 'img-fantasy',
    label: '🐉 史诗奇幻概念',
    prompt: '好莱坞暗黑史诗奇幻电影概念实拍，宏大空间尺度对比，神圣破云丁达尔光束，极致细节纹理',
  },
]

export const IMAGE_ENHANCE_CATEGORIES = [
  {
    title: '📐 景别与构图',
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
    title: '💡 电影光影',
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
    title: '🛡️ 成片护栏',
    tags: [
      '全画幅满铺无上下黑边',
      '纯净画面无任何文字水印',
      '单幅完整构图无拼图分屏',
      '真实光学浅景深胶片质感',
      '8K超清锐利材质纹理',
    ],
  },
]

export const IMAGE_TEMPLATES = [
  {
    id: 'char-turnaround-16x9',
    label: '🎭 16:9 全套角色三视图卡',
    template: '工业级影视角色全套设定卡（16:9 横构图）：{subject}。画面左半幅为角色胸部以上高清特写主图，下方整齐并排 3 个核心微表情小图（沉静冷峻、专注凝视、克制浅笑）；画面右半幅等高并排展示同一角色的全身正面、正侧面、正背面标准站姿三视图。所有视角中的面部骨相五官、发型发色、全身服装剪裁结构、材质纹理与鞋靴配饰严格 100% 统一，纯白干净无杂物背景，柔和均匀影棚漫射光，全画幅满铺无黑边，严禁出现任何文字标注、字母、水印或分割边框。',
  },
  {
    id: 'char-h3-gray-3x4',
    label: '🧍 3:4 H3锁脸单人灰底卡',
    template: 'MiniMax H3 视频专用单人定妆参考卡（3:4 竖构图）：{subject}。画面中仅单人居中半身至七分身构图，正面微侧 15 度自然站姿，眼神清澈聚焦镜头，面部骨相与五官立体清晰，皮肤真实毛孔与服装织物纹理细腻逼真。背景为绝对干净纯粹的 #808080 中性灰无缝影棚背景，柔光箱立体三点布光，严禁出现多格分屏、严禁出现重复人物克隆、无任何文字水印与外框。',
  },
  {
    id: 'storyboard-grid',
    label: '🎞️ 3×3 连续电影九宫格分镜',
    template: '好莱坞电影连续叙事 3×3 九宫格分镜板（整图精确等分为 3 行 × 3 列共 9 个画面，由极细纯黑直线整齐分隔，严禁错位拼贴以便一键宫格切分）：围绕核心剧情「{subject}」，按第 1 格至第 9 格时间顺序依次呈现：1.大远景定场空间 → 2.中景主角入画 → 3.近景神态反应 → 4.手部/关键道具特写 → 5.过肩视角对峙互动 → 6.低角度动态推进 → 7.面部情绪高潮大特写 → 8.中远景动作结果 → 9.意境余韵收尾。全 9 格严格锁死同一角色五官服装、同一空间轴线方向与统一电影主光色温，无任何字幕、序号、文字或水印。',
  },
  {
    id: 'tail-frame-5s',
    label: '⏭️ 首帧推演 5 秒后尾帧',
    template: '严格保持参考图 @image_1 中人物的面部骨相五官、发型服装、道具结构、场景空间透视与主光色温方向完全不变，将画面时间自然向后推演约 5 秒后的连贯动作定格尾帧：{subject}。仅发生符合真实物理惯性的姿态推进、神态变化与光影微移，ARRI 电影摄影机实拍质感，全画幅满铺构图，无上下黑边，无文字水印。',
  },
  {
    id: 'multi-ref-fusion',
    label: '👗 多图融合 · 换装/入景',
    template: '严格保留 @image_1 中人物的面部五官骨相、神态气质与发型特征，结合并融入 @image_2 中的服装造型/场景环境光影：{subject}。自然匹配实景主光方向、环境色温反光与真实接触阴影，35mm 电影定焦镜头光学浅景深，全画幅满铺无生硬抠图拼接痕迹，无黑边无文字水印。',
  },
  {
    id: 'product-sheet',
    label: '📦 商业产品多角度设定卡',
    template: '高端商业工业设计产品标准设定图：{subject}。同一件产品在画面中整齐展示正面、45度斜侧面、正侧面及局部材质工艺微距特写，金属/玻璃/皮革表面高光反射与结构比例严格一致，纯白无影棚拍背景，商业级柔光箱精密布光，8K 锐利画质，无任何文字标注与水印。',
  },
  {
    id: 'upscale',
    label: '🔍 像素级无损超清精修',
    template: '严格遵循原图 @image_1 的构图、人物五官、服装颜色与光影结构进行超高清细节重塑与光学锐化：{subject}。不改变原有画面内容与透视比例，重点修复边缘清晰度、真实皮肤纹理、织物纤维与微距光影质感，8K 电影母带级纯净画质，无涂抹感，无新增文字水印。',
  },
]

export const VIDEO_ENHANCE_CATEGORIES = [
  {
    title: '🎥 机位与运镜',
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
    title: '🏃 动作与物理细节',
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
    title: '🔊 同步声效与配乐',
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

export const VIDEO_TEMPLATES = [
  {
    id: 'h3-i2v-standard',
    label: '🎬 H3 图生视频 · 标准音画同步',
    template: `For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) is fully referenced.

integrated_multimodal_description: [Shot 1] 电影级实拍质感，严格承接首帧 <Picture 1> 的人物五官外貌、服装与空间光影。{subject}。摄像机缓慢平稳向前推近（slow push in），焦点始终锁定主体眼神与细腻微表情变化，发丝与衣摆随动作惯性及微风产生自然物理摆动。保持人物骨相五官与服装全程稳定一致，无多余肢体，无随机文字水印。

overall_soundscape: 真实自然的空间立体声环境底噪，伴随清晰的衣物摩擦声、呼吸声与动作同步物理拟音（Foley）。

non_diegetic_music: 克制低沉的大提琴与环境氛围合成器轻柔铺底，情绪细腻递进。`,
  },
  {
    id: 'h3-flf2v-bridge',
    label: '🔗 H3 首尾帧过渡 · 丝滑动作衔接',
    template: `How the reference pictures align with the target video — Picture 1 (from Shot 1) aligns with the 0.00-second mark of the target video; Picture 2 (from Shot 1) aligns with the 5.00-second mark of the target video.

integrated_multimodal_description: [Shot 1] 连续一镜到底实拍镜头，从第 0.00 秒首帧 <Picture 1> 的起始姿态符合真实物理规律地平滑运动过渡至第 5.00 秒尾帧 <Picture 2> 的最终构图：{subject}。机位随主体运动轨迹自然跟移，光影反射、重心转移与衣料垂坠连贯丝滑，严禁中途突兀硬切或人物身份漂移。

overall_soundscape: 与主体连续动作节奏严格同步的脚步声、衣料摩擦及真实空间环境立体声效。

non_diegetic_music: N/A`,
  },
  {
    id: 'h3-cn-dialogue',
    label: '🗣️ H3 中文口型对白 · 原声表演',
    template: `For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) is fully referenced.

integrated_multimodal_description: [Shot 1] 电影 50mm 中近景实拍镜头，承接 <Picture 1> 中的人物形象与现场光影。镜头极缓推近，人物眼神微动并自然张口说话，唇齿开合口型与面部肌肉牵动真实准确：(S1) 主角开口说道：<d>[Chinese] {subject}</d>。话音落下后双唇自然轻合，眼神流露克制余韵，胸腔呼吸起伏真实自然。保持人物五官与服装稳定一致。

overall_soundscape: 干净克制的现场微弱空气环境底噪与轻微衣料摩擦声，清晰衬托对白人声质感。

non_diegetic_music: N/A`,
  },
  {
    id: 'h3-r2v-lockface',
    label: '🧩 H3 多图锁脸 · 剥离灰底入实景(R2V)',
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
    label: '🎥 H3 纯文生视频 · 双镜切镜叙事',
    template: `integrated_multimodal_description: [Shot 1] 电影宽银幕实拍画面，中远景建立空间纵深与光影氛围：{subject}，摄像机缓慢横移（slow truck right）展现前中后景层次。[Shot 2] At 00:02.600, the camera cuts to 85mm 近景面部与关键动作特写，浅景深虚化背景，捕捉主体细腻的眼神转折与发力瞬间，主光方向、服装细节与上一镜严格保持轴线连贯。

overall_soundscape: 跨镜头自然延续的环境空间声底，叠加第二镜近距离清晰的动作细节拟音（Foley）。

non_diegetic_music: 简约深邃的电影钢琴与弦乐氛围配乐。`,
  },
  {
    id: 'veo31-cinematic',
    label: '☁️ Veo 3.1 云端电影实拍音画模板',
    template: '好莱坞电影摄影机实拍画面，自然承接起始帧人物形象与空间光影：{subject}。采用丝滑稳定的电影级推轨运镜，真实细腻的物理运动惯性、衣摆发丝随风动态与冷暖体积光流转；同步生成清晰立体的现场环境声效与真实动作拟音（Foley），全画幅无黑边无文字水印。',
  },
]

export const SPEECH_WORKFLOW_GUIDES = [
  {
    match: ['voice design', '许愿捏音色', 'voice-design'],
    title: '⭐ Qwen3-TTS · 文字许愿捏音色 (Voice Design 1.7B)',
    voiceTip: '留空即可（无需参考音频）',
    refTip: '必填【人设声线描述】，如：25岁温柔清亮的知性女主播，语调亲切自然',
    promptTip: '填写要念出的试音台词（语言选 Auto 或 Mandarin Chinese）',
  },
  {
    match: ['voice clone', '3秒零样本', 'voice-clone'],
    title: '⭐ Qwen3-TTS · 3秒零样本声音克隆 (Base 1.7B)',
    voiceTip: '未连参考音频时可填内置关键词（御姐/甜美/磁性）；连入参考音频后自动覆盖',
    refTip: '可选填参考音频原台词（开启高精度 ICL 克隆）；留空也支持纯声纹克隆',
    promptTip: '填写要念出的目标台词（支持中英日韩等 10 语种跨语言克隆）',
  },
  {
    match: ['customvoice', '9大内置音色', 'custom-voice'],
    title: '⭐ Qwen3-TTS · 9大内置音色与方言语气 (CustomVoice 1.7B)',
    voiceTip: '填官方音色名：Vivian / Serena / Uncle_Fu / Ryan / Aiden / Dylan / Eric / Ono_Anna / Sohee',
    refTip: '填【情绪或方言指令】，如：用热情开心的四川话语气说',
    promptTip: '填写台词文本（下方点击音色与方言胶囊可直接写入）',
  },
  {
    match: ['情绪解耦', 'emotion'],
    title: '⭐ IndexTTS-2.5 · 影视级情绪解耦与语速卡点',
    voiceTip: '未连参考音频时填内置音色关键词；接入「参考音频」后永久锁死该音色',
    refTip: '填【情绪描述】（如：压抑愤怒，低沉质问）；留空由内置 Qwen 自动判别情绪',
    promptTip: '支持 <行|HANG2> 多音字拼音纠错标注 + 调节语速实现无损时长卡点',
  },
  {
    match: ['原声克隆', 'indextts-2.5-base', '纯净原声'],
    title: '⭐ IndexTTS-2.5 · 纯净原声克隆与语速卡点',
    voiceTip: '未连参考音频时填内置音色关键词；接入「参考音频」后 100% 忠实还原原声',
    refTip: '无需填写（留空即可）',
    promptTip: '支持 <行|XING2> 拼音纠错标注 + 调节语速无损卡点',
  },
]

export const SPEECH_QWEN_VOICES = [
  { value: 'Vivian', label: 'Vivian（清亮女声）' },
  { value: 'Serena', label: 'Serena（温柔女声）' },
  { value: 'Uncle_Fu', label: 'Uncle_Fu（沉稳大叔）' },
  { value: 'Ryan', label: 'Ryan（阳光男声）' },
  { value: 'Aiden', label: 'Aiden（清爽青年）' },
  { value: 'Dylan', label: 'Dylan（磁性男声）' },
  { value: 'Eric', label: 'Eric（播音男声）' },
  { value: 'Ono_Anna', label: 'Ono_Anna（日系女声）' },
  { value: 'Sohee', label: 'Sohee（韩系女声）' },
]

export const SPEECH_CLONE_KEYWORDS = ['御姐', '甜美', '磁性', '冰冷御姐', '温柔女主播', '沉稳旁白']

export const SPEECH_DESIGN_PRESETS = [
  { label: '🎙️ 知性女主播', text: '25岁温柔清亮的知性女主播，吐字清晰圆润，语调亲切自然带柔和呼吸感' },
  { label: '🌙 深夜故事男声', text: '32岁低沉磁性的深夜电台男主播，声音温暖醇厚，语速从容娓娓道来' },
  { label: '❄️ 冰冷御姐特工', text: '28岁清冷果决的御姐女特工，声线微哑带距离感，咬字干脆克制充满压迫感' },
  { label: '⚔️ 孤傲古风剑客', text: '30岁沉静孤傲的江湖剑客男声，声线冷峻带有轻微沧桑颗粒感，沉稳有力' },
  { label: '🌸 元气少女', text: '19岁清脆灵动的元气少女，音色明亮甜美，带自然笑意与轻快节奏' },
  { label: '👴 纪录片老旁白', text: '55岁厚重深沉的电影纪录片男旁白，胸腔共鸣饱满，庄重而富有历史沧桑感' },
]

export const SPEECH_EMOTION_PRESETS = [
  { label: '😤 压抑愤怒', text: '压抑愤怒，低沉质问，字字克制但暗藏锋芒' },
  { label: '🤫 轻声耳语', text: '轻声贴耳低语，带轻微气声与神秘悬疑感' },
  { label: '😢 隐忍哽咽', text: '强忍泪水的低落哽咽，语速略缓，尾音微颤' },
  { label: '😄 开心兴奋', text: '明朗开心、略带惊喜笑意，节奏轻快上扬' },
  { label: '🌶️ 热情四川话', text: '用热情开心的四川话语气说' },
  { label: '🏮 自然粤语腔', text: '用自然松弛的粤语港风口吻说' },
  { label: '❄️ 豪爽东北话', text: '用幽默豪爽的东北话语气说' },
]

export const SPEECH_PINYIN_SNIPPETS = [
  { label: '行走 <行|XING2>', text: '<行|XING2>' },
  { label: '银行 <行|HANG2>', text: '<行|HANG2>' },
  { label: '重复 <重|CHONG2>', text: '<重|CHONG2>' },
  { label: '重要 <重|ZHONG4>', text: '<重|ZHONG4>' },
  { label: '长短 <长|CHANG2>', text: '<长|CHANG2>' },
  { label: '成长 <长|ZHANG3>', text: '<长|ZHANG3>' },
  { label: '音乐 <乐|YUE4>', text: '<乐|YUE4>' },
  { label: '角色 <角|JUE2>', text: '<角|JUE2>' },
]
