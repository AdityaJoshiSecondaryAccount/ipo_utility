from django.db import models
from django.conf import settings
from home.models import GroupDetail


class Contact(models.Model):
    broker = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True, related_name="whatsapp_contacts", db_constraint=False)
    phone_number = models.CharField(max_length=50, db_index=True)
    name = models.CharField(max_length=200, blank=True, null=True)
    wa_profile_name = models.CharField(max_length=200, blank=True, null=True)
    avatar_url = models.CharField(max_length=500, blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "contacts"
        constraints = [
            models.UniqueConstraint(fields=["broker", "phone_number"], name="unique_broker_contact_phone")
        ]

    def __str__(self):
        return f"{self.name or self.phone_number}"


class Conversation(models.Model):
    broker = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True, related_name="whatsapp_conversations", db_constraint=False)
    contact = models.ForeignKey(Contact, on_delete=models.CASCADE, related_name="conversations")
    group = models.ForeignKey(GroupDetail, on_delete=models.SET_NULL, null=True, blank=True, related_name="conversations")
    unread_count = models.IntegerField(default=0)
    last_message_text = models.TextField(blank=True, null=True)
    last_message_time = models.DateTimeField(auto_now_add=True, db_index=True)
    last_message_status = models.CharField(max_length=20, default="sent")
    last_inbound_time = models.DateTimeField(blank=True, null=True)
    is_archived = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "conversations"
        constraints = [
            models.UniqueConstraint(fields=["broker", "contact"], name="unique_broker_conversation")
        ]

    def __str__(self):
        return f"Conversation with {self.contact.phone_number}"


class Message(models.Model):
    broker = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True, related_name="whatsapp_messages", db_constraint=False)
    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="messages")
    wamid = models.CharField(max_length=100, unique=True, db_index=True, null=True, blank=True)
    direction = models.CharField(max_length=10)  # "inbound" or "outbound"
    message_type = models.CharField(max_length=20, default="text")
    text = models.TextField(blank=True, null=True)
    media_id = models.CharField(max_length=100, blank=True, null=True)
    media_url = models.CharField(max_length=1000, blank=True, null=True)
    media_mime_type = models.CharField(max_length=100, blank=True, null=True)
    media_filename = models.CharField(max_length=255, blank=True, null=True)
    status = models.CharField(max_length=20, default="sent")
    error_message = models.TextField(blank=True, null=True)
    timestamp = models.DateTimeField(auto_now_add=True, db_index=True)
    raw_payload = models.TextField(blank=True, null=True)

    class Meta:
        db_table = "messages"

    def __str__(self):
        return f"Message {self.id} [{self.direction}] ({self.message_type})"


class CannedResponse(models.Model):
    shortcut = models.CharField(max_length=50, unique=True, db_index=True)
    title = models.CharField(max_length=100)
    body = models.TextField()
    category = models.CharField(max_length=50, default="General")

    class Meta:
        db_table = "canned_responses"

    def __str__(self):
        return f"{self.shortcut} - {self.title}"


class WhatsAppFlowConfig(models.Model):
    broker_routing_mode = models.CharField(max_length=30, default="selected_broker")
    selected_broker = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="flow_configs",
        db_constraint=False
    )
    allowed_sides = models.CharField(max_length=20, default="BUY")  # BUY, SELL, BOTH
    selected_ipo_ids = models.JSONField(default=list, blank=True)
    pricing_mode = models.CharField(max_length=20, default="OPEN")  # OPEN, FIXED
    is_rate_editable = models.BooleanField(default=True)
    fixed_rates = models.JSONField(default=dict, blank=True)
    updated_by = models.CharField(max_length=150, blank=True, null=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "whatsapp_flow_config"

    def __str__(self):
        return f"WhatsAppFlowConfig (Broker: {self.selected_broker_id}, Sides: {self.allowed_sides})"

