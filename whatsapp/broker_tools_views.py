import json
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.db import connection
from django.http import JsonResponse
from django.shortcuts import redirect, render

from home.decorators import allowed_users
from home.models import CurrentIpoName, GroupDetail
from whatsapp.models import WhatsAppFlowConfig


def chat_redirect(request):
    if settings.DEBUG:
        return redirect("http://localhost:5173/chat/")
    # In production, Nginx catches /chat/ first, so this shouldn't be hit.
    # But just in case, redirect to the production Nginx route.
    return redirect("/chat/")


def check_broker_session(request):
    """Checks if current web session belongs to an authenticated Broker user."""
    if request.user.is_authenticated:
        is_broker_group = request.user.groups.filter(name='Broker').exists()
        has_no_broker_id = getattr(request.user, "Broker_id", None) in [None, "", "None"]
        if is_broker_group or has_no_broker_id or request.user.is_superuser:
            return JsonResponse({
                "authenticated": True,
                "is_broker": True,
                "username": request.user.username
            })
    return JsonResponse({"authenticated": False, "is_broker": False}, status=401)


def _fetch_campaign_rates_for_broker(broker_id):
    cfg = (
        WhatsAppFlowConfig.objects.filter(selected_broker_id=broker_id).first()
        or WhatsAppFlowConfig.objects.filter(id=1).first()
    )
    cat_remarks = (cfg.fixed_rates.get("category_remarks") if (cfg and isinstance(cfg.fixed_rates, dict) and isinstance(cfg.fixed_rates.get("category_remarks"), dict)) else {})
    rows = []
    try:
        with connection.cursor() as cur:
            cur.execute(
                """
                SELECT r.id, r.broker_id, r.ipo_id,
                       COALESCE(i.IPOName, CONCAT('IPO #', r.ipo_id)) AS ipo_name,
                       r.order_type, r.order_category, r.investor_type,
                       r.rate, r.pool_qty, r.strike_price, COALESCE(r.remark, '') AS remark, r.active, r.expires_at
                FROM whatsapp_campaign_rates r
                LEFT JOIN home_currentiponame i ON i.id = r.ipo_id
                WHERE r.broker_id = %s
                ORDER BY ipo_name ASC, r.order_type ASC, r.id DESC
                """,
                [broker_id],
            )
            for r_id, b_id, i_id, i_name, o_type, o_cat, inv_t, rate, p_qty, st_p, rmk, active, exp in cur.fetchall():
                rk = f"{i_id}:{str(o_type).upper()}:{str(inv_t).upper()}:{o_cat}"
                rows.append({
                    "id": r_id,
                    "broker_id": b_id,
                    "ipo_id": i_id,
                    "ipo_name": i_name or "",
                    "order_type": o_type,
                    "order_category": o_cat,
                    "investor_type": inv_t,
                    "rate": float(rate or 0),
                    "pool_qty": float(p_qty or 0),
                    "strike_price": st_p or "",
                    "remark": str(rmk or cat_remarks.get(rk) or ""),
                    "active": bool(active),
                    "expires_at": exp.isoformat() if exp else None,
                })
    except Exception:
        pass
    return rows


@login_required(login_url='/')
@allowed_users(allowed_roles=['Broker'])
def broker_tools_view(request):
    """Render native Broker Tools page inside IPO Utility locked to logged-in broker."""
    cfg = (
        WhatsAppFlowConfig.objects.filter(selected_broker_id=request.user.id).first()
        or WhatsAppFlowConfig.objects.filter(id=1).first()
    )
    selected_broker_id = request.user.id
    ipos = list(
        CurrentIpoName.objects.filter(Active=True, user_id=selected_broker_id)
        .order_by('IPOName')
        .values('id', 'IPOName')
    )
    if not ipos:
        ipos = list(CurrentIpoName.objects.filter(Active=True).order_by('IPOName').values('id', 'IPOName'))

    rates = _fetch_campaign_rates_for_broker(selected_broker_id)
    groups = list(
        GroupDetail.objects.filter(user_id=selected_broker_id, Active=True)
        .order_by('GroupName')
        .values('id', 'GroupName', 'MobileNo')
    )
    wa_accounts = []
    try:
        with connection.cursor() as cur:
            cur.execute(
                "SELECT id, waba_id, phone_number_id, display_phone_number, business_name, coexistence_enabled, is_active "
                "FROM whatsapp_accounts WHERE broker_id = %s AND is_active = 1 ORDER BY id DESC",
                [selected_broker_id],
            )
            for a_id, w_id, p_id, d_phone, b_name, coex, act in cur.fetchall():
                wa_accounts.append({
                    "id": a_id,
                    "waba_id": w_id or "",
                    "phone_number_id": p_id or "",
                    "display_phone_number": d_phone or "",
                    "business_name": b_name or "",
                    "coexistence_enabled": bool(coex),
                    "is_active": bool(act),
                })
    except Exception:
        pass

    initial_data = {
        "config": {
            "broker_routing_mode": "selected_broker",
            "selected_broker_id": selected_broker_id,
            "selected_broker_name": request.user.username,
            "allowed_sides": (cfg.allowed_sides if cfg and getattr(cfg, "allowed_sides", None) else "BOTH"),
            "pricing_mode": cfg.pricing_mode if cfg else "FIXED",
            "total_lots": getattr(cfg, "total_lots", None) if cfg else None,
            "visible_ipo_ids": (cfg.selected_ipo_ids if cfg and isinstance(cfg.selected_ipo_ids, list) else []),
            "fixed_rates": (cfg.fixed_rates if cfg and isinstance(cfg.fixed_rates, dict) else {}),
        },
        "available_ipos": [{"id": i["id"], "name": i["IPOName"]} for i in ipos],
        "rates": rates,
        "groups": [{"id": g["id"], "name": g["GroupName"], "mobile_no": g["MobileNo"] or ""} for g in groups],
        "wa_accounts": wa_accounts,
    }
    chat_api_base = "http://localhost:8005/chat-api" if settings.DEBUG else "/chat-api"
    return render(request, "broker_tools.html", {
        "chat_api_base": chat_api_base,
        "initial_data_json": json.dumps(initial_data),
    })


@login_required(login_url='/')
@allowed_users(allowed_roles=['Broker'])
def broker_tools_save_config(request):
    if request.method != "POST":
        return JsonResponse({"error": "POST required"}, status=405)
    data = json.loads(request.body.decode("utf-8") or "{}")
    cfg = WhatsAppFlowConfig.objects.filter(selected_broker_id=request.user.id).first()
    if not cfg:
        cfg = WhatsAppFlowConfig(selected_broker_id=request.user.id)
    cfg.broker_routing_mode = "selected_broker"
    cfg.selected_broker_id = request.user.id
    cfg.pricing_mode = data.get("pricing_mode") or "FIXED"
    if data.get("allowed_sides") in ("BUY", "SELL", "BOTH"):
        cfg.allowed_sides = data["allowed_sides"]
    cfg.is_rate_editable = (cfg.pricing_mode == "OPEN")
    if isinstance(data.get("visible_ipo_ids"), list):
        cfg.selected_ipo_ids = data["visible_ipo_ids"]
    if isinstance(data.get("fixed_rates"), dict):
        cfg.fixed_rates = data["fixed_rates"]
    cfg.updated_by = request.user.username
    cfg.save()
    return JsonResponse({"status": "ok"})


@login_required(login_url='/')
@allowed_users(allowed_roles=['Broker'])
def broker_tools_rates_api(request):
    broker_id = request.user.id
    ipos = list(
        CurrentIpoName.objects.filter(Active=True, user_id=broker_id)
        .order_by('IPOName')
        .values('id', 'IPOName')
    )
    if not ipos:
        ipos = list(CurrentIpoName.objects.filter(Active=True).order_by('IPOName').values('id', 'IPOName'))
    return JsonResponse({
        "rates": _fetch_campaign_rates_for_broker(broker_id),
        "available_ipos": [{"id": i["id"], "name": i["IPOName"]} for i in ipos],
    })


@login_required(login_url='/')
@allowed_users(allowed_roles=['Broker'])
def broker_tools_save_rates_bulk(request):
    if request.method != "POST":
        return JsonResponse({"error": "POST required"}, status=405)
    data = json.loads(request.body.decode("utf-8") or "{}")
    broker_id = request.user.id
    ipo_id = int(data["ipo_id"])
    expires_at = data.get("expires_at") or None
    rows = data.get("rows") or []
    with connection.cursor() as cur:
        for r in rows:
            o_type = r["order_type"]
            o_cat = r["order_category"]
            inv_t = r["investor_type"]
            rate = float(r.get("rate") or 0)
            pool_qty = float(r.get("pool_qty") or 0)
            strike = (r.get("strike_price") or "").strip()
            remark = str(r.get("remark") if r.get("remark") is not None else (data.get("bidding_day_remark") or "")).strip()
            active = 1 if r.get("active", True) else 0
            cur.execute(
                """
                SELECT id FROM whatsapp_campaign_rates
                WHERE broker_id=%s AND ipo_id=%s AND order_type=%s AND order_category=%s AND investor_type=%s AND COALESCE(remark, '')=%s
                LIMIT 1
                """,
                [broker_id, ipo_id, o_type, o_cat, inv_t, remark],
            )
            existing = cur.fetchone()
            if existing:
                cur.execute(
                    """
                    UPDATE whatsapp_campaign_rates
                    SET rate=%s, pool_qty=%s, strike_price=%s, remark=%s, active=%s, expires_at=%s
                    WHERE id=%s
                    """,
                    [rate, pool_qty, strike, remark, active, expires_at, existing[0]],
                )
            else:
                cur.execute(
                    """
                    INSERT INTO whatsapp_campaign_rates
                        (broker_id, ipo_id, order_type, order_category, investor_type, rate, pool_qty, max_bid_qty, strike_price, remark, active, expires_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, 0, %s, %s, %s, %s)
                    """,
                    [broker_id, ipo_id, o_type, o_cat, inv_t, rate, pool_qty, strike, remark, active, expires_at],
                )
    return JsonResponse({"status": "ok", "saved": len(rows)})


@login_required(login_url='/')
@allowed_users(allowed_roles=['Broker'])
def broker_tools_update_rate(request, rate_id):
    if request.method != "POST":
        return JsonResponse({"error": "POST required"}, status=405)
    data = json.loads(request.body.decode("utf-8") or "{}")
    fields, params = [], []
    if "rate" in data:
        fields.append("rate=%s"); params.append(float(data["rate"]))
    if "pool_qty" in data:
        new_pool = float(data["pool_qty"])
        fields.append("pool_qty=%s"); params.append(new_pool)
        if "active" not in data and new_pool > 0:
            fields.append("active=%s"); params.append(1)
    if "active" in data:
        fields.append("active=%s"); params.append(1 if data["active"] else 0)
    if "remark" in data:
        fields.append("remark=%s"); params.append(str(data.get("remark") or "").strip())
    if fields:
        params.extend([rate_id, request.user.id])
        with connection.cursor() as cur:
            cur.execute(f"UPDATE whatsapp_campaign_rates SET {', '.join(fields)} WHERE id=%s AND broker_id=%s", params)
            if cur.rowcount == 0:
                return JsonResponse({"error": "Not found or forbidden"}, status=404)
    if "remark" in data:
        with connection.cursor() as cur:
            cur.execute(
                "SELECT broker_id, ipo_id, order_type, investor_type, order_category FROM whatsapp_campaign_rates WHERE id=%s AND broker_id=%s",
                [rate_id, request.user.id],
            )
            r_meta = cur.fetchone()
        if r_meta:
            b_id, i_id, o_type, inv_t, o_cat = r_meta
            cfg = WhatsAppFlowConfig.objects.filter(selected_broker_id=b_id).first() or WhatsAppFlowConfig.objects.filter(id=1).first()
            if cfg:
                fr = dict(cfg.fixed_rates) if isinstance(cfg.fixed_rates, dict) else {}
                cr = dict(fr.get("category_remarks")) if isinstance(fr.get("category_remarks"), dict) else {}
                rk = f"{i_id}:{str(o_type).upper()}:{str(inv_t).upper()}:{o_cat}"
                rmk_val = str(data.get("remark") or "").strip()
                if rmk_val:
                    cr[rk] = rmk_val
                else:
                    cr.pop(rk, None)
                fr["category_remarks"] = cr
                cfg.fixed_rates = fr
                cfg.save(update_fields=["fixed_rates"])
    return JsonResponse({"status": "ok"})


@login_required(login_url='/')
@allowed_users(allowed_roles=['Broker'])
def broker_tools_delete_rate(request, rate_id):
    if request.method != "POST":
        return JsonResponse({"error": "POST required"}, status=405)
    with connection.cursor() as cur:
        cur.execute("DELETE FROM whatsapp_campaign_rates WHERE id=%s AND broker_id=%s", [rate_id, request.user.id])
        if cur.rowcount == 0:
            return JsonResponse({"error": "Not found or forbidden"}, status=404)
    return JsonResponse({"status": "ok"})


@login_required(login_url='/')
@allowed_users(allowed_roles=['Broker'])
def broker_tools_toggle_ipo(request):
    if request.method != "POST":
        return JsonResponse({"error": "POST required"}, status=405)
    data = json.loads(request.body.decode("utf-8") or "{}")
    ipo_id = int(data["ipo_id"])
    active = 1 if data.get("active", True) else 0
    with connection.cursor() as cur:
        cur.execute(
            "UPDATE whatsapp_campaign_rates SET active=%s WHERE broker_id=%s AND ipo_id=%s",
            [active, request.user.id, ipo_id],
        )
        updated = cur.rowcount
    return JsonResponse({"status": "ok", "updated": updated, "active": bool(active)})


@login_required(login_url='/')
@allowed_users(allowed_roles=['Broker'])
def broker_tools_groups_api(request):
    broker_id = request.user.id
    groups = list(
        GroupDetail.objects.filter(user_id=broker_id, Active=True)
        .order_by('GroupName')
        .values('id', 'GroupName', 'MobileNo')
    )
    return JsonResponse({
        "groups": [{"id": g["id"], "name": g["GroupName"], "mobile_no": g["MobileNo"] or ""} for g in groups]
    })
