from urllib.parse import urlsplit

from django.contrib import messages
from django.contrib.auth import login, logout
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from .models import Student
from .services import get_config, register_student_choices
from .student_auth import student_required
from .student_forms import StudentLoginForm


WEEKDAYS = (
    (1, "T2", "Thứ hai"),
    (2, "T3", "Thứ ba"),
    (3, "T4", "Thứ tư"),
    (4, "T5", "Thứ năm"),
    (5, "T6", "Thứ sáu"),
    (6, "T7", "Thứ bảy"),
    (7, "CN", "Chủ nhật"),
)
DAY_NAMES = {weekday: label for weekday, _, label in WEEKDAYS}
DAY_CODES = {weekday: code for weekday, code, _ in WEEKDAYS}


def _default_destination(user):
    return reverse("operator:setup" if user.is_staff else "student:overview")


def _next_page(request, user):
    target = request.POST.get("next", request.GET.get("next", ""))
    if (
        target.startswith("/")
        and url_has_allowed_host_and_scheme(
            target, allowed_hosts={request.get_host()}, require_https=request.is_secure()
        )
        and urlsplit(target).path not in {
            reverse("login"), reverse("student:login"), reverse("student:logout")
        }
    ):
        return target
    return _default_destination(user)


@require_http_methods(["GET", "HEAD", "POST"])
def login_view(request):
    if request.user.is_authenticated and request.method in {"GET", "HEAD"}:
        return redirect(_next_page(request, request.user))
    form = StudentLoginForm(
        request.POST if request.method == "POST" else None, request=request
    )
    if request.method == "POST" and form.is_valid():
        login(request, form.user)
        return redirect(_next_page(request, form.user))
    return render(request, "parking/student/login.html", {
        "form": form,
        "next": request.POST.get("next", request.GET.get("next", "")),
        "example_students": [
            {"student_id": code}
            for code in Student.objects.order_by("student_code").values_list("student_code", flat=True)[:3]
        ],
    })


@require_POST
def logout_view(request):
    logout(request)
    return redirect("login")


def _student_context(request):
    profile = request.active_student
    config = get_config()
    published = config.schedule_state == "published"
    entries = profile.timetable_entries.select_related("session").order_by(
        "session__weekday", "session__order_in_day"
    )
    timetable = [
        {
            "student_id": profile.student_code,
            "weekday": entry.session.weekday,
            "day": DAY_CODES[entry.session.weekday],
            "day_label": DAY_NAMES[entry.session.weekday],
            "order": entry.session.order_in_day,
        }
        for entry in entries
    ]
    registrations = []
    for block in profile.session_blocks.select_related(
        "start_session", "end_session", "parking_request"
    ).order_by("start_session__weekday", "start_session__order_in_day"):
        parking_request = getattr(block, "parking_request", None)
        registrations.append({
            "id": block.pk,
            "block_id": str(block.pk),
            "label": f"{DAY_NAMES[block.start_session.weekday]} · Ca {block.start_session.order_in_day}–{block.end_session.order_in_day}",
            "day_label": DAY_NAMES[block.start_session.weekday],
            "start_order": block.start_session.order_in_day,
            "end_order": block.end_session.order_in_day,
            "length": block.length,
            "registration": bool(parking_request and parking_request.wants_motorbike),
            "submitted_at": parking_request.submitted_at if parking_request else None,
            # Ready results stay invisible until the operator publishes them.
            "permit_status": parking_request.permit_status if published and parking_request else "pending",
            "reason": parking_request.reason if published and parking_request else "",
        })
    student = {
        "student_id": profile.student_code,
        "full_name": profile.full_name,
        "session_count": len(timetable),
        "block_count": len(registrations),
        "registered_count": sum(row["registration"] for row in registrations),
        "granted_count": sum(row["permit_status"] == "granted" for row in registrations) if published else None,
    }
    return {
        "active_student": student,
        "student": student,
        "timetable": timetable,
        "registrations": registrations,
        "week": [
            {
                "day": code,
                "label": label,
                "sessions": [row["order"] for row in timetable if row["weekday"] == weekday],
            }
            for weekday, code, label in WEEKDAYS
        ],
        "config": config,
        "registration_open": config.schedule_state == "idle" and timezone.now() <= config.registration_deadline,
        "has_saved_choices": any(row["submitted_at"] is not None for row in registrations),
        "results_published": published,
    }


@require_safe
@student_required
def overview_view(request):
    return render(request, "parking/student/overview.html", _student_context(request))


@require_safe
@student_required
def timetable_view(request):
    return render(request, "parking/student/timetable.html", _student_context(request))


def _selected_block_ids(request):
    radio_choices = {key[6:]: value for key, value in request.POST.items() if key.startswith("block_")}
    if not radio_choices:
        return request.POST.getlist("blocks")
    owned_ids = set(map(str, request.active_student.session_blocks.values_list("pk", flat=True)))
    if not set(radio_choices) <= owned_ids or any(value not in {"yes", "no"} for value in radio_choices.values()):
        raise ValueError("Lựa chọn block không hợp lệ. Chỉ được đăng ký các block của bạn.")
    return [block_id for block_id, choice in radio_choices.items() if choice == "yes"]


@require_http_methods(["GET", "HEAD", "POST"])
@student_required
def registrations_view(request):
    error = None
    if request.method == "POST":
        try:
            count = register_student_choices(request.user, _selected_block_ids(request))
        except (ValueError, RuntimeError) as exc:
            error = str(exc)
        else:
            messages.success(request, f"Đã lưu lựa chọn đi xe máy cho {count} block. Bạn có thể chỉnh sửa trước hạn chót.")
            return redirect("student:registrations")
    context = _student_context(request)
    context["registration_error"] = error
    return render(request, "parking/student/registrations.html", context)


@require_safe
@student_required
def result_view(request):
    return render(request, "parking/student/result.html", _student_context(request))
