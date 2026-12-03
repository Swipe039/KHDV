from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect


@login_required
def home_view(request):
    return redirect("operator:setup" if request.user.is_staff else "student:overview")
