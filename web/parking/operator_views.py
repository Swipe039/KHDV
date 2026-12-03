import csv
import io
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_safe

from .models import Student, TimetableEntry
from .operator_forms import SetupForm, TimetableUploadForm
from .services import (
    dashboard_data, execute_schedule, get_config, import_timetable,
    publish_schedule, reset_schedule, update_configuration,
)


def staff_required(view):
    @login_required
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if not request.user.is_staff:
            raise PermissionDenied("Trang này dành cho quản trị viên.")
        return view(request, *args, **kwargs)
    return wrapped


def _with_chart_widths(data):
    scale = max(
        [data["config"].capacity, 1] + [row["demand"] for row in data["demand"]]
    )
    for row in data["demand"]:
        row["demand_width"] = round(100 * row["demand"] / scale)
        row["granted_width"] = round(100 * row.get("granted", 0) / scale)
        row["capacity_width"] = min(99, round(100 * row["capacity"] / scale))
    return data


@require_http_methods(["GET", "HEAD", "POST"])
@staff_required
def setup_view(request):
    config = get_config()
    initial = {
        "capacity": config.capacity,
        "registration_deadline": timezone.localtime(config.registration_deadline),
        "random_seed": config.random_seed,
    }
    form = SetupForm(initial=initial)
    upload_form = None
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "save":
            form = SetupForm(request.POST)
            if form.is_valid():
                try:
                    update_configuration(
                        capacity=form.cleaned_data["capacity"],
                        deadline=form.cleaned_data["registration_deadline"],
                        seed=form.cleaned_data["random_seed"],
                    )
                except (ValueError, RuntimeError) as exc:
                    form.add_error(None, str(exc))
                else:
                    messages.success(request, "Đã lưu cấu hình đăng ký và xếp lịch.")
                    return redirect("operator:setup")
        elif action == "import":
            upload_form = TimetableUploadForm(request.POST, request.FILES)
            if upload_form.is_valid():
                try:
                    text = upload_form.cleaned_data["timetable"].read().decode("utf-8-sig")
                    summary = import_timetable(io.StringIO(text))
                except (UnicodeError, ValueError, RuntimeError, csv.Error) as exc:
                    upload_form.add_error(None, str(exc))
                else:
                    messages.success(
                        request,
                        f"Đã nạp {summary['students']} sinh viên, "
                        f"{summary['entries']} ca học và tạo {summary['blocks']} block.",
                    )
                    return redirect("operator:setup")
        else:
            return HttpResponse("Thao tác không hợp lệ.", status=400)

    data = dashboard_data()
    data.update({
        "form": form,
        "upload_form": upload_form,
        "timetable_preview": TimetableEntry.objects.select_related("session").order_by(
            "session__weekday", "session__order_in_day", "student_id"
        )[:5],
        "registration_open": timezone.now() <= data["config"].registration_deadline,
    })
    return render(request, "parking/operator/setup.html", data)


@require_http_methods(["GET", "HEAD", "POST"])
@staff_required
def schedule_view(request):
    error = ""
    if request.method == "POST":
        action = request.POST.get("action")
        try:
            if action == "run":
                execute_schedule()
                messages.success(request, "Đã xếp lịch. Hãy kiểm tra chỉ số trước khi công bố.")
            elif action == "publish":
                publish_schedule()
                messages.success(request, "Đã công bố kết quả cho sinh viên.")
            elif action == "reset":
                reset_schedule()
                messages.success(request, "Đã đặt lại kết quả xếp lịch. Bạn có thể đổi seed và lưu cấu hình mới.")
                return redirect("operator:setup")
            else:
                return HttpResponse("Thao tác không hợp lệ.", status=400)
        except (ValueError, RuntimeError) as exc:
            error = str(exc)
        else:
            return redirect("operator:schedule")
    data = _with_chart_widths(dashboard_data())
    data.update({"run_error": error, "registration_open": timezone.now() <= data["config"].registration_deadline})
    return render(request, "parking/operator/schedule.html", data)


@require_safe
@staff_required
def students_view(request):
    query = request.GET.get("q", "").strip()
    students = Student.objects.annotate(
        block_count=Count("session_blocks", distinct=True),
        registered_count=Count(
            "session_blocks", filter=Q(session_blocks__parking_request__wants_motorbike=True), distinct=True
        ),
    ).order_by("student_code")
    if query:
        students = students.filter(Q(student_code__icontains=query) | Q(full_name__icontains=query))
    return render(request, "parking/operator/students.html", {
        "page_obj": Paginator(students, 20).get_page(request.GET.get("page")),
        "query": query,
    })
