import math
import random
import time
from dataclasses import dataclass

from ortools.sat.python import cp_model

from solver.model import extract_values


def group_block_ids_by_student(blocks):
    """
    Gom các block_ids theo mã SV
    """
    block_ids_by_student = {}
    for block in blocks:
        block_ids_by_student.setdefault(block.student_id, []).append(block.block_id)

    return block_ids_by_student


@dataclass(frozen=True)
class ObjectiveReport:
    value: int
    bound: int
    status: str
    seconds: float


def length_weights(blocks):
    return {block.block_id: block.length for block in blocks}


def random_weights(blocks, seed, max_weight=1000):
    rng = random.Random(seed)
    return {
        block.block_id: rng.randint(1, max_weight)
        for block in sorted(blocks, key=lambda block: block.block_id)
    }


def solve_weighted_stage(model, y, weights, time_limit=60.0, num_workers=0, fallback_values=None):
    """
    Giải một tầng tối ưu tuyến tính có trọng số và khóa cận dưới giá trị tối ưu tìm được.
    fallback_values: Nghiệm từ tầng trước; dùng làm phương án dự phòng
    nếu tầng hiện tại hết thời gian mà chưa kịp tìm thấy nghiệm mới.
    """
    if not weights:
        return ObjectiveReport(0, 0, "OPTIMAL", 0.0), {}

    block_ids = sorted(weights)
    expression = cp_model.LinearExpr.weighted_sum(
        [y[block_id] for block_id in block_ids],
        [weights[block_id] for block_id in block_ids],
    )
    model.maximize(expression)
    solver = cp_model.CpSolver()
    solver.parameters.num_workers = num_workers
    
    solver.parameters.max_time_in_seconds = time_limit
    started = time.perf_counter()
    status = solver.solve(model)
    seconds = time.perf_counter() - started

    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        if fallback_values is not None:
            fallback_obj = sum(weights[bid] * fallback_values[bid] for bid in block_ids)
            return (
                ObjectiveReport(fallback_obj, fallback_obj, solver.status_name(status), seconds),
                dict(fallback_values),
            )
        raise RuntimeError("weighted stage found no solution")

    value = round(solver.objective_value)
    bound = math.floor(solver.best_objective_bound + 1e-6)
    values = extract_values(solver, y)
    model.add(expression >= value)
    model.clear_hints()
    for block_id, var in y.items():
        model.add_hint(var, values[block_id])
    return ObjectiveReport(value, bound, solver.status_name(status), seconds), values