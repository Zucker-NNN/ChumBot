"""SillyTavern World Info / Lorebook compatible scanner.

This is a clean-room reimplementation of the *behaviour* of SillyTavern's
World Info: keyword activation, secondary-key logic, constant entries,
probability, token budget, recursion and positional insertion.  It is not a copy
of SillyTavern's AGPL code.
"""

from __future__ import annotations

import json
import random
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from app.utils.text import estimate_tokens

POS_BEFORE = 0
POS_AFTER = 1
POS_AN_TOP = 2
POS_AN_BOTTOM = 3
POS_AT_DEPTH = 4
POS_EM_TOP = 5
POS_EM_BOTTOM = 6
POS_OUTLET = 7

LOGIC_AND_ANY = 0
LOGIC_NOT_ALL = 1
LOGIC_NOT_ANY = 2
LOGIC_AND_ALL = 3

_LOGIC_NAMES = {
    "and_any": LOGIC_AND_ANY,
    "not_all": LOGIC_NOT_ALL,
    "not_any": LOGIC_NOT_ANY,
    "and_all": LOGIC_AND_ALL,
}
_POSITION_NAMES = {
    "before": POS_BEFORE,
    "after": POS_AFTER,
    "antop": POS_AN_TOP,
    "anbottom": POS_AN_BOTTOM,
    "atdepth": POS_AT_DEPTH,
    "depth": POS_AT_DEPTH,
    "emtop": POS_EM_TOP,
    "embottom": POS_EM_BOTTOM,
    "outlet": POS_OUTLET,
}
_ROLE_MAP = {0: "system", 1: "user", 2: "assistant"}


def _as_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, (list, tuple, set)):
        return [str(v) for v in value if str(v).strip()]
    return [str(value)]


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _as_bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    if value is None:
        return default
    return bool(value)


def _parse_regex(key: str) -> tuple[re.Pattern[str], bool] | None:
    """Parse ``/pattern/flags`` like ST; returns None for plain text."""
    key = key.strip()
    if len(key) < 3 or not key.startswith("/"):
        return None
    # Find the last unescaped slash.
    end = len(key) - 1
    while end > 0:
        if key[end] == "/" and key[end - 1] != "\\":
            break
        end -= 1
    if end <= 0:
        return None
    pattern = key[1:end]
    flags_text = key[end + 1 :]
    flags = 0
    if "i" in flags_text:
        flags |= re.IGNORECASE
    if "m" in flags_text:
        flags |= re.MULTILINE
    if "s" in flags_text:
        flags |= re.DOTALL
    try:
        return re.compile(pattern, flags), True
    except re.error:
        return None


@dataclass
class LoreEntry:
    uid: int
    keys: list[str] = field(default_factory=list)
    secondary_keys: list[str] = field(default_factory=list)
    content: str = ""
    comment: str = ""
    constant: bool = False
    selective_logic: int = LOGIC_AND_ANY
    position: int = POS_BEFORE
    depth: int = 4
    order: int = 100
    probability: int = 100
    use_probability: bool = True
    disable: bool = False
    ignore_budget: bool = False
    exclude_recursion: bool = False
    prevent_recursion: bool = False
    delay_until_recursion: int = 0
    match_whole_words: bool | None = None
    case_sensitive: bool | None = None
    group: str = ""
    scan_depth: int | None = None
    triggers: list[str] = field(default_factory=list)
    character_filter_names: list[str] = field(default_factory=list)
    character_filter_tags: list[str] = field(default_factory=list)
    character_filter_exclude: bool = False
    role: str = "system"

    @classmethod
    def from_raw(cls, uid: int, raw: dict[str, Any]) -> "LoreEntry":
        ext = raw.get("extensions") if isinstance(raw.get("extensions"), dict) else {}
        keys = _as_list(raw.get("key") or raw.get("keys"))
        secondary = _as_list(raw.get("keysecondary") or raw.get("secondary_keys"))
        position_value = raw.get("position", ext.get("position", 0))
        if isinstance(position_value, str):
            position = _POSITION_NAMES.get(position_value.strip().lower(), POS_BEFORE)
        else:
            position = _as_int(position_value, POS_BEFORE)
        logic_value = raw.get("selectiveLogic", ext.get("selectiveLogic", LOGIC_AND_ANY))
        if isinstance(logic_value, str):
            logic = _LOGIC_NAMES.get(logic_value.strip().lower(), LOGIC_AND_ANY)
        else:
            logic = _as_int(logic_value, LOGIC_AND_ANY)
        role_value = raw.get("role", ext.get("role", 0))
        role = _ROLE_MAP.get(_as_int(role_value, 0), "system") if not isinstance(role_value, str) else role_value
        enabled = raw.get("enabled", True)
        disable = _as_bool(raw.get("disable", not _as_bool(enabled, True)), False)

        filter_raw = raw.get("characterFilter") or raw.get("character_filter") or {}
        filter_names = _as_list(
            raw.get("characterFilterNames")
            or (filter_raw.get("names") if isinstance(filter_raw, dict) else None)
        )
        filter_tags = _as_list(
            raw.get("characterFilterTags")
            or (filter_raw.get("tags") if isinstance(filter_raw, dict) else None)
        )
        filter_exclude = _as_bool(
            raw.get("characterFilterExclude")
            or (filter_raw.get("isExclude") if isinstance(filter_raw, dict) else False),
            False,
        )

        return cls(
            uid=uid,
            keys=keys,
            secondary_keys=secondary,
            content=str(raw.get("content") or ""),
            comment=str(raw.get("comment") or raw.get("name") or ""),
            constant=_as_bool(raw.get("constant"), False),
            selective_logic=logic,
            position=position,
            depth=_as_int(raw.get("depth", ext.get("depth", 4)), 4),
            order=_as_int(raw.get("order", raw.get("insertion_order", 100)), 100),
            probability=_as_int(raw.get("probability", ext.get("probability", 100)), 100),
            use_probability=_as_bool(raw.get("useProbability", ext.get("useProbability", True)), True),
            disable=disable,
            ignore_budget=_as_bool(raw.get("ignoreBudget"), False),
            exclude_recursion=_as_bool(
                raw.get("excludeRecursion", ext.get("exclude_recursion", False)), False
            ),
            prevent_recursion=_as_bool(
                raw.get("preventRecursion", ext.get("prevent_recursion", False)), False
            ),
            delay_until_recursion=_as_int(
                raw.get("delayUntilRecursion", ext.get("delay_until_recursion", 0)), 0
            ),
            match_whole_words=(
                _as_bool(raw.get("matchWholeWords"), False)
                if raw.get("matchWholeWords") is not None
                else (
                    _as_bool(ext.get("match_whole_words"), False)
                    if ext.get("match_whole_words") is not None
                    else None
                )
            ),
            case_sensitive=(
                _as_bool(raw.get("caseSensitive"), False)
                if raw.get("caseSensitive") is not None
                else (
                    _as_bool(ext.get("case_sensitive"), False)
                    if ext.get("case_sensitive") is not None
                    else None
                )
            ),
            group=str(raw.get("group") or ext.get("group") or ""),
            scan_depth=(
                _as_int(raw.get("scanDepth"), 0) or None
                if raw.get("scanDepth") is not None
                else None
            ),
            triggers=_as_list(raw.get("triggers") or ext.get("triggers")),
            character_filter_names=filter_names,
            character_filter_tags=filter_tags,
            character_filter_exclude=filter_exclude,
            role=role,
        )

    def applies_to_character(self, character_name: str, character_tags: Iterable[str] = ()) -> bool:
        if not self.character_filter_names and not self.character_filter_tags:
            return True
        matched = False
        if self.character_filter_names and character_name in self.character_filter_names:
            matched = True
        if self.character_filter_tags:
            tag_set = set(character_tags)
            if any(tag in tag_set for tag in self.character_filter_tags):
                matched = True
        return matched != self.character_filter_exclude

    def _match_key(self, text: str, key: str) -> bool:
        key = key.strip()
        if not key:
            return False
        parsed = _parse_regex(key)
        if parsed:
            pattern, _ = parsed
            return bool(pattern.search(text))
        haystack = text if self.case_sensitive else text.lower()
        needle = key if self.case_sensitive else key.lower()
        if self.match_whole_words and " " not in needle:
            pattern = re.compile(rf"(?<!\w){re.escape(needle)}(?!\w)", re.UNICODE)
            return bool(pattern.search(haystack))
        return needle in haystack

    def matches_primary(self, text: str) -> bool:
        return any(self._match_key(text, key) for key in self.keys)

    def matches_secondary(self, text: str) -> bool:
        if not self.secondary_keys:
            return True
        results = [self._match_key(text, key) for key in self.secondary_keys]
        if self.selective_logic == LOGIC_AND_ALL:
            return all(results)
        if self.selective_logic == LOGIC_NOT_ALL:
            return not all(results)
        if self.selective_logic == LOGIC_NOT_ANY:
            return not any(results)
        # AND_ANY (default)
        return any(results)


@dataclass
class LoreScanResult:
    before: str = ""
    after: str = ""
    depth_entries: list[dict[str, Any]] = field(default_factory=list)
    activated: list[dict[str, Any]] = field(default_factory=list)
    tokens: int = 0

    @property
    def total_tokens(self) -> int:
        return self.tokens

    def to_dict(self) -> dict[str, Any]:
        return {
            "before": self.before,
            "after": self.after,
            "depth_entries": self.depth_entries,
            "activated": self.activated,
            "tokens": self.tokens,
        }


class LorebookEngine:
    def __init__(
        self,
        entries: list[LoreEntry] | None = None,
        name: str = "",
        rng: random.Random | None = None,
    ) -> None:
        self.entries = entries or []
        self.name = name
        self.rng = rng or random.Random()

    @classmethod
    def from_data(
        cls,
        data: dict[str, Any] | None,
        name: str = "",
        rng: random.Random | None = None,
    ) -> "LorebookEngine":
        if not data:
            return cls([], name=name, rng=rng)
        raw_entries = data.get("entries") if isinstance(data, dict) else None
        entries: list[LoreEntry] = []
        if isinstance(raw_entries, dict):
            for uid_text, raw in raw_entries.items():
                if not isinstance(raw, dict):
                    continue
                uid = _as_int(raw.get("uid", uid_text), len(entries))
                entries.append(LoreEntry.from_raw(uid, raw))
        elif isinstance(raw_entries, list):
            for index, raw in enumerate(raw_entries):
                if isinstance(raw, dict):
                    entries.append(LoreEntry.from_raw(_as_int(raw.get("uid", index), index), raw))
        return cls(entries, name=name, rng=rng)

    @classmethod
    def from_file(
        cls,
        path: str | Path | None,
        rng: random.Random | None = None,
    ) -> "LorebookEngine":
        if not path:
            return cls([], rng=rng)
        path = Path(path)
        if not path.is_file():
            return cls([], name=path.stem, rng=rng)
        data = json.loads(path.read_text(encoding="utf-8"))
        return cls.from_data(data, name=path.stem, rng=rng)

    def merge(self, other: "LorebookEngine") -> "LorebookEngine":
        """Merge entries, keeping uids unique by offsetting duplicates."""
        next_uid = max((entry.uid for entry in self.entries), default=-1) + 1
        seen = {entry.uid for entry in self.entries}
        for entry in other.entries:
            if entry.uid in seen:
                entry.uid = next_uid
                next_uid += 1
            seen.add(entry.uid)
            self.entries.append(entry)
        return self

    @property
    def is_empty(self) -> bool:
        return not self.entries

    def scan(
        self,
        text: str,
        *,
        budget_tokens: int = 1200,
        recursive: bool = True,
        max_recursion: int = 2,
        character_name: str = "",
        character_tags: Iterable[str] = (),
        trigger: str = "normal",
    ) -> LoreScanResult:
        """Activate entries against ``text`` and return positional blocks.

        The scanner is deterministic except for probability rolls, which can be
        seeded by passing a ``random.Random`` to the constructor.
        """
        if not self.entries or not text.strip():
            return LoreScanResult()

        activated: dict[int, LoreEntry] = {}
        used_tokens = 0
        buffer = text
        steps = max_recursion if recursive else 0

        for step in range(steps + 1):
            newly: list[LoreEntry] = []
            for entry in self.entries:
                if entry.uid in activated or entry.disable:
                    continue
                if not entry.content.strip():
                    continue
                if entry.triggers and trigger not in entry.triggers:
                    continue
                if not entry.applies_to_character(character_name, character_tags):
                    continue
                if step > 0 and entry.exclude_recursion:
                    continue
                if entry.delay_until_recursion and step < max(1, entry.delay_until_recursion):
                    continue

                if entry.constant:
                    matched = True
                else:
                    if not entry.keys:
                        continue
                    if not entry.matches_primary(buffer):
                        continue
                    if not entry.matches_secondary(buffer):
                        continue
                    matched = True

                if not matched:
                    continue

                if entry.use_probability and entry.probability < 100:
                    if self.rng.randint(1, 100) > max(0, entry.probability):
                        continue

                entry_tokens = estimate_tokens(entry.content)
                if (
                    budget_tokens > 0
                    and not entry.ignore_budget
                    and used_tokens + entry_tokens > budget_tokens
                ):
                    continue

                used_tokens += entry_tokens
                activated[entry.uid] = entry
                newly.append(entry)

            if not newly or step >= steps:
                break

            # Feed newly activated content back into the scan buffer so entries
            # can chain (ST's recursion). ``prevent_recursion`` entries are not
            # allowed to trigger other entries.
            recursion_text = "\n".join(
                entry.content for entry in newly if not entry.prevent_recursion
            )
            if not recursion_text:
                break
            buffer = f"{buffer}\n{recursion_text}"

        ordered = sorted(activated.values(), key=lambda e: (e.order, e.uid))
        before_parts: list[str] = []
        after_parts: list[str] = []
        depth_entries: list[dict[str, Any]] = []
        activated_meta: list[dict[str, Any]] = []

        for entry in ordered:
            if entry.position == POS_AFTER:
                after_parts.append(entry.content)
            elif entry.position == POS_AT_DEPTH:
                depth_entries.append(
                    {
                        "uid": entry.uid,
                        "content": entry.content,
                        "depth": entry.depth,
                        "role": entry.role,
                        "order": entry.order,
                        "comment": entry.comment,
                    }
                )
            else:
                # AN/EM/outlet positions degrade gracefully to "before" in this
                # lightweight implementation.
                before_parts.append(entry.content)
            activated_meta.append(
                {
                    "uid": entry.uid,
                    "comment": entry.comment,
                    "position": entry.position,
                    "order": entry.order,
                    "tokens": estimate_tokens(entry.content),
                }
            )

        return LoreScanResult(
            before="\n\n".join(before_parts),
            after="\n\n".join(after_parts),
            depth_entries=depth_entries,
            activated=activated_meta,
            tokens=used_tokens,
        )
