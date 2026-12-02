import pytest

from solver.metrics import compute_metrics, format_metrics
from solver.solve import solve
from solver.types import Block, SolveInput
from tests.helpers import build_input, load_cases

CASES = load_cases()
CASE_BY_NAME = {case["name"]: case for case in CASES}


def small_input():
    blocks = (
        Block("X1", "X", ("S1", "S2")),
        Block("X2", "X", ("S3",)),
        Block("Y1", "Y", ("S1",)),
    )
    return SolveInput(blocks=blocks, capacity=1)


def test_hand_computed_metrics():
    metrics = compute_metrics(small_input(), {"X1": "granted", "X2": "granted", "Y1": "denied"})
    assert metrics.total_blocks == 3
    assert metrics.granted_blocks == 2
    assert metrics.total_students == 2
    assert metrics.students_with_none == 1
    assert metrics.students_fully_served == 1
    assert metrics.level_counts == (1, 1)
    assert metrics.min_ratio == pytest.approx(0.0)
    assert metrics.mean_ratio == pytest.approx(0.5)
    assert metrics.jain_index == pytest.approx(0.5)
    assert metrics.utilization == pytest.approx(1.0)
    assert metrics.full_sessions == 3
    assert metrics.total_sessions == 3
    assert metrics.peak_occupancy == 1
    assert metrics.feasible
    assert metrics.grant_rate_by_length == {1: pytest.approx(0.5), 2: pytest.approx(1.0)}


def test_infeasible_status_is_detected():
    status = {"X1": "granted", "X2": "denied", "Y1": "granted"}
    metrics = compute_metrics(small_input(), status)
    assert metrics.peak_occupancy == 2
    assert not metrics.feasible


def test_all_denied_metrics():
    status = {"X1": "denied", "X2": "denied", "Y1": "denied"}
    metrics = compute_metrics(small_input(), status)
    assert metrics.granted_blocks == 0
    assert metrics.students_with_none == 2
    assert metrics.level_counts == (0, 0)
    assert metrics.min_ratio == pytest.approx(0.0)
    assert metrics.jain_index == pytest.approx(1.0)
    assert metrics.utilization == pytest.approx(0.0)


def test_empty_input_metrics():
    metrics = compute_metrics(SolveInput(blocks=(), capacity=3), {})
    assert metrics.total_blocks == 0
    assert metrics.total_students == 0
    assert metrics.level_counts == ()
    assert metrics.utilization == pytest.approx(0.0)
    assert metrics.feasible


def test_status_must_match_blocks():
    with pytest.raises(ValueError):
        compute_metrics(small_input(), {"X1": "granted"})


def test_all_fit_case_utilization():
    solve_input = build_input(CASE_BY_NAME["all_fit"])
    result = solve(solve_input)
    metrics = compute_metrics(solve_input, result.status)
    assert metrics.granted_blocks == 3
    assert metrics.utilization == pytest.approx(7 / 8)
    assert metrics.full_sessions == 3


@pytest.mark.parametrize("case", CASES, ids=[case["name"] for case in CASES])
def test_metrics_agree_with_solve_result(case):
    solve_input = build_input(case)
    result = solve(solve_input)
    metrics = compute_metrics(solve_input, result.status)
    assert metrics.feasible
    assert metrics.peak_occupancy == max(result.occupancy.values(), default=0)
    assert list(metrics.level_counts[: len(result.fairness_levels)]) == [
        count for count in result.fairness_levels
    ][: len(metrics.level_counts)]


def test_format_has_one_line_per_group():
    text = format_metrics(compute_metrics(small_input(), {"X1": "granted", "X2": "granted", "Y1": "denied"}))
    assert len(text.splitlines()) == 7
    assert "feasible=True" in text


def test_grant_rate_by_requests():
    metrics = compute_metrics(small_input(), {"X1": "granted", "X2": "granted", "Y1": "denied"})
    assert metrics.grant_rate_by_requests == {1: pytest.approx(0.0), 2: pytest.approx(1.0)}