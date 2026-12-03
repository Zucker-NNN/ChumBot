"""CompanionAgent: one dialogue turn, end to end.

Flow: memory + lorebook retrieval -> prompt assembly -> streaming LLM ->
sentence splitting -> parallel TTS with ordered delivery -> emotion update ->
persistence -> optional rolling summary.

The TTS ordering is the same idea as Open-LLM-VTuber's ``TTSTaskManager``:
synthesis runs concurrently, but audio events are emitted in sentence order.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Awaitable, Callable

from app.config import Settings
from app.core.cards import CharacterCard
from app.core.emotion import EmotionEngine
from app.core.llm import LLMAdapter, LLMError
from app.core.lorebook import LorebookEngine
from app.core.memory import MemoryStore
from app.core.prompt_builder import PromptBuilder, PromptContext
from app.core.tts import NullTTS
from app.utils.text import (
    SentenceSplitter,
    StreamingTagFilter,
    clean_for_tts,
    parse_emotion_tags,
    pick_emotion,
)

logger = logging.getLogger(__name__)

Emit = Callable[[dict[str, Any]], Awaitable[None]]


class CompanionAgent:
    def __init__(
        self,
        settings: Settings,
        db,
        card: CharacterCard,
        lorebook: LorebookEngine,
        llm: LLMAdapter,
        tts: EdgeTTS | NullTTS,
        emotion: EmotionEngine,
        memory: MemoryStore,
    ) -> None:
        self.settings = settings
        self.db = db
        self.card = card
        self.lorebook = lorebook
        self.llm = llm
        self.tts = tts
        self.emotion = emotion
        self.memory = memory
        self.prompt_builder = PromptBuilder(
            context_tokens=settings.memory.context_tokens,
            max_response_tokens=settings.prompt.max_response_tokens,
            user_name=settings.prompt.user_name,
            user_persona=settings.prompt.user_persona,
            style_prompt=settings.prompt.style_prompt,
        )
        self._background: set[asyncio.Task] = set()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    async def respond(self, session_id: str, user_text: str, emit: Emit) -> str:
        user_text = (user_text or "").strip()
        if not user_text:
            return ""

        # 1. Appraise the user first, so the prompt already reflects the mood.
        state, user_delta = self.emotion.appraise_user(session_id, user_text)

        # 2. Persist the user message.
        self.memory.add_message(session_id, "user", user_text)

        # 3. Retrieve context.
        history_limit = max(4, self.settings.memory.recent_turns * 2)
        history = self.memory.recent(session_id, limit=history_limit)
        lore = self._scan_lore(history)
        summary = self.memory.summary_text(session_id)
        recent_ids = {int(row["id"]) for row in history}
        memories: list[dict[str, Any]] = []
        if self.settings.memory.retrieval == "fts5" and self.settings.memory.retrieval_limit > 0:
            memories = self.memory.retrieve(
                session_id,
                user_text,
                limit=self.settings.memory.retrieval_limit,
                exclude_ids=recent_ids,
            )

        # 4. Build the ST-style prompt.
        bundle = self.prompt_builder.build(
            PromptContext(
                character=self.card,
                user_name=self.settings.prompt.user_name,
                user_persona=self.settings.prompt.user_persona,
                style_prompt=self.settings.prompt.style_prompt,
                emotion_block=self.emotion.format_for_prompt(state),
                summary=summary,
                memories=memories,
                history=history,
                lore=lore,
                context_tokens=self.settings.memory.context_tokens,
                max_response_tokens=self.settings.prompt.max_response_tokens,
            )
        )
        debug = dict(bundle.debug)
        debug["user_appraisal"] = user_delta
        debug["emotion"] = state.public()

        await emit(
            {
                "type": "assistant_start",
                "state": state.public(),
                "debug": debug,
                "character": self.card.name,
            }
        )

        # 5. Stream the LLM, split sentences, synthesize audio concurrently.
        splitter = SentenceSplitter(faster_first_response=True)
        display_filter = StreamingTagFilter()
        audio_queue: asyncio.Queue[tuple[int, dict[str, Any] | None]] = asyncio.Queue()
        audio_sender = asyncio.create_task(self._ordered_audio(audio_queue, emit))
        tts_tasks: list[asyncio.Task] = []
        sentence_index = 0
        all_tags: list[str] = []
        full_raw = ""
        clean_stream = ""

        async def handle_sentence(raw_sentence: str) -> None:
            nonlocal sentence_index
            raw_sentence = raw_sentence.strip()
            if not raw_sentence:
                return
            display_text, tags = parse_emotion_tags(raw_sentence)
            display_text = display_text.strip()
            if not display_text and not tags:
                return
            all_tags.extend(tags)
            emotion_label = pick_emotion(tags)
            index = sentence_index
            sentence_index += 1
            await emit(
                {
                    "type": "sentence",
                    "text": display_text,
                    "emotion": emotion_label,
                    "index": index,
                }
            )
            tts_text = clean_for_tts(raw_sentence)
            if tts_text:
                tts_tasks.append(
                    asyncio.create_task(
                        self._synth_one(
                            index, tts_text, display_text, emotion_label, audio_queue
                        )
                    )
                )
            else:
                await audio_queue.put((index, None))

        try:
            async for delta in self.llm.stream(bundle.messages):
                if not delta:
                    continue
                full_raw += delta
                visible = display_filter.feed(delta)
                if visible:
                    clean_stream += visible
                    await emit({"type": "assistant_delta", "delta": visible})
                for sentence in splitter.feed(delta):
                    await handle_sentence(sentence)

            tail = splitter.flush()
            for sentence in tail:
                await handle_sentence(sentence)

            tail_visible = display_filter.flush()
            if tail_visible:
                clean_stream += tail_visible
                await emit({"type": "assistant_delta", "delta": tail_visible})

            if not full_raw.strip():
                raise LLMError("模型没有返回任何内容，请检查模型名称或服务状态。")

            # Wait for all audio and flush the ordered sender.
            if tts_tasks:
                await asyncio.gather(*tts_tasks)
            await audio_queue.put((-1, None))
            await audio_sender

        except asyncio.CancelledError:
            for task in tts_tasks:
                task.cancel()
            audio_sender.cancel()
            await asyncio.gather(*tts_tasks, audio_sender, return_exceptions=True)
            if full_raw.strip():
                clean_text, _ = parse_emotion_tags(full_raw)
                clean_text = clean_text.strip()
                if clean_text:
                    self.memory.add_message(
                        session_id,
                        "assistant",
                        clean_text + "…",
                        emotion="neutral",
                    )
                    logger.info("Saved partial assistant response after interruption.")
            raise
        except Exception:
            for task in tts_tasks:
                task.cancel()
            audio_sender.cancel()
            await asyncio.gather(*tts_tasks, audio_sender, return_exceptions=True)
            raise

        # 6. Persist assistant text and update emotion.
        clean_text, tags = parse_emotion_tags(full_raw)
        clean_text = clean_text.strip()
        dominant = pick_emotion(tags or all_tags)
        message_id = self.memory.add_message(
            session_id, "assistant", clean_text, emotion=dominant
        )
        state = self.emotion.appraise_assistant(session_id, clean_text, dominant)
        await emit({"type": "state", "state": state.public()})
        await emit(
            {
                "type": "done",
                "text": clean_text,
                "emotion": dominant,
                "state": state.public(),
                "message_id": message_id,
                "debug": debug,
            }
        )

        # 7. Summaries happen after the user-visible turn is finished.
        self._schedule_summary(session_id)
        return clean_text

    # ------------------------------------------------------------------
    # Context helpers
    # ------------------------------------------------------------------
    def _scan_lore(self, history: list[dict[str, Any]]):
        if self.lorebook.is_empty:
            from app.core.lorebook import LoreScanResult

            return LoreScanResult()
        scan_depth = max(1, self.settings.lorebook.scan_depth)
        recent = history[-scan_depth:] if history else []
        # Scan recent dialogue only.  Including the whole character card would
        # activate every lore entry whose keyword appears in the description.
        scan_text = "\n".join(str(row.get("content") or "") for row in recent)
        return self.lorebook.scan(
            scan_text,
            budget_tokens=self.settings.lorebook.budget_tokens,
            recursive=self.settings.lorebook.recursive,
            max_recursion=self.settings.lorebook.max_recursion,
            character_name=self.card.name,
            character_tags=self.card.tags,
        )

    # ------------------------------------------------------------------
    # Audio pipeline
    # ------------------------------------------------------------------
    async def _synth_one(
        self,
        index: int,
        tts_text: str,
        display_text: str,
        emotion_label: str,
        queue: asyncio.Queue[tuple[int, dict[str, Any] | None]],
    ) -> None:
        try:
            payload = await self.tts.synthesize_base64(tts_text)
            if not payload:
                # Queue the browser fallback in sentence order, not in TTS
                # completion order.
                if getattr(self.tts, "server_side", False):
                    await queue.put(
                        (
                            index,
                            {
                                "type": "tts_fallback",
                                "text": display_text,
                                "emotion": emotion_label,
                                "index": index,
                            },
                        )
                    )
                else:
                    await queue.put((index, None))
                return
            audio_b64, mime = payload
            await queue.put(
                (
                    index,
                    {
                        "type": "audio",
                        "audio": audio_b64,
                        "mime": mime,
                        "text": display_text,
                        "emotion": emotion_label,
                        "index": index,
                    },
                )
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("TTS task %s failed: %s", index, exc)
            if getattr(self.tts, "server_side", False):
                await queue.put(
                    (
                        index,
                        {
                            "type": "tts_fallback",
                            "text": display_text,
                            "emotion": emotion_label,
                            "index": index,
                        },
                    )
                )
            else:
                await queue.put((index, None))

    @staticmethod
    async def _ordered_audio(
        queue: asyncio.Queue[tuple[int, dict[str, Any] | None]],
        emit: Emit,
    ) -> None:
        pending: dict[int, dict[str, Any] | None] = {}
        next_index = 0
        while True:
            index, payload = await queue.get()
            if index < 0:
                break
            pending[index] = payload
            while next_index in pending:
                item = pending.pop(next_index)
                next_index += 1
                if item:
                    await emit(item)

    # ------------------------------------------------------------------
    # Rolling summary
    # ------------------------------------------------------------------
    def _schedule_summary(self, session_id: str) -> None:
        task = asyncio.create_task(self.summarize_if_needed(session_id))
        self._background.add(task)
        task.add_done_callback(self._background.discard)

    async def summarize_if_needed(self, session_id: str) -> str | None:
        every = self.settings.memory.summary_every
        if every <= 0:
            return None
        summary_row = self.memory.latest_summary(session_id)
        last_id = int(summary_row["source_message_id"]) if summary_row else 0
        if not self.memory.needs_summary(session_id, every):
            return None
        rows = self.memory.transcript_since(session_id, last_id, limit=40)
        if not rows:
            return None
        transcript = "\n".join(
            f"{'用户' if row['role'] == 'user' else self.card.name}：{row['content']}"
            for row in rows
        )
        prompt = [
            {
                "role": "system",
                "content": (
                    "你是一个记忆整理助手。把下面的角色扮演对话压缩成一段简洁的长期记忆，"
                    "保留：用户的事实与偏好、双方约定、重要事件、关系/情绪转折、未完成的话题。"
                    "不要编造，不要写分析，只输出记忆正文（120-220 字）。"
                ),
            },
            {"role": "user", "content": transcript[-6000:]},
        ]
        try:
            result = await self.llm.complete(
                prompt, max_tokens=self.settings.memory.summary_max_tokens
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("Summary generation failed: %s", exc)
            return None
        result = result.strip()
        if not result:
            return None
        self.memory.save_summary(session_id, result, int(rows[-1]["id"]))
        logger.info("Saved rolling summary for session %s (%s chars).", session_id, len(result))
        return result
