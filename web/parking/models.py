from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone


def default_deadline():
    return timezone.now() + timedelta(days=7)


class Student(models.Model):
    student_code = models.CharField(max_length=30, primary_key=True)
    full_name = models.CharField(max_length=150, blank=True, default="")

    class Meta:
        db_table = "student"
        ordering = ["student_code"]

    def __str__(self):
        return f"{self.student_code} - {self.full_name}" if self.full_name else self.student_code


class Session(models.Model):
    weekday = models.PositiveSmallIntegerField()
    order_in_day = models.PositiveIntegerField()
    start_time = models.CharField(max_length=10, blank=True, default="")
    end_time = models.CharField(max_length=10, blank=True, default="")

    class Meta:
        db_table = "session"
        ordering = ["weekday", "order_in_day"]
        constraints = [
            models.UniqueConstraint(fields=["weekday", "order_in_day"], name="unique_weekday_order"),
            models.CheckConstraint(condition=Q(weekday__gte=1, weekday__lte=7), name="valid_session_weekday"),
            models.CheckConstraint(condition=Q(order_in_day__gte=1), name="positive_session_order"),
        ]

    @property
    def day_label(self):
        return "Chủ nhật" if self.weekday == 7 else f"Thứ {self.weekday + 1}"


class TimetableEntry(models.Model):
    student = models.ForeignKey(Student, on_delete=models.CASCADE, db_column="student_code", related_name="timetable_entries")
    session = models.ForeignKey(Session, on_delete=models.CASCADE, related_name="timetable_entries")

    class Meta:
        db_table = "timetable_entry"
        ordering = ["student_id", "session__weekday", "session__order_in_day"]
        constraints = [models.UniqueConstraint(fields=["student", "session"], name="unique_student_session")]


class SessionBlock(models.Model):
    student = models.ForeignKey(Student, on_delete=models.CASCADE, db_column="student_code", related_name="session_blocks")
    start_session = models.ForeignKey(Session, on_delete=models.PROTECT, related_name="blocks_starting")
    end_session = models.ForeignKey(Session, on_delete=models.PROTECT, related_name="blocks_ending")
    length = models.PositiveIntegerField()

    class Meta:
        db_table = "session_block"
        ordering = ["student_id", "start_session__weekday", "start_session__order_in_day"]
        constraints = [
            models.UniqueConstraint(fields=["student", "start_session", "end_session"], name="unique_student_block"),
            models.CheckConstraint(condition=Q(length__gte=1), name="positive_block_length"),
        ]

    def clean(self):
        if self.start_session_id and self.end_session_id:
            start, end = self.start_session, self.end_session
            if start.weekday != end.weekday or end.order_in_day < start.order_in_day:
                raise ValidationError("Một block phải gồm các ca liền nhau trong cùng ngày.")
            if self.length != end.order_in_day - start.order_in_day + 1:
                raise ValidationError("Độ dài block không khớp ca bắt đầu và kết thúc.")

    @property
    def label(self):
        return f"{self.start_session.day_label} · Ca {self.start_session.order_in_day}–{self.end_session.order_in_day}"


class ParkingRequest(models.Model):
    STATUS_CHOICES = [("pending", "Chờ xếp lịch"), ("granted", "Được gửi xe"), ("denied", "Không được cấp chỗ"), ("not_requested", "Không đăng ký")]
    session_block = models.OneToOneField(SessionBlock, on_delete=models.CASCADE, related_name="parking_request")
    wants_motorbike = models.BooleanField(default=False)
    permit_status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="pending")
    reason = models.TextField(blank=True, default="")
    submitted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "parking_request"
        constraints = [models.CheckConstraint(condition=Q(permit_status__in=["pending", "granted", "denied", "not_requested"]), name="valid_permit_status")]


class Config(models.Model):
    STATE_CHOICES = [("idle", "Đang nhận đăng ký"), ("running", "Đang xếp lịch"), ("ready", "Chờ công bố"), ("published", "Đã công bố")]
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    capacity = models.PositiveIntegerField(default=0)
    registration_deadline = models.DateTimeField(default=default_deadline)
    random_seed = models.IntegerField(default=42)
    schedule_state = models.CharField(max_length=20, choices=STATE_CHOICES, default="idle")
    metrics = models.JSONField(default=dict, blank=True)
    last_error = models.TextField(blank=True, default="")
    computed_at = models.DateTimeField(null=True, blank=True)
    published_at = models.DateTimeField(null=True, blank=True)
    dataset_label = models.CharField(max_length=200, blank=True, default="")

    class Meta:
        db_table = "config"
        constraints = [
            models.CheckConstraint(condition=Q(id=1), name="singleton_parking_config"),
            models.CheckConstraint(condition=Q(schedule_state__in=["idle", "running", "ready", "published"]), name="valid_schedule_state"),
        ]
