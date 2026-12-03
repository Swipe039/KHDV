import random
import time
from collections import Counter
from dataclasses import dataclass

from solver.model import build_model
from solver.stages import length_weights, random_weights, solve_weighted_stage
from solver.types import StageSummary


@dataclass(frozen=True)
class BaselineResult:
    status: dict[str, str]
    stages: list[StageSummary]
    all_optimal: bool
    total_seconds: float


def summarize(name, report):
    return StageSummary(name, report.status, report.value, report.bound, report.seconds)


def solve_max_utilization(solve_input, time_limit=300.0, num_workers=1):
    started = time.perf_counter()
    blocks = solve_input.blocks
    model, y = build_model(solve_input)
    length_report, _ = solve_weighted_stage(
        model, y, length_weights(blocks), time_limit=time_limit, num_workers=num_workers
    )
    random_report, values = solve_weighted_stage(
        model,
        y,
        random_weights(blocks, solve_input.seed),
        time_limit=time_limit,
        num_workers=num_workers,
    )
    stages = [summarize("length", length_report), summarize("random", random_report)]
    return BaselineResult(
        status={
            block.block_id: "granted" if values[block.block_id] == 1 else "denied"
            for block in blocks
        },
        stages=stages,
        all_optimal=all(stage.status == "OPTIMAL" for stage in stages),
        total_seconds=time.perf_counter() - started,
    )


def _greedy_allocate(ordered_blocks, capacity, stage_name, started):
    """Hàm duyệt tuần tự danh sách block đã sắp xếp, chấp nhận nếu mọi ca trong block đều còn chỗ."""
    occupancy = Counter()
    status = {}
    for block in ordered_blocks:
        if all(occupancy[session] < capacity for session in block.sessions):
            status[block.block_id] = "granted"
            for session in block.sessions:
                occupancy[session] += 1
        else:
            status[block.block_id] = "denied"

    elapsed = time.perf_counter() - started
    granted_count = sum(1 for state in status.values() if state == "granted")
    return BaselineResult(
        status=status,
        stages=[StageSummary(stage_name, "HEURISTIC", granted_count, len(ordered_blocks), elapsed)],
        all_optimal=True,
        total_seconds=elapsed,
    )


def solve_fcfs(solve_input):
    """
    Baseline FCFS: Xáo trộn thứ tự đăng ký theo seed
    để mô phỏng thứ tự nộp đơn trước - sau và duyệt tuần tự theo sức chứa.
    """
    started = time.perf_counter()
    rng = random.Random(solve_input.seed)
    ordered_blocks = sorted(solve_input.blocks, key=lambda b: b.block_id)
    rng.shuffle(ordered_blocks)
    return _greedy_allocate(ordered_blocks, solve_input.capacity, "fcfs", started)


def solve_greedy(solve_input, prefer_long=True):
    """
    Baseline Greedy:
    - prefer_long=True (Long-first): Ưu tiên block dài nhất trước để tối đa hóa tỷ lệ lấp đầy.
    - prefer_long=False (Short-first): Ưu tiên block ngắn nhất trước để duyệt được nhiều yêu cầu nhất.
    Phá hòa ngẫu nhiên theo seed cố định.
    """
    started = time.perf_counter()
    rng = random.Random(solve_input.seed)
    tie_breaker = {b.block_id: rng.random() for b in sorted(solve_input.blocks, key=lambda b: b.block_id)}
    sign = -1 if prefer_long else 1
    ordered_blocks = sorted(
        solve_input.blocks,
        key=lambda b: (sign * b.length, tie_breaker[b.block_id]),
    )
    name = "greedy_long" if prefer_long else "greedy_short"
    return _greedy_allocate(ordered_blocks, solve_input.capacity, name, started)
