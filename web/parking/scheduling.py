

from simulation.csv_io import load_solve_input
from solver.baselines import solve_max_utilization
from solver.metrics import compute_metrics, occupancy_from_status
from solver.model import group_block_ids_by_session
from solver.solve import solve
from solver.types import SolveConfig


DAY_ORDER = {day: index for index, day in enumerate(("T2", "T3", "T4", "T5", "T6", "T7", "CN"))}


def _session_sort_key(session):
    day, order = session.rsplit("-", 1)
    return DAY_ORDER.get(day, len(DAY_ORDER)), day, int(order)


def _percent(count, total):
    return 100.0 * count / total if total else 0.0


def _ratio_label(value, metrics):
    return f"{value:.1%}" if metrics.total_students else "—"


def _jain_label(metrics):
    # Jain's all-zero convention is 1; it conveys no useful service comparison.
    return f"{metrics.jain_index:.4f}" if metrics.granted_blocks else "—"


def _summary(result, metrics):
    return {
        "granted": metrics.granted_blocks,
        "denied": metrics.total_blocks - metrics.granted_blocks,
        "utilization": 100.0 * metrics.utilization,
        "optimal": result.all_optimal,
    }


def build_schedule_report(directory, capacity, seed):
    """Run both methods on the same registered blocks and prepare template data."""
    solve_input = load_solve_input(directory, capacity=capacity, seed=seed)
    fair_result = solve(
        solve_input, SolveConfig(total_time_limit=8, num_workers=1)
    )
    baseline_result = solve_max_utilization(
        solve_input, time_limit=2, num_workers=1
    )
    fair_metrics = compute_metrics(solve_input, fair_result.status)
    baseline_metrics = compute_metrics(solve_input, baseline_result.status)
    total_students = fair_metrics.total_students
    total_blocks = fair_metrics.total_blocks
    fair_granted = {
        block_id for block_id, state in fair_result.status.items() if state == "granted"
    }
    baseline_granted = {
        block_id for block_id, state in baseline_result.status.items() if state == "granted"
    }

    fair_occupancy = occupancy_from_status(solve_input.blocks, fair_granted)
    baseline_occupancy = occupancy_from_status(solve_input.blocks, baseline_granted)
    session_blocks = group_block_ids_by_session(solve_input.blocks)

    comparison_values = [
        ("Block được duyệt", str(fair_metrics.granted_blocks), str(baseline_metrics.granted_blocks)),
        (
            "Block bị từ chối",
            str(total_blocks - fair_metrics.granted_blocks),
            str(total_blocks - baseline_metrics.granted_blocks),
        ),
        (
            "Tỷ lệ block được duyệt",
            f"{_percent(fair_metrics.granted_blocks, total_blocks):.1f}%",
            f"{_percent(baseline_metrics.granted_blocks, total_blocks):.1f}%",
        ),
        ("Mức sử dụng bãi", f"{fair_metrics.utilization:.1%}", f"{baseline_metrics.utilization:.1%}"),
        ("SV chưa được duyệt block nào", str(fair_metrics.students_with_none), str(baseline_metrics.students_with_none)),
        ("SV được duyệt đủ đăng ký", str(fair_metrics.students_fully_served), str(baseline_metrics.students_fully_served)),
        (
            "Tỷ lệ đáp ứng thấp nhất",
            _ratio_label(fair_metrics.min_ratio, fair_metrics),
            _ratio_label(baseline_metrics.min_ratio, baseline_metrics),
        ),
        (
            "Tỷ lệ đáp ứng trung bình",
            _ratio_label(fair_metrics.mean_ratio, fair_metrics),
            _ratio_label(baseline_metrics.mean_ratio, baseline_metrics),
        ),
        ("Chỉ số Jain", _jain_label(fair_metrics), _jain_label(baseline_metrics)),
        ("Số xe cao nhất trong một ca", str(fair_metrics.peak_occupancy), str(baseline_metrics.peak_occupancy)),
    ]
    percent_chart = [
        {
            "label": "Tỷ lệ block được duyệt",
            "fair": _percent(fair_metrics.granted_blocks, total_blocks),
            "baseline": _percent(baseline_metrics.granted_blocks, total_blocks),
        },
        {
            "label": "Mức sử dụng bãi",
            "fair": 100.0 * fair_metrics.utilization,
            "baseline": 100.0 * baseline_metrics.utilization,
        },
    ]
    for row in percent_chart:
        row["fair_width"] = round(row["fair"])
        row["baseline_width"] = round(row["baseline"])

    return {
        "capacity": solve_input.capacity,
        "seed": solve_input.seed,
        "total_blocks": total_blocks,
        "total_students": total_students,
        "fair": _summary(fair_result, fair_metrics),
        "baseline": _summary(baseline_result, baseline_metrics),
        "certified_levels": fair_result.proven_prefix,
        "total_levels": fair_result.levels_total,
        "comparison": [
            {"label": label, "fair": fair, "baseline": baseline}
            for label, fair, baseline in comparison_values
        ],
        "percent_chart": percent_chart,
        "level_chart": [
            {
                "level": level,
                "fair": fair,
                "baseline": baseline,
                "fair_width": round(_percent(fair, total_students)),
                "baseline_width": round(_percent(baseline, total_students)),
            }
            for level, (fair, baseline) in enumerate(
                zip(fair_metrics.level_counts, baseline_metrics.level_counts), start=1
            )
        ],
        "occupancy": [
            {
                "session": session,
                "demand": len(session_blocks[session]),
                "fair": fair_occupancy[session],
                "baseline": baseline_occupancy[session],
            }
            for session in sorted(session_blocks, key=_session_sort_key)
        ],
        "blocks": [
            {
                "block_id": block.block_id,
                "student_id": block.student_id,
                "sessions": ", ".join(block.sessions),
                "fair": block.block_id in fair_granted,
                "baseline": block.block_id in baseline_granted,
            }
            for block in solve_input.blocks
        ],
    }
