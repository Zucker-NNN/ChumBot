"""WebSocket protocol for streaming chat + audio.

Client -> server:
    {"type":"hello","session_id":"...","character_id":"mili"}
    {"type":"user_text","text":"..."}
    {"type":"interrupt"}
    {"type":"set_character","character_id":"..."}
    {"type":"ping"}

Server -> client:
    ready / assistant_start / assistant_delta / sentence / audio /
    state / done / error / interrupted / pong
"""

from __future__ import annotations

import asyncio
import base64
import logging
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.services import BusyError, SessionManager

logger = logging.getLogger(__name__)
router = APIRouter()


@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    await websocket.accept()
    manager: SessionManager = websocket.app.state.manager
    send_lock = asyncio.Lock()
    session_id: str | None = None
    runtime = None

    async def emit(event: dict[str, Any]) -> None:
        async with send_lock:
            await websocket.send_json(event)

    try:
        first = await websocket.receive_json()
        if first.get("type") != "hello":
            await emit({"type": "error", "message": "第一条消息必须是 hello"})
            await websocket.close(code=1008)
            return

        session = manager.get_or_create(
            first.get("session_id"),
            first.get("character_id"),
        )
        session_id = session["id"]
        runtime = manager.ensure_runtime(session_id)
        await emit(manager.ready_payload(session_id))

        while True:
            data = await websocket.receive_json()
            msg_type = data.get("type")

            if msg_type == "ping":
                await emit({"type": "pong"})
                continue

            if msg_type == "hello":
                # Re-hello with session_id=null is how the UI creates a new
                # conversation.  Reuse the existing session only when the id
                # still exists.
                old_session_id = session_id
                session = manager.get_or_create(
                    data.get("session_id"),
                    data.get("character_id"),
                )
                if old_session_id and old_session_id != session["id"]:
                    await manager.drop_runtime(old_session_id)
                session_id = session["id"]
                runtime = manager.ensure_runtime(session_id)
                await emit(manager.ready_payload(session_id))
                continue

            if msg_type == "interrupt":
                cancelled = await runtime.interrupt() if runtime else False
                await emit({"type": "interrupt_ack", "cancelled": cancelled})
                continue

            if msg_type == "set_character":
                if runtime:
                    await runtime.interrupt()
                old_session_id = session_id
                character_id = str(data.get("character_id") or "")
                try:
                    payload = await manager.switch_character(character_id)
                except KeyError as exc:
                    await emit({"type": "error", "message": str(exc)})
                    continue
                if old_session_id:
                    await manager.drop_runtime(old_session_id)
                session_id = payload["session"]["id"]
                runtime = manager.ensure_runtime(session_id)
                await emit(payload)
                continue

            if msg_type == "user_text":
                text = str(data.get("text") or "").strip()
                if not text:
                    await emit({"type": "error", "message": "消息不能为空"})
                    continue
                try:
                    await runtime.start_turn(text, emit)  # type: ignore[union-attr]
                except BusyError as exc:
                    await emit({"type": "error", "message": str(exc)})
                except Exception as exc:  # noqa: BLE001
                    logger.exception("Failed to start turn")
                    await emit({"type": "error", "message": f"启动失败：{exc}"})
                continue

            if msg_type in {"audio", "audio_end"}:
                audio_b64 = data.get("audio") or ""
                if not audio_b64:
                    await emit({"type": "error", "message": "音频为空"})
                    continue
                try:
                    audio = base64.b64decode(audio_b64)
                    text = await manager.asr.transcribe(audio, suffix=".webm")
                except Exception as exc:  # noqa: BLE001
                    await emit({"type": "error", "message": f"语音识别失败：{exc}"})
                    continue
                await emit({"type": "asr_final", "text": text})
                if text.strip():
                    try:
                        await runtime.start_turn(text, emit)  # type: ignore[union-attr]
                    except BusyError as exc:
                        await emit({"type": "error", "message": str(exc)})
                continue

            await emit({"type": "error", "message": f"未知消息类型：{msg_type}"})

    except WebSocketDisconnect:
        logger.info("WebSocket disconnected: %s", session_id)
    except Exception as exc:  # noqa: BLE001
        logger.warning("WebSocket error: %s", exc)
        try:
            await emit({"type": "error", "message": f"连接异常：{exc}"})
        except Exception:
            pass
    finally:
        if runtime:
            await runtime.close()
        if session_id:
            await manager.drop_runtime(session_id)
