"""Downloadable Piper voice packs + manual import instructions.

Piper is a small local neural TTS (ONNX).  Voice packs are ~20–63 MB and live in
``data/voice_packs/piper/<id>/``.  The built-in catalogue uses the public
rhasspy/piper-voices repository; the first URL is the Hugging Face mirror that
is usually reachable from mainland China, the second is the canonical URL.

Nothing here is required for the app to start: eSpeak/Edge/browser still work.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

logger = logging.getLogger(__name__)

PIPER_BASE = "data/voice_packs/piper"
HF = "https://hf-mirror.com/rhasspy/piper-voices/resolve/main"
HF_DIRECT = "https://huggingface.co/rhasspy/piper-voices/resolve/main"


@dataclass
class VoicePack:
    id: str
    name: str
    engine: str
    language: str
    quality: str
    size_mb: int
    description: str
    license: str
    downloadable: bool = True
    files: list[tuple[str, str, str]] = field(default_factory=list)  # filename, path, md5
    manual: str = ""
    recommended: bool = False

    @property
    def directory(self) -> str:
        return f"{PIPER_BASE}/{self.id}"


def _piper_pack(
    pack_id: str,
    name: str,
    language: str,
    quality: str,
    size_mb: int,
    description: str,
    path_prefix: str,
    md5_onnx: str,
    md5_json: str,
    recommended: bool = False,
) -> VoicePack:
    stem = path_prefix.rsplit("/", 1)[-1]
    urls = [
        f"{HF}/{path_prefix}.onnx",
        f"{HF_DIRECT}/{path_prefix}.onnx",
        f"{HF}/{path_prefix}.onnx.json",
        f"{HF_DIRECT}/{path_prefix}.onnx.json",
    ]
    manual = (
        f"手动导入：下载以下两个文件，放到 `{PIPER_BASE}/{pack_id}/`，"
        f"重命名为 `model.onnx` 和 `model.onnx.json`，然后在设置里点「刷新语音包」。\n"
        f"模型：{urls[0]}\n配置：{urls[2]}\n"
        "如果镜像不可用，把域名换成 huggingface.co 或使用你自己的代理。"
    )
    return VoicePack(
        id=pack_id,
        name=name,
        engine="piper",
        language=language,
        quality=quality,
        size_mb=size_mb,
        description=description,
        license="Piper voice model license (see MODEL_CARD in the repository)",
        files=[
            ("model.onnx", f"{path_prefix}.onnx", md5_onnx),
            ("model.onnx.json", f"{path_prefix}.onnx.json", md5_json),
        ],
        manual=manual,
        recommended=recommended,
    )


CATALOG: list[VoicePack] = [
    _piper_pack(
        "zh_CN-huayan-x_low",
        "小华 · 轻量（中文）",
        "zh-CN",
        "x_low",
        20,
        "下载快、占用小、推理最快；音质一般，适合低配机器先体验。",
        "zh/zh_CN/huayan/x_low/zh_CN-huayan-x_low",
        "2b96570db6becd09814a608c8d14a64f",
        "39efce50e05f04893ae656f9008698f7",
    ),
    _piper_pack(
        "zh_CN-huayan-medium",
        "小华 · 推荐（中文女声）",
        "zh-CN",
        "medium",
        60,
        "Piper 中文女声，自然度明显优于 eSpeak；CPU 实时，推荐 4GB+ 内存。",
        "zh/zh_CN/huayan/medium/zh_CN-huayan-medium",
        "40cdb7930ff91b81574d5f0489e076ea",
        "1fda3ec1d0d3a5a74064397ea8fe0af0",
        recommended=True,
    ),
    _piper_pack(
        "zh_CN-chaowen-medium",
        "超文 · 中文男声",
        "zh-CN",
        "medium",
        60,
        "Piper 中文男声，音色偏低沉，适合男性/中性角色。",
        "zh/zh_CN/chaowen/medium/zh_CN-chaowen-medium",
        "4965c46e983653811bef0253026ff45a",
        "f2598f030cbb8b27549a2e9aaa4daeb5",
    ),
    _piper_pack(
        "zh_CN-xiao_ya-medium",
        "小雅 · 中文女声",
        "zh-CN",
        "medium",
        60,
        "Piper 中文女声变体，语气更轻快，适合日常陪伴角色。",
        "zh/zh_CN/xiao_ya/medium/zh_CN-xiao_ya-medium",
        "b1cece47c5d601a8f6b63b8da82b484a",
        "6018be9c632a62548fea129a42a4610a",
    ),
]


BUILTIN_PACKS = [
    VoicePack(
        id="edge-neural",
        name="Edge-TTS 神经音色（在线）",
        engine="edge",
        language="zh-CN",
        quality="neural",
        size_mb=0,
        description="微软神经语音，自然度最高；需要能访问 speech.platform.bing.com。",
        license="Microsoft Edge TTS terms",
        downloadable=False,
        manual="无需下载：设置 → 语音 → Edge-TTS，选择「晓晓/晓伊/云希/云健」等音色。若超时，说明网络无法访问 Bing，请改用 Piper/eSpeak/OpenAI TTS。",
        recommended=True,
    ),
    VoicePack(
        id="espeak-offline",
        name="eSpeak-ng（离线兜底）",
        engine="espeak",
        language="zh-CN",
        quality="robotic",
        size_mb=0,
        description="已内置/可 apt 安装；机械但稳定，任何网络都能中文朗读。",
        license="GPL-3.0 (eSpeak-ng)",
        downloadable=False,
        manual="安装：`sudo apt install espeak-ng`；设置 → 语音 → eSpeak，音色选「普通话 cmn」。",
    ),
    VoicePack(
        id="openai-compatible",
        name="OpenAI 兼容 TTS（在线）",
        engine="openai",
        language="任意",
        quality="neural",
        size_mb=0,
        description="支持 OpenAI / SiliconFlow / Fish Audio 等 /audio/speech 端点，自然度取决于服务商。",
        license="服务商条款",
        downloadable=False,
        manual="设置 → 语音 → 展开「OpenAI 兼容 TTS」，填 Base URL、模型、音色、API Key；保存后用「测试已保存语音」。",
    ),
    VoicePack(
        id="melo-zh-manual",
        name="MeloTTS 中文（高级，需手动集成）",
        engine="melo",
        language="中文/英文",
        quality="high",
        size_mb=0,
        description="音质更自然，但依赖 PyTorch，未内置到当前轻量版本。",
        license="MIT (MeloTTS)",
        downloadable=False,
        manual="手动方案：另建 Python 环境 `pip install melo-tts`，启动一个兼容 `/audio/speech` 的本地服务，然后在设置里选「OpenAI 兼容 TTS」填该服务地址；或将 MeloTTS 包装成 piper 风格 WAV 接口后扩展 app/core/tts.py。",
    ),
]


class VoicePackManager:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.base = root / PIPER_BASE
        self.base.mkdir(parents=True, exist_ok=True)
        self._jobs: dict[str, dict[str, Any]] = {}

    # ------------------------------------------------------------------
    # listing
    # ------------------------------------------------------------------
    def _installed(self, pack: VoicePack) -> bool:
        directory = self.root / pack.directory
        if not directory.is_dir():
            return False
        return any(p.suffix == ".onnx" for p in directory.iterdir()) and any(
            p.name.endswith(".onnx.json") for p in directory.iterdir()
        )

    def list(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for pack in [*CATALOG, *BUILTIN_PACKS]:
            installed = self._installed(pack)
            job = self._jobs.get(pack.id, {})
            out.append(
                {
                    "id": pack.id,
                    "name": pack.name,
                    "engine": pack.engine,
                    "language": pack.language,
                    "quality": pack.quality,
                    "size_mb": pack.size_mb,
                    "description": pack.description,
                    "license": pack.license,
                    "downloadable": pack.downloadable,
                    "recommended": pack.recommended,
                    "installed": installed,
                    "directory": pack.directory,
                    "manual": pack.manual,
                    "status": job.get("status", "idle"),
                    "progress": job.get("progress", 0),
                    "message": job.get("message", ""),
                }
            )
        return out

    def installed_piper_voices(self) -> list[str]:
        if not self.base.is_dir():
            return []
        return sorted(p.name for p in self.base.iterdir() if p.is_dir() and self._has_model(p))

    @staticmethod
    def _has_model(directory: Path) -> bool:
        return any(p.suffix == ".onnx" for p in directory.iterdir()) and any(
            p.name.endswith(".onnx.json") for p in directory.iterdir()
        )

    def resolve_model(self, voice_id: str | None) -> tuple[Path, Path] | None:
        if voice_id:
            directory = self.base / voice_id
        else:
            installed = self.installed_piper_voices()
            if not installed:
                return None
            directory = self.base / installed[0]
        if not directory.is_dir():
            return None
        onnx = next((p for p in directory.iterdir() if p.suffix == ".onnx"), None)
        config = next((p for p in directory.iterdir() if p.name.endswith(".onnx.json")), None)
        if onnx and config:
            return onnx, config
        return None

    # ------------------------------------------------------------------
    # install
    # ------------------------------------------------------------------
    def start_install(self, pack_id: str) -> dict[str, Any]:
        pack = next((p for p in CATALOG if p.id == pack_id), None)
        if not pack:
            raise KeyError("语音包不存在")
        current = self._jobs.get(pack_id)
        if current and current.get("status") == "downloading":
            return {"started": False, "status": current}
        self._jobs[pack_id] = {
            "status": "downloading",
            "progress": 0,
            "message": "准备下载…",
        }
        asyncio.create_task(self._download(pack))
        return {"started": True, "status": self._jobs[pack_id]}

    async def _download(self, pack: VoicePack) -> None:
        directory = self.root / pack.directory
        directory.mkdir(parents=True, exist_ok=True)
        total_size = max(pack.size_mb * 1024 * 1024, 1)
        downloaded = 0
        try:
            async with httpx.AsyncClient(
                follow_redirects=True, timeout=httpx.Timeout(30, read=300)
            ) as client:
                for target_name, remote_path, md5 in pack.files:
                    target = directory / target_name
                    part = target.with_suffix(target.suffix + ".part")
                    ok = False
                    last_error = ""
                    for base in (HF, HF_DIRECT):
                        url = f"{base}/{remote_path}"
                        try:
                            async with client.stream("GET", url) as response:
                                response.raise_for_status()
                                part.write_bytes(b"")
                                with part.open("ab") as fh:
                                    async for chunk in response.aiter_bytes(1024 * 1024):
                                        fh.write(chunk)
                                        downloaded += len(chunk)
                                        self._jobs[pack.id]["progress"] = min(
                                            95, int(downloaded / total_size * 100)
                                        )
                                        self._jobs[pack.id]["message"] = (
                                            f"下载 {target_name}… {self._jobs[pack.id]['progress']}%"
                                        )
                            part.replace(target)
                            ok = True
                            break
                        except Exception as exc:  # noqa: BLE001
                            last_error = str(exc)
                            logger.warning("Voice pack download failed %s: %s", url, exc)
                            part.unlink(missing_ok=True)
                    if not ok:
                        raise RuntimeError(last_error or "下载失败")
                    if md5:
                        digest = hashlib.md5(target.read_bytes()).hexdigest()
                        if digest != md5:
                            target.unlink(missing_ok=True)
                            raise RuntimeError(f"MD5 校验失败：{target_name}")
            self._jobs[pack.id] = {
                "status": "installed",
                "progress": 100,
                "message": "已安装，请在下方选择该语音包。",
            }
        except Exception as exc:  # noqa: BLE001
            self._jobs[pack.id] = {
                "status": "error",
                "progress": 0,
                "message": f"下载失败：{exc}。可展开手动导入方式。",
            }
            logger.warning("Voice pack %s install failed: %s", pack.id, exc)

    def status(self, pack_id: str) -> dict[str, Any]:
        return self._jobs.get(pack_id, {"status": "idle", "progress": 0, "message": ""})
