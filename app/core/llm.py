"""LLM adapters.

DeepSeek, Ollama and any OpenAI-compatible endpoint share one implementation
because they all speak the OpenAI Chat Completions protocol.  A deterministic
``mock`` provider is included so the full voice + VRM loop can be tested without
an API key or network.
"""

from __future__ import annotations

import asyncio
from typing import AsyncIterator

from app.config import ProviderConfig


class LLMError(RuntimeError):
    """User-facing LLM failure (kept separate from programming errors)."""


class LLMAdapter:
    def __init__(self, provider: ProviderConfig) -> None:
        self.config = provider
        self.provider_type = provider.type
        self._client = None

    @property
    def model(self) -> str:
        return self.config.model

    def _get_client(self):
        if self._client is None:
            from openai import AsyncOpenAI

            kwargs = {
                "api_key": self.config.api_key or "not-needed",
                "timeout": self.config.timeout,
            }
            if self.config.base_url:
                kwargs["base_url"] = self.config.base_url
            self._client = AsyncOpenAI(**kwargs)
        return self._client

    async def stream(
        self,
        messages: list[dict[str, str]],
        *,
        max_tokens: int | None = None,
    ) -> AsyncIterator[str]:
        if self.provider_type == "mock":
            async for chunk in self._mock_stream(messages):
                yield chunk
            return

        try:
            client = self._get_client()
            response = await client.chat.completions.create(
                model=self.config.model,
                messages=messages,  # type: ignore[arg-type]
                temperature=self.config.temperature,
                max_tokens=max_tokens or self.config.max_tokens,
                stream=True,
            )
            async for chunk in response:
                if not getattr(chunk, "choices", None):
                    continue
                delta = chunk.choices[0].delta
                content = getattr(delta, "content", None)
                if content:
                    yield content
        except Exception as exc:  # noqa: BLE001 - converted to a clean error
            raise LLMError(
                f"LLM 调用失败（{self.config.model}）：{exc}. "
                "请检查 API Key、base_url、网络或 Ollama 是否已启动。"
            ) from exc

    async def complete(
        self,
        messages: list[dict[str, str]],
        *,
        max_tokens: int | None = None,
    ) -> str:
        if self.provider_type == "mock":
            return self._mock_complete(messages)
        try:
            client = self._get_client()
            response = await client.chat.completions.create(
                model=self.config.model,
                messages=messages,  # type: ignore[arg-type]
                temperature=min(0.5, self.config.temperature),
                max_tokens=max_tokens or self.config.max_tokens,
                stream=False,
            )
            return (response.choices[0].message.content or "").strip()
        except Exception as exc:  # noqa: BLE001
            raise LLMError(f"LLM 调用失败（{self.config.model}）：{exc}") from exc

    # ------------------------------------------------------------------
    # Mock provider
    # ------------------------------------------------------------------
    async def _mock_stream(self, messages: list[dict[str, str]]) -> AsyncIterator[str]:
        text = self._mock_reply(messages)
        delay = max(0.0, float(self.config.stream_delay))
        # Stream in small chunks to exercise the sentence splitter and TTS queue.
        chunk_size = 4
        for i in range(0, len(text), chunk_size):
            if delay:
                await asyncio.sleep(delay)
            yield text[i : i + chunk_size]

    @staticmethod
    def _last_user(messages: list[dict[str, str]]) -> str:
        for message in reversed(messages):
            if message.get("role") == "user":
                return str(message.get("content") or "")
        return ""

    @staticmethod
    def _mock_reply(messages: list[dict[str, str]]) -> str:
        user = LLMAdapter._last_user(messages)
        low = user.lower()
        if any(word in user for word in ("难过", "伤心", "累", "孤独", "害怕")) or any(
            word in low for word in ("sad", "tired", "lonely")
        ):
            return "[sad] 听起来你今天不太好受。先不用急着振作，我在这儿陪你。愿意的话，把发生了什么慢慢告诉我。"
        if any(word in user for word in ("喜欢你", "爱你", "想你", "抱抱")) or any(
            word in low for word in ("love you", "miss you")
        ):
            return "[affection] 嗯，我听见了。被你这样惦记着，我心里软软的。今天也要好好照顾自己，好吗？"
        if any(word in user for word in ("生气", "讨厌", "烦")):
            return "[caring] 我知道你现在有情绪，不用马上对我笑。我们可以先停一停，等你想说的时候我还在。"
        if any(p in user for p in ("？", "?", "吗", "怎么", "为什么")):
            return "[curiosity] 这个问题有点意思。我想先听听你的想法，然后再说我的答案。你更在意哪一个部分？"
        if any(word in user for word in ("你好", "嗨", "在吗", "早上好", "晚上好")):
            return "[joy] 我在呀。看到你来找我，今天好像一下子就亮了一点。想聊点什么呢？"
        if not user.strip():
            return "[neutral] 我在这里。你想说话的时候，随时可以开始。"
        return "[joy] 我在认真听。你刚才说的那件事，最让你在意的是哪一点？"

    @staticmethod
    def _mock_complete(messages: list[dict[str, str]]) -> str:
        joined = " ".join(str(m.get("content", "")) for m in messages)
        # Keep the mock summary useful but deterministic.
        if len(joined) > 240:
            joined = joined[-240:]
        return "（模拟摘要）最近聊到的内容：" + joined.replace("\n", " ").strip()
