"""SillyTavern Character Card V2/V3 loader.

Supports:
* ``.json`` cards (V1 flat, V2/V3 with a ``data`` object)
* ``.png`` cards with ``chara`` / ``ccv3`` tEXt/zTXt/iTXt metadata
* ``.charx`` archives containing ``card.json``

The normalized :class:`CharacterCard` is what the rest of the app consumes, so
the prompt builder never has to care which card format the user supplied.
"""

from __future__ import annotations

import base64
import json
import re
import struct
import zipfile
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

_PNG_SIG = b"\x89PNG\r\n\x1a\n"
_MACRO_RE = re.compile(r"\{\{(char|user)\}\}|<(BOT|USER)>", re.IGNORECASE)


def _decode_card_text(raw: str) -> dict[str, Any]:
    """Card metadata is base64(JSON); tolerate raw JSON and whitespace."""
    raw = raw.strip()
    candidates: list[str] = []
    try:
        candidates.append(base64.b64decode(raw, validate=False).decode("utf-8"))
    except Exception:
        pass
    candidates.append(raw)
    for candidate in candidates:
        try:
            value = json.loads(candidate)
            if isinstance(value, dict):
                return value
        except json.JSONDecodeError:
            continue
    raise ValueError("PNG metadata does not contain valid base64 JSON card data")


def _read_png_card(data: bytes) -> dict[str, Any]:
    if not data.startswith(_PNG_SIG):
        raise ValueError("Not a PNG file")
    pos = len(_PNG_SIG)
    found: dict[str, str] = {}
    while pos + 8 <= len(data):
        (length,) = struct.unpack(">I", data[pos : pos + 4])
        chunk_type = data[pos + 4 : pos + 8]
        chunk_data = data[pos + 8 : pos + 8 + length]
        pos += 12 + length  # length + type + data + crc
        if chunk_type == b"IEND":
            break
        try:
            if chunk_type == b"tEXt":
                keyword, text = chunk_data.split(b"\x00", 1)
                found[keyword.decode("latin-1").lower()] = text.decode("utf-8", "replace")
            elif chunk_type == b"zTXt":
                keyword, rest = chunk_data.split(b"\x00", 1)
                _method, compressed = rest.split(b"\x00", 1)
                found[keyword.decode("latin-1").lower()] = zlib.decompress(compressed).decode(
                    "utf-8", "replace"
                )
            elif chunk_type == b"iTXt":
                keyword, rest = chunk_data.split(b"\x00", 1)
                comp_flag = rest[0]
                rest = rest[2:]  # compression flag + method
                _lang, rest = rest.split(b"\x00", 1)
                _translated, text = rest.split(b"\x00", 1)
                if comp_flag:
                    text = zlib.decompress(text)
                found[keyword.decode("latin-1").lower()] = text.decode("utf-8", "replace")
        except Exception:
            # A malformed optional chunk should not make the whole card unusable.
            continue
    if "ccv3" in found:
        return _decode_card_text(found["ccv3"])
    if "chara" in found:
        return _decode_card_text(found["chara"])
    raise ValueError("PNG has no 'chara' or 'ccv3' metadata chunk")


def _read_charx_card(path: Path) -> dict[str, Any]:
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        for name in ("card.json", "character.json"):
            if name in names:
                return json.loads(archive.read(name).decode("utf-8"))
        for name in names:
            if name.lower().endswith(".json"):
                try:
                    value = json.loads(archive.read(name).decode("utf-8"))
                    if isinstance(value, dict):
                        return value
                except Exception:
                    continue
    raise ValueError("charx archive contains no card.json")


def read_card_file(path: str | Path) -> dict[str, Any]:
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".json":
        return json.loads(path.read_text(encoding="utf-8"))
    if suffix == ".png":
        return _read_png_card(path.read_bytes())
    if suffix == ".charx":
        return _read_charx_card(path)
    raise ValueError(f"Unsupported character card format: {suffix}")


@dataclass
class DepthPrompt:
    prompt: str = ""
    depth: int = 4
    role: str = "system"


@dataclass
class CharacterCard:
    id: str
    name: str
    description: str = ""
    personality: str = ""
    scenario: str = ""
    first_mes: str = ""
    mes_example: str = ""
    system_prompt: str = ""
    post_history_instructions: str = ""
    creator_notes: str = ""
    tags: list[str] = field(default_factory=list)
    alternate_greetings: list[str] = field(default_factory=list)
    character_book: dict[str, Any] | None = None
    depth_prompt: DepthPrompt = field(default_factory=DepthPrompt)
    avatar: str = ""
    vrm: str = ""
    raw: dict[str, Any] = field(default_factory=dict)
    source_path: str = ""

    def render(self, text: str, user_name: str) -> str:
        """Substitute the common ST/Pygmalion macros used in cards."""
        if not text:
            return ""

        def repl(match: re.Match[str]) -> str:
            key = (match.group(1) or match.group(2) or "").lower()
            return self.name if key in {"char", "bot"} else user_name

        return _MACRO_RE.sub(repl, text)

    def greeting(self, user_name: str = "你", index: int | None = None) -> str:
        if index is not None and 0 <= index < len(self.alternate_greetings):
            return self.render(self.alternate_greetings[index], user_name)
        return self.render(self.first_mes, user_name)

    def summary(self) -> str:
        text = self.description or self.personality or self.scenario
        text = re.sub(r"\s+", " ", text).strip()
        return text[:180]

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "personality": self.personality,
            "scenario": self.scenario,
            "first_mes": self.first_mes,
            "mes_example": self.mes_example,
            "system_prompt": self.system_prompt,
            "post_history_instructions": self.post_history_instructions,
            "creator_notes": self.creator_notes,
            "tags": self.tags,
            "alternate_greetings": self.alternate_greetings,
            "character_book": self.character_book,
            "depth_prompt": {
                "prompt": self.depth_prompt.prompt,
                "depth": self.depth_prompt.depth,
                "role": self.depth_prompt.role,
            },
            "avatar": self.avatar,
            "vrm": self.vrm,
            "source_path": self.source_path,
            "raw": self.raw,
        }


def normalize_card(data: dict[str, Any], card_id: str) -> CharacterCard:
    spec = str(data.get("spec", "")).lower()
    if spec in {"chara_card_v2", "chara_card_v3"} or isinstance(data.get("data"), dict):
        payload = data.get("data") or {}
    else:
        payload = data

    extensions = payload.get("extensions") or {}
    if not isinstance(extensions, dict):
        extensions = {}
    depth_raw = extensions.get("depth_prompt") or {}
    if not isinstance(depth_raw, dict):
        depth_raw = {}
    depth = DepthPrompt(
        prompt=str(depth_raw.get("prompt", "")),
        depth=int(depth_raw.get("depth", 4) or 4),
        role=str(depth_raw.get("role", "system") or "system"),
    )
    book = payload.get("character_book")
    if isinstance(book, list):
        book = {"entries": book}
    if not isinstance(book, dict):
        book = None

    tags = payload.get("tags") or []
    if isinstance(tags, str):
        tags = [t.strip() for t in tags.split(",") if t.strip()]
    greetings = payload.get("alternate_greetings") or []
    if isinstance(greetings, str):
        greetings = [greetings]

    return CharacterCard(
        id=card_id,
        name=str(payload.get("name") or data.get("name") or card_id),
        description=str(payload.get("description") or ""),
        personality=str(payload.get("personality") or ""),
        scenario=str(payload.get("scenario") or ""),
        first_mes=str(payload.get("first_mes") or ""),
        mes_example=str(payload.get("mes_example") or ""),
        system_prompt=str(payload.get("system_prompt") or ""),
        post_history_instructions=str(payload.get("post_history_instructions") or ""),
        creator_notes=str(payload.get("creator_notes") or payload.get("creatorcomment") or ""),
        tags=[str(t) for t in tags],
        alternate_greetings=[str(g) for g in greetings],
        character_book=book,
        depth_prompt=depth,
        avatar=str(payload.get("avatar") or data.get("avatar") or ""),
        vrm=str(extensions.get("vrm") or ""),
        raw=data,
    )


def load_card(path: str | Path) -> CharacterCard:
    path = Path(path)
    data = read_card_file(path)
    card = normalize_card(data, path.stem)
    card.source_path = str(path.resolve())
    return card


def discover_cards(directory: str | Path) -> list[CharacterCard]:
    directory = Path(directory)
    if not directory.is_dir():
        return []
    cards: list[CharacterCard] = []
    for path in sorted(directory.iterdir()):
        if path.suffix.lower() not in {".json", ".png", ".charx"}:
            continue
        try:
            cards.append(load_card(path))
        except Exception:
            # A broken card should not prevent the app from starting.
            continue
    return cards
