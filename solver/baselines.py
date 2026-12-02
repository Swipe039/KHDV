import time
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