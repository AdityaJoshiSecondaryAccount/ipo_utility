from datetime import datetime, timezone
from sqlalchemy import Column, Integer, String, Text, Boolean, DateTime, ForeignKey, Index, BigInteger, JSON, Float
from sqlalchemy.orm import relationship
from .database import Base

def utcnow():
    return datetime.now(timezone.utc)

class Contact(Base):
    __tablename__ = "contacts"

    id = Column(Integer, primary_key=True, index=True)
    broker_id = Column(Integer, nullable=True, index=True)
    phone_number = Column(String(50), index=True, nullable=False)
    name = Column(String(200), nullable=True)
    wa_profile_name = Column(String(200), nullable=True)
    avatar_url = Column(String(500), nullable=True)
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)

    conversations = relationship("Conversation", back_populates="contact", cascade="all, delete-orphan")

    __table_args__ = (
        Index("unique_broker_contact_phone", "broker_id", "phone_number", unique=True),
    )


class Conversation(Base):
    __tablename__ = "conversations"

    id = Column(Integer, primary_key=True, index=True)
    broker_id = Column(Integer, nullable=True, index=True)
    contact_id = Column(Integer, ForeignKey("contacts.id"), nullable=False)
    unread_count = Column(Integer, default=0)
    last_message_text = Column(Text, nullable=True)
    last_message_time = Column(DateTime, default=utcnow, index=True)
    last_message_status = Column(String(20), default="sent")  # sent, delivered, read, failed
    last_inbound_time = Column(DateTime, nullable=True)  # For tracking 24-hr session window
    is_archived = Column(Boolean, default=False)
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)

    contact = relationship("Contact", back_populates="conversations")
    messages = relationship("Message", back_populates="conversation", order_by="Message.timestamp", cascade="all, delete-orphan")

    __table_args__ = (
        Index("unique_broker_conversation", "broker_id", "contact_id", unique=True),
    )


class Message(Base):
    __tablename__ = "messages"

    id = Column(Integer, primary_key=True, index=True)
    broker_id = Column(Integer, nullable=True, index=True)
    conversation_id = Column(Integer, ForeignKey("conversations.id"), nullable=False, index=True)
    wamid = Column(String(100), unique=True, index=True, nullable=True)
    direction = Column(String(10), nullable=False)  # "inbound" or "outbound"
    message_type = Column(String(20), default="text")  # text, image, document, audio, video, interactive, template
    text = Column(Text, nullable=True)
    media_id = Column(String(100), nullable=True)
    media_url = Column(String(1000), nullable=True)
    media_mime_type = Column(String(100), nullable=True)
    media_filename = Column(String(255), nullable=True)
    status = Column(String(20), default="sent")  # pending, sent, delivered, read, failed
    error_message = Column(Text, nullable=True)
    timestamp = Column(DateTime, default=utcnow, index=True)
    raw_payload = Column(Text, nullable=True)

    conversation = relationship("Conversation", back_populates="messages")


class CannedResponse(Base):
    __tablename__ = "canned_responses"

    id = Column(Integer, primary_key=True, index=True)
    shortcut = Column(String(50), unique=True, index=True, nullable=False)
    title = Column(String(100), nullable=False)
    body = Column(Text, nullable=False)
    category = Column(String(50), default="General")


class WhatsAppFlowConfig(Base):
    __tablename__ = "whatsapp_flow_config"

    id = Column(Integer, primary_key=True, index=True)
    broker_routing_mode = Column(String(30), default="selected_broker")
    selected_broker_id = Column(BigInteger, nullable=True)
    allowed_sides = Column(String(20), default="BUY")
    selected_ipo_ids = Column(JSON, nullable=True)
    pricing_mode = Column(String(20), default="OPEN")
    is_rate_editable = Column(Boolean, default=True)
    fixed_rates = Column(JSON, nullable=True)
    updated_by = Column(String(150), nullable=True)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)


class WhatsAppAccount(Base):
    """Per-broker / multi-tenant WhatsApp Business Account credentials (Coexistence & Cloud API)."""
    __tablename__ = "whatsapp_accounts"

    id = Column(Integer, primary_key=True, index=True)
    broker_id = Column(Integer, nullable=False, index=True)
    waba_id = Column(String(64), nullable=False, index=True)
    phone_number_id = Column(String(64), unique=True, nullable=False, index=True)
    display_phone_number = Column(String(50), nullable=True)
    business_name = Column(String(200), nullable=True)
    access_token = Column(Text, nullable=False)
    coexistence_enabled = Column(Boolean, default=True)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)


class WhatsAppCampaignRate(Base):
    """Normalized per-(Broker, IPO, BUY/SELL, Category, Investor) rate & quota rules (Broker Tools parity)."""
    __tablename__ = "whatsapp_campaign_rates"

    id = Column(Integer, primary_key=True, index=True)
    broker_id = Column(Integer, nullable=False, index=True)
    ipo_id = Column(Integer, nullable=False, index=True)
    ipo_name = Column(String(200), nullable=True)
    order_type = Column(String(10), nullable=False, default="BUY")  # BUY / SELL
    order_category = Column(String(50), nullable=False)  # Kostak, Subject To, Premium, CALL, PUT
    investor_type = Column(String(50), nullable=False)  # RETAIL, SHNI, BHNI, PREMIUM, OPTIONS
    rate = Column(Float, nullable=False, default=0.0)
    pool_qty = Column(Float, nullable=False, default=0.0)  # 0 = unlimited
    max_bid_qty = Column(Float, nullable=False, default=0.0)  # 0 = unlimited
    strike_price = Column(String(100), nullable=True)  # Strike for CALL/PUT or 'Premium'
    expires_at = Column(DateTime, nullable=True)
    active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)



