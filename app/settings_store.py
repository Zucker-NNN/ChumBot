"""Editable settings persisted to ``config/config.local.yaml``.

The base ``config/config.yaml`` is kept as a documented default.  The UI writes
only an overlay, so comments and upstream defaults stay intact.  API keys are
written to ``.env`` rather than YAML (and masked when read back).
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml

from app.config import Settings, _deep_merge, load_settings

PROVIDER_ENV = {
    "deepseek": "DEEPSEEK_API_KEY",
    "openai_compatible": "OPENAI_API_KEY",
}
TTS_ENV = {"openai": "OPENAI_API_KEY"}


def _mask(value: str) -> str:
    if not value:
        return ""
    return value[:4] + "…" + value[-4:] if len(value) > 10 else "已配置"


def _update_env(path: Path, updates: dict[str, str]) -> None:
    path.touch(exist_ok=True)
    lines = path.read_text(encoding="utf-8").splitlines()
    remaining = {k: v for k, v in updates.items() if v}
    for index, line in enumerate(lines):
        if "=" not in line or line.lstrip().startswith("#"):
            continue
        key = line.split("=", 1)[0].strip()
        if key in remaining:
            lines[index] = f"{key}={remaining.pop(key)}"
    for key, value in remaining.items():
        lines.append(f"{key}={value}")
    path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    os.environ.update({k: v for k, v in updates.items() if v})


class SettingsStore:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.root = settings.root
        base = settings.config_path or (self.root / "config" / "config.yaml")
        self.local_path = Path(base).with_name("config.local.yaml")

    # ------------------------------------------------------------------
    # read
    # ------------------------------------------------------------------
    def editable(self, characters: list[dict[str, Any]], models: list[dict[str, Any]], lorebooks: list[dict[str, Any]]) -> dict[str, Any]:
        s = self.settings
        providers: dict[str, Any] = {}
        for name, provider in s.llm.providers.items():
            providers[name] = {
                "type": provider.type,
                "base_url": provider.base_url,
                "model": provider.model,
                "temperature": provider.temperature,
                "max_tokens": provider.max_tokens,
                "timeout": provider.timeout,
                "has_api_key": bool(provider.api_key),
                "api_key_hint": _mask(provider.api_key),
            }
        return {
            "llm": {"active": s.active_provider_name, "providers": providers},
            "character": {
                "active": s.character.active,
                "card": s.character.card,
                "vrm": s.character.vrm,
                "cards": [
                    {
                        "id": c["id"],
                        "name": c["name"],
                        "card_path": self._relative(c.get("source_path") or c.get("card_path") or ""),
                    }
                    for c in characters
                ],
                "models": [
                    {"name": m["name"], "url": m["url"], "path": m.get("path", "")}
                    for m in models
                ],
            },
            "prompt": s.prompt.model_dump(),
            "memory": s.memory.model_dump(),
            "lorebook": {
                **s.lorebook.model_dump(),
                "available": [
                    {"id": item["id"], "path": self._relative(item["path"])} for item in lorebooks
                ],
            },
            "emotion": s.emotion.model_dump(),
            "voice": {
                **s.voice.model_dump(exclude={"openai"}),
                "openai": {
                    "base_url": s.voice.openai.base_url,
                    "model": s.voice.openai.model,
                    "voice": s.voice.openai.voice,
                    "timeout": s.voice.openai.timeout,
                    "has_api_key": bool(s.voice.openai.api_key),
                    "api_key_hint": _mask(s.voice.openai.api_key),
                },
            },
            "app": s.app.model_dump(),
        }

    def _relative(self, value: str) -> str:
        if not value:
            return ""
        try:
            return str(Path(value).resolve().relative_to(self.root))
        except Exception:
            return value

    # ------------------------------------------------------------------
    # write
    # ------------------------------------------------------------------
    def save(self, payload: dict[str, Any]) -> Settings:
        local: dict[str, Any] = {}
        if self.local_path.is_file():
            raw = yaml.safe_load(self.local_path.read_text(encoding="utf-8")) or {}
            if isinstance(raw, dict):
                local = raw

        allowed = {"llm", "character", "prompt", "memory", "lorebook", "emotion", "voice", "app"}
        update: dict[str, Any] = {k: v for k, v in payload.items() if k in allowed and isinstance(v, dict)}

        # Never persist raw secrets in YAML.
        if "llm" in update:
            update["llm"].pop("api_keys", None)
            for provider in (update["llm"].get("providers") or {}).values():
                if isinstance(provider, dict):
                    provider.pop("api_key", None)
                    provider.pop("has_api_key", None)
                    provider.pop("api_key_hint", None)
        if "voice" in update and isinstance(update["voice"].get("openai"), dict):
            for key in ("api_key", "has_api_key", "api_key_hint"):
                update["voice"]["openai"].pop(key, None)
        if "character" in update:
            update["character"] = {
                k: v for k, v in update["character"].items() if k in {"active", "card", "vrm"}
            }
        if "lorebook" in update:
            update["lorebook"].pop("available", None)

        merged = _deep_merge(local, update)
        self.local_path.write_text(
            yaml.safe_dump(merged, allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )

        keys = payload.get("api_keys") or {}
        if isinstance(keys, dict):
            clean = {str(k): str(v) for k, v in keys.items() if str(v).strip()}
            if clean:
                _update_env(self.root / ".env", clean)

        # A UI choice should win over a stale environment override.
        if "llm" in update and update["llm"].get("active"):
            os.environ.pop("AI_COMPANION_LLM", None)

        return load_settings(self.settings.config_path or (self.root / "config" / "config.yaml"))
