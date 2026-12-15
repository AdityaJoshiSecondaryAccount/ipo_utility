import logging
import os
import hmac
from pathlib import Path
from contextlib import asynccontextmanager
from typing import Optional
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import text

from .config import settings
from .database import init_db, engine, AsyncSessionLocal
from .websocket_manager import manager
from .routes import webhook, conversations, media

# Configure structured logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger("WAB_Inbox")

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Initializing IPO Utility WhatsApp Inbox Database...")
    await init_db()
    try:
        from .database import AsyncSessionLocal
        from .models import Conversation, Message
        from sqlalchemy import select, desc
        async with AsyncSessionLocal() as session:
            convs_res = await session.execute(select(Conversation))
            for conv in convs_res.scalars().all():
                last_msg_res = await session.execute(
                    select(Message)
                    .where(Message.conversation_id == conv.id)
                    .order_by(desc(Message.timestamp), desc(Message.id))
                    .limit(1)
                )
                last_msg = last_msg_res.scalar_one_or_none()
                if last_msg:
                    new_text = last_msg.text or f"[{last_msg.message_type.capitalize()}]"
                    if conv.last_message_text != new_text:
                        conv.last_message_text = new_text
                        conv.last_message_time = last_msg.timestamp
                        conv.last_message_status = last_msg.status
                elif conv.last_message_text is not None:
                    conv.last_message_text = None
                    conv.last_message_status = "sent"
            await session.commit()
            logger.info("Conversation latest messages synchronized.")
    except Exception as e:
        logger.warning(f"Could not auto-sync conversation last messages: {e}")

    logger.info("IPO Utility WhatsApp Inbox running on http://localhost:%s", settings.PORT)
    yield
    logger.info("Shutting down IPO Utility WhatsApp Inbox...")
    await engine.dispose()

app = FastAPI(
    title="IPO Utility WhatsApp Inbox API",
    version="1.0.0",
    lifespan=lifespan
)

# CORS configuration
_ALLOWED_ORIGINS = [
    "http://localhost:8000",
    "http://127.0.0.1:8000",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "https://hostinger.ipoutility.in",
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


_PUBLIC_CHAT_API_PREFIXES = (
    "/chat-api/webhook",
    "/chat-api/whatsapp/webhook",
    "/chat-api/flow-endpoint",
    "/chat-api/whatsapp/flow-endpoint",
)


def _extract_django_user_id(session_data: str) -> Optional[int]:
    """Extracts _auth_user_id from a verified Django django_session.session_data string."""
    if not session_data:
        return None
    try:
        import base64
        import json as _json
        import zlib
        raw = session_data
        decompress = raw.startswith(".")
        if decompress:
            raw = raw[1:]
        # Django signing.b64_decode uses urlsafe_b64decode without padding
        b64_part = raw.split(":")[0]
        padded = b64_part + "=" * (-len(b64_part) % 4)
        payload = base64.urlsafe_b64decode(padded)
        if decompress:
            payload = zlib.decompress(payload)
        data = _json.loads(payload.decode("utf-8"))
        uid = data.get("_auth_user_id")
        return int(uid) if uid is not None else None
    except Exception:
        return None


@app.middleware("http")
async def require_django_session_or_internal_secret(request: Request, call_next):
    path = request.url.path
    if request.method == "OPTIONS" or not path.startswith("/chat-api/"):
        return await call_next(request)
    if any(path.startswith(p) for p in _PUBLIC_CHAT_API_PREFIXES):
        return await call_next(request)

    internal_secret = request.headers.get("X-Internal-Secret", "")
    expected_secret = settings.INTERNAL_API_SECRET or settings.WHATSAPP_APP_SECRET
    if expected_secret and internal_secret and hmac.compare_digest(internal_secret, expected_secret):
        return await call_next(request)

    session_key = request.cookies.get("sessionid", "")
    if session_key:
        try:
            from datetime import datetime, timezone
            async with AsyncSessionLocal() as sess:
                res = await sess.execute(
                    text("SELECT session_data FROM django_session WHERE session_key = :sk AND expire_date > :now LIMIT 1"),
                    {"sk": session_key, "now": datetime.now(timezone.utc).replace(tzinfo=None)},
                )
                s_data = res.scalar_one_or_none()
                if s_data is not None:
                    request.state.broker_id = _extract_django_user_id(s_data)
                    return await call_next(request)
        except Exception as exc:
            logger.warning(f"Session auth check failed: {exc}")

    return JSONResponse({"detail": "Authentication required"}, status_code=401)

# Register backend API and webhook routes
app.include_router(webhook.router)
app.include_router(conversations.router)
app.include_router(media.router)

UPLOAD_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "uploads", "media")
os.makedirs(UPLOAD_DIR, exist_ok=True)
app.mount("/chat-api/media/local", StaticFiles(directory=UPLOAD_DIR), name="local_media")

# WebSocket endpoint for real-time live inbox updates
@app.websocket("/chat-api/ws")
async def websocket_endpoint(websocket: WebSocket, broker_id: Optional[int] = Query(None)):
    resolved_broker_id: Optional[int] = None
    sk = websocket.cookies.get("sessionid", "")
    if sk:
        try:
            from datetime import datetime, timezone
            async with AsyncSessionLocal() as sess:
                res = await sess.execute(
                    text("SELECT session_data FROM django_session WHERE session_key = :sk AND expire_date > :now LIMIT 1"),
                    {"sk": sk, "now": datetime.now(timezone.utc).replace(tzinfo=None)},
                )
                s_data = res.scalar_one_or_none()
                if s_data:
                    resolved_broker_id = _extract_django_user_id(s_data)
        except Exception:
            resolved_broker_id = None

    if resolved_broker_id is None:
        logger.warning("Rejected unauthenticated WebSocket connection on /chat-api/ws")
        await websocket.close(code=4401)
        return

    await manager.connect(websocket, broker_id=resolved_broker_id)
    try:
        while True:
            data = await websocket.receive_text()
            if data == "ping":
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        manager.disconnect(websocket)
    except Exception as e:
        logger.warning(f"WebSocket client error: {e}")
        manager.disconnect(websocket)

# Serve built frontend static assets if available
FRONTEND_DIST = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"
if FRONTEND_DIST.exists():
    app.mount("/chat/assets", StaticFiles(directory=str(FRONTEND_DIST / "assets")), name="assets")

    @app.get("/chat/{full_path:path}")
    async def serve_spa(full_path: str):
        file_path = FRONTEND_DIST / full_path
        if file_path.exists() and file_path.is_file():
            return FileResponse(file_path)
        return FileResponse(FRONTEND_DIST / "index.html")

    @app.get("/chat")
    async def serve_spa_root():
        return FileResponse(FRONTEND_DIST / "index.html")
else:
    @app.get("/")
    async def root():
        return {
            "service": "IPO Utility WhatsApp Business Inbox",
            "status": "online",
            "phone_number_id": settings.WHATSAPP_PHONE_NUMBER_ID
        }

        


