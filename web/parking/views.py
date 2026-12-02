from collections import Counter

from django.core.paginator import Paginator
from django.shortcuts import render

from .sample_data import load_sample_data


DAY_NAMES = {
    "T2": "Thứ 2",
    "T3": "Thứ 3",
    "T4": "Thứ 4",
    "T5": "Thứ 5",
    "T6": "Thứ 6",
    "T7": "Thứ 7",
    "CN": "Chủ nhật",
}


def sample_data_view(request):
    data = load_sample_data()
    timetable = data["timetable"]
    requests = data["requests"]
    registered_count = sum(row["registration"] for row in requests)
    tab = "requests" if request.GET.get("tab") == "requests" else "timetable"
    records = requests if tab == "requests" else timetable
    page = Paginator(records, 10).get_page(request.GET.get("page"))

    day_counts = Counter(row["day"] for row in timetable)
    peak = max(day_counts.values(), default=0)
    days = sorted(day_counts, key=lambda day: (day not in DAY_NAMES, day == "CN", day))
    week = [
        {
            "label": DAY_NAMES.get(day, day),
            "count": day_counts[day],
            "height": round(100 * day_counts[day] / peak),
            "is_peak": day_counts[day] == peak,
        }
        for day in days
    ]

    return render(request, "parking/samples.html", {
        "student_count": len(data["students"]),
        "timetable_count": len(timetable),
        "block_count": len(requests),
        "registered_count": registered_count,
        "unregistered_count": len(requests) - registered_count,
        "registration_rate": round(100 * registered_count / len(requests)) if requests else 0,
        "week": week,
        "tab": tab,
        "page_obj": page,
    })


def student_list(request):
    students = load_sample_data()["students"]
    query = request.GET.get("q", "").strip()
    status_filter = request.GET.get("status", "all")
    if status_filter not in {"all", "registered", "unregistered"}:
        status_filter = "all"

    registered_student_count = sum(student["registered_count"] > 0 for student in students)
    folded_query = query.casefold()
    matching = [student for student in students if folded_query in student["student_id"].casefold()]
    if status_filter != "all":
        wants_registration = status_filter == "registered"
        matching = [student for student in matching if bool(student["registered_count"]) == wants_registration]

    return render(request, "parking/students.html", {
        "students": matching,
        "student_count": len(students),
        "matching_count": len(matching),
        "query": query,
        "status_filter": status_filter,
        "registered_student_count": registered_student_count,
        "unregistered_student_count": len(students) - registered_student_count,
    })
