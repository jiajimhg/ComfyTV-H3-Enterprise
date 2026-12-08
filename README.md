# ComfyTV-H3-Enterprise（ComfyTV 深度定制版 × Google Enterprise × MiniMax H3 / Pika × 旗舰配音）

本项目基于开源画布插件 [ComfyTV](https://github.com/jtydhr88/ComfyTV)（MIT License）进行深度增强定制，专为 **本地 MiniMax H3 / Pika 6步视频工作流**、**Qwen3-TTS / IndexTTS-2.5 旗舰配音管线** 与 **Google Cloud Vertex AI / Gemini 企业级云端多模态模型** 协同创作打造。

---

## ✨ 核心增强特性

### 1. Google Enterprise 原生云端节点（`ComfyUI-Google-Enterprise`）
- **原生 4K / 2K 生图与多图融合**：支持 `gemini-nano-banana-2.1`、`gemini-3-pro-image`、`Imagen 4`，自动过滤 Thinking 中间草稿图，无损输出原生 `1K / 2K / 4K`（如 16:9 原生 4K `5504×3072`、21:9 宽银幕 `3168×1344`），支持 1～4 张参考图角色一致性融合。
- **云端音画同步视频生成**：支持 `Veo 3.1 / Veo 3.1 Fast` 与 `Gemini Omni 1.2 Flash`（`3～15s`、最高 `4K`、首帧驱动、首尾帧插值及多参考图）。
- **跨盘符自动寻址**：自动定位整合包根目录下的 `google_enterprise_config.json`，支持 Vertex AI 服务账号 JSON、`AQ.` 企业密钥与 `AIza` Gemini API Key。

### 2. 独立插件「导演工作台」（`ComfyUI-Director-Studio`，零编译、与 ComfyTV 源码彻底解耦）
- **顶栏单入口右侧非模态抽屉**（`🎬 导演工作台`）：点画布节点不关闭，支持拖边调整宽度，内置三大页签：**`✨ 提示词与AI扩写`**、**`🎬 导演拆镜台`**、**`⚙️ 外观与补丁`**。
- **🎬 导演拆镜台（全链路有声成片流水线）**：调用 `Gemini` 模型，输入一句话故事创意即可一键铺设并连好整套制片流水线，支持 **3 种配音连线模式**：
  1. **`🎙️ 捏音色 ➔ 配音+合成音轨`**（全引擎通用推荐）：自动铺设 `🎭 主角设定总卡` + `🎙️ Qwen3-TTS 角色声线总卡` ➔ `🖼️ 分镜首帧` + `🗣️ IndexTTS-2.5 逐镜情感卡点配音` ➔ `🎬 视频阶段` ➔ `🔊 合成音轨（混音叠加 / 纯净替换）` ➔ `🎞️ 全片拼接`。
  2. **`👄 捏音色 ➔ 直连R2V口型`**（R2V 专属）：将逐镜声纹台词直连入 `Hybrid / MiniMax H3 R2V` 的 `<Audio 1>` 参考槽，原生驱动角色口型与同步环境音。
  3. **`🔇 关闭独立TTS`**：仅生成画面分镜链，使用视频模型原生伴音。
- **🔗 音画节点一键出线连接**：选中画布任意视频或语音节点，即可一键自动复用/补建配音节点并连入「合成音轨（混音/替换）」或 R2V `<Audio 1>` 音频插槽，告别手拖连线。
- **✨ 提示词助手 & ⚡ AI 扩写 / 看图写词 / 看图写镜**：按图像 / 视频 / 语音严格分离模板库；视频扩写自动识别已连入的参考图 `<Picture N>` 与参考音频 `<Audio N>`，按所选工作流（Nano Banana / MiniMax H3 FL2VA & Ref2VA / Veo 3.1 / Omni 1.2 / Qwen3-TTS / IndexTTS-2.5）输出规范提示词并一键写入节点。
- **🏷️ 模型精度位数统一标注 & 跨机自动迁移**（`workflow_sync.py`）：随 ComfyUI 启动自动同步预置工作流，并安全升级 ComfyTV 内全部 31 项本地模型的下拉命名（统一标注 `[INT8 · 19.5G]`、`[FP8]`、`[NVFP4]`、`[FP16]`、`[BF16]`，仅更新原默认名，绝不覆盖手动自定义命名）。同时 `.gitignore` 自动隔离低显存单机专属的 `[INT4/W4A8 · 11.7G]` 预设与工作流，不干扰高显存主机同步。
- **☀️ 浅色模式外挂修复 & A+ 三档护眼字号**：不改 ComfyTV 源码即可修复浅色主题按钮与文字对比度，支持标准 / 舒适大 / 特大字号实时切换。

### 3. 本地旗舰影视配音套件（`Qwen3-TTS 1.7B [BF16]` + `IndexTTS-2.5`）
- 预置 **5 套语音阶段工作流**：涵盖 `Qwen3-TTS` 文字许愿凭空捏音色（Voice Design 1.7B）、3 秒跨语种声音克隆（Base 1.7B）、9 大内置音色与方言语气指令（CustomVoice 1.7B），以及 `IndexTTS-2.5` 影视级情绪解耦、无损语速卡点与 `<行|HANG2>` 多音字纠错。
- 提供跨机一键装齐脚本 **`双击安装或修复TTS配音套件.bat`**（`setup_tts_suite.py`）：自动补装两个 TTS 插件、锁版本配齐依赖并走阿里云 ModelScope 满速下载权重（若已拷贝模型目录则自动秒跳过）。

### 4. 可开关 ComfyTV 上游补丁引擎（`comfytv_patches/`）
- `ComfyTV` 回归原作者纯净上游基座（`upstream-comfytv` 分支跟踪 `jtydhr88/ComfyTV`），仅通过可开关补丁引擎按需写入两项保留能力：
  1. **`append_pool`**：单卡内置追加攒图 / 攒片池（`ImageStage` & `VideoStage` 最多 48 条，左右翻页、缩略图抽屉单删/清空、追加/覆盖切换）。
  2. **`adaptive_768p`**：`768P` 档位 + `Auto` 自适应比例（读取上游参考图比例）+ 视频默认开启伴音 + 预览框按媒体比例自动贴合。
- 两项开关均可在右侧抽屉「`⚙️ 外观与补丁`」或 `comfytv_patches/config.json` 中切换；全关时自动还原为 100% 纯净原版且免编译。

---

## 🚀 安装与配置说明

### 1. 全新安装或覆盖到现有 ComfyUI 整合包
将本仓库克隆或解压覆盖至你的 ComfyUI 整合包根目录（使 `ComfyUI/custom_nodes/ComfyTV`、`ComfyUI/custom_nodes/ComfyUI-Director-Studio` 与 `ComfyUI/custom_nodes/ComfyUI-Google-Enterprise` 对齐；前端 `js/` 已预编译打包，无需额外执行 `npm build`）：

```bash
git clone https://github.com/jiajimhg/ComfyTV-H3-Enterprise.git
```

确保 ComfyUI 所用 Python 环境已安装新版 Google GenAI SDK：
```bash
python -m pip install -U "google-genai>=3.5.0" google-auth httpx
```

### 2. 配置 Google API 凭证（仅保存在本地，已被 `.gitignore` 严格隔离）
1. 将根目录下的 [`google_enterprise_config.example.json`](google_enterprise_config.example.json) 复制一份并重命名为 **`google_enterprise_config.json`**。
2. 填入你的 Vertex AI 服务账号 JSON 路径（`service_account_json_path`）或 `api_key`（保存后无需重启即刻生效）。

### 3. 多台电脑一键同步、配音部署与上游更新
- **推送改动**：双击 **`双击上传同步到GitHub.bat`** 自动合并远端并提交推送（`.gitignore` 采用白名单机制，自动拦截密钥、数据库、大模型、输出媒体与单机低显存 W4A8 专属工作流）。
- **另一台电脑拉取**：双击 **`双击从GitHub拉取更新.bat`** 秒级同步最新插件、模板与模型精度命名（启动 ComfyUI 自动生效）。
- **补装/修复配音套件**：另一台电脑首次启用配音时双击 **`双击安装或修复TTS配音套件.bat`**。
- **追更原作者 ComfyTV**：双击 **`双击更新ComfyTV原作者版本.bat`** 自动拉取纯净原版并按开关重新写入补丁。
- **离线切换补丁开关**：双击 **`双击应用ComfyTV补丁开关.bat`** 重新按 `config.json` 写入补丁。
- **安全升级 ComfyUI 本体**：关闭 ComfyUI 后双击 **`双击升级ComfyUI本体.bat`** 同步官方核心与前端包（严格保护定制插件、模型与 CUDA PyTorch）。

---

## 📄 开源协议与致谢
- 本仓库代码遵循 **MIT License** 开源。
- 核心画布架构基于 Terry Jia 开发的 [ComfyTV](https://github.com/jtydhr88/ComfyTV)（MIT License），特此致谢！
