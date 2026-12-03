# ChumBot

**Your All-Weather AI Companion & Chief Strategist.**

一个本地运行的 AI 伴侣：复古桌面、声音示波器、一条会随回复振动的波。
角色卡、世界书、长期记忆、好感度、语音和 DeepSeek/Ollama 全部内置，开箱即用。

![AI Companion](assets/retro-chat.png)

[![Platform](https://img.shields.io/badge/platform-Ubuntu%20%7C%20Debian%20%7C%20macOS-lightgrey.svg)](#-环境要求)
[![Node.js](https://img.shields.io/badge/Node.js-20+-green.svg)](https://nodejs.org)
[![Python](https://img.shields.io/badge/Python-3.10+-blue.svg)](https://www.python.org)
[![License](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

[✨ 特点](#-特点) · [🖥 截图](#-截图) · [🚀 快速开始](#-快速开始) · [⚙️ 配置](#️-配置) · [🔊 语音](#-语音) · [🧠 使用说明](#-使用说明) · [📁 目录结构](#-目录结构) · [💾 数据与备份](#-数据与备份) · [🔄 更新](#-更新) · [🔒 隐私与安全](#-隐私与安全) · [❓ 常见问题](#-常见问题)

---

## 简介

ChumBot 是一款专注于本地化体验与复古美学的桌面 AI 伴侣系统。
摒弃了高资源消耗的 3D/VRM 渲染，采用极简的复古UI与独特的 CRT 示波器波形交互，兼顾极致轻量与沉浸感。

系统内置完整的角色设定机制（兼容 SillyTavern 格式）、基于 SQLite FTS5 的长期记忆与对话上下文管理、可渐进演化的情感状态模型，并支持 DeepSeek、Ollama 等多种云端及本地 LLM 后端与多级语音合成引擎。

---

## ✨ 特点

- **复古界面**：菜单栏、白板窗口、条纹标题栏、纸面文档区、CRT 示波器。
- **一条会振动的波**：回复时波形随 TTS 音频包络振动；思考时轻微抖动，空闲时呼吸。
- **完整对话过程**：用户/角色、时间、流式文字、打断、系统提示都保留在对话记录里。
- **角色卡与世界观**：兼容 SillyTavern Character Card V2/V3（JSON/PNG/CHARX）和 World Info/Lorebook。
- **长期记忆**：SQLite 历史、FTS5 检索、滚动摘要、Token 预算。
- **情感状态**：好感度、信任、情绪、关系阶段；单轮夹紧，避免“三句话爱上你”。
- **多模型后端**：DeepSeek、Ollama、任意 OpenAI 兼容端点、离线 Mock。
- **多级语音**：Piper 本地神经语音（默认）、Edge-TTS、eSpeak、gTTS、OpenAI 兼容 TTS。
- **语音包管理**：界面内下载 20/60MB 的中文 Piper 语音包；失败/不可用时显示手动导入方式。
- **控制面板**：API、角色、语音、记忆/世界书、情感、端口都能在页面里改，无需编辑代码。
- **轻量**：无 3D/VRM/three.js；前端约 32KB JS，后端单进程 + 一个 SQLite 文件。

---

## 🖥 截图

| 桌面 | 对话 + 波形 | 控制面板 |
|---|---|---|
| ![桌面](assets/retro-ui.png) | ![对话](assets/retro-chat.png) | ![控制面板](assets/retro-settings.png) |

---

## 🚀 快速开始

### 环境要求

| 依赖 | 要求 |
|---|---|
| 系统 | Ubuntu 20.04+ / Debian 11+（macOS 也可，命令略有差异） |
| Node.js | **20+** |
| 磁盘 | 约 1.5GB（Python 环境 + ONNX + Piper 语音包） |
| 内存 | 建议 4GB+ |
| 浏览器 | Chrome / Edge（语音输入需要） |

> Python 由安装脚本通过 `uv` 安装到项目内，不修改系统 Python。

### 安装 + 启动

```bash
cd Full_version
./scripts/install.sh
./scripts/start.sh
```

打开 **http://127.0.0.1:8001**。

也可以直接运行 `./scripts/start.sh`：如果还没有安装，它会自动调用 `install.sh`。

### 首次使用

1. 点击左侧 **启用声音**（浏览器要求一次用户手势）。
2. 在右侧输入文字，或点击 ◉ 语音输入。
3. 回复时，左侧 CRT 中的波会振动，右侧显示完整对话。
4. 点击菜单栏或左侧 **控制面板** 配置 API、角色和语音。

---

## ⚙️ 配置

所有常用配置都在页面 **控制面板** 中，不需要改代码。

### 1. 模型后端

**控制面板 → 连接**：

| 后端 | 需要填写 |
|---|---|
| `mock` | 无（离线演示） |
| `deepseek` | Base URL、模型名、API Key |
| `ollama` | Base URL（默认 `http://127.0.0.1:11434/v1`）、模型名 |
| `openai_compatible` | Base URL、模型名、API Key |

- API Key 会写入 `.env`，不会明文写进 YAML；
- 保存后页面会自动刷新；
- 也可以手动编辑 `config/config.yaml` 和 `.env`。

### 2. 角色

**控制面板 → 角色**：

- 默认角色卡；
- 角色卡文件（`config/characters/*.json|png|charx`）；
- 用户称呼、用户人设、表达风格。

把角色卡放进 `config/characters/`，刷新控制面板即可出现。

### 3. 世界书

**控制面板 → 记忆 / 世界书**：

- 选择 `config/lorebooks/*.json`；
- 调整扫描深度、预算、递归层数；
- 角色卡内嵌的 `character_book` 会自动合并。

### 4. 记忆与情感

- 最近轮数、上下文 tokens、摘要间隔、FTS5 检索；
- 初始好感/信任、单轮最大变化、每日衰减。

数据保存在 `data/companion.db`（SQLite，单文件）。

---

## 🔊 语音

默认语音是 **Piper 中文女声 `zh_CN-huayan-medium`**，已随项目放在 `data/voice_packs/piper/`，不依赖 Edge 网络。

**控制面板 → 语音**：

- **Piper**：本地神经语音（推荐；已内置 medium）；
- **Edge-TTS**：在线神经音色，自然度最高，需要能访问 Bing；
- **eSpeak**：离线兜底，机械但稳定；
- **gTTS**：Google 翻译语音；
- **OpenAI 兼容 TTS**：填 `/audio/speech` 端点、模型、音色、Key；
- **浏览器**：系统语音（没有中文语音时会自动跳过，不会把汉字读成 “CHINESE LETTER”）。

### 语音包

**控制面板 → 语音 → 语音包管理**：

- 可下载：小华轻量 20MB、小华推荐 60MB、超文男声 60MB、小雅女声 60MB；
- 「使用此语音包」→「保存并应用」；
- 下载失败/不可下载：展开每个卡片的 **手动导入方式**，按里面的目录和 URL 放入：

```text
data/voice_packs/piper/<语音包 id>/
  model.onnx
  model.onnx.json
```

- 放好后点「刷新」即可识别。

### Edge 语速/音调

控制面板里可调 Edge 语速（-20% ~ +30%）、音调（-10Hz ~ +10Hz）；Piper 可调 `length_scale`（0.5–2.0）。

---

## 🧠 使用说明

- **发送**：Enter；换行：Shift+Enter；
- **语音输入**：点击 ◉，用 Chrome/Edge 的 Web Speech；
- **打断**：回复中点击「打断」，会停止语音/波形并保留已生成文本；
- **新对话**：左侧按钮，创建新会话；
- **切换角色**：左侧角色下拉，会创建新会话；
- **收起窗口**：标题栏左侧关闭盒，桌面图标可重新打开；
- **缩放窗口**：标题栏右侧缩放盒。

---

## 📁 目录结构

```text
Full_version/
├── app/                    # FastAPI 后端：角色卡/世界书/记忆/情感/TTS/设置
├── web/                    # 复古前端（Vite + TypeScript，无 3D）
│   ├── index.html
│   └── src/
│       ├── main.ts         # WebSocket 事件、窗口、交互
│       ├── retro-wave.ts   # CRT 振动波形
│       ├── chat/ui.ts      # 复古对话记录
│       ├── settings.ts     # 控制面板
│       └── audio/player.ts # 音频解码/包络
├── config/
│   ├── config.yaml         # 基础配置（端口 8001 / Piper medium）
│   ├── characters/         # 角色卡
│   └── lorebooks/          # 世界书
├── data/
│   ├── companion.db        # SQLite（首次启动自动创建）
│   ├── audio_cache/        # TTS 缓存
│   └── voice_packs/piper/  # Piper 语音包
├── scripts/
│   ├── install.sh          # 安装
│   ├── start.sh            # 启动
│   ├── uninstall.sh        # 卸载
│   └── install-espeak.sh   # 可选离线中文兜底
├── assets/                 # README 截图
├── README.md
├── LICENSE
└── requirements.txt
```

---

## 🗑 卸载

### 方式一：脚本（推荐）

```bash
cd Full_version
./scripts/uninstall.sh
```

会删除：

- `.venv`、`web/node_modules`、`web/dist`
- `.uv-cache`、`.pythons`、`.tools`
- `.env`、`config/config.local.yaml`
- `data/companion.db`、`data/audio_cache/*`

默认**保留**角色卡、世界书和语音包；如果连用户数据也要删除：

```bash
./scripts/uninstall.sh --purge
```

> 也可以直接 `rm -rf Full_version` 删除整个项目。

### 方式二：手动

```bash
# 停止：Ctrl+C
rm -rf .venv web/node_modules web/dist .uv-cache .pythons .tools
rm -f .env config/config.local.yaml data/companion.db
```

---

## 💾 数据与备份

| 内容 | 路径 |
|---|---|
| 对话/记忆/好感度 | `data/companion.db` |
| TTS 缓存 | `data/audio_cache/`（可删） |
| 角色卡/世界书 | `config/characters/`、`config/lorebooks/` |
| 语音包 | `data/voice_packs/piper/` |
| 用户覆盖配置 | `config/config.local.yaml`（控制面板生成） |
| API Key | `.env`（控制面板生成/更新） |

备份：

```bash
tar czf companion-backup-$(date +%F).tar.gz config data/companion.db data/voice_packs
```

迁移到新机器：复制 `Full_version/`，然后重新运行 `./scripts/install.sh`。

---

## 🔄 更新

1. 备份 `config/` 和 `data/companion.db`；
2. 用新版本覆盖 `app/`、`web/`、`scripts/`、`requirements.txt`；
3. 重新运行：

```bash
./scripts/install.sh
./scripts/start.sh
```

`config.local.yaml` 与数据库会保留。

---

## 🔒 隐私与安全

- 默认只监听 `127.0.0.1`，仅本机可访问；
- 对话、记忆、好感度全部存本地 SQLite；
- 只有 LLM/TTS 请求会发到你配置的服务商；
- Edge-TTS/gTTS 会把待朗读文本发到对应服务；
- 不要把 `.env`、`config/config.local.yaml`、`data/companion.db` 分享给他人；
- 如果要远程访问，请加 Nginx/Caddy + HTTPS + 鉴权，不要直接暴露端口。

---

## ❓ 常见问题

| 问题 | 处理 |
|---|---|
| **页面打不开 / 端口被占用？** | 1.1 默认端口是 `8001`。修改 `config/config.yaml` 的 `app.port`，或：<br>`./scripts/start.sh --port 8002` |
| **没有声音？** | 点击左侧「启用声音」；控制面板 → 语音 → 选 Piper/eSpeak；点「测试已保存语音」。 Edge 被网络拦截时会自动走 Piper/eSpeak。 |
| **听到 “CHINESE LETTER”？** | 这是浏览器用了英文系统语音。1.1 已禁止无中文语音时朗读；请选 Piper/eSpeak，或安装中文系统语音。 |
| **Ollama 连接失败？** | 运行 `ollama list` 和 `curl http://127.0.0.1:11434/v1/models`，确认模型名和控制面板里的 Base URL。 |
| **DeepSeek 401？** | 在控制面板重新填 Key，或检查 `.env` 的 `DEEPSEEK_API_KEY`。 |
| **语音包下载失败？** | 展开语音包卡片的「手动导入方式」，按直链下载后放入 `data/voice_packs/piper/<id>/`。 |
| **记忆/好感度会丢吗？** | 只要保留 `data/companion.db` 就不会；删除它等于重置所有对话。 |

---

## 📜 License & Credits

- 本项目代码：**MIT**，见 [LICENSE](LICENSE)。
- 流式语音/打断思路参考 **Open-LLM-VTuber**（MIT）。
- 本地语音：**Piper** / **eSpeak-ng**（GPL-3.0）。
- 在线语音：Edge-TTS / gTTS / OpenAI 兼容 TTS，分别遵循各服务条款。
- 内置示例语音包 `zh_CN-huayan-medium` 来自 rhasspy/piper-voices；使用前请确认其模型许可。
- 示例角色卡 `米莉` 为原创演示内容。
