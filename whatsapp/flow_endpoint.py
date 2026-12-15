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
        # Support HMAC-signed flow_token: "{broker_id}:{phone}:{ts}:{sig}"
        parts_sig = token_str.split(":")
        if len(parts_sig) == 4:
            import hmac, hashlib
            from django.conf import settings as django_settings
            app_secret = getattr(django_settings, "WHATSAPP_APP_SECRET", "")
            b_part, p_part, ts_part, sig_part = parts_sig
            if not app_secret:
                logger.warning("WHATSAPP_APP_SECRET is not configured; rejecting signed flow_token verification")
                raise ValueError("WHATSAPP_APP_SECRET not configured")
            expected = hmac.new(
                app_secret.encode("utf-8"),
                f"{b_part}:{p_part}:{ts_part}".encode("utf-8"),
                hashlib.sha256,
            ).hexdigest()[:16]
            if not hmac.compare_digest(sig_part, expected):
                logger.warning(f"Rejected invalid HMAC signature on flow_token for {p_part}")
                raise ValueError("Invalid flow_token signature")
            token_str = f"{b_part}:{p_part}"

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
    Unregistered phone numbers return None so the Flow rejects them cleanly.
    """
    if not phone_number or not broker_user:
        return None

    clean_number = "".join(filter(str.isdigit, phone_number))
    last10 = clean_number[-10:] if len(clean_number) >= 10 else clean_number

    if last10:
        group = GroupDetail.objects.filter(user=broker_user, MobileNo__endswith=last10, Active=True).first()
        if group:
            return group
        logger.warning(f"Rejected unregistered WhatsApp number ({last10}) for broker {broker_user.id}")
        return None

    # Support Meta Flow Builder sandbox preview testing
    if "flows-builder" in str(phone_number):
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


def _resolve_group_name_for_banner(phone_number: str, broker_user) -> str:
    """Looks up GroupDetail.GroupName for banner display without creating a new GroupDetail."""
    if not phone_number:
        return ""
    clean_num = "".join(filter(str.isdigit, str(phone_number)))
    last10 = clean_num[-10:] if len(clean_num) >= 10 else clean_num
    if not last10:
        return ""
    qs = GroupDetail.objects.filter(MobileNo__endswith=last10, Active=True)
    if broker_user:
        grp = qs.filter(user=broker_user).first() or qs.first()
    else:
        grp = qs.first()
    return grp.GroupName.strip() if (grp and grp.GroupName) else ""


def _build_gm_context(cfg, broker_user, ipo_id: str, side: str, bidding_day: str = None) -> dict:
    """
    Resolves Broker-Tools style per-(IPO, Side) rates, max_bid_qty, remaining quota, and expiry
    for gm-flow.json, prioritizing the normalized `whatsapp_campaign_rates` table, then
    WhatsAppFlowConfig.fixed_rates, and falling back to home.models.RateList.
    """
    from django.db import connection
    from home.models import RateList

    is_fixed = bool(cfg and cfg.pricing_mode == "FIXED")
    fixed_rates = cfg.fixed_rates if (cfg and isinstance(cfg.fixed_rates, dict)) else {}
    category_remarks = fixed_rates.get("category_remarks") if isinstance(fixed_rates.get("category_remarks"), dict) else {}
    campaigns = fixed_rates.get("campaigns") if isinstance(fixed_rates.get("campaigns"), dict) else {}
    camp_key = f"{ipo_id}:{side.upper()}"
    camp = campaigns.get(camp_key) if isinstance(campaigns.get(camp_key), dict) else {}

    # 0. Query normalized whatsapp_campaign_rates table for (broker_id, ipo_id, side)
    db_campaign_rows = []
    if str(ipo_id).isdigit():
        try:
            with connection.cursor() as cur:
                if broker_user:
                    cur.execute(
                        "SELECT order_category, investor_type, rate, pool_qty, max_bid_qty, strike_price, expires_at, COALESCE(remark, '') "
                        "FROM whatsapp_campaign_rates "
                        "WHERE broker_id = %s AND ipo_id = %s AND order_type = %s AND active = 1",
                        [broker_user.id, int(ipo_id), side.upper()],
                    )
                    db_campaign_rows = cur.fetchall()
                else:
                    cur.execute(
                        "SELECT order_category, investor_type, rate, pool_qty, max_bid_qty, strike_price, expires_at, COALESCE(remark, '') "
                        "FROM whatsapp_campaign_rates "
                        "WHERE ipo_id = %s AND order_type = %s AND active = 1",
                        [int(ipo_id), side.upper()],
                    )
                    db_campaign_rows = cur.fetchall()
        except Exception:
            db_campaign_rows = []

    if db_campaign_rows:
        # Collect distinct bidding-day remarks (with rate summary) before optional day filtering
        day_stats = {}
        for o_cat, inv_type, r_val, pool_q, max_b, strike, exp_dt, row_rmk in db_campaign_rows:
            d_txt = str(row_rmk or "").strip()
            if d_txt and float(r_val or 0) > 0:
                ds = day_stats.setdefault(d_txt, [])
                ds.append(float(r_val or 0))
        _day_order = {"First Day Bidding": 1, "Second Day Bidding": 2, "Third Day Bidding": 3, "Any Day Bidding": 4}
        ordered_days = sorted(day_stats.keys(), key=lambda x: (_day_order.get(x, 99), x))
        bidding_day_options = []
        for d in ordered_days:
            rs = day_stats[d]
            mn, mx = min(rs), max(rs)
            price_hint = f"₹{mn:,.0f}" if mn == mx else f"₹{mn:,.0f}-₹{mx:,.0f}"
            bidding_day_options.append({"id": d, "title": f"{d} ({price_hint})"[:30]})

        if bidding_day:
            b_target = str(bidding_day).strip()
            filtered_rows = [r for r in db_campaign_rows if str(r[7] or "").strip() == b_target]
            if filtered_rows:
                db_campaign_rows = filtered_rows

        now_dt = timezone.localtime(timezone.now())
        is_expired = False
        cat_map = {}
        category_options = []
        call_strikes = []
        put_strikes = []
        seen_codes = set()

        for o_cat, inv_type, r_val, pool_q, max_b, strike, exp_dt, row_rmk in db_campaign_rows:
            if exp_dt:
                try:
                    cmp_exp = timezone.make_aware(exp_dt, now_dt.tzinfo) if timezone.is_naive(exp_dt) else exp_dt
                    if now_dt > cmp_exp:
                        is_expired = True
                except Exception:
                    pass

            code = f"{str(inv_type).upper()}:{o_cat}"
            r_f = float(r_val or 0)
            p_f = float(pool_q or 0)
            m_f = float(max_b or 0)

            if o_cat == "CALL" and strike:
                call_strikes.append({"id": str(strike), "title": f"₹{strike} (₹{r_f:,.0f})"})
            elif o_cat == "PUT" and strike:
                put_strikes.append({"id": str(strike), "title": f"₹{strike} (₹{r_f:,.0f})"})

            if code in seen_codes:
                continue
            seen_codes.add(code)

            short_names = {
                ("RETAIL", "Kostak"): "Retail Kostak",
                ("RETAIL", "Subject To"): "Retail Subj To",
                ("SHNI", "Kostak"): "sHNI Kostak",
                ("SHNI", "Subject To"): "sHNI Subj To",
                ("BHNI", "Kostak"): "BHNI Kostak",
                ("BHNI", "Subject To"): "BHNI Subj To",
                ("PREMIUM", "Premium"): "Premium",
                ("OPTIONS", "CALL"): "Call Option",
                ("OPTIONS", "PUT"): "Put Option",
            }
            disp = short_names.get((str(inv_type).upper(), str(o_cat)), f"{inv_type} {o_cat}")
            is_prem_subj = (str(o_cat) == "Subject To" and str(strike or "").strip().lower() == "premium")
            if str(o_cat) == "Subject To":
                tier_prefix = {"RETAIL": "Retail", "SHNI": "sHNI", "BHNI": "BHNI"}.get(str(inv_type).upper(), str(inv_type))
                disp = f"{tier_prefix} Subj To Premium" if is_prem_subj else f"{tier_prefix} Subj To Application"

            full_label = f"{disp} (₹{r_f:,.0f})" if r_f > 0 else disp
            opt_title = full_label[:30] if len(full_label) > 30 else full_label
            rmk_key = f"{ipo_id}:{side.upper()}:{str(inv_type).upper()}:{o_cat}"
            admin_rmk = str(row_rmk or category_remarks.get(rmk_key) or "").strip()

            category_options.append({"id": f"{code}:{ipo_id}:{int(r_f)}", "title": opt_title})
            cat_map[code] = {
                "short": "",
                "title": disp,
                "full_label": full_label,
                "admin_remark": admin_rmk,
                "rate": r_f,
                "max_bid": m_f,
                "quota": p_f,
                "is_fixed_rate": (r_f > 0 and not (o_cat in ("CALL", "PUT") and len(db_campaign_rows) > 1)),
            }

        if category_options:
            return {
                "is_fixed": True,
                "is_expired": is_expired,
                "category_options": category_options,
                "cat_map": cat_map,
                "call_strike_options": call_strikes,
                "put_strike_options": put_strikes,
                "bidding_day_options": bidding_day_options,
            }

    # If this IPO has active campaign rules on another side (or broker uses Set IPO Rates),
    # do NOT silently fall back to legacy global fixed_rates (e.g. retail_kostak=1200).
    if is_fixed and str(ipo_id).isdigit():
        has_other_side_rules = False
        try:
            with connection.cursor() as cur:
                if broker_user:
                    cur.execute(
                        "SELECT 1 FROM whatsapp_campaign_rates "
                        "WHERE broker_id = %s AND ipo_id = %s AND active = 1 LIMIT 1",
                        [broker_user.id, int(ipo_id)],
                    )
                else:
                    cur.execute(
                        "SELECT 1 FROM whatsapp_campaign_rates "
                        "WHERE ipo_id = %s AND active = 1 LIMIT 1",
                        [int(ipo_id)],
                    )
                has_other_side_rules = bool(cur.fetchone())
        except Exception:
            has_other_side_rules = False
        if has_other_side_rules:
            return {
                "is_fixed": True,
                "is_expired": False,
                "category_options": [],
                "cat_map": {},
                "call_strike_options": [],
                "put_strike_options": [],
            }

    # Check optional expiry cutoff (TillOpenDate / expires_at)
    expires_raw = str(camp.get("expires_at") or fixed_rates.get("expires_at") or "").strip()
    is_expired = False
    if expires_raw:
        try:
            from datetime import datetime
            exp_dt = datetime.fromisoformat(expires_raw)
            now_dt = timezone.localtime(timezone.now())
            if exp_dt.tzinfo is None:
                exp_dt = timezone.make_aware(exp_dt, now_dt.tzinfo)
            is_expired = now_dt > exp_dt
        except Exception:
            pass

    # Fallback lookup from home.models.RateList
    rl = None
    if broker_user and str(ipo_id).isdigit():
        rl = RateList.objects.filter(user=broker_user, RateListIPOName_id=int(ipo_id)).first()

    def _rl_rate_qty(cat_code: str):
        if not rl:
            return 0.0, 0.0
        s = side.upper()
        if cat_code == "RETAIL:Kostak":
            return (float(rl.kostakBuyRate or 0), float(rl.KostakBuyQty or 0)) if s == "BUY" else (float(rl.kostakSellRate or 0), float(rl.KostakSellQty or 0))
        if cat_code == "RETAIL:Subject To":
            return (float(rl.SubjecToBuyRate or 0), float(rl.SubjecToBuyQty or 0)) if s == "BUY" else (float(rl.SubjecToSellRate or 0), float(rl.SubjecToSellQty or 0))
        if cat_code == "PREMIUM:Premium":
            return (float(rl.PremiumBuyRate or 0), float(rl.PremiumBuyQty or 0)) if s == "BUY" else (float(rl.PremiumSellRate or 0), float(rl.PremiumSellQty or 0))
        return 0.0, 0.0

    defs = [
        ("RETAIL:Kostak", "retail_kostak", "Retail Kostak", "rk"),
        ("RETAIL:Subject To", "retail_subject_to", "Retail Subj To", "rs"),
        ("SHNI:Kostak", "shni_kostak", "sHNI Kostak", "sk"),
        ("SHNI:Subject To", "shni_subject_to", "sHNI Subj To", "ss"),
        ("BHNI:Kostak", "bhni_kostak", "BHNI Kostak", "bk"),
        ("BHNI:Subject To", "bhni_subject_to", "BHNI Subj To", "bs"),
        ("PREMIUM:Premium", "premium", "Premium", "prem"),
        ("OPTIONS:CALL", "call_option", "Call Option", "call"),
        ("OPTIONS:PUT", "put_option", "Put Option", "put"),
    ]

    cat_map = {}
    category_options = []
    for code, key, title, short in defs:
        raw_entry = camp.get(key) if key in camp else fixed_rates.get(key)
        rl_r, rl_q = _rl_rate_qty(code)

        if isinstance(raw_entry, dict):
            rate_val = float(raw_entry.get("rate") or 0)
            max_bid = float(raw_entry.get("max_bid_qty") or 0)
            quota = float(raw_entry.get("quota") or 0)
            active = raw_entry.get("active", True)
        else:
            rate_val = float(raw_entry or 0) if raw_entry not in (None, "") else rl_r
            max_bid = float(camp.get(f"{key}_max_bid") or fixed_rates.get(f"{key}_max_bid") or 0)
            quota = float(camp.get(f"{key}_quota") or fixed_rates.get(f"{key}_quota") or rl_q or 0)
            active = True

        if not active:
            continue
        if is_fixed and rate_val <= 0:
            # In FIXED mode, only show categories that have an active rate (> 0)
            continue

        # Format checkbox title (Meta CheckboxGroup title must be <= 30 chars)
        opt_title = f"{title} (₹{rate_val:,.0f})" if (is_fixed and rate_val > 0) else title
        if len(opt_title) > 30:
            opt_title = opt_title[:30]

        category_options.append({"id": f"{code}:{ipo_id}:{int(rate_val)}", "title": opt_title})
        cat_map[code] = {
            "short": short,
            "title": title,
            "rate": rate_val,
            "max_bid": max_bid,
            "quota": quota,
            "is_fixed_rate": (is_fixed and rate_val > 0),
        }

    if not category_options:
        category_options.append({"id": "RETAIL:Subject To", "title": "Retail - Subject To"})
        cat_map["RETAIL:Subject To"] = {"short": "rs", "title": "Retail - Subject To", "rate": 0.0, "max_bid": 0.0, "quota": 0.0, "is_fixed_rate": False}

    # Optional Strike Price lists for Call & Put dropdowns
    def _parse_strikes(key_name: str):
        raw = camp.get(key_name) if key_name in camp else fixed_rates.get(key_name)
        if not isinstance(raw, list):
            return []
        opts = []
        for item in raw:
            if isinstance(item, dict) and item.get("id"):
                opts.append({"id": str(item["id"]), "title": str(item.get("title") or item["id"])})
            elif str(item).strip():
                s = str(item).strip()
                opts.append({"id": s, "title": f"₹{s}"})
        return opts

    return {
        "is_fixed": is_fixed,
        "is_expired": is_expired,
        "category_options": category_options,
        "cat_map": cat_map,
        "call_strike_options": _parse_strikes("call_strikes"),
        "put_strike_options": _parse_strikes("put_strikes"),
    }


def _finalize_complete_screen(resp: dict) -> dict:
    """Ensures every COMPLETE screen response includes all non-empty text fields declared in gm-flow.json."""
    if isinstance(resp, dict) and resp.get("screen") == "COMPLETE":
        d = resp.setdefault("data", {})
        sub = str(d.get("confirmation_subtitle") or "").strip()
        tot = str(d.get("confirmation_totals") or "").strip()
        ftr = str(d.get("confirmation_footer") or "").strip()
        d.setdefault("confirmation_title", "Order Status")
        d["confirmation_subtitle"] = sub or " "
        d["show_subtitle"] = bool(sub)
        if not str(d.get("confirmation_text") or "").strip():
            d["confirmation_text"] = " "
        for idx in range(2, 7):
            val = str(d.get(f"confirmation_line_{idx}") or "").strip()
            d[f"confirmation_line_{idx}"] = val or " "
            d[f"show_line_{idx}"] = bool(val)
        d["confirmation_totals"] = tot or " "
        d["show_totals"] = bool(tot)
        d["confirmation_footer"] = ftr or " "
        d["show_footer"] = bool(ftr)
    return resp


def handle_flow_action(decrypted_payload: dict, customer_phone: str = None) -> dict:
    return _finalize_complete_screen(_handle_flow_action_inner(decrypted_payload, customer_phone=customer_phone))


def _handle_flow_action_inner(decrypted_payload: dict, customer_phone: str = None) -> dict:
    """
    Processes decrypted WhatsApp Flow requests and routes to the appropriate response screen.
    
    Actions handled:
    - 'ping' -> Meta Endpoint Health Check
    - 'INIT' -> Flow launch, returns active IPO list
    - 'data_exchange' -> Screen transitions & order creation
    - 'BACK' -> Navigation
    """
    action = decrypted_payload.get("action")
    screen = decrypted_payload.get("screen")
    data = decrypted_payload.get("data", {})
    flow_token = decrypted_payload.get("flow_token")

    # 1. Health Check Ping from Meta Flow Builder (fast path: no DB needed)
    if action == "ping":
        return {
            "data": {
                "status": "active"
            }
        }

    from django.db import close_old_connections, connection
    close_old_connections()
    try:
        connection.ensure_connection()
    except Exception as db_err:
        logger.warning(f"Reconnecting stale Django DB connection: {db_err}")
        close_old_connections()
    
    # 🚨 SECURITY/ARCHITECTURE FIX: Use flow_token as the verified customer phone number
    if flow_token:
        customer_phone = flow_token

    logger.info(f"Flow Request: action={action}, screen={screen}, flow_token={flow_token}, customer_phone={customer_phone}")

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
        
        # In FIXED mode, prioritize IPOs that have active rates & >0 Qty in whatsapp_campaign_rates
        rate_ipo_ids = []
        if cfg and cfg.pricing_mode == "FIXED":
            try:
                with connection.cursor() as cur:
                    if broker_user:
                        cur.execute(
                            "SELECT DISTINCT ipo_id FROM whatsapp_campaign_rates "
                            "WHERE broker_id = %s AND active = 1 AND rate > 0 AND pool_qty > 0",
                            [broker_user.id],
                        )
                    else:
                        cur.execute(
                            "SELECT DISTINCT ipo_id FROM whatsapp_campaign_rates "
                            "WHERE active = 1 AND rate > 0 AND pool_qty > 0"
                        )
                    rate_ipo_ids = [r[0] for r in cur.fetchall()]
            except Exception:
                rate_ipo_ids = []

        if rate_ipo_ids:
            active_ipos = CurrentIpoName.objects.filter(id__in=rate_ipo_ids, Active=True).order_by("-id")
        elif cfg and cfg.selected_ipo_ids and len(cfg.selected_ipo_ids) > 0:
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

        # Dynamic allowed sides (BUY, SELL, or both) — auto-detect from active campaign rates when present
        rate_sides = set()
        if cfg and cfg.pricing_mode == "FIXED":
            try:
                with connection.cursor() as cur:
                    if broker_user:
                        cur.execute(
                            "SELECT DISTINCT UPPER(order_type) FROM whatsapp_campaign_rates "
                            "WHERE broker_id = %s AND active = 1 AND rate > 0 AND pool_qty > 0",
                            [broker_user.id],
                        )
                    else:
                        cur.execute(
                            "SELECT DISTINCT UPPER(order_type) FROM whatsapp_campaign_rates "
                            "WHERE active = 1 AND rate > 0 AND pool_qty > 0"
                        )
                    rate_sides = {str(r[0]).upper() for r in cur.fetchall() if r[0]}
            except Exception:
                rate_sides = set()

        if "BUY" in rate_sides and "SELL" in rate_sides:
            allowed_sides_cfg = "BOTH"
        elif rate_sides == {"SELL"}:
            allowed_sides_cfg = "SELL"
        elif rate_sides == {"BUY"}:
            allowed_sides_cfg = "BUY"
        else:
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

        # Build tier_options dynamically: only include tiers that have active rates!
        tier_options = []
        has_retail = (rk_val > 0 or rs_val > 0)
        has_shni = (sk_val > 0 or ss_val > 0)
        has_bhni = (bk_val > 0 or bs_val > 0)

        if has_retail or not is_fixed:
            tier_options.append({"id": "RETAIL", "title": "Retail"})
        if has_shni:
            tier_options.append({"id": "SHNI", "title": "sHNI"})
        if has_bhni:
            tier_options.append({"id": "BHNI", "title": "BHNI"})

        if not tier_options:
            tier_options.append({"id": "RETAIL", "title": "Retail"})

        show_tiers = (len(tier_options) > 1)

        if not category_options:
            category_options.append({"id": "RETAIL:Subject To:0", "title": "Retail - Subject To"})

        # Smart Screen Skipping & Adaptive Visibility
        is_single_side = allowed_sides_cfg in ("BUY", "SELL")
        chosen_side = allowed_sides_cfg if is_single_side else "BUY"

        valid_ipos = [x for x in ipo_list if str(x.get("id")) != "0"]
        is_single_ipo = (len(valid_ipos) == 1)

        single_ipo_id = valid_ipos[0]["id"] if valid_ipos else "0"
        single_ipo_title = valid_ipos[0]["title"] if valid_ipos else ""

        if is_single_ipo and is_single_side:
            order_context_banner = f"{single_ipo_title} • {chosen_side} Order"
        elif is_single_ipo:
            order_context_banner = single_ipo_title
        else:
            order_context_banner = "Active IPOs"

        # Show controls dynamically: hide if already constrained by broker
        show_sides = not is_single_side
        show_ipos = not is_single_ipo

        logger.info(f"WhatsApp Flow INIT: root 'START' (side={chosen_side}, show_sides={show_sides}, ipo={single_ipo_id}, show_ipos={show_ipos}, show_tiers={show_tiers})")

        gm_ctx = _build_gm_context(cfg, broker_user, single_ipo_id, chosen_side)

        return {
            "screen": "START",
            "data": {
                "order_context_banner": order_context_banner,
                "show_sides": show_sides,
                "show_ipos": show_ipos,
                "show_tiers": show_tiers,
                "default_tier": tier_options[0]["id"],
                "side": chosen_side,
                "ipo_id": single_ipo_id,
                "allowed_sides": allowed_sides,
                "ipo_list": ipo_list,
                "tier_options": tier_options,
                "category_options": category_options,
                "gm_category_options": gm_ctx["category_options"],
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

    # 4. Data Exchange (Category selection or Order submission)
    if action == "data_exchange":
        place_order_action = data.get("action")
        gm_action = data.get("gm_action")

        if gm_action in ("gm_refresh_categories", "gm_load_categories", "gm_select_categories") or (
            screen in ("START", "SELECT_CATEGORIES") and place_order_action != "place_order" and place_order_action != "select_categories" and "selected_categories" not in data
        ):
            from whatsapp.models import WhatsAppFlowConfig
            cfg = WhatsAppFlowConfig.objects.filter(id=1).first()
            broker_user, resolved_phone = resolve_broker_and_phone(flow_token, customer_phone)
            if cfg and cfg.broker_routing_mode == "selected_broker" and cfg.selected_broker:
                owner_u = cfg.selected_broker
                cfg = WhatsAppFlowConfig.objects.filter(selected_broker=owner_u).first() or cfg
            else:
                owner_u = broker_user
            chosen_ipo_id = str(data.get("ipo_id") or data.get("default_ipo_id") or "0")
            ipo_obj = CurrentIpoName.objects.filter(id=int(chosen_ipo_id)).first() if chosen_ipo_id.isdigit() else None
            ipo_title = ipo_obj.IPOName.strip() if ipo_obj else "IPO"

            explicit_side = str(data.get("side") or "").strip().upper()
            if explicit_side in ("BUY", "SELL"):
                chosen_side = explicit_side
            else:
                # Auto-detect active side(s) for this IPO from whatsapp_campaign_rates
                allowed_cfg = str(getattr(cfg, "allowed_sides", "BOTH") or "BOTH").upper()
                ipo_sides = set()
                if chosen_ipo_id.isdigit():
                    try:
                        target_b = owner_u or broker_user
                        with connection.cursor() as cur:
                            if target_b:
                                cur.execute(
                                    "SELECT DISTINCT UPPER(order_type) FROM whatsapp_campaign_rates "
                                    "WHERE broker_id = %s AND ipo_id = %s AND active = 1 AND rate > 0 AND pool_qty > 0",
                                    [target_b.id, int(chosen_ipo_id)],
                                )
                                ipo_sides = {str(r[0]).upper() for r in cur.fetchall() if r[0]}
                            else:
                                cur.execute(
                                    "SELECT DISTINCT UPPER(order_type) FROM whatsapp_campaign_rates "
                                    "WHERE ipo_id = %s AND active = 1 AND rate > 0 AND pool_qty > 0",
                                    [int(chosen_ipo_id)],
                                )
                                ipo_sides = {str(r[0]).upper() for r in cur.fetchall() if r[0]}
                    except Exception:
                        ipo_sides = set()

                if allowed_cfg in ("BUY", "SELL"):
                    ipo_sides = {s for s in ipo_sides if s == allowed_cfg} or {allowed_cfg}

                if len(ipo_sides) == 1:
                    chosen_side = next(iter(ipo_sides))
                elif len(ipo_sides) > 1 or allowed_cfg == "BOTH":
                    return {
                        "screen": "SELECT_SIDE",
                        "data": {
                            "order_context_banner": ipo_title,
                            "ipo_id": chosen_ipo_id,
                            "allowed_sides": [
                                {"id": "BUY", "title": "Buy"},
                                {"id": "SELL", "title": "Sell"},
                            ],
                        },
                    }
                else:
                    chosen_side = str(data.get("default_side") or "BUY").upper()

            chosen_bidding_day = str(data.get("bidding_day") or "").strip()
            gm_ctx = _build_gm_context(cfg, owner_u or broker_user, chosen_ipo_id, chosen_side, chosen_bidding_day or None)

            if gm_ctx["is_expired"]:
                return {
                    "screen": "COMPLETE",
                    "data": {
                        "confirmation_title": "Offer Closed",
                        "confirmation_text": f"⏳ Sorry, the bidding window for {ipo_title} ({chosen_side}) has expired.",
                    },
                }

            b_days = gm_ctx.get("bidding_day_options") or []
            if not chosen_bidding_day and len(b_days) > 1:
                return {
                    "screen": "SELECT_BIDDING_DAY",
                    "data": {
                        "order_context_banner": f"{ipo_title} • {chosen_side} Order",
                        "side": chosen_side,
                        "ipo_id": chosen_ipo_id,
                        "bidding_day_options": b_days,
                    },
                }
            if not chosen_bidding_day and len(b_days) == 1:
                chosen_bidding_day = b_days[0]["id"]

            banner = f"{ipo_title} • {chosen_side} • {chosen_bidding_day}" if chosen_bidding_day else f"{ipo_title} • {chosen_side} Order"

            selected = data.get("gm_selected_categories") or []
            if isinstance(selected, str):
                selected = [selected]
            if selected:
                selected_set = {":".join(str(x).strip().split(":")[:2]) for x in selected}
            else:
                selected_set = set(gm_ctx["cat_map"].keys())

            if not selected_set:
                return {
                    "screen": "COMPLETE",
                    "data": {
                        "confirmation_title": "No Active Rates",
                        "confirmation_text": f"⚠️ No active categories are currently available for {ipo_title} ({chosen_side}).",
                    },
                }

            call_strikes = gm_ctx.get("call_strike_options") or []
            put_strikes = gm_ctx.get("put_strike_options") or []
            show_call_vis = "OPTIONS:CALL" in selected_set
            show_put_vis = "OPTIONS:PUT" in selected_set

            resp_data = {
                "order_context_banner": banner,
                "side": chosen_side,
                "ipo_id": chosen_ipo_id,
                "bidding_day": chosen_bidding_day,
                "show_call_strike_dd": show_call_vis and len(call_strikes) > 0,
                "show_call_strike_input": show_call_vis and len(call_strikes) == 0,
                "call_strike_options": call_strikes if call_strikes else [{"id": "0", "title": "Custom"}],
                "show_put_strike_dd": show_put_vis and len(put_strikes) > 0,
                "show_put_strike_input": show_put_vis and len(put_strikes) == 0,
                "put_strike_options": put_strikes if put_strikes else [{"id": "0", "title": "Custom"}],
            }
            all_shorts = [
                ("RETAIL:Kostak", "rk", "Retail Kostak"),
                ("RETAIL:Subject To", "rs", "Retail Subj To"),
                ("SHNI:Kostak", "sk", "sHNI Kostak"),
                ("SHNI:Subject To", "ss", "sHNI Subj To"),
                ("BHNI:Kostak", "bk", "BHNI Kostak"),
                ("BHNI:Subject To", "bs", "BHNI Subj To"),
                ("PREMIUM:Premium", "prem", "Premium"),
                ("OPTIONS:CALL", "call", "Call Option"),
                ("OPTIONS:PUT", "put", "Put Option"),
            ]
            for code, short, default_title in all_shorts:
                vis = code in selected_set
                meta = gm_ctx["cat_map"].get(code, {})
                is_fixed_r = bool(meta.get("is_fixed_rate"))
                r_val = float(meta.get("rate") or 0)
                max_b = float(meta.get("max_bid") or 0)
                quota = float(meta.get("quota") or 0)
                admin_rmk = str(meta.get("admin_remark") or "").strip()

                lbl = meta.get("full_label") or (f"{default_title} (₹{r_val:,.0f})" if (is_fixed_r and r_val > 0) else default_title)
                helper_parts = []
                if admin_rmk:
                    helper_parts.append(admin_rmk)
                if max_b > 0:
                    helper_parts.append(f"Max {int(max_b)} lots")
                if quota > 0:
                    helper_parts.append(f"Avail: {int(quota)}")
                helper = (" • ".join(helper_parts) if helper_parts else "Leave blank if not ordering")[:80]

                resp_data[f"show_{short}"] = vis
                resp_data[f"show_{short}_rate"] = vis and (not is_fixed_r)
                resp_data[f"{short}_label"] = lbl
                resp_data[f"{short}_helper"] = helper

            return {"screen": "ENTER_BIDS", "data": resp_data}

        if place_order_action == "select_categories" or (screen == "START" and "selected_categories" in data):
            from whatsapp.models import WhatsAppFlowConfig
            cfg = WhatsAppFlowConfig.objects.filter(id=1).first()
            is_fixed = bool(cfg and cfg.pricing_mode == "FIXED")
            is_rate_editable = not is_fixed
            fixed_rates = cfg.fixed_rates if (cfg and isinstance(cfg.fixed_rates, dict)) else {}

            chosen_ipo_id = str(data.get("ipo_id") or data.get("default_ipo_id") or "0")
            ipo_obj = CurrentIpoName.objects.filter(id=int(chosen_ipo_id)).first() if chosen_ipo_id.isdigit() else None
            ipo_title = ipo_obj.IPOName.strip() if ipo_obj else "IPO"

            explicit_side = str(data.get("side") or "").strip().upper()
            if explicit_side in ("BUY", "SELL"):
                chosen_side = explicit_side
            else:
                # Auto-detect active side(s) for this IPO from whatsapp_campaign_rates
                allowed_cfg = str(getattr(cfg, "allowed_sides", "BOTH") or "BOTH").upper()
                ipo_sides = set()
                if chosen_ipo_id.isdigit():
                    try:
                        target_b = owner_u or broker_user
                        with connection.cursor() as cur:
                            if target_b:
                                cur.execute(
                                    "SELECT DISTINCT UPPER(order_type) FROM whatsapp_campaign_rates "
                                    "WHERE broker_id = %s AND ipo_id = %s AND active = 1 AND rate > 0 AND pool_qty > 0",
                                    [target_b.id, int(chosen_ipo_id)],
                                )
                                ipo_sides = {str(r[0]).upper() for r in cur.fetchall() if r[0]}
                            else:
                                cur.execute(
                                    "SELECT DISTINCT UPPER(order_type) FROM whatsapp_campaign_rates "
                                    "WHERE ipo_id = %s AND active = 1 AND rate > 0 AND pool_qty > 0",
                                    [int(chosen_ipo_id)],
                                )
                                ipo_sides = {str(r[0]).upper() for r in cur.fetchall() if r[0]}
                    except Exception:
                        ipo_sides = set()

                if allowed_cfg in ("BUY", "SELL"):
                    ipo_sides = {s for s in ipo_sides if s == allowed_cfg} or {allowed_cfg}

                if len(ipo_sides) == 1:
                    chosen_side = next(iter(ipo_sides))
                elif len(ipo_sides) > 1 or allowed_cfg == "BOTH":
                    return {
                        "screen": "SELECT_SIDE",
                        "data": {
                            "order_context_banner": ipo_title,
                            "ipo_id": chosen_ipo_id,
                            "allowed_sides": [
                                {"id": "BUY", "title": "Buy"},
                                {"id": "SELL", "title": "Sell"},
                            ],
                        },
                    }
                else:
                    chosen_side = str(data.get("default_side") or "BUY").upper()

            banner = f"{ipo_title} • {chosen_side} Order"

            selected = data.get("selected_categories") or []
            if isinstance(selected, str):
                selected = [selected]
            selected_prefixes = {":".join(str(item).split(":")[:2]).upper() for item in selected}

            def _cat_state(seg_cat_key: str, rate_key: str, display_name: str):
                visible = seg_cat_key in selected_prefixes
                r_val = float(fixed_rates.get(rate_key) or 0)
                lbl = f"{display_name} (₹{r_val:,.0f})" if (is_fixed and r_val > 0) else display_name
                return visible, (visible and is_rate_editable), lbl

            show_rk, show_rk_rate, rk_label = _cat_state("RETAIL:KOSTAK", "retail_kostak", "Retail - Kostak")
            show_rs, show_rs_rate, rs_label = _cat_state("RETAIL:SUBJECT TO", "retail_subject_to", "Retail - Subject To")
            show_sk, show_sk_rate, sk_label = _cat_state("SHNI:KOSTAK", "shni_kostak", "sHNI - Kostak")
            show_ss, show_ss_rate, ss_label = _cat_state("SHNI:SUBJECT TO", "shni_subject_to", "sHNI - Subject To")
            show_bk, show_bk_rate, bk_label = _cat_state("BHNI:KOSTAK", "bhni_kostak", "BHNI - Kostak")
            show_bs, show_bs_rate, bs_label = _cat_state("BHNI:SUBJECT TO", "bhni_subject_to", "BHNI - Subject To")

            return {
                "screen": "ENTER_BIDS",
                "data": {
                    "order_context_banner": banner,
                    "side": chosen_side,
                    "ipo_id": chosen_ipo_id,
                    "show_rk": show_rk, "show_rk_rate": show_rk_rate, "rk_label": rk_label,
                    "show_rs": show_rs, "show_rs_rate": show_rs_rate, "rs_label": rs_label,
                    "show_sk": show_sk, "show_sk_rate": show_sk_rate, "sk_label": sk_label,
                    "show_ss": show_ss, "show_ss_rate": show_ss_rate, "ss_label": ss_label,
                    "show_bk": show_bk, "show_bk_rate": show_bk_rate, "bk_label": bk_label,
                    "show_bs": show_bs, "show_bs_rate": show_bs_rate, "bs_label": bs_label,
                },
            }

        if (
            place_order_action in ("place_order", "place_options_order")
            or gm_action in ("gm_place_order", "gm_confirm_partial")
            or screen in ("ORDER_MATRIX", "ENTER_BIDS", "CONFIRM_PARTIAL", "CONFIRM")
            or "kostak_qty" in data
            or "subject_qty" in data
            or "bid_category" in data
            or any(k in data for k in ("premium_qty", "call_qty", "put_qty"))
            or (screen == "START" and ("tier" in data or "remark" in data or "default_tier" in data))
        ):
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
        ipo_id = data.get("ipo_id") or data.get("default_ipo_id")
        if not ipo_id or str(ipo_id) in ("0", "null", "None", ""):
            from whatsapp.models import WhatsAppFlowConfig
            cfg_temp = WhatsAppFlowConfig.objects.filter(id=1).first()
            if cfg_temp and cfg_temp.selected_ipo_ids:
                fallback_ipo = CurrentIpoName.objects.filter(id__in=cfg_temp.selected_ipo_ids, Active=True).first()
                if fallback_ipo:
                    ipo_id = str(fallback_ipo.id)
            if not ipo_id or str(ipo_id) in ("0", "null", "None", ""):
                fallback_ipo = CurrentIpoName.objects.filter(Active=True).order_by("-id").first()
                if fallback_ipo:
                    ipo_id = str(fallback_ipo.id)

        if not ipo_id or str(ipo_id) in ("0", "null", "None", ""):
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

        # Resolve broker and customer phone strictly according to Admin config
        from whatsapp.models import WhatsAppFlowConfig
        cfg = WhatsAppFlowConfig.objects.filter(id=1).first()
        broker_user, resolved_phone = resolve_broker_and_phone(flow_token, customer_phone)
        if cfg and cfg.broker_routing_mode == "selected_broker" and cfg.selected_broker:
            owner_user = cfg.selected_broker
        else:
            owner_user = broker_user or (ipo and ipo.user) or (cfg and cfg.selected_broker) or get_default_user()
        if owner_user:
            cfg = WhatsAppFlowConfig.objects.filter(selected_broker=owner_user).first() or cfg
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
        raw_side = (data.get("side") or data.get("default_side") or "BUY").upper()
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

        chosen_bidding_day = str(data.get("bidding_day") or "").strip()
        bids_to_create = []
        invalid_qty_errors = []
        unavailable_bid_reasons = []
        gm_ctx_check = _build_gm_context(cfg, owner_user, str(ipo.id), side, chosen_bidding_day or None)

        _seg_key_map = {
            ("RETAIL", "Kostak"): "retail_kostak",
            ("RETAIL", "Subject To"): "retail_subject_to",
            ("SHNI", "Kostak"): "shni_kostak",
            ("SHNI", "Subject To"): "shni_subject_to",
            ("BHNI", "Kostak"): "bhni_kostak",
            ("BHNI", "Subject To"): "bhni_subject_to",
        }

        def _get_server_rate(seg_u, cat_s):
            gm_meta = gm_ctx_check["cat_map"].get(f"{seg_u}:{cat_s}")
            if gm_meta and float(gm_meta.get("rate") or 0) > 0:
                return float(gm_meta["rate"])
            fk = _seg_key_map.get((seg_u, cat_s))
            if fk and float(fixed_rates.get(fk) or 0) > 0:
                return float(fixed_rates[fk])
            return 0.0

        def _validate_lot_qty(raw_val, label):
            if raw_val in (None, ""):
                return 0.0
            try:
                q_num = float(raw_val)
            except (ValueError, TypeError):
                invalid_qty_errors.append(f"• {label}: invalid quantity '{raw_val}'")
                return 0.0
            if q_num < 0:
                invalid_qty_errors.append(f"• {label}: negative quantity ({q_num:g}) is not allowed")
                return 0.0
            if q_num > 0 and not q_num.is_integer():
                invalid_qty_errors.append(f"• {label}: fractional quantity ({q_num:g}) is not allowed; enter whole lots")
                return 0.0
            return q_num

        is_partial_confirmed = (data.get("gm_action") == "gm_confirm_partial" or "valid_bids_json" in data)
        if is_partial_confirmed and data.get("valid_bids_json"):
            import json as _json
            try:
                parsed_valid = _json.loads(str(data.get("valid_bids_json")))
                if isinstance(parsed_valid, list):
                    for b in parsed_valid:
                        if not isinstance(b, dict):
                            continue
                        b_seg = str(b.get("segment") or "").upper()
                        b_cat = str(b.get("category") or "")
                        b_qty = _validate_lot_qty(b.get("quantity"), f"{b_seg} {b_cat}")
                        b_rate = float(b.get("rate") or 0)
                        if is_fixed_mode:
                            srv_r = _get_server_rate(b_seg, b_cat)
                            if srv_r > 0:
                                b_rate = srv_r
                        if b_qty > 0 and b_rate > 0:
                            bids_to_create.append({
                                "segment": b_seg,
                                "category": b_cat,
                                "quantity": int(b_qty),
                                "rate": b_rate,
                                "strike_price": b.get("strike_price"),
                            })
            except Exception:
                bids_to_create = []

        # 1. Check Dual-Entry Kostak & Subject To (Tier + kostak_qty + subject_qty)
        if not bids_to_create:
            tier_val = str(data.get("tier") or data.get("default_tier") or "RETAIL").upper()
            kostak_q = _validate_lot_qty(data.get("kostak_qty"), f"{tier_val} Kostak")
            subject_q = _validate_lot_qty(data.get("subject_qty"), f"{tier_val} Subject To")
            custom_r = float(data.get("rate") or 0)

            k_rate = _get_server_rate(tier_val, "Kostak")
            s_rate = _get_server_rate(tier_val, "Subject To")

            if not is_fixed_mode and custom_r > 0:
                if k_rate <= 0:
                    k_rate = custom_r
                if s_rate <= 0:
                    s_rate = custom_r

            if kostak_q > 0 and k_rate > 0:
                bids_to_create.append({
                    "segment": tier_val,
                    "category": "Kostak",
                    "quantity": int(kostak_q),
                    "rate": k_rate,
                    "strike_price": None
                })

            if subject_q > 0 and s_rate > 0:
                bids_to_create.append({
                    "segment": tier_val,
                    "category": "Subject To",
                    "quantity": int(subject_q),
                    "rate": s_rate,
                    "strike_price": None
                })

        # 1b. Check Premium / Call / Put Options bids
        options_specs = [
            ("PREMIUM", "Premium", "premium_qty", "premium_rate", None),
            ("OPTIONS", "CALL", "call_qty", "call_rate", "call_strike"),
            ("OPTIONS", "PUT", "put_qty", "put_rate", "put_strike"),
        ]
        missing_options_field = None
        if not is_partial_confirmed:
            for seg, cat, q_k, r_k, s_k in options_specs:
                try:
                    q_val = _validate_lot_qty(data.get(q_k), f"{seg} {cat}")
                    r_val = float(data.get(r_k) or 0)
                    s_val = str(data.get(s_k) or data.get(f"{s_k}_dd") or "").strip() if s_k else None
                    srv_opt_r = _get_server_rate(seg, cat)
                    if is_fixed_mode and srv_opt_r > 0:
                        r_val = srv_opt_r
                    elif r_val <= 0 and srv_opt_r > 0:
                        r_val = srv_opt_r
                    if q_val > 0:
                        if r_val <= 0:
                            missing_options_field = f"{cat} Rate"
                            break
                        if s_k and not s_val:
                            missing_options_field = f"{cat} Strike Price"
                            break
                        bids_to_create.append({
                            "segment": seg,
                            "category": cat,
                            "quantity": int(q_val),
                            "rate": r_val,
                            "strike_price": s_val,
                        })
                except (ValueError, TypeError):
                    pass

        if missing_options_field:
            return {
                "screen": "COMPLETE",
                "data": {
                    "confirmation_title": "Incomplete Options Bid",
                    "confirmation_text": f"⚠️ Please enter a valid {missing_options_field} for your order."
                }
            }

        # 2. Check Category Dropdown selection (Clean single-choice bidding fallback)
        bid_cat_raw = data.get("bid_category")
        missing_open_rate = False
        if not bids_to_create and bid_cat_raw and ":" in str(bid_cat_raw):
            try:
                parts = str(bid_cat_raw).split(":")
                seg = parts[0].upper()
                cat = parts[1]

                # In FIXED mode, always look up authoritative rate from server-side fixed_rates
                seg_key_map = {
                    ("RETAIL", "Kostak"): "retail_kostak",
                    ("RETAIL", "Subject To"): "retail_subject_to",
                    ("SHNI", "Kostak"): "shni_kostak",
                    ("SHNI", "Subject To"): "shni_subject_to",
                    ("BHNI", "Kostak"): "bhni_kostak",
                    ("BHNI", "Subject To"): "bhni_subject_to",
                }
                server_rate_key = seg_key_map.get((seg, cat))
                server_fixed_r = float(fixed_rates.get(server_rate_key) or 0) if server_rate_key else 0.0
                if server_fixed_r <= 0 and len(parts) > 2 and parts[2]:
                    server_fixed_r = float(parts[2])

                q_val = _validate_lot_qty(data.get("quantity"), f"{seg} {cat}")
                r_val = float(data.get("rate") or 0)
                if is_fixed_mode:
                    r_val = _get_server_rate(seg, cat) or server_fixed_r
                elif r_val <= 0:
                    if server_fixed_r > 0:
                        r_val = server_fixed_r
                    elif q_val > 0:
                        missing_open_rate = True

                if q_val > 0 and r_val > 0:
                    bids_to_create.append({
                        "segment": seg,
                        "category": cat,
                        "quantity": int(q_val),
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
                    q_val = _validate_lot_qty(data.get(q_field), f"{seg} {cat}")
                    r_val = float(data.get(r_field) or 0)
                    srv_r = _get_server_rate(seg, cat)
                    # In FIXED mode, always enforce authoritative server rate; in OPEN mode, fallback only if <= 0
                    if is_fixed_mode and srv_r > 0:
                        r_val = srv_r
                    elif r_val <= 0 and srv_r > 0:
                        r_val = srv_r

                    if q_val > 0 and r_val > 0:
                        bids_to_create.append({
                            "segment": seg,
                            "category": cat,
                            "quantity": int(q_val),
                            "rate": r_val,
                            "strike_price": None
                        })
                    elif q_val > 0 and is_fixed_mode:
                        unavailable_bid_reasons.append(f"• {seg} {cat}: {int(q_val)} requested (sold out / no longer active)")
                except (ValueError, TypeError):
                    pass

        # Legacy fallback if no matrix fields were provided
        if not bids_to_create:
            try:
                l_seg = (data.get("segment") or "RETAIL").upper()
                l_cat = data.get("category") or "Kostak"
                q_val = _validate_lot_qty(data.get("quantity"), f"{l_seg} {l_cat}")
                r_val = float(data.get("rate") or 0)
                if is_fixed_mode:
                    srv_r = _get_server_rate(l_seg, l_cat)
                    if srv_r > 0:
                        r_val = srv_r
                if q_val > 0 and r_val > 0:
                    bids_to_create.append({
                        "segment": l_seg,
                        "category": l_cat,
                        "quantity": int(q_val),
                        "rate": r_val,
                        "strike_price": data.get("strike_price")
                    })
            except (ValueError, TypeError):
                pass

        if invalid_qty_errors:
            return {
                "screen": "COMPLETE",
                "data": {
                    "confirmation_title": "Invalid Quantity",
                    "confirmation_text": "⚠️ Please enter valid whole-number lot quantities (1 or more):\n\n" + "\n".join(invalid_qty_errors)
                }
            }

        if not bids_to_create:
            if missing_open_rate:
                return {
                    "screen": "COMPLETE",
                    "data": {
                        "confirmation_title": "Rate Required",
                        "confirmation_text": "⚠️ Please enter your bidding rate per lot. Open-pricing orders require both quantity and rate."
                    }
                }
            return {
                "screen": "COMPLETE",
                "data": {
                    "confirmation_title": "No Bids Entered",
                    "confirmation_text": "⚠️ You did not enter any lot quantities. No order was placed. Please open the order form again and enter your lots."
                }
            }

        # 3. Validate ALL bids together (collect all errors + support CONFIRM_PARTIAL)
        if gm_ctx_check.get("is_expired"):
            return {
                "screen": "COMPLETE",
                "data": {
                    "confirmation_title": "Offer Closed",
                    "confirmation_text": f"⏳ Sorry, the bidding window for {ipo.IPOName} ({side}) has expired."
                }
            }

        from django.db import connection
        valid_bids = []
        rejected_reasons = list(unavailable_bid_reasons)

        # Query current live pool_qty per category for validation
        live_pools = {}
        try:
            with connection.cursor() as cur:
                if chosen_bidding_day:
                    cur.execute(
                        "SELECT order_category, investor_type, strike_price, pool_qty "
                        "FROM whatsapp_campaign_rates "
                        "WHERE broker_id = %s AND ipo_id = %s AND order_type = %s AND COALESCE(remark, '') = %s AND active = 1",
                        [owner_user.id, ipo.id, side, chosen_bidding_day],
                    )
                else:
                    cur.execute(
                        "SELECT order_category, investor_type, strike_price, pool_qty "
                        "FROM whatsapp_campaign_rates "
                        "WHERE broker_id = %s AND ipo_id = %s AND order_type = %s AND active = 1",
                        [owner_user.id, ipo.id, side],
                    )
                for o_cat, inv_t, st_p, p_qty in cur.fetchall():
                    st_key = "" if str(st_p or "").strip().lower() in ("", "premium") else str(st_p).strip()
                    live_pools[(str(inv_t).upper(), str(o_cat), st_key)] = float(p_qty or 0)
        except Exception:
            pass

        for bid in bids_to_create:
            cat_code = f"{bid['segment']}:{bid['category']}"
            cat_meta = gm_ctx_check["cat_map"].get(cat_code)
            label = cat_meta["title"] if cat_meta else f"{bid['segment']} {bid['category']}"
            qty_req = float(bid["quantity"])

            if qty_req > 5000:
                rejected_reasons.append(f"• {label}: {int(qty_req)} requested (max 5,000 lots)")
                continue

            max_b = float(cat_meta.get("max_bid", 0)) if cat_meta else 0.0
            strike_key = str(bid.get("strike_price") or "")
            pool_avail = live_pools.get(
                (str(bid["segment"]).upper(), str(bid["category"]), strike_key),
                live_pools.get((str(bid["segment"]).upper(), str(bid["category"]), ""), 0.0)
            )

            # Check effective limits (report exact remaining pool / max bid)
            if pool_avail > 0 and qty_req > pool_avail:
                if max_b > 0 and max_b < pool_avail:
                    rejected_reasons.append(f"• {label}: {int(qty_req)} requested (max {int(max_b)} per order, {int(pool_avail)} remaining)")
                else:
                    rejected_reasons.append(f"• {label}: {int(qty_req)} requested (only {int(pool_avail)} remaining)")
                continue

            if max_b > 0 and qty_req > max_b:
                rejected_reasons.append(f"• {label}: {int(qty_req)} requested (max {int(max_b)} per order)")
                continue

            valid_bids.append(bid)

        if not valid_bids:
            return {
                "screen": "COMPLETE",
                "data": {
                    "confirmation_title": "Order Could Not Be Placed",
                    "confirmation_text": "⚠️ No orders could be placed due to the following limits:\n\n" + "\n".join(rejected_reasons)
                }
            }

        if rejected_reasons and not is_partial_confirmed:
            import json as _json
            valid_lines = [
                f"• {b['segment']} {b['category']}: {int(b['quantity'])} @ ₹{b['rate']}"
                for b in valid_bids
            ]
            return {
                "screen": "CONFIRM_PARTIAL",
                "data": {
                    "order_context_banner": f"{ipo.IPOName} • {side} Order",
                    "valid_summary": "\n".join(valid_lines),
                    "rejected_summary": "\n".join(rejected_reasons),
                    "valid_bids_json": _json.dumps(valid_bids),
                    "side": side,
                    "ipo_id": str(ipo.id),
                    "remark": clean_remark,
                }
            }

        bids_to_create = valid_bids

        # 4. Double-Submission / Idempotency protection (within 10 seconds, midnight-safe)
        first_bid = bids_to_create[0]
        recent_dt = now - timezone.timedelta(seconds=10)
        dup_qs = Order.objects.filter(
            user=owner_user,
            OrderGroup=group,
            OrderIPOName=ipo,
            OrderType=side,
            OrderCategory=first_bid["category"],
            InvestorType=first_bid["segment"],
            Quantity=first_bid["quantity"],
            Rate=first_bid["rate"],
        )
        if recent_dt.date() == order_date:
            recent_dup = dup_qs.filter(OrderDate=order_date, OrderTime__gte=recent_dt.time()).first()
        else:
            from django.db.models import Q
            recent_dup = dup_qs.filter(
                Q(OrderDate=order_date, OrderTime__gte=timezone.datetime.min.time()) |
                Q(OrderDate=recent_dt.date(), OrderTime__gte=recent_dt.time())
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

        # 5. Atomic Quota Check + Order & OrderDetail creation
        from django.db import transaction
        from django.db.models import Sum
        created_orders = []
        pre_open_price = getattr(ipo, "PreOpenPrice", 0) or 0

        total_cap_val = fixed_rates.get("total_lots") if not is_fixed_mode else None
        total_cap = None
        if total_cap_val is not None and str(total_cap_val).strip() != "":
            try:
                parsed_cap = float(total_cap_val)
                if parsed_cap > 0:
                    total_cap = parsed_cap
            except (ValueError, TypeError):
                total_cap = None

        with transaction.atomic():
            # 5a. Per-Category Pool Quota Check & Atomic Decrement (whatsapp_campaign_rates)
            from django.db import connection
            pool_updates = []
            try:
                with connection.cursor() as cur:
                    for bid in bids_to_create:
                        strike_val = str(bid.get("strike_price") or "").strip()
                        rate_row = None
                        if strike_val:
                            cur.execute(
                                "SELECT id, pool_qty FROM whatsapp_campaign_rates "
                                "WHERE broker_id = %s AND ipo_id = %s AND order_type = %s "
                                "AND order_category = %s AND investor_type = %s AND strike_price = %s AND active = 1 "
                                "ORDER BY id DESC LIMIT 1 FOR UPDATE",
                                [owner_user.id, ipo.id, side, bid["category"], bid["segment"], strike_val],
                            )
                            rate_row = cur.fetchone()
                        if not rate_row:
                            if chosen_bidding_day:
                                cur.execute(
                                    "SELECT id, pool_qty FROM whatsapp_campaign_rates "
                                    "WHERE broker_id = %s AND ipo_id = %s AND order_type = %s "
                                    "AND order_category = %s AND investor_type = %s AND COALESCE(remark, '') = %s AND active = 1 "
                                    "ORDER BY id DESC LIMIT 1 FOR UPDATE",
                                    [owner_user.id, ipo.id, side, bid["category"], bid["segment"], chosen_bidding_day],
                                )
                                rate_row = cur.fetchone()
                            if not rate_row:
                                cur.execute(
                                    "SELECT id, pool_qty FROM whatsapp_campaign_rates "
                                    "WHERE broker_id = %s AND ipo_id = %s AND order_type = %s "
                                    "AND order_category = %s AND investor_type = %s AND active = 1 "
                                    "ORDER BY id DESC LIMIT 1 FOR UPDATE",
                                    [owner_user.id, ipo.id, side, bid["category"], bid["segment"]],
                                )
                                rate_row = cur.fetchone()
                        if rate_row:
                            rate_row_id, current_pool = rate_row[0], float(rate_row[1] or 0)
                            if current_pool > 0:
                                if bid["quantity"] > current_pool:
                                    return {
                                        "screen": "COMPLETE",
                                        "data": {
                                            "confirmation_title": "Quantity Exceeded",
                                            "confirmation_text": f"⚠️ Sorry, only {int(current_pool)} lot(s) remain available for {bid['segment']} {bid['category']}. Your order for {int(bid['quantity'])} lots could not be placed."
                                        }
                                    }
                                new_pool = max(0.0, current_pool - float(bid["quantity"]))
                                new_active = 1 if new_pool > 0 else 0
                                pool_updates.append((new_pool, new_active, rate_row_id))

                    for new_pool, new_active, rate_row_id in pool_updates:
                        cur.execute(
                            "UPDATE whatsapp_campaign_rates SET pool_qty = %s, active = %s WHERE id = %s",
                            [new_pool, new_active, rate_row_id],
                        )
            except Exception as pool_err:
                logger.debug(f"Campaign pool_qty check skipped: {pool_err}")

            if total_cap is not None:
                # Lock IPO row to serialize concurrent quota checks
                CurrentIpoName.objects.select_for_update().get(id=ipo.id)
                sold_agg = Order.objects.filter(
                    OrderIPOName=ipo,
                    OrderType=side,
                    OrderDate=order_date,
                    Active=True
                ).aggregate(total=Sum("Quantity"))
                sold_lots = float(sold_agg["total"] or 0)
                remaining_lots = max(0.0, total_cap - sold_lots)
                total_requested_lots = sum(b["quantity"] for b in bids_to_create)

                if remaining_lots <= 0:
                    return {
                        "screen": "COMPLETE",
                        "data": {
                            "confirmation_title": "Campaign Sold Out",
                            "confirmation_text": f"🔴 Sorry, all {int(total_cap)} lots for {ipo.IPOName} have already been allocated."
                        }
                    }

                if total_requested_lots > remaining_lots:
                    return {
                        "screen": "COMPLETE",
                        "data": {
                            "confirmation_title": "Quantity Exceeded",
                            "confirmation_text": f"⚠️ Sorry, only {int(remaining_lots)} lot(s) remain available for this campaign. Your order for {int(total_requested_lots)} lots could not be placed. Please submit again with a quantity of {int(remaining_lots)} or fewer."
                        }
                    }

            for bid in bids_to_create:
                bid_method = str(bid["strike_price"]) if bid.get("strike_price") else None
                if bid_method is None and bid["category"] == "Subject To":
                    # Respect Admin's Prem? tick from whatsapp_campaign_rates if present
                    try:
                        with connection.cursor() as cur_m:
                            cur_m.execute(
                                "SELECT strike_price FROM whatsapp_campaign_rates "
                                "WHERE broker_id = %s AND ipo_id = %s AND order_type = %s "
                                "AND order_category = %s AND investor_type = %s "
                                "ORDER BY id DESC LIMIT 1",
                                [owner_user.id, ipo.id, side, bid["category"], bid["segment"]],
                            )
                            m_row = cur_m.fetchone()
                            if m_row is not None:
                                bid_method = str(m_row[0]).strip() if m_row[0] else None
                            else:
                                bid_method = "Premium"
                    except Exception:
                        bid_method = "Premium"

                cat_code_b = f"{bid['segment']}:{bid['category']}"
                admin_rmk_b = str((gm_ctx_check["cat_map"].get(cat_code_b) or {}).get("admin_remark") or "").strip()
                if admin_rmk_b and clean_remark:
                    combined_rmk_text = f"{admin_rmk_b} - {clean_remark}"
                elif admin_rmk_b:
                    combined_rmk_text = admin_rmk_b
                else:
                    combined_rmk_text = clean_remark
                bid_remark_dict = {"source": "whatsapp_flow"}
                if combined_rmk_text:
                    bid_remark_dict["text"] = combined_rmk_text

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
                    Method=bid_method,
                    Active=True,
                    remark=bid_remark_dict,
                )

                qty_int = int(bid["quantity"])
                if qty_int > 0 and bid["segment"] not in ("PREMIUM", "OPTIONS"):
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

        # Build clean itemized bill summary
        bids_summary_lines = []
        total_qty = 0
        total_amount = 0.0
        for o in created_orders:
            q_int = int(o.Quantity)
            r_num = float(o.Rate)
            line_amt = q_int * r_num
            total_qty += q_int
            total_amount += line_amt
            is_prem_subj = (o.OrderCategory == "Subject To" and str(o.Method or "").lower() == "premium")
            tag = " (Premium)" if is_prem_subj else ""
            bids_summary_lines.append(
                f"• #{o.id} | {o.InvestorType} {o.OrderCategory}{tag}: {q_int} × ₹{r_num:g} = ₹{line_amt:,.0f}"
            )
        bids_summary_text = "\n".join(bids_summary_lines)

        # Collect WebSocket notifications (dispatched on FastAPI's main event loop by webhook.py)
        ws_events = [
            {
                "event": "NEW_FLOW_ORDER",
                "broker_id": owner_user.id,
                "payload": {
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
                },
            }
            for o in created_orders
        ]

        # Send WhatsApp Confirmation & Status Image asynchronously in background
        target_phone = resolved_phone or getattr(group, "MobileNo", "")

        if target_phone:
            clean_phone = "".join(filter(str.isdigit, target_phone))
            if len(clean_phone) == 10:
                clean_phone = "91" + clean_phone

            if len(clean_phone) >= 11:
                import threading

                def async_send_notifications(phone, order_list, order_side, ipo_obj, group_obj, o_date, o_time, rmk, summary_str, tot_q, tot_amt):
                    try:
                        from .client import send_text_message
                        wa_message = (
                            f"🧾 *IPO Utility — Order Bill*\n\n"
                            f"*IPO:* {ipo_obj.IPOName} • *{order_side}*\n"
                            f"*Customer:* {group_obj.GroupName}\n"
                            f"*Date:* {o_date.strftime('%d-%m-%Y')} {o_time.strftime('%I:%M %p')}\n\n"
                            f"*Items:*\n{summary_str}\n\n"
                            f"*Total Qty:* {tot_q}\n"
                            f"*Total Amount:* ₹{tot_amt:,.0f}"
                        )
                        if rmk:
                            wa_message += f"\n*Remark:* {rmk}"

                        wa_res = send_text_message(phone, wa_message, broker_id=owner_user.id)
                        logger.info(f"WhatsApp order bill sent to {phone}: HTTP {wa_res.status_code}")

                        # Also send status summary image
                        try:
                            from .client import upload_media, send_image_message
                            from .services import build_order_summary_context, generate_order_summary_image

                            orders = Order.objects.filter(OrderGroup=group_obj, OrderIPOName=ipo_obj, Active=True)
                            img_context = build_order_summary_context(group=group_obj, orders=orders, ipo=ipo_obj)
                            img_buf = generate_order_summary_image(img_context)

                            if img_buf:
                                upload_res = upload_media(img_buf, mime_type="image/jpeg", filename="status_report.jpg", broker_id=owner_user.id)
                                if upload_res.ok:
                                    media_id = upload_res.json().get('id')
                                    send_image_message(phone, media_id=media_id, caption=f"{ipo_obj.IPOName} Status - {group_obj.GroupName}", broker_id=owner_user.id)
                                    logger.info(f"WhatsApp order status image sent to {phone}")
                                else:
                                    logger.error(f"Failed to upload status image to WhatsApp: {upload_res.text}")
                        except Exception as img_err:
                            logger.error(f"Error generating/sending order status image to {phone}: {img_err}")

                    except Exception as send_err:
                        logger.error(f"Error sending WhatsApp confirmation to {phone}: {send_err}")

                threading.Thread(
                    target=async_send_notifications,
                    args=(clean_phone, created_orders, side, ipo, group, order_date, order_time, clean_remark, bids_summary_text, total_qty, total_amount),
                    daemon=True
                ).start()

        subtitle_str = f"{ipo.IPOName} • {side} Order" + (f" • {chosen_bidding_day}" if chosen_bidding_day else "")
        totals_str = f"Total Qty: {total_qty}  |  Total: ₹{total_amount:,.0f}"
        footer_str = "An order bill has been sent to your WhatsApp chat."

        line_items = []
        for o in created_orders:
            q_int = int(o.Quantity)
            r_num = float(o.Rate)
            line_amt = q_int * r_num
            is_prem_subj = (o.OrderCategory == "Subject To" and str(o.Method or "").lower() == "premium")
            tag = " (Premium)" if is_prem_subj else ""
            prefix = f"#{o.id} •" if len(created_orders) == 1 else f"• #{o.id} |"
            line_items.append(f"{prefix} {o.InvestorType} {o.OrderCategory}{tag}: {q_int} × ₹{r_num:g} = ₹{line_amt:,.0f}")

        complete_data = {
            "confirmation_title": "Order Placed Successfully",
            "confirmation_subtitle": subtitle_str,
            "confirmation_text": line_items[0] if line_items else "",
            "confirmation_totals": totals_str,
            "confirmation_footer": footer_str,
        }
        for idx in range(2, 7):
            if idx - 1 < len(line_items):
                if idx == 6 and len(line_items) > 6:
                    complete_data["confirmation_line_6"] = " | ".join(line_items[5:])
                else:
                    complete_data[f"confirmation_line_{idx}"] = line_items[idx - 1]

        return {
            "screen": "COMPLETE",
            "data": complete_data,
            "_ws_events": ws_events,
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

