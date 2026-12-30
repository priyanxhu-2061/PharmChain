"""No test may see a run that is kept for tuning or for the test, also not by accident: whoever
knows its result could no longer choose freely."""

import pytest

import simulate

KEPT = {*range(2000, 2100), *range(3000, 3100)}


@pytest.fixture(scope="session", autouse=True)
def kept_seeds_are_out_of_reach():
    """For all tests, their fixtures and the processes that they start as copies of themselves."""
    real = simulate.run

    def run(assumed: simulate.Assumptions, seed: int) -> list[simulate.Simulated]:
        if seed in KEPT:
            raise AssertionError(f"a test wanted to simulate the seed {seed}")
        return real(assumed, seed)

    simulate.run = run
    yield
    simulate.run = real
