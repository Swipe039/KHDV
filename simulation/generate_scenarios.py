import argparse
from collections import Counter
from pathlib import Path
from statistics import mean

from simulation.config import SimulationConfig
from simulation.csv_io import load_solve_input, write_dataset
from simulation.generator import generate_dataset

# 5 kịch bản (từ rất thấp tải đến rất cao tải)
SCENARIOS = [
    ("1_very_low", 1000),
    ("2_low", 1500),
    ("3_default", 2000),
    ("4_high", 2500),
    ("5_very_high", 3000),
]


def main():
    """Sinh và lưu ra 5 dataset gồm (timetable.csv, requests.csv) theo từng mức tải."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", default="data/scenarios")
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()

    config = SimulationConfig()
    base_dir = Path(args.out_dir)

    for label, num_students in SCENARIOS:
        ds_dir = base_dir / f"{label}_{num_students}"
        entries, requests = generate_dataset(num_students, config=config, seed=args.seed)
        write_dataset(ds_dir, entries, requests)

        # in thống kê tóm tắt dữ liệu vừa sinh để kiểm tra nhanh
        inp = load_solve_input(ds_dir, capacity=0)
        demand = Counter(s for b in inp.blocks for s in b.sessions)
        reg_students = len({b.student_id for b in inp.blocks})
        print(
            f"[{label}] dir={ds_dir} | total_students={num_students} | "
            f"reg_students={reg_students} | blocks={len(inp.blocks)} | "
            f"mean_demand={mean(demand.values()):.1f} | peak_demand={max(demand.values())}"
        )


if __name__ == "__main__":
    main()