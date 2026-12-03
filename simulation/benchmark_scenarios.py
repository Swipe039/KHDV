import argparse
import csv
from collections import Counter
from pathlib import Path
from statistics import mean

from simulation.csv_io import load_solve_input
from simulation.generate_scenarios import SCENARIOS
from solver.baselines import solve_fcfs, solve_greedy
from solver.metrics import compute_metrics
from solver.solve import solve
from solver.types import SolveConfig

# Sức chứa cố định tính được từ mốc 75% * 647 của kịch bản mặc định 2000 SV
FIXED_CAPACITY = 486


def evaluate_algorithm(scenario_label, num_students, load_rho, algo_name, solve_input, status, seconds):
    """Tính toán bộ chỉ số đánh giá và trả về dictionary phục vụ in bảng & xuất CSV"""
    m = compute_metrics(solve_input, status)
    starved_rate = m.students_with_none / max(m.total_students, 1)
    return {
        "scenario": scenario_label,
        "students": num_students,
        "load_rho": round(load_rho, 2),
        "algorithm": algo_name,
        "utilization": round(m.utilization, 4),
        "jain_index": round(m.jain_index, 4),
        "starved_students": m.students_with_none,
        "starved_rate": round(starved_rate, 4),
        "min_ratio": round(m.min_ratio, 4),
        "mean_ratio": round(m.mean_ratio, 4),
        "runtime_sec": round(seconds, 2),
    }


def main():
    """Đọc 5 dataset kịch bản, chạy so sánh CP-SAT với 3 Baselines và xuất kết quả."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", default="data/scenarios")
    parser.add_argument("--capacity", type=int, default=FIXED_CAPACITY)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--time-limit", type=float, default=180.0)
    parser.add_argument("--csv-out", default="data/scenarios/benchmark_results.csv")
    args = parser.parse_args()

    base_dir = Path(args.data_dir)
    config = SolveConfig(total_time_limit=args.time_limit)
    rows = []

    for label, num_students in SCENARIOS:
        ds_dir = base_dir / f"{label}_{num_students}"
        inp = load_solve_input(ds_dir, capacity=args.capacity, seed=args.seed)
        demand = Counter(s for b in inp.blocks for s in b.sessions)
        mean_d = mean(demand.values())
        load_rho = mean_d / args.capacity  # Hệ số quá tải = nhu cầu TB / sức chứa cố định

        print(
            f"\n=== {label} (N={num_students} | MeanDemand={mean_d:.1f} | "
            f"Capacity={args.capacity} | Load rho={load_rho:.2f}) ==="
        )
        algorithms = [
            ("FCFS", solve_fcfs(inp)),
            ("Greedy (Long-first)", solve_greedy(inp, prefer_long=True)),
            ("Greedy (Short-first)", solve_greedy(inp, prefer_long=False)),
            ("CP-SAT", solve(inp, config)),
        ]
        for algo_name, result in algorithms:
            row = evaluate_algorithm(
                label, num_students, load_rho, algo_name, inp, result.status, result.total_seconds
            )
            rows.append(row)
            print(
                f"  {algo_name:20s} | Util={row['utilization']:6.1%} | Jain={row['jain_index']:.4f} | "
                f"Starved={row['starved_students']:4d} ({row['starved_rate']:5.1%}) | "
                f"Min_Ratio={row['min_ratio']:.3f} | Mean_Ratio={row['mean_ratio']:.3f} | "
                f"Time={row['runtime_sec']:6.2f}s"
            )

    # Lưu kết quả ra file CSV để tiện vẽ biểu đồ hoặc đưa vào báo cáo
    if args.csv_out and rows:
        out_path = Path(args.csv_out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with open(out_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)
        print(f"\nĐã xuất bảng kết quả ra: {out_path}")


if __name__ == "__main__":
    main()