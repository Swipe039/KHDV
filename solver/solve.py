import time

from solver.fairness import *
from solver.model import build_model
from solver.stages import length_weights, random_weights, solve_weighted_stage
from solver.types import SolveConfig, SolveResult, StageSummary

def remaining_seconds(config, started):
    """Tính thời gian còn lại, đảm bảo mỗi tầng sau luôn có tối thiểu 5s để khởi tạo"""
    return max(config.total_time_limit - (time.perf_counter() - started), 5.0)

def build_occupancy(blocks, values):
    occupancy = {session: 0 for block in blocks for session in block.sessions}
    for block in blocks:
        if values[block.block_id] == 1:
            for session in block.sessions:
                occupancy[session] += 1
    return occupancy

def build_granted_per_student(blocks, values):
    granted = {block.student_id: 0 for block in blocks}
    for block in blocks:
        granted[block.student_id] += values[block.block_id]
    return granted

def summarize_objective(name, report):
    return StageSummary(name, report.status, report.value, report.bound, report.seconds)

def solve(solve_input, config=None):
    """Bộ giải phân thành 3 tầng: Công bằng -> Độ dài block -> Ngẫu nhiên"""
    if config is None:
        config = SolveConfig()
    started = time.perf_counter()
    blocks = solve_input.blocks
    model, y = build_model(solve_input)

    # Tầng 1: Công bằng theo tỷ lệ đáp ứng (Ratio Max-Min)
    fairness_report, fairness_values = solve_ratio_maxmin(
        model,
        y,
        blocks,
        time_limit=remaining_seconds(config, started) * config.fairness_share,
        num_workers=config.num_workers,
    )
    caps = trivial_level_caps(blocks)

    length_report, length_values = solve_weighted_stage(
        model,
        y,
        length_weights(blocks),
        time_limit=remaining_seconds(config, started) * config.length_share,
        num_workers=config.num_workers,
        fallback_values=fairness_values,
    )

    random_report, values = solve_weighted_stage(
        model,
        y,
        random_weights(blocks, solve_input.seed, max_weight=config.random_max_weight),
        time_limit=remaining_seconds(config, started),
        num_workers=config.num_workers,
        fallback_values=length_values,
    )

    stages = [
        summarize_objective("fairness", fairness_report),
        summarize_objective("length", length_report),
        summarize_objective("random", random_report),
    ]

    return SolveResult(
        status={
            block.block_id: "granted" if values[block.block_id] == 1 else "denied"
            for block in blocks
        },
        granted_per_student=build_granted_per_student(blocks, values),
        occupancy=build_occupancy(blocks, values),
        fairness_levels=list(fairness_report.level_counts),
        stages=stages,
        levels_total=len(caps),
        deviation=None,
        all_optimal=all(stage.status == "OPTIMAL" for stage in stages),
        total_seconds=time.perf_counter() - started,
    )