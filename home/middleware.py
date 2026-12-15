from django.shortcuts import redirect
from django.conf import settings
from django.contrib import messages


class SessionExpiryMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # Check if the session has expired
        if request.user.is_authenticated and not request.session.exists(request.session.session_key):
            # Log out the user if the session has expired
            from django.contrib.auth import logout
            logout(request)
            messages.error(
                request, 'Your session is expired. Please log in again.')
            return redirect('login')  # Replace 'login' with the name of your login URL

        response = self.get_response(request)
        return response


class UnknownIpoAs404Middleware:
    """
    Views load the IPO from the URL with CurrentIpoName.objects.get(id=IPOid, ...). For an id that
    does not exist (or belongs to another broker) that raises CurrentIpoName.DoesNotExist, which used
    to surface as an HTTP 500 on every IPO page (Order, Order Detail, Billing, Status, ...).
    Turn exactly that error into a normal 404 "not found" response.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_exception(self, request, exception):
        from django.core.exceptions import ObjectDoesNotExist
        from django.http import Http404
        from home.models import CurrentIpoName

        if isinstance(exception, CurrentIpoName.DoesNotExist):
            raise Http404("IPO not found")

        # The same problem exists for every other row a view loads by the id in the URL or form:
        # EditClient / EditGroup / EditOrder / DeleteClient / DeleteGroup / get-group-dues / FirmAllotment /
        # AddClient (group name) ... all use Model.objects.get(id=..., user=request.user). An id that
        # does not exist, or that belongs to another broker, raised <Model>.DoesNotExist and the visitor
        # got "Server Error (500)" (the full debug page on a server running with DEBUG on).
        # "This row is not yours / not there" is a 404, so answer that for any model's DoesNotExist
        # that a view did not handle itself. Nothing is leaked either way: the row was never loaded.
        if isinstance(exception, ObjectDoesNotExist):
            raise Http404("Record not found")

        # An id in the URL that is not a number at all (/EditClient/abc, /edit/1'--) makes the ORM raise
        # ValueError("Field 'id' expected a number but got 'abc'."). That is also "no such row", not a
        # server fault, so it becomes a 404 too. Only this exact ORM message is matched; any other
        # ValueError is a real bug and still surfaces as a 500.
        if isinstance(exception, ValueError):
            text = str(exception)
            if text.startswith("Field '") and "expected a number but got" in text:
                raise Http404("Record not found")
        return None


class NoStoreMiddleware:
    """
    Adds "Cache-Control: no-store, private" to the pages of a logged-in user.

    Broker pages carry money figures, PAN numbers and client names. Without a Cache-Control header a
    shared proxy may keep a copy, and the browser shows the page again from its cache when someone
    presses Back after the broker logged out. Only enabled on the public website through
    IPO_HTTPS_ONLY (see settings.py). A view that sets its own Cache-Control keeps it, and anonymous
    pages (login, privacy policy, static files) are left alone so they can still be cached.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        user = getattr(request, 'user', None)
        if user is not None and user.is_authenticated and not response.has_header('Cache-Control'):
            response['Cache-Control'] = 'no-store, private'
        return response
