import json
import re
import unicodedata

from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.db import transaction
from django.db.models import F
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from .allotment_api_client import allotment_api_client
from .db_backup import trigger_background_db_upload
from .decorators import allowed_users
from .models import ClientDetail, CurrentIpoName, CustomUser, OrderDetail

# <!--- Allotment Checker Page (IPO Allotment Checker API) Start

SEARCH_TYPES = {'pan', 'application_no', 'dpid_clientid'}
MAX_VALUES_PER_REQUEST = 100  # API hard limit for /allotment/check
PAN_REGEX = re.compile(r'^[A-Z]{5}[0-9]{4}[A-Z]$')
MASKED_REGEX = re.compile(r'[Xx*]{2,}')
APPLICATION_NUMBER_MAX = OrderDetail._meta.get_field('ApplicationNumber').max_length
DEMAT_NUMBER_MAX = OrderDetail._meta.get_field('DematNumber').max_length
CLIENT_NAME_MAX = ClientDetail._meta.get_field('Name').max_length
QUOTA_WINDOW_HOURS = 24


def _has_allotment_access(user):
    return str(CustomUser.objects.get(username=user).Allotment_access) == 'True'


def _access_denied():
    return JsonResponse({'success': False, 'message': 'Allotment access is not enabled for this account.'}, status=403)


def _get_user_quota_info(custom_user):
    """
    Returns dict with (limit, used, remaining, resets_in_seconds).
    Resets usage if the 24-hour window has expired.
    """
    now = timezone.now()
    limit = custom_user.allotment_daily_limit or 2500
    window_start = custom_user.allotment_window_start or now
    used = custom_user.allotment_used_today or 0

    if now >= window_start + timedelta(hours=QUOTA_WINDOW_HOURS):
        used = 0
        window_start = now
        custom_user.allotment_used_today = 0
        custom_user.allotment_window_start = now
        custom_user.save(update_fields=['allotment_used_today', 'allotment_window_start'])

    remaining = max(0, limit - used)
    reset_at = window_start + timedelta(hours=QUOTA_WINDOW_HOURS)
    resets_in_seconds = max(0, int((reset_at - now).total_seconds()))

    return {
        'limit': limit,
        'used': used,
        'remaining': remaining,
        'resets_in_seconds': resets_in_seconds,
    }


def _check_and_consume_quota(user, count):
    """
    Atomically verifies and consumes quota for `count` items.
    Returns (allowed: bool, quota_info: dict, error_message: str).
    """
    with transaction.atomic():
        # Parallel batches: writing first makes each one wait for the write lock. SQLite ignores
        # select_for_update, and a transaction that reads first fails with "database is locked".
        CustomUser.objects.filter(username=user).update(allotment_used_today=F('allotment_used_today'))
        custom_user = CustomUser.objects.select_for_update().get(username=user)
        info = _get_user_quota_info(custom_user)

        if count > info['remaining']:
            hours = info['resets_in_seconds'] // 3600
            minutes = (info['resets_in_seconds'] % 3600) // 60
            time_str = f"{hours}h {minutes}m" if hours > 0 else f"{minutes}m"
            msg = (
                f"Daily limit reached. You have {info['remaining']} check(s) remaining today "
                f"out of {info['limit']}. Limit resets in {time_str}."
            )
            return False, info, msg

        custom_user.allotment_used_today += count
        custom_user.save(update_fields=['allotment_used_today'])
        info['used'] = custom_user.allotment_used_today
        info['remaining'] = max(0, info['limit'] - info['used'])
        return True, info, ''


# Greek and Cyrillic letters that look like English ones
HOMOGLYPH_MAP = {
    '\u0391': 'A', '\u03B1': 'A', '\u0410': 'A', '\u0430': 'A', '\u0392': 'B', '\u03B2': 'B',
    '\u0412': 'B', '\u0432': 'B', '\u0421': 'C', '\u0441': 'C', '\u0395': 'E', '\u03B5': 'E',
    '\u0415': 'E', '\u0435': 'E', '\u0397': 'H', '\u03B7': 'H', '\u041D': 'H', '\u043D': 'H',
    '\u04BA': 'H', '\u04BB': 'H', '\u0399': 'I', '\u03B9': 'I', '\u0406': 'I', '\u0456': 'I',
    '\u0130': 'I', '\u0408': 'J', '\u0458': 'J', '\u039A': 'K', '\u03BA': 'K', '\u041A': 'K',
    '\u043A': 'K', '\u039C': 'M', '\u03BC': 'M', '\u041C': 'M', '\u043C': 'M', '\u039D': 'N',
    '\u03BD': 'N', '\u039F': 'O', '\u03BF': 'O', '\u041E': 'O', '\u043E': 'O', '\u03A1': 'P',
    '\u03C1': 'P', '\u0420': 'P', '\u0440': 'P', '\u051A': 'Q', '\u051B': 'Q', '\u0405': 'S',
    '\u0455': 'S', '\u03A4': 'T', '\u03C4': 'T', '\u0422': 'T', '\u0442': 'T', '\u051C': 'W',
    '\u051D': 'W', '\u03A7': 'X', '\u03C7': 'X', '\u0425': 'X', '\u0445': 'X', '\u03A5': 'Y',
    '\u03C5': 'Y', '\u0423': 'Y', '\u0443': 'Y', '\u04AE': 'Y', '\u04AF': 'Y', '\u0396': 'Z',
    '\u03B6': 'Z',
}

# Hangul "filler" characters count as letters but show nothing
_INVISIBLE_LETTERS = '\u115f\u1160'


def clean_pan(raw):
    """The PAN in capitals: full-width and lookalike letters become English ones, and spaces, punctuation
    and invisible characters go. A letter with no English twin is KEPT, so the PAN is refused as invalid
    instead of silently losing a character."""
    text = unicodedata.normalize('NFKC', '' if raw is None else str(raw))
    return ''.join(HOMOGLYPH_MAP.get(c, c) for c in text
                   if unicodedata.category(c)[0] in 'LN' and c not in _INVISIBLE_LETTERS).upper()


def _normalize_values(values, search_type):
    """Strips, normalizes homoglyphs, upper-cases PANs, drops blanks and duplicates while keeping input order."""
    seen = set()
    cleaned = []
    for value in values:
        # The list comes from JSON, so an item can be null, true/false or a nested list / object.
        # str() turned those into real-looking text ('None' -> PAN 'NONE', 'True', "['A']" ...), which
        # was then sent to the registrar and charged against the broker's daily quota. Only text and
        # plain numbers (an application number may arrive as a number) can be a lookup value;
        # everything else is dropped like a blank.
        if isinstance(value, bool) or not isinstance(value, (str, int, float)):
            continue
        value = str(value).strip()
        if search_type == 'pan':
            value = clean_pan(value)
        else:
            value = re.sub(r'\s+', '', value)
        if value and value not in seen:
            seen.add(value)
            cleaned.append(value)
    return cleaned


def _empty_row(search_value, status, error_reason):
    return {
        'search_value': search_value,
        'status': status,
        'applicant_name': '',
        'application_number': '',
        'dp_id_client_id': '',
        'category': '',
        'shares_applied': 0,
        'shares_allotted': 0,
        'error_reason': error_reason,
    }


def _to_int(value):
    try:
        return int(float(value or 0))
    except (TypeError, ValueError):
        return 0


def _flatten_result(result):
    """
    Turns one API result into (search_value, overall_status, total_allotted, rows).
    A multi-bid result carries an 'applications' array; a single-bid result is flat.
    """
    search_value = str(result.get('search_value') or result.get('pan') or '')
    applications = result.get('applications') if isinstance(result.get('applications'), list) else [result]

    rows = []
    for app in applications:
        rows.append({
            'search_value': search_value,
            'status': app.get('status') or 'error',
            'applicant_name': app.get('applicant_name') or '',
            'application_number': app.get('application_number') or '',
            'dp_id_client_id': app.get('dp_id_client_id') or '',
            'category': app.get('category') or '',
            'shares_applied': _to_int(app.get('shares_applied')),
            'shares_allotted': _to_int(app.get('shares_allotted')),
            'error_reason': app.get('error_reason') or '',
        })

    statuses = {row['status'] for row in rows}
    if 'allotted' in statuses:
        overall = 'allotted'
    elif 'not_allotted' in statuses:
        overall = 'not_allotted'
    elif statuses == {'not_found'}:
        overall = 'not_found'
    else:
        overall = 'error'

    total_allotted = sum(row['shares_allotted'] for row in rows if row['status'] in ('allotted', 'not_allotted'))
    return search_value, overall, total_allotted, rows


def _join_distinct(values, max_length):
    """Joins unique non-blank values with ', ', keeping only whole values within max_length."""
    joined = ''
    for value in dict.fromkeys(v for v in values if v):
        candidate = f'{joined}, {value}' if joined else value
        if len(candidate) > max_length:
            break
        joined = candidate
    return joined


def _order_fields_from_rows(rows):
    """
    Picks the client name, demat and application number to save on the order.
    Allotted applications come first; masked demat numbers (e.g. IN300XXXXXX96049) are skipped.
    """
    found = [row for row in rows if row['status'] in ('allotted', 'not_allotted')]
    found.sort(key=lambda row: row['status'] != 'allotted')
    demats = [row['dp_id_client_id'].strip() for row in found]
    return {
        'name': next((row['applicant_name'].strip() for row in found if row['applicant_name'].strip()), ''),
        'application_number': _join_distinct((row['application_number'].strip() for row in found), APPLICATION_NUMBER_MAX),
        'demat_number': _join_distinct((d for d in demats if not MASKED_REGEX.search(d)), DEMAT_NUMBER_MAX),
    }


def _own_ipo_id(user, raw_id):
    """
    The id of the user's own IPO as an int, or None when `raw_id` is not one.

    `raw_id` comes straight from the request ('local_ipo_id'). Passing text such as 'abc' or '' to
    `.filter(id=...)` makes the ORM raise ValueError ("Field 'id' expected a number"), which used to
    surface as an HTTP 500. Text that is not a whole number can never be an IPO id, so it is treated
    exactly like an id that does not exist or belongs to another broker: not a valid IPO.
    """
    try:
        ipo_id = int(str(raw_id).strip())
    except (TypeError, ValueError):
        return None
    if not CurrentIpoName.objects.filter(id=ipo_id, user=user).exists():
        return None
    return ipo_id


def _save_to_orders(user, local_ipo_id, order_type, pan_results):
    """
    pan_results: {pan: (total_allotted, rows)} for PANs found on the registrar.
    Always updates AllotedQty; fills client name, demat and application number only where blank.
    """
    details = list(OrderDetail.objects.filter(
        user=user, Order__OrderIPOName_id=local_ipo_id, Order__OrderType=order_type,
        OrderDetailPANNo__PANNo__in=list(pan_results),
    ).select_related('OrderDetailPANNo'))

    counts = {'orders': 0, 'names': 0, 'application_numbers': 0, 'demat_numbers': 0}
    clients = {}
    for detail in details:
        client = detail.OrderDetailPANNo
        total_allotted, rows = pan_results[client.PANNo]
        fields = _order_fields_from_rows(rows)

        detail.AllotedQty = total_allotted
        counts['orders'] += 1
        if not (detail.ApplicationNumber or '').strip() and fields['application_number']:
            detail.ApplicationNumber = fields['application_number']
            counts['application_numbers'] += 1
        if not (detail.DematNumber or '').strip() and fields['demat_number']:
            detail.DematNumber = fields['demat_number']
            counts['demat_numbers'] += 1
        if not (client.Name or '').strip() and fields['name'] and client.id not in clients:
            client.Name = fields['name'][:CLIENT_NAME_MAX]
            clients[client.id] = client
            counts['names'] += 1

    OrderDetail.objects.bulk_update(details, ['AllotedQty', 'ApplicationNumber', 'DematNumber'])
    ClientDetail.objects.bulk_update(list(clients.values()), ['Name'])
    # The billing amounts (Order.Amount, OrderDetail.Amount) depend on the allotted quantity: recalculate the applications
    # that just got one, and the totals of their orders. Without this the Billing page showed the allotted shares but 0
    # as their amount until some other page happened to recalculate the order. Only these applications: the page sends
    # batches of 100 PANs in parallel, and rewriting every application of a big order on every batch would be slow.
    order_ids = {detail.Order_id for detail in details}
    if order_ids:
        from .views import panupload_calculate          # imported here: views imports this module's package at start-up
        panupload_calculate(local_ipo_id, user.id, list(order_ids), [detail.id for detail in details])
    return counts


@allowed_users(allowed_roles=['Broker'])
def allotment_checker(request):
    if not _has_allotment_access(request.user):
        messages.error(request, 'Allotment checking is not enabled for this account. Please contact support to enable it.')
        return redirect('/')

    custom_user = CustomUser.objects.get(username=request.user)
    quota_info = _get_user_quota_info(custom_user)
    local_ipos = CurrentIpoName.objects.filter(user=request.user).order_by('-id')
    context = {
        'local_ipos': local_ipos,
        'has_access': _has_allotment_access(request.user),
        'quota': quota_info,
        'pan_lookalikes': HOMOGLYPH_MAP,
    }
    return render(request, 'allotment_checker.html', context)


@require_GET
@allowed_users(allowed_roles=['Broker'])
def allotment_checker_quota(request):
    if not _has_allotment_access(request.user):
        return _access_denied()
    custom_user = CustomUser.objects.get(username=request.user)
    quota_info = _get_user_quota_info(custom_user)
    return JsonResponse({'success': True, 'quota': quota_info})


@require_GET
@allowed_users(allowed_roles=['Broker'])
def allotment_checker_registrars(request):
    if not _has_allotment_access(request.user):
        return _access_denied()
    registrars = allotment_api_client.get_registrars()
    if not registrars:
        return JsonResponse({'success': False, 'message': 'Could not load registrars from the allotment service.'}, status=502)
    return JsonResponse({'success': True, 'data': registrars})


@require_GET
@allowed_users(allowed_roles=['Broker'])
def allotment_checker_ipos(request):
    if not _has_allotment_access(request.user):
        return _access_denied()
    registrar = request.GET.get('registrar', '').strip()
    if not registrar:
        return JsonResponse({'success': False, 'message': 'Registrar is required.'}, status=400)
    refresh = request.GET.get('refresh') == '1'
    ipos = allotment_api_client.get_active_ipos(registrar, use_cache=not refresh)
    return JsonResponse({'success': True, 'data': ipos})


@require_POST
@allowed_users(allowed_roles=['Broker'])
def allotment_checker_order_pans(request):
    """Returns the unique PANs of the user's orders for one local IPO and order type."""
    if not _has_allotment_access(request.user):
        return _access_denied()
    order_type = request.POST.get('order_type', 'BUY').upper()
    pan_scope = request.POST.get('pan_scope', 'All')

    # _own_ipo_id also covers a blank or non-numeric id (the "Select IPO" placeholder posts ''),
    # which used to crash the query below with a ValueError (HTTP 500).
    local_ipo_id = _own_ipo_id(request.user, request.POST.get('local_ipo_id', ''))
    if local_ipo_id is None:
        return JsonResponse({'success': False, 'message': 'Select a valid IPO.'}, status=400)

    entries = OrderDetail.objects.filter(
        user=request.user, Order__OrderIPOName_id=local_ipo_id, Order__OrderType=order_type,
        OrderDetailPANNo__isnull=False,
    )
    if pan_scope == 'Pending':
        entries = entries.filter(AllotedQty__isnull=True)

    entries = entries.select_related('Order', 'Order__OrderGroup', 'OrderDetailPANNo').order_by(
        'Order__OrderGroup__GroupName', 'Order__OrderDate', 'Order__OrderTime', 'id')
    # One row per application, for the download (the user's orders with the results added)
    orders = [{
        'group': entry.Order.OrderGroup.GroupName if entry.Order.OrderGroup_id else '',
        'category': entry.Order.OrderCategory or '',
        'investor_type': entry.Order.InvestorType or '',
        'rate': entry.Order.Rate,
        'order_date': entry.Order.OrderDate.isoformat() if entry.Order.OrderDate else '',
        'order_time': entry.Order.OrderTime.strftime('%H:%M:%S') if entry.Order.OrderTime else '',
        'pan': entry.OrderDetailPANNo.PANNo,
        'client_name': entry.OrderDetailPANNo.Name or '',
    } for entry in entries]
    pans = [order['pan'] for order in orders]
    return JsonResponse({'success': True, 'pancards': _normalize_values(pans, 'pan'), 'orders': orders})


@require_POST
@allowed_users(allowed_roles=['Broker'])
def allotment_checker_check(request):
    """
    Checks one batch (max 100 values) through the API.
    When update_orders is given and search_type is 'pan', writes the allotted
    quantity back to OrderDetail.AllotedQty, like the order page allotment check.
    """
    if not _has_allotment_access(request.user):
        return _access_denied()
    try:
        body = json.loads(request.body or '{}')
    except ValueError:
        return JsonResponse({'success': False, 'message': 'Invalid request body.'}, status=400)

    registrar = str(body.get('registrar', '')).strip()
    ipo_id = str(body.get('ipo_id', '')).strip()
    ipo_name = str(body.get('ipo_name', '')).strip()
    search_type = str(body.get('search_type', 'pan')).strip()
    values = body.get('values') or []

    if not registrar or not ipo_id or not ipo_name:
        return JsonResponse({'success': False, 'message': 'Registrar and IPO are required.'}, status=400)
    if search_type not in SEARCH_TYPES:
        return JsonResponse({'success': False, 'message': 'Invalid search type.'}, status=400)
    if registrar == 'kfintech' and search_type == 'application_no':
        return JsonResponse({'success': False, 'message': 'KFintech does not support Application Number. Use PAN or DP ID / Client ID.'}, status=400)
    if not isinstance(values, list):
        return JsonResponse({'success': False, 'message': 'Values must be a list.'}, status=400)

    values = _normalize_values(values, search_type)
    if not values:
        return JsonResponse({'success': False, 'message': 'No lookup values to check.'}, status=400)
    if len(values) > MAX_VALUES_PER_REQUEST:
        return JsonResponse({'success': False, 'message': f'Send at most {MAX_VALUES_PER_REQUEST} values per batch.'}, status=400)

    # An invalid PAN can make the API reject the whole batch, so keep those out of the request
    invalid_values = []
    if search_type == 'pan':
        invalid_values = [v for v in values if not PAN_REGEX.match(v)]
        values = [v for v in values if PAN_REGEX.match(v)]

    # Check and consume quota for this batch.
    # Only the values that are really sent to the registrar are charged. This block used to run BEFORE the
    # invalid PANs were taken out, so a mistyped PAN ("BADPAN") cost one unit of the broker's daily quota
    # although it is answered right here as "Invalid PAN format" and never reaches the registrar.
    # (With nothing valid left the count is 0: nothing is consumed and the quota figures are still returned.)
    allowed, quota_info, quota_error = _check_and_consume_quota(request.user, len(values))
    if not allowed:
        return JsonResponse({
            'success': False,
            'message': quota_error,
            'quota': quota_info,
            'quota_exceeded': True,
        }, status=429)

    api_results = allotment_api_client.check_allotment_chunk(
        registrar=registrar, ipo_id=ipo_id, ipo_name=ipo_name, pans=values, search_type=search_type,
    ) if values else []

    update_orders = body.get('update_orders') or None
    local_ipo_id = None
    order_type = None
    # `update_orders` is caller-supplied JSON: only a dict can carry the IPO id (a string or list here
    # used to raise AttributeError on .get), and the id inside it may be text. In both cases the
    # lookup itself still runs; the results are simply not written to any order.
    if isinstance(update_orders, dict) and search_type == 'pan':
        order_type = str(update_orders.get('order_type', 'BUY')).upper()
        local_ipo_id = _own_ipo_id(request.user, update_orders.get('local_ipo_id'))

    rows = []
    value_status = {}
    pan_results = {}
    for result in api_results:
        search_value, overall, total_allotted, result_rows = _flatten_result(result)
        rows.extend(result_rows)
        value_status[search_value] = overall
        if overall in ('allotted', 'not_allotted'):
            pan_results[search_value] = (total_allotted, result_rows)

    saved = {'orders': 0, 'names': 0, 'application_numbers': 0, 'demat_numbers': 0}
    if local_ipo_id and pan_results:
        saved = _save_to_orders(request.user, local_ipo_id, order_type, pan_results)

    for value in values:
        if value not in value_status:
            rows.append(_empty_row(value, 'error', 'No result returned for this value'))
            value_status[value] = 'error'

    for value in invalid_values:
        rows.append(_empty_row(value, 'error', 'Invalid PAN format'))
        value_status[value] = 'error'

    if saved['orders'] and getattr(settings, 'IS_EXE', False):
        trigger_background_db_upload(request.user.username)

    return JsonResponse({
        'success': True,
        'rows': rows,
        'value_status': value_status,
        'saved': saved,
        'quota': quota_info,
    })

#  Allotment Checker Page End ----!>
