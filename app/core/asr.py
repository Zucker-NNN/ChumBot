"""Optional local speech-to-text.

The default UX uses the browser's Web Speech API, which needs zero downloads.
For privacy / offline use, install the optional dependency::

    uv pip install faster-whisper

and set ``voice.stt: faster_whisper``.  The model is loaded lazily on the first
request so the app still starts instantly when ASR is not installed.
"""

from __future__ import annotations

import asyncio
import logging
import tempfile
from pathlib import Path

logger = logging.getLogger(__name__)


class ASRError(RuntimeError):
    pass


class ASREngine:
    def __init__(self, model_size: str = "small", enabled: bool = False) -> None:
        self.model_size = model_size
        self.enabled = enabled
        self._model = None
        self._lock = asyncio.Lock()

    @property
    def available(self) -> bool:
        if not self.enabled:
            return False
        try:
            import faster_whisper  # noqa: F401
        except Exception:
            return False
        return True

    async def _get_model(self):
        if self._model is not None:
            return self._model
        async with self._lock:
            if self._model is not None:
                return self._model
            try:
                from faster_whisper import WhisperModel
            except Exception as exc:  # noqa: BLE001
                raise ASRError(
                    "未安装 faster-whisper。请运行 `uv pip install faster-whisper`，"
                    "或将 voice.stt 改为 browser。"
                ) from exc
            logger.info("Loading faster-whisper model %s (CPU/int8)...", self.model_size)
            self._model = await asyncio.to_thread(
                WhisperModel,
                self.model_size,
                device="cpu",
                compute_type="int8",
            )
            return self._model

    async def transcribe(self, audio_bytes: bytes, suffix: str = ".webm") -> str:
        if not self.available:
            raise ASRError(
                "本地 ASR 未启用或未安装 faster-whisper。"
                "请设置 voice.stt: faster_whisper 并安装可选依赖。"
            )
        model = await self._get_model()
        tmp_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
                tmp.write(audio_bytes)
                tmp_path = Path(tmp.name)

            def run() -> str:
                segments, _info = model.transcribe(str(tmp_path), language=None, vad_filter=True)
                return "".join(segment.text for segment in segments).strip()

            return await asyncio.to_thread(run)
        finally:
            if tmp_path:
                try:
                    tmp_path.unlink()
                except OSError:
                    pass
