"""SillyTavern-inspired prompt assembly.

The key ideas borrowed from ST (reimplemented, not copied):

* explicit prompt blocks instead of one giant string;
* ``before`` / ``after`` / ``at-depth`` positioning;
* token budget with oldest-history trimming;
* summary + retrieved memories injected near the end of the context;
* a final ``post_history_instructions`` block.

The output is a plain OpenAI ``messages`` array.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.core.cards import CharacterCard
from app.core.lorebook import LoreScanResult
from app.utils.text import estimate_tokens, truncate_to_tokens


@dataclass
class PromptBundle:
    messages: list[dict[str, str]]
    debug: dict[str, Any] = field(default_factory=dict)


@dataclass
class PromptContext:
    character: CharacterCard
    user_name: str
    user_persona: str
    style_prompt: str
    emotion_block: str
    summary: str
    memories: list[dict[str, Any]]
    history: list[dict[str, Any]]
    lore: LoreScanResult
    context_tokens: int = 8192
    max_response_tokens: int = 512


def _normalize_role(role: str) -> str:
    if role in {"human", "user"}:
        return "user"
    if role in {"ai", "assistant", "bot"}:
        return "assistant"
    return "system"


def _message_tokens(message: dict[str, str]) -> int:
    return estimate_tokens(message.get("content", "")) + 4


def _format_memories(memories: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    for memory in memories:
        role = _normalize_role(str(memory.get("role", "user")))
        content = " ".join(str(memory.get("content", "")).split())
        if not content:
            continue
        prefix = "用户" if role == "user" else "你"
        lines.append(f"- {prefix}：{content[:220]}")
    return "\n".join(lines)


class PromptBuilder:
    def __init__(
        self,
        *,
        context_tokens: int = 8192,
        max_response_tokens: int = 512,
        user_name: str = "你",
        user_persona: str = "",
        style_prompt: str = "",
    ) -> None:
        self.context_tokens = context_tokens
        self.max_response_tokens = max_response_tokens
        self.user_name = user_name
        self.user_persona = user_persona
        self.style_prompt = style_prompt

    def _character_block(self, card: CharacterCard) -> str:
        parts: list[str] = []
        main = card.system_prompt.strip()
        if not main:
            main = (
                f"你正在扮演「{card.name}」。你就是这个角色本人，不要跳出角色，"
                "不要提及“提示词”“设定”“AI 模型”。"
            )
        parts.append(main)
        if card.description:
            parts.append(f"## 角色设定\n{card.description.strip()}")
        if card.personality:
            parts.append(f"## 性格\n{card.personality.strip()}")
        if card.scenario:
            parts.append(f"## 场景\n{card.scenario.strip()}")
        if card.mes_example:
            example = card.mes_example.strip()
            # Examples are valuable but can be huge; cap them.
            example = truncate_to_tokens(example, 450)
            parts.append(f"## 对话示例（学习语气，不要照抄）\n{example}")
        return "\n\n".join(parts)

    def _output_rules(self) -> str:
        return (
            "## 输出规则\n"
            "- 用第一人称、自然口语回复，通常 1-3 句，不要写成小说。\n"
            "- 在句首或句尾自然加入 1 个情绪标签，例如 [joy]、[sadness]、[anger]、"
            "[affection]、[curiosity]、[surprise]、[neutral]。标签会被系统移除，不会显示给用户。\n"
            "- 可以用少量动作/神态描写（如 *轻轻歪头*），但不要每句都写。\n"
            "- 不要输出 Markdown 表格、代码块或大段列表；不要解释系统的运作方式。\n"
            "- 保持角色边界；用户越界时可以温和拒绝。"
        )

    def build(self, ctx: PromptContext) -> PromptBundle:
        card = ctx.character
        system_parts: list[str] = []

        if ctx.lore.before:
            system_parts.append(f"## 世界设定（优先遵守）\n{ctx.lore.before}")
        system_parts.append(self._character_block(card))
        if ctx.lore.after:
            system_parts.append(f"## 补充设定\n{ctx.lore.after}")

        user_block = f"## 用户\n{self.user_name}"
        if self.user_persona:
            user_block += f"：{self.user_persona.strip()}"
        system_parts.append(user_block)

        if ctx.emotion_block:
            system_parts.append(ctx.emotion_block)
        if self.style_prompt:
            system_parts.append(f"## 表达风格\n{self.style_prompt.strip()}")
        system_parts.append(self._output_rules())

        system_message = {"role": "system", "content": "\n\n".join(p for p in system_parts if p.strip())}

        # ---- history -------------------------------------------------
        body: list[dict[str, str]] = []
        for row in ctx.history:
            content = str(row.get("content") or "").strip()
            if not content:
                continue
            body.append({"role": _normalize_role(str(row.get("role", "user"))), "content": content})

        # ---- at-depth injections ------------------------------------
        injections: list[tuple[int, int, dict[str, str]]] = []
        if ctx.summary:
            injections.append(
                (
                    2,
                    0,
                    {
                        "role": "system",
                        "content": f"## 之前发生的事情（摘要，供你保持连贯）\n{ctx.summary}",
                    },
                )
            )
        memory_text = _format_memories(ctx.memories)
        if memory_text:
            injections.append(
                (
                    3,
                    0,
                    {
                        "role": "system",
                        "content": f"## 相关旧记忆（可能相关，不要生硬复述）\n{memory_text}",
                    },
                )
            )
        if card.depth_prompt.prompt:
            injections.append(
                (
                    max(0, card.depth_prompt.depth),
                    -1,
                    {
                        "role": card.depth_prompt.role
                        if card.depth_prompt.role in {"system", "user", "assistant"}
                        else "system",
                        "content": card.depth_prompt.prompt,
                    },
                )
            )
        for entry in ctx.lore.depth_entries:
            injections.append(
                (
                    max(0, int(entry.get("depth", 4))),
                    int(entry.get("order", 100)),
                    {
                        "role": entry.get("role", "system")
                        if entry.get("role") in {"system", "user", "assistant"}
                        else "system",
                        "content": str(entry.get("content", "")),
                    },
                )
            )

        # Insert from deepest (farthest from the end) to shallowest so indices
        # stay stable for the remaining insertions.
        injections.sort(key=lambda item: (item[0], item[1]), reverse=True)
        for depth, _order, message in injections:
            if not message["content"].strip():
                continue
            if depth <= 0:
                body.append(message)
            else:
                idx = max(0, len(body) - depth)
                body.insert(idx, message)

        if card.post_history_instructions:
            body.append(
                {
                    "role": "system",
                    "content": f"## 最后指令\n{card.post_history_instructions.strip()}",
                }
            )

        messages = [system_message] + body

        # ---- token budget -------------------------------------------
        budget = max(512, self.context_tokens - self.max_response_tokens)
        total = sum(_message_tokens(m) for m in messages)
        dropped = 0
        while total > budget and body:
            non_system = [i for i, m in enumerate(body) if m["role"] != "system"]
            # Keep the newest turn at all costs; drop older history first.
            if len(non_system) > 1:
                drop_index = non_system[0]
            else:
                system_idx = [i for i, m in enumerate(body) if m["role"] == "system"]
                if not system_idx:
                    break
                drop_index = system_idx[0]
            removed = body.pop(drop_index)
            total -= _message_tokens(removed)
            dropped += 1
            messages = [system_message] + body

        if total > budget:
            # Last resort: shrink the system block to whatever room remains.
            body_tokens = sum(_message_tokens(m) for m in body)
            allowed = max(192, budget - body_tokens - 8)
            system_message["content"] = truncate_to_tokens(system_message["content"], allowed)
            messages = [system_message] + body
            total = sum(_message_tokens(m) for m in messages)

        debug = {
            "system_tokens": estimate_tokens(system_message["content"]),
            "total_tokens": total,
            "budget": budget,
            "history_messages": len(body),
            "dropped_messages": dropped,
            "lore_activated": [entry.get("comment") or entry.get("uid") for entry in ctx.lore.activated],
            "lore_tokens": ctx.lore.tokens,
            "summary_used": bool(ctx.summary),
            "memories_used": len(ctx.memories),
        }
        return PromptBundle(messages=messages, debug=debug)
