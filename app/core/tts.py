"""Speech synthesis with a Chinese-first fallback chain.

Why a chain?

* Edge-TTS gives the best Chinese voice but depends on Microsoft's endpoint.
* gTTS (Google Translate) is a useful fallback on networks where Bing is blocked.
* eSpeak-ng is fully offline; quality is robotic but it *does* speak Chinese
  (``cmn``), unlike an English system voice reading CJK as "Chinese letter".
* OpenAI-compatible TTS lets the user plug in a paid/self-hosted endpoint.
* Finally the browser can speak, but the frontend refuses to do so for CJK text
  when no Chinese system voice is installed (that is the bug that produced the
  "CHINESE LETTER" gibberish).

Every server-side provider returns ``(base64_audio, mime_type)`` or ``None``.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import io
import logging
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Protocol

from app.config import VoiceSettings
from app.utils.text import clean_for_tts

logger = logging.getLogger(__name__)


class TTSProvider(Protocol):
    name: str
    async def synthesize_base64(self, text: str) -> tuple[str, str] | None: ...


class TTSError(RuntimeError):
    pass


def _cache_key(prefix: str, text: str) -> str:
    return hashlib.sha256(f"{prefix}|{text}".encode("utf-8")).hexdigest()[:32]


class EdgeTTS:
    name = "edge"
    server_side = True

    def __init__(self, settings: VoiceSettings, cache_dir: Path) -> None:
        self.settings = settings
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._semaphore = asyncio.Semaphore(2)
        self._unavailable_until = 0.0

    def _key(self, text: str) -> str:
        return _cache_key(
            "|".join(
                [
                    self.name,
                    self.settings.edge_voice,
                    self.settings.rate,
                    self.settings.pitch,
                    self.settings.volume,
                ]
            ),
            text,
        )

    def _prune(self) -> None:
        limit = max(10, self.settings.cache_max_files)
        files = sorted(
            (p for p in self.cache_dir.glob("*.mp3") if p.is_file()),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        for stale in files[limit:]:
            try:
                stale.unlink()
            except OSError:
                pass

    async def synthesize_base64(self, text: str) -> tuple[str, str] | None:
        spoken = clean_for_tts(text)
        if not spoken:
            return None
        cache_path = self.cache_dir / f"{self._key(spoken)}.mp3"
        if cache_path.is_file() and cache_path.stat().st_size > 0:
            return base64.b64encode(cache_path.read_bytes()).decode("ascii"), "audio/mpeg"
        if time.time() < self._unavailable_until:
            return None

        try:
            import edge_tts
        except Exception as exc:  # noqa: BLE001
            logger.warning("edge-tts is not available: %s", exc)
            self._unavailable_until = time.time() + 300
            return None

        async with self._semaphore:
            if time.time() < self._unavailable_until:
                return None
            try:
                communicate = edge_tts.Communicate(
                    spoken,
                    self.settings.edge_voice,
                    rate=self.settings.rate,
                    pitch=self.settings.pitch,
                    volume=self.settings.volume,
                )
                chunks: list[bytes] = []

                async def collect() -> None:
                    async for chunk in communicate.stream():
                        if chunk.get("type") == "audio" and chunk.get("data"):
                            chunks.append(chunk["data"])

                await asyncio.wait_for(collect(), timeout=6.0)
                audio = b"".join(chunks)
                if not audio:
                    return None
                tmp = cache_path.with_suffix(".tmp")
                tmp.write_bytes(audio)
                tmp.replace(cache_path)
                self._prune()
                return base64.b64encode(audio).decode("ascii"), "audio/mpeg"
            except Exception as exc:  # noqa: BLE001
                logger.warning("Edge TTS failed (%s); trying next TTS provider.", exc)
                self._unavailable_until = time.time() + 300
                return None


class GTTS:
    """Google Translate TTS; no API key, but needs access to translate.google.com."""

    name = "gtts"
    server_side = True

    def __init__(self, settings: VoiceSettings) -> None:
        self.settings = settings
        self._unavailable_until = 0.0

    async def synthesize_base64(self, text: str) -> tuple[str, str] | None:
        spoken = clean_for_tts(text)
        if not spoken or time.time() < self._unavailable_until:
            return None
        try:
            from gtts import gTTS
        except Exception as exc:  # noqa: BLE001
            logger.warning("gTTS is not installed: %s", exc)
            self._unavailable_until = time.time() + 600
            return None

        def run() -> bytes:
            fp = io.BytesIO()
            gTTS(text=spoken, lang=self.settings.gtts_lang, slow=False).write_to_fp(fp)
            return fp.getvalue()

        try:
            audio = await asyncio.wait_for(asyncio.to_thread(run), timeout=6.0)
            if not audio:
                return None
            return base64.b64encode(audio).decode("ascii"), "audio/mpeg"
        except Exception as exc:  # noqa: BLE001
            logger.warning("gTTS failed (%s); trying next TTS provider.", exc)
            self._unavailable_until = time.time() + 300
            return None


class EspeakTTS:
    """Offline eSpeak-ng fallback.  Install with: sudo apt install espeak-ng."""

    name = "espeak"
    server_side = True

    def __init__(self, settings: VoiceSettings, root: Path | None = None) -> None:
        self.settings = settings
        candidates = [shutil.which("espeak-ng"), shutil.which("espeak")]
        if root:
            candidates.append(str(root / ".tools" / "espeak-ng" / "usr" / "bin" / "espeak-ng"))
        self.binary = next((c for c in candidates if c and Path(c).is_file()), None)

    @property
    def available(self) -> bool:
        return bool(self.binary)

    async def synthesize_base64(self, text: str) -> tuple[str, str] | None:
        spoken = clean_for_tts(text)
        if not spoken or not self.binary:
            return None
        tmp_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
                tmp_path = Path(tmp.name)
            cmd = [
                self.binary,
                "-v",
                self.settings.espeak_voice or "cmn",
                "-s",
                "165",
                "-w",
                str(tmp_path),
                spoken,
            ]
            proc = await asyncio.to_thread(
                subprocess.run, cmd, capture_output=True, timeout=15
            )
            if proc.returncode != 0 or not tmp_path.is_file():
                logger.warning("eSpeak failed: %s", proc.stderr.decode("utf-8", "replace")[:200])
                return None
            audio = tmp_path.read_bytes()
            if not audio:
                return None
            return base64.b64encode(audio).decode("ascii"), "audio/wav"
        except Exception as exc:  # noqa: BLE001
            logger.warning("eSpeak failed: %s", exc)
            return None
        finally:
            if tmp_path:
                try:
                    tmp_path.unlink()
                except OSError:
                    pass


class OpenAITTS:
    """OpenAI-compatible ``/audio/speech`` provider (OpenAI, SiliconFlow, ...)."""

    name = "openai"
    server_side = True

    def __init__(self, settings: VoiceSettings) -> None:
        self.settings = settings
        self.cfg = settings.openai
        self._client = None

    @property
    def available(self) -> bool:
        return bool(self.cfg.api_key)

    def _get_client(self):
        if self._client is None:
            from openai import AsyncOpenAI

            kwargs = {"api_key": self.cfg.api_key, "timeout": self.cfg.timeout}
            if self.cfg.base_url:
                kwargs["base_url"] = self.cfg.base_url
            self._client = AsyncOpenAI(**kwargs)
        return self._client

    async def synthesize_base64(self, text: str) -> tuple[str, str] | None:
        spoken = clean_for_tts(text)
        if not spoken or not self.available:
            return None
        try:
            client = self._get_client()
            response = await client.audio.speech.create(
                model=self.cfg.model,
                voice=self.cfg.voice,
                input=spoken,
                response_format="mp3",
            )
            content = getattr(response, "content", None)
            if content is None:
                read = getattr(response, "aread", None)
                if callable(read):
                    content = await read()
            if not content:
                return None
            if not isinstance(content, (bytes, bytearray)):
                content = bytes(content)
            return base64.b64encode(content).decode("ascii"), "audio/mpeg"
        except Exception as exc:  # noqa: BLE001
            logger.warning("OpenAI TTS failed (%s); trying next TTS provider.", exc)
            return None


class AutoTTS:
    """Try server providers in order, then let the browser handle the fallback."""

    server_side = True

    def __init__(self, providers: list[TTSProvider], cache_dir: Path, signature: str = "") -> None:
        self.providers = providers
        self.cache_dir = cache_dir
        self.signature = signature
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    @property
    def provider_names(self) -> list[str]:
        return [p.name for p in self.providers]

    async def synthesize_base64(self, text: str) -> tuple[str, str] | None:
        spoken = clean_for_tts(text)
        if not spoken:
            return None
        prefix = "+".join(self.provider_names) + "|" + self.signature
        key = _cache_key(prefix, spoken)
        for ext, mime in (("mp3", "audio/mpeg"), ("wav", "audio/wav")):
            path = self.cache_dir / f"{key}.{ext}"
            if path.is_file() and path.stat().st_size > 0:
                return base64.b64encode(path.read_bytes()).decode("ascii"), mime

        for provider in self.providers:
            try:
                result = await provider.synthesize_base64(spoken)
            except Exception as exc:  # noqa: BLE001
                logger.warning("TTS provider %s failed: %s", provider.name, exc)
                continue
            if result:
                b64, mime = result
                ext = "wav" if "wav" in mime else "mp3"
                try:
                    (self.cache_dir / f"{key}.{ext}").write_bytes(base64.b64decode(b64))
                except OSError:
                    pass
                return result
        return None


class NullTTS:
    """No server audio (``none``/``browser``); the frontend may speak."""

    server_side = False
    name = "none"

    async def synthesize_base64(self, text: str) -> tuple[str, str] | None:  # noqa: ARG002
        return None


class PiperTTS:
    """Local neural TTS using a downloaded Piper voice pack."""

    name = "piper"
    server_side = True

    def __init__(self, settings: VoiceSettings, root: Path) -> None:
        self.settings = settings
        self.root = root
        self._voice = None
        self._voice_path: tuple[Path, Path] | None = None
        self._lock = asyncio.Lock()
        self._available = self._find_voice() is not None

    def _find_voice(self) -> tuple[Path, Path] | None:
        base = self.root / "data" / "voice_packs" / "piper"
        if not base.is_dir():
            return None
        directory = base / self.settings.piper_voice if self.settings.piper_voice else None
        if directory is None:
            dirs = [p for p in base.iterdir() if p.is_dir()]
            dirs.sort(key=lambda p: (p.name != "zh_CN-huayan-medium", p.name))
            directory = dirs[0] if dirs else None
        if directory is None or not directory.is_dir():
            return None
        onnx = next((p for p in directory.iterdir() if p.suffix == ".onnx"), None)
        config = next((p for p in directory.iterdir() if p.name.endswith(".onnx.json")), None)
        if onnx and config:
            return onnx, config
        return None

    @property
    def available(self) -> bool:
        return self._available

    async def _load(self):
        if self._voice is not None:
            return self._voice
        async with self._lock:
            if self._voice is not None:
                return self._voice
            from piper import PiperVoice

            pair = self._find_voice()
            if not pair:
                raise RuntimeError("没有找到 Piper 语音包")
            self._voice_path = pair
            self._voice = await asyncio.to_thread(
                PiperVoice.load, str(pair[0]), str(pair[1])
            )
            return self._voice

    async def synthesize_base64(self, text: str) -> tuple[str, str] | None:
        import io
        import wave

        spoken = clean_for_tts(text)
        if not spoken or not self._available:
            return None
        try:
            voice = await self._load()
            from piper import SynthesisConfig

            def run() -> bytes:
                chunks = list(
                    voice.synthesize(
                        spoken,
                        SynthesisConfig(
                            length_scale=self.settings.piper_length_scale,
                            noise_scale=self.settings.piper_noise_scale,
                            noise_w_scale=self.settings.piper_noise_w_scale,
                            speaker_id=self.settings.piper_speaker or None,
                        ),
                    )
                )
                if not chunks:
                    return b""
                buffer = io.BytesIO()
                with wave.open(buffer, "wb") as wav:
                    wav.setnchannels(chunks[0].sample_channels)
                    wav.setsampwidth(chunks[0].sample_width)
                    wav.setframerate(chunks[0].sample_rate)
                    for chunk in chunks:
                        wav.writeframes(chunk.audio_int16_bytes)
                return buffer.getvalue()

            audio = await asyncio.to_thread(run)
            if not audio:
                return None
            return base64.b64encode(audio).decode("ascii"), "audio/wav"
        except Exception as exc:  # noqa: BLE001
            logger.warning("Piper TTS failed: %s", exc)
            return None


def build_tts(settings: VoiceSettings, cache_dir: Path):
    mode = settings.tts
    if mode in {"none", "browser"}:
        return NullTTS()
    root = cache_dir.parent.parent
    providers: list[TTSProvider] = []
    if mode in {"auto", "edge"}:
        providers.append(EdgeTTS(settings, cache_dir))
    if mode in {"auto", "piper"}:
        piper = PiperTTS(settings, root)
        if piper.available:
            providers.append(piper)
        if mode == "piper":
            # Local-first mode: fall back to other offline engines if the
            # selected pack is missing/corrupt, but never wait on Edge.
            providers.append(EspeakTTS(settings, root))
            providers.append(GTTS(settings))
    if mode == "auto":
        # eSpeak is fast and offline; gTTS is only reached if eSpeak fails.
        providers.append(EspeakTTS(settings, root))
        providers.append(GTTS(settings))
    elif mode == "gtts":
        providers.append(GTTS(settings))
    elif mode == "espeak":
        providers.append(EspeakTTS(settings, root))
    elif mode == "openai":
        providers.append(OpenAITTS(settings))
    if mode == "auto":
        openai_tts = OpenAITTS(settings)
        if openai_tts.available:
            providers.append(openai_tts)
    signature = "|".join(
        [
            settings.edge_voice,
            settings.rate,
            settings.pitch,
            settings.volume,
            settings.gtts_lang,
            settings.espeak_voice,
            settings.piper_voice,
            str(settings.piper_length_scale),
            settings.openai.model,
            settings.openai.voice,
        ]
    )
    return AutoTTS(providers, cache_dir, signature)
