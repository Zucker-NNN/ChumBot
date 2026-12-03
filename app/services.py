"""Session lifecycle and per-session runtime.

The manager owns shared engines (DB, memory, emotion, TTS, ASR) and builds a
single :class:`CompanionAgent` per session.  A session runtime serializes turns
and exposes cancellation for the "interrupt" button.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable

from app.config import Settings
from app.core.agent import CompanionAgent
from app.core.asr import ASREngine
from app.core.cards import CharacterCard, discover_cards, load_card
from app.core.emotion import EmotionEngine
from app.core.llm import LLMAdapter, LLMError
from app.core.lorebook import LorebookEngine
from app.core.memory import MemoryStore
from app.core.tts import build_tts
from app.core.voice_packs import VoicePackManager
from app.storage.db import Database

logger = logging.getLogger(__name__)

Emit = Callable[[dict[str, Any]], Awaitable[None]]


class BusyError(RuntimeError):
    pass


@dataclass
class SessionRuntime:
    session_id: str
    character: CharacterCard
    agent: CompanionAgent
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    task: asyncio.Task | None = None

    @property
    def busy(self) -> bool:
        return self.task is not None and not self.task.done()

    async def start_turn(self, user_text: str, emit: Emit) -> asyncio.Task:
        async def runner() -> None:
            try:
                await self.agent.respond(self.session_id, user_text, emit)
            except asyncio.CancelledError:
                try:
                    await emit({"type": "interrupted", "message": "已打断本轮回复。"})
                except Exception:
                    pass
                raise
            except LLMError as exc:
                logger.warning("LLM error: %s", exc)
                await emit({"type": "error", "message": str(exc)})
            except Exception as exc:  # noqa: BLE001
                logger.exception("Turn failed")
                await emit({"type": "error", "message": f"本轮回复失败：{exc}"})
            finally:
                self.task = None

        async with self.lock:
            if self.busy:
                raise BusyError("上一条回复还在进行中，请先点击打断或稍等。")
            self.task = asyncio.create_task(runner())
        return self.task

    async def interrupt(self) -> bool:
        if not self.busy or self.task is None:
            return False
        task = self.task
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        return True

    async def close(self) -> None:
        if self.task and not self.task.done():
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
        background = list(self.agent._background)  # noqa: SLF001 - intentional cleanup
        for task in background:
            task.cancel()
        if background:
            await asyncio.gather(*background, return_exceptions=True)


class SessionManager:
    def __init__(self, settings: Settings, db: Database) -> None:
        self.settings = settings
        self.db = db
        self.memory = MemoryStore(db)
        self.emotion = EmotionEngine(
            db,
            affection_start=settings.emotion.affection_start,
            trust_start=settings.emotion.trust_start,
            max_delta=settings.emotion.max_delta_per_turn,
            daily_decay=settings.emotion.daily_decay,
        )
        self.tts = build_tts(settings.voice, settings.audio_cache_dir)
        self.asr = ASREngine(enabled=settings.voice.stt == "faster_whisper")
        self.voice_packs = VoicePackManager(settings.root)
        self.cards: dict[str, CharacterCard] = {}
        self._runtimes: dict[str, SessionRuntime] = {}
        self._load_cards()
        self._seed_characters()

    # ------------------------------------------------------------------
    # cards
    # ------------------------------------------------------------------
    def _load_cards(self) -> None:
        cards = discover_cards(self.settings.characters_dir)
        active_path = self.settings.character_card_path
        if active_path.is_file() and active_path.stem not in {c.id for c in cards}:
            try:
                cards.append(load_card(active_path))
            except Exception as exc:  # noqa: BLE001
                logger.warning("Active character card could not be loaded: %s", exc)
        self.cards = {card.id: card for card in cards}

    def _seed_characters(self) -> None:
        for card in self.cards.values():
            vrm_url = self.vrm_url_for(card) or ""
            self.db.upsert_character(
                card.id,
                card.name,
                card.to_dict(),
                vrm_path=vrm_url,
                avatar=card.avatar,
            )

    def card(self, character_id: str | None = None) -> CharacterCard:
        if character_id and character_id in self.cards:
            return self.cards[character_id]
        active = self.settings.character.active
        if active in self.cards:
            return self.cards[active]
        if self.cards:
            return next(iter(self.cards.values()))
        raise KeyError("没有可用的角色卡，请把 ST V2/V3 JSON 或 PNG 放进 config/characters/")

    def list_characters(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for card in self.cards.values():
            out.append(
                {
                    "id": card.id,
                    "name": card.name,
                    "description": card.description,
                    "personality": card.personality,
                    "summary": card.summary(),
                    "tags": card.tags,
                    "avatar": card.avatar,
                    "vrm_url": self.vrm_url_for(card),
                    "source_path": card.source_path,
                    "greeting": card.greeting(self.settings.prompt.user_name),
                }
            )
        return out

    def vrm_url_for(self, card: CharacterCard) -> str | None:
        candidates: list[Path] = []
        if card.vrm:
            raw = Path(card.vrm)
            if raw.is_absolute():
                candidates.append(raw)
            elif len(raw.parts) == 1:
                # A bare filename is resolved under config/models/.
                candidates.append(self.settings.models_dir / raw)
            else:
                candidates.append(self.settings.root / raw)
        candidates.append(self.settings.character_vrm_path)
        for path in candidates:
            try:
                path = path.resolve()
            except OSError:
                continue
            if not path.is_file():
                continue
            try:
                rel = path.relative_to(self.settings.models_dir)
                return f"/models/{rel.as_posix()}"
            except ValueError:
                # The model must live under config/models/ to be served.
                logger.warning(
                    "VRM %s is outside %s and will not be served.",
                    path,
                    self.settings.models_dir,
                )
                return None
        return None

    def list_models(self) -> list[dict[str, str]]:
        models: list[dict[str, str]] = []
        for path in sorted(self.settings.models_dir.glob("*.vrm")):
            models.append(
                {
                    "name": path.stem,
                    "url": f"/models/{path.name}",
                    "path": f"config/models/{path.name}",
                }
            )
        return models

    # ------------------------------------------------------------------
    # sessions
    # ------------------------------------------------------------------
    def create_session(self, character_id: str | None = None) -> dict[str, Any]:
        if character_id and character_id not in self.cards:
            raise KeyError(f"角色卡不存在：{character_id}")
        card = self.card(character_id)
        session = self.db.create_session(card.id, title=card.name)
        greeting = card.greeting(self.settings.prompt.user_name)
        if greeting:
            self.db.add_message(session["id"], "assistant", greeting, emotion="neutral")
        self.emotion.load(session["id"])
        return session

    def get_or_create(
        self,
        session_id: str | None,
        character_id: str | None = None,
    ) -> dict[str, Any]:
        if session_id:
            session = self.db.get_session(session_id)
            if session:
                return session
        return self.create_session(character_id)

    def ensure_runtime(self, session_id: str) -> SessionRuntime:
        if session_id in self._runtimes:
            return self._runtimes[session_id]
        session = self.db.get_session(session_id)
        if not session:
            raise KeyError(f"session {session_id} not found")
        card = self.card(session["character_id"])
        lorebook = self._build_lorebook(card)
        agent = CompanionAgent(
            settings=self.settings,
            db=self.db,
            card=card,
            lorebook=lorebook,
            llm=LLMAdapter(self.settings.provider),
            tts=self.tts,
            emotion=self.emotion,
            memory=self.memory,
        )
        runtime = SessionRuntime(session_id=session_id, character=card, agent=agent)
        self._runtimes[session_id] = runtime
        return runtime

    def _build_lorebook(self, card: CharacterCard) -> LorebookEngine:
        engine = LorebookEngine.from_file(self.settings.lorebook_path)
        if card.character_book:
            engine.merge(LorebookEngine.from_data(card.character_book, name=f"{card.id}-embedded"))
        return engine

    def ready_payload(self, session_id: str) -> dict[str, Any]:
        session = self.db.get_session(session_id)
        if not session:
            raise KeyError(session_id)
        card = self.card(session["character_id"])
        runtime = self.ensure_runtime(session_id)
        history = self.db.get_messages(session_id, limit=100)
        return {
            "type": "ready",
            "session": session,
            "character": {
                "id": card.id,
                "name": card.name,
                "description": card.description,
                "personality": card.personality,
                "summary": card.summary(),
                "tags": card.tags,
                "vrm_url": self.vrm_url_for(card),
            },
            "characters": self.list_characters(),
            "state": self.emotion.public_state(session_id),
            "history": history,
            "config": self.settings.public_dict(),
            "models": self.list_models(),
            "runtime": {"busy": runtime.busy},
        }

    async def switch_character(self, character_id: str) -> dict[str, Any]:
        session = self.create_session(character_id)
        return self.ready_payload(session["id"])

    async def drop_runtime(self, session_id: str) -> None:
        runtime = self._runtimes.pop(session_id, None)
        if runtime:
            await runtime.close()

    async def close(self) -> None:
        for runtime in list(self._runtimes.values()):
            await runtime.close()
        self._runtimes.clear()


    async def apply_settings(self, settings: Settings) -> None:
        """Apply saved settings without restarting the process.

        Existing runtimes are closed; the next WebSocket session rebuilds its
        agent with the new LLM/TTS/prompt/lorebook configuration.
        """
        await self.close()
        self.settings = settings
        self.memory = MemoryStore(self.db)
        self.emotion = EmotionEngine(
            self.db,
            affection_start=settings.emotion.affection_start,
            trust_start=settings.emotion.trust_start,
            max_delta=settings.emotion.max_delta_per_turn,
            daily_decay=settings.emotion.daily_decay,
        )
        self.tts = build_tts(settings.voice, settings.audio_cache_dir)
        self.asr = ASREngine(enabled=settings.voice.stt == "faster_whisper")
        self.voice_packs = VoicePackManager(settings.root)
        self._load_cards()
        self._seed_characters()
        logger.info(
            "Settings applied | provider=%s model=%s tts=%s",
            settings.active_provider_name,
            settings.provider.model,
            list(self.tts.provider_names) if hasattr(self.tts, "provider_names") else settings.voice.tts,
        )
