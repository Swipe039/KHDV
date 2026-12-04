import csv
import io
import math
import os
import random
import secrets
from collections import Counter
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from parking.models import ParkingRequest, Student
from parking.services import get_config, import_timetable


class Command(BaseCommand):
    help = "Nạp dữ liệu demo và tài khoản cấp sẵn vào cơ sở dữ liệu trống; không ghi đè dữ liệu hiện có."

    def add_arguments(self, parser):
        parser.add_argument("--students", type=int, default=80)
        parser.add_argument("--seed", type=int, default=42)
        parser.add_argument("--closed", action="store_true", help="Đặt hạn đăng ký trong quá khứ để thử xếp lịch ngay.")
        parser.add_argument("--skip-existing", action="store_true", help="Bỏ qua khi cơ sở dữ liệu đã có sinh viên.")

    def handle(self, *args, **options):
        count, seed = options["students"], options["seed"]
        if not 60 <= count <= 150:
            raise CommandError("Demo hỗ trợ từ 60 đến 150 sinh viên.")
        if not -(2**31) <= seed <= 2**31 - 1:
            raise CommandError("Seed phải nằm trong giới hạn số nguyên 32-bit.")
        label = f"demo:{count}:{seed}"
        admin_password = os.environ.get("KHDV_DEMO_ADMIN_PASSWORD") or None
        student_password = os.environ.get("KHDV_DEMO_STUDENT_PASSWORD") or None
        config = get_config()
        if Student.objects.exists():
            if options["skip_existing"]:
                self.stdout.write("Đã có dữ liệu sinh viên. Bỏ qua khởi tạo demo.")
                return
            if config.dataset_label == label:
                self._require_production_passwords(admin_password, student_password)
                password = self._provision_admin_password(allow_existing=True, configured_password=admin_password)
                self.stdout.write("Bộ demo đã tồn tại; giữ nguyên đăng ký, hạn chót và kết quả hiện có.")
                self._write_credentials(password, student_password)
                return
            raise CommandError("Cơ sở dữ liệu đã có sinh viên. Không ghi đè dữ liệu hiện có.")
        self._require_production_passwords(admin_password, student_password)
        User = get_user_model()
        if User.objects.filter(username="admin", is_staff=False).exists():
            raise CommandError("Tên admin đã thuộc một tài khoản không phải quản trị viên; không thay đổi quyền.")

        # Equal two-session blocks keep the live demonstration small and quick,
        # while varied days and choices still create competing whole-block requests.
        rng = random.Random(seed)
        source = io.StringIO()
        writer = csv.writer(source)
        writer.writerow(["student_id", "day", "order"])
        choices = {}
        for index in range(1, count + 1):
            code = f"{index:08d}"
            for day in sorted(rng.sample(range(1, 7), 3)):
                first = rng.choice((1, 3))
                for order in (first, first + 1):
                    writer.writerow([code, f"T{day + 1}", order])
                choices[code, day, first] = rng.random() < 0.9
        source.seek(0)
        with transaction.atomic():
            summary = import_timetable(source, initial_password=student_password)
            requests = list(ParkingRequest.objects.select_related("session_block__start_session"))
            now = timezone.now()
            demand = Counter()
            for request in requests:
                block = request.session_block
                session = block.start_session
                request.wants_motorbike = choices[block.student_id, session.weekday, session.order_in_day]
                request.submitted_at = now - timedelta(days=1)
                if request.wants_motorbike:
                    for order in range(session.order_in_day, session.order_in_day + block.length):
                        demand[session.weekday, order] += 1
            ParkingRequest.objects.bulk_update(requests, ["wants_motorbike", "submitted_at"])
            config.refresh_from_db()
            config.capacity = max(1, math.floor(0.75 * sum(demand.values()) / max(len(demand), 1)))
            config.random_seed = seed
            config.registration_deadline = now + (timedelta(seconds=-1) if options["closed"] else timedelta(days=1))
            config.dataset_label = label
            config.save(update_fields=["capacity", "random_seed", "registration_deadline", "dataset_label"])
            password = self._provision_admin_password(allow_existing=False, configured_password=admin_password)
        self.stdout.write(self.style.SUCCESS(
            f"Đã nạp {summary['students']} sinh viên, {summary['blocks']} block; sức chứa C={config.capacity}."
        ))
        self._write_credentials(password, student_password)
        self.stdout.write(f"Hạn đăng ký: {timezone.localtime(config.registration_deadline):%d/%m/%Y %H:%M %Z}.")

    def _require_production_passwords(self, admin_password, student_password):
        if settings.KHDV_PRODUCTION and (not admin_password or not student_password):
            raise CommandError("Set KHDV_DEMO_ADMIN_PASSWORD and KHDV_DEMO_STUDENT_PASSWORD.")

    def _provision_admin_password(self, *, allow_existing, configured_password):
        User = get_user_model()
        with transaction.atomic():
            admin, created = User.objects.select_for_update().get_or_create(
                username="admin", defaults={"is_staff": True, "is_active": True}
            )
            if not admin.is_staff:
                raise CommandError("Tên admin đã thuộc một tài khoản không phải quản trị viên; không thay đổi quyền.")
            if (
                (created or allow_existing)
                and admin.is_active
                and not admin.is_superuser
                and (created or not admin.has_usable_password())
            ):
                password = configured_password or secrets.token_urlsafe(24)
                admin.set_password(password)
                admin.save(update_fields=["password"])
                return None if configured_password else password
        return None

    def _write_credentials(self, password, student_password):
        self.stdout.write("Tài khoản quản trị: admin; mật khẩu đã có được giữ nguyên.")
        if password is not None:
            self.stdout.write(f"DEMO_ADMIN_PASSWORD={password}")
        if student_password:
            self.stdout.write("Mật khẩu khởi tạo của sinh viên được lấy từ KHDV_DEMO_STUDENT_PASSWORD.")
        else:
            self.stdout.write(
                "Sinh viên: tên đăng nhập và mật khẩu khởi tạo đều là mã sinh viên "
                "(giữ đầy đủ số 0 ở đầu); mật khẩu đã đổi được giữ nguyên."
            )
