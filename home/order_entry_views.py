"""
BUY and SELL order entry: one view for both pages (templates/buy_sell.html).

The nine rows of the form (Kostak and Subject To for Retail / SHNI / BHNI, Premium, Call, Put) are defined once in
ROWS. The page, the browser checks and the checks here all read that list.

One POST = one database transaction: if any row is refused (a limit, a failed save) nothing is saved, so the form
can be corrected and sent again without placing the earlier rows twice.
"""
import json
import re
from datetime import datetime
from urllib.parse import unquote

from django.contrib import messages
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import render

from home.models import CurrentIpoName, CustomUser, GroupDetail, Order, OrderDetail

MAX_QUANTITY = 100000          # per row; an order of 10 million would create 10 million application rows
MAX_PREMIUM_QUANTITY = 10000000  # 1 Cr max for Premium (creates no OrderDetail rows)

SIDES = {"BUY": "Buy", "SELL": "Sell"}


def _row(key, category, investor, label, qty, rate, strike=None, premium_box=None, suffix=""):
    return {"key": key, "category": category, "investor": investor, "label": label, "qty": qty, "rate": rate,
            "strike": strike, "premium_box": premium_box, "suffix": suffix,
            "tier_name": {"RETAIL": "Retail", "SHNI": "SHNI", "BHNI": "BHNI"}.get(investor, label),
            # Kostak / Subject To orders get one application (OrderDetail) per unit; Premium / Call / Put get none
            "applications": category in ("Kostak", "Subject To"),
            "max_quantity": MAX_PREMIUM_QUANTITY if category == "Premium" else MAX_QUANTITY}


ROWS = [
    _row("kostak_retail", "Kostak", "RETAIL", "Retail Kostak", "KostakQTY", "KostakRate"),
    _row("kostak_shni", "Kostak", "SHNI", "SHNI Kostak", "KostakQTYSHNI", "KostakRateSHNI"),
    _row("kostak_bhni", "Kostak", "BHNI", "BHNI Kostak", "KostakQTYBHNI", "KostakRateBHNI"),
    _row("subject_retail", "Subject To", "RETAIL", "Retail Subject To", "SubjectToQTY", "SubjectToRate",
         premium_box="subjectToIsPremiumRetail", suffix="Retail"),
    _row("subject_shni", "Subject To", "SHNI", "SHNI Subject To", "SubjectToQTYSHNI", "SubjectToRateSHNI",
         premium_box="subjectToIsPremiumSHNI", suffix="SHNI"),
    _row("subject_bhni", "Subject To", "BHNI", "BHNI Subject To", "SubjectToQTYBHNI", "SubjectToRateBHNI",
         premium_box="subjectToIsPremiumBHNI", suffix="BHNI"),
    _row("premium", "Premium", "PREMIUM", "Premium", "PremiumQTY", "PremiumRate"),
    _row("call", "CALL", "OPTIONS", "Call", "CallQTY", "CallRate", strike="CallStrikePrice"),
    _row("put", "PUT", "OPTIONS", "Put", "PutQTY", "PutRate", strike="PutStrikePrice"),
]

_RATE_RE = re.compile(r"^-?(\d+\.?\d*|\.\d+)$")
_STRIKE_RE = re.compile(r"^(\d+\.?\d*|\.\d+)$")
_WHOLE_RE = re.compile(r"^\d+$")

NOTHING_TO_PLACE = "Nothing to place. Enter a Quantity and a Rate in at least one row."


class OrderRejected(Exception):
    """A row cannot be placed (a broker limit): the whole POST is rolled back."""


def _text(post, name):
    return (post.get(name) or "").strip()


def parse_stamp(text):
    """'YYYY-MM-DD HH:MM[:SS]' (a 'T' is fine) as a datetime, or None."""
    text = (text or "").strip().replace("T", " ")
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def quantity_problem(text, max_quantity=MAX_QUANTITY):
    """What is wrong with a quantity box ('' = nothing), None when it is fine. Shared by order entry and order edit."""
    if not text:
        return "enter a Quantity."
    if not _WHOLE_RE.match(text) or int(text) < 1:
        return "Quantity must be a whole number of 1 or more."
    if int(text) > max_quantity:
        return f"Quantity can be at most {max_quantity}."
    return None


def rate_problem(text):
    if not text:
        return "enter a Rate."
    if not _RATE_RE.match(text):
        return "Rate must be a number."
    return None


def strike_problem(text):
    if not text:
        return "enter a Strike Price."
    if not _STRIKE_RE.match(text):
        return "Strike Price must be a number."
    return None


def validate_order_post(post):
    """Every problem with a BUY / SELL POST, in the same words as the browser alert (a list, empty = fine)."""
    from home.views import _future_time_error

    problems = []
    stamp = _text(post, "datetime").replace("T", " ")
    parsed = parse_stamp(stamp)
    if parsed is None:
        problems.append("Date and Time: Please enter a valid date and time.")
    else:
        future = _future_time_error(stamp)
        if future:
            problems.append("Date and Time: " + future)

    used = 0
    for row in ROWS:
        qty, rate = _text(post, row["qty"]), _text(post, row["rate"])
        strike = _text(post, row["strike"]) if row["strike"] else ""
        if not (qty or rate or strike):
            continue
        used += 1
        for tail in (quantity_problem(qty, row["max_quantity"]), rate_problem(rate), strike_problem(strike) if row["strike"] else None):
            if tail:
                problems.append(f"{row['label']}: {tail}")
    if used == 0:
        problems.append(NOTHING_TO_PLACE)
    return problems


def _remark_from_post(post):
    tags_text, text = _text(post, "remark_tags"), _text(post, "remark_text")
    remark = {}
    if tags_text:
        try:
            tags = json.loads(tags_text)
            if tags:
                remark["tags"] = tags
        except json.JSONDecodeError:
            pass
    if text and text not in remark.get("tags", []):
        remark["text"] = text
    return remark or None


def _place_rows(request, ipo, side, gid, post, order_date, order_time, remark):
    """Save every filled row (inside the caller's transaction). Raises OrderRejected on a broker limit."""
    from home.views import _premium_limit_error, calculate

    user = request.user
    limit = CustomUser.objects.get(pk=user.pk).Order_limit
    placed = 0
    for row in ROWS:
        qty, rate = _text(post, row["qty"]), _text(post, row["rate"])
        strike = _text(post, row["strike"]) if row["strike"] else ""
        if not (qty or rate or strike):
            continue
        method = None
        if row["premium_box"] and post.get(row["premium_box"]) == "on":
            method = "Premium"
        if row["strike"]:
            method = strike
        if row["applications"]:
            if limit is not None:
                used = OrderDetail.objects.filter(user=user, Order__OrderIPOName_id=ipo.id).count()
                if used + int(qty) >= int(limit) + 1:
                    raise OrderRejected(f"You have reached the limit of {int(limit)} OrderDetail.")
        else:
            limit_error = _premium_limit_error(user, ipo.id, qty)
            if limit_error:
                raise OrderRejected(limit_error)
        order = Order.objects.create(
            user=user, OrderGroup_id=gid, OrderIPOName=ipo, InvestorType=row["investor"], OrderCategory=row["category"],
            OrderType=side, Quantity=int(qty), Rate=float(rate), OrderDate=order_date, OrderTime=order_time,
            Method=method, remark=remark)
        if row["applications"]:
            OrderDetail.objects.bulk_create(
                [OrderDetail(user=user, Order_id=order.id, PreOpenPrice=ipo.PreOpenPrice) for _ in range(int(qty))])
        else:
            calculate(ipo.id, user, order.id)
        placed += 1
    return placed


def _error(problems, status=400):
    """JSON error: the page lists `errors` (one line each) and keeps what was typed."""
    problems = problems if isinstance(problems, list) else [problems]
    message = problems[0] if len(problems) == 1 else f"{len(problems)} problems: " + " ".join(problems)
    return JsonResponse({"status": "error", "message": message, "errors": problems}, status=status)


def order_entry(request, IPOid, side, selectgroup=None):
    """The BUY / SELL page (GET) and its order placing (POST)."""
    from home.views import _default_order_group

    side = side.upper()
    word = SIDES[side]
    user = request.user
    ipo = CurrentIpoName.objects.get(id=IPOid, user=user)
    groups = GroupDetail.objects.filter(user=user)

    if request.method == "POST":
        group = request.POST.get("item_id", "").strip()
        if not group:
            return _error("Please select a group before placing an order.")
        try:
            gid = GroupDetail.objects.get(GroupName=group, user=user).id
        except GroupDetail.DoesNotExist:
            return _error("The selected group does not exist.")
        problems = validate_order_post(request.POST)
        if problems:
            return _error(problems)
        stamp = _text(request.POST, "datetime").replace("T", " ")
        try:
            with transaction.atomic():
                _place_rows(request, ipo, side, gid, request.POST, stamp[0:10], stamp[11:19] if len(stamp) > 16 else stamp[11:16] + ":00",
                            _remark_from_post(request.POST))
        except OrderRejected as stop:
            return _error(str(stop))
        messages.success(request, f"{word} order placed successfully.")
        return JsonResponse({"status": "success", "message": f"{side} order placed successfully"})

    modal = bool(request.GET.get("modal"))             # only the form, for the Trades pop-up
    if modal:
        selectgroup = request.GET.get("group", "")
    else:
        selectgroup = unquote(selectgroup) if selectgroup is not None else _default_order_group(user, IPOid)
    product = Order.objects.filter(user=user, OrderIPOName_id=IPOid).order_by("-id")
    return render(request, "partials/order_entry_modal.html" if modal else "buy_sell.html", {
        "product": product, "entry": groups.order_by("GroupName"), "IPOid": IPOid, "order_type": side, "side": side,
        "IPOName": ipo, "selectgroup": selectgroup, "rows": ROWS, "max_quantity": MAX_QUANTITY,
        "kostak_rows": [r for r in ROWS if r["category"] == "Kostak"],
        "subject_rows": [r for r in ROWS if r["category"] == "Subject To"],
        "other_rows": [r for r in ROWS if r["category"] in ("Premium", "CALL", "PUT")],
        "btn_class": "primary" if side == "BUY" else "danger",
        "mainboard": ipo.IPOType == "MAINBOARD", "modal": modal})
