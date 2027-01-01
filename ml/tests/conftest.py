"""No test may see a run that is kept for tuning or for the test, also not by accident: whoever
knows its result could no longer choose freely."""

import json
from dataclasses import replace

import pytest

import evaluate
import simulate
import train
from replay import ScoreLimit

KEPT = {*range(2000, 2100), *range(3000, 3100)}


@pytest.fixture(scope="session", autouse=True)
def kept_seeds_are_out_of_reach():
    """For all tests, their fixtures and the processes that are copies of this one, as evaluate.py
    starts them. A new program (subprocess) is not covered: a test that starts one must see to it
    itself that it cannot simulate these seeds."""
    real = simulate.run

    def run(assumed: simulate.Assumptions, seed: int) -> list[simulate.Simulated]:
        if seed in KEPT:
            raise AssertionError(f"a test wanted to simulate the seed {seed}")
        return real(assumed, seed)

    simulate.run = run
    yield
    simulate.run = real


@pytest.fixture(scope="session")
def trial_files():
    """tuning.json and test.json as bytes, for the tests of the tables and charts. The first is the
    stored choice, and the second is made from three small training runs."""
    tuned = (evaluate.ROOT / evaluate.TUNING).read_bytes()
    stored = json.loads(tuned)["score_limits"]

    def limits(model, _):
        """Those of the stored choice, because working them out takes long."""
        of_model = stored["E" if model.sees_codes else "C"]
        return {each["percentile"]: ScoreLimit(each["score"], each["model"]) for each in of_model}

    small = replace(simulate.load(), packs=200, copied_packs=0.2)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(train, "limits", limits)
        tested = evaluate.testing(range(1010, 1013), tuned, small)
    return tuned, evaluate.as_bytes(tested)
