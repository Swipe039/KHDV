import argparse
import csv
from pathlib import Path

import matplotlib.pyplot as plt

# Nhãn hiển thị tiếng Việt cho 5 kịch bản trên trục hoành
SCENARIO_LABELS = {
    "1_very_low": "Rất thấp\n(1000 SV)",
    "2_low": "Thấp\n(1500 SV)",
    "3_default": "Mặc định\n(2000 SV)",
    "4_high": "Cao\n(2500 SV)",
    "5_very_high": "Rất cao\n(3000 SV)",
}

# Bảng màu phân biệt rõ ràng & thân thiện với in ấn/người mù màu
STYLE = {
    "FCFS": {"color": "#6c757d", "marker": "o", "lw": 1.8},
    "Greedy (Long-first)": {"color": "#d95f02", "marker": "s", "lw": 1.8},
    "Greedy (Short-first)": {"color": "#7570b3", "marker": "^", "lw": 1.8},
    "CP-SAT": {"color": "#1b9e77", "marker": "D", "lw": 2.6},
}


def load_rows(csv_path):
    """Đọc file benchmark_results.csv và ép kiểu số cho các cột chỉ số."""
    with open(csv_path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        r["students"] = int(r["students"])
        r["load_rho"] = float(r["load_rho"])
        for col in ("utilization", "jain_index", "starved_rate", "min_ratio", "mean_ratio", "runtime_sec"):
            r[col] = float(r[col])
    return rows


def plot_metric_line(ax, rows, scenarios, x_labels, metric_key, title, ylabel, ylim, scale=1.0, legend_loc="best"):
    """Vẽ biểu đồ đường so sánh các thuật toán trên 5 kịch bản."""
    x = list(range(len(scenarios)))
    for algo, st in STYLE.items():
        algo_map = {r["scenario"]: r[metric_key] * scale for r in rows if r["algorithm"] == algo}
        y_vals = [algo_map[s] for s in scenarios]
        ax.plot(x, y_vals, label=algo, color=st["color"], marker=st["marker"], linewidth=st["lw"], markersize=7)

    ax.set_title(title, fontweight="bold", fontsize=11)
    ax.set_ylabel(ylabel)
    ax.set_ylim(*ylim)
    ax.set_xticks(x)
    ax.set_xticklabels(x_labels, fontsize=8.5)
    ax.grid(True, linestyle="--", alpha=0.4)
    ax.legend(loc=legend_loc, fontsize=8.5)


def plot_starvation_bars(ax, rows, scenarios, x_labels):
    """Vẽ biểu đồ cột nhóm thể hiện tỷ lệ sinh viên bị từ chối hoàn toàn (%)."""
    x = list(range(len(scenarios)))
    algos = list(STYLE.keys())
    width = 0.2

    for idx, algo in enumerate(algos):
        algo_map = {r["scenario"]: r["starved_rate"] * 100.0 for r in rows if r["algorithm"] == algo}
        y_vals = [algo_map[s] for s in scenarios]
        positions = [xi + (idx - 1.5) * width for xi in x]
        bars = ax.bar(positions, y_vals, width=width, label=algo, color=STYLE[algo]["color"])
        
        if algo == "CP-SAT":
            for bar in bars:
                ax.text(
                    bar.get_x() + bar.get_width() / 2, 0.3, "0%",
                    ha="center", va="bottom", fontsize=8, fontweight="bold", color=STYLE[algo]["color"],
                )

    ax.set_title("2. Tỷ lệ sinh viên bị từ chối hoàn toàn (Starvation Rate)", fontweight="bold", fontsize=11)
    ax.set_ylabel("Tỷ lệ sinh viên bị bỏ đói (%)")
    ax.set_ylim(0, 16.5)
    ax.set_xticks(x)
    ax.set_xticklabels(x_labels, fontsize=8.5)
    ax.grid(True, axis="y", linestyle="--", alpha=0.4)
    ax.legend(loc="upper left", fontsize=8.5)


def main():
    """Đọc CSV kết quả benchmark và xuất bộ biểu đồ PNG"""
    parser = argparse.ArgumentParser()
    parser.add_argument("--csv-in", default="data/scenarios/benchmark_results.csv")
    parser.add_argument("--out-dir", default="data/scenarios/charts")
    args = parser.parse_args()

    rows = load_rows(args.csv_in)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # Lấy danh sách kịch bản theo đúng thứ tự quy mô sinh viên
    seen = {}
    for r in sorted(rows, key=lambda item: item["students"]):
        seen[r["scenario"]] = r["load_rho"]
    scenarios = list(seen.keys())
    x_labels = [f"{SCENARIO_LABELS.get(s, s)}\nρ={seen[s]:.2f}" for s in scenarios]

    # 1. Xuất bảng tổng hợp 4 biểu đồ (2x2)
    fig, axes = plt.subplots(2, 2, figsize=(14, 9.5), dpi=200)
    plot_metric_line(
        axes[0, 0], rows, scenarios, x_labels,
        metric_key="jain_index", title="1. Chỉ số công bằng Jain (Jain's Fairness Index)",
        ylabel="Chỉ số Jain (0 -> 1)", ylim=(0.65, 1.03), legend_loc="lower left",
    )
    plot_starvation_bars(axes[0, 1], rows, scenarios, x_labels)
    plot_metric_line(
        axes[1, 0], rows, scenarios, x_labels,
        metric_key="min_ratio", title="3. Tỷ lệ đáp ứng tối thiểu (Min Satisfaction Ratio)",
        ylabel="Tỷ lệ min(g_i / d_i)", ylim=(-0.05, 1.08), legend_loc="upper right",
    )
    plot_metric_line(
        axes[1, 1], rows, scenarios, x_labels,
        metric_key="utilization", title="4. Tỷ lệ lấp đầy bãi đỗ xe (Parking Utilization)",
        ylabel="Tỷ lệ lấp đầy (%)", ylim=(60, 104), scale=100.0, legend_loc="lower right",
    )

    fig.suptitle(
        "Đánh giá hiệu năng lập lịch đỗ xe máy trên 5 kịch bản tải (Sức chứa cố định C = 486 chỗ)",
        fontsize=13, fontweight="bold", y=0.99,
    )
    plt.tight_layout(rect=[0, 0, 1, 0.96])
    dashboard_path = out_dir / "benchmark_dashboard.png"
    fig.savefig(dashboard_path, dpi=200)
    plt.close(fig)

    # 2. Xuất thêm 4 file ảnh đơn lẻ
    single_specs = [
        ("chart_1_jain.png", "line", "jain_index", "Chỉ số công bằng Jain", "Chỉ số Jain", (0.65, 1.03), 1.0, "lower left"),
        ("chart_2_starvation.png", "bar", None, None, None, None, None, None),
        ("chart_3_min_ratio.png", "line", "min_ratio", "Tỷ lệ đáp ứng tối thiểu (Min Ratio)", "min(g_i / d_i)", (-0.05, 1.08), 1.0, "upper right"),
        ("chart_4_utilization.png", "line", "utilization", "Tỷ lệ lấp đầy bãi đỗ xe (%)", "Tỷ lệ lấp đầy (%)", (60, 104), 100.0, "lower right"),
    ]
    for filename, kind, key, title, ylabel, ylim, scale, loc in single_specs:
        fig_s, ax_s = plt.subplots(figsize=(7.5, 4.8), dpi=200)
        if kind == "bar":
            plot_starvation_bars(ax_s, rows, scenarios, x_labels)
        else:
            plot_metric_line(ax_s, rows, scenarios, x_labels, key, title, ylabel, ylim, scale, loc)
        plt.tight_layout()
        fig_s.savefig(out_dir / filename, dpi=200)
        plt.close(fig_s)

    print(f"Đã xuất toàn bộ biểu đồ vào thư mục: {out_dir}")


if __name__ == "__main__":
    main()