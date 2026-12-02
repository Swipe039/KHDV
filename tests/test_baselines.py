import pytest

from solver.baselines import solve_max_utilization
from solver.metrics import compute_metrics
from solver.solve import solve
from solver.types import Block, SolveInput
from tests.helpers import build_input, load_cases

CASES = load_cases()
CASE_IDS = [case["name"] for case in CASES]


def granted_length(solve_input, status):
    return sum(
        block.length for block in solve_input.blocks if status[block.block_id] == "granted"
    )


def conflict_input():
    blocks = (
        Block("X1", "X", ("S1",)),
        Block("X2", "X", ("S2",)),
        Block("Y1", "Y", ("S1", "S2", "S3")),
    )
    return SolveInput(blocks=blocks, capacity=1)


@pytest.mark.parametrize("case", CASES, ids=CASE_IDS)
def test_baseline_is_feasible(case):
    solve_input = build_input(case)
    result = solve_max_utilization(solve_input)
    assert result.all_optimal
    assert compute_metrics(solve_input, result.status).feasible


@pytest.mark.parametrize("case", CASES, ids=CASE_IDS)
def test_baseline_utilization_is_at_least_fairness_solution(case):
    solve_input = build_input(case)
    baseline = solve_max_utilization(solve_input)
    fair = solve(solve_input)
    assert granted_length(solve_input, baseline.status) >= granted_length(
        solve_input, fair.status
    )


def test_baseline_ignores_fairness():
    solve_input = conflict_input()
    baseline = solve_max_utilization(solve_input)
    fair = solve(solve_input)
    assert baseline.status == {"X1": "denied", "X2": "denied", "Y1": "granted"}
    assert fair.status == {"X1": "granted", "X2": "granted", "Y1": "denied"}
    assert compute_metrics(solve_input, baseline.status).students_with_none == 1
    assert compute_metrics(solve_input, fair.status).students_with_none == 1


def test_baseline_is_repeatable():
    solve_input = build_input(next(case for case in CASES if case["name"] == "random_tie_same_length"), seed=3)
    first = solve_max_utilization(solve_input)
    second = solve_max_utilization(solve_input)
    assert first.status == second.status


def test_empty_input():
    result = solve_max_utilization(SolveInput(blocks=(), capacity=2))
    assert result.status == {}
    assert result.all_optimal