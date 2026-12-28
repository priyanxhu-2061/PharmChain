"""Trains the anomaly score on simulated packs and writes it as JSON for the API, with scores by
scikit-learn that the tests of the API compare with. Says nothing about how good the model is: that
is measured with other seeds.
"""

import hashlib
import json
from collections.abc import Sequence
from math import nextafter
from pathlib import Path

import numpy
import sklearn
from sklearn.ensemble import IsolationForest

import simulate
from app.detection import features, forest

MODEL = forest.MODEL
VECTORS = Path(__file__).parents[1] / "docs" / "score-vectors.json"

SEEDS = range(1000, 1005)
TREES, SAMPLES, RANDOM_STATE = 100, 256, 7
# One in a hundred honest packs of the training is above the limit.
LIMIT_PERCENTILE = 99
# Rows of the training, and rows next to a threshold, that go into the vectors.
USUAL_VECTORS, EDGE_VECTORS = 40, 20


def checked_packs(assumed: simulate.Assumptions, seeds: Sequence[int]) -> list[simulate.Simulated]:
    """The packs that somebody checked. Refuses seeds that are kept for tuning or for the test."""
    for seed in seeds:
        if seed not in simulate.seeds("training"):
            raise ValueError(f"seed {seed} is not for training")
    return [each for seed in seeds for each in simulate.run(assumed, seed) if each.pack.checks]


def row(simulated: simulate.Simulated) -> list[float]:
    """What is known of the pack at its last check."""
    return features.of(simulated.pack, simulated.pack.checks[-1].at)


def train(model_file: Path, vectors_file: Path) -> int:
    """Writes both files and returns the number of rows."""
    packs = checked_packs(simulate.load(), SEEDS)
    rows = [row(each) for each in packs]
    # The model is not told which packs are copied.
    trained = IsolationForest(n_estimators=TREES, max_samples=SAMPLES, random_state=RANDOM_STATE)
    trained.fit(rows)
    honest = [values for values, each in zip(rows, packs, strict=True) if not each.copied]
    model = {
        "format": forest.FORMAT,
        "training": {
            "data": "simulated packs, no real ones",
            "seeds": list(SEEDS),
            "rows": len(rows),
            "scikit_learn": sklearn.__version__,
            "random_state": RANDOM_STATE,
            "assumptions_sha256": sha256(simulate.FILE),
        },
        "features": list(features.NAMES),
        "limit": float(numpy.percentile(scores(trained, honest), LIMIT_PERCENTILE)),
        "samples": trained.max_samples_,
        "trees": [tree_lists(estimator.tree_) for estimator in trained.estimators_],
    }
    model_file.write_text(json.dumps(model, separators=(",", ":"), allow_nan=False) + "\n")

    named = vector_rows(rows, model["trees"])
    vectors = {
        "description": "Rows of features (backend/app/detection/features.py) and their anomaly "
        "scores by scikit-learn, for the model with this version. Made by ml/train.py from "
        'simulated packs. An "edge" is a value that goes another way at a threshold if it is '
        "not rounded to 32 bits first.",
        "model": forest.load(model_file).version,
        "vectors": [
            {"name": name, "row": values, "score": score}
            for (name, values), score in zip(
                named.items(), scores(trained, list(named.values())), strict=True
            )
        ],
    }
    vectors_file.write_text(json.dumps(vectors, indent=1, allow_nan=False) + "\n")
    return len(rows)


def scores(trained: IsolationForest, rows: list[list[float]]) -> list[float]:
    # scikit-learn gives them with a minus.
    return (-trained.score_samples(rows)).tolist()


def tree_lists(tree) -> dict[str, list]:
    return {
        "feature": tree.feature.tolist(),
        "threshold": tree.threshold.tolist(),
        "left": tree.children_left.tolist(),
        "right": tree.children_right.tolist(),
        "samples": tree.n_node_samples.tolist(),
    }


def vector_rows(rows: list[list[float]], trees: list[dict]) -> dict[str, list[float]]:
    usual = rows[:: len(rows) // USUAL_VECTORS][:USUAL_VECTORS]
    named = {f"simulated {number}": values for number, values in enumerate(usual, 1)}
    named["all zero"] = [0.0] * len(features.NAMES)
    named["all large"] = [20.0] * len(features.NAMES)
    # The first question of a tree is asked of every pack, so there the edge surely matters.
    for number, tree in enumerate(trees[:EDGE_VECTORS], 1):
        values = list(usual[0])
        values[tree["feature"][0]] = edge(tree["threshold"][0])
        named[f"edge {number}"] = values
    return named


def edge(threshold: float) -> float:
    """A value that is on one side of the threshold, and on the other once it has 32 bits."""
    rounded_up = float(numpy.float32(threshold)) > threshold
    return threshold if rounded_up else nextafter(threshold, float("inf"))


def sha256(file: Path) -> str:
    return hashlib.sha256(file.read_bytes()).hexdigest()


def main() -> None:
    rows = train(MODEL, VECTORS)
    print(f"model {forest.load(MODEL).version}, trained on {rows} rows")


if __name__ == "__main__":
    main()
