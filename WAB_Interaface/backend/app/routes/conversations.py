import logging
from datetime import datetime, timezone, timedelta
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc, func, text
from sqlalchemy.orm import selectinload

from ..database import get_db
from ..models import Contact, Conversation, Message, CannedResponse, WhatsAppFlowConfig, utcnow
from ..schemas import (
    ConversationResponse, MessageResponse, MessageCreate,
    CannedResponseItem, CannedResponseCreate, OutboundLogCreate,
    ContactUpdate, ContactResponse,
    FlowConfigResponse, FlowConfigUpdate, BrokerItem, IpoItem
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
    search: Optional[str] = None,
    unread_only: bool = False,
    broker_id: Optional[int] = Query(None),
    db: AsyncSession = Depends(get_db)
):
    """Lists all conversations ordered by most recent message, optionally filtered by broker_id."""
    query = select(Conversation).options(selectinload(Conversation.contact)).order_by(desc(Conversation.last_message_time))
    
    if broker_id is not None:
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
    conv_id: int,
    db: AsyncSession = Depends(get_db)
):
    """Retrieves all messages for a given conversation."""
    stmt = select(Message).where(Message.conversation_id == conv_id).order_by(Message.timestamp.asc())
    result = await db.execute(stmt)
    messages = result.scalars().all()
    return messages


@router.delete("/messages/{message_id}")
async def delete_message(
    message_id: int,
    db: AsyncSession = Depends(get_db)
):
    """Deletes a message by its ID and synchronizes conversation state."""
    stmt = select(Message).where(Message.id == message_id)
    result = await db.execute(stmt)
    msg = result.scalar_one_or_none()
    if not msg:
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
    conv_id: int,
    db: AsyncSession = Depends(get_db)
):
    """
    Resets the unread count for a conversation and sends Read Receipts (Blue Ticks) to Meta.
    """
    stmt = select(Conversation).where(Conversation.id == conv_id)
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

@router.post("/messages/send-flow")
async def send_flow_template(
    flow_req: FlowRequest,
    db: AsyncSession = Depends(get_db)
):
    clean_phone = flow_req.phone_number.replace("+", "").replace(" ", "").replace("-", "")
    token_val = f"{flow_req.broker_id}:{clean_phone}" if flow_req.broker_id else clean_phone
    
    # 1. Find or create Contact & Conversation
    stmt = select(Contact).where(Contact.phone_number == clean_phone)
    result = await db.execute(stmt)
    contact = result.scalar_one_or_none()
    if not contact:
        contact = Contact(phone_number=clean_phone, name=f"+{clean_phone}")
        db.add(contact)
        await db.flush()
        
    stmt = select(Conversation).where(Conversation.contact_id == contact.id)
    result = await db.execute(stmt)
    conv = result.scalar_one_or_none()
    if not conv:
        conv = Conversation(contact_id=contact.id)
        db.add(conv)
        await db.flush()

    import httpx
    from app.config import settings
    url = f"https://graph.facebook.com/{settings.WHATSAPP_API_VERSION}/{settings.WHATSAPP_PHONE_NUMBER_ID}/messages"
    headers = {
        "Authorization": f"Bearer {settings.WHATSAPP_ACCESS_TOKEN}",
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
                    "mode": "draft",
                    "flow_message_version": "3",
                    "flow_token": token_val,
                    "flow_id": "1032833092921731",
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
    msg_in: MessageCreate,
    db: AsyncSession = Depends(get_db)
):
    """
    Sends an employee reply to a customer through WhatsApp Cloud API.
    """
    clean_phone = msg_in.phone_number.replace("+", "").replace(" ", "").replace("-", "")
    
    # 1. Find or create Contact & Conversation
    stmt = select(Contact).where(Contact.phone_number == clean_phone)
    result = await db.execute(stmt)
    contact = result.scalar_one_or_none()
    if not contact:
        contact = Contact(phone_number=clean_phone, name=f"+{clean_phone}")
        db.add(contact)
        await db.flush()
        
    stmt = select(Conversation).where(Conversation.contact_id == contact.id)
    result = await db.execute(stmt)
    conv = result.scalar_one_or_none()
    if not conv:
        conv = Conversation(contact_id=contact.id)
        db.add(conv)
        await db.flush()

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
                media_id = await whatsapp_client.upload_media(str(local_path), mime_type or "application/octet-stream")

        if msg_in.message_type == "image" and msg_in.media_url:
            resp = await whatsapp_client.send_image_message(
                clean_phone, 
                image_url=msg_in.media_url if not media_id else None, 
                caption=msg_in.text,
                media_id=media_id
            )
        elif msg_in.message_type == "document" and msg_in.media_url:
            resp = await whatsapp_client.send_document_message(
                clean_phone, 
                document_url=msg_in.media_url if not media_id else None, 
                filename=msg_in.media_filename, 
                caption=msg_in.text,
                media_id=media_id
            )
        else:
            if not msg_in.text:
                raise HTTPException(status_code=400, detail="Message text is required")
            resp = await whatsapp_client.send_text_message(clean_phone, msg_in.text)
            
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
    """Simulates an incoming WhatsApp message for 6355783769 or 7016868618 directly from UI."""
    from ..webhook_handler import process_webhook_payload
    import time
    phone = "916355783769" if phone_choice == "1" else "917016868618"
    name = "Aditya (6355783769)" if phone_choice == "1" else "Prateek (7016868618)"
    
    mock_payload = {
        "object": "whatsapp_business_account",
        "entry": [{
            "id": "1001693916214003",
            "changes": [{
                "value": {
                    "messaging_product": "whatsapp",
                    "metadata": {
                        "display_phone_number": "1287337667797572",
                        "phone_number_id": "1287337667797572"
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
    
    # Resolve contact name
    resolved_name = (log_in.contact_name or "").strip()
    if not resolved_name or resolved_name.startswith("+"):
        try:
            clean_digits = clean_phone[-10:]
            group_stmt = text(
                "SELECT GroupName FROM home_groupdetail "
                "WHERE REPLACE(REPLACE(MobileNo, ' ', ''), '-', '') LIKE :phone_pat AND Active = 1 "
                "ORDER BY id DESC LIMIT 1"
            )
            g_res = await db.execute(group_stmt, {"phone_pat": f"%{clean_digits}%"})
            g_name = g_res.scalar_one_or_none()
            if g_name and g_name.strip():
                resolved_name = g_name.strip()
        except Exception as e:
            logger.warning(f"Failed to lookup GroupDetail name for {clean_phone}: {e}")

    # 1. Find or create Contact & Conversation
    stmt = select(Contact).where(Contact.phone_number == clean_phone)
    result = await db.execute(stmt)
    contact = result.scalar_one_or_none()
    if not contact:
        contact = Contact(phone_number=clean_phone, name=resolved_name or f"+{clean_phone}")
        db.add(contact)
        await db.flush()
    elif resolved_name and (not contact.name or contact.name.startswith("+") or contact.name == clean_phone):
        contact.name = resolved_name
        await db.flush()
        
    stmt = select(Conversation).where(Conversation.contact_id == contact.id)
    result = await db.execute(stmt)
    conv = result.scalar_one_or_none()
    if not conv:
        conv = Conversation(contact_id=contact.id)
        db.add(conv)
        await db.flush()

    # 3. Store message in Database
    now = utcnow()
    new_msg = Message(
        conversation_id=conv.id,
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
    contact_id: int,
    payload: ContactUpdate,
    db: AsyncSession = Depends(get_db)
):
    """Updates a contact's display name and syncs with home_groupdetail if matching mobile exists."""
    stmt = select(Contact).where(Contact.id == contact_id)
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

    # Broadcast contact updated via websocket so all open tabs refresh name immediately
    await manager.broadcast("CONTACT_UPDATED", {
        "id": contact.id,
        "name": contact.name,
        "phone_number": contact.phone_number,
        "wa_profile_name": contact.wa_profile_name
    })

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

    return FlowConfigResponse(
        id=config.id,
        broker_routing_mode=config.broker_routing_mode,
        selected_broker_id=config.selected_broker_id,
        allowed_sides=config.allowed_sides,
        selected_ipo_ids=config.selected_ipo_ids or [],
        pricing_mode=config.pricing_mode,
        is_rate_editable=bool(config.is_rate_editable),
        fixed_rates=config.fixed_rates or {},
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
    config.fixed_rates = payload.fixed_rates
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
    broker_id: Optional[int] = Query(None),
    scope: Optional[str] = Query("broker"),
    db: AsyncSession = Depends(get_db)
):
    """Retrieves active IPOs for a given broker or across all brokers."""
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

