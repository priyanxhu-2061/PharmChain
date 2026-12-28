"""The anomaly score, read from model.json. scikit-learn made the expected scores in docs/."""

import json
import math
from copy import deepcopy
from pathlib import Path

import pytest

from app.detection import features, forest

VECTORS_FILE = Path(__file__).parents[2] / "docs" / "score-vectors.json"
VECTORS = json.loads(VECTORS_FILE.read_text())

# One question, "scans at most 0.1?", with 1 pack of 4 on the left and 3 on the right.
SMALL = {
    "format": 1,
    "features": list(features.NAMES),
    "limit": 0.5,
    "samples": 4,
    "trees": [
        {
            "feature": [0, -2, -2],
            "threshold": [0.1, -2.0, -2.0],
            "left": [1, -1, -1],
            "right": [2, -1, -1],
            "samples": [4, 1, 3],
        }
    ],
}


def c(count: int) -> float:
    return 2 * (math.log(count - 1) + 0.5772156649015329) - 2 * (count - 1) / count


LEFT, RIGHT = 2 ** (-1 / c(4)), 2 ** (-(1 + c(3)) / c(4))


def row(scans: float) -> list[float]:
    return [scans, *[0.0] * 7]


@pytest.fixture
def load(tmp_path):
    def write_and_load(model) -> forest.Forest:
        file = tmp_path / "model.json"
        file.write_text(model if isinstance(model, str) else json.dumps(model))
        return forest.load(file)

    return write_and_load


@pytest.fixture(scope="module")
def stored() -> forest.Forest:
    return forest.load(forest.MODEL)


# --- The stored model ---


def test_the_vectors_belong_to_the_stored_model(stored):
    assert VECTORS["model"] == stored.version
    assert len(VECTORS["vectors"]) >= 50


@pytest.mark.parametrize("vector", VECTORS["vectors"], ids=lambda vector: vector["name"])
def test_matches_scikit_learn(stored, vector):
    assert stored.score(vector["row"]) == pytest.approx(vector["score"], abs=1e-9)


def test_the_limit_is_a_score(stored):
    assert 0 < stored.limit < 1


# --- A forest worked out by hand ---


def test_a_small_forest_worked_out_by_hand(load):
    small = load(SMALL)
    assert small.score(row(0.0)) == pytest.approx(LEFT)
    assert small.score(row(1.0)) == pytest.approx(RIGHT)
    # Alone after one question is more unusual than still being with two others.
    assert 0 < RIGHT < LEFT < 1
    assert small.limit == 0.5


def test_the_mean_is_taken_over_the_trees(load):
    # In the second tree everything goes right.
    second = {**SMALL["trees"][0], "threshold": [-1.0, -2.0, -2.0]}
    both = load({**SMALL, "trees": [*SMALL["trees"], second]})
    assert both.score(row(0.0)) == pytest.approx(2 ** (-(1 + 1 + c(3)) / 2 / c(4)))


def test_a_value_on_the_edge_goes_as_in_scikit_learn(load):
    # The 32-bit float next to 0.1 is a little larger than the 64-bit 0.1: to the right.
    assert load(SMALL).score(row(0.1)) == pytest.approx(RIGHT)
    # The one next to 0.7 is a little smaller. So a value just above the threshold goes left.
    model = deepcopy(SMALL)
    model["trees"][0]["threshold"][0] = 0.7
    assert load(model).score(row(math.nextafter(0.7, 1))) == pytest.approx(LEFT)
    # Exactly the threshold goes left.
    model["trees"][0]["threshold"][0] = 0.5
    assert load(model).score(row(0.5)) == pytest.approx(LEFT)


def test_the_version_names_the_trees(load):
    first = load(SMALL).version
    assert len(first) == 12
    assert load({**SMALL, "limit": 0.6}).version == first
    changed = deepcopy(SMALL)
    changed["trees"][0]["threshold"][0] = 0.2
    assert load(changed).version != first


@pytest.mark.parametrize("count", [0, 7, 9])
def test_a_row_of_another_length_is_refused(load, count):
    with pytest.raises(ValueError):
        load(SMALL).score([0.0] * count)


@pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf, 1e39])
def test_a_value_that_is_not_finite_is_refused(load, value):
    # 1e39 is too large for 32 bits. No comparison with such a value would mean anything.
    with pytest.raises(ValueError):
        load(SMALL).score([*[0.0] * 7, value])


# --- A file that does not fit ---


def test_another_format_or_other_features_are_refused(load):
    names = list(features.NAMES)
    for changed in (
        {"format": 2},
        {"format": None},
        {"features": names[:-1]},
        {"features": [*names[:-1], "sale"]},
        {"features": names[::-1]},
    ):
        with pytest.raises(ValueError):
            load({**SMALL, **changed})


@pytest.mark.parametrize("name", SMALL)
def test_a_missing_part_is_refused(load, name):
    with pytest.raises(ValueError):
        load({key: value for key, value in SMALL.items() if key != name})


@pytest.mark.parametrize(
    "text", ["", "{", "[]", "null", "1", '"format"', '{"format": 1}'], ids=repr
)
def test_a_file_that_is_no_model_is_refused(load, text):
    with pytest.raises(ValueError):
        load(text)


@pytest.mark.parametrize(
    "changed",
    [
        {"limit": math.nan},
        {"limit": math.inf},
        {"limit": 0.0},
        {"limit": 1.0},
        {"limit": -0.5},
        {"limit": "0.5"},
        {"limit": None},
        {"samples": 1},
        {"samples": 4.0},
        {"samples": "4"},
        {"trees": []},
        {"trees": None},
        {"trees": [None]},
        {"trees": [{}]},
    ],
    ids=str,
)
def test_a_broken_value_is_refused(load, changed):
    with pytest.raises(ValueError):
        load({**SMALL, **changed})


@pytest.mark.parametrize(
    ("name", "values"),
    [
        ("feature", [0, -2]),
        ("feature", [8, -2, -2]),
        ("feature", [-1, -2, -2]),
        ("feature", [0.0, -2, -2]),
        ("feature", None),
        ("threshold", [0.1, -2.0]),
        ("threshold", [math.nan, -2.0, -2.0]),
        ("threshold", [math.inf, -2.0, -2.0]),
        ("threshold", ["0.1", -2.0, -2.0]),
        ("left", [1, -1]),
        ("left", [0, -1, -1]),  # would go round for ever
        ("left", [1, 0, -1]),
        ("left", [3, -1, -1]),
        ("left", [-1, -1, -1]),  # a leaf with a child
        ("left", [-2, -1, -1]),
        ("left", [1.0, -1, -1]),
        ("right", [0, -1, -1]),
        ("right", [3, -1, -1]),
        ("right", [-1, -1, -1]),
        ("samples", [4, 1]),
        ("samples", [4, 0, 3]),
        ("samples", [4, 1, 3.0]),
        ("samples", [4, 1, 5]),
    ],
)
def test_a_broken_tree_is_refused(load, name, values):
    model = deepcopy(SMALL)
    model["trees"][0][name] = values
    with pytest.raises(ValueError):
        load(model)


def test_a_tree_without_nodes_is_refused(load):
    with pytest.raises(ValueError):
        load({**SMALL, "trees": [{name: [] for name in SMALL["trees"][0]}]})
