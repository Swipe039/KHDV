import argparse
import csv
from collections import Counter
from pathlib import Path
from statistics import mean

from simulation.benchmark_scenarios import FIXED_CAPACITY
from simulation.csv_io import load_solve_input, read_timetable
from simulation.generate_scenarios import SCENARIOS


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", default="data/scenarios")
    parser.add_argument("--capacity", type=int, default=FIXED_CAPACITY)
    parser.add_argument("--csv-out", default="data/scenarios/scenario_stats.csv")
    args = parser.parse_args()

    base_dir = Path(args.data_dir)
    rows = []

    for label, num_students in SCENARIOS:
        ds_dir = base_dir / f"{label}_{num_students}"
        entries = read_timetable(ds_dir)
        inp = load_solve_input(ds_dir, capacity=args.capacity)

        total_students = len({sid for sid, _, _ in entries})
        reg_students = len({b.student_id for b in inp.blocks})
        demand = Counter(s for b in inp.blocks for s in b.sessions)
        mean_d = mean(demand.values()) if demand else 0.0
        peak_d = max(demand.values(), default=0)
        load_rho = mean_d / args.capacity if args.capacity > 0 else 0.0

        row = {
            "scenario": label,
            "total_students": total_students,
            "reg_students": reg_students,
            "reg_student_rate": round(reg_students / max(total_students, 1), 4),
            "total_blocks": len(inp.blocks),
            "total_vehicle_sessions": sum(demand.values()),
            "mean_demand": round(mean_d, 2),
            "peak_demand": peak_d,
            "capacity": args.capacity,
            "load_rho": round(load_rho, 2),
        }
        rows.append(row)
        print(
            f"[{label:11s}] N={row['total_students']:4d} | RegSV={row['reg_students']:4d} | "
            f"Blocks={row['total_blocks']:5d} | MeanDemand={row['mean_demand']:6.1f} | "
            f"Peak={row['peak_demand']:4d} | rho={row['load_rho']:.2f}"
        )

    out_path = Path(args.csv_out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    print(f"\nSaved: {out_path}")


if __name__ == "__main__":
    main()