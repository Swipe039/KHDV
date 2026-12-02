import sys

from simulation.csv_io import load_solve_input
from simulation.experiments.demand_stats import session_demand
from simulation.experiments.measure_fairness import resolve_capacity
from solver.baselines import solve_max_utilization
from solver.metrics import compute_metrics, format_metrics
from solver.solve import solve


def main():
    directory = sys.argv[1]
    spec = sys.argv[2]
    seed = int(sys.argv[3]) if len(sys.argv) > 3 else 0
    base_input = load_solve_input(directory, capacity=0)
    capacity = resolve_capacity(session_demand(base_input.blocks), spec)
    solve_input = load_solve_input(directory, capacity=capacity, seed=seed)

    fair = solve(solve_input)
    baseline = solve_max_utilization(solve_input)
    fair_metrics = compute_metrics(solve_input, fair.status)
    base_metrics = compute_metrics(solve_input, baseline.status)

    print(f"spec={spec} capacity={capacity}")
    print(
        f"leximin: all_optimal={fair.all_optimal} seconds={fair.total_seconds:.1f}"
    )
    print(format_metrics(fair_metrics))
    print(
        f"max_utilization: all_optimal={baseline.all_optimal} "
        f"seconds={baseline.total_seconds:.1f}"
    )
    print(format_metrics(base_metrics))
    print(
        f"delta granted_blocks={base_metrics.granted_blocks - fair_metrics.granted_blocks} "
        f"utilization={base_metrics.utilization - fair_metrics.utilization:+.2%} "
        f"with_none={base_metrics.students_with_none - fair_metrics.students_with_none} "
        f"min_ratio={base_metrics.min_ratio - fair_metrics.min_ratio:+.3f} "
        f"jain={base_metrics.jain_index - fair_metrics.jain_index:+.4f}"
    )


if __name__ == "__main__":
    main()