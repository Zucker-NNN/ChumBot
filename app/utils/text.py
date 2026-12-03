"""Small, dependency-free text utilities shared by the backend and tests."""

from __future__ import annotations

import math
import re

# ---------------------------------------------------------------------------
# Token estimation
# ---------------------------------------------------------------------------

_CJK_RANGES = (
    (0x4E00, 0x9FFF),   # CJK Unified Ideographs
    (0x3400, 0x4DBF),   # Extension A
    (0x3040, 0x30FF),   # Hiragana / Katakana
    (0xAC00, 0xD7AF),   # Hangul
    (0xF900, 0xFAFF),   # Compatibility Ideographs
)


def _is_cjk(ch: str) -> bool:
    code = ord(ch)
    return any(start <= code <= end for start, end in _CJK_RANGES)


def estimate_tokens(text: str) -> int:
    """Approximate token count for mixed Chinese/English text.

    Chinese characters are counted as ~1 token, Latin text as ~4 chars/token.
    This is deliberately conservative and dependency-free; it is used for
    budget trimming, not billing.
    """
    if not text:
        return 0
    cjk = sum(1 for ch in text if _is_cjk(ch))
    non_cjk = len(text) - cjk
    return max(1, math.ceil(cjk + non_cjk / 3.6))


def truncate_to_tokens(text: str, max_tokens: int) -> str:
    """Crude but predictable truncation used for very long summary prompts."""
    if max_tokens <= 0 or not text:
        return ""
    if estimate_tokens(text) <= max_tokens:
        return text
    # Binary-search the longest prefix that fits.
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if estimate_tokens(text[:mid]) <= max_tokens:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo]


# ---------------------------------------------------------------------------
# Emotion tags
# ---------------------------------------------------------------------------

CANONICAL_EMOTIONS = (
    "neutral",
    "joy",
    "happy",
    "amusement",
    "love",
    "affection",
    "caring",
    "gratitude",
    "admiration",
    "excitement",
    "pride",
    "optimism",
    "relief",
    "surprise",
    "curiosity",
    "confusion",
    "sadness",
    "grief",
    "disappointment",
    "remorse",
    "loneliness",
    "anger",
    "annoyance",
    "disapproval",
    "disgust",
    "fear",
    "nervousness",
    "embarrassment",
    "desire",
    "realization",
    "approval",
)

_CN_EMOTION_MAP = {
    "开心": "joy",
    "高兴": "joy",
    "快乐": "joy",
    "喜悦": "joy",
    "喜欢": "love",
    "爱": "love",
    "亲昵": "affection",
    "温柔": "caring",
    "关心": "caring",
    "感谢": "gratitude",
    "感激": "gratitude",
    "兴奋": "excitement",
    "骄傲": "pride",
    "期待": "optimism",
    "安心": "relief",
    "惊讶": "surprise",
    "好奇": "curiosity",
    "困惑": "confusion",
    "难过": "sadness",
    "伤心": "sadness",
    "悲伤": "sadness",
    "失望": "disappointment",
    "后悔": "remorse",
    "孤独": "loneliness",
    "生气": "anger",
    "愤怒": "anger",
    "烦躁": "annoyance",
    "不满": "disapproval",
    "厌恶": "disgust",
    "害怕": "fear",
    "紧张": "nervousness",
    "害羞": "embarrassment",
    "欲望": "desire",
    "恍然大悟": "realization",
    "认同": "approval",
    "平静": "neutral",
}

_ALIASES = {
    "sad": "sadness",
    "angry": "anger",
    "mad": "anger",
    "afraid": "fear",
    "scared": "fear",
    "lonely": "loneliness",
    "worried": "nervousness",
    "upset": "sadness",
    "calm": "neutral",
    "content": "relief",
    "excited": "excitement",
    "grateful": "gratitude",
    "sorry": "remorse",
    "shy": "embarrassment",
    "surprised": "surprise",
    "curious": "curiosity",
    "confused": "confusion",
    "disappointed": "disappointment",
    "proud": "pride",
    "hopeful": "optimism",
    "annoyed": "annoyance",
    "frustrated": "annoyance",
    "disgusted": "disgust",
    "anxious": "nervousness",
    "loved": "love",
}


def normalize_emotion(raw: str) -> str:
    key = raw.strip().lower()
    return _ALIASES.get(key, _CN_EMOTION_MAP.get(key, key))

_TAG_RE = re.compile(r"\[([A-Za-z_\u4e00-\u9fff]{1,12})\]")


def parse_emotion_tags(text: str) -> tuple[str, list[str]]:
    """Extract ``[joy]`` style tags, returning (clean_text, canonical_tags)."""
    tags: list[str] = []

    def repl(match: re.Match[str]) -> str:
        raw = match.group(1).strip().lower()
        canonical = normalize_emotion(raw)
        if canonical in CANONICAL_EMOTIONS:
            tags.append(canonical)
            return ""
        # Unknown bracket text (e.g. [laughs]) stays in the text; it may be
        # intentional role-play and is not an emotion instruction.
        return match.group(0)

    cleaned = _TAG_RE.sub(repl, text)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned).strip()
    return cleaned, tags


def pick_emotion(tags: list[str], default: str = "neutral") -> str:
    """Pick the most salient emotion from a sentence's tags."""
    if not tags:
        return default
    priority = (
        "anger",
        "sadness",
        "fear",
        "surprise",
        "love",
        "affection",
        "joy",
        "happy",
        "amusement",
        "caring",
        "gratitude",
        "excitement",
        "curiosity",
        "confusion",
        "neutral",
    )
    for name in priority:
        if name in tags:
            return name
    return tags[-1]


# ---------------------------------------------------------------------------
# TTS text cleaning
# ---------------------------------------------------------------------------

_MARKDOWN_RE = re.compile(r"[*_`#>~]+")
_URL_RE = re.compile(r"https?://\S+|www\.\S+")
_SPACE_RE = re.compile(r"\s+")


def clean_for_tts(text: str) -> str:
    """Remove things that should not be spoken (tags, markdown, URLs)."""
    cleaned, _ = parse_emotion_tags(text)
    cleaned = _URL_RE.sub("", cleaned)
    cleaned = _MARKDOWN_RE.sub("", cleaned)
    # Stage directions in parentheses / brackets are usually not spoken.
    cleaned = re.sub(r"[（(][^）)]{0,40}[）)]", "", cleaned)
    cleaned = re.sub(r"[【\[][^】\]]{0,40}[】\]]", "", cleaned)
    cleaned = _SPACE_RE.sub(" ", cleaned).strip()
    if not re.search(r"[\w\u4e00-\u9fff]", cleaned):
        return ""
    return cleaned


# ---------------------------------------------------------------------------
# Streaming sentence splitter
# ---------------------------------------------------------------------------

_END_CHARS = "。！？!?…\n"
_CLOSERS = "”’」』）】》\"'"


class SentenceSplitter:
    """Incrementally split an LLM token stream into speakable sentences.

    * The first sentence may be split at a comma to reduce first-audio latency
      (the same idea as Open-LLM-VTuber's ``faster_first_response``).
    * A hard ``max_len`` prevents a runaway sentence from delaying TTS forever.
    """

    def __init__(
        self,
        faster_first_response: bool = True,
        max_len: int = 180,
        min_len: int = 2,
    ) -> None:
        self.faster_first_response = faster_first_response
        self.max_len = max_len
        self.min_len = min_len
        self._buffer = ""
        self._is_first = True

    def _emit(self, text: str) -> str | None:
        text = text.strip()
        if len(text) < self.min_len:
            return None
        if not re.search(r"[\w\u4e00-\u9fff]", text):
            return None
        return text

    def feed(self, delta: str) -> list[str]:
        if not delta:
            return []
        self._buffer += delta
        out: list[str] = []

        while True:
            buf = self._buffer
            if not buf:
                break

            # First-sentence comma split (only when there's enough context).
            if self._is_first and self.faster_first_response:
                comma = -1
                for idx, ch in enumerate(buf):
                    if ch in "，,":
                        comma = idx
                        break
                    if ch in _END_CHARS:
                        break
                if comma >= 1 and len(buf[:comma]) >= 2:
                    sentence = self._emit(buf[:comma].rstrip("，,"))
                    self._buffer = buf[comma + 1 :]
                    if sentence:
                        out.append(sentence)
                        self._is_first = False
                        continue

            boundary = self._find_boundary(buf)
            if boundary is None:
                if len(buf) > self.max_len:
                    cut = self._soft_cut(buf, self.max_len)
                    sentence = self._emit(buf[:cut])
                    self._buffer = buf[cut:]
                    if sentence:
                        out.append(sentence)
                        self._is_first = False
                        continue
                break

            end, strip_chars = boundary
            sentence = self._emit(buf[:end].rstrip(strip_chars))
            self._buffer = buf[end:]
            if sentence:
                out.append(sentence)
                self._is_first = False
                continue
            break

        return out

    @staticmethod
    def _find_boundary(buf: str) -> tuple[int, str] | None:
        for idx, ch in enumerate(buf):
            if ch in _END_CHARS:
                end = idx + 1
                while end < len(buf) and buf[end] in _CLOSERS:
                    end += 1
                return end, "\n " + _CLOSERS
            if ch == ".":
                # English sentence boundary: dot followed by whitespace or end.
                if idx + 1 >= len(buf) or buf[idx + 1].isspace():
                    # Avoid splitting decimals and common abbreviations.
                    if idx > 0 and buf[idx - 1].isdigit():
                        continue
                    if buf[max(0, idx - 3) : idx].lower() in {"mr.", "dr.", "ms."}:
                        continue
                    end = idx + 1
                    while end < len(buf) and buf[end] in _CLOSERS:
                        end += 1
                    return end, " " + _CLOSERS
        return None

    @staticmethod
    def _soft_cut(buf: str, limit: int) -> int:
        for idx in range(limit, max(0, limit - 30), -1):
            if buf[idx - 1] in "，,、；;：: ":
                return idx
        return limit

    def flush(self) -> list[str]:
        text = self._buffer.strip()
        self._buffer = ""
        if not text:
            return []
        sentence = self._emit(text)
        return [sentence] if sentence else []


class StreamingTagFilter:
    """Remove emotion tags from a token stream without leaking split tags.

    LLMs may emit ``[joy]`` in the middle of a chunk, or split it as ``[jo`` +
    ``y]``.  We hold an incomplete trailing ``[...`` until the next chunk.
    """

    def __init__(self) -> None:
        self._buffer = ""

    def feed(self, delta: str) -> str:
        self._buffer += delta
        out: list[str] = []
        while True:
            start = self._buffer.find("[")
            if start < 0:
                out.append(self._buffer)
                self._buffer = ""
                break
            out.append(self._buffer[:start])
            end = self._buffer.find("]", start + 1)
            if end < 0:
                # Keep the partial tag (and anything after it) for next time.
                self._buffer = self._buffer[start:]
                break
            candidate = self._buffer[start + 1 : end].strip().lower()
            if normalize_emotion(candidate) in CANONICAL_EMOTIONS:
                self._buffer = self._buffer[end + 1 :]
                continue
            # Unknown bracket text: emit it literally and continue scanning.
            out.append(self._buffer[start : end + 1])
            self._buffer = self._buffer[end + 1 :]
        return "".join(out)

    def flush(self) -> str:
        text, self._buffer = self._buffer, ""
        # At end of stream, drop a dangling known tag-like fragment.
        if re.fullmatch(r"\[[A-Za-z_\u4e00-\u9fff]{0,12}\]?", text):
            return ""
        return text
