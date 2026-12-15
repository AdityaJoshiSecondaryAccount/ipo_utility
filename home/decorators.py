from django.http import HttpResponse
from django.shortcuts import redirect
from django.contrib import messages


def allowed_users(allowed_roles=[]):
    def decorator(view_func):
        def wrapper_func(request, *args, **kwargs):

            group = None
            # if request.user.groups.exists():
            if request.user.is_anonymous:
                messages.error(
                request, 'Your session is expired. Please log in again.')
                return redirect("/login")
            # A logged-in user who is in no role group (a half-created account, or one whose role was
            # removed in the admin) used to crash here: `groups.all()[0]` on an empty list is an IndexError,
            # so every decorated page answered HTTP 500. `.first()` gives None instead; None is in no
            # `allowed_roles` list, so such a user gets the normal 403 below. (Not a redirect to /login:
            # the user IS logged in, and bouncing them to the login page would only loop.)
            role = request.user.groups.first()
            group = role.name if role else None
            if group in allowed_roles:
                return view_func(request, *args, **kwargs)
            else:
                return HttpResponse('You are not authorized to view this page', status=403)
        return wrapper_func
    return decorator


def Broker_only(view_func):
    def wrapper_function(request, *args, **kwargs):
        group = None
        if request.user.groups.exists():
            group = request.user.groups.all()[0].name

        if group == 'Customer':
            return redirect('/indexforCustomer')

        if group == 'Broker':
            return view_func(request, *args, **kwargs)
        return redirect('login')
    return wrapper_function
