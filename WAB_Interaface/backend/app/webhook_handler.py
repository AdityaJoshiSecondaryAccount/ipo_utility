import logging
import json
import httpx
import os
import httpx
from datetime import datetime, timezone
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, text
from .models import Contact, Conversation, Message, utcnow
from .whatsapp_client import whatsapp_client
from .websocket_manager import manager
from .config import settings

logger = logging.getLogger(__name__)

async def get_or_create_contact_and_conversation(session: AsyncSession, phone: str, name: str = None) -> tuple[Contact, Conversation]:
    # Find contact
    clean_phone = phone.replace("+", "").replace(" ", "").replace("-", "")
    
    # Try looking up group name and owner broker from IPO Utility database
    group_name = None
    broker_id = None
    try:
        clean_digits = clean_phone[-10:]
        group_stmt = text(
            "SELECT user_id, GroupName FROM home_groupdetail "
            "WHERE REPLACE(REPLACE(MobileNo, ' ', ''), '-', '') LIKE :phone_pat AND Active = 1 "
            "ORDER BY id DESC LIMIT 1"
        )
        g_res = await session.execute(group_stmt, {"phone_pat": f"%{clean_digits}%"})
        g_row = g_res.fetchone()
        if g_row:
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


def _is_django_trigger(button_payload, body_text) -> bool:
    """True if a button/text is a View Orders / status / IPO action that Django must handle."""
    btn_lower = str(button_payload or "").lower()
    txt_lower = str(body_text or "").lower()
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


async def process_webhook_payload(payload: dict, session: AsyncSession):
    """Processes Meta WhatsApp Cloud API webhook POST payload."""
    forwarded = False
    try:
        entries = payload.get("entry", [])
        for entry in entries:
            changes = entry.get("changes", [])
            for change in changes:
                value = change.get("value", {})
                
                # 1. Process Status Updates (sent, delivered, read, failed)
                statuses = value.get("statuses", [])
                for status_data in statuses:
                    wamid = status_data.get("id")
                    status_val = status_data.get("status")  # sent, delivered, read, failed
                    timestamp_str = status_data.get("timestamp")
                    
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
                            
                            # Broadcast update to UI (isolated to owning broker)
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
                
                # Map phone to profile name
                profile_name = None
                if contacts_meta:
                    profile_name = contacts_meta[0].get("profile", {}).get("name")

                for msg_data in messages:
                    sender_phone = msg_data.get("from")
                    msg_id = msg_data.get("id")
                    msg_type = msg_data.get("type", "text")
                    ts = msg_data.get("timestamp")
                    msg_time = datetime.fromtimestamp(int(ts), tz=timezone.utc) if ts else utcnow()

                    contact, conv = await get_or_create_contact_and_conversation(
                        session, sender_phone, profile_name
                    )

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
                    else:
                        body_text = f"[{msg_type.capitalize()} message]"

                    # Download media if present
                    if media_id:
                        fb_media_url = await whatsapp_client.get_media_url(media_id)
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
                            success = await whatsapp_client.download_media(fb_media_url, save_path)
                            if success:
                                # Auto-compress image files to WebP (95%+ disk savings)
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

                    # Check if already inserted
                    stmt = select(Message).where(Message.wamid == msg_id)
                    res = await session.execute(stmt)
                    existing_msg = res.scalar_one_or_none()
                    if existing_msg:
                        continue

                    # Insert message
                    new_msg = Message(
                        conversation_id=conv.id,
                        broker_id=conv.broker_id,
                        wamid=msg_id,
                        direction="inbound",
                        message_type=msg_type,
                        text=body_text,
                        media_url=media_url,
                        media_mime_type=media_mime,
                        media_filename=media_filename,
                        status="delivered",
                        timestamp=msg_time,
                        raw_payload=json.dumps(msg_data)
                    )
                    session.add(new_msg)

                    # Update conversation stats
                    conv.last_message_text = body_text
                    conv.last_message_time = msg_time
                    conv.last_message_status = "delivered"
                    conv.last_inbound_time = msg_time
                    conv.unread_count = (conv.unread_count or 0) + 1

                    await session.commit()
                    await session.refresh(new_msg)
                    await session.refresh(conv)
                    await session.refresh(contact)

                    # Realtime Broadcast to Frontend (isolated to owning broker)
                    await manager.broadcast("NEW_MESSAGE", {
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
                            "timestamp": new_msg.timestamp.isoformat()
                        },
                        "conversation": {
                            "id": conv.id,
                            "contact": {
                                "id": contact.id,
                                "phone_number": contact.phone_number,
                                "name": contact.name
                            },
                            "unread_count": conv.unread_count,
                            "last_message_text": conv.last_message_text,
                            "last_message_time": conv.last_message_time.isoformat(),
                            "last_message_status": conv.last_message_status,
                            "last_inbound_time": conv.last_inbound_time.isoformat() if conv.last_inbound_time else None,
                            "is_window_open": True
                        }
                    }, broker_id=conv.broker_id)

                    # If customer clicked button or typed order/status inquiry, forward to Django
                    if _is_django_trigger(button_payload, body_text):
                        logger.info(f"Detected order/status trigger (btn='{button_payload}', text='{body_text}'). Routing to Django...")
                        forwarded = True
                        await forward_to_existing_django(payload)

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
