import asyncio
import logging
from datetime import datetime, timezone, timedelta
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Request, UploadFile, File, Form
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc, func, text
from sqlalchemy.orm import selectinload

from ..database import get_db
from ..models import Contact, Conversation, Message, CannedResponse, WhatsAppFlowConfig, WhatsAppAccount, WhatsAppCampaignRate, utcnow
from ..schemas import (
    ConversationResponse, MessageResponse, MessageCreate,
    CannedResponseItem, CannedResponseCreate, OutboundLogCreate,
    ContactUpdate, ContactResponse,
    FlowConfigResponse, FlowConfigUpdate, BrokerItem, IpoItem,
    GroupItem, BroadcastCampaignRequest, BroadcastCampaignResponse,
    EmbeddedSignupCompleteRequest, WhatsAppAccountResponse,
    CampaignRateBulkSaveRequest, CampaignRateUpdateRequest, CampaignRateResponse
)
from ..whatsapp_client import whatsapp_client
from ..websocket_manager import manager

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/chat-api", tags=["Conversations & Messages"])

#conversation

def is_within_24_hours(last_inbound_time: Optional[datetime]) -> bool:
    if not last_inbound_time:
        return False
    # Check if timezone aware
    if last_inbound_time.tzinfo is None:
        last_inbound = last_inbound_time.replace(tzinfo=timezone.utc)
    else:
        last_inbound = last_inbound_time
    now = datetime.now(timezone.utc)
    return (now - last_inbound) <= timedelta(hours=24)


@router.get("/conversations", response_model=List[ConversationResponse])
async def list_conversations(
    request: Request,
    search: Optional[str] = None,
    unread_only: bool = False,
    broker_id: Optional[int] = Query(None),
    db: AsyncSession = Depends(get_db)
):
    """Lists conversations ordered by most recent message, scoped by logged-in broker session."""
    query = select(Conversation).options(selectinload(Conversation.contact)).order_by(desc(Conversation.last_message_time))

    session_broker_id = getattr(request.state, "broker_id", None)
    if session_broker_id is not None:
        broker_id = session_broker_id
    elif broker_id is None:
        cfg_res = await db.execute(select(WhatsAppFlowConfig.selected_broker_id).where(WhatsAppFlowConfig.id == 1))
        broker_id = cfg_res.scalar_one_or_none()

    if broker_id is not None and broker_id != 0:
        query = query.where(Conversation.broker_id == broker_id)

    if unread_only:
        query = query.where(Conversation.unread_count > 0)
        
    result = await db.execute(query)
    conversations = result.scalars().all()
    
    output = []
    for conv in conversations:
        # Search filter if provided
        if search:
            s = search.lower()
            name_match = conv.contact.name and s in conv.contact.name.lower()
            phone_match = s in conv.contact.phone_number
            msg_match = conv.last_message_text and s in conv.last_message_text.lower()
            if not (name_match or phone_match or msg_match):
                continue
                
        output.append(ConversationResponse(
            id=conv.id,
            contact=conv.contact,
            unread_count=conv.unread_count,
            last_message_text=conv.last_message_text,
            last_message_time=conv.last_message_time,
            last_message_status=conv.last_message_status,
            last_inbound_time=conv.last_inbound_time,
            is_window_open=is_within_24_hours(conv.last_inbound_time),
            is_archived=conv.is_archived
        ))
        
    return output


@router.get("/conversations/{conv_id}/messages", response_model=List[MessageResponse])
async def get_conversation_messages(
    request: Request,
    conv_id: int,
    db: AsyncSession = Depends(get_db)
):
    """Retrieves all messages for a given conversation, scoped to logged-in broker."""
    session_broker_id = getattr(request.state, "broker_id", None)
    if session_broker_id is not None:
        c_chk = await db.execute(select(Conversation.id).where(Conversation.id == conv_id, Conversation.broker_id == session_broker_id))
        if c_chk.scalar_one_or_none() is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
    stmt = select(Message).where(Message.conversation_id == conv_id).order_by(Message.timestamp.asc())
    result = await db.execute(stmt)
    messages = result.scalars().all()
    return messages


@router.delete("/messages/{message_id}")
async def delete_message(
    request: Request,
    message_id: int,
    db: AsyncSession = Depends(get_db)
):
    """Deletes a message by its ID and synchronizes conversation state."""
    session_broker_id = getattr(request.state, "broker_id", None)
    stmt = select(Message).where(Message.id == message_id)
    result = await db.execute(stmt)
    msg = result.scalar_one_or_none()
    if not msg:
        raise HTTPException(status_code=404, detail="Message not found")
    if session_broker_id is not None and msg.broker_id != session_broker_id:
        c_chk = await db.execute(select(Conversation.id).where(Conversation.id == msg.conversation_id, Conversation.broker_id == session_broker_id))
        if c_chk.scalar_one_or_none() is None:
            raise HTTPException(status_code=404, detail="Message not found")
        
    conv_id = msg.conversation_id
    await db.delete(msg)
    await db.flush()

    # Query newest remaining message for this conversation
    last_msg_stmt = (
        select(Message)
        .where(Message.conversation_id == conv_id)
        .order_by(desc(Message.timestamp), desc(Message.id))
        .limit(1)
    )
    last_msg_res = await db.execute(last_msg_stmt)
    last_msg = last_msg_res.scalar_one_or_none()

    conv_stmt = select(Conversation).where(Conversation.id == conv_id)
    conv_res = await db.execute(conv_stmt)
    conv = conv_res.scalar_one_or_none()

    if conv:
        if last_msg:
            conv.last_message_text = last_msg.text or f"[{last_msg.message_type.capitalize()}]"
            conv.last_message_time = last_msg.timestamp
            conv.last_message_status = last_msg.status
        else:
            conv.last_message_text = None
            conv.last_message_status = "sent"

        # Re-tally unread inbound messages
        unread_stmt = select(func.count(Message.id)).where(
            Message.conversation_id == conv_id,
            Message.direction == "inbound",
            Message.status != "read"
        )
        unread_res = await db.execute(unread_stmt)
        conv.unread_count = unread_res.scalar() or 0

    await db.commit()
    
    # Broadcast deletion via WebSocket
    await manager.broadcast("MESSAGE_DELETED", {
        "message_id": message_id,
        "conversation_id": conv_id,
        "last_message_text": conv.last_message_text if conv else None,
        "last_message_time": conv.last_message_time.isoformat() if (conv and conv.last_message_time) else None,
        "last_message_status": conv.last_message_status if conv else None,
        "unread_count": conv.unread_count if conv else 0
    })
    
    return {
        "status": "success",
        "message_id": message_id,
        "conversation_id": conv_id,
        "last_message_text": conv.last_message_text if conv else None,
        "last_message_time": conv.last_message_time.isoformat() if (conv and conv.last_message_time) else None,
        "last_message_status": conv.last_message_status if conv else None,
        "unread_count": conv.unread_count if conv else 0
    }


@router.post("/conversations/{conv_id}/read")
async def mark_conversation_as_read(
    request: Request,
    conv_id: int,
    db: AsyncSession = Depends(get_db)
):
    """
    Resets the unread count for a conversation and sends Read Receipts (Blue Ticks) to Meta.
    """
    session_broker_id = getattr(request.state, "broker_id", None)
    stmt = select(Conversation).where(Conversation.id == conv_id)
    if session_broker_id is not None:
        stmt = stmt.where(Conversation.broker_id == session_broker_id)
    result = await db.execute(stmt)
    conv = result.scalar_one_or_none()
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
        
    conv.unread_count = 0

    # Find unread inbound messages to notify Meta
    msg_stmt = select(Message).where(
        Message.conversation_id == conv_id,
        Message.direction == "inbound",
        Message.status != "read"
    )
    msg_res = await db.execute(msg_stmt)
    unread_messages = msg_res.scalars().all()

    for msg in unread_messages:
        msg.status = "read"
        if msg.wamid:
            try:
                await whatsapp_client.mark_message_as_read(msg.wamid)
            except Exception as e:
                logger.warning(f"Could not send read receipt to Meta for {msg.wamid}: {e}")

    await db.commit()
    
    # Broadcast to UI
    await manager.broadcast("CONVERSATION_READ", {"conversation_id": conv_id})
    return {"status": "success", "conversation_id": conv_id, "marked_read_count": len(unread_messages)}

from pydantic import BaseModel
class FlowRequest(BaseModel):
    phone_number: str
    template_name: str = "place_ipo_order"
    broker_id: Optional[int] = None

def _build_flow_token(broker_id: Optional[int], clean_phone: str, app_secret: str = "") -> str:
    """Builds a flow_token, signing with HMAC-SHA256 when WHATSAPP_APP_SECRET is set."""
    import hmac, hashlib, time
    b_str = str(broker_id or "")
    if app_secret and b_str:
        ts = str(int(time.time()))
        sig = hmac.new(app_secret.encode("utf-8"), f"{b_str}:{clean_phone}:{ts}".encode("utf-8"), hashlib.sha256).hexdigest()[:16]
        return f"{b_str}:{clean_phone}:{ts}:{sig}"
    return f"{b_str}:{clean_phone}" if b_str else clean_phone


_PHONE_LOCKS: dict[str, asyncio.Lock] = {}


def _get_phone_lock(clean_phone: str) -> asyncio.Lock:
    lock = _PHONE_LOCKS.get(clean_phone)
    if lock is None:
        lock = asyncio.Lock()
        _PHONE_LOCKS[clean_phone] = lock
    return lock


async def _get_or_create_contact_and_conv(
    db: AsyncSession,
    clean_phone: str,
    resolved_name: Optional[str] = None,
    broker_id: Optional[int] = None,
):
    """Safely find or create Contact & Conversation without duplicate-row races."""
    async with _get_phone_lock(clean_phone):
        stmt = select(Contact).where(Contact.phone_number == clean_phone)
        if broker_id is not None:
            stmt = stmt.where(Contact.broker_id == broker_id)
        stmt = stmt.order_by(Contact.id.asc()).limit(1)
        contact = (await db.execute(stmt)).scalars().first()
        if not contact:
            contact = Contact(
                phone_number=clean_phone,
                name=resolved_name or f"+{clean_phone}",
                broker_id=broker_id,
            )
            db.add(contact)
            await db.flush()
        elif resolved_name and (
            not contact.name
            or contact.name.startswith("+")
            or contact.name == clean_phone
        ):
            contact.name = resolved_name
            await db.flush()

        c_stmt = select(Conversation).where(Conversation.contact_id == contact.id)
        if broker_id is not None:
            c_stmt = c_stmt.where(Conversation.broker_id == broker_id)
        c_stmt = c_stmt.order_by(Conversation.id.asc()).limit(1)
        conv = (await db.execute(c_stmt)).scalars().first()
        if not conv:
            conv = Conversation(contact_id=contact.id, broker_id=broker_id)
            db.add(conv)
            await db.flush()

        return contact, conv


async def _get_active_whatsapp_creds(db: AsyncSession, broker_id: Optional[int] = None) -> tuple[str, str]:
    """Returns (phone_number_id, access_token) from active WhatsAppAccount, falling back to .env settings."""
    from ..config import settings
    stmt = select(WhatsAppAccount).where(WhatsAppAccount.is_active == True)
    if broker_id is not None:
        stmt = stmt.where(WhatsAppAccount.broker_id == broker_id)
    stmt = stmt.order_by(WhatsAppAccount.id.desc()).limit(1)
    acc = (await db.execute(stmt)).scalar_one_or_none()
    if acc and acc.access_token:
        return acc.phone_number_id, acc.access_token
    return settings.WHATSAPP_PHONE_NUMBER_ID, settings.WHATSAPP_ACCESS_TOKEN


@router.post("/messages/send-flow")
async def send_flow_template(
    flow_req: FlowRequest,
    db: AsyncSession = Depends(get_db)
):
    from ..config import settings
    clean_phone = flow_req.phone_number.replace("+", "").replace(" ", "").replace("-", "")
    token_val = _build_flow_token(flow_req.broker_id, clean_phone, settings.WHATSAPP_APP_SECRET)

    # 1. Find or create Contact & Conversation
    contact, conv = await _get_or_create_contact_and_conv(db, clean_phone, broker_id=flow_req.broker_id)

    import httpx
    active_phone_id, active_token = await _get_active_whatsapp_creds(db, flow_req.broker_id)
    url = f"https://graph.facebook.com/{settings.WHATSAPP_API_VERSION}/{active_phone_id}/messages"
    headers = {
        "Authorization": f"Bearer {active_token}",
        "Content-Type": "application/json"
    }

    # 1. Try sending as interactive flow message
    interactive_payload = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": clean_phone,
        "type": "interactive",
        "interactive": {
            "type": "flow",
            "header": {
                "type": "text",
                "text": "IPO Utility"
            },
            "body": {
                "text": "Tap the button below to view active IPOs and place your order."
            },
            "footer": {
                "text": "Instant Order Entry"
            },
            "action": {
                "name": "flow",
                "parameters": {
                    **({"mode": "draft"} if settings.WHATSAPP_FLOW_MODE == "draft" else {}),
                    "flow_message_version": "3",
                    "flow_token": token_val,
                    "flow_id": settings.WHATSAPP_FLOW_ID,
                    "flow_cta": "Place IPO Order",
                    "flow_action": "navigate",
                    "flow_action_payload": {
                        "screen": "START"
                    }
                }
            }
        }
    }

    # Fallback template payload
    template_payload = {
        "messaging_product": "whatsapp",
        "to": clean_phone,
        "type": "template",
        "template": {
            "name": flow_req.template_name,
            "language": {"code": "en"},
            "components": [
                {
                    "type": "button",
                    "sub_type": "flow",
                    "index": "0",
                    "parameters": [
                        {
                            "type": "action",
                            "action": {
                                "flow_token": token_val
                            }
                        }
                    ]
                }
            ]
        }
    }
    
    wamid = None
    status = "sent"
    error_msg = None
    
    try:
        async with httpx.AsyncClient() as client:
            resp = await client.post(url, headers=headers, json=interactive_payload, timeout=15)
            if not resp.is_success:
                # Fallback to template
                resp = await client.post(url, headers=headers, json=template_payload, timeout=15)

            if not resp.is_success:
                status = "failed"
                error_msg = resp.text
            else:
                data = resp.json()
                wamid = data.get("messages", [{}])[0].get("id")
    except Exception as e:
        status = "failed"
        error_msg = str(e)

    # 3. Store message in Database
    now = utcnow()
    new_msg = Message(
        conversation_id=conv.id,
        wamid=wamid,
        direction="outbound",
        message_type="template",
        text="[Sent Flow Template]",
        status=status,
        error_message=error_msg,
        timestamp=now
    )
    db.add(new_msg)
    
    conv.last_message_text = "[Sent Flow Template]"
    conv.last_message_time = now
    conv.last_message_status = status
    
    await db.commit()
    await db.refresh(new_msg)
    
    await manager.broadcast("NEW_MESSAGE", {
        "message": {
            "id": new_msg.id,
            "conversation_id": conv.id,
            "wamid": new_msg.wamid,
            "direction": new_msg.direction,
            "message_type": new_msg.message_type,
            "text": new_msg.text,
            "status": new_msg.status,
            "timestamp": new_msg.timestamp.isoformat()
        },
        "conversation_id": conv.id
    })
    
    return {"status": status, "message_id": new_msg.id}

@router.post("/messages/send", response_model=MessageResponse)
async def send_message(
    request: Request,
    msg_in: MessageCreate,
    db: AsyncSession = Depends(get_db)
):
    """
    Sends an employee reply to a customer through WhatsApp Cloud API.
    """
    clean_phone = msg_in.phone_number.replace("+", "").replace(" ", "").replace("-", "")
    session_broker_id = getattr(request.state, "broker_id", None)

    # 1. Find or create Contact & Conversation
    contact, conv = await _get_or_create_contact_and_conv(db, clean_phone, broker_id=session_broker_id)
    active_phone_id, active_token = await _get_active_whatsapp_creds(db, session_broker_id or conv.broker_id)

    # 2. Call WhatsApp Cloud API
    wamid = None
    status = "sent"
    error_msg = None
    
    try:
        media_id = None
        if msg_in.media_url and ("/chat-api/file/" in msg_in.media_url or "localhost" in msg_in.media_url):
            filename = msg_in.media_url.split("/")[-1]
            from pathlib import Path
            local_path = Path(__file__).resolve().parent.parent.parent / "uploads" / filename
            if local_path.exists():
                import mimetypes
                mime_type, _ = mimetypes.guess_type(local_path)
                media_id = await whatsapp_client.upload_media(
                    str(local_path),
                    mime_type or "application/octet-stream",
                    access_token=active_token,
                    phone_number_id=active_phone_id,
                )

        if msg_in.message_type == "image" and msg_in.media_url:
            resp = await whatsapp_client.send_image_message(
                clean_phone, 
                image_url=msg_in.media_url if not media_id else None, 
                caption=msg_in.text,
                media_id=media_id,
                access_token=active_token,
                phone_number_id=active_phone_id,
            )
        elif msg_in.message_type == "document" and msg_in.media_url:
            resp = await whatsapp_client.send_document_message(
                clean_phone, 
                document_url=msg_in.media_url if not media_id else None, 
                filename=msg_in.media_filename, 
                caption=msg_in.text,
                media_id=media_id,
                access_token=active_token,
                phone_number_id=active_phone_id,
            )
        else:
            if not msg_in.text:
                raise HTTPException(status_code=400, detail="Message text is required")
            resp = await whatsapp_client.send_text_message(
                clean_phone,
                msg_in.text,
                access_token=active_token,
                phone_number_id=active_phone_id,
            )
            
        messages_resp = resp.get("messages", [])
        if messages_resp:
            wamid = messages_resp[0].get("id")
    except Exception as e:
        logger.error(f"Failed to send WhatsApp message: {e}")
        status = "failed"
        error_msg = str(e)

    # 3. Store message in Database
    now = utcnow()
    new_msg = Message(
        conversation_id=conv.id,
        wamid=wamid,
        direction="outbound",
        message_type=msg_in.message_type,
        text=msg_in.text,
        media_url=msg_in.media_url,
        media_filename=msg_in.media_filename,
        status=status,
        error_message=error_msg,
        timestamp=now
    )
    db.add(new_msg)
    
    # Update conversation metadata
    conv.last_message_text = msg_in.text or f"[{msg_in.message_type.capitalize()}]"
    conv.last_message_time = now
    conv.last_message_status = status
    
    await db.commit()
    await db.refresh(new_msg)
    
    # 4. Broadcast message creation to UI clients via WebSocket
    await manager.broadcast("NEW_MESSAGE", {
        "message": {
            "id": new_msg.id,
            "conversation_id": conv.id,
            "wamid": new_msg.wamid,
            "direction": new_msg.direction,
            "message_type": new_msg.message_type,
            "text": new_msg.text,
            "media_url": new_msg.media_url,
            "media_filename": new_msg.media_filename,
            "status": new_msg.status,
            "error_message": new_msg.error_message,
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
            "last_inbound_time": conv.last_inbound_time.isoformat() if conv.last_inbound_time else None
        }
    })

    if status == "failed":
        raise HTTPException(status_code=400, detail=f"Message failed to send: {error_msg}")

    return new_msg


@router.post("/test/simulate-incoming")
async def simulate_incoming_test_message(
    phone_choice: str = Query("1"),
    text: str = Query("Hello! This is a live test message from WhatsApp."),
    db: AsyncSession = Depends(get_db)
):
    """Simulates an incoming WhatsApp message for local testing (disabled unless ENABLE_TEST_ENDPOINTS=1)."""
    import os
    if os.environ.get("ENABLE_TEST_ENDPOINTS") != "1":
        raise HTTPException(status_code=404, detail="Not found")
    from ..webhook_handler import process_webhook_payload
    from ..config import settings
    import time
    phone = "916355783769" if phone_choice == "1" else "917016868618"
    name = "Aditya (6355783769)" if phone_choice == "1" else "Prateek (7016868618)"
    
    mock_payload = {
        "object": "whatsapp_business_account",
        "entry": [{
            "id": settings.WHATSAPP_BUSINESS_ACCOUNT_ID,
            "changes": [{
                "value": {
                    "messaging_product": "whatsapp",
                    "metadata": {
                        "display_phone_number": "919727888653",
                        "phone_number_id": settings.WHATSAPP_PHONE_NUMBER_ID
                    },
                    "contacts": [{
                        "profile": {"name": name},
                        "wa_id": phone
                    }],
                    "messages": [{
                        "from": phone,
                        "id": f"wamid.ui_test_{int(time.time()*1000)}",
                        "timestamp": str(int(time.time())),
                        "text": {"body": text},
                        "type": "text"
                    }]
                },
                "field": "messages"
            }]
        }]
    }
    await process_webhook_payload(mock_payload, db)
    return {"status": "success", "phone": phone, "message": text}


@router.post("/log-outbound")
async def log_outbound_message(
    log_in: OutboundLogCreate,
    db: AsyncSession = Depends(get_db)
):
    """Logs an outbound message sent externally (e.g. from Django/Postman)."""
    try:
        return await _log_outbound(log_in, db)
    except Exception as exc:
        await db.rollback()
        logger.error(f"Error logging outbound message for {log_in.phone_number}: {exc}", exc_info=True)
        return {"status": "error", "message": str(exc)}


async def _log_outbound(log_in: OutboundLogCreate, db: AsyncSession):
    clean_phone = log_in.phone_number.replace("+", "").replace(" ", "").replace("-", "")
    
    # Resolve contact name & broker_id
    resolved_name = (log_in.contact_name or "").strip()
    eff_broker_id = log_in.broker_id
    if not resolved_name or resolved_name.startswith("+") or eff_broker_id is None:
        try:
            clean_digits = clean_phone[-10:]
            group_stmt = text(
                "SELECT GroupName, user_id FROM home_groupdetail "
                "WHERE REPLACE(REPLACE(MobileNo, ' ', ''), '-', '') LIKE :phone_pat AND Active = 1 "
                "ORDER BY id DESC LIMIT 1"
            )
            g_res = await db.execute(group_stmt, {"phone_pat": f"%{clean_digits}%"})
            g_row = g_res.first()
            if g_row:
                g_name, g_user_id = g_row[0], g_row[1]
                if (not resolved_name or resolved_name.startswith("+")) and g_name and str(g_name).strip():
                    resolved_name = str(g_name).strip()
                if eff_broker_id is None and g_user_id is not None:
                    eff_broker_id = g_user_id
        except Exception as e:
            logger.warning(f"Failed to lookup GroupDetail for {clean_phone}: {e}")

    if eff_broker_id is None:
        try:
            cfg_stmt = select(WhatsAppFlowConfig.selected_broker_id).where(WhatsAppFlowConfig.id == 1)
            eff_broker_id = (await db.execute(cfg_stmt)).scalar_one_or_none()
        except Exception:
            pass
    if eff_broker_id is None:
        try:
            acc_stmt = select(WhatsAppAccount.broker_id).where(WhatsAppAccount.is_active == True).order_by(WhatsAppAccount.id.desc()).limit(1)
            eff_broker_id = (await db.execute(acc_stmt)).scalar_one_or_none()
        except Exception:
            pass

    # 1. Find or create Contact & Conversation
    contact, conv = await _get_or_create_contact_and_conv(
        db, clean_phone, resolved_name, broker_id=eff_broker_id
    )

    # 3. Store message in Database
    now = utcnow()
    new_msg = Message(
        conversation_id=conv.id,
        broker_id=conv.broker_id,
        wamid=log_in.wamid,
        direction="outbound",
        message_type=log_in.message_type,
        text=log_in.text,
        media_url=log_in.media_url,
        media_filename=log_in.media_filename,
        status=log_in.status,
        timestamp=now
    )
    db.add(new_msg)
    
    # Update conversation metadata
    conv.last_message_text = log_in.text or f"[{log_in.message_type.capitalize()}]"
    conv.last_message_time = now
    conv.last_message_status = log_in.status
    
    await db.commit()
    await db.refresh(new_msg)
    
    # 4. Broadcast message creation to UI clients via WebSocket
    await manager.broadcast("NEW_MESSAGE", {
        "message": {
            "id": new_msg.id,
            "conversation_id": conv.id,
            "wamid": new_msg.wamid,
            "direction": new_msg.direction,
            "message_type": new_msg.message_type,
            "text": new_msg.text,
            "media_url": new_msg.media_url,
            "media_filename": new_msg.media_filename,
            "status": new_msg.status,
            "error_message": new_msg.error_message,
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
            "last_inbound_time": conv.last_inbound_time.isoformat() if conv.last_inbound_time else None
        }
    })

    return {"status": "success", "message_id": new_msg.id}


# --- Canned Responses API ---
@router.get("/canned-responses", response_model=List[CannedResponseItem])
async def get_canned_responses(db: AsyncSession = Depends(get_db)):
    """Lists predefined quick replies."""
    stmt = select(CannedResponse).order_by(CannedResponse.id.asc())
    res = await db.execute(stmt)
    items = res.scalars().all()
    
    # Seed default canned responses if table is empty
    if not items:
        defaults = [
            CannedResponse(shortcut="/greet", title="Welcome Greeting", body="Hello! Welcome to IPO Utility Support. How can we assist you today?", category="Greetings"),
            CannedResponse(shortcut="/order", title="Order Check", body="Please hold on while I check your order details in our system.", category="Orders"),
            CannedResponse(shortcut="/ipo_help", title="IPO Support", body="For IPO applications, kindly confirm your registered PAN and Group Name.", category="Support"),
            CannedResponse(shortcut="/thanks", title="Thank You", body="Thank you for contacting IPO Utility. Have a wonderful day ahead!", category="Closing"),
        ]
        db.add_all(defaults)
        await db.commit()
        res = await db.execute(stmt)
        items = res.scalars().all()
        
    return items


@router.post("/canned-responses", response_model=CannedResponseItem)
async def create_canned_response(
    item_in: CannedResponseCreate,
    db: AsyncSession = Depends(get_db)
):
    """Creates a new canned quick reply."""
    new_item = CannedResponse(**item_in.model_dump())
    db.add(new_item)
    await db.commit()
    await db.refresh(new_item)
    return new_item


@router.delete("/canned-responses/{item_id}")
async def delete_canned_response(
    item_id: int,
    db: AsyncSession = Depends(get_db)
):
    """Deletes a canned quick reply."""
    stmt = select(CannedResponse).where(CannedResponse.id == item_id)
    res = await db.execute(stmt)
    item = res.scalar_one_or_none()
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")
    await db.delete(item)
    await db.commit()
    return {"status": "deleted"}


@router.put("/contacts/{contact_id}", response_model=ContactResponse)
async def update_contact(
    request: Request,
    contact_id: int,
    payload: ContactUpdate,
    db: AsyncSession = Depends(get_db)
):
    """Updates a contact's display name and syncs with home_groupdetail if matching mobile exists."""
    session_broker_id = getattr(request.state, "broker_id", None)
    stmt = select(Contact).where(Contact.id == contact_id)
    if session_broker_id is not None:
        stmt = stmt.where(Contact.broker_id == session_broker_id)
    res = await db.execute(stmt)
    contact = res.scalar_one_or_none()
    if not contact:
        raise HTTPException(status_code=404, detail="Contact not found")

    new_name = payload.name.strip()
    if not new_name:
        raise HTTPException(status_code=400, detail="Name cannot be empty")

    contact.name = new_name
    contact.updated_at = utcnow()

    await db.commit()
    await db.refresh(contact)

    # Broadcast contact updated via websocket scoped to this broker
    await manager.broadcast("CONTACT_UPDATED", {
        "id": contact.id,
        "name": contact.name,
        "phone_number": contact.phone_number,
        "wa_profile_name": contact.wa_profile_name
    }, broker_id=contact.broker_id)

    return contact


# --- Dynamic Flow & WhatsApp Admin Settings Routes ---

@router.get("/flow-config", response_model=FlowConfigResponse)
async def get_flow_config(db: AsyncSession = Depends(get_db)):
    """Retrieves current WhatsApp Flow configuration, broker list, and available active IPOs."""
    # 1. Fetch or initialize config row 1
    stmt = select(WhatsAppFlowConfig).where(WhatsAppFlowConfig.id == 1)
    res = await db.execute(stmt)
    config = res.scalar_one_or_none()

    if not config:
        config = WhatsAppFlowConfig(
            id=1,
            broker_routing_mode="selected_broker",
            selected_broker_id=1,
            allowed_sides="BUY",
            selected_ipo_ids=[],
            pricing_mode="OPEN",
            is_rate_editable=True,
            fixed_rates={},
            updated_by="system"
        )
        db.add(config)
        await db.commit()
        await db.refresh(config)

    # 2. Fetch all active brokers from home_customuser
    broker_query = text(
        "SELECT id, username, first_name, last_name, Mobileno "
        "FROM home_customuser "
        "WHERE is_active = 1 "
        "ORDER BY username ASC"
    )
    b_res = await db.execute(broker_query)
    brokers = [
        BrokerItem(
            id=row[0],
            username=row[1] or f"broker_{row[0]}",
            first_name=row[2],
            last_name=row[3],
            phone_number=row[4]
        )
        for row in b_res.fetchall()
    ]

    # 3. Fetch active IPOs for the selected broker (or fallback to all active IPOs)
    target_broker_id = config.selected_broker_id or 56
    ipo_query = text(
        "SELECT id, IpoName "
        "FROM home_currentiponame "
        "WHERE user_id = :bid AND Active = 1 "
        "ORDER BY IpoName ASC"
    )
    ipo_res = await db.execute(ipo_query, {"bid": target_broker_id})
    available_ipos = [
        IpoItem(id=row[0], name=row[1], active=True)
        for row in ipo_res.fetchall()
    ]
    if not available_ipos:
        fallback_query = text(
            "SELECT MIN(id) as id, TRIM(IpoName) as IpoName "
            "FROM home_currentiponame "
            "WHERE Active = 1 AND IpoName IS NOT NULL AND TRIM(IpoName) != '' "
            "GROUP BY TRIM(IpoName) "
            "ORDER BY TRIM(IpoName) ASC"
        )
        fb_res = await db.execute(fallback_query)
        available_ipos = [
            IpoItem(id=row[0], name=row[1], active=True)
            for row in fb_res.fetchall()
        ]

    fr = config.fixed_rates or {}
    total_lots_val = fr.get("total_lots")
    try:
        total_lots_int = int(total_lots_val) if total_lots_val is not None and str(total_lots_val).strip() != "" else None
    except (ValueError, TypeError):
        total_lots_int = None

    return FlowConfigResponse(
        id=config.id,
        broker_routing_mode=config.broker_routing_mode,
        selected_broker_id=config.selected_broker_id,
        allowed_sides=config.allowed_sides,
        selected_ipo_ids=config.selected_ipo_ids or [],
        pricing_mode=config.pricing_mode,
        is_rate_editable=bool(config.is_rate_editable),
        total_lots=total_lots_int,
        fixed_rates=fr,
        updated_by=config.updated_by,
        updated_at=config.updated_at,
        brokers=brokers,
        available_ipos=available_ipos
    )


@router.post("/flow-config", response_model=FlowConfigResponse)
async def update_flow_config(
    payload: FlowConfigUpdate,
    db: AsyncSession = Depends(get_db)
):
    """Updates WhatsApp Flow dynamic parameters, active broker, allowed order types, and fixed rates."""
    stmt = select(WhatsAppFlowConfig).where(WhatsAppFlowConfig.id == 1)
    res = await db.execute(stmt)
    config = res.scalar_one_or_none()

    if not config:
        config = WhatsAppFlowConfig(id=1)
        db.add(config)

    config.broker_routing_mode = payload.broker_routing_mode
    config.selected_broker_id = payload.selected_broker_id
    config.allowed_sides = payload.allowed_sides
    config.selected_ipo_ids = payload.selected_ipo_ids
    config.pricing_mode = payload.pricing_mode
    config.is_rate_editable = payload.is_rate_editable

    # Save total_lots into fixed_rates dictionary so no schema migration is required
    fr = dict(payload.fixed_rates or {})
    if payload.total_lots is not None:
        fr["total_lots"] = payload.total_lots
    elif "total_lots" in fr:
        pass
    config.fixed_rates = fr

    config.updated_by = payload.updated_by or "admin"
    config.updated_at = utcnow()

    await db.commit()
    await db.refresh(config)

    # Broadcast updated configuration live to all connected sessions
    await manager.broadcast("FLOW_CONFIG_UPDATED", {
        "broker_routing_mode": config.broker_routing_mode,
        "selected_broker_id": config.selected_broker_id,
        "allowed_sides": config.allowed_sides,
        "pricing_mode": config.pricing_mode,
        "is_rate_editable": config.is_rate_editable
    })

    return await get_flow_config(db)


@router.get("/ipos", response_model=List[IpoItem])
async def get_active_ipos(
    request: Request,
    broker_id: Optional[int] = Query(None),
    scope: Optional[str] = Query("broker"),
    db: AsyncSession = Depends(get_db)
):
    """Retrieves active IPOs for the logged-in broker."""
    session_broker_id = getattr(request.state, "broker_id", None)
    if session_broker_id is not None:
        broker_id = session_broker_id
        scope = "broker"
    if scope == "all" or broker_id == 0:
        ipo_query = text(
            "SELECT MIN(id) as id, TRIM(IpoName) as IpoName "
            "FROM home_currentiponame "
            "WHERE Active = 1 AND IpoName IS NOT NULL AND TRIM(IpoName) != '' "
            "GROUP BY TRIM(IpoName) "
            "ORDER BY TRIM(IpoName) ASC"
        )
        ipo_res = await db.execute(ipo_query)
        return [IpoItem(id=row[0], name=row[1], active=True) for row in ipo_res.fetchall()]

    if not broker_id:
        # Default to selected broker from flow config or broker 56
        cfg_res = await db.execute(select(WhatsAppFlowConfig.selected_broker_id).where(WhatsAppFlowConfig.id == 1))
        broker_id = cfg_res.scalar_one_or_none() or 56

    ipo_query = text(
        "SELECT id, IpoName FROM home_currentiponame "
        "WHERE user_id = :bid AND Active = 1 "
        "ORDER BY IpoName ASC"
    )
    ipo_res = await db.execute(ipo_query, {"bid": broker_id})
    ipos = [IpoItem(id=row[0], name=row[1], active=True) for row in ipo_res.fetchall()]
    
    # If the chosen broker has 0 IPOs, fallback to all active IPOs
    if not ipos:
        fallback_query = text(
            "SELECT MIN(id) as id, TRIM(IpoName) as IpoName "
            "FROM home_currentiponame "
            "WHERE Active = 1 AND IpoName IS NOT NULL AND TRIM(IpoName) != '' "
            "GROUP BY TRIM(IpoName) "
            "ORDER BY TRIM(IpoName) ASC"
        )
        fb_res = await db.execute(fallback_query)
        ipos = [IpoItem(id=row[0], name=row[1], active=True) for row in fb_res.fetchall()]
        
    return ipos


@router.get("/groups", response_model=List[GroupItem])
async def get_broker_groups(
    request: Request,
    broker_id: Optional[int] = Query(None),
    db: AsyncSession = Depends(get_db)
):
    """Retrieves active groups/brokers with valid mobile numbers."""
    session_broker_id = getattr(request.state, "broker_id", None)
    if session_broker_id is not None:
        broker_id = session_broker_id
    elif not broker_id:
        cfg_res = await db.execute(select(WhatsAppFlowConfig.selected_broker_id).where(WhatsAppFlowConfig.id == 1))
        broker_id = cfg_res.scalar_one_or_none() or 56

    query = text(
        "SELECT id, GroupName, MobileNo, Active "
        "FROM home_groupdetail "
        "WHERE user_id = :bid AND Active = 1 AND MobileNo IS NOT NULL AND TRIM(MobileNo) != '' "
        "ORDER BY GroupName ASC"
    )
    res = await db.execute(query, {"bid": broker_id})
    groups = [
        GroupItem(id=row[0], name=row[1] or f"Group {row[0]}", mobile=str(row[2]).strip(), active=bool(row[3]))
        for row in res.fetchall()
    ]
    if not groups:
        # Fallback to all active groups
        fb_query = text(
            "SELECT id, GroupName, MobileNo, Active "
            "FROM home_groupdetail "
            "WHERE Active = 1 AND MobileNo IS NOT NULL AND TRIM(MobileNo) != '' "
            "ORDER BY GroupName ASC LIMIT 100"
        )
        fb_res = await db.execute(fb_query)
        groups = [
            GroupItem(id=row[0], name=row[1] or f"Group {row[0]}", mobile=str(row[2]).strip(), active=bool(row[3]))
            for row in fb_res.fetchall()
        ]
    return groups


@router.post("/campaigns/broadcast-flow", response_model=BroadcastCampaignResponse)
async def broadcast_flow_campaign(
    campaign_req: BroadcastCampaignRequest,
    db: AsyncSession = Depends(get_db)
):
    """Broadcasts a WhatsApp Flow order campaign to selected groups/brokers."""
    import httpx
    from ..config import settings

    target_phones = []

    # 1. Fetch mobile numbers from group_ids
    if campaign_req.group_ids:
        placeholders = ", ".join(f":gid_{i}" for i in range(len(campaign_req.group_ids)))
        params = {f"gid_{i}": gid for i, gid in enumerate(campaign_req.group_ids)}
        g_query = text(
            f"SELECT id, GroupName, MobileNo FROM home_groupdetail WHERE id IN ({placeholders})"
        )
        g_res = await db.execute(g_query, params)
        for row in g_res.fetchall():
            m = str(row[2]).strip()
            if m:
                target_phones.append({"group_id": row[0], "name": row[1], "phone": m})

    # 2. Add custom phones
    for p in (campaign_req.custom_phones or []):
        p_clean = str(p).strip()
        if p_clean:
            target_phones.append({"group_id": None, "name": f"+{p_clean}", "phone": p_clean})

    if not target_phones:
        raise HTTPException(status_code=400, detail="No valid target phone numbers found in selected groups.")

    broker_id = campaign_req.broker_id or 56
    flow_id = campaign_req.flow_id or settings.WHATSAPP_FLOW_ID
    flow_cta = campaign_req.cta_text or "Place IPO Order"
    header_text = campaign_req.header_text or "IPO Utility"
    body_text = campaign_req.body_text or "Tap the button below to view active IPOs and place your order."

    # Use broker's own Coexistence WhatsAppAccount if connected, otherwise global .env
    active_phone_id, active_token = await _get_active_whatsapp_creds(db, broker_id)

    url = f"https://graph.facebook.com/{settings.WHATSAPP_API_VERSION}/{active_phone_id}/messages"
    headers = {
        "Authorization": f"Bearer {active_token}",
        "Content-Type": "application/json"
    }

    sent_count = 0
    failed_count = 0
    details = []

    async with httpx.AsyncClient(timeout=15) as http_client:
        for item in target_phones:
            raw_phone = item["phone"]
            clean_phone = "".join(ch for ch in raw_phone if ch.isdigit())
            if len(clean_phone) == 10:
                clean_phone = "91" + clean_phone
            elif clean_phone.startswith("0") and len(clean_phone) == 11:
                clean_phone = "91" + clean_phone[1:]

            token_val = _build_flow_token(broker_id, clean_phone, settings.WHATSAPP_APP_SECRET)

            # Find or create Contact & Conversation safely (race-free)
            contact, conv = await _get_or_create_contact_and_conv(
                db, clean_phone, item["name"] or f"+{clean_phone}"
            )
            if contact.broker_id is None:
                contact.broker_id = broker_id
            if conv.broker_id is None:
                conv.broker_id = broker_id
            await db.flush()

            interactive_payload = {
                "messaging_product": "whatsapp",
                "recipient_type": "individual",
                "to": clean_phone,
                "type": "interactive",
                "interactive": {
                    "type": "flow",
                    "header": {
                        "type": "text",
                        "text": header_text
                    },
                    "body": {
                        "text": body_text
                    },
                    "footer": {
                        "text": "Instant Order Entry"
                    },
                    "action": {
                        "name": "flow",
                        "parameters": {
                            **({"mode": "draft"} if settings.WHATSAPP_FLOW_MODE == "draft" else {}),
                            "flow_message_version": "3",
                            "flow_token": token_val,
                            "flow_id": flow_id,
                            "flow_cta": flow_cta,
                            "flow_action": "navigate",
                            "flow_action_payload": {
                                "screen": "START"
                            }
                        }
                    }
                }
            }

            template_obj = {
                "name": campaign_req.template_name,
                "language": {"code": "en"},
            }
            if campaign_req.template_name not in ("ipo_order_flow_v1", "ipo_order_flow_v2") and settings.WHATSAPP_FLOW_MODE != "draft":
                template_obj["components"] = [
                    {
                        "type": "button",
                        "sub_type": "flow",
                        "index": "0",
                        "parameters": [
                            {
                                "type": "action",
                                "action": {
                                    "flow_token": token_val
                                }
                            }
                        ]
                    }
                ]

            template_payload = {
                "messaging_product": "whatsapp",
                "to": clean_phone,
                "type": "template",
                "template": template_obj,
            }

            wamid = None
            status = "sent"
            error_msg = None

            try:
                resp = await http_client.post(url, headers=headers, json=interactive_payload)
                if not resp.is_success:
                    resp = await http_client.post(url, headers=headers, json=template_payload)

                if not resp.is_success:
                    status = "failed"
                    error_msg = resp.text
                    failed_count += 1
                else:
                    data = resp.json()
                    wamid = data.get("messages", [{}])[0].get("id")
                    sent_count += 1
            except Exception as e:
                status = "failed"
                error_msg = str(e)
                failed_count += 1

            now = utcnow()
            new_msg = Message(
                conversation_id=conv.id,
                broker_id=broker_id,
                wamid=wamid,
                direction="outbound",
                message_type="flow",
                text=f"[{header_text}] {body_text}",
                status=status,
                error_message=error_msg,
                timestamp=now
            )
            db.add(new_msg)

            conv.last_message_text = f"[{flow_cta}] {header_text}"
            conv.last_message_time = now
            conv.last_message_status = status

            details.append({
                "name": item["name"],
                "phone": clean_phone,
                "status": status,
                "wamid": wamid,
                "error": error_msg
            })

    await db.commit()

    return BroadcastCampaignResponse(
        status="completed",
        total_targets=len(target_phones),
        sent_count=sent_count,
        failed_count=failed_count,
        details=details
    )


def _extract_phones_from_upload(filename: str, raw_bytes: bytes, limit: int = 250) -> List[str]:
    """Extracts, normalizes (91...), and deduplicates Indian/E.164 phone numbers from .xlsx or .csv."""
    import io, csv, re
    seen = set()
    phones: List[str] = []

    def _add_candidate(val):
        if val is None:
            return
        s = str(val).strip()
        if s.endswith(".0"):
            s = s[:-2]
        digits = re.sub(r"\D", "", s)
        if len(digits) == 10 and digits[0] in "6789":
            digits = "91" + digits
        elif len(digits) == 11 and digits.startswith("0") and digits[1] in "6789":
            digits = "91" + digits[1:]
        elif len(digits) == 12 and digits.startswith("91") and digits[2] in "6789":
            pass
        elif not (11 <= len(digits) <= 15):
            return
        if digits not in seen:
            seen.add(digits)
            phones.append(digits)

    lower_name = (filename or "").lower()
    if lower_name.endswith(".csv"):
        text_data = raw_bytes.decode("utf-8-sig", errors="ignore")
        for row in csv.reader(io.StringIO(text_data)):
            for cell in row:
                _add_candidate(cell)
                if len(phones) >= limit:
                    return phones
    elif lower_name.endswith(".xlsx"):
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(raw_bytes), read_only=True, data_only=True)
        try:
            for ws in wb.worksheets:
                for row in ws.iter_rows(values_only=True):
                    for cell in row:
                        _add_candidate(cell)
                        if len(phones) >= limit:
                            return phones
        finally:
            wb.close()
    else:
        raise HTTPException(status_code=400, detail="Unsupported file type. Please upload an .xlsx or .csv file.")

    return phones


@router.post("/campaigns/broadcast-excel", response_model=BroadcastCampaignResponse)
async def broadcast_template_excel(
    request: Request,
    file: UploadFile = File(...),
    template_name: str = Form(...),
    language_code: str = Form("en"),
    var1: str = Form(""),
    var2: str = Form(""),
    broker_id: Optional[int] = Form(None),
    max_targets: int = Form(250),
    db: AsyncSession = Depends(get_db),
):
    """Uploads an .xlsx or .csv phone list and broadcasts an approved Meta template."""
    import httpx
    from ..config import settings

    raw_bytes = await file.read()
    cap = max(1, min(int(max_targets or 250), 250))
    phones = _extract_phones_from_upload(file.filename or "", raw_bytes, limit=cap)
    if not phones:
        raise HTTPException(status_code=400, detail="No valid phone numbers found in the uploaded file.")

    session_broker_id = getattr(request.state, "broker_id", None)
    eff_broker_id = session_broker_id or broker_id or 56
    active_phone_id, active_token = await _get_active_whatsapp_creds(db, eff_broker_id)

    url = f"https://graph.facebook.com/{settings.WHATSAPP_API_VERSION}/{active_phone_id}/messages"
    headers = {"Authorization": f"Bearer {active_token}", "Content-Type": "application/json"}

    params_list = []
    if (var1 or "").strip():
        params_list.append({"type": "text", "text": var1.strip()})
    if (var2 or "").strip():
        params_list.append({"type": "text", "text": var2.strip()})

    template_obj = {
        "name": template_name.strip(),
        "language": {"code": (language_code or "en").strip()},
    }
    if params_list:
        template_obj["components"] = [{"type": "body", "parameters": params_list}]

    sent_count = 0
    failed_count = 0
    details = []

    async with httpx.AsyncClient(timeout=15) as http_client:
        for clean_phone in phones:
            contact, conv = await _get_or_create_contact_and_conv(
                db, clean_phone, f"+{clean_phone}", broker_id=eff_broker_id
            )
            payload = {
                "messaging_product": "whatsapp",
                "recipient_type": "individual",
                "to": clean_phone,
                "type": "template",
                "template": template_obj,
            }
            wamid = None
            status = "sent"
            err_msg = None
            try:
                resp = await http_client.post(url, headers=headers, json=payload)
                if resp.status_code < 400:
                    wamid = resp.json().get("messages", [{}])[0].get("id")
                    sent_count += 1
                    details.append({"name": f"+{clean_phone}", "phone": clean_phone, "status": "sent", "wamid": wamid})
                else:
                    status = "failed"
                    err_msg = resp.text[:300]
                    failed_count += 1
                    details.append({"name": f"+{clean_phone}", "phone": clean_phone, "status": "failed", "error": err_msg})
            except Exception as exc:
                status = "failed"
                err_msg = str(exc)[:300]
                failed_count += 1
                details.append({"name": f"+{clean_phone}", "phone": clean_phone, "status": "failed", "error": err_msg})

            msg_text = f"[Template: {template_name.strip()}]" + (f" ({var1.strip()})" if var1.strip() else "")
            new_msg = Message(
                conversation_id=conv.id,
                broker_id=conv.broker_id,
                wamid=wamid,
                direction="outbound",
                message_type="template",
                text=msg_text,
                status=status,
                error_message=err_msg,
                timestamp=utcnow(),
            )
            conv.last_message_text = msg_text
            conv.last_message_time = new_msg.timestamp
            conv.last_message_status = status
            db.add(new_msg)
            await db.commit()
            await db.refresh(new_msg)

            await manager.broadcast("NEW_MESSAGE", {
                "message": {
                    "id": new_msg.id,
                    "conversation_id": conv.id,
                    "wamid": new_msg.wamid,
                    "direction": new_msg.direction,
                    "message_type": new_msg.message_type,
                    "text": new_msg.text,
                    "status": new_msg.status,
                    "timestamp": new_msg.timestamp.isoformat(),
                },
                "conversation_id": conv.id,
            }, broker_id=conv.broker_id)
            await asyncio.sleep(0.12)

    return BroadcastCampaignResponse(
        status="completed",
        total_targets=len(phones),
        sent_count=sent_count,
        failed_count=failed_count,
        details=details,
    )


@router.get("/whatsapp-accounts", response_model=List[WhatsAppAccountResponse])
async def list_whatsapp_accounts(
    broker_id: Optional[int] = Query(None),
    db: AsyncSession = Depends(get_db)
):
    """Lists connected multi-tenant WhatsApp Business Accounts."""
    stmt = select(WhatsAppAccount).where(WhatsAppAccount.is_active == True)
    if broker_id is not None:
        stmt = stmt.where(WhatsAppAccount.broker_id == broker_id)
    res = await db.execute(stmt.order_by(WhatsAppAccount.id.desc()))
    return res.scalars().all()


@router.post("/embedded-signup/complete", response_model=WhatsAppAccountResponse)
async def complete_embedded_signup(
    req: EmbeddedSignupCompleteRequest,
    db: AsyncSession = Depends(get_db)
):
    """
    Exchanges Meta Embedded Signup OAuth code for a business token, subscribes the app to the WABA,
    and saves the connected phone_number_id + waba_id per broker for Coexistence & multi-tenancy.
    """
    import httpx
    from ..config import settings

    broker_id = req.broker_id or 1
    access_token = settings.WHATSAPP_ACCESS_TOKEN

    # 1. Exchange authorization code for access token if code + app secret are provided
    if req.code and settings.WHATSAPP_APP_SECRET:
        token_url = f"https://graph.facebook.com/{settings.WHATSAPP_API_VERSION}/oauth/access_token"
        params = {
            "client_id": settings.WHATSAPP_APP_ID,
            "client_secret": settings.WHATSAPP_APP_SECRET,
            "code": req.code,
        }
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                t_resp = await client.get(token_url, params=params)
                if t_resp.is_success:
                    exchanged = t_resp.json().get("access_token")
                    if exchanged:
                        access_token = exchanged
                else:
                    logger.warning(f"Embedded Signup token exchange failed: {t_resp.text}")
        except Exception as exc:
            logger.error(f"Embedded Signup token exchange error: {exc}")

    waba_id = req.waba_id or settings.WHATSAPP_BUSINESS_ACCOUNT_ID
    phone_number_id = req.phone_number_id or settings.WHATSAPP_PHONE_NUMBER_ID

    # 2. Subscribe our app to the newly connected WABA webhooks (including Coexistence fields)
    if waba_id and access_token:
        sub_url = f"https://graph.facebook.com/{settings.WHATSAPP_API_VERSION}/{waba_id}/subscribed_apps"
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                s_resp = await client.post(
                    sub_url,
                    headers={"Authorization": f"Bearer {access_token}"},
                    json={"subscribed_fields": ["messages", "smb_message_echoes", "smb_app_state_sync", "history"]},
                )
                logger.info(f"WABA {waba_id} subscribed_apps response: {s_resp.status_code} {s_resp.text}")
        except Exception as exc:
            logger.warning(f"Could not subscribe WABA {waba_id}: {exc}")

    # 2b. Zero-touch provisioning: register RSA public key, standard UTILITY templates, and IPO Flow
    if waba_id and phone_number_id and access_token:
        from ..provisioner import provision_broker_waba
        prov_summary = await provision_broker_waba(str(waba_id), str(phone_number_id), access_token)
        logger.info(f"Auto-provisioning summary for WABA {waba_id}: {prov_summary}")

    # 3. Upsert WhatsAppAccount record
    stmt = select(WhatsAppAccount).where(WhatsAppAccount.phone_number_id == str(phone_number_id))
    res = await db.execute(stmt)
    account = res.scalar_one_or_none()

    if account:
        account.broker_id = broker_id
        account.waba_id = str(waba_id)
        account.access_token = access_token
        account.coexistence_enabled = req.coexistence_enabled
        account.is_active = True
        if req.display_phone_number:
            account.display_phone_number = req.display_phone_number
        if req.business_name:
            account.business_name = req.business_name
    else:
        account = WhatsAppAccount(
            broker_id=broker_id,
            waba_id=str(waba_id),
            phone_number_id=str(phone_number_id),
            display_phone_number=req.display_phone_number,
            business_name=req.business_name,
            access_token=access_token,
            coexistence_enabled=req.coexistence_enabled,
            is_active=True,
        )
        db.add(account)

    await db.commit()
    await db.refresh(account)
    return account


@router.post("/whatsapp-accounts/{account_id}/provision")
async def provision_existing_account(
    account_id: int,
    db: AsyncSession = Depends(get_db),
):
    """Re-runs zero-touch Flow & Template provisioning for an existing WhatsAppAccount."""
    stmt = select(WhatsAppAccount).where(WhatsAppAccount.id == account_id)
    account = (await db.execute(stmt)).scalar_one_or_none()
    if not account:
        raise HTTPException(status_code=404, detail="WhatsAppAccount not found")
    if not account.waba_id or not account.phone_number_id or not account.access_token:
        raise HTTPException(status_code=400, detail="Account is missing WABA ID, Phone Number ID, or Access Token")

    from ..provisioner import provision_broker_waba
    summary = await provision_broker_waba(account.waba_id, account.phone_number_id, account.access_token)
    return {"account_id": account.id, "waba_id": account.waba_id, "provisioning": summary}


# --- Normalized Per-IPO / BUY-SELL Campaign Rates (Broker Tools Parity) ---

def _parse_optional_dt(val: Optional[str]) -> Optional[datetime]:
    if not val or not str(val).strip():
        return None
    try:
        dt = datetime.fromisoformat(str(val).strip())
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        return None


@router.get("/campaign-rates", response_model=List[CampaignRateResponse])
async def list_campaign_rates(
    request: Request,
    broker_id: Optional[int] = Query(None),
    ipo_id: Optional[int] = Query(None),
    db: AsyncSession = Depends(get_db)
):
    """Lists normalized rate rules for the Rate Dashboard."""
    session_broker_id = getattr(request.state, "broker_id", None)
    if session_broker_id is not None:
        broker_id = session_broker_id
    stmt = select(WhatsAppCampaignRate)
    if broker_id is not None:
        stmt = stmt.where(WhatsAppCampaignRate.broker_id == broker_id)
    if ipo_id is not None:
        stmt = stmt.where(WhatsAppCampaignRate.ipo_id == ipo_id)
    res = await db.execute(stmt.order_by(desc(WhatsAppCampaignRate.id)))
    return res.scalars().all()


@router.post("/campaign-rates/bulk", response_model=List[CampaignRateResponse])
async def save_campaign_rates_bulk(
    request: Request,
    payload: CampaignRateBulkSaveRequest,
    db: AsyncSession = Depends(get_db)
):
    """Creates or updates per-(IPO, BUY/SELL, Category, Investor) rate rules."""
    session_broker_id = getattr(request.state, "broker_id", None)
    if session_broker_id is not None:
        payload.broker_id = session_broker_id
    exp_dt = _parse_optional_dt(payload.expires_at)
    ipo_name = payload.ipo_name
    if not ipo_name:
        r_ipo = await db.execute(text("SELECT IpoName FROM home_currentiponame WHERE id = :iid"), {"iid": payload.ipo_id})
        ipo_name = r_ipo.scalar_one_or_none() or f"IPO #{payload.ipo_id}"

    saved_items = []
    for row in payload.rows:
        if row.rate <= 0:
            continue
        o_type = row.order_type.upper()
        inv_type = row.investor_type.upper()
        stmt = select(WhatsAppCampaignRate).where(
            WhatsAppCampaignRate.broker_id == payload.broker_id,
            WhatsAppCampaignRate.ipo_id == payload.ipo_id,
            WhatsAppCampaignRate.order_type == o_type,
            WhatsAppCampaignRate.order_category == row.order_category,
            WhatsAppCampaignRate.investor_type == inv_type,
            WhatsAppCampaignRate.strike_price == (row.strike_price or None),
        )
        existing = (await db.execute(stmt)).scalar_one_or_none()
        if existing:
            existing.ipo_name = ipo_name
            existing.rate = float(row.rate)
            existing.pool_qty = float(row.pool_qty or 0)
            existing.max_bid_qty = float(row.max_bid_qty or 0)
            existing.expires_at = exp_dt
            existing.active = bool(row.active)
            existing.updated_at = utcnow()
            saved_items.append(existing)
        else:
            item = WhatsAppCampaignRate(
                broker_id=payload.broker_id,
                ipo_id=payload.ipo_id,
                ipo_name=ipo_name,
                order_type=o_type,
                order_category=row.order_category,
                investor_type=inv_type,
                rate=float(row.rate),
                pool_qty=float(row.pool_qty or 0),
                max_bid_qty=float(row.max_bid_qty or 0),
                strike_price=row.strike_price or None,
                expires_at=exp_dt,
                active=bool(row.active),
            )
            db.add(item)
            saved_items.append(item)

    await db.commit()
    for it in saved_items:
        await db.refresh(it)
    return saved_items


@router.patch("/campaign-rates/{rate_id}", response_model=CampaignRateResponse)
async def update_campaign_rate(
    request: Request,
    rate_id: int,
    payload: CampaignRateUpdateRequest,
    db: AsyncSession = Depends(get_db)
):
    """Updates an individual rate rule from the Rate Dashboard."""
    session_broker_id = getattr(request.state, "broker_id", None)
    stmt = select(WhatsAppCampaignRate).where(WhatsAppCampaignRate.id == rate_id)
    if session_broker_id is not None:
        stmt = stmt.where(WhatsAppCampaignRate.broker_id == session_broker_id)
    item = (await db.execute(stmt)).scalar_one_or_none()
    if not item:
        raise HTTPException(status_code=404, detail="Rate rule not found")

    if payload.rate is not None:
        item.rate = float(payload.rate)
    if payload.pool_qty is not None:
        item.pool_qty = float(payload.pool_qty)
        if payload.active is None and item.pool_qty > 0:
            item.active = True
    if payload.max_bid_qty is not None:
        item.max_bid_qty = float(payload.max_bid_qty)
    if payload.strike_price is not None:
        item.strike_price = payload.strike_price or None
    if payload.active is not None:
        item.active = bool(payload.active)
    if payload.expires_at is not None:
        item.expires_at = _parse_optional_dt(payload.expires_at)
    item.updated_at = utcnow()

    await db.commit()
    await db.refresh(item)
    return item


@router.delete("/campaign-rates/{rate_id}")
async def delete_campaign_rate(
    request: Request,
    rate_id: int,
    db: AsyncSession = Depends(get_db)
):
    """Deletes a rate rule from the Rate Dashboard."""
    session_broker_id = getattr(request.state, "broker_id", None)
    stmt = select(WhatsAppCampaignRate).where(WhatsAppCampaignRate.id == rate_id)
    if session_broker_id is not None:
        stmt = stmt.where(WhatsAppCampaignRate.broker_id == session_broker_id)
    item = (await db.execute(stmt)).scalar_one_or_none()
    if not item:
        raise HTTPException(status_code=404, detail="Rate rule not found")
    await db.delete(item)
    await db.commit()
    return {"status": "deleted", "id": rate_id}


async def _get_waba_and_token(db: AsyncSession, broker_id: Optional[int] = None) -> tuple[str, str]:
    """Returns (waba_id, access_token) from active WhatsAppAccount, falling back to .env settings."""
    from ..config import settings
    stmt = select(WhatsAppAccount).where(WhatsAppAccount.is_active == True)
    if broker_id is not None:
        stmt = stmt.where(WhatsAppAccount.broker_id == broker_id)
    stmt = stmt.order_by(WhatsAppAccount.id.desc()).limit(1)
    acc = (await db.execute(stmt)).scalar_one_or_none()
    if acc and acc.waba_id and acc.access_token:
        return acc.waba_id, acc.access_token
    return settings.WHATSAPP_BUSINESS_ACCOUNT_ID, settings.WHATSAPP_ACCESS_TOKEN


@router.get("/flows")
async def list_meta_flows(
    request: Request,
    broker_id: Optional[int] = Query(None),
    db: AsyncSession = Depends(get_db)
):
    """Fetches available WhatsApp Flows (id, name, status) from Meta Graph API for the active WABA."""
    import httpx
    from ..config import settings

    eff_broker_id = broker_id if broker_id is not None else getattr(request.state, "broker_id", None)
    waba_id, token = await _get_waba_and_token(db, eff_broker_id)

    url = f"https://graph.facebook.com/{settings.WHATSAPP_API_VERSION}/{waba_id}/flows?fields=id,name,status,categories"
    flows = []
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(url, headers={"Authorization": f"Bearer {token}"})
            if resp.is_success:
                flows = resp.json().get("data", [])
            else:
                logger.warning(f"Meta flows fetch returned {resp.status_code}: {resp.text}")
    except Exception as exc:
        logger.warning(f"Could not fetch Meta flows: {exc}")

    if not flows:
        flows = [{"id": settings.WHATSAPP_FLOW_ID, "name": "Default IPO Flow", "status": settings.WHATSAPP_FLOW_MODE.upper()}]

    return {"waba_id": waba_id, "flows": flows}


@router.get("/templates")
async def list_meta_templates(
    request: Request,
    broker_id: Optional[int] = Query(None),
    db: AsyncSession = Depends(get_db)
):
    """Fetches WhatsApp Message Templates (name, status, category, language) from Meta Graph API."""
    import httpx
    from ..config import settings

    eff_broker_id = broker_id if broker_id is not None else getattr(request.state, "broker_id", None)
    waba_id, token = await _get_waba_and_token(db, eff_broker_id)

    url = f"https://graph.facebook.com/{settings.WHATSAPP_API_VERSION}/{waba_id}/message_templates?fields=id,name,status,category,language&limit=50"
    templates = []
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(url, headers={"Authorization": f"Bearer {token}"})
            if resp.is_success:
                templates = resp.json().get("data", [])
            else:
                logger.warning(f"Meta templates fetch returned {resp.status_code}: {resp.text}")
    except Exception as exc:
        logger.warning(f"Could not fetch Meta templates: {exc}")

    return {"waba_id": waba_id, "templates": templates}




