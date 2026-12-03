from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend

from .models import Student


class PreassignedAccountBackend(ModelBackend):
    """Temporary code-only sign-in for accounts provisioned by the operator."""

    def authenticate(self, request, username=None, password=None, account_code_login=False, **kwargs):
        # Only this explicit form opts in; Django admin still checks passwords.
        if not settings.DEBUG or not account_code_login or username is None:
            return None
        try:
            user = get_user_model().objects.get(username=username)
        except get_user_model().DoesNotExist:
            return None
        if not self.user_can_authenticate(user) or user.has_usable_password() or user.is_superuser:
            return None
        if not user.is_staff and not Student.objects.filter(student_code=user.username).exists():
            return None
        return user
