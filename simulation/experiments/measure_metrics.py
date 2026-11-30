import sys

from simulation.csv_io import load_solve_input
from simulation.experiments.demand_stats import session_demand
from simulation.experiments.measure_fairness import resolve_capacity
from solver.metrics import compute_metrics, format_metrics
from solver.solve import solve
from solver.types import SolveConfig


def main():
    directory = sys.argv[1]
    spec = sys.argv[2]
    seed = int(sys.argv[3]) if len(sys.argv) > 3 else 0
    base_input = load_solve_input(directory, capacity=0)
    capacity = resolve_capacity(session_demand(base_input.blocks), spec)
    solve_input = load_solve_input(directory, capacity=capacity, seed=seed)
    result = solve(solve_input, SolveConfig())
    print(f"spec={spec} capacity={capacity} all_optimal={result.all_optimal} seconds={result.total_seconds:.1f}")
    print(format_metrics(compute_metrics(solve_input, result.status)))


if __name__ == "__main__":
    main()