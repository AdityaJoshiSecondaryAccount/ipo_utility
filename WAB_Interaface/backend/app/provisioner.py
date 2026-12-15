import json
import logging
from pathlib import Path
from typing import Any, Dict, Optional

import httpx
from .config import settings

logger = logging.getLogger(__name__)

# Project root: d:\IPO_Utility\Main (parent of WAB_Interaface)
_BACKEND_DIR = Path(__file__).resolve().parent.parent
_WAB_ROOT = _BACKEND_DIR.parent
_PROJECT_ROOT = _WAB_ROOT.parent

DEFAULT_FLOW_NAME = "place order"
DEFAULT_FLOW_ENDPOINT = "https://tweet-collage-barman.ngrok-free.dev/chat-api/whatsapp/flow-endpoint/"

STANDARD_UTILITY_TEMPLATES = [
    {
        "name": "final_template",
        "language": "en",
        "category": "UTILITY",
        "parameter_format": "NAMED",
        "components": [
            {"type": "HEADER", "format": "TEXT", "text": "Order Confirmation"},
            {
                "type": "BODY",
                "text": (
                    "📢 IPO Name: *{{ipo_name}}*\n"
                    "📦 Order: *{{order_type}}*\n"
                    "👥 Group: *{{group_name}}*\n"
                    "🕒 Date & Time: {{order_datetime}}\n\n"
                    "{{kostak}}\n{{subject}}\n{{premium}}\n{{options}}\n{{remarks}}\n\n"
                    "> Disclaimer: This is an automated order confirmation message. Please verify your order carefully. For any discrepancy, please contact us."
                ),
                "example": {
                    "body_text_named_params": [
                        {"param_name": "ipo_name", "example": "DIKSHA POLYMERS"},
                        {"param_name": "order_type", "example": "BUY"},
                        {"param_name": "group_name", "example": "ETHAN"},
                        {"param_name": "order_datetime", "example": "12 Dec 2026, 04:15 PM"},
                        {"param_name": "kostak", "example": "Kostak- Retail: 1@50"},
                        {"param_name": "subject", "example": "Subject To: 0@0"},
                        {"param_name": "premium", "example": "Premium: 0@0"},
                        {"param_name": "options", "example": "Options: None"},
                        {"param_name": "remarks", "example": "Remarks: None"},
                    ]
                },
            },
            {"type": "BUTTONS", "buttons": [{"type": "QUICK_REPLY", "text": "View Order History"}]},
        ],
    },
    {
        "name": "ipo_missing_details",
        "language": "en",
        "category": "UTILITY",
        "components": [
            {
                "type": "BODY",
                "text": (
                    "Dear {{1}},\n\n"
                    "Please update the missing details for your recent IPO application. We kindly ask you to provide the following information if missing:\n"
                    "• PAN Number (Mandatory)\n"
                    "• Name (Optional)\n"
                    "• Client ID (Optional)\n"
                    "• DP ID (Optional)\n"
                    "• Application Number (Optional)\n\n"
                    "You can securely update these details directly via our portal here:\n"
                    "{{2}}\n\n"
                    "Regards,\nIPO Utility Team"
                ),
                "example": {"body_text": [["ETHAN", "https://ipoutility.in/portal"]]},
            }
        ],
    },
    {
        "name": "ipo_chat_checkin",
        "language": "en",
        "category": "UTILITY",
        "components": [
            {
                "type": "BODY",
                "text": "Hi {{1}}, we have an update regarding your IPO account with {{2}}. Please reply or tap below to continue our conversation.",
                "example": {"body_text": [["Devam", "IPO Utility"]]},
            },
            {"type": "BUTTONS", "buttons": [{"type": "QUICK_REPLY", "text": "Reply to Agent"}]},
        ],
    },
]


def load_flow_public_key() -> Optional[str]:
    """Loads the RSA public key from settings or whatsapp/flow_keys/public.pem."""
    env_key = getattr(settings, "WHATSAPP_FLOWS_PUBLIC_KEY", None) or getattr(settings, "WHATSAPP_PUBLIC_KEY", None)
    if env_key:
        return env_key.strip()
    pem_path = _PROJECT_ROOT / "whatsapp" / "flow_keys" / "public.pem"
    if pem_path.exists():
        return pem_path.read_text(encoding="utf-8").strip()
    return None


def _derive_flow_endpoint_uri() -> str:
    """Derives the public Flow endpoint URI from settings or defaults to ngrok."""
    configured = getattr(settings, "WHATSAPP_FLOW_ENDPOINT_URI", None)
    if configured:
        return configured.strip()
    return DEFAULT_FLOW_ENDPOINT


async def register_public_key(phone_number_id: str, access_token: str) -> Dict[str, Any]:
    """Uploads whatsapp/flow_keys/public.pem to Meta for the given phone_number_id."""
    pub_key = load_flow_public_key()
    if not pub_key:
        return {"status": "skipped", "reason": "public.pem not found"}
    url = f"https://graph.facebook.com/{settings.WHATSAPP_API_VERSION}/{phone_number_id}/whatsapp_business_encryption"
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(
            url,
            headers={"Authorization": f"Bearer {access_token}"},
            data={"business_public_key": pub_key},
        )
        return {"status": "ok" if resp.is_success else "error", "code": resp.status_code, "body": resp.text}


async def ensure_standard_templates(waba_id: str, access_token: str) -> Dict[str, Any]:
    """Creates any missing standard UTILITY templates inside the given WABA."""
    base_url = f"https://graph.facebook.com/{settings.WHATSAPP_API_VERSION}/{waba_id}/message_templates"
    headers = {"Authorization": f"Bearer {access_token}"}
    results: Dict[str, Any] = {}

    async with httpx.AsyncClient(timeout=20.0) as client:
        existing_resp = await client.get(f"{base_url}?fields=name,status", headers=headers)
        existing_names = set()
        if existing_resp.is_success:
            existing_names = {t.get("name") for t in existing_resp.json().get("data", [])}

        for tpl in STANDARD_UTILITY_TEMPLATES:
            name = tpl["name"]
            if name in existing_names:
                results[name] = {"status": "already_exists"}
                continue
            r = await client.post(base_url, headers=headers, json=tpl)
            results[name] = {"code": r.status_code, "body": r.json() if r.headers.get("content-type", "").startswith("application/json") else r.text}
    return results


async def ensure_ipo_flow(waba_id: str, access_token: str, try_publish: bool = True) -> Dict[str, Any]:
    """Ensures the IPO Order Flow (gm-flow.json) exists, has endpoint/app linked, and attempts publish."""
    flows_url = f"https://graph.facebook.com/{settings.WHATSAPP_API_VERSION}/{waba_id}/flows"
    headers = {"Authorization": f"Bearer {access_token}"}
    endpoint_uri = _derive_flow_endpoint_uri()
    gm_flow_path = _WAB_ROOT / "gm-flow.json"

    async with httpx.AsyncClient(timeout=25.0) as client:
        list_resp = await client.get(f"{flows_url}?fields=id,name,status,endpoint_uri", headers=headers)
        flows = list_resp.json().get("data", []) if list_resp.is_success else []

        target = next(
            (f for f in flows if f.get("name") in (DEFAULT_FLOW_NAME, "IPO Order Flow")),
            flows[0] if flows else None,
        )

        if not target:
            create_resp = await client.post(
                flows_url,
                headers=headers,
                json={
                    "name": DEFAULT_FLOW_NAME,
                    "categories": ["OTHER"],
                    "endpoint_uri": endpoint_uri,
                },
            )
            if not create_resp.is_success:
                return {"status": "create_failed", "code": create_resp.status_code, "body": create_resp.text}
            flow_id = create_resp.json().get("id")
            flow_status = "DRAFT"
        else:
            flow_id = target.get("id")
            flow_status = target.get("status", "DRAFT")

        # Link application_id + endpoint_uri while in DRAFT
        if flow_status == "DRAFT":
            await client.post(
                f"https://graph.facebook.com/{settings.WHATSAPP_API_VERSION}/{flow_id}",
                headers=headers,
                data={"application_id": settings.WHATSAPP_APP_ID, "endpoint_uri": endpoint_uri},
            )
            if gm_flow_path.exists():
                flow_bytes = gm_flow_path.read_bytes()
                await client.post(
                    f"https://graph.facebook.com/{settings.WHATSAPP_API_VERSION}/{flow_id}/assets",
                    headers=headers,
                    data={"name": "flow.json", "asset_type": "FLOW_JSON"},
                    files={"file": ("flow.json", flow_bytes, "application/json")},
                )

        publish_result = None
        if try_publish and flow_status == "DRAFT":
            pub_resp = await client.post(
                f"https://graph.facebook.com/{settings.WHATSAPP_API_VERSION}/{flow_id}/publish",
                headers=headers,
            )
            publish_result = {"code": pub_resp.status_code, "body": pub_resp.text}
            if pub_resp.is_success:
                flow_status = "PUBLISHED"

        # If Flow is PUBLISHED, ensure ipo_order_flow_v1 template exists
        flow_template_result = None
        if flow_status == "PUBLISHED":
            tpl_url = f"https://graph.facebook.com/{settings.WHATSAPP_API_VERSION}/{waba_id}/message_templates"
            existing_resp = await client.get(f"{tpl_url}?fields=name", headers=headers)
            existing_names = {t.get("name") for t in existing_resp.json().get("data", [])} if existing_resp.is_success else set()
            if "ipo_order_flow_v1" not in existing_names:
                tpl_payload = {
                    "name": "ipo_order_flow_v1",
                    "language": "en",
                    "category": "UTILITY",
                    "components": [
                        {"type": "HEADER", "format": "TEXT", "text": "IPO Utility Live Order"},
                        {"type": "BODY", "text": "Tap the button below to view active IPOs and submit your order directly inside WhatsApp."},
                        {"type": "FOOTER", "text": "Instant Order Entry"},
                        {
                            "type": "BUTTONS",
                            "buttons": [
                                {
                                    "type": "FLOW",
                                    "text": "Place IPO Order",
                                    "flow_id": str(flow_id),
                                    "flow_action": "navigate",
                                    "navigate_screen": "START",
                                }
                            ],
                        },
                    ],
                }
                t_resp = await client.post(tpl_url, headers=headers, json=tpl_payload)
                flow_template_result = {"code": t_resp.status_code, "body": t_resp.text}

        return {
            "flow_id": flow_id,
            "flow_status": flow_status,
            "publish_result": publish_result,
            "flow_template_result": flow_template_result,
        }


async def provision_broker_waba(waba_id: str, phone_number_id: str, access_token: str) -> Dict[str, Any]:
    """Runs full zero-touch provisioning (public key, utility templates, and IPO Flow) for a broker WABA."""
    summary: Dict[str, Any] = {}
    try:
        summary["public_key"] = await register_public_key(phone_number_id, access_token)
    except Exception as exc:
        logger.warning(f"Public key provisioning failed for {phone_number_id}: {exc}")
        summary["public_key"] = {"status": "error", "detail": str(exc)}

    try:
        summary["templates"] = await ensure_standard_templates(waba_id, access_token)
    except Exception as exc:
        logger.warning(f"Template provisioning failed for WABA {waba_id}: {exc}")
        summary["templates"] = {"status": "error", "detail": str(exc)}

    try:
        summary["flow"] = await ensure_ipo_flow(waba_id, access_token, try_publish=True)
    except Exception as exc:
        logger.warning(f"Flow provisioning failed for WABA {waba_id}: {exc}")
        summary["flow"] = {"status": "error", "detail": str(exc)}

    return summary
