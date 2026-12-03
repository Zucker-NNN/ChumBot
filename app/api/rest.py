"""REST endpoints (health, characters, sessions, TTS/ASR helpers)."""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from pydantic import BaseModel

from app.core.llm import LLMAdapter
from app.settings_store import SettingsStore

router = APIRouter(prefix="/api")


def _manager(request: Request):
    manager = getattr(request.app.state, "manager", None)
    if manager is None:
        raise HTTPException(status_code=503, detail="服务尚未初始化")
    return manager


@router.get("/health")
async def health(request: Request) -> dict[str, Any]:
    manager = _manager(request)
    settings = manager.settings
    return {
        "ok": True,
        "version": "0.1.0",
        "provider": settings.active_provider_name,
        "model": settings.provider.model,
        "tts": settings.voice.tts,
        "stt": settings.voice.stt,
        "characters": len(manager.cards),
        "db": str(settings.db_path),
    }


@router.get("/config")
async def config(request: Request) -> dict[str, Any]:
    return _manager(request).settings.public_dict()


@router.get("/characters")
async def characters(request: Request) -> list[dict[str, Any]]:
    return _manager(request).list_characters()


@router.get("/characters/{character_id}")
async def character(character_id: str, request: Request) -> dict[str, Any]:
    manager = _manager(request)
    card = manager.cards.get(character_id)
    if not card:
        raise HTTPException(status_code=404, detail="角色卡不存在")
    data = card.to_dict()
    data.pop("raw", None)
    data["vrm_url"] = manager.vrm_url_for(card)
    return data


@router.get("/models")
async def models(request: Request) -> list[dict[str, str]]:
    return _manager(request).list_models()


@router.get("/lorebooks")
async def lorebooks(request: Request) -> list[dict[str, Any]]:
    manager = _manager(request)
    out: list[dict[str, Any]] = []
    for path in sorted(manager.settings.lorebooks_dir.glob("*.json")):
        out.append({"id": path.stem, "name": path.stem, "path": str(path)})
    return out


def _editable(manager):
    store = SettingsStore(manager.settings)
    return store.editable(
        manager.list_characters(),
        manager.list_models(),
        [
            {"id": path.stem, "path": str(path)}
            for path in sorted(manager.settings.lorebooks_dir.glob("*.json"))
        ],
    )


@router.get("/settings")
async def get_settings(request: Request) -> dict[str, Any]:
    return _editable(_manager(request))


@router.post("/settings")
async def save_settings(payload: dict[str, Any], request: Request) -> dict[str, Any]:
    manager = _manager(request)
    old = manager.settings
    try:
        store = SettingsStore(old)
        new = store.save(payload)
        restart_required = (
            new.app.host != old.app.host or new.app.port != old.app.port
        )
        await manager.apply_settings(new)
        request.app.state.settings = new
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=f"设置保存失败：{exc}") from exc
    return {
        "ok": True,
        "reload": True,
        "restart_required": restart_required,
        "message": "设置已保存，正在重新加载。",
        "settings": _editable(manager),
    }


@router.post("/settings/test-llm")
async def test_llm(request: Request) -> dict[str, Any]:
    manager = _manager(request)
    adapter = LLMAdapter(manager.settings.provider)
    try:
        reply = await adapter.complete(
            [
                {
                    "role": "system",
                    "content": "你是一个连接测试助手。只回复一句简短中文。",
                },
                {"role": "user", "content": "请回复：连接成功。"},
            ],
            max_tokens=32,
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "ok": True,
        "provider": manager.settings.active_provider_name,
        "model": manager.settings.provider.model,
        "reply": reply,
    }


class TestTTSBody(BaseModel):
    text: str = "你好，我是米莉。测试一下语音。"


@router.post("/settings/test-tts")
async def test_tts(body: TestTTSBody, request: Request) -> dict[str, Any]:
    manager = _manager(request)
    payload = await manager.tts.synthesize_base64(body.text)
    if not payload:
        raise HTTPException(
            status_code=503,
            detail="当前 TTS 链没有产出音频；请改选 Edge/eSpeak/OpenAI TTS，或安装 espeak-ng。",
        )
    audio, mime = payload
    return {
        "ok": True,
        "audio": audio,
        "mime": mime,
        "providers": getattr(manager.tts, "provider_names", []),
    }


@router.get("/settings/voices")
async def voices() -> dict[str, Any]:
    return {
        "edge": [
            {"id": "zh-CN-XiaoxiaoNeural", "label": "晓晓（女，温柔）"},
            {"id": "zh-CN-XiaoyiNeural", "label": "晓伊（女，活泼）"},
            {"id": "zh-CN-YunxiNeural", "label": "云希（男，年轻）"},
            {"id": "zh-CN-YunjianNeural", "label": "云健（男，沉稳）"},
            {"id": "zh-TW-HsiaoChenNeural", "label": "曉臻（台湾，女）"},
            {"id": "ja-JP-NanamiNeural", "label": "七海（日语，女）"},
            {"id": "en-US-AvaMultilingualNeural", "label": "Ava（英语/多语）"},
        ],
        "espeak": [
            {"id": "cmn", "label": "普通话（cmn）"},
            {"id": "yue", "label": "粤语（yue）"},
            {"id": "en-us", "label": "英语（en-us）"},
        ],
    }


@router.get("/voice-packs")
async def voice_packs(request: Request) -> dict[str, Any]:
    manager = _manager(request)
    return {
        "packs": manager.voice_packs.list(),
        "installed": manager.voice_packs.installed_piper_voices(),
        "directory": "data/voice_packs/piper",
    }


@router.post("/voice-packs/{pack_id}/install")
async def install_voice_pack(pack_id: str, request: Request) -> dict[str, Any]:
    manager = _manager(request)
    try:
        return manager.voice_packs.start_install(pack_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/voice-packs/{pack_id}/status")
async def voice_pack_status(pack_id: str, request: Request) -> dict[str, Any]:
    manager = _manager(request)
    return manager.voice_packs.status(pack_id)


@router.get("/sessions")
async def sessions(request: Request) -> list[dict[str, Any]]:
    manager = _manager(request)
    rows = manager.db.list_sessions()
    for row in rows:
        card = manager.cards.get(row["character_id"])
        row["character_name"] = card.name if card else row["character_id"]
    return rows


class CreateSessionBody(BaseModel):
    character_id: str | None = None


@router.post("/sessions")
async def create_session(body: CreateSessionBody, request: Request) -> dict[str, Any]:
    manager = _manager(request)
    try:
        session = manager.create_session(body.character_id)
        return manager.ready_payload(session["id"])
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/sessions/{session_id}/messages")
async def messages(session_id: str, request: Request, limit: int = 100) -> list[dict[str, Any]]:
    manager = _manager(request)
    if not manager.db.get_session(session_id):
        raise HTTPException(status_code=404, detail="会话不存在")
    return manager.db.get_messages(session_id, limit=min(max(limit, 1), 200))


@router.get("/sessions/{session_id}/state")
async def state(session_id: str, request: Request) -> dict[str, Any]:
    manager = _manager(request)
    if not manager.db.get_session(session_id):
        raise HTTPException(status_code=404, detail="会话不存在")
    return manager.emotion.public_state(session_id)


class TTSBody(BaseModel):
    text: str


@router.post("/tts")
async def tts(body: TTSBody, request: Request) -> dict[str, Any]:
    manager = _manager(request)
    text = body.text.strip()
    if not text:
        raise HTTPException(status_code=400, detail="text 不能为空")
    payload = await manager.tts.synthesize_base64(text)
    if not payload:
        raise HTTPException(status_code=503, detail="TTS 不可用（检查 edge-tts/网络）")
    audio, mime = payload
    return {"audio": audio, "mime": mime, "text": text}


@router.post("/asr")
async def asr(request: Request, file: UploadFile = File(...)) -> dict[str, Any]:
    manager = _manager(request)
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="空音频")
    if len(content) > 20 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="音频过大（上限 20MB）")
    try:
        text = await manager.asr.transcribe(content, suffix=Path(file.filename or "audio.webm").suffix)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {"text": text}


@router.post("/sessions/{session_id}/interrupt")
async def interrupt(session_id: str, request: Request) -> dict[str, Any]:
    manager = _manager(request)
    try:
        runtime = manager.ensure_runtime(session_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    cancelled = await runtime.interrupt()
    return {"ok": True, "cancelled": cancelled}
