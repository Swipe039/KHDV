"""Database operations shared by the student portal and the scheduling console."""

import csv
import io
from collections import Counter, defaultdict
from dataclasses import asdict

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone

from solver.blocks import split_into_runs
from solver.metrics import compute_metrics
from solver.solve import solve
from solver.types import Block, SolveConfig, SolveInput

from .models import Config, ParkingRequest, Session, SessionBlock, Student, TimetableEntry


DAY_CODES = {f"T{day + 1}": day for day in range(1, 7)} | {"CN": 7}


def get_config():
    return Config.objects.get_or_create(pk=1)[0]


def _lock_idle_config():
    """UPDATE locks the singleton even on SQLite, where SELECT FOR UPDATE is ignored."""
    updated = Config.objects.filter(pk=1, schedule_state="idle").update(random_seed=F("random_seed"))
    if updated:
        return Config.objects.get(pk=1)
    config, created = Config.objects.get_or_create(pk=1)
    if created:
        return config
    raise RuntimeError("Lịch đang được xử lý hoặc đã có kết quả. Không thể thay đổi dữ liệu.")


@transaction.atomic
def update_configuration(capacity, deadline, seed):
    if not isinstance(capacity, int) or isinstance(capacity, bool) or not 0 <= capacity <= 2**31 - 1:
        raise ValueError("Sức chứa phải là số nguyên không âm.")
    if not isinstance(seed, int) or isinstance(seed, bool) or not -(2**31) <= seed <= 2**31 - 1:
        raise ValueError("Seed phải là số nguyên trong giới hạn 32-bit.")
    if deadline is None or timezone.is_naive(deadline):
        raise ValueError("Hạn đăng ký phải có múi giờ.")
    config = _lock_idle_config()
    config.capacity, config.registration_deadline, config.random_seed = capacity, deadline, seed
    config.last_error = ""
    config.save(update_fields=["capacity", "registration_deadline", "random_seed", "last_error"])
    return config


def _read_timetable(source):
    content = source.read() if hasattr(source, "read") else source
    if isinstance(content, bytes):
        try:
            content = content.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ValueError("Tệp CSV cần dùng mã hóa UTF-8.") from exc
    if not isinstance(content, str):
        raise ValueError("Cần một tệp thời khóa biểu CSV.")
    reader = csv.DictReader(io.StringIO(content.lstrip("\ufeff")))
    if reader.fieldnames is None or set(reader.fieldnames) != {"student_id", "day", "order"} or len(reader.fieldnames) != 3:
        raise ValueError("CSV cần đúng các cột student_id,day,order.")
    entries = set()
    for row in reader:
        if None in row or any(value is None for value in row.values()):
            raise ValueError(f"Dòng {reader.line_num}: sai số cột.")
        student_id = row["student_id"].strip()
        day = DAY_CODES.get(row["day"].strip().upper())
        try:
            order = int(row["order"])
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Dòng {reader.line_num}: ca học phải là số nguyên dương.") from exc
        if not student_id or len(student_id) > 30 or any(char.isspace() for char in student_id):
            raise ValueError(f"Dòng {reader.line_num}: mã sinh viên không hợp lệ.")
        if day is None or not 1 <= order <= 2**31 - 1:
            raise ValueError(f"Dòng {reader.line_num}: ngày phải là T2–T7/CN và ca học phải dương.")
        entry = student_id, day, order
        if entry in entries:
            raise ValueError(f"Dòng {reader.line_num}: ca học bị trùng.")
        entries.add(entry)
    if not entries:
        raise ValueError("Thời khóa biểu không có dữ liệu.")
    return sorted(entries)


def import_timetable(source, *, initial_password=None):
    entries = _read_timetable(source)
    student_ids = sorted({student_id for student_id, _, _ in entries})
    User = get_user_model()
    with transaction.atomic():
        config = _lock_idle_config()
        if User.objects.filter(username__in=student_ids).filter(Q(is_staff=True) | Q(is_superuser=True)).exists():
            raise ValueError("Mã sinh viên trùng tài khoản quản trị viên.")
        if ParkingRequest.objects.filter(submitted_at__isnull=False).exists():
            raise ValueError("Đã có sinh viên gửi đăng ký. Không thể thay thế thời khóa biểu.")
        Student.objects.all().delete()
        Session.objects.all().delete()
        Student.objects.bulk_create([Student(student_code=code) for code in student_ids])
        for code in student_ids:
            user, created = User.objects.get_or_create(username=code)
            if created or (
                not user.is_staff and not user.is_superuser and not user.has_usable_password()
            ):
                password = initial_password
                if password is None and not settings.KHDV_PRODUCTION:
                    password = code
                user.set_password(password)
                user.save(update_fields=["password"])
        pairs = sorted({(day, order) for _, day, order in entries})
        Session.objects.bulk_create([Session(weekday=day, order_in_day=order) for day, order in pairs])
        sessions = {(session.weekday, session.order_in_day): session for session in Session.objects.all()}
        TimetableEntry.objects.bulk_create([
            TimetableEntry(student_id=code, session=sessions[day, order]) for code, day, order in entries
        ])
        groups = defaultdict(list)
        for code, day, order in entries:
            groups[code, day].append(order)
        blocks = []
        for (code, day), orders in groups.items():
            for run in split_into_runs(orders):
                blocks.append(SessionBlock(student_id=code, start_session=sessions[day, run[0]], end_session=sessions[day, run[-1]], length=len(run)))
        SessionBlock.objects.bulk_create(blocks)
        ParkingRequest.objects.bulk_create([ParkingRequest(session_block=block) for block in blocks])
        config.dataset_label, config.metrics, config.last_error = "Thời khóa biểu CSV", {}, ""
        config.save(update_fields=["dataset_label", "metrics", "last_error"])
    return {"students": len(student_ids), "sessions": len(pairs), "entries": len(entries), "blocks": len(blocks)}


@transaction.atomic
def register_student_choices(user, selected_block_ids):
    if not user.is_authenticated or not user.is_active or user.is_staff:
        raise ValueError("Chỉ sinh viên đang đăng nhập mới có thể gửi đăng ký.")
    config = _lock_idle_config()
    submitted_at = timezone.now()
    if submitted_at > config.registration_deadline:
        raise ValueError("Đã hết hạn đăng ký gửi xe.")
    blocks = list(SessionBlock.objects.filter(student_id=user.username))
    if not blocks:
        raise ValueError("Không tìm thấy block học của sinh viên.")
    try:
        selected = {int(block_id) for block_id in selected_block_ids}
    except (TypeError, ValueError) as exc:
        raise ValueError("Danh sách block đăng ký không hợp lệ.") from exc
    if not selected <= {block.pk for block in blocks}:
        raise ValueError("Bạn chỉ được đăng ký các block học của chính mình.")
    for block in blocks:
        ParkingRequest.objects.update_or_create(session_block=block, defaults={
            "wants_motorbike": block.pk in selected, "permit_status": "pending", "reason": "", "submitted_at": submitted_at,
        })
    return len(selected)


def _solver_block(block):
    start, end = block.start_session, block.end_session
    if start.weekday != end.weekday or block.length != end.order_in_day - start.order_in_day + 1 or block.length < 1:
        raise ValueError("Block học không hợp lệ; cần nạp lại thời khóa biểu.")
    return Block(block_id=str(block.pk), student_id=block.student_id, sessions=tuple(
        f"T{start.weekday}-{order}" for order in range(start.order_in_day, end.order_in_day + 1)
    ))


def build_solve_input(config=None):
    config = config or get_config()
    blocks = SessionBlock.objects.filter(parking_request__wants_motorbike=True).select_related("start_session", "end_session")
    return SolveInput(blocks=tuple(_solver_block(block) for block in blocks), capacity=config.capacity, seed=config.random_seed)


def _session_label(session_id):
    day, order = session_id[1:].split("-", 1)
    label = "Chủ nhật" if int(day) == 7 else f"Thứ {int(day) + 1}"
    return f"{label} · Ca {order}"


def _denial_reason(block, result, capacity):
    full = [session for session in block.sessions if result.occupancy.get(session, 0) >= capacity]
    if full:
        labels = ", ".join(_session_label(session) for session in full)
        return f"Không đủ chỗ cho toàn bộ block: {labels} đã đạt sức chứa {capacity}. Các ca trong block phải được cấp cùng nhau."
    return "Block chưa được chọn trong phương án hiện tại theo sức chứa và tiêu chí công bằng. Các ca trong block được xét cùng nhau."


def execute_schedule():
    get_config()
    now = timezone.now()
    with transaction.atomic():
        if Config.objects.filter(pk=1, schedule_state="idle", registration_deadline__lt=now).update(
            schedule_state="running", last_error="", metrics={}, computed_at=None, published_at=None,
        ) != 1:
            config = Config.objects.get(pk=1)
            if now <= config.registration_deadline and config.schedule_state == "idle":
                raise ValueError("Chỉ có thể xếp lịch sau hạn chót đăng ký.")
            raise RuntimeError("Bộ giải đang chạy hoặc đã có kết quả. Không chạy lại cùng một đợt.")
        config = Config.objects.get(pk=1)
        if not Student.objects.exists():
            raise ValueError("Cần nạp thời khóa biểu trước khi xếp lịch.")
        solve_input = build_solve_input(config)
    try:
        result = solve(solve_input, SolveConfig(total_time_limit=0.4, num_workers=1))
        metrics = asdict(compute_metrics(solve_input, result.status))
        if not metrics["feasible"]:
            raise RuntimeError("Bộ giải trả về phương án vượt sức chứa.")
        metrics.update(denied_blocks=metrics["total_blocks"] - metrics["granted_blocks"], all_optimal=result.all_optimal,
                       total_seconds=result.total_seconds, stages=[asdict(stage) for stage in result.stages])
        with transaction.atomic():
            config = Config.objects.select_for_update().get(pk=1)
            if config.schedule_state != "running":
                raise RuntimeError("Trạng thái đợt xếp lịch đã thay đổi.")
            requests = list(ParkingRequest.objects.select_related("session_block__start_session", "session_block__end_session"))
            for request in requests:
                if not request.wants_motorbike:
                    request.permit_status, request.reason = "not_requested", "Bạn không đăng ký đi xe máy cho block này."
                else:
                    block = _solver_block(request.session_block)
                    request.permit_status = result.status[block.block_id]
                    request.reason = "Được cấp chỗ cho toàn bộ block học." if request.permit_status == "granted" else _denial_reason(block, result, config.capacity)
            ParkingRequest.objects.bulk_update(requests, ["permit_status", "reason"])
            config.metrics, config.schedule_state, config.computed_at = metrics, "ready", timezone.now()
            config.save(update_fields=["metrics", "schedule_state", "computed_at"])
        return config
    except Exception as exc:
        Config.objects.filter(pk=1, schedule_state="running").update(schedule_state="idle", last_error=str(exc))
        raise


@transaction.atomic
def publish_schedule():
    changed = Config.objects.filter(pk=1, schedule_state="ready").update(schedule_state="published", published_at=timezone.now())
    config = get_config()
    if not changed and config.schedule_state != "published":
        raise RuntimeError("Cần chạy xếp lịch thành công trước khi công bố.")
    return config


@transaction.atomic
def reset_schedule():
    updated = Config.objects.filter(pk=1, schedule_state__in=("ready", "published")).update(
        schedule_state="idle",
        metrics={},
        last_error="",
        computed_at=None,
        published_at=None,
    )
    if not updated:
        raise RuntimeError("Chỉ có thể đặt lại sau khi bộ giải đã hoàn tất.")

    ParkingRequest.objects.update(permit_status="pending", reason="")


def dashboard_data():
    config = get_config()
    solve_input = build_solve_input(config)
    demand = Counter(session for block in solve_input.blocks for session in block.sessions)
    granted = Counter()
    if config.schedule_state in {"ready", "published"}:
        for block in SessionBlock.objects.filter(parking_request__permit_status="granted").select_related("start_session", "end_session"):
            granted.update(_solver_block(block).sessions)
    peak = max(max(demand.values(), default=0), config.capacity, 1)
    rows = []
    for session in Session.objects.all():
        key = f"T{session.weekday}-{session.order_in_day}"
        rows.append({"session": key, "label": _session_label(key), "day": session.weekday, "order": session.order_in_day,
                     "demand": demand[key], "capacity": config.capacity, "granted": granted[key],
                     "width": round(100 * demand[key] / peak), "capacity_width": round(100 * config.capacity / peak)})
    return {"config": config, "student_count": Student.objects.count(), "block_count": SessionBlock.objects.count(),
            "request_count": len(solve_input.blocks), "demand": rows, "metrics": config.metrics}
