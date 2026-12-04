# ComfyTV-H3-Enterprise（ComfyTV 深度定制版 × Google Enterprise × MiniMax H3 / Pika）

本项目基于开源画布插件 [ComfyTV](https://github.com/jtydhr88/ComfyTV)（MIT License）进行深度增强定制，专为 **本地 MiniMax H3 / Pika 6步视频工作流** 与 **Google Cloud Vertex AI / Gemini 企业级云端多模态模型** 协同创作打造。

---

## ✨ 核心增强特性

1. **Google Enterprise 原生云端节点（`ComfyUI-Google-Enterprise`）**
   - **原生 4K / 2K 生图与多图融合**：支持 `gemini-nano-banana-2.1`、`gemini-3-pro-image`、`Imagen 4`，自动过滤 Thinking 中间草稿图，无损输出原生 `1K / 2K / 4K`（如 16:9 原生 4K `5504×3072`、21:9 宽银幕 `3168×1344`），支持 1～4 张参考图角色一致性融合。
   - **云端音画同步视频生成**：支持 `Veo 3.1 / Veo 3.1 Fast` 与 `Gemini Omni 1.2 Flash`（`3～15s`、最高 `4K`、首帧驱动、首尾帧插值及多参考图）。
   - **跨盘符自动寻址**：自动定位整合包根目录下的 `google_enterprise_config.json`，支持 Vertex AI 服务账号 JSON、`AQ.` 企业密钥与 `AIza` Gemini API Key。

2. **AI 导演拆镜台 & 图视分离提示词助手**
   - **🎬 导演拆镜台**：调用 `Gemini 4` 系列模型，输入一句话故事创意即可一键铺设「主角一致性设定总卡 → 分镜首帧 → 音画同步视频 → 全片合成」完整画布流水线。
   - **⚡ AI 扩写 / 看图写词 / 看图写镜**：根据当前卡片类型与所选工作流（Nano Banana / MiniMax H3 / Veo 3.1 / Omni 1.2）及已连入的参考图自动推演专业提示词。
   - **A+ 三档护眼字号**：支持标准 / 舒适大 / 特大护眼字号实时切换，完整适配深浅色主题。

3. **画布交互与资产管理升级**
   - **生图卡片自动追加攒图池**：`图像阶段 · 生成` 默认开启跨轮「追加攒图」，多次点击生成不会覆盖旧图，右上角 `↗ 1/N` 抽屉支持单张 `×` 删除、一键清空及「追加攒图 / 单轮覆盖」切换。
   - **全节点媒体比例自适应**：生图、改图、生视频、选择器以及「从资产加载图片/视频」卡片均按真实宽高比自动贴合预览框，消除棋盘格留白、面板挤压遮挡与拖拽缩放卡顿。
   - **预置 12+ 套即用工作流**：内置 Google Enterprise 云端生图/改图/生视频模板与本地 MiniMax H3 / Pika 6步 / Hybrid b30-49 高画质视频模板（详见 [使用说明_必读.md](使用说明_必读.md)）。

---

## 🚀 安装与配置说明

### 1. 全新安装或覆盖到现有 ComfyUI 整合包
将本仓库克隆或解压覆盖至你的 ComfyUI 整合包根目录（使 `ComfyUI/custom_nodes/ComfyTV` 与 `ComfyUI/custom_nodes/ComfyUI-Google-Enterprise` 对齐；前端 `js/` 已预编译打包，无需额外执行 `npm build`）：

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

### 3. 多台电脑一键同步
- 修改代码或模板后：双击 **`双击上传同步到GitHub.bat`** 自动提交推送（`.gitignore` 采用白名单机制，自动拦截一切密钥、本地数据库、大模型与输出图片）。
- 另一台电脑同步最新改动：双击 **`双击从GitHub拉取更新.bat`** 秒级拉取覆盖（不会冲掉本机密钥与个人数据）。

---

## 📄 开源协议与致谢
- 本仓库代码遵循 **MIT License** 开源。
- 核心画布架构基于 Terry Jia 开发的 [ComfyTV](https://github.com/jtydhr88/ComfyTV)（MIT License），特此致谢！
