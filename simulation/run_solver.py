import argparse
import csv
from pathlib import Path

from simulation.benchmark_scenarios import FIXED_CAPACITY
from simulation.csv_io import load_solve_input
from solver.metrics import compute_metrics, format_metrics, student_totals
from solver.solve import solve
from solver.types import SolveConfig


def export_results(out_dir, solve_input, result):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    with open(out_dir / "schedule_results.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["block_id", "student_id", "sessions", "length", "status"])
        for block in solve_input.blocks:
            writer.writerow([
                block.block_id,
                block.student_id,
                "|".join(block.sessions),
                block.length,
                result.status[block.block_id],
            ])

    granted_ids = {bid for bid, st in result.status.items() if st == "granted"}
    totals = student_totals(solve_input.blocks, granted_ids)
    with open(out_dir / "student_summary.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["student_id", "requested_blocks", "granted_blocks", "ratio"])
        for sid in sorted(totals):
            req, gr = totals[sid]
            writer.writerow([sid, req, gr, round(gr / req, 4)])

    with open(out_dir / "session_occupancy.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["session_id", "occupancy", "capacity", "utilization"])
        for session_id in sorted(result.occupancy):
            occ = result.occupancy[session_id]
            util = round(occ / solve_input.capacity, 4) if solve_input.capacity > 0 else 0.0
            writer.writerow([session_id, occ, solve_input.capacity, util])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--capacity", type=int, default=FIXED_CAPACITY)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--time-limit", type=float, default=180.0)
    args = parser.parse_args()

    inp = load_solve_input(args.data_dir, capacity=args.capacity, seed=args.seed)
    result = solve(inp, SolveConfig(total_time_limit=args.time_limit))
    metrics = compute_metrics(inp, result.status)

    print(format_metrics(metrics))
    export_results(args.out_dir, inp, result)
    print(f"\nExported results to: {args.out_dir}")


if __name__ == "__main__":
    main()