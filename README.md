# ComfyTV-H3-Enterprise（ComfyTV 深度定制版 × Google Enterprise × MiniMax H3 / Pika）

本项目基于开源画布插件 [ComfyTV](https://github.com/jtydhr88/ComfyTV)（MIT License）进行深度增强定制，专为 **本地 MiniMax H3 / Pika 6步视频工作流** 与 **Google Cloud Vertex AI / Gemini 企业级云端多模态模型** 协同创作打造。

---

## ✨ 核心增强特性

1. **Google Enterprise 原生云端节点（`ComfyUI-Google-Enterprise`）**
   - **原生 4K / 2K 生图与多图融合**：支持 `gemini-nano-banana-2.1`、`gemini-3-pro-image`、`Imagen 4`，自动过滤 Thinking 中间草稿图，无损输出原生 `1K / 2K / 4K`（如 16:9 原生 4K `5504×3072`、21:9 宽银幕 `3168×1344`），支持 1～4 张参考图角色一致性融合。
   - **云端音画同步视频生成**：支持 `Veo 3.1 / Veo 3.1 Fast` 与 `Gemini Omni 1.2 Flash`（`3～15s`、最高 `4K`、首帧驱动、首尾帧插值及多参考图）。
   - **跨盘符自动寻址**：自动定位整合包根目录下的 `google_enterprise_config.json`，支持 Vertex AI 服务账号 JSON、`AQ.` 企业密钥与 `AIza` Gemini API Key。

2. **独立插件「导演工作台」（`ComfyUI-Director-Studio`，零编译、与 ComfyTV 源码彻底解耦）**
   - **顶栏单入口右侧非模态抽屉**（`🎬 导演工作台`）：点画布节点不关闭，支持拖边调整宽度，取消底部悬浮条。
   - **🎬 导演拆镜台**：调用 `Gemini` 模型，输入一句话故事创意即可一键铺设「主角一致性设定总卡 → 分镜首帧 → 音画同步视频 → 全片合成」完整画布流水线。
   - **✨ 中文提示词助手 & ⚡ AI 扩写 / 看图写词 / 看图写镜**：覆盖图像、视频与 **语音（Qwen3-TTS / IndexTTS-2.5 音色/情绪/克隆填法与预设）**，一键同步写入选中节点。
   - **☀️ ComfyTV 浅色模式外挂修复 & A+ 三档护眼字号**：不改 ComfyTV 源码即可彻底修复浅色主题按钮与文字对比度，支持标准 / 舒适大 / 特大字号实时切换，并随 ComfyUI 启动自动同步内置自定义工作流预设。

3. **可开关 ComfyTV 上游补丁引擎（`comfytv_patches/`）**
   - `ComfyTV` 回归原作者纯净上游基座（`upstream-comfytv` 分支跟踪 `jtydhr88/ComfyTV`），仅通过可开关补丁引擎按需写入两项保留能力：
     1. **`append_pool`**：单卡内置追加攒图 / 攒片池（`ImageStage` & `VideoStage` 最多 48 条，左右翻页、缩略图抽屉单删/清空、追加/覆盖切换）。
     2. **`adaptive_768p`**：`768P` 档位 + `Auto` 自适应比例（读取上游参考图比例）+ 视频默认开启伴音 + 预览框按媒体比例自动贴合。
   - 两项开关均可在右侧抽屉「⚙️ 外观与补丁」或 `comfytv_patches/config.json` 中切换；全关时自动还原为 100% 纯净原版且免编译。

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

### 3. 多台电脑一键同步与上游更新
- 修改代码或模板后：双击 **`双击上传同步到GitHub.bat`** 自动提交推送（同时同步 `main` 与 `upstream-comfytv`；`.gitignore` 采用白名单机制，自动拦截一切密钥、本地数据库、大模型与输出图片）。
- 另一台电脑同步最新改动：双击 **`双击从GitHub拉取更新.bat`** 秒级拉取覆盖（不会冲掉本机密钥与个人数据）。
- 追更原作者 ComfyTV：双击 **`双击更新ComfyTV原作者版本.bat`** 自动拉取纯净原版并按开关重新写入补丁。
- 离线切换补丁开关：在抽屉切换开关后双击 **`双击应用ComfyTV补丁开关.bat`** 即可重新应用。

---

## 📄 开源协议与致谢
- 本仓库代码遵循 **MIT License** 开源。
- 核心画布架构基于 Terry Jia 开发的 [ComfyTV](https://github.com/jtydhr88/ComfyTV)（MIT License），特此致谢！
