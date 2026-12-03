import pytest

from solver.baselines import solve_fcfs, solve_greedy
from solver.metrics import compute_metrics
from solver.solve import solve
from solver.types import Block, SolveInput
from tests.helpers import build_input, load_cases

CASES = load_cases()
CASE_IDS = [case["name"] for case in CASES]

# Danh sách 3 bộ giải baseline dùng chung cho các test cases
BASELINE_SOLVERS = [
    ("fcfs", solve_fcfs),
    ("greedy_long", lambda inp: solve_greedy(inp, prefer_long=True)),
    ("greedy_short", lambda inp: solve_greedy(inp, prefer_long=False)),
]


@pytest.mark.parametrize("case", CASES, ids=CASE_IDS)
@pytest.mark.parametrize("algo_name, solver_fn", BASELINE_SOLVERS, ids=[b[0] for b in BASELINE_SOLVERS])
def test_baselines_are_feasible_and_complete(case, algo_name, solver_fn):
    """Kiểm tra mọi baseline đều trả về trạng thái hợp lệ cho từng block và không vượt sức chứa"""
    solve_input = build_input(case)
    result = solver_fn(solve_input)

    assert result.all_optimal
    assert result.stages[0].name == algo_name
    assert set(result.status) == {block.block_id for block in solve_input.blocks}
    assert set(result.status.values()) <= {"granted", "denied"}
    assert compute_metrics(solve_input, result.status).feasible


def test_greedy_long_vs_short_preference():
    """Kiểm chứng sự khác biệt của greedy: Long-first ưu tiên tổng ca dài, Short-first ưu tiên số lượng yêu cầu"""
    # Y1 dài 3 ca xung đột với hai block ngắn X1, X2 (mỗi block 1 ca) khi sức chứa C = 1
    blocks = (
        Block("X1", "SV_X", ("S1",)),
        Block("X2", "SV_X", ("S2",)),
        Block("Y1", "SV_Y", ("S1", "S2", "S3")),
    )
    solve_input = SolveInput(blocks=blocks, capacity=1)

    long_res = solve_greedy(solve_input, prefer_long=True)
    short_res = solve_greedy(solve_input, prefer_long=False)

    assert long_res.status == {"X1": "denied", "X2": "denied", "Y1": "granted"}
    assert short_res.status == {"X1": "granted", "X2": "granted", "Y1": "denied"}


def test_baselines_ignore_fairness_compared_to_cpsat():
    """Kiểm chứng Greedy Long-first có thể làm cho sinh viên ko dc granted block nào, trong khi CP-SAT bảo vệ tỷ lệ tối thiểu."""
    # SV_A đăng ký 1 block dài 3 ca; SV_B và SV_C mỗi người đăng ký 1 block 2 ca (C = 1)
    blocks = (
        Block("A1", "SV_A", ("S1", "S2", "S3")),
        Block("B1", "SV_B", ("S1", "S2")),
        Block("C1", "SV_C", ("S3", "S4")),
    )
    solve_input = SolveInput(blocks=blocks, capacity=1)

    greedy_long = solve_greedy(solve_input, prefer_long=True)
    cpsat = solve(solve_input)

    greedy_metrics = compute_metrics(solve_input, greedy_long.status)
    cpsat_metrics = compute_metrics(solve_input, cpsat.status)

    # Greedy Long-first chọn A1 (3 ca) và bỏ đói hoàn toàn SV_B, SV_C (2 sinh viên bị từ chối)
    assert greedy_long.status == {"A1": "granted", "B1": "denied", "C1": "denied"}
    assert greedy_metrics.students_with_none == 2
    assert greedy_metrics.min_ratio == pytest.approx(0.0)

    # CP-SAT Ratio Max-Min chấp nhận hy sinh 1 phần độ dài để nâng sàn công bằng (chỉ 1 người bị từ chối thay vì 2)
    assert cpsat_metrics.students_with_none < greedy_metrics.students_with_none
    assert cpsat_metrics.jain_index > greedy_metrics.jain_index


@pytest.mark.parametrize("_, solver_fn", BASELINE_SOLVERS, ids=[b[0] for b in BASELINE_SOLVERS])
def test_baselines_are_repeatable_and_seed_dependent(_, solver_fn):
    """Đảm bảo cùng một seed cho kết quả tái lập, và thay đổi seed sẽ phá hòa công bằng giữa các đơn đồng hạng."""
    tie_case = next(case for case in CASES if case["name"] == "random_tie_same_length")

    first = solver_fn(build_input(tie_case, seed=7))
    second = solver_fn(build_input(tie_case, seed=7))
    assert first.status == second.status

    # Chạy qua nhiều seed khác nhau để xác nhận cả P1 và Q1 đều có cơ hội được duyệt
    winners = set()
    for seed in range(20):
        res = solver_fn(build_input(tie_case, seed=seed))
        winners.update(bid for bid, state in res.status.items() if state == "granted")
    assert winners == {"P1", "Q1"}


@pytest.mark.parametrize("_, solver_fn", BASELINE_SOLVERS, ids=[b[0] for b in BASELINE_SOLVERS])
def test_baselines_edge_cases(_, solver_fn):
    """Kiểm tra trường hợp biên: đầu vào rỗng hoặc sức chứa bãi đỗ bằng 0"""
    empty_res = solver_fn(SolveInput(blocks=(), capacity=2))
    assert empty_res.status == {}
    assert empty_res.all_optimal

    zero_cap_input = SolveInput(blocks=(Block("B1", "SV_1", ("T2-1", "T2-2")),), capacity=0)
    zero_res = solver_fn(zero_cap_input)
    assert zero_res.status == {"B1": "denied"}