import io
import requests
import threading
import logging
from django.conf import settings

logger = logging.getLogger(__name__)

def _log_outbound_to_fastapi(phone_number, text, msg_type="text", media_url=None, media_filename=None, wamid=None, contact_name=None, broker_id=None):
    def run():
        fastapi_url = getattr(settings, "FASTAPI_INTERNAL_URL", "http://127.0.0.1:8005/chat-api")
        url = f"{fastapi_url}/log-outbound"
        payload = {
            "phone_number": phone_number,
            "text": str(text) if text else None,
            "message_type": msg_type,
            "media_url": str(media_url) if media_url else None,
            "media_filename": str(media_filename) if media_filename else None,
            "wamid": wamid,
            "contact_name": contact_name,
            "status": "sent",
            "broker_id": broker_id,
        }
        try:
            headers = {}
            secret = getattr(settings, "WHATSAPP_APP_SECRET", "") or getattr(settings, "WHATSAPP_WEBHOOK_VERIFY_TOKEN", "")
            if secret:
                headers["X-Internal-Secret"] = secret
            requests.post(url, json=payload, headers=headers, timeout=5)
        except Exception as e:
            logger.warning(f"Failed to sync outbound message to FastAPI: {e}")

    threading.Thread(target=run, daemon=True).start()



def _get_broker_wa_credentials(broker_id=None):
    """Return (phone_number_id, access_token) for a broker from whatsapp_accounts, with .env fallback."""
    if broker_id:
        try:
            from django.db import connection
            with connection.cursor() as cur:
                cur.execute(
                    "SELECT phone_number_id, access_token FROM whatsapp_accounts "
                    "WHERE broker_id = %s AND is_active = 1 ORDER BY id DESC LIMIT 1",
                    [int(broker_id)],
                )
                row = cur.fetchone()
                if row and row[0] and row[1]:
                    return str(row[0]), str(row[1])
        except Exception as exc:
            logger.warning(f"Could not lookup whatsapp_accounts for broker {broker_id}: {exc}")
    return str(settings.WHATSAPP_PHONE_NUMBER_ID), str(settings.WHATSAPP_ACCESS_TOKEN)


def _get_api_headers(content_type="application/json", access_token=None):
    headers = {
        "Authorization": f"Bearer {access_token or settings.WHATSAPP_ACCESS_TOKEN}",
    }
    if content_type:
        headers["Content-Type"] = content_type
    return headers

def send_template_message(phone_number, template_name, body_texts=None, language_code="en", contact_name=None):
    import re
    if not contact_name and body_texts and isinstance(body_texts[0], str):
        contact_name = body_texts[0]
    # Normalize phone number
    clean_phone = re.sub(r"\D", "", str(phone_number))
    if len(clean_phone) == 10:
        clean_phone = "91" + clean_phone
        
    url = (
        "https://graph.facebook.com/"
        f"{settings.WHATSAPP_API_VERSION}/"
        f"{settings.WHATSAPP_PHONE_NUMBER_ID}/messages"
    )
    headers = _get_api_headers("application/json")
    
    components = []
    if body_texts:
        parameters = [{"type": "text", "text": str(text)} for text in body_texts]
        components.append({
            "type": "body",
            "parameters": parameters
        })
        
    payload = {
        "messaging_product": "whatsapp",
        "to": clean_phone,
        "type": "template",
        "template": {
            "name": template_name,
            "language": {"code": language_code},
            "components": components,
        },
    }
    
    res = requests.post(url, headers=headers, json=payload, timeout=15)
    
    # Log to FastAPI chat interface
    wamid = None
    if res.ok:
        try:
            wamid = res.json().get("messages", [{}])[0].get("id")
        except Exception:
            pass
            
    # Reconstruct text for logging
    log_text = f"Sent Template: {template_name}\n"
    if body_texts:
        log_text += "\nVariables: " + ", ".join([str(t) for t in body_texts])
        
    if not res.ok:
        error_msg = res.json().get("error", {}).get("message", "Unknown error")
        log_text = f"⚠️ [FAILED TO SEND]\n{log_text}\n\nError: {error_msg}"
        
    _log_outbound_to_fastapi(
        phone_number=clean_phone,
        text=log_text,
        msg_type="text",
        wamid=wamid,
        contact_name=contact_name
    )
    
    res.raise_for_status()
    return res




def send_order_confirmation(phone_number, ipo_name, order_type, group_name,
                            order_datetime, order_details, remark_text, ipo_id=None, broker_id=None):
    url = (
        "https://graph.facebook.com/"
        f"{settings.WHATSAPP_API_VERSION}/"
        f"{settings.WHATSAPP_PHONE_NUMBER_ID}/messages"
    )
    headers = _get_api_headers("application/json")
    components = [{
        "type": "body",
        "parameters": [
            {"type": "text", "parameter_name": "ipo_name", "text": str(ipo_name)},
            {"type": "text", "parameter_name": "order_type", "text": str(order_type)},
            {"type": "text", "parameter_name": "group_name", "text": str(group_name)},
            {"type": "text", "parameter_name": "order_datetime", "text": str(order_datetime)},
            {"type": "text", "parameter_name": "item_1", "text": str(order_details[0]) if order_details[0] else "\u200B"},
            {"type": "text", "parameter_name": "item_2", "text": str(order_details[1]) if order_details[1] else "\u200B"},
            {"type": "text", "parameter_name": "item_3", "text": str(order_details[2]) if order_details[2] else "\u200B"},
            {"type": "text", "parameter_name": "item_4", "text": str(order_details[3]) if order_details[3] else "\u200B"},
            {"type": "text", "parameter_name": "item_5", "text": str(order_details[4]) if order_details[4] else "\u200B"},
            {"type": "text", "parameter_name": "item_6", "text": str(order_details[5]) if order_details[5] else "\u200B"},
            {"type": "text", "parameter_name": "item_7", "text": str(order_details[6]) if order_details[6] else "\u200B"},
            {"type": "text", "parameter_name": "item_8", "text": str(order_details[7]) if order_details[7] else "\u200B"},
            {"type": "text", "parameter_name": "item_9", "text": str(order_details[8]) if order_details[8] else "\u200B"},
            {"type": "text", "parameter_name": "remark_text", "text": str(remark_text) if remark_text else "\u200B"},
        ],
    }]

    if ipo_id:
        payload_str = f"view_orders_{ipo_id}_{broker_id}" if broker_id else f"view_orders_{ipo_id}"
        components.append({
            "type": "button",
            "sub_type": "quick_reply",
            "index": "0",
            "parameters": [
                {
                    "type": "payload",
                    "payload": payload_str
                }
            ]
        })

    payload = {
        "messaging_product": "whatsapp",
        "to": phone_number,
        "type": "template",
        "template": {
            # "name": "ipo_order_confirmation",
            "name": "ipo_order_formatted",
            # "name": "three_var_second ",
            # "name": "ipo_order_lines",
            "language": {"code": "en"},
            "components": components,
        },
    }
    res = requests.post(url, headers=headers, json=payload, timeout=15)
    # If Meta template does not accept dynamic button parameter, fallback to body-only
    if not res.ok and ipo_id:
        try:
            res_json = res.json()
            error_code = res_json.get("error", {}).get("code")
            if error_code in (100, 132000, 132001, 132005, 132007):
                payload["template"]["components"] = [components[0]]
                res = requests.post(url, headers=headers, json=payload, timeout=15)
        except Exception:
            pass
    if res.ok:
        try:
            wamid = res.json().get("messages", [{}])[0].get("id")
        except Exception:
            wamid = None
        exact_text = (
            "Order Confirmation\n"
            f"📢 IPO Name: {ipo_name}\n\n"
            f"📦 Order: {order_type}\n"
            f"👥 Group: {group_name}\n\n"
            f"🕒 Date & Time: {order_datetime}\n\n"
            "Order Details:\n"
            f"{order_details}\n\n"
            "Order has been placed successfully. Revert if there is any discrepancy."
        )
        _log_outbound_to_fastapi(
            phone_number=phone_number,
            text=exact_text,
            msg_type="template",
            wamid=wamid,
            contact_name=group_name,
            broker_id=broker_id,
        )
    return res


def upload_media(file_bytes_or_buffer, mime_type="image/png", filename="orders.png", broker_id=None):
    """Uploads media to Meta WhatsApp Cloud API and returns the response."""
    phone_id, token = _get_broker_wa_credentials(broker_id)
    url = (
        "https://graph.facebook.com/"
        f"{settings.WHATSAPP_API_VERSION}/"
        f"{phone_id}/media"
    )
    headers = _get_api_headers(content_type=None, access_token=token)
    
    if isinstance(file_bytes_or_buffer, io.BytesIO):
        data_bytes = file_bytes_or_buffer.getvalue()
    elif hasattr(file_bytes_or_buffer, "read"):
        data_bytes = file_bytes_or_buffer.read()
    else:
        data_bytes = file_bytes_or_buffer

    files = {
        "file": (filename, data_bytes, mime_type),
    }
    data = {
        "messaging_product": "whatsapp",
        "type": mime_type,
    }
    return requests.post(url, headers=headers, data=data, files=files, timeout=30)


def send_image_message(phone_number, media_id=None, image_url=None, caption=None, log_to_fastapi=True, broker_id=None):
    """Sends an image message via WhatsApp Cloud API using either media_id or image_url."""
    phone_id, token = _get_broker_wa_credentials(broker_id)
    url = (
        "https://graph.facebook.com/"
        f"{settings.WHATSAPP_API_VERSION}/"
        f"{phone_id}/messages"
    )
    headers = _get_api_headers("application/json", access_token=token)
    image_obj = {}
    if media_id:
        image_obj["id"] = str(media_id)
    elif image_url:
        image_obj["link"] = str(image_url)
    
    if caption:
        image_obj["caption"] = str(caption)

    payload = {
        "messaging_product": "whatsapp",
        "to": phone_number,
        "type": "image",
        "image": image_obj,
    }
    res = requests.post(url, headers=headers, json=payload, timeout=15)
    if res.ok and log_to_fastapi:
        try:
            wamid = res.json().get("messages", [{}])[0].get("id")
        except Exception:
            wamid = None
        _log_outbound_to_fastapi(
            phone_number=phone_number,
            text=caption or "",
            msg_type="image",
            media_url=image_url or str(media_id) if media_id else None,
            wamid=wamid,
            broker_id=broker_id,
        )
    return res


def send_text_message(phone_number, text, broker_id=None):
    """Sends a plain text message via WhatsApp Cloud API."""
    phone_id, token = _get_broker_wa_credentials(broker_id)
    url = (
        "https://graph.facebook.com/"
        f"{settings.WHATSAPP_API_VERSION}/"
        f"{phone_id}/messages"
    )
    headers = _get_api_headers("application/json", access_token=token)
    payload = {
        "messaging_product": "whatsapp",
        "to": phone_number,
        "type": "text",
        "text": {
            "preview_url": False,
            "body": str(text),
        },
    }
    res = requests.post(url, headers=headers, json=payload, timeout=15)
    if res.ok:
        try:
            wamid = res.json().get("messages", [{}])[0].get("id")
        except Exception:
            wamid = None
        _log_outbound_to_fastapi(
            phone_number=phone_number,
            text=str(text),
            msg_type="text",
            wamid=wamid,
            broker_id=broker_id,
        )
    return res


def send_document_message(phone_number, media_id=None, image_url=None, caption=None, log_to_fastapi=True):
    url = f"https://graph.facebook.com/{settings.WHATSAPP_API_VERSION}/{settings.WHATSAPP_PHONE_NUMBER_ID}/messages"
    headers = _get_api_headers("application/json")
    
    payload = {
        "messaging_product": "whatsapp",
        "to": phone_number,
        "type": "document",
        "document": {
            "id": str(media_id),
            "caption": str(caption) if caption else "",
            "filename": "Orders_Summary.pdf"
        },
    }
    res = requests.post(url, headers=headers, json=payload, timeout=15)
    
    if res.ok and log_to_fastapi:
        try:
            wamid = res.json().get("messages", [{}])[0].get("id")
        except Exception:
            wamid = None
        _log_outbound_to_fastapi(
            phone_number=phone_number,
            text=caption or "",
            msg_type="document",
            media_url=image_url or str(media_id) if media_id else None,
            wamid=wamid
        )
    return res

def send_ipo_flow_to_user(phone_number, log_to_fastapi=True, flow_id=None, broker_id=None):
    """
    Sends the WhatsApp Flow to the user.
    Attempts interactive flow first, and falls back to template if configured.
    Critically, it injects the (broker_id:phone_number) into the flow_token so that
    when the user opens the flow, we know exactly who their broker is!
    """
    url = f"https://graph.facebook.com/{settings.WHATSAPP_API_VERSION}/{settings.WHATSAPP_PHONE_NUMBER_ID}/messages"
    headers = _get_api_headers("application/json")
    clean_phone = phone_number.replace("+", "").replace(" ", "").replace("-", "")
    resolved_flow_id = str(flow_id or getattr(settings, "WHATSAPP_FLOW_ID", "1032833092921731"))
    flow_mode = getattr(settings, "WHATSAPP_FLOW_MODE", "draft")
    app_secret = getattr(settings, "WHATSAPP_APP_SECRET", "")

    if broker_id and app_secret:
        import hmac, hashlib, time
        ts = str(int(time.time()))
        sig = hmac.new(app_secret.encode("utf-8"), f"{broker_id}:{clean_phone}:{ts}".encode("utf-8"), hashlib.sha256).hexdigest()[:16]
        token_val = f"{broker_id}:{clean_phone}:{ts}:{sig}"
    else:
        token_val = f"{broker_id}:{clean_phone}" if broker_id else str(clean_phone)

    flow_params = {
        "flow_message_version": "3",
        "flow_token": token_val,
        "flow_id": resolved_flow_id,
        "flow_cta": "Place IPO Order",
        "flow_action": "navigate",
        "flow_action_payload": {
            "screen": "START"
        }
    }
    if flow_mode == "draft":
        flow_params["mode"] = "draft"

    # 1. Try sending interactive flow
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
                "parameters": flow_params
            }
        }
    }
    
    res = requests.post(url, headers=headers, json=interactive_payload, timeout=15)

    # 2. Fallback to template if interactive message was rejected (e.g. outside 24h window)
    if not res.ok:
        logger.info(f"Interactive flow rejected ({res.status_code}: {res.text}). Trying template 'place_ipo_order'...")
        template_payload = {
            "messaging_product": "whatsapp",
            "to": clean_phone,
            "type": "template",
            "template": {
                "name": "place_ipo_order",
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
        res_tpl = requests.post(url, headers=headers, json=template_payload, timeout=15)
        if res_tpl.ok:
            res = res_tpl
    
    if res.ok and log_to_fastapi:
        try:
            wamid = res.json().get("messages", [{}])[0].get("id")
        except Exception:
            wamid = None
        _log_outbound_to_fastapi(
            phone_number=clean_phone,
            text="IPO Order Form (Flow)",
            msg_type="interactive",
            wamid=wamid,
            broker_id=broker_id,
        )
    return res

def send_grouped_order_confirmation(
    phone_number, ipo_name, order_type, group_name, order_datetime,
    kostak_str, subject_str, premium_str, options_str, remark_text,
    template_name="final_template", broker_id=None
):
    phone_id, access_token = _get_broker_wa_credentials(broker_id)
    url = f"https://graph.facebook.com/{settings.WHATSAPP_API_VERSION}/{phone_id}/messages"
    headers = _get_api_headers("application/json", access_token=access_token)
    
    # Meta WhatsApp Cloud API forbids newlines (\n), tabs (\t), or >4 consecutive spaces inside parameter values!
    def clean_param(val):
        if not val:
            return "\u200B"
        cleaned = str(val).replace("\r\n", "\n").replace("\r", "\n").replace("\n", ", ").replace("\t", " ")
        import re
        cleaned = re.sub(r" {5,}", "    ", cleaned).strip()
        return cleaned if cleaned else "\u200B"

    clean_ipo = clean_param(ipo_name)
    clean_order_type = clean_param(order_type)
    clean_group = clean_param(group_name)
    clean_datetime = clean_param(order_datetime)
    clean_kostak = clean_param(kostak_str)
    clean_subject = clean_param(subject_str)
    clean_premium = clean_param(premium_str)
    clean_options = clean_param(options_str)
    # Format remarks with "REMARKS : " prefix (JUGAAD to display "REMARKS : <text>" without changing Meta template)
    raw_remarks = str(remark_text or "").strip()
    if raw_remarks:
        if not raw_remarks.upper().startswith("REMARK"):
            formatted_remarks = f"REMARKS : {raw_remarks}"
        else:
            formatted_remarks = raw_remarks
        clean_remarks = clean_param(formatted_remarks)
    else:
        formatted_remarks = ""
        clean_remarks = "\u200B"

    # Candidate 1: 9 Named parameters (matches user's approved 'ipo_order' template: remarks)
    params_9_named_remarks = [
        {"type": "text", "parameter_name": "ipo_name", "text": clean_ipo},
        {"type": "text", "parameter_name": "order_type", "text": clean_order_type},
        {"type": "text", "parameter_name": "group_name", "text": clean_group},
        {"type": "text", "parameter_name": "order_datetime", "text": clean_datetime},
        {"type": "text", "parameter_name": "kostak", "text": clean_kostak},
        {"type": "text", "parameter_name": "subject", "text": clean_subject},
        {"type": "text", "parameter_name": "premium", "text": clean_premium},
        {"type": "text", "parameter_name": "options", "text": clean_options},
        {"type": "text", "parameter_name": "remarks", "text": clean_remarks},
    ]

    # Candidate 2: 9 Named parameters with 'remark_text'
    params_9_named_remark_text = [
        {"type": "text", "parameter_name": "ipo_name", "text": clean_ipo},
        {"type": "text", "parameter_name": "order_type", "text": clean_order_type},
        {"type": "text", "parameter_name": "group_name", "text": clean_group},
        {"type": "text", "parameter_name": "order_datetime", "text": clean_datetime},
        {"type": "text", "parameter_name": "kostak", "text": clean_kostak},
        {"type": "text", "parameter_name": "subject", "text": clean_subject},
        {"type": "text", "parameter_name": "premium", "text": clean_premium},
        {"type": "text", "parameter_name": "options", "text": clean_options},
        {"type": "text", "parameter_name": "remark_text", "text": clean_remarks},
    ]

    # Candidate 3: 9 Named parameters with 'order_date' instead of 'order_datetime'
    params_9_named_order_date = [
        {"type": "text", "parameter_name": "ipo_name", "text": clean_ipo},
        {"type": "text", "parameter_name": "order_type", "text": clean_order_type},
        {"type": "text", "parameter_name": "group_name", "text": clean_group},
        {"type": "text", "parameter_name": "order_date", "text": clean_datetime},
        {"type": "text", "parameter_name": "kostak", "text": clean_kostak},
        {"type": "text", "parameter_name": "subject", "text": clean_subject},
        {"type": "text", "parameter_name": "premium", "text": clean_premium},
        {"type": "text", "parameter_name": "options", "text": clean_options},
        {"type": "text", "parameter_name": "remarks", "text": clean_remarks},
    ]

    # Candidate 4: 9 Positional parameters (for templates with positional variables {{1}}..{{9}})
    params_9_positional = [
        {"type": "text", "text": clean_ipo},
        {"type": "text", "text": clean_order_type},
        {"type": "text", "text": clean_group},
        {"type": "text", "text": clean_datetime},
        {"type": "text", "text": clean_kostak},
        {"type": "text", "text": clean_subject},
        {"type": "text", "text": clean_premium},
        {"type": "text", "text": clean_options},
        {"type": "text", "text": clean_remarks},
    ]

    # Candidate 5: 14 Named parameters ('ipo_order_formatted')
    params_14_named = [
        {"type": "text", "parameter_name": "ipo_name", "text": clean_ipo},
        {"type": "text", "parameter_name": "order_type", "text": clean_order_type},
        {"type": "text", "parameter_name": "group_name", "text": clean_group},
        {"type": "text", "parameter_name": "order_datetime", "text": clean_datetime},
        {"type": "text", "parameter_name": "item_1", "text": clean_kostak},
        {"type": "text", "parameter_name": "item_2", "text": clean_subject},
        {"type": "text", "parameter_name": "item_3", "text": clean_premium},
        {"type": "text", "parameter_name": "item_4", "text": clean_options},
        {"type": "text", "parameter_name": "item_5", "text": "\u200B"},
        {"type": "text", "parameter_name": "item_6", "text": "\u200B"},
        {"type": "text", "parameter_name": "item_7", "text": "\u200B"},
        {"type": "text", "parameter_name": "item_8", "text": "\u200B"},
        {"type": "text", "parameter_name": "item_9", "text": "\u200B"},
        {"type": "text", "parameter_name": "remark_text", "text": clean_remarks},
    ]

    # Order candidates depending on requested template
    if template_name == "ipo_order_formatted":
        candidates = [params_14_named, params_9_named_remarks, params_9_named_remark_text, params_9_positional]
    else:
        candidates = [params_9_named_remarks, params_9_named_remark_text, params_9_named_order_date, params_9_positional, params_14_named]

    res = None
    for idx, params in enumerate(candidates, 1):
        payload = {
            "messaging_product": "whatsapp",
            "to": phone_number,
            "type": "template",
            "template": {
                "name": template_name,
                "language": {"code": "en"},
                "components": [{"type": "body", "parameters": params}],
            },
        }
        res = requests.post(url, headers=headers, json=payload, timeout=15)
        print(f"[WHATSAPP_DEBUG] Candidate #{idx} for '{template_name}': status={res.status_code}, response={res.text}", flush=True)
        if res.ok:
            break
        try:
            err_code = res.json().get("error", {}).get("code")
            if err_code not in (100, 132000, 132001, 132005, 132007, 132018):
                break
        except Exception:
            pass

    # Log to FastAPI
    if res and res.ok:
        try:
            wamid = res.json().get("messages", [{}])[0].get("id")
        except Exception:
            wamid = None
        sections = [s for s in [kostak_str, subject_str, premium_str, options_str, (formatted_remarks if raw_remarks else "")] if s and s.strip()]
        details_block = "\n".join(sections)
        exact_text = (
            "Order Confirmation\n"
            f"📢 IPO Name: *{ipo_name}*\n"
            f"📦 Order: *{order_type}*\n"
            f"👥 Group: *{group_name}*\n"
            f"🕒 Date & Time: {order_datetime}\n\n"
            f"{details_block}\n\n"
            "> Disclaimer: This is an automated order confirmation message. Please verify your order carefully. For any discrepancy, please contact us."
        )
        _log_outbound_to_fastapi(
            phone_number=phone_number,
            text=exact_text,
            msg_type="template",
            wamid=wamid,
            contact_name=group_name,
            broker_id=broker_id,
        )
    return res
