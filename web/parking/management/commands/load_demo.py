import csv
import io
import math
import random
from collections import Counter
from datetime import timedelta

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

    def handle(self, *args, **options):
        count, seed = options["students"], options["seed"]
        if not 60 <= count <= 150:
            raise CommandError("Demo hỗ trợ từ 60 đến 150 sinh viên.")
        if not -(2**31) <= seed <= 2**31 - 1:
            raise CommandError("Seed phải nằm trong giới hạn số nguyên 32-bit.")
        label = f"demo:{count}:{seed}"
        config = get_config()
        if Student.objects.exists():
            if config.dataset_label == label:
                self.stdout.write("Bộ demo đã tồn tại; giữ nguyên đăng ký, hạn chót và kết quả hiện có.")
                return
            raise CommandError("Cơ sở dữ liệu đã có sinh viên. Không ghi đè dữ liệu hiện có.")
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
            summary = import_timetable(source)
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
            admin, created = User.objects.get_or_create(username="admin", defaults={"is_staff": True})
            if created:
                admin.set_unusable_password()
                admin.save(update_fields=["password"])
        self.stdout.write(self.style.SUCCESS(
            f"Đã nạp {summary['students']} sinh viên, {summary['blocks']} block; sức chứa C={config.capacity}."
        ))
        self.stdout.write("Tài khoản quản trị: admin. Sinh viên: 00000001, 00000002, ... (chưa cần mật khẩu).")
        self.stdout.write(f"Hạn đăng ký: {timezone.localtime(config.registration_deadline):%d/%m/%Y %H:%M %Z}.")
