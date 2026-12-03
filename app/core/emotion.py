"""A small, explainable affection / emotion state machine.

Neither Open-LLM-VTuber nor SillyTavern ships a numeric affection model, so this
module is the project's own contribution.  It is deliberately rule-based:

* deterministic and testable (no extra LLM call per turn);
* guarded (a single turn can move affection by at most ``max_delta_per_turn``);
* explainable (every change is written to the ``events`` table);
* slow-moving (daily decay, stage thresholds) so a character does not fall in
  love after three messages.

The LLM still decides *how* to express the state; the numbers only constrain the
prompt and the VRM expression.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any

from app.storage.db import Database

_STAGES = (
    (0, "陌生"),
    (20, "熟悉"),
    (40, "亲近"),
    (60, "喜欢"),
    (80, "依恋"),
)

# Positive / negative / intimacy / trust cues.  Each hit is one unit; longer
# phrases are checked first so "不喜欢" is not counted as "喜欢".
_HOSTILITY = (
    "不喜欢你",
    "讨厌你",
    "讨厌",
    "滚开",
    "滚",
    "闭嘴",
    "笨蛋",
    "真笨",
    "别烦我",
    "烦死",
    "不理你",
    "分手",
    "hate you",
    "hate",
    "shut up",
)
_DISTRESS = (
    "难过",
    "伤心",
    "累",
    "疲惫",
    "压力",
    "难受",
    "不开心",
    "孤独",
    "害怕",
    "失望",
    "焦虑",
    "sad",
    "tired",
    "lonely",
    "anxious",
    "upset",
)
_POSITIVE = (
    "喜欢",
    "开心",
    "高兴",
    "谢谢",
    "好棒",
    "可爱",
    "温柔",
    "厉害",
    "乖",
    "抱抱",
    "亲亲",
    "陪你",
    "想你",
    "爱你",
    "可爱",
    "真好",
    "love",
    "happy",
    "thanks",
    "cute",
    "nice",
)
_INTIMACY = (
    "喜欢你",
    "爱你",
    "想你了",
    "抱抱",
    "亲亲",
    "陪我",
    "永远",
    "只对你",
    "心动",
    "宝贝",
    "亲爱的",
    "marry",
    "kiss",
)
_TRUST = (
    "相信你",
    "告诉你",
    "秘密",
    "依靠",
    "坦白",
    "只和你说",
    "trust",
    "secret",
)
_HIGH_AROUSAL = ("！", "!", "激动", "兴奋", "太好了", "啊啊", "excited")

_EMOTION_VALENCE = {
    "joy": 0.5,
    "happy": 0.5,
    "amusement": 0.4,
    "love": 0.7,
    "affection": 0.6,
    "caring": 0.4,
    "gratitude": 0.4,
    "admiration": 0.4,
    "excitement": 0.5,
    "pride": 0.3,
    "optimism": 0.3,
    "relief": 0.3,
    "surprise": 0.1,
    "curiosity": 0.1,
    "confusion": -0.1,
    "sadness": -0.5,
    "grief": -0.6,
    "disappointment": -0.4,
    "remorse": -0.4,
    "loneliness": -0.5,
    "anger": -0.6,
    "annoyance": -0.3,
    "disapproval": -0.2,
    "disgust": -0.6,
    "fear": -0.5,
    "nervousness": -0.3,
    "embarrassment": -0.1,
    "desire": 0.4,
    "realization": 0.1,
    "approval": 0.3,
    "neutral": 0.0,
}

_STAGE_GUIDANCE = {
    "陌生": "保持礼貌和距离感，不要过度亲昵，不要主动表白。",
    "熟悉": "可以开玩笑、分享日常，但仍保留一点分寸。",
    "亲近": "可以表现出依赖和关心，允许轻微暧昧，但不要急着定义关系。",
    "喜欢": "可以主动表达在意和想念，允许吃醋和撒娇，但尊重用户的边界。",
    "依恋": "可以深情、黏人、坦诚脆弱；依然要尊重用户，不要用情绪绑架。",
}


def _count_hits(text: str, words: tuple[str, ...]) -> list[str]:
    lowered = text.lower()
    hits: list[str] = []
    for word in words:
        start = 0
        wl = word.lower()
        while True:
            idx = lowered.find(wl, start)
            if idx < 0:
                break
            hits.append(word)
            start = idx + len(wl)
    return hits


def stage_for(affection: float) -> str:
    stage = _STAGES[0][1]
    for threshold, name in _STAGES:
        if affection >= threshold:
            stage = name
    return stage


@dataclass
class EmotionState:
    affection: float = 20.0
    trust: float = 10.0
    valence: float = 0.0      # -1 .. 1
    arousal: float = 0.3      # 0 .. 1
    energy: float = 0.7       # 0 .. 1
    stage: str = "熟悉"
    last_seen: str = ""

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)

    def public(self) -> dict[str, Any]:
        label = "neutral"
        if self.valence > 0.35:
            label = "joy"
        elif self.valence < -0.2:
            label = "sadness"
        if self.arousal > 0.7 and self.valence > 0.2:
            label = "excitement"
        return {
            "affection": round(self.affection, 1),
            "trust": round(self.trust, 1),
            "valence": round(self.valence, 2),
            "arousal": round(self.arousal, 2),
            "energy": round(self.energy, 2),
            "stage": self.stage,
            "emotion": label,
        }


class EmotionEngine:
    def __init__(
        self,
        db: Database,
        *,
        affection_start: int = 20,
        trust_start: int = 10,
        max_delta: int = 3,
        daily_decay: int = 1,
    ) -> None:
        self.db = db
        self.affection_start = float(affection_start)
        self.trust_start = float(trust_start)
        self.max_delta = float(max_delta)
        self.daily_decay = float(daily_decay)

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc)

    def _initial(self) -> EmotionState:
        return EmotionState(
            affection=self.affection_start,
            trust=self.trust_start,
            stage=stage_for(self.affection_start),
            last_seen=self._now().isoformat(timespec="seconds"),
        )

    def load(self, session_id: str) -> EmotionState:
        row = self.db.get_state(session_id)
        if not row:
            state = self._initial()
            self.db.save_state(session_id, state.as_dict())
            return state
        state = EmotionState(
            affection=float(row["affection"]),
            trust=float(row["trust"]),
            valence=float(row["valence"]),
            arousal=float(row["arousal"]),
            energy=float(row["energy"]),
            stage=str(row["stage"]),
            last_seen=str(row["last_seen"]),
        )
        if self.daily_decay > 0 and state.last_seen:
            try:
                last = datetime.fromisoformat(state.last_seen)
                days = max(0.0, (self._now() - last).total_seconds() / 86400.0)
                if days >= 1:
                    state.affection = max(
                        0.0, state.affection - self.daily_decay * min(days, 7)
                    )
                    state.trust = max(0.0, state.trust - self.daily_decay * 0.5 * min(days, 7))
                    state.valence *= 0.8
                    state.energy = min(1.0, state.energy + 0.1)
                    state.stage = stage_for(state.affection)
                    self.db.save_state(session_id, state.as_dict())
            except ValueError:
                pass
        return state

    def _save(self, session_id: str, state: EmotionState) -> None:
        state.stage = stage_for(state.affection)
        state.last_seen = self._now().isoformat(timespec="seconds")
        self.db.save_state(session_id, state.as_dict())

    def _clamp(self, value: float, low: float, high: float) -> float:
        return max(low, min(high, value))

    def appraise_user(self, session_id: str, text: str) -> tuple[EmotionState, dict[str, Any]]:
        state = self.load(session_id)
        hostility = _count_hits(text, _HOSTILITY)
        distress = _count_hits(text, _DISTRESS)
        positive = _count_hits(text, _POSITIVE)
        intimacy = _count_hits(text, _INTIMACY)
        trust = _count_hits(text, _TRUST)
        arousal_hits = _count_hits(text, _HIGH_AROUSAL)

        # Remove positive hits that are part of a longer negative phrase.
        hostile_text = " ".join(hostility)
        positive = [p for p in positive if p not in hostile_text]

        # Distress is self-disclosure: it does not lower affection toward the
        # companion.  Hostility directed at the companion does.
        aff_delta = (
            len(intimacy) * 1.4
            + len(positive) * 0.45
            + len(distress) * 0.35
            - len(hostility) * 1.6
        )
        trust_delta = (
            len(trust) * 1.5
            + len(positive) * 0.25
            + len(distress) * 0.5
            - len(hostility) * 1.1
        )
        valence_delta = (
            (len(positive) - len(hostility)) * 0.12
            - len(distress) * 0.08
            + len(intimacy) * 0.1
        )
        arousal_delta = min(0.25, 0.06 * (len(arousal_hits) + len(intimacy)))
        energy_delta = 0.04 * len(positive) - 0.04 * len(distress) - 0.05 * len(hostility)

        aff_delta = self._clamp(aff_delta, -self.max_delta, self.max_delta)
        trust_delta = self._clamp(trust_delta, -self.max_delta, self.max_delta)

        state.affection = self._clamp(state.affection + aff_delta, 0, 100)
        state.trust = self._clamp(state.trust + trust_delta, 0, 100)
        state.valence = self._clamp(state.valence + valence_delta, -1, 1)
        state.arousal = self._clamp(state.arousal + arousal_delta, 0, 1)
        state.energy = self._clamp(state.energy + energy_delta, 0, 1)
        state.stage = stage_for(state.affection)
        self._save(session_id, state)

        delta = {
            "affection": round(aff_delta, 2),
            "trust": round(trust_delta, 2),
            "valence": round(valence_delta, 2),
            "arousal": round(arousal_delta, 2),
            "positive": positive[:5],
            "hostility": hostility[:5],
            "distress": distress[:5],
            "intimacy": intimacy[:5],
        }
        if any(abs(v) > 0.01 for v in (aff_delta, trust_delta, valence_delta)):
            self.db.add_event(session_id, "user_appraisal", delta, "lexicon")
        return state, delta

    def appraise_assistant(
        self,
        session_id: str,
        text: str,
        emotion: str = "neutral",
    ) -> EmotionState:
        state = self.load(session_id)
        valence = _EMOTION_VALENCE.get(emotion, 0.0)
        state.valence = self._clamp(state.valence * 0.7 + valence * 0.3, -1, 1)
        if emotion in {"love", "affection", "caring", "joy", "happy"}:
            state.affection = self._clamp(state.affection + 0.25, 0, 100)
            state.energy = self._clamp(state.energy + 0.02, 0, 1)
        elif emotion in {"anger", "sadness", "fear"}:
            state.energy = self._clamp(state.energy - 0.03, 0, 1)
        state.stage = stage_for(state.affection)
        self._save(session_id, state)
        return state

    def format_for_prompt(self, state: EmotionState) -> str:
        mood = "平静"
        if state.valence > 0.45:
            mood = "愉悦"
        elif state.valence > 0.15:
            mood = "轻松"
        elif state.valence < -0.4:
            mood = "低落"
        elif state.valence < -0.15:
            mood = "有些不安"
        if state.arousal > 0.7:
            mood += "、兴奋"
        guidance = _STAGE_GUIDANCE.get(state.stage, "")
        return (
            "## 当前关系与情绪（内部状态，不要直接报数值）\n"
            f"- 关系阶段：{state.stage}（好感度 {state.affection:.0f}/100，信任 {state.trust:.0f}/100）\n"
            f"- 当前心情：{mood}（愉悦度 {state.valence:+.2f}，唤醒度 {state.arousal:.2f}，精力 {state.energy:.2f}）\n"
            f"- 行为边界：{guidance}\n"
            "- 让情绪自然体现在语气、措辞和动作里，不要生硬地宣布“我的好感度是 X”。\n"
            "- 如果用户越界或让你不舒服，可以拒绝；不要为了讨好而牺牲边界。"
        )

    def public_state(self, session_id: str) -> dict[str, Any]:
        return self.load(session_id).public()


def extract_emotion_lexicon(text: str) -> str:
    """Best-effort emotion label for the user's message (used for UI hints)."""
    if _count_hits(text, _HOSTILITY):
        return "anger"
    if _count_hits(text, _DISTRESS):
        return "sadness"
    if _count_hits(text, _INTIMACY):
        return "love"
    if _count_hits(text, _POSITIVE):
        return "joy"
    if re.search(r"[?？]", text):
        return "curiosity"
    return "neutral"
