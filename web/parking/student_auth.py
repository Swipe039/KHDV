from functools import wraps

from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect

from .models import Student


def student_required(view):
    """Use the Django identity as the sole owner of every student page."""
    @wraps(view)
    @login_required
    def wrapped(request, *args, **kwargs):
        if request.user.is_staff:
            return redirect("operator:setup")
        student = Student.objects.filter(student_code=request.user.username).first()
        if student is None:
            logout(request)
            messages.error(request, "Tài khoản chưa có hồ sơ sinh viên. Hãy liên hệ quản trị viên.")
            return redirect("login")
        request.active_student = student
        return view(request, *args, **kwargs)

    return wrapped
