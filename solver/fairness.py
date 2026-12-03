import math
import time
from collections import defaultdict
from dataclasses import dataclass
from fractions import Fraction

from ortools.sat.python import cp_model

from solver.model import extract_values
from solver.stages import group_block_ids_by_student, length_weights


@dataclass(frozen=True)
class WeightedFairnessReport:
    value: int
    bound: int
    status: str
    seconds: float
    level_counts: tuple[int, ...]


def trivial_level_caps(blocks):
    sizes = [len(ids) for ids in group_block_ids_by_student(blocks).values()]
    top = max(sizes, default=0)
    return [sum(1 for size in sizes if size >= level) for level in range(1, top + 1)]



def solve_ratio_maxmin(model, y, blocks, time_limit=60.0, num_workers=0):
    """
    Tối ưu công bằng Tầng 1 theo cơ chế Ratio Max-Min: tối đa hóa tỷ lệ đáp ứng tối thiểu min_i(g_i / d_i).
    - g_i: số block được duyệt của sinh viên i
    - d_i: tổng số block đăng ký của sinh viên i
    """
    by_student = group_block_ids_by_student(blocks)
    if not by_student:
        return WeightedFairnessReport(0, 0, "OPTIMAL", 0.0, ()), {}

    # Quy đồng mẫu số chung L = BCNN(d_i) để biểu diễn bất đẳng thức g_i / d_i >= z_min / L bằng số nguyên.
    # Nếu L quá lớn (> 10^12), dùng hệ số phóng đại 10^6 để tránh tràn số nguyên 64-bit.
    demands = {sid: len(bids) for sid, bids in by_student.items()}
    lcm_val = math.lcm(*set(demands.values()))
    scale_base = lcm_val if lcm_val <= 10**12 else 10**6

    # Biến nguyên z_min đại diện cho mức sàn tỷ lệ chung của toàn bộ sinh viên (tỷ lệ thực = z_min / scale_base)
    z_min = model.new_int_var(0, scale_base, "z_min_ratio")
    for sid, bids in by_student.items():
        unit_scale = scale_base // demands[sid]  # Trọng số quy đổi của 1 block đối với sinh viên sid
        model.add(sum(y[bid] for bid in bids) * unit_scale >= z_min)

    model.maximize(z_min)
    solver = cp_model.CpSolver()
    solver.parameters.num_workers = num_workers
    solver.parameters.max_time_in_seconds = time_limit

    started = time.perf_counter()
    status = solver.solve(model)
    seconds = time.perf_counter() - started
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise RuntimeError("ratio max-min found no solution")

    z_opt = round(solver.objective_value)
    z_bound = math.floor(solver.best_objective_bound + 1e-6)
    values = extract_values(solver, y)

    # Khóa cận dưới mức sàn tỷ lệ tối ưu z_opt trước khi chuyển sang Tầng 2 (Length) và Tầng 3 (Random)
    model.add(z_min >= z_opt)
    model.clear_hints()
    for block_id, var in y.items():
        model.add_hint(var, values[block_id])

    # Thống kê số sinh viên đạt từng mức block (từ 1 đến max_level) để giữ nguyên định dạng báo cáo
    max_level = max(demands.values())
    granted_per_student = {sid: sum(values[bid] for bid in bids) for sid, bids in by_student.items()}
    level_counts = tuple(
        sum(1 for g in granted_per_student.values() if g >= lvl) for lvl in range(1, max_level + 1)
    )

    report = WeightedFairnessReport(z_opt, z_bound, solver.status_name(status), seconds, level_counts)
    return report, values