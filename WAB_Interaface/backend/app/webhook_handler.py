import logging
import json
import httpx
import os
import httpx
from datetime import datetime, timezone
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, text
from .models import Contact, Conversation, Message, WhatsAppAccount, utcnow
from .whatsapp_client import whatsapp_client
from .websocket_manager import manager
from .config import settings

logger = logging.getLogger(__name__)


async def _resolve_account_by_phone_id(session: AsyncSession, phone_number_id: str | None) -> tuple[int | None, str | None]:
    """Looks up (broker_id, access_token) from WhatsAppAccount for multi-tenant webhook routing."""
    if not phone_number_id:
        return None, None
    try:
        stmt = select(WhatsAppAccount).where(
            WhatsAppAccount.phone_number_id == str(phone_number_id),
            WhatsAppAccount.is_active == True,
        )
        res = await session.execute(stmt)
        acc = res.scalar_one_or_none()
        if acc:
            return acc.broker_id, acc.access_token
    except Exception as e:
        logger.warning(f"WhatsAppAccount lookup skipped for {phone_number_id}: {e}")
    return None, None


async def get_or_create_contact_and_conversation(
    session: AsyncSession,
    phone: str,
    name: str = None,
    override_broker_id: int | None = None,
) -> tuple[Contact, Conversation]:
    # Find contact
    clean_phone = phone.replace("+", "").replace(" ", "").replace("-", "")
    
    # Try looking up group name and owner broker from IPO Utility database
    group_name = None
    broker_id = override_broker_id
    try:
        clean_digits = clean_phone[-10:]
        if broker_id:
            group_stmt = text(
                "SELECT user_id, GroupName FROM home_groupdetail "
                "WHERE user_id = :bid AND REPLACE(REPLACE(MobileNo, ' ', ''), '-', '') LIKE :phone_pat AND Active = 1 "
                "ORDER BY id DESC LIMIT 1"
            )
            g_res = await session.execute(group_stmt, {"bid": broker_id, "phone_pat": f"%{clean_digits}%"})
        else:
            group_stmt = text(
                "SELECT user_id, GroupName FROM home_groupdetail "
                "WHERE REPLACE(REPLACE(MobileNo, ' ', ''), '-', '') LIKE :phone_pat AND Active = 1 "
                "ORDER BY id DESC LIMIT 1"
            )
            g_res = await session.execute(group_stmt, {"phone_pat": f"%{clean_digits}%"})
        g_row = g_res.fetchone()
        if g_row:
            if not broker_id:
                broker_id = g_row[0]
            if g_row[1] and g_row[1].strip():
                group_name = g_row[1].strip()
    except Exception as e:
        logger.warning(f"Failed to lookup GroupDetail name for incoming {clean_phone}: {e}")

    # Fallback to configured target broker from whatsapp_flow_config if client has no specific broker
    if not broker_id:
        try:
            cfg_res = await session.execute(text("SELECT selected_broker_id FROM whatsapp_flow_config WHERE id = 1"))
            broker_id = cfg_res.scalar_one_or_none()
        except Exception:
            pass
    if not broker_id:
        broker_id = 1

    display_name = group_name or name or f"+{clean_phone}"

    stmt = select(Contact).where(Contact.broker_id == broker_id, Contact.phone_number == clean_phone)
    result = await session.execute(stmt)
    contact = result.scalar_one_or_none()

    if not contact:
        contact = Contact(
            broker_id=broker_id,
            phone_number=clean_phone,
            name=display_name,
            wa_profile_name=name
        )
        session.add(contact)
        await session.flush()
    else:
        # Update raw WhatsApp profile name if received
        if name and contact.wa_profile_name != name:
            contact.wa_profile_name = name

        # Priority:
        # 1. Existing customized contact.name (keep user edits)
        # 2. Saved group_name from home_groupdetail (if contact was raw phone number or not set)
        # 3. Incoming WhatsApp profile name
        if not contact.name or contact.name.startswith("+") or contact.name == clean_phone:
            contact.name = group_name or name or f"+{clean_phone}"

    # Find conversation scoped by broker_id and contact_id
    stmt = select(Conversation).where(Conversation.broker_id == broker_id, Conversation.contact_id == contact.id)
    result = await session.execute(stmt)
    conv = result.scalar_one_or_none()

    if not conv:
        conv = Conversation(broker_id=broker_id, contact_id=contact.id)
        session.add(conv)
        await session.flush()

    return contact, conv


async def forward_to_existing_django(raw_payload: dict):
    """Forwards button interactions like 'view_orders' to existing Django application."""
    if not settings.EXISTING_DJANGO_WEBHOOK_URL:
        return
    try:
        # Django builds and sends the orders image before replying, so allow time for it
        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.post(
                settings.EXISTING_DJANGO_WEBHOOK_URL,
                json=raw_payload,
                headers={"Content-Type": "application/json"}
            )
            logger.info(f"Forwarded payload to Django. Status: {resp.status_code}")
    except Exception as e:
        logger.warning(f"Could not forward payload to Django app: {e}")


def _is_flow_cta_trigger(msg_type: str, button_payload, body_text, sender_phone: str = "") -> bool:
    btn_l = str(button_payload or "").strip().lower()
    txt_l = str(body_text or "").strip().lower()
    if msg_type in ("button", "interactive"):
        return txt_l == "place ipo order" or btn_l in ("place ipo order", "place_ipo_order")
    if msg_type == "text" and str(sender_phone or "").endswith("6355783769"):
        return txt_l in ("test flow", "flow")
    return False


async def _send_auto_flow_reply(
    to_phone: str,
    broker_id: int | None,
    phone_number_id: str | None,
    access_token: str | None,
):
    from .routes.conversations import _build_flow_token
    clean_phone = "".join(ch for ch in str(to_phone or "") if ch.isdigit())
    if not clean_phone:
        return
    active_phone_id = phone_number_id or settings.WHATSAPP_PHONE_NUMBER_ID
    active_token = access_token or settings.WHATSAPP_ACCESS_TOKEN
    b_id = broker_id or 56
    token_val = _build_flow_token(b_id, clean_phone, settings.WHATSAPP_APP_SECRET)
    flow_id = "1032833092921731"
    try:
        from .database import AsyncSessionLocal
        from .models import WhatsAppFlowConfig
        async with AsyncSessionLocal() as cfg_sess:
            cfg_res = await cfg_sess.execute(select(WhatsAppFlowConfig).where(WhatsAppFlowConfig.id == 1))
            cfg_obj = cfg_res.scalar_one_or_none()
            if cfg_obj and isinstance(cfg_obj.fixed_rates, dict) and cfg_obj.fixed_rates.get("active_flow_id"):
                flow_id = str(cfg_obj.fixed_rates["active_flow_id"]).strip()
    except Exception:
        pass

    url = f"https://graph.facebook.com/{settings.WHATSAPP_API_VERSION}/{active_phone_id}/messages"
    headers = {
        "Authorization": f"Bearer {active_token}",
        "Content-Type": "application/json",
    }
    payload = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": clean_phone,
        "type": "interactive",
        "interactive": {
            "type": "flow",
            "header": {"type": "text", "text": "IPO Utility"},
            "body": {"text": "Tap below to open the live IPO order form."},
            "footer": {"text": "Instant Order Entry"},
            "action": {
                "name": "flow",
                "parameters": {
                    **({"mode": "draft"} if settings.WHATSAPP_FLOW_MODE == "draft" else {}),
                    "flow_message_version": "3",
                    "flow_token": token_val,
                    "flow_id": flow_id,
                    "flow_cta": "Open Order Form",
                    "flow_action": "navigate",
                    "flow_action_payload": {"screen": "START"},
                },
            },
        },
    }
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(url, headers=headers, json=payload)
            logger.info(f"Auto-sent interactive Flow to {clean_phone}: HTTP {resp.status_code} {resp.text[:200]}")
    except Exception as exc:
        logger.warning(f"Failed to auto-send Flow to {clean_phone}: {exc}")


def _is_ipo_details_trigger(msg_type: str, button_payload, body_text) -> bool:
    """True when user taps the 'View Details' quick-reply button on an IPO info template."""
    if msg_type not in ("button", "interactive"):
        return False
    btn_l = str(button_payload or "").strip().lower()
    txt_l = str(body_text or "").strip().lower()
    return btn_l == "view details" or txt_l == "view details"


async def _send_ipo_details_card(to_phone: str, phone_number_id: str = None, access_token: str = None):
    """Uploads and sends the Carlsberg India IPO details card inside the free 24h window."""
    from pathlib import Path
    clean_phone = to_phone.replace("+", "").replace(" ", "").replace("-", "")
    active_phone_id = phone_number_id or settings.WHATSAPP_PHONE_NUMBER_ID
    active_token = access_token or settings.WHATSAPP_ACCESS_TOKEN
    card_path = Path(__file__).resolve().parent.parent / "uploads" / "ipo_cards" / "carlsberg_india_plus_field.png"
    if not card_path.exists():
        logger.warning(f"IPO details card not found at {card_path}")
        return

    media_url = f"https://graph.facebook.com/{settings.WHATSAPP_API_VERSION}/{active_phone_id}/media"
    headers = {"Authorization": f"Bearer {active_token}"}
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            with open(card_path, "rb") as f:
                files = {"file": (card_path.name, f, "image/png")}
                data = {"messaging_product": "whatsapp", "type": "image/png"}
                up_resp = await client.post(media_url, headers=headers, data=data, files=files)
            if up_resp.status_code >= 400:
                logger.warning(f"Failed to upload IPO card media: HTTP {up_resp.status_code} {up_resp.text[:200]}")
                return
            media_id = up_resp.json().get("id")
        if media_id:
            msg_url = f"https://graph.facebook.com/{settings.WHATSAPP_API_VERSION}/{active_phone_id}/messages"
            msg_payload = {
                "messaging_product": "whatsapp",
                "recipient_type": "individual",
                "to": clean_phone,
                "type": "image",
                "image": {
                    "id": str(media_id),
                    "caption": "Carlsberg India Limited — IPO Details",
                },
            }
            async with httpx.AsyncClient(timeout=15.0) as msg_client:
                m_resp = await msg_client.post(
                    msg_url,
                    headers={**headers, "Content-Type": "application/json"},
                    json=msg_payload,
                )
            logger.info(f"Auto-sent Carlsberg India IPO card to {clean_phone} (media_id={media_id}): HTTP {m_resp.status_code}")
    except Exception as exc:
        logger.warning(f"Failed to auto-send IPO details card to {clean_phone}: {exc}")


def _is_django_trigger(button_payload, body_text) -> bool:
    """True if a button/text is a View Orders / status / IPO action that Django must handle."""
    btn_lower = str(button_payload or "").strip().lower()
    txt_lower = str(body_text or "").strip().lower()
    if btn_lower == "view details" or txt_lower == "view details":
        return False
    return any(k in btn_lower for k in ("order", "status", "view", "history")) or \
        any(k in txt_lower for k in ("order", "status", "view", "history", "ipo"))


def _needs_django_forward(payload: dict) -> bool:
    """True if any incoming message in the payload must be forwarded to Django."""
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            for msg_data in change.get("value", {}).get("messages", []):
                msg_type = msg_data.get("type")
                button_payload = ""
                body_text = ""
                if msg_type == "text":
                    body_text = msg_data.get("text", {}).get("body", "")
                elif msg_type == "interactive":
                    interactive = msg_data.get("interactive", {})
                    reply = interactive.get("button_reply") or interactive.get("list_reply") or {}
                    body_text = reply.get("title", "")
                    button_payload = reply.get("id", "")
                elif msg_type == "button":
                    btn = msg_data.get("button", {})
                    body_text = btn.get("text", "")
                    button_payload = btn.get("payload", "")
                if _is_django_trigger(button_payload, body_text):
                    return True
    return False


async def _extract_message_content(msg_data: dict, access_token: str | None = None, download_media_files: bool = True) -> dict:
    """Extracts normalized text, media metadata, and button payload from any Meta message object."""
    msg_type = msg_data.get("type", "text")
    body_text = ""
    media_url = None
    media_mime = None
    media_filename = None
    button_payload = None
    media_id = None

    if msg_type == "text":
        body_text = msg_data.get("text", {}).get("body", "")
    elif msg_type == "interactive":
        interactive = msg_data.get("interactive", {})
        int_type = interactive.get("type")
        if int_type == "button_reply":
            reply = interactive.get("button_reply", {})
            body_text = reply.get("title", "")
            button_payload = reply.get("id", "")
        elif int_type == "list_reply":
            reply = interactive.get("list_reply", {})
            body_text = reply.get("title", "")
            button_payload = reply.get("id", "")
    elif msg_type == "button":
        btn = msg_data.get("button", {})
        body_text = btn.get("text", "")
        button_payload = btn.get("payload", "")
    elif msg_type == "image":
        image_data = msg_data.get("image", {})
        body_text = image_data.get("caption", "[Image]")
        media_mime = image_data.get("mime_type")
        media_id = image_data.get("id")
    elif msg_type == "document":
        doc_data = msg_data.get("document", {})
        body_text = doc_data.get("caption", doc_data.get("filename", "[Document]"))
        media_filename = doc_data.get("filename")
        media_mime = doc_data.get("mime_type")
        media_id = doc_data.get("id")
    elif msg_type == "audio":
        body_text = "[Voice Note / Audio]"
        audio_data = msg_data.get("audio", {})
        media_mime = audio_data.get("mime_type")
        media_id = audio_data.get("id")
    elif msg_type == "video":
        video_data = msg_data.get("video", {})
        body_text = video_data.get("caption", "[Video]")
        media_mime = video_data.get("mime_type")
        media_id = video_data.get("id")
    else:
        body_text = f"[{msg_type.capitalize()} message]"

    if media_id and download_media_files:
        fb_media_url = await whatsapp_client.get_media_url(media_id, access_token=access_token)
        if fb_media_url:
            ext = ""
            if media_mime:
                if "jpeg" in media_mime or "jpg" in media_mime: ext = ".jpg"
                elif "png" in media_mime: ext = ".png"
                elif "pdf" in media_mime: ext = ".pdf"
                elif "mp4" in media_mime: ext = ".mp4"
                elif "oga" in media_mime or "ogg" in media_mime: ext = ".ogg"
            if not ext and msg_type == "image": ext = ".png"

            filename = f"{media_id}{ext}"
            upload_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "uploads", "media")
            os.makedirs(upload_dir, exist_ok=True)
            save_path = os.path.join(upload_dir, filename)
            success = await whatsapp_client.download_media(fb_media_url, save_path, access_token=access_token)
            if success:
                if msg_type == "image":
                    try:
                        from PIL import Image
                        webp_filename = f"{media_id}.webp"
                        webp_path = os.path.join(upload_dir, webp_filename)
                        with Image.open(save_path) as img:
                            if img.mode in ("RGBA", "P"):
                                img = img.convert("RGB")
                            img.save(webp_path, "WEBP", quality=85, optimize=True)
                        if os.path.exists(webp_path) and webp_path != save_path:
                            try:
                                os.remove(save_path)
                            except Exception:
                                pass
                            filename = webp_filename
                    except Exception as compress_err:
                        logger.warning(f"Could not compress image {filename}: {compress_err}")
                media_url = f"/chat-api/media/local/{filename}"
            else:
                media_url = fb_media_url

    return {
        "msg_type": msg_type,
        "body_text": body_text,
        "media_url": media_url,
        "media_mime": media_mime,
        "media_filename": media_filename,
        "button_payload": button_payload,
        "media_id": media_id,
    }


def _broadcast_new_message_payload(new_msg: Message, conv: Conversation, contact: Contact) -> dict:
    return {
        "message": {
            "id": new_msg.id,
            "conversation_id": conv.id,
            "wamid": new_msg.wamid,
            "direction": new_msg.direction,
            "message_type": new_msg.message_type,
            "text": new_msg.text,
            "media_url": new_msg.media_url,
            "media_mime_type": new_msg.media_mime_type,
            "media_filename": new_msg.media_filename,
            "status": new_msg.status,
            "timestamp": new_msg.timestamp.isoformat(),
        },
        "conversation": {
            "id": conv.id,
            "contact": {
                "id": contact.id,
                "phone_number": contact.phone_number,
                "name": contact.name,
            },
            "unread_count": conv.unread_count,
            "last_message_text": conv.last_message_text,
            "last_message_time": conv.last_message_time.isoformat(),
            "last_message_status": conv.last_message_status,
            "last_inbound_time": conv.last_inbound_time.isoformat() if conv.last_inbound_time else None,
            "is_window_open": True,
        },
    }


async def process_webhook_payload(payload: dict, session: AsyncSession):
    """Processes Meta WhatsApp Cloud API & Coexistence webhook POST payloads."""
    forwarded = False
    try:
        entries = payload.get("entry", [])
        for entry in entries:
            changes = entry.get("changes", [])
            for change in changes:
                field = change.get("field", "messages")
                value = change.get("value", {})
                metadata = value.get("metadata", {})
                incoming_phone_id = metadata.get("phone_number_id")
                display_business_phone = (metadata.get("display_phone_number") or "").replace("+", "").replace(" ", "").replace("-", "")

                # Resolve multi-tenant broker & token if this phone_number_id is registered
                tenant_broker_id, tenant_token = await _resolve_account_by_phone_id(session, incoming_phone_id)
                
                # 1. Process Status Updates (sent, delivered, read, failed)
                statuses = value.get("statuses", [])
                for status_data in statuses:
                    wamid = status_data.get("id")
                    status_val = status_data.get("status")  # sent, delivered, read, failed
                    
                    if wamid and status_val:
                        stmt = select(Message).where(Message.wamid == wamid)
                        result = await session.execute(stmt)
                        msg = result.scalar_one_or_none()
                        if msg:
                            msg.status = status_val
                            if status_val == "failed":
                                errors = status_data.get("errors", [])
                                if errors:
                                    msg.error_message = errors[0].get("message", "Delivery failed")
                            await session.commit()
                            
                            await manager.broadcast("MESSAGE_STATUS_UPDATE", {
                                "message_id": msg.id,
                                "conversation_id": msg.conversation_id,
                                "wamid": wamid,
                                "status": status_val,
                                "error_message": msg.error_message
                            }, broker_id=msg.broker_id)

                # 2. Process Incoming Messages
                messages = value.get("messages", [])
                contacts_meta = value.get("contacts", [])
                profile_name = contacts_meta[0].get("profile", {}).get("name") if contacts_meta else None

                for msg_data in messages:
                    sender_phone = msg_data.get("from")
                    msg_id = msg_data.get("id")
                    ts = msg_data.get("timestamp")
                    msg_time = datetime.fromtimestamp(int(ts), tz=timezone.utc) if ts else utcnow()

                    if msg_id:
                        stmt = select(Message).where(Message.wamid == msg_id)
                        if (await session.execute(stmt)).scalar_one_or_none():
                            continue

                    contact, conv = await get_or_create_contact_and_conversation(
                        session, sender_phone, profile_name, override_broker_id=tenant_broker_id
                    )

                    extracted = await _extract_message_content(msg_data, access_token=tenant_token)
                    body_text = extracted["body_text"]
                    button_payload = extracted["button_payload"]

                    new_msg = Message(
                        conversation_id=conv.id,
                        broker_id=conv.broker_id,
                        wamid=msg_id,
                        direction="inbound",
                        message_type=extracted["msg_type"],
                        text=body_text,
                        media_url=extracted["media_url"],
                        media_mime_type=extracted["media_mime"],
                        media_filename=extracted["media_filename"],
                        status="delivered",
                        timestamp=msg_time,
                        raw_payload=json.dumps(msg_data)
                    )
                    session.add(new_msg)

                    conv.last_message_text = body_text
                    conv.last_message_time = msg_time
                    conv.last_message_status = "delivered"
                    conv.last_inbound_time = msg_time
                    conv.unread_count = (conv.unread_count or 0) + 1

                    await session.commit()
                    await session.refresh(new_msg)
                    await session.refresh(conv)
                    await session.refresh(contact)

                    await manager.broadcast(
                        "NEW_MESSAGE",
                        _broadcast_new_message_payload(new_msg, conv, contact),
                        broker_id=conv.broker_id,
                    )

                    if _is_flow_cta_trigger(extracted["msg_type"], button_payload, body_text, sender_phone):
                        logger.info(f"Detected 'Place IPO Order' quick reply from {sender_phone}; sending interactive Flow...")
                        await _send_auto_flow_reply(
                            sender_phone,
                            conv.broker_id or tenant_broker_id,
                            incoming_phone_id,
                            tenant_token,
                        )
                    elif _is_ipo_details_trigger(extracted["msg_type"], button_payload, body_text):
                        logger.info(f"Detected 'View Details' quick reply from {sender_phone}; sending IPO details card...")
                        await _send_ipo_details_card(
                            sender_phone,
                            incoming_phone_id,
                            tenant_token,
                        )
                    elif _is_django_trigger(button_payload, body_text):
                        logger.info(f"Detected order/status trigger (btn='{button_payload}', text='{body_text}'). Routing to Django...")
                        forwarded = True
                        await forward_to_existing_django(payload)

                # 3. Coexistence: SMB Message Echoes (replies sent directly from mobile WhatsApp Business App)
                message_echoes = value.get("message_echoes", [])
                if field == "smb_message_echoes" or message_echoes:
                    for echo in message_echoes:
                        msg_id = echo.get("id")
                        customer_phone = echo.get("to")
                        if not customer_phone:
                            continue
                        if msg_id:
                            stmt = select(Message).where(Message.wamid == msg_id)
                            if (await session.execute(stmt)).scalar_one_or_none():
                                continue

                        ts = echo.get("timestamp")
                        msg_time = datetime.fromtimestamp(int(ts), tz=timezone.utc) if ts else utcnow()
                        contact, conv = await get_or_create_contact_and_conversation(
                            session, customer_phone, override_broker_id=tenant_broker_id
                        )
                        extracted = await _extract_message_content(echo, access_token=tenant_token)

                        echo_msg = Message(
                            conversation_id=conv.id,
                            broker_id=conv.broker_id,
                            wamid=msg_id,
                            direction="outbound",
                            message_type=extracted["msg_type"],
                            text=extracted["body_text"],
                            media_url=extracted["media_url"],
                            media_mime_type=extracted["media_mime"],
                            media_filename=extracted["media_filename"],
                            status="sent",
                            timestamp=msg_time,
                            raw_payload=json.dumps(echo),
                        )
                        session.add(echo_msg)
                        conv.last_message_text = extracted["body_text"]
                        conv.last_message_time = msg_time
                        conv.last_message_status = "sent"

                        await session.commit()
                        await session.refresh(echo_msg)
                        await session.refresh(conv)
                        await session.refresh(contact)

                        await manager.broadcast(
                            "NEW_MESSAGE",
                            _broadcast_new_message_payload(echo_msg, conv, contact),
                            broker_id=conv.broker_id,
                        )

                # 4. Coexistence: SMB App State Sync (phone contact name sync)
                state_sync_items = value.get("state_sync", [])
                if field == "smb_app_state_sync" or state_sync_items:
                    for item in state_sync_items:
                        if item.get("type") == "contact" and item.get("action") == "add":
                            c_info = item.get("contact", {})
                            c_phone = (c_info.get("phone_number") or "").replace("+", "").replace(" ", "").replace("-", "")
                            c_name = c_info.get("full_name") or c_info.get("first_name")
                            if c_phone and c_name:
                                contact, _ = await get_or_create_contact_and_conversation(
                                    session, c_phone, name=c_name, override_broker_id=tenant_broker_id
                                )
                                contact.name = c_name
                                await session.commit()

                # 5. Coexistence: Chat History Sync after QR pairing
                history_chunks = value.get("history", [])
                if field == "history" or history_chunks:
                    synced_count = 0
                    for chunk in history_chunks:
                        for thread in chunk.get("threads", []):
                            thread_phone = (thread.get("id") or "").replace("+", "").replace(" ", "").replace("-", "")
                            if not thread_phone:
                                continue
                            contact, conv = await get_or_create_contact_and_conversation(
                                session, thread_phone, override_broker_id=tenant_broker_id
                            )
                            for h_msg in thread.get("messages", []):
                                h_id = h_msg.get("id")
                                if h_id:
                                    stmt = select(Message).where(Message.wamid == h_id)
                                    if (await session.execute(stmt)).scalar_one_or_none():
                                        continue
                                h_from = (h_msg.get("from") or "").replace("+", "").replace(" ", "").replace("-", "")
                                h_ts = h_msg.get("timestamp")
                                h_time = datetime.fromtimestamp(int(h_ts), tz=timezone.utc) if h_ts else utcnow()
                                h_ctx = h_msg.get("history_context", {})
                                from_me = h_ctx.get("from_me")
                                if from_me is None:
                                    from_me = bool(display_business_phone and h_from == display_business_phone)
                                direction = "outbound" if from_me else "inbound"
                                status_str = (h_ctx.get("status") or ("sent" if from_me else "delivered")).lower()

                                extracted = await _extract_message_content(h_msg, access_token=tenant_token, download_media_files=False)
                                new_h_msg = Message(
                                    conversation_id=conv.id,
                                    broker_id=conv.broker_id,
                                    wamid=h_id,
                                    direction=direction,
                                    message_type=extracted["msg_type"],
                                    text=extracted["body_text"],
                                    status=status_str,
                                    timestamp=h_time,
                                    raw_payload=json.dumps(h_msg),
                                )
                                session.add(new_h_msg)
                                if not conv.last_message_time or h_time >= conv.last_message_time:
                                    conv.last_message_text = extracted["body_text"]
                                    conv.last_message_time = h_time
                                    conv.last_message_status = status_str
                                synced_count += 1
                    if synced_count > 0:
                        await session.commit()
                        await manager.broadcast(
                            "HISTORY_SYNCED",
                            {"synced_count": synced_count},
                            broker_id=tenant_broker_id,
                        )

    except Exception as e:
        logger.error(f"Error processing webhook payload: {e}", exc_info=True)
        try:
            await session.rollback()
        except Exception:
            pass
        # Chat-UI logging failed, but the customer must still get their orders image / flow
        if not forwarded and _needs_django_forward(payload):
            logger.info("Forwarding to Django despite chat DB error...")
            await forward_to_existing_django(payload)
