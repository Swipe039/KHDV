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


def integer_level_weights(max_level, base):
    return [base ** (max_level - level) for level in range(1, max_level + 1)]


def trivial_level_caps(blocks):
    sizes = [len(ids) for ids in group_block_ids_by_student(blocks).values()]
    top = max(sizes, default=0)
    return [sum(1 for size in sizes if size >= level) for level in range(1, top + 1)]


def lexicographic_flags(level_counts, caps, weights):
    flags = []
    for index, count in enumerate(level_counts):
        if count == caps[index]:
            flags.append(True)
            continue
        tail = sum(
            weights[later] * level_counts[later]
            for later in range(index + 1, len(level_counts))
        )
        flags.append(weights[index] > tail)
    return flags


def certified_prefix(flags):
    prefix = 0
    for flag in flags:
        if not flag:
            break
        prefix += 1
    return prefix


def solve_weighted_fairness(model, y, blocks, base=4, time_limit=60.0, num_workers=0):
    block_ids_by_student = group_block_ids_by_student(blocks)
    max_level = max((len(ids) for ids in block_ids_by_student.values()), default=0)
    if max_level == 0:
        return WeightedFairnessReport(0, 0, "OPTIMAL", 0.0, ()), {}

    weights = integer_level_weights(max_level, base)
    if weights[0] * len(block_ids_by_student) >= 2 ** 62:
        raise ValueError("base is too large for int64 objective")

    x = {}
    terms = []
    coefficients = []
    for student_id, block_ids in block_ids_by_student.items():
        levels = [
            model.new_bool_var(f"x_{student_id}_{level}")
            for level in range(1, len(block_ids) + 1)
        ]
        model.add(sum(levels) == sum(y[block_id] for block_id in block_ids))
        for earlier, later in zip(levels, levels[1:]):
            model.add(earlier >= later)
        for level, var in enumerate(levels, start=1):
            x[(student_id, level)] = var
            terms.append(var)
            coefficients.append(weights[level - 1])

    expression = cp_model.LinearExpr.weighted_sum(terms, coefficients)
    model.maximize(expression)
    solver = cp_model.CpSolver()
    solver.parameters.num_workers = num_workers
    
    solver.parameters.max_time_in_seconds = time_limit
    started = time.perf_counter()
    status = solver.solve(model)
    seconds = time.perf_counter() - started
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise RuntimeError("weighted fairness found no solution")

    value = round(solver.objective_value)
    bound = math.floor(solver.best_objective_bound + 1e-6)
    level_counts = tuple(
        sum(solver.value(var) for (_, level), var in x.items() if level == target)
        for target in range(1, max_level + 1)
    )
    values = extract_values(solver, y)
    for target in range(1, max_level + 1):
        model.add(
            sum(var for (_, level), var in x.items() if level == target)
            >= level_counts[target - 1]
        )
    model.clear_hints()
    for block_id, var in y.items():
        model.add_hint(var, values[block_id])
    report = WeightedFairnessReport(
        value, bound, solver.status_name(status), seconds, level_counts
    )
    return report, values


def deviation_bound(level_counts, weights, flags):
    for index, flag in enumerate(flags):
        if not flag:
            tail = sum(
                weights[later] * level_counts[later]
                for later in range(index + 1, len(level_counts))
            )
            return index + 1, tail // weights[index]
    return None


def proven_prefix(report, flags):
    if report.status != "OPTIMAL":
        return 0
    return certified_prefix(flags)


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