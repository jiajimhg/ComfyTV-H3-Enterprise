# ComfyTV-H3-Enterprise

> 基于 [ComfyTV](https://github.com/jtydhr88/ComfyTV) 打造的影视级 AI 创作工作台：整合 **独立导演工作台（拆镜 + 扩写 + 音画自动连线）**、**本地 MiniMax H3 / Hybrid b30-49 / Pika 6 步视频**、**Qwen3-TTS + IndexTTS-2.5 双引擎配音**、**Google Enterprise（Vertex AI / Gemini）云端 4K 生图生视频**，以及 **本地多机 + Google Colab 一键自动同步方案**。

[![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/jiajimhg/ComfyTV-H3-Enterprise/blob/main/ComfyTV.ipynb)

---

## 📦 仓库组成一览

| 模块 | 路径 | 职责说明 |
| :--- | :--- | :--- |
| **ComfyTV 画布核心** | `ComfyUI/custom_nodes/ComfyTV/` | 跟踪原作者纯净上游基座 + 按开关注入 2 项精简补丁（已附预编译前端 `js/`，拉取即用免装 Node） |
| **🎬 导演工作台（独立插件）** | `ComfyUI/custom_nodes/ComfyUI-Director-Studio/` | 零编译独立插件，与 ComfyTV 源码完全解耦：提示词助手、看图扩写、剧本拆镜铺画布、预置工作流同步、浅色与字号修复 |
| **☁️ 谷歌企业云端节点** | `ComfyUI/custom_nodes/ComfyUI-Google-Enterprise/` | 基于官方 `google-genai >= 3.5.0` 的原生生图 / 改图 / 生视频节点（支持 Vertex AI 服务账号与 Gemini API） |
| **🧩 可开关补丁引擎** | `comfytv_patches/` | 事务回滚式锚点补丁（`append_pool`、`adaptive_768p`），随时开关，上游更新零冲突 |
| **☁️ Colab 统一部署引擎** | `colab_bootstrap.py` + `ComfyTV.ipynb` | 薄壳 Notebook + 仓库内唯一启动引擎，支持 G4 / L4 / T4 / CPU 全机型自适应、0.3 秒 SHA 自动同步、四重防爆内存守护 |
| **🔄 本地同步与配音工具** | `git_sync.py`、`setup_tts_suite.py`、根目录 `.bat` | 一键推拉 GitHub、追更原作者 ComfyTV、安全升级 ComfyUI 本体、国内满速安装/修复双 TTS 配音套件 |

---

## 一、这玩意儿能做什么？（核心功能）

### 1. 一句话剧本 ➔ 自动拆镜并铺满有声成片节点链（`ComfyUI-Director-Studio`）
点击 ComfyUI 顶栏 **`🎬 导演工作台`** 打开右侧常驻抽屉（点画布节点不关闭，支持拖边调宽）：
- **🎬 导演拆镜台（全链路有声流水线）**：输入故事梗概、短视频或广告创意，调用 Gemini 自动拆镜并一键铺设连好整套画布，支持 **3 种配音模式**：
  1. **`🎙️ 捏音色 ➔ 配音+合成音轨`**（全引擎通用推荐）：`🎭 主角设定总卡` + `🎙️ Qwen3 角色声线总卡` ➔ `🖼️ 各镜首帧` + `🎬 各镜视频` + `🗣️ IndexTTS 逐镜情绪配音` ➔ `🔊 合成音轨（保留环境音混音 / 纯净替换）` ➔ `🎞️ 全片一键拼接`。
  2. **`👄 捏音色 ➔ 直连 R2V 口型`**（R2V 专属）：将逐镜声纹台词直连入 `Hybrid / MiniMax H3 R2V` 的 `<Audio 1>` 参考槽，驱动视频模型原生对口型并同步生成环境声。
  3. **`🔇 关闭独立 TTS`**：仅生成画面分镜链，沿用视频模型原生伴音。
- **✨ 提示词助手 & ⚡ AI 扩写 / 看图写词 / 看图写镜**：
  - 按 **图像 / 视频 / 语音** 严格分离模板库（16:9 角色三视图、3:4 灰底锁脸卡、3×3 九宫格分镜、首推尾帧、H3/Omni 视频工业模板、多音字 `<行|HANG2>` 拼音纠错）；
  - 自动读取当前节点接入的参考图（`<Picture N>`）与参考音频（`<Audio N>`），按目标工作流规范扩写提示词并一键写入、支持撤回；
  - **🔗 音画节点一键自动连线**：选中任意视频或语音节点，一键自动复用或补建配音节点并连入「合成音轨」或 R2V `<Audio 1>` 口型槽，告别手拖连线。
- **⚙️ 外观与补丁控制台**：即时开关浅色护眼补丁、A / A+ / A++ 三档字号、单卡追加攒图默认行为、预览框自适应伸缩，以及在线切换 ComfyTV 源码补丁开关。

### 2. 本地电影级视频生成（精简 3 档 H3 + 云端 Omni 1.2）
- ComfyTV 视频下拉列表已精简为 **4 项主力**（其余上游 20 步 H3 与未安装模型的 LTX 2.3 自动隐藏，需要时可在侧边栏随时取消隐藏）：
  1. `Local Pika H3 Flex 6步 · 文/图/首尾帧 (T2V+FLF2V) [INT8 · 19.5G]`（**三合一**：不连图=文生，连 1 图=图生，连 2 图=首尾帧）；
  2. `Local Hybrid b30-49 · Pika 6步 高画质全能参考 (R2V) [INT8 · 19.5G]`（最多 **9 图 + 2 视频 + 3 音频** 参考与原生口型）；
  3. `Local Hybrid b30-49 · 24步精修 高画质全能参考 (R2V) [INT8 · 19.5G]`（无蒸馏最高画质精修兜底）；
  4. `Google Enterprise · Gemini Omni 1.2 Flash 云端生视频 (3-15s/4K)`；
- 同步提供传统 ComfyUI 左侧工作流模板；所有本地模型下拉名自动统一标注 `[精度 · 体积]`，8G 低显存机型的专属 `INT4/W4A8` 工作流自动本地隔离，不干扰高显存主机和 Colab。

### 3. 本地双引擎旗舰影视配音（`Qwen3-TTS 1.7B` + `IndexTTS-2.5`）
- **Qwen3-TTS 1.7B `[BF16]`**：文字许愿凭空捏音色（Voice Design，**无需参考音频**）、3 秒跨语种零样本克隆（Base）、9 大官方精品音色 + 四川话/粤语/东北话等方言语气指令（CustomVoice）；
- **IndexTTS-2.5**：音色与情绪完全解耦、无损语速时长卡点、`<字|PIN1>` 多音字精准纠错；
- **王牌串联**：先用 Qwen3 凭空捏出角色声纹总卡 ➔ 接入下游多个 IndexTTS 镜头永久锁死声线、逐镜切换不同情绪与语速。

### 4. 谷歌企业云端 4K 生图与生视频（`ComfyUI-Google-Enterprise`）
- **云端生图 / 多图融合**：支持 `gemini-nano-banana-2.1`、`gemini-3-pro-image`、`gemini-3.1-flash-lite-image`、`Imagen 4 / 3`，支持原生 `1K / 2K / 4K`、1～4 张参考图角色融合与最高 8 张并发攒图；
- **云端音画视频**：预置 `Gemini Omni 1.2 Flash`（`3～15s`、最高 `4K`、文生 / 首帧 / 首尾帧插值 / 额外参考图 / 伴音开关；节点底层仍保留 Veo 兼容）。

### 5. 本地多机 + Google Colab 全机型无缝协同
- **本地多机**：`.gitignore` 白名单保护密钥、模型与数据库，双击脚本即可安全推拉同步；
- **Google Colab**：自动识别 **G4 (96GB) / L4 (22GB) / T4 (15GB) / 纯 CPU** 分流配置；支持按显卡自动切换 Hybrid BF16 / INT8 权重、按需本地 SSD 模型缓存、四重防爆系统内存守护、公网 3 路隧道 + 一次性会话防盗刷门禁、SQLite 定时安全快照与用完一键关机停计费。

---

## 二、使用前需要准备什么？（密钥、环境与模型）

### 1. API 密钥要求（分清“必选”与“可选”）

| 你想用的功能 | 是否需要谷歌密钥 | 说明 |
| :--- | :---: | :--- |
| ComfyTV 画布 + 本地 MiniMax H3 视频 + 本地双 TTS 配音 | **不需要** | 纯本地 / Colab GPU 运行，零 API 费用 |
| AI 提示词扩写 / 看图写镜 / 🎬 导演拆镜台 | **需要** | 调用 Gemini 4 / 3.x 文本与多模态模型 |
| Nano Banana 2.1 / Imagen 4 / Gemini Omni 1.2 云端节点 | **需要** | 调用 Google Cloud Vertex AI 或 Gemini API |

**支持以下 3 种凭证方式（任选其一即可）：**
1. **Google Cloud Vertex AI 服务账号 JSON（最推荐·企业满血）**：从 GCP 导出的 `.json` 私钥文件，支持全部模型，自动读取 `project_id` 并按模型自动路由 `global` / `us-central1`；
2. **Vertex AI 企业 API Key**：以 `AQ.` 开头的密钥；
3. **Gemini API Key**：以 `AIza` 开头的密钥。

**密钥填写方式（严格隔离，绝不上传 GitHub）：**
- **本地电脑**：将根目录 [`google_enterprise_config.example.json`](google_enterprise_config.example.json) 复制改名为 **`google_enterprise_config.json`**，填入 `service_account_json_path`（服务账号 JSON 路径）或 `api_key`。修改保存**无需重启 ComfyUI 即刻生效**。国内网络保持 `"proxy_url": "auto"` 自动探测系统代理（v2rayN `10808` / Clash `7890`），直连环境改为 `"none"`。
- **Google Colab（零落盘加密）**：点击 Colab 最左侧边栏 **🔑 密钥（Secrets）**，添加以下任一密钥并开启本笔记本访问权限：
  - `GOOGLE_VERTEX_SA_JSON`：粘贴服务账号 `.json` 文件全文（推荐）；
  - 或 `GOOGLE_ENTERPRISE_API_KEY`：填入 `AQ.` / `AIza` 密钥；
  - *(可选)* `GOOGLE_CLOUD_PROJECT`：手动覆盖 GCP 项目 ID。
  - 启动时仅写入纯内存盘 `/dev/shm`（权限 `600`），不落 Google Drive、关机即焚。

### 2. 运行环境与模型准备
- **本地电脑**：
  - ComfyUI 官方正式版（推荐 `v0.47.x`），Python 3.12 / 3.13（Windows 整合包自带 `python_embeded`）；
  - 如使用云端节点/导演台，需安装新版 SDK：`python -m pip install -U "google-genai>=3.5.0" google-auth httpx`；
  - 普通拉取使用**无需安装 Node.js**（仓库已带预编译 `js/`）；只有需要自己改前端源码或在线开关源码补丁重编时才需要 Node.js LTS；
  - **本地视频权重**：MiniMax H3 / Hybrid b30-49 / Pika Flex LoRA 等模型需放入 `ComfyUI/models/` 对应子目录（Colab 可直接用【步骤 2】高速下载到云盘）；
  - **本地配音权重（约 18 GB）**：IndexTTS-2.5（~7.9 GB）+ Qwen3-TTS 1.7B 全系列（~10.3 GB），本地打开 **`维护工具箱.bat`** 选 `[4]` 走阿里云 ModelScope 国内满速下载；Colab 首次开启自动通过机房带宽补齐到云盘。
- **Google Colab**：
  - 只需 Google Drive 空间（存放 ComfyUI 与模型）+ Colab 运行时（跑重型 H3 视频推荐 L4 / A100 / G4；T4 或 CPU 也可正常进画布编排与调云端 API）。

---

## 三、对比原版 ComfyTV 与上游插件，修复并增强了什么？

### 1. 修复原版 ComfyTV 的体验痛点（通过独立插件 + 可开关补丁实现，不污染上游基座）
| 原版痛点 / 缺陷 | 本项目修复与增强 |
| :--- | :--- |
| 单卡再次点生成会直接覆盖上次结果，不方便多轮抽卡对比 | **`append_pool` 补丁**：`ImageStage` & `VideoStage` 单卡内置追加攒图/攒片池（最多 48 条），支持左右翻页、缩略图抽屉单删/清空、随时切换「追加 / 覆盖」；并修复刷新恢复时重复请求写库与索引越界 |
| 缺少 `768P` 档位、新建节点比例写死、视频默认关闭伴音、预览框固定高度容易裁剪或压扁 | **`adaptive_768p` 补丁**：新增原生 `768P`（MiniMax H3 32 对齐 `1344×768`）、新增 `Auto` 自适应比例（自动跟随上游参考图宽高比，未连图默认 `16:9`）、视频默认开启伴音、预览框按媒体比例自动伸缩贴合 |
| ComfyUI 浅色模式下弹窗/下拉框发黑、`@ComfyTV` 暗底、警告字发浅、原生节点 Badge 残留、字号偏小 | **`ComfyUI-Director-Studio` 外挂样式**：零源码侵入修复全部浅色模式对比度与 Badge 残留，内置 `A / A+ / A++` 三档护眼字号实时切换 |
| ComfyUI 前端 1.59 会丢失 `SpeechStage` 输入框的 `placeholder` 提示，用户不知道怎么填 | 自动为语音阶段空白的「音色 / 参考文本」框补全简明中文填写提示，并在右侧抽屉提供 5 套语音工作流速查与一键填入 |
| 原版 `.gitignore` 的 `/_*.py` 规则在父仓库托管时会误吞 `__init__.py` 导致插件无法加载 | 补丁引擎自动补上 `!/__init__.py` 保护，彻底杜绝同步丢入口文件 |
| 魔改直接堆进原版源码，原作者一发新版就大面积合并冲突 | 改为 **`upstream-comfytv` 纯净上游分支 + `comfytv_patches/` 事务回滚补丁 + 独立导演插件**；任一锚点失效自动安全回滚不影响原版，两项开关全关即恢复 100% 原作者原版且免编译 |

### 2. 修复上游配音插件在 Python 3.13 / 新版环境下的兼容与桥接问题
- **修复 Python 3.13 + `transformers 5.x` + 新版 `torchaudio` 报错**：通过 `setup_tts_suite.py` 内置的 17 项验证补丁（本地与 Colab 共享同一份），修复 `ComfyUI-Index-TTS` 与 `ComfyUI-QwenTTS` 的导入和推理兼容问题；
- **修复依赖冲突**：清理原版 `requirements.txt` 里在 Windows/Py3.13 编不过或会降级宿主 PyTorch 的依赖（如 `pynini`、`descript-audiotools`），统一 `wetext` 中文文本规整回退；
- **补齐 ComfyTV 桥接能力**：新增 `TimbreAudioRouter` 音色智能路由节点（优先上游参考音频，未连则回退内置音色库）与双引擎 `speaking_speed` 语速卡点参数；
- **修复自定义节点加载顺序竞争**：`ComfyUI-Director-Studio` 启动同步预设工作流或升级精度命名后，若 `ComfyTV` 已被先加载，自动刷新其内存注册表，新环境首次启动无需重启两次。

### 3. 修复 Google Vertex AI / Gemini 实战调用坑
- **过滤 Thinking 草稿图**：修复思考模型同时吐出低清思考草稿图和正式图时误取草稿的问题，自动过滤 `thought` 分片并择优输出原生 2K / 4K 终稿；
- **多端点与接口自动容错**：自动在 `global`（Gemini 4 / Nano Banana / Omni）与 `us-central1`（Veo / Imagen）之间切换；Vertex Interactions API 不可用或被拒时自动回退 `generate_content`；对 429 / 499 / 503 瞬时抖动指数退避重试，长读超时不盲目重试卡死；报错信息自动脱敏打码密钥。

### 4. 修复 Colab 运行 ComfyUI + ComfyTV 的同步与崩溃顽疾
- **根治 Colab 同步失配与 Drive FUSE 丢文件 / 卡顿**：
  - 将 `ComfyTV` + `ComfyUI-Director-Studio` + `ComfyUI-Google-Enterprise` + `comfytv_patches/` + `setup_tts_suite.py` + 原生工作流统一打成单文件 `_enterprise_bundle.tar`，开机 0.3 秒 `git ls-remote` 比对 SHA——无更新 1 秒解压秒开，有更新自动拉取，断网自动回退云盘归档；
  - 将 `user/comfytv/data.db` 与 `user/comfytv/workflows` 放本地 NVMe 运行 + 后台定时 `sqlite3.backup()` 安全快照回写云盘，杜绝 Drive FUSE 锁死数据库与启动卡顿 20 秒。
- **根治 Colab L4 (53GB RAM) 切模型与视频 VAE 解码 OOM 崩盘**：
  - 启动器注入四重内存守护：按 RAM 档位收紧 Pinned 锁页上限、修复内存预算折半盲区、切换模型前主动回收闲置锁页缓存、视频 VAE 解码前后清场并消除流式分块多余的双倍拷贝；并修正 Colab 容器 `fast_storage` 误判。
- **修复 ComfyUI 误追未定型 master 分支与公网安全隐患**：
  - 统一采用 `git ls-remote --tags --refs` 锁定官方最新正式稳定版 tag（如 `v0.47.5`），移除旧版强行降级 `v0.47.0` 的隐患；
  - 在 `PromptServer` 入口内置一次性防盗刷门禁（`?comfy_key=` 自动种加密 Cookie，外人扫到隧道域名直接 401 拦截）。

---

## 四、快速上手与日常维护

### 1. Google Colab 一键使用（推荐）
1. 直接点击页面顶部 **Open in Colab** 徽章，或在 Colab 上传仓库根目录的 [`ComfyTV.ipynb`](ComfyTV.ipynb)；
2. *(如需 AI 拆镜/扩写或谷歌云端节点)* 在 Colab 左侧 **🔑 密钥（Secrets）** 填入 `GOOGLE_VERTEX_SA_JSON` 或 `GOOGLE_ENTERPRISE_API_KEY`；
3. **首次部署 / 升级 ComfyUI 本体**：运行 **【步骤 1】**；补充下载新模型运行 **【步骤 2】**；
4. **日常跑图**：直接只点 **【步骤 3】**（自动同步最新 GitHub 改动，优先打开 **线路 1 Cloudflare** 专属带密钥链接）；
5. **用完关机**：先停止【步骤 3】，再点 **【步骤 4】** 保存画布数据库并立即释放 GPU 停计费。

### 2. 本地 Windows 安装 / 另一台电脑同步
- **新机器覆盖安装**：将本仓库克隆至 ComfyUI 整合包根目录（使 `ComfyUI/custom_nodes/` 对齐），或打开 **`维护工具箱.bat`** 选择 `[5]` 首次绑定 GitHub 仓库；
- **配置谷歌密钥**：复制 `google_enterprise_config.example.json` 为 `google_enterprise_config.json` 并填入自己的凭证；
- **首次装齐配音套件**：打开 **`维护工具箱.bat`** 选择 `[4]` 安装或修复双引擎 TTS 配音套件（锁死本机 PyTorch / CUDA 版本，国内 ModelScope 满速下载权重，已拷贝文件自动秒跳过）。

### 3. 日常一键脚本速查

| 脚本 | 作用 |
| :--- | :--- |
| `双击上传同步到GitHub.bat` | 先合并远端（自动清理旧前端 chunk 并安全处理 `js/` 冲突），再提交推送本机改动（本地推完后，Colab 下次开机自动同步） |
| `双击从GitHub拉取更新.bat` | 另一台电脑一键同步最新插件、补丁、工作流与模型精度命名 |
| `维护工具箱.bat` | 统一低频维护菜单：`[1]` 更新 ComfyTV 原作者版本、`[2]` 升级 ComfyUI 官方本体、`[3]` 离线重新应用补丁开关、`[4]` 安装/修复 TTS 配音套件、`[5]` 新电脑首次绑定 GitHub |

> ⚠️ 请勿在 ComfyUI-Manager 里对 `ComfyTV`、`ComfyUI-Director-Studio`、`ComfyUI-Google-Enterprise` 点击「更新 / 重新安装」，以免覆盖本仓库的托管状态。

---

## 📄 开源协议与致谢
- 本仓库遵循 **MIT License** 开源。
- 核心画布架构基于 Terry Jia 开发的 [ComfyTV](https://github.com/jtydhr88/ComfyTV)（MIT License），双引擎配音节点基于 [ComfyUI-Index-TTS](https://github.com/chenpipi0807/ComfyUI-Index-TTS) 与 [ComfyUI-QwenTTS](https://github.com/1038lab/ComfyUI-QwenTTS)，特此致谢！
