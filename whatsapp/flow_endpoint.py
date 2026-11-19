import logging
from django.contrib.auth import get_user_model
from django.utils import timezone

from home.models import CurrentIpoName, GroupDetail, Order, OrderDetail

logger = logging.getLogger(__name__)
User = get_user_model()


def get_default_user():
    """Returns the primary superuser or first active user to own the order."""
    superuser = User.objects.filter(is_superuser=True, is_active=True).first()
    if not superuser:
        superuser = User.objects.filter(is_active=True).first()
    return superuser


def resolve_broker_and_phone(flow_token: str = None, customer_phone: str = None) -> tuple:
    """
    Extracts (broker_user, clean_phone) using WhatsAppFlowConfig (if selected_broker mode is active),
    or from flow_token (e.g., '12:919825012345'), or customer_phone.
    """
    from whatsapp.models import WhatsAppFlowConfig
    cfg = WhatsAppFlowConfig.objects.filter(id=1).first()

    phone = customer_phone
    token_str = str(flow_token or "").strip()
    if token_str:
        if ":" in token_str:
            parts = token_str.split(":", 1)
            phone = parts[1].strip()
        elif token_str.replace("+", "").isdigit():
            phone = token_str.strip()

    # Priority 1: If Admin Panel set a specific broker, use it
    if cfg and cfg.broker_routing_mode == "selected_broker" and cfg.selected_broker:
        return cfg.selected_broker, phone

    broker_id = None
    if token_str and ":" in token_str:
        raw_b = token_str.split(":", 1)[0].replace("broker_", "").strip()
        if raw_b.isdigit():
            broker_id = int(raw_b)

    clean_phone = "".join(filter(str.isdigit, str(phone or "")))
    last10 = clean_phone[-10:] if len(clean_phone) >= 10 else clean_phone

    # If broker_id is still unknown, look up which broker owns this phone number in GroupDetail
    if not broker_id and last10:
        group = GroupDetail.objects.filter(MobileNo__endswith=last10, Active=True).first()
        if group and group.user_id:
            broker_id = group.user_id

    # Fallback to superuser or first active broker
    broker_user = None
    if broker_id:
        broker_user = User.objects.filter(id=broker_id, is_active=True).first()
    if not broker_user:
        broker_user = get_default_user()

    return broker_user, phone


def get_customer_group(phone_number: str, broker_user):
    """
    Finds GroupDetail strictly belonging to the given broker.
    If client exists in another group, clones under target broker so placement is never blocked.
    """
    if not phone_number or not broker_user:
        return None

    clean_number = "".join(filter(str.isdigit, phone_number))
    last10 = clean_number[-10:] if len(clean_number) >= 10 else clean_number

    if last10:
        group = GroupDetail.objects.filter(user=broker_user, MobileNo__endswith=last10, Active=True).first()
        if group:
            return group

        # If client exists under any broker, clone group for current broker
        existing_group = GroupDetail.objects.filter(MobileNo__endswith=last10, Active=True).first()
        if existing_group:
            group, _ = GroupDetail.objects.get_or_create(
                user=broker_user,
                MobileNo=existing_group.MobileNo,
                defaults={
                    "GroupName": existing_group.GroupName,
                    "Address": existing_group.Address,
                    "Collection": existing_group.Collection,
                    "Active": True
                }
            )
            return group

        # If client does not exist anywhere, auto-register under current broker so orders are never blocked
        group, _ = GroupDetail.objects.get_or_create(
            user=broker_user,
            MobileNo=clean_number or last10,
            defaults={
                "GroupName": f"Client {last10}",
                "Address": "WhatsApp Order",
                "Collection": 0,
                "Active": True
            }
        )
        return group

    # Support Meta Flow Builder sandbox preview testing
    if not last10 or "flows-builder" in str(phone_number):
        test_group, _ = GroupDetail.objects.get_or_create(
            user=broker_user,
            GroupName="Meta Flow Builder Test Client",
            defaults={
                "MobileNo": "919924029092",
                "Address": "Preview Sandbox",
                "Collection": 0,
                "Active": True
            }
        )
        return test_group

    return None


def handle_flow_action(decrypted_payload: dict, customer_phone: str = None) -> dict:
    """
    Processes decrypted WhatsApp Flow requests and routes to the appropriate response screen.
    
    Actions handled:
    - 'ping' -> Meta Endpoint Health Check
    - 'INIT' -> Flow launch, returns active IPO list
    - 'data_exchange' -> Screen transitions & order creation
    - 'BACK' -> Navigation
    """
    from django.db import close_old_connections, connection
    close_old_connections()
    try:
        connection.ensure_connection()
    except Exception as db_err:
        logger.warning(f"Reconnecting stale Django DB connection: {db_err}")
        close_old_connections()
    action = decrypted_payload.get("action")
    screen = decrypted_payload.get("screen")
    data = decrypted_payload.get("data", {})
    flow_token = decrypted_payload.get("flow_token")
    
    # 🚨 SECURITY/ARCHITECTURE FIX: Use flow_token as the verified customer phone number
    if flow_token:
        customer_phone = flow_token

    logger.info(f"Flow Request: action={action}, screen={screen}, flow_token={flow_token}, customer_phone={customer_phone}")

    # 1. Health Check Ping from Meta Flow Builder
    if action == "ping":
        return {
            "data": {
                "status": "active"
            }
        }

    # 2. Client error notification acknowledgment
    if action == "data_exchange" and "error" in data:
        logger.warning(f"WhatsApp Flow Error Notification: {data}")
        return {
            "data": {
                "acknowledged": True
            }
        }

    # 3. Flow Initial Launch (INIT action)
    if action == "INIT":
        from whatsapp.models import WhatsAppFlowConfig
        cfg = WhatsAppFlowConfig.objects.filter(id=1).first()

        broker_user, resolved_phone = resolve_broker_and_phone(flow_token, customer_phone)
        
        # Selective IPO filtering from admin config has highest priority
        if cfg and cfg.selected_ipo_ids and len(cfg.selected_ipo_ids) > 0:
            active_ipos = CurrentIpoName.objects.filter(id__in=cfg.selected_ipo_ids, Active=True).order_by("-id")
        elif broker_user:
            active_ipos = CurrentIpoName.objects.filter(user=broker_user, Active=True).order_by("-id")
            # If selected broker has 0 IPOs, fallback to all active IPOs
            if not active_ipos.exists():
                active_ipos = CurrentIpoName.objects.filter(Active=True).order_by("-id")
        else:
            active_ipos = CurrentIpoName.objects.filter(Active=True).order_by("-id")

        ipo_list = []
        for ipo in active_ipos:
            ipo_list.append({
                "id": str(ipo.id),
                "title": ipo.IPOName.strip()
            })

        if not ipo_list:
            ipo_list.append({
                "id": "0",
                "title": "No Active IPOs Available"
            })

        # Dynamic allowed sides (BUY, SELL, or both)
        allowed_sides_cfg = (cfg.allowed_sides if cfg else "BUY").upper()
        if allowed_sides_cfg == "BUY":
            allowed_sides = [{"id": "BUY", "title": "Buy"}]
        elif allowed_sides_cfg == "SELL":
            allowed_sides = [{"id": "SELL", "title": "Sell"}]
        else:
            allowed_sides = [
                {"id": "BUY", "title": "Buy"},
                {"id": "SELL", "title": "Sell"}
            ]

        # Dynamic pricing mode & pre-filled rates
        pricing_mode = cfg.pricing_mode if cfg else "OPEN"
        is_fixed = (pricing_mode == "FIXED")
        is_rate_editable = False if is_fixed else True
        fixed_rates = cfg.fixed_rates if cfg and isinstance(cfg.fixed_rates, dict) else {}

        retail_k = str(fixed_rates.get("retail_kostak") or "").strip() if is_fixed else ""
        retail_s = str(fixed_rates.get("retail_subject_to") or "").strip() if is_fixed else ""
        shni_k = str(fixed_rates.get("shni_kostak") or "").strip() if is_fixed else ""
        shni_s = str(fixed_rates.get("shni_subject_to") or "").strip() if is_fixed else ""
        bhni_k = str(fixed_rates.get("bhni_kostak") or "").strip() if is_fixed else ""
        bhni_s = str(fixed_rates.get("bhni_subject_to") or "").strip() if is_fixed else ""

        # In fixed mode, only show sections where a rate was entered
        has_retail_k = bool(retail_k) if is_fixed else True
        has_retail_s = bool(retail_s) if is_fixed else True
        has_shni_k = bool(shni_k)
        has_shni_s = bool(shni_s)
        has_bhni_k = bool(bhni_k)
        has_bhni_s = bool(bhni_s)

        # Fallback if in fixed mode but nothing entered
        if is_fixed and not (has_retail_k or has_retail_s or has_shni_k or has_shni_s or has_bhni_k or has_bhni_s):
            has_retail_k = True
            has_retail_s = True

        rk_val = float(retail_k) if retail_k else 0
        rs_val = float(retail_s) if retail_s else 0
        sk_val = float(shni_k) if shni_k else 0
        ss_val = float(shni_s) if shni_s else 0
        bk_val = float(bhni_k) if bhni_k else 0
        bs_val = float(bhni_s) if bhni_s else 0

        retail_k_label = f"Rate: ₹{rk_val:,.0f} per lot (Fixed)" if is_fixed else "Enter your Kostak rate"
        retail_s_label = f"Rate: ₹{rs_val:,.0f} per lot (Fixed)" if is_fixed else "Enter your Subject To rate"
        shni_k_label = f"Rate: ₹{sk_val:,.0f} per lot (Fixed)" if is_fixed else "Enter your sHNI Kostak rate"
        shni_s_label = f"Rate: ₹{ss_val:,.0f} per lot (Fixed)" if is_fixed else "Enter your sHNI Subject To rate"
        bhni_k_label = f"Rate: ₹{bk_val:,.0f} per lot (Fixed)" if is_fixed else "Enter your bHNI Kostak rate"
        bhni_s_label = f"Rate: ₹{bs_val:,.0f} per lot (Fixed)" if is_fixed else "Enter your bHNI Subject To rate"

        category_options = []
        if is_fixed:
            if rk_val > 0:
                category_options.append({"id": f"RETAIL:Kostak:{rk_val}", "title": f"Retail - Kostak (₹{rk_val:,.0f})"})
            if rs_val > 0:
                category_options.append({"id": f"RETAIL:Subject To:{rs_val}", "title": f"Retail - Subject To (₹{rs_val:,.0f})"})
            if sk_val > 0:
                category_options.append({"id": f"SHNI:Kostak:{sk_val}", "title": f"sHNI - Kostak (₹{sk_val:,.0f})"})
            if ss_val > 0:
                category_options.append({"id": f"SHNI:Subject To:{ss_val}", "title": f"sHNI - Subject To (₹{ss_val:,.0f})"})
            if bk_val > 0:
                category_options.append({"id": f"BHNI:Kostak:{bk_val}", "title": f"BHNI - Kostak (₹{bk_val:,.0f})"})
            if bs_val > 0:
                category_options.append({"id": f"BHNI:Subject To:{bs_val}", "title": f"BHNI - Subject To (₹{bs_val:,.0f})"})
        else:
            category_options = [
                {"id": "RETAIL:Subject To:0", "title": "Retail - Subject To"},
                {"id": "RETAIL:Kostak:0", "title": "Retail - Kostak"},
                {"id": "SHNI:Subject To:0", "title": "sHNI - Subject To"},
                {"id": "SHNI:Kostak:0", "title": "sHNI - Kostak"},
                {"id": "BHNI:Subject To:0", "title": "BHNI - Subject To"},
                {"id": "BHNI:Kostak:0", "title": "BHNI - Kostak"},
            ]

        if not category_options:
            category_options.append({"id": "RETAIL:Subject To:0", "title": "Retail - Subject To"})

        return {
            "screen": "START",
            "data": {
                "allowed_sides": allowed_sides,
                "ipo_list": ipo_list,
                "category_options": category_options,
                "pricing_mode": pricing_mode,
                "is_rate_editable": is_rate_editable,
                "is_fixed": is_fixed,
                "has_retail_k": has_retail_k,
                "retail_k_rate": rk_val,
                "retail_k_label": retail_k_label,
                "has_retail_s": has_retail_s,
                "retail_s_rate": rs_val,
                "retail_s_label": retail_s_label,
                "has_shni_k": has_shni_k,
                "shni_k_rate": sk_val,
                "shni_k_label": shni_k_label,
                "has_shni_s": has_shni_s,
                "shni_s_rate": ss_val,
                "shni_s_label": shni_s_label,
                "has_bhni_k": has_bhni_k,
                "bhni_k_rate": bk_val,
                "bhni_k_label": bhni_k_label,
                "has_bhni_s": has_bhni_s,
                "bhni_s_rate": bs_val,
                "bhni_s_label": bhni_s_label,
            }
        }

    # 4. Data Exchange (Order submission from ORDER_MATRIX or CONFIRM screen)
    if action == "data_exchange":
        place_order_action = data.get("action")

        if place_order_action == "place_order" or screen in ("ORDER_MATRIX", "CONFIRM"):
            return process_order_placement(data, flow_token=flow_token, customer_phone=customer_phone)

        # Default fallback response for intermediate data exchanges
        return {
            "screen": screen or "IPO_SELECT",
            "data": data
        }

    # 5. Back action
    if action == "BACK":
        return {
            "screen": screen or "IPO_SELECT",
            "data": data
        }

    # Generic fallback
    return {
        "screen": "IPO_SELECT",
        "data": {}
    }


def process_order_placement(data: dict, flow_token: str = None, customer_phone: str = None) -> dict:
    """
    Validates and places BUY or SELL orders into Django database models (Order & OrderDetail).
    Supports both Multi-Bid Matrix (Retail, SHNI, BHNI with Kostak/SubjectTo) and legacy single-bid submissions.
    """
    try:
        ipo_id = data.get("ipo_id")
        if not ipo_id or str(ipo_id) == "0":
            return {
                "screen": "COMPLETE",
                "data": {
                    "confirmation_title": "Order Incomplete",
                    "confirmation_text": "Error: No valid IPO was selected. Please try again."
                }
            }

        ipo = CurrentIpoName.objects.filter(id=int(ipo_id), Active=True).first()
        if not ipo:
            return {
                "screen": "COMPLETE",
                "data": {
                    "confirmation_title": "IPO Inactive",
                    "confirmation_text": f"Error: Selected IPO (ID: {ipo_id}) was not found, has expired, or is currently inactive."
                }
            }

        # Resolve broker and customer phone strictly
        # The broker who owns the IPO is the absolute authority: orders for that IPO belong to that broker!
        from whatsapp.models import WhatsAppFlowConfig
        cfg = WhatsAppFlowConfig.objects.filter(id=1).first()
        broker_user, resolved_phone = resolve_broker_and_phone(flow_token, customer_phone)
        owner_user = (ipo and ipo.user) or (cfg and cfg.selected_broker) or broker_user or get_default_user()
        group = get_customer_group(resolved_phone, owner_user)

        if not group:
            return {
                "screen": "COMPLETE",
                "data": {
                    "confirmation_title": "Account Not Registered",
                    "confirmation_text": "Error: Your mobile number could not be associated with a customer account. Please contact your broker."
                }
            }

        # Validate and enforce allowed side (BUY / SELL)
        allowed_side_cfg = (cfg.allowed_sides if cfg else "BOTH").upper()
        raw_side = (data.get("side") or "BUY").upper()
        if allowed_side_cfg in ("BUY", "SELL"):
            side = allowed_side_cfg
        else:
            side = raw_side if raw_side in ("BUY", "SELL") else "BUY"

        # Sanitize remark to prevent Stored XSS in broker dashboards
        import html as html_lib
        import re
        raw_remark = str(data.get("remark") or "").strip()
        clean_remark = html_lib.escape(re.sub(r'<[^>]*>', '', raw_remark))[:250]

        now = timezone.localtime(timezone.now())
        order_date = now.date()
        order_time = now.time().replace(microsecond=0)

        # Build remark JSON
        remark_dict = {"source": "whatsapp_flow"}
        if clean_remark:
            remark_dict["text"] = clean_remark

        # Extract bids: Multi-Bid Matrix or legacy single-bid
        from whatsapp.models import WhatsAppFlowConfig
        cfg = WhatsAppFlowConfig.objects.filter(id=1).first()
        is_fixed_mode = (cfg and cfg.pricing_mode == "FIXED")
        fixed_rates = cfg.fixed_rates if (cfg and isinstance(cfg.fixed_rates, dict)) else {}

        bids_to_create = []

        # 1. Check Category Dropdown selection (Clean single-choice bidding)
        bid_cat_raw = data.get("bid_category")
        if bid_cat_raw and ":" in str(bid_cat_raw):
            try:
                parts = str(bid_cat_raw).split(":")
                seg = parts[0]
                cat = parts[1]
                fixed_r = float(parts[2]) if len(parts) > 2 and parts[2] else 0

                q_val = float(data.get("quantity") or 0)
                r_val = float(data.get("rate") or 0)
                if is_fixed_mode or r_val <= 0:
                    r_val = fixed_r

                if q_val > 0 and r_val > 0:
                    bids_to_create.append({
                        "segment": seg,
                        "category": cat,
                        "quantity": q_val,
                        "rate": r_val,
                        "strike_price": None
                    })
            except (ValueError, TypeError, IndexError):
                pass

        # 2. Check Multi-Bid Matrix fields if no dropdown bid was created
        if not bids_to_create:
            matrix_fields = [
                ("RETAIL", "Kostak", "retail_kostak_qty", "retail_kostak_rate", "retail_kostak"),
                ("RETAIL", "Subject To", "retail_subject_qty", "retail_subject_rate", "retail_subject_to"),
                ("SHNI", "Kostak", "shni_kostak_qty", "shni_kostak_rate", "shni_kostak"),
                ("SHNI", "Subject To", "shni_subject_qty", "shni_subject_rate", "shni_subject_to"),
                ("BHNI", "Kostak", "bhni_kostak_qty", "bhni_kostak_rate", "bhni_kostak"),
                ("BHNI", "Subject To", "bhni_subject_qty", "bhni_subject_rate", "bhni_subject_to"),
            ]

            for seg, cat, q_field, r_field, fixed_key in matrix_fields:
                try:
                    q_val = float(data.get(q_field) or 0)
                    r_val = float(data.get(r_field) or 0)
                    # If fixed mode and rate was not sent or is 0, enforce admin's fixed rate
                    if is_fixed_mode and r_val <= 0:
                        r_val = float(fixed_rates.get(fixed_key) or 0)

                    if q_val > 0 and r_val > 0:
                        bids_to_create.append({
                            "segment": seg,
                            "category": cat,
                            "quantity": q_val,
                            "rate": r_val,
                            "strike_price": None
                        })
                except (ValueError, TypeError):
                    pass

        # Legacy fallback if no matrix fields were provided
        if not bids_to_create:
            try:
                q_val = float(data.get("quantity") or 0)
                r_val = float(data.get("rate") or 0)
                if q_val > 0 and r_val > 0:
                    bids_to_create.append({
                        "segment": (data.get("segment") or "RETAIL").upper(),
                        "category": data.get("category") or "Kostak",
                        "quantity": q_val,
                        "rate": r_val,
                        "strike_price": data.get("strike_price")
                    })
            except (ValueError, TypeError):
                pass

        if not bids_to_create:
            return {
                "screen": "COMPLETE",
                "data": {
                    "confirmation_title": "No Bids Entered",
                    "confirmation_text": "⚠️ You did not enter any lot quantities. No order was placed. Please open the order form again and enter your lots."
                }
            }

        # 3. Guard against excessive lot quantities (DoS / Memory exhaustion protection)
        for bid in bids_to_create:
            if bid["quantity"] > 5000:
                return {
                    "screen": "COMPLETE",
                    "data": {
                        "confirmation_title": "Quantity Exceeded",
                        "confirmation_text": "Error: Maximum allowed quantity per bid is 5,000 lots. Please enter a valid lot size."
                    }
                }

        # 4. Double-Submission / Idempotency protection (within 10 seconds)
        first_bid = bids_to_create[0]
        recent_time = (now - timezone.timedelta(seconds=10)).time()
        recent_dup = Order.objects.filter(
            user=owner_user,
            OrderGroup=group,
            OrderIPOName=ipo,
            OrderType=side,
            OrderCategory=first_bid["category"],
            InvestorType=first_bid["segment"],
            Quantity=first_bid["quantity"],
            Rate=first_bid["rate"],
            OrderDate=order_date,
            OrderTime__gte=recent_time
        ).first()

        if recent_dup:
            logger.info(f"Duplicate submission detected within 10s: returning existing Order #{recent_dup.id}")
            return {
                "screen": "COMPLETE",
                "data": {
                    "confirmation_title": "Order Placed Successfully",
                    "confirmation_text": f"Thank you! Your {side} order(s) for {ipo.IPOName} have been received:\n\n• #{recent_dup.id} | {recent_dup.InvestorType} {recent_dup.OrderCategory}: {int(recent_dup.Quantity)} @ ₹{recent_dup.Rate}\n\nAn order confirmation receipt has been sent to your WhatsApp chat."
                }
            }

        # 5. Create Order and OrderDetail records atomically
        from django.db import transaction
        created_orders = []
        pre_open_price = getattr(ipo, "PreOpenPrice", 0) or 0

        with transaction.atomic():
            for bid in bids_to_create:
                order = Order.objects.create(
                    user=owner_user,
                    OrderGroup=group,
                    OrderIPOName=ipo,
                    OrderType=side,
                    Rate=bid["rate"],
                    Quantity=bid["quantity"],
                    OrderCategory=bid["category"],
                    Amount=bid["rate"] * bid["quantity"],
                    OrderDate=order_date,
                    OrderTime=order_time,
                    InvestorType=bid["segment"],
                    Method="Premium" if bid["category"] == "Subject To" else (str(bid["strike_price"]) if bid["strike_price"] else None),
                    Active=True,
                    remark=remark_dict,
                )

                qty_int = int(bid["quantity"])
                if qty_int > 0:
                    OrderDetail.objects.bulk_create([
                        OrderDetail(
                            user=owner_user,
                            Order=order,
                            PreOpenPrice=pre_open_price,
                            Amount=0,
                            Active=True,
                        )
                        for _ in range(qty_int)
                    ])
                created_orders.append(order)
                logger.info(f"Successfully placed {side} Order #{order.id} for {ipo.IPOName} ({bid['segment']} {bid['category']}: Qty {bid['quantity']}, Rate {bid['rate']}) via WhatsApp Flow.")

        # Build clean summary
        bids_summary_lines = [
            f"• #{o.id} | {o.InvestorType} {o.OrderCategory}: {int(o.Quantity)} @ ₹{o.Rate}"
            for o in created_orders
        ]
        bids_summary_text = "\n".join(bids_summary_lines)

        # Broadcast real-time WebSocket notification to Broker dashboard
        try:
            import asyncio
            from app.websocket_manager import manager as ws_manager
            for o in created_orders:
                order_payload = {
                    "order_id": o.id,
                    "customer_name": o.OrderGroup.GroupName if o.OrderGroup else "Customer",
                    "ipo_name": o.OrderIPOName.IPOName if o.OrderIPOName else "",
                    "side": o.OrderType,
                    "category": o.OrderCategory,
                    "investor_type": o.InvestorType,
                    "rate": float(o.Rate),
                    "quantity": float(o.Quantity),
                    "time": o.OrderTime.strftime("%I:%M:%S %p"),
                    "date": str(o.OrderDate),
                }
                try:
                    loop = asyncio.get_event_loop()
                    if loop.is_running():
                        asyncio.run_coroutine_threadsafe(
                            ws_manager.broadcast("NEW_FLOW_ORDER", order_payload, broker_id=owner_user.id),
                            loop
                        )
                except Exception:
                    pass
        except Exception as ws_err:
            logger.debug(f"WebSocket live alert skip: {ws_err}")

        # Send WhatsApp Confirmation & Status Image asynchronously in background
        target_phone = resolved_phone or getattr(group, "MobileNo", "")

        if target_phone:
            clean_phone = "".join(filter(str.isdigit, target_phone))
            if len(clean_phone) == 10:
                clean_phone = "91" + clean_phone

            if len(clean_phone) >= 11:
                import threading

                def async_send_notifications(phone, order_list, order_side, ipo_obj, group_obj, o_date, o_time, rmk, summary_str):
                    try:
                        from .client import send_text_message, _log_outbound_to_fastapi
                        wa_message = (
                            f"🎉 *Order Confirmation*\n\n"
                            f"Your *{order_side}* order for *{ipo_obj.IPOName}* has been placed successfully!\n\n"
                            f"👥 *Customer:* {group_obj.GroupName}\n"
                            f"📋 *Orders Placed:*\n{summary_str}\n\n"
                            f"📅 *Date & Time:* {o_date.strftime('%d-%m-%Y')} {o_time.strftime('%H:%M:%S')}"
                        )
                        if rmk:
                            wa_message += f"\n📝 *Remark:* {rmk}"

                        wa_res = send_text_message(phone, wa_message)
                        logger.info(f"WhatsApp order confirmation sent to {phone}: HTTP {wa_res.status_code}")

                        # Also log receipt directly to FastAPI /chat inbox so broker sees it instantly
                        try:
                            _log_outbound_to_fastapi(
                                phone_number=phone,
                                text=f"📝 [Flow Order Placed]\nIPO: {ipo_obj.IPOName} ({order_side})\n{summary_str}",
                                msg_type="text",
                                wamid=None
                            )
                        except Exception as log_err:
                            logger.warning(f"Could not log flow receipt to chat inbox: {log_err}")

                        # Also send status summary image
                        try:
                            from .client import upload_media, send_image_message
                            from .services import build_order_summary_context, generate_order_summary_image

                            orders = Order.objects.filter(OrderGroup=group_obj, OrderIPOName=ipo_obj, Active=True)
                            img_context = build_order_summary_context(group=group_obj, orders=orders, ipo=ipo_obj)
                            img_buf = generate_order_summary_image(img_context)

                            if img_buf:
                                upload_res = upload_media(img_buf, mime_type="image/jpeg", filename="status_report.jpg")
                                if upload_res.ok:
                                    media_id = upload_res.json().get('id')
                                    send_image_message(phone, media_id=media_id, caption=f"{ipo_obj.IPOName} Status - {group_obj.GroupName}")
                                    logger.info(f"WhatsApp order status image sent to {phone}")
                                else:
                                    logger.error(f"Failed to upload status image to WhatsApp: {upload_res.text}")
                        except Exception as img_err:
                            logger.error(f"Error generating/sending order status image to {phone}: {img_err}")

                    except Exception as send_err:
                        logger.error(f"Error sending WhatsApp confirmation to {phone}: {send_err}")

                threading.Thread(
                    target=async_send_notifications,
                    args=(clean_phone, created_orders, side, ipo, group, order_date, order_time, remark_text, bids_summary_text),
                    daemon=True
                ).start()

        flow_confirmation = (
            f"Thank you! Your {side} order(s) for {ipo.IPOName} have been placed successfully:\n\n"
            f"{bids_summary_text}\n\n"
            f"An order confirmation receipt has been sent to your WhatsApp chat."
        )

        return {
            "screen": "COMPLETE",
            "data": {
                "confirmation_title": "Order Placed Successfully",
                "confirmation_text": flow_confirmation
            }
        }

    except Exception as e:
        logger.error(f"Failed to place order via WhatsApp Flow: {e}", exc_info=True)
        return {
            "screen": "COMPLETE",
            "data": {
                "confirmation_title": "Order Incomplete",
                "confirmation_text": f"Error placing order: {str(e)}"
            }
        }

