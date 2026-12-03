# ChumBot

**Your All-Weather AI Companion & Chief Strategist.**

A locally running AI companion with a retro desktop interface, an audio-reactive oscilloscope, and a waveform that pulses with every response. Character cards, World Info, long-term memory, an affection system, voice support, and DeepSeek/Ollama integration are all built in and ready to use.

[简体中文](README_CH.md) | **English**

![AI Companion](assets/retro-chat.png)

[![Platform](https://img.shields.io/badge/platform-Ubuntu%20%7C%20Debian%20%7C%20macOS-lightgrey.svg)](#system-requirements)
[![Node.js](https://img.shields.io/badge/Node.js-20+-green.svg)](https://nodejs.org)
[![Python](https://img.shields.io/badge/Python-3.10+-blue.svg)](https://www.python.org)
[![License](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

[✨ Features](#features) · [🖥 Screenshots](#screenshots) · [🚀 Quick Start](#quick-start) · [⚙️ Configuration](#configuration) · [🔊 Voice](#voice) · [🧠 Usage Guide](#usage-guide) · [📁 Project Structure](#project-structure) · [🗑 Uninstallation](#uninstallation) · [💾 Data and Backups](#data-and-backups) · [🔄 Updating](#updating) · [🔒 Privacy and Security](#privacy-and-security) · [❓ FAQ](#faq) · [📜 License and Credits](#license-and-credits)

---

## Introduction

ChumBot is a desktop AI companion system focused on a local-first experience and retro aesthetics. Instead of resource-intensive 3D/VRM rendering, it uses a minimalist retro UI and distinctive CRT oscilloscope-style waveform interactions to deliver an immersive experience while remaining lightweight.

The system includes a complete character configuration mechanism (compatible with SillyTavern formats), long-term memory and conversation-context management powered by SQLite FTS5, and an emotional-state model that evolves over time. It also supports multiple cloud and local LLM backends, including DeepSeek and Ollama, as well as several tiers of text-to-speech (TTS) engines.

---

## Features

- **Retro interface**: Menu bar, whiteboard-style windows, striped title bars, paper-like document areas, and a CRT oscilloscope.
- **A living waveform**: The waveform responds to the TTS audio envelope while a reply is being spoken, jitters subtly while the model is thinking, and gently pulses when idle.
- **Complete conversation history**: User and character messages, timestamps, streamed text, interruptions, and system notices are all preserved in the conversation log.
- **Character cards and worldbuilding**: Compatible with SillyTavern Character Card V2/V3 (JSON/PNG/CHARX) and World Info/Lorebook.
- **Long-term memory**: SQLite conversation history, FTS5 retrieval, rolling summaries, and token budgeting.
- **Emotional state**: Affection, trust, mood, and relationship stage, with per-turn limits to prevent implausibly rapid changes.
- **Multiple model backends**: DeepSeek, Ollama, any OpenAI-compatible endpoint, and an offline Mock backend.
- **Multiple TTS engines**: Local Piper neural TTS (default), Edge-TTS, eSpeak, gTTS, and OpenAI-compatible TTS.
- **Voice-pack management**: Download 20 MB and 60 MB Chinese Piper voice packs from the UI. When a download fails or is unavailable, the UI provides manual import instructions.
- **Built-in control panel**: Configure API connections, characters, voice, memory, World Info, emotional settings, and ports in the UI—no source-code edits required.
- **Lightweight architecture**: No 3D, VRM, or three.js. The frontend uses approximately 32 KB of JavaScript; the backend runs as a single process and stores data in one SQLite file.

---

## Screenshots

| Desktop | Conversation and Waveform | Control Panel |
|---|---|---|
| ![Desktop](assets/retro-ui.png) | ![Conversation](assets/retro-chat.png) | ![Control Panel](assets/retro-settings.png) |

---

## Quick Start

### System Requirements

| Dependency | Requirement |
|---|---|
| Operating system | Ubuntu 20.04+ / Debian 11+ (macOS is also supported; commands may differ slightly) |
| Node.js | **20+** |
| Disk space | Approximately 1.5 GB (Python environment, ONNX, and Piper voice packs) |
| Memory | 4 GB+ recommended |
| Browser | Chrome / Edge (required for voice input) |

> Python is installed into the project directory by the installation script through `uv`; your system Python installation is not modified.

### Install and Launch

```bash
cd Full_version
./scripts/install.sh
./scripts/start.sh
```

Open **http://127.0.0.1:8001** in your browser.

You can also run `./scripts/start.sh` directly. If the project has not been installed yet, the script automatically invokes `install.sh`.

### First-Time Setup

1. Click **Enable Sound** on the left. (Browsers require an initial user interaction to enable audio.)
2. Enter text in the input field on the right, or click ◉ to use voice input.
3. While a response is being generated, the waveform in the CRT display on the left will move, and the full conversation will appear on the right.
4. Open the menu bar or click **Control Panel** on the left to configure the API, character, and voice settings.

---

## Configuration

All commonly used settings are available in the **Control Panel** in the UI. You do not need to edit the source code.

### 1. Model Backend

Go to **Control Panel → Connection**:

| Backend | Required settings |
|---|---|
| `mock` | None (offline demo mode) |
| `deepseek` | Base URL, model name, and API key |
| `ollama` | Base URL (default: `http://127.0.0.1:11434/v1`) and model name |
| `openai_compatible` | Base URL, model name, and API key |

- The API key is written to `.env`; it is not stored in plaintext in the YAML configuration file.
- The page refreshes automatically after you save the settings.
- You can also edit `config/config.yaml` and `.env` manually.

### 2. Characters

Go to **Control Panel → Character** to configure:

- The default character card;
- Character-card files in `config/characters/` (`.json`, `.png`, or `.charx`);
- The name used to address the user, the user's persona, and the response style.

Place character cards in `config/characters/`, then refresh the Control Panel to make them available.

### 3. World Info

Go to **Control Panel → Memory / World Info** to:

- Select a file from `config/lorebooks/*.json`;
- Adjust scan depth, token budget, and recursion depth.

A `character_book` embedded in a character card is merged automatically.

### 4. Memory and Emotional State

The following settings are configurable:

- Recent conversation turns, context-token limit, summary interval, and FTS5 retrieval;
- Initial affection/trust, maximum per-turn changes, and daily decay.

Data is stored in `data/companion.db` as a single SQLite database file.

---

## Voice

The default voice is the **Piper Chinese female voice `zh_CN-huayan-medium`**. It is bundled with the project in `data/voice_packs/piper/` and does not depend on Edge's network service.

Go to **Control Panel → Voice** to choose an engine:

- **Piper**: Local neural TTS (recommended; the medium voice pack is included).
- **Edge-TTS**: Online neural voices with the highest naturalness; requires access to Bing.
- **eSpeak**: Offline fallback; mechanical-sounding but reliable.
- **gTTS**: Google Translate text-to-speech.
- **OpenAI-compatible TTS**: Configure the `/audio/speech` endpoint, model, voice, and API key.
- **Browser**: Uses the system's built-in speech synthesis. If no Chinese voice is available, Chinese text is skipped automatically rather than being read aloud as “CHINESE LETTER.”

### Voice Packs

Go to **Control Panel → Voice → Voice Pack Manager**:

- Available packs: Xiaohua Lightweight (20 MB), Xiaohua Recommended (60 MB), Chaowen Male Voice (60 MB), and Xiaoya Female Voice (60 MB).
- Click **Use This Voice Pack**, then **Save and Apply**.
- If a pack cannot be downloaded, expand **Manual Import Instructions** on its card and follow the directory and URL details shown there. Place the files in the following structure:

```text
data/voice_packs/piper/<voice-pack-id>/
  model.onnx
  model.onnx.json
```

- After placing the files, click **Refresh** and the voice pack will be detected.

### Edge Speech Rate and Pitch

In the Control Panel, you can adjust the Edge speech rate (-20% to +30%) and pitch (-10 Hz to +10 Hz). For Piper, you can adjust `length_scale` (0.5–2.0).

---

## Usage Guide

- **Send a message**: Press Enter. To insert a line break, press Shift+Enter.
- **Voice input**: Click ◉ and speak. Voice input uses the Web Speech API in Chrome/Edge.
- **Interrupt a response**: Click **Interrupt** while a response is being generated. Audio playback and waveform activity will stop, while the text generated so far is retained.
- **Start a new conversation**: Click the button on the left to create a new session.
- **Switch characters**: Select a character from the dropdown on the left. Switching characters creates a new session.
- **Collapse a window**: Click the close control on the left side of the title bar. The desktop icon can be used to reopen the window.
- **Resize a window**: Click the zoom control on the right side of the title bar.

---

## Project Structure

```text
Full_version/
├── app/                    # FastAPI backend: character cards, World Info, memory, emotions, TTS, and settings
├── web/                    # Retro frontend (Vite + TypeScript, no 3D)
│   ├── index.html
│   └── src/
│       ├── main.ts         # WebSocket events, windows, and interactions
│       ├── retro-wave.ts   # CRT animated waveform
│       ├── chat/ui.ts      # Retro conversation log
│       ├── settings.ts     # Control Panel
│       └── audio/player.ts # Audio decoding and envelope processing
├── config/
│   ├── config.yaml         # Base configuration (port 8001 / Piper medium)
│   ├── characters/         # Character cards
│   └── lorebooks/          # World Info / Lorebooks
├── data/
│   ├── companion.db        # SQLite database (created automatically on first launch)
│   ├── audio_cache/        # TTS cache
│   └── voice_packs/piper/  # Piper voice packs
├── scripts/
│   ├── install.sh          # Installation
│   ├── start.sh            # Launch
│   ├── uninstall.sh        # Uninstallation
│   └── install-espeak.sh   # Optional offline Chinese fallback
├── assets/                 # README screenshots
├── README.md
├── LICENSE
└── requirements.txt
```

---

## Uninstallation

### Method 1: Use the Script (Recommended)

```bash
cd Full_version
./scripts/uninstall.sh
```

The script removes:

- `.venv`, `web/node_modules`, and `web/dist`;
- `.uv-cache`, `.pythons`, and `.tools`;
- `.env` and `config/config.local.yaml`;
- `data/companion.db` and the contents of `data/audio_cache/`.

Character cards, World Info files, and voice packs are **preserved by default**. To remove user data as well, run:

```bash
./scripts/uninstall.sh --purge
```

> You can also remove the entire project directory with `rm -rf Full_version`.

### Method 2: Manual Removal

```bash
# Stop the application with Ctrl+C
rm -rf .venv web/node_modules web/dist .uv-cache .pythons .tools
rm -f .env config/config.local.yaml data/companion.db
```

---

## Data and Backups

| Data | Path |
|---|---|
| Conversations, memory, and affection | `data/companion.db` |
| TTS cache | `data/audio_cache/` (can be deleted) |
| Character cards and World Info | `config/characters/`, `config/lorebooks/` |
| Voice packs | `data/voice_packs/piper/` |
| User override configuration | `config/config.local.yaml` (generated by the Control Panel) |
| API key | `.env` (created/updated by the Control Panel) |

To create a backup:

```bash
tar czf companion-backup-$(date +%F).tar.gz config data/companion.db data/voice_packs
```

To migrate to a new machine, copy the `Full_version/` directory and run `./scripts/install.sh` again.

---

## Updating

1. Back up `config/` and `data/companion.db`.
2. Replace `app/`, `web/`, `scripts/`, and `requirements.txt` with the files from the new version.
3. Run the following commands again:

```bash
./scripts/install.sh
./scripts/start.sh
```

`config.local.yaml` and the database will be preserved.

---

## Privacy and Security

- By default, the application listens only on `127.0.0.1` and is accessible only from the local machine.
- Conversations, memories, and affection data are stored locally in SQLite.
- Only LLM and TTS requests are sent to the service providers you configure.
- Edge-TTS and gTTS send the text to be spoken to their respective services.
- Do not share `.env`, `config/config.local.yaml`, or `data/companion.db` with others.
- For remote access, use Nginx/Caddy with HTTPS and authentication. Do not expose the application port directly to the internet.

---

## FAQ

| Question | Solution |
|---|---|
| **The page will not load / the port is already in use.** | The default port in version 1.1 is `8001`. Change `app.port` in `config/config.yaml`, or run `./scripts/start.sh --port 8002`. |
| **There is no sound.** | Click **Enable Sound** on the left. Then go to **Control Panel → Voice**, select Piper/eSpeak, and click **Test Saved Voice**. If Edge is blocked by the network, the application automatically falls back to Piper/eSpeak. |
| **The voice says “CHINESE LETTER.”** | This happens when the browser uses an English system voice. Version 1.1 prevents speech synthesis when no Chinese voice is available. Select Piper/eSpeak or install a Chinese system voice. |
| **Ollama cannot connect.** | Run `ollama list` and `curl http://127.0.0.1:11434/v1/models` to verify the model name and the Base URL in the Control Panel. |
| **DeepSeek returns 401.** | Re-enter the API key in the Control Panel, or check `DEEPSEEK_API_KEY` in `.env`. |
| **A voice pack download fails.** | Expand **Manual Import Instructions** on the voice-pack card, download the file from the provided direct URL, and place it in `data/voice_packs/piper/<id>/`. |
| **Will memory or affection data be lost?** | As long as `data/companion.db` is preserved, the data will remain. Deleting this file resets all conversations. |

---

## License and Credits

- The code in this project is licensed under the **MIT License**. See [LICENSE](LICENSE).
- The streaming voice and interruption approach was inspired by **Open-LLM-VTuber** (MIT).
- Local voice engines: **Piper** / **eSpeak-ng** (GPL-3.0).
- Online voice services: Edge-TTS, gTTS, and OpenAI-compatible TTS are each subject to their respective service terms.
- The bundled sample voice pack `zh_CN-huayan-medium` comes from `rhasspy/piper-voices`. Please verify the model's license before use.
- The sample character card **Millie (米莉)** is original demonstration content.
