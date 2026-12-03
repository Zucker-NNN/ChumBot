"""Configuration loading and validation.

The project deliberately keeps all user-facing settings in one YAML file plus a
small `.env` for secrets.  Paths in the YAML are resolved relative to the
project root, so the app can be started from any working directory.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Literal

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, ConfigDict, Field, field_validator

_ENV_PATTERN = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}")


def _expand_env(value: Any) -> Any:
    """Recursively expand ``${VAR}`` / ``${VAR:-default}`` in config values."""
    if isinstance(value, dict):
        return {k: _expand_env(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_expand_env(v) for v in value]
    if isinstance(value, str):
        def repl(match: re.Match[str]) -> str:
            name, default = match.group(1), match.group(2)
            return os.environ.get(name, default if default is not None else "")

        return _ENV_PATTERN.sub(repl, value)
    return value


class ProviderConfig(BaseModel):
    """One OpenAI-compatible (or mock) LLM endpoint."""

    model_config = ConfigDict(extra="allow")

    type: Literal["openai", "mock"] = "openai"
    base_url: str = ""
    api_key: str = ""
    model: str = "deepseek-chat"
    temperature: float = 0.8
    max_tokens: int = 512
    timeout: float = 60.0
    # Only used by the mock provider; makes streaming look realistic.
    stream_delay: float = 0.02


class AppSettings(BaseModel):
    host: str = "127.0.0.1"
    port: int = 8000
    language: str = "zh"
    log_level: str = "INFO"
    data_dir: str = "data"
    web_dist: str = "web/dist"
    title: str = "AI Companion"


class LLMSettings(BaseModel):
    active: str = "mock"
    providers: dict[str, ProviderConfig] = Field(default_factory=dict)

    @field_validator("providers")
    @classmethod
    def _non_empty(cls, value: dict[str, ProviderConfig]) -> dict[str, ProviderConfig]:
        if not value:
            raise ValueError("llm.providers must contain at least one provider")
        return value


class CharacterSettings(BaseModel):
    active: str = "mili"
    card: str = "config/characters/mili.json"
    vrm: str = "config/models/companion.vrm"


class PromptSettings(BaseModel):
    user_name: str = "你"
    user_persona: str = ""
    style_prompt: str = ""
    max_response_tokens: int = 512


class MemorySettings(BaseModel):
    recent_turns: int = 12
    context_tokens: int = 8192
    summary_every: int = 20
    summary_max_tokens: int = 220
    retrieval: Literal["off", "fts5"] = "fts5"
    retrieval_limit: int = 3


class LorebookSettings(BaseModel):
    active: str = ""
    scan_depth: int = 8
    budget_tokens: int = 1200
    recursive: bool = True
    max_recursion: int = 2


class EmotionSettings(BaseModel):
    enabled: bool = True
    affection_start: int = 20
    trust_start: int = 10
    max_delta_per_turn: int = 3
    daily_decay: int = 1


class OpenAITTSConfig(BaseModel):
    """Optional OpenAI-compatible speech endpoint (also works for SiliconFlow etc.)."""

    model_config = ConfigDict(extra="allow")

    base_url: str = "https://api.openai.com/v1"
    api_key: str = ""
    model: str = "gpt-4o-mini-tts"
    voice: str = "alloy"
    timeout: float = 30.0


class VoiceSettings(BaseModel):
    # auto = Edge -> eSpeak (or gTTS) -> browser (with a Chinese-voice guard)
    tts: Literal["auto", "edge", "piper", "gtts", "espeak", "openai", "browser", "none"] = "auto"
    edge_voice: str = "zh-CN-XiaoxiaoNeural"
    rate: str = "+0%"
    pitch: str = "+0Hz"
    volume: str = "+0%"
    gtts_lang: str = "zh-CN"
    espeak_voice: str = "cmn"
    piper_voice: str = ""
    piper_length_scale: float = 1.0
    piper_noise_scale: float = 0.667
    piper_noise_w_scale: float = 0.8
    piper_speaker: int = 0
    openai: OpenAITTSConfig = OpenAITTSConfig()
    cache_max_files: int = 200
    stt: Literal["browser", "faster_whisper"] = "browser"
    auto_speak: bool = True


class Settings(BaseModel):
    """Fully resolved application settings."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    app: AppSettings = AppSettings()
    llm: LLMSettings
    character: CharacterSettings = CharacterSettings()
    prompt: PromptSettings = PromptSettings()
    memory: MemorySettings = MemorySettings()
    lorebook: LorebookSettings = LorebookSettings()
    emotion: EmotionSettings = EmotionSettings()
    voice: VoiceSettings = VoiceSettings()

    # Resolved at load time; excluded from any API serialization.
    root: Path = Field(default_factory=Path.cwd, exclude=True)
    config_path: Path | None = Field(default=None, exclude=True)

    # ---- resolved convenience paths -------------------------------------
    @property
    def data_dir(self) -> Path:
        return (self.root / self.app.data_dir).resolve()

    @property
    def db_path(self) -> Path:
        return self.data_dir / "companion.db"

    @property
    def audio_cache_dir(self) -> Path:
        return self.data_dir / "audio_cache"

    @property
    def web_dist(self) -> Path:
        return (self.root / self.app.web_dist).resolve()

    @property
    def character_card_path(self) -> Path:
        return (self.root / self.character.card).resolve()

    @property
    def character_vrm_path(self) -> Path:
        return (self.root / self.character.vrm).resolve()

    @property
    def lorebook_path(self) -> Path | None:
        if not self.lorebook.active:
            return None
        return (self.root / self.lorebook.active).resolve()

    @property
    def models_dir(self) -> Path:
        return (self.root / "config" / "models").resolve()

    @property
    def characters_dir(self) -> Path:
        return (self.root / "config" / "characters").resolve()

    @property
    def lorebooks_dir(self) -> Path:
        return (self.root / "config" / "lorebooks").resolve()

    @property
    def active_provider_name(self) -> str:
        override = os.environ.get("AI_COMPANION_LLM", "").strip()
        return override or self.llm.active

    @property
    def provider(self) -> ProviderConfig:
        name = self.active_provider_name
        if name not in self.llm.providers:
            raise KeyError(
                f"llm.active='{name}' is not defined. "
                f"Available: {', '.join(sorted(self.llm.providers))}"
            )
        return self.llm.providers[name]

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.audio_cache_dir.mkdir(parents=True, exist_ok=True)
        self.models_dir.mkdir(parents=True, exist_ok=True)
        self.characters_dir.mkdir(parents=True, exist_ok=True)
        self.lorebooks_dir.mkdir(parents=True, exist_ok=True)

    def public_dict(self) -> dict[str, Any]:
        """Settings that are safe to expose to the browser."""
        return {
            "app": {"title": self.app.title, "language": self.app.language},
            "llm": {
                "active": self.active_provider_name,
                "model": self.provider.model,
                "type": self.provider.type,
            },
            "voice": {
                "tts": self.voice.tts,
                "stt": self.voice.stt,
                "auto_speak": self.voice.auto_speak,
                "edge_voice": self.voice.edge_voice,
                "gtts_lang": self.voice.gtts_lang,
                "espeak_voice": self.voice.espeak_voice,
            },
            "emotion": {"enabled": self.emotion.enabled},
            "memory": {"retrieval": self.memory.retrieval},
        }


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Recursively merge ``override`` into ``base`` (returns a new dict)."""
    result = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def load_settings(config_path: str | Path = "config/config.yaml") -> Settings:
    """Load YAML + `.env` + optional ``config.local.yaml`` overlay."""
    path = Path(config_path).expanduser()
    if not path.is_absolute():
        path = (Path.cwd() / path).resolve()

    root = path.parent.parent
    load_dotenv(root / ".env", override=False)

    with path.open("r", encoding="utf-8") as fh:
        raw = yaml.safe_load(fh) or {}
    local_path = path.with_name("config.local.yaml")
    if local_path.is_file():
        with local_path.open("r", encoding="utf-8") as fh:
            local_raw = yaml.safe_load(fh) or {}
        if isinstance(local_raw, dict):
            raw = _deep_merge(raw, local_raw)
    raw = _expand_env(raw)

    settings = Settings.model_validate(raw)
    settings.root = root
    settings.config_path = path
    settings.ensure_dirs()
    return settings
