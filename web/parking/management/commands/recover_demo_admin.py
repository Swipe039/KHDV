import os

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from parking.models import Config


class Command(BaseCommand):
    help = "Đặt lại mật khẩu của tài khoản admin trong bộ dữ liệu demo."

    @transaction.atomic
    def handle(self, *args, **options):
        password = os.environ.get("KHDV_DEMO_ADMIN_RECOVERY_PASSWORD", "")
        if len(password) < 16:
            raise CommandError("Mật khẩu khôi phục admin cần ít nhất 16 ký tự.")
        if password == os.environ.get("KHDV_DEMO_STUDENT_PASSWORD"):
            raise CommandError("Mật khẩu admin cần khác mật khẩu sinh viên demo.")

        if not Config.objects.filter(pk=1, dataset_label__startswith="demo:").exists():
            raise CommandError("Chỉ khôi phục admin trên bộ dữ liệu demo.")
        admin = get_user_model().objects.select_for_update().filter(
            username="admin", is_active=True, is_staff=True, is_superuser=False,
        ).first()
        if admin is None:
            raise CommandError("Không tìm thấy tài khoản quản trị demo đang hoạt động.")
        try:
            validate_password(password, user=admin)
        except ValidationError as exc:
            raise CommandError("Mật khẩu khôi phục admin không đủ mạnh.") from exc

        if not admin.check_password(password):
            admin.set_password(password)
            admin.save(update_fields=["password"])
        self.stdout.write(self.style.SUCCESS("Tài khoản quản trị demo đã sẵn sàng."))
