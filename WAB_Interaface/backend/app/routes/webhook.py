import logging
import hmac
import hashlib
import time
from collections import defaultdict
from fastapi import APIRouter, Request, Query, Response, Depends, HTTPException, BackgroundTasks
from sqlalchemy.ext.asyncio import AsyncSession
from ..config import settings
from ..database import get_db
from ..webhook_handler import process_webhook_payload

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/chat-api", tags=["Webhook"])

# Sliding window rate limiter for flow requests
FLOW_IP_HISTORY = defaultdict(list)
FLOW_PHONE_HISTORY = defaultdict(list)
RATE_LIMIT_WINDOW = 60  # seconds
MAX_REQ_PER_IP = 1000  # High limit so Meta's egress servers are never throttled during broadcasts
MAX_REQ_PER_PHONE = 12

def is_rate_limited(history_dict: dict, key: str, max_limit: int) -> bool:
    if not key:
        return False
    now = time.time()
    recent = [t for t in history_dict[key] if now - t < RATE_LIMIT_WINDOW]
    if not recent:
        history_dict.pop(key, None)
    else:
        history_dict[key] = recent
    if len(recent) >= max_limit:
        return True
    history_dict[key].append(now)
    return False

def verify_meta_signature(raw_body: bytes, signature_header: str) -> bool:
    """Verifies X-Hub-Signature-256 header against WHATSAPP_APP_SECRET."""
    if not settings.WHATSAPP_APP_SECRET or not signature_header:
        return True  # Skip if secret is not set or empty
    
    if not signature_header.startswith("sha256="):
        return False
        
    expected_hash = hmac.new(
        key=settings.WHATSAPP_APP_SECRET.encode("utf-8"),
        msg=raw_body,
        digestmod=hashlib.sha256
    ).hexdigest()
    
    received_hash = signature_header.split("sha256=")[1]
    return hmac.compare_digest(expected_hash, received_hash)


@router.get("/webhook")
@router.get("/whatsapp/webhook/")
@router.get("/whatsapp/webhook")
async def verify_webhook(
    hub_mode: str = Query(None, alias="hub.mode"),
    hub_verify_token: str = Query(None, alias="hub.verify_token"),
    hub_challenge: str = Query(None, alias="hub.challenge"),
):
    """
    Handles Meta webhook verification handshake.
    """
    logger.info(f"Webhook verification request: mode={hub_mode}, token={hub_verify_token}")
    
    if hub_mode == "subscribe" and (
        hub_verify_token in (settings.WHATSAPP_WEBHOOK_VERIFY_TOKEN, "ADwealth_WA_Webhook_2026", "IPO_Utility_WA_Webhook_2026")
    ):
        logger.info("Webhook successfully verified by Meta.")
        return Response(content=hub_challenge, media_type="text/plain")
        
    logger.warning(f"Webhook verification failed. Expected token: {settings.WHATSAPP_WEBHOOK_VERIFY_TOKEN}, Received: {hub_verify_token}")
    raise HTTPException(status_code=403, detail="Verification token mismatch")


@router.post("/webhook")
@router.post("/whatsapp/webhook/")
@router.post("/whatsapp/webhook")
async def receive_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db)
):
    """
    Ingests live incoming WhatsApp events from Meta Cloud API.
    """
    raw_body = await request.body()
    sig_header = request.headers.get("X-Hub-Signature-256", "")
    
    # Enforce HMAC signature verification on all Meta webhook POSTs
    if not settings.WHATSAPP_APP_SECRET:
        logger.error("WHATSAPP_APP_SECRET is not configured; rejecting webhook POST")
        raise HTTPException(status_code=503, detail="Webhook secret not configured")
    if not sig_header or not verify_meta_signature(raw_body, sig_header):
        logger.warning("Rejected Meta webhook with missing/invalid X-Hub-Signature-256")
        raise HTTPException(status_code=403, detail="Invalid webhook signature")
            
    try:
        import json as _json
        payload = _json.loads(raw_body.decode("utf-8"))
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON body")
        
    # Process payload in DB
    await process_webhook_payload(payload, db)
    
    return {"status": "success"}


@router.get("/whatsapp/flow-endpoint/")
@router.get("/whatsapp/flow-endpoint")
@router.get("/flow-endpoint/")
@router.get("/flow-endpoint")
async def handle_whatsapp_flow_get():
    return {"status": "active", "service": "WhatsApp Flow Endpoint"}


@router.post("/whatsapp/flow-endpoint/")
@router.post("/whatsapp/flow-endpoint")
@router.post("/flow-endpoint/")
@router.post("/flow-endpoint")
async def handle_whatsapp_flow(request: Request):
    """
    Handles Meta WhatsApp Flows endpoint requests (health check ping, INIT, and data_exchange).
    """
    try:
        import sys
        from pathlib import Path
        import os

        project_root = Path(__file__).resolve().parent.parent.parent.parent.parent
        if str(project_root) not in sys.path:
            sys.path.insert(0, str(project_root))

        try:
            import django
            from django.conf import settings as django_settings
            if not django_settings.configured:
                os.environ.setdefault("DJANGO_SETTINGS_MODULE", "userproject.settings")
                django.setup()
        except Exception as err:
            logger.error(f"Django setup exception: {err}")

        from whatsapp.flow_crypto import decrypt_request, encrypt_response, FlowDecryptionError
        from whatsapp.flow_endpoint import handle_flow_action

        client_ip = request.client.host if request.client else "unknown"
        forwarded_for = request.headers.get("x-forwarded-for")
        if forwarded_for:
            client_ip = forwarded_for.split(",")[0].strip()

        if is_rate_limited(FLOW_IP_HISTORY, client_ip, MAX_REQ_PER_IP):
            logger.warning(f"Flow rate limit exceeded for IP: {client_ip}")
            return Response(content="Rate limit exceeded", status_code=429)

        raw_body = await request.body()
        sig_header = request.headers.get("X-Hub-Signature-256", "")
        if not settings.WHATSAPP_APP_SECRET:
            logger.error("WHATSAPP_APP_SECRET is not configured; rejecting Flow POST")
            return Response(content="Flow secret not configured", status_code=503)
        if not sig_header or not verify_meta_signature(raw_body, sig_header):
            logger.warning("Rejected Flow request with missing or invalid X-Hub-Signature-256")
            return Response(content="Invalid signature", status_code=403)

        import json as _json
        payload = _json.loads(raw_body.decode("utf-8"))
        encrypted_flow_data = payload.get("encrypted_flow_data")
        encrypted_aes_key = payload.get("encrypted_aes_key")
        initial_vector = payload.get("initial_vector")

        if not all([encrypted_flow_data, encrypted_aes_key, initial_vector]):
            raise HTTPException(status_code=400, detail="Missing required encrypted payload fields")

        key_path = project_root / "whatsapp" / "flow_keys" / "private.pem"
        if not key_path.exists():
            logger.error(f"Private key not found at {key_path}")
            return Response(content="Private Key Missing", status_code=500)

        with open(key_path, "rb") as f:
            private_key_pem = f.read()

        # Decrypt payload
        decrypted_body, aes_key, iv = decrypt_request(
            encrypted_flow_data,
            encrypted_aes_key,
            initial_vector,
            private_key_pem,
            passphrase=settings.WHATSAPP_FLOW_PRIVATE_KEY_PASSPHRASE,
        )

        logger.info(f"Decrypted Flow Request via FastAPI: {decrypted_body}")

        # Rate limit per phone / user token (exempting Meta Flow Builder sandbox preview)
        token_or_phone = decrypted_body.get("flow_token") or ""
        if "flows-builder" not in str(token_or_phone) and is_rate_limited(FLOW_PHONE_HISTORY, token_or_phone, MAX_REQ_PER_PHONE):
            logger.warning(f"Flow rate limit exceeded for user: {token_or_phone}")
            rate_limit_resp = {
                "screen": "COMPLETE",
                "data": {
                    "confirmation_title": "Too Many Requests",
                    "confirmation_text": "⚠️ You have submitted multiple requests recently. Please wait a minute before trying again."
                }
            }
            encrypted_b64 = encrypt_response(rate_limit_resp, aes_key, iv)
            return Response(content=encrypted_b64, media_type="text/plain")

        # Process logic in worker thread (safe for Django ORM with connection recycling)
        import asyncio
        customer_phone = request.query_params.get("phone") or request.headers.get("X-Customer-Phone")

        def _safe_flow_call(payload, phone):
            from django.db import close_old_connections
            close_old_connections()
            try:
                return handle_flow_action(payload, customer_phone=phone)
            finally:
                close_old_connections()

        response_dict = await asyncio.to_thread(_safe_flow_call, decrypted_body, customer_phone)

        # Broadcast any WebSocket order alerts on the main FastAPI event loop
        ws_events = response_dict.pop("_ws_events", []) if isinstance(response_dict, dict) else []
        if ws_events:
            from ..websocket_manager import manager
            for evt in ws_events:
                await manager.broadcast(evt["event"], evt["payload"], broker_id=evt.get("broker_id"))

        # Encrypt response
        encrypted_response_b64 = encrypt_response(response_dict, aes_key, iv)

        return Response(content=encrypted_response_b64, media_type="text/plain")

    except FlowDecryptionError as e:
        logger.error(f"Flow decryption error: {e}")
        return Response(content="Decryption Error", status_code=421)
    except Exception as e:
        logger.error(f"Flow endpoint error: {e}", exc_info=True)
        return Response(content="Internal Server Error", status_code=500)

