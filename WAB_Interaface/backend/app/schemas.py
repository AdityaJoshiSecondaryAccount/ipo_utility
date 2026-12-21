from datetime import datetime, timezone
from typing import Optional, List, Any
from pydantic import BaseModel, Field, field_serializer


# confirming the commit

def serialize_datetime(dt: Optional[datetime]) -> Optional[str]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()

class ContactBase(BaseModel):
    phone_number: str
    name: Optional[str] = None
    wa_profile_name: Optional[str] = None
    avatar_url: Optional[str] = None

class ContactUpdate(BaseModel):
    name: str

class ContactResponse(ContactBase):
    id: int
    created_at: datetime
    updated_at: datetime

    @field_serializer("created_at", "updated_at")
    def serialize_dates(self, dt: datetime) -> str:
        return serialize_datetime(dt)

    class Config:
        from_attributes = True

class MessageBase(BaseModel):
    text: Optional[str] = None
    message_type: str = "text"
    media_url: Optional[str] = None
    media_mime_type: Optional[str] = None
    media_filename: Optional[str] = None

class MessageCreate(BaseModel):
    phone_number: str
    text: Optional[str] = None
    message_type: str = "text"
    media_url: Optional[str] = None
    media_filename: Optional[str] = None

class OutboundLogCreate(BaseModel):
    phone_number: str
    text: Optional[str] = None
    contact_name: Optional[str] = None
    message_type: str = "text"
    media_url: Optional[str] = None
    media_filename: Optional[str] = None
    wamid: Optional[str] = None
    status: str = "sent"
    broker_id: Optional[int] = None

class MessageResponse(BaseModel):
    id: int
    conversation_id: int
    wamid: Optional[str] = None
    direction: str
    message_type: str
    text: Optional[str] = None
    media_url: Optional[str] = None
    media_mime_type: Optional[str] = None
    media_filename: Optional[str] = None
    status: str
    error_message: Optional[str] = None
    timestamp: datetime

    @field_serializer("timestamp")
    def serialize_timestamp(self, dt: datetime) -> str:
        return serialize_datetime(dt)

    class Config:
        from_attributes = True

class ConversationResponse(BaseModel):
    id: int
    contact: ContactResponse
    unread_count: int
    last_message_text: Optional[str] = None
    last_message_time: Optional[datetime] = None
    last_message_status: Optional[str] = None
    last_inbound_time: Optional[datetime] = None
    is_window_open: bool = False
    is_archived: bool = False

    @field_serializer("last_message_time", "last_inbound_time")
    def serialize_conversation_dates(self, dt: Optional[datetime]) -> Optional[str]:
        return serialize_datetime(dt)

    class Config:
        from_attributes = True

class CannedResponseItem(BaseModel):
    id: int
    shortcut: str
    title: str
    body: str
    category: str

    class Config:
        from_attributes = True

class CannedResponseCreate(BaseModel):
    shortcut: str
    title: str
    body: str
    category: str = "General"


class BrokerItem(BaseModel):
    id: int
    username: str
    phone_number: Optional[str] = None
    first_name: Optional[str] = None
    last_name: Optional[str] = None


class IpoItem(BaseModel):
    id: int
    name: str
    active: bool = True


class FlowConfigUpdate(BaseModel):
    broker_routing_mode: str = "selected_broker"  # "selected_broker" or "client_broker"
    selected_broker_id: Optional[int] = None
    allowed_sides: str = "BUY"  # "BUY", "SELL", "BOTH"
    selected_ipo_ids: List[int] = []
    pricing_mode: str = "OPEN"  # "OPEN" or "FIXED"
    is_rate_editable: bool = True
    total_lots: Optional[int] = None
    fixed_rates: dict = {}
    updated_by: Optional[str] = None


class FlowConfigResponse(BaseModel):
    id: int
    broker_routing_mode: str
    selected_broker_id: Optional[int] = None
    allowed_sides: str
    selected_ipo_ids: List[int] = []
    pricing_mode: str
    is_rate_editable: bool
    total_lots: Optional[int] = None
    fixed_rates: dict = {}
    updated_by: Optional[str] = None
    updated_at: Optional[datetime] = None
    brokers: List[BrokerItem] = []
    available_ipos: List[IpoItem] = []

    @field_serializer("updated_at")
    def serialize_dates(self, dt: Optional[datetime]) -> Optional[str]:
        return serialize_datetime(dt)


class GroupItem(BaseModel):
    id: int
    name: str
    mobile: str
    active: bool = True


class BroadcastCampaignRequest(BaseModel):
    broker_id: Optional[int] = None
    template_name: str = "ipo_order_flow_v1"
    header_text: Optional[str] = "IPO Bidding Open"
    body_text: Optional[str] = "Tap the button below to view live rates and place your order."
    cta_text: Optional[str] = "Place IPO Order"
    flow_id: Optional[str] = "1032833092921731"
    group_ids: List[int] = []
    custom_phones: Optional[List[str]] = []


class BroadcastCampaignResponse(BaseModel):
    status: str
    total_targets: int
    sent_count: int
    failed_count: int
    details: List[dict] = []


class EmbeddedSignupCompleteRequest(BaseModel):
    broker_id: Optional[int] = None
    code: Optional[str] = None
    waba_id: Optional[str] = None
    phone_number_id: Optional[str] = None
    display_phone_number: Optional[str] = None
    business_name: Optional[str] = None
    coexistence_enabled: bool = True


class WhatsAppAccountResponse(BaseModel):
    id: int
    broker_id: int
    waba_id: str
    phone_number_id: str
    display_phone_number: Optional[str] = None
    business_name: Optional[str] = None
    coexistence_enabled: bool = True
    is_active: bool = True
    created_at: Optional[datetime] = None

    @field_serializer("created_at")
    def serialize_created_at(self, dt: Optional[datetime]) -> Optional[str]:
        return serialize_datetime(dt)

    class Config:
        from_attributes = True


class CampaignRateRowInput(BaseModel):
    order_type: str = "BUY"
    order_category: str
    investor_type: str
    rate: float
    pool_qty: float = 0.0
    max_bid_qty: float = 0.0
    strike_price: Optional[str] = None
    active: bool = True


class CampaignRateBulkSaveRequest(BaseModel):
    broker_id: int
    ipo_id: int
    ipo_name: Optional[str] = None
    expires_at: Optional[str] = None
    rows: List[CampaignRateRowInput] = []


class CampaignRateUpdateRequest(BaseModel):
    rate: Optional[float] = None
    pool_qty: Optional[float] = None
    max_bid_qty: Optional[float] = None
    strike_price: Optional[str] = None
    active: Optional[bool] = None
    expires_at: Optional[str] = None


class CampaignRateResponse(BaseModel):
    id: int
    broker_id: int
    ipo_id: int
    ipo_name: Optional[str] = None
    order_type: str
    order_category: str
    investor_type: str
    rate: float
    pool_qty: float
    max_bid_qty: float
    strike_price: Optional[str] = None
    expires_at: Optional[datetime] = None
    active: bool
    updated_at: Optional[datetime] = None

    @field_serializer("expires_at", "updated_at")
    def serialize_rate_dates(self, dt: Optional[datetime]) -> Optional[str]:
        return serialize_datetime(dt)

    class Config:
        from_attributes = True




    class Config:
        from_attributes = True

