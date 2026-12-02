from collections import Counter
from dataclasses import dataclass

@dataclass(frozen=True)
class SolveMetrics:
    total_blocks: int
    granted_blocks: int
    total_students: int
    students_with_none: int
    students_fully_served: int
    level_counts: tuple[int, ...]
    min_ratio: float
    mean_ratio: float
    jain_index: float
    utilization: float
    full_sessions: int
    total_sessions: int
    peak_occupancy: int
    feasible: bool
    grant_rate_by_length: dict[int, float]
    grant_rate_by_requests: dict[int, float]


def student_totals(blocks, granted_ids):
    totals = {}
    for block in blocks:
        requested, granted = totals.get(block.student_id, (0, 0))
        totals[block.student_id] = (
            requested + 1,
            granted + (1 if block.block_id in granted_ids else 0)
        )
    return totals


def occupancy_from_status(blocks, granted_ids):
    occupancy = {session: 0 for block in blocks for session in block.sessions}

    for block in blocks:
        if block.block_id in granted_ids:
            for session in block.sessions:
                occupancy[session] += 1
    return occupancy


def jain_index(values):
    """
    Hàm tính chỉ số Jain
    """
    total = sum(values)
    squares = sum(value * value for value in values)
    if squares == 0:
        return 1.0
    return total * total / (len(values) * squares)


def grant_rates_by_length(blocks, granted_ids):
    requested = Counter(block.length for block in blocks)
    granted = Counter(block.length for block in blocks if block.block_id in granted_ids)
    return {length: granted[length] / requested[length] for length in sorted(requested)}


def grant_rates_by_requested(totals):
    requested_sum = Counter()
    granted_sum = Counter()
    for requested, granted in totals.values():
        requested_sum[requested] += requested
        granted_sum[requested] += granted
    return {
        requested: granted_sum[requested] / requested_sum[requested]
        for requested in sorted(requested_sum)
    }


def compute_metrics(solve_input, status):
    blocks = solve_input.blocks
    capacity = solve_input.capacity
    if set(status) != {block.block_id for block in blocks}:
        raise ValueError("status does not match blocks")
    granted_ids = {block_id for block_id, state in status.items() if state == "granted"}

    totals = student_totals(blocks, granted_ids)
    ratios = [granted / requested for requested, granted in totals.values()]
    max_requested = max((requested for requested, _ in totals.values()), default=0)
    level_counts = tuple(
        sum(1 for _, granted in totals.values() if granted >= level)
        for level in range(1, max_requested + 1)
    )

    occupancy = occupancy_from_status(blocks, granted_ids)
    peak = max(occupancy.values(), default=0)
    capacity_total = capacity * len(occupancy)
    utilization = sum(occupancy.values()) / capacity_total if capacity_total > 0 else 0.0

    return SolveMetrics(
        total_blocks=len(blocks),
        granted_blocks=len(granted_ids),
        total_students=len(totals),
        students_with_none=sum(1 for _, granted in totals.values() if granted == 0),
        students_fully_served=sum(
            1 for requested, granted in totals.values() if granted == requested
        ),
        level_counts=level_counts,
        min_ratio=min(ratios, default=1.0),
        mean_ratio=sum(ratios) / len(ratios) if ratios else 1.0,
        jain_index=jain_index(ratios) if ratios else 1.0,
        utilization=utilization,
        full_sessions=sum(1 for count in occupancy.values() if count >= capacity),
        total_sessions=len(occupancy),
        peak_occupancy=peak,
        feasible=peak <= capacity,
        grant_rate_by_length=grant_rates_by_length(blocks, granted_ids),
        grant_rate_by_requests=grant_rates_by_requested(totals),
    )


def format_metrics(metrics):
    rates = " ".join(
        f"{length}:{rate:.3f}" for length, rate in metrics.grant_rate_by_length.items()
    )
    granted_share = metrics.granted_blocks / max(metrics.total_blocks, 1)
    request_rates = " ".join(
        f"{count}:{rate:.3f}" for count, rate in metrics.grant_rate_by_requests.items()
    )
    lines = [
        (
            f"blocks granted={metrics.granted_blocks}/{metrics.total_blocks} "
            f"({granted_share:.1%})"
        ),
        (
            f"students={metrics.total_students} with_none={metrics.students_with_none} "
            f"fully_served={metrics.students_fully_served}"
        ),
        f"level_counts={list(metrics.level_counts)}",
        (
            f"ratio min={metrics.min_ratio:.3f} mean={metrics.mean_ratio:.3f} "
            f"jain={metrics.jain_index:.4f}"
        ),
        (
            f"utilization={metrics.utilization:.1%} "
            f"full_sessions={metrics.full_sessions}/{metrics.total_sessions} "
            f"peak={metrics.peak_occupancy} feasible={metrics.feasible}"
        ),
        f"grant_rate_by_length={rates}",
        f"grant_rate_by_requests={request_rates}",
    ]
    return "\n".join(lines)