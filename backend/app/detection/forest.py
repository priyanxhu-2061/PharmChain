"""The anomaly score: an Isolation Forest, trained by ml/train.py and read from model.json.

Each tree asks a pack questions such as "at most 3 devices?", chosen at random when the tree was
made, until the pack is alone or nearly so. An unusual pack is alone after few questions. The score
is from 0 to 1, and higher is more unusual. It has learned from simulated packs only.
"""

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass
from math import isfinite, log
from pathlib import Path
from struct import pack, unpack

from app.detection import features

MODEL = Path(__file__).with_name("model.json")
# A higher number when the file is laid out in another way.
FORMAT = 1
NO_CHILD = -1
EULER_GAMMA = 0.5772156649015329
# About the largest number that 32 bits can hold.
LARGEST = 3.4e38


@dataclass(frozen=True)
class Tree:
    """One value of each list for each node. Node 0 is the first question."""

    feature: list[int]
    threshold: list[float]
    # The next node if the value is at most the threshold, and otherwise. NO_CHILD: a leaf.
    left: list[int]
    right: list[int]
    # How many of the training packs came to this node.
    samples: list[int]


@dataclass(frozen=True)
class Forest:
    trees: list[Tree]
    # How many packs each tree was made from.
    samples: int
    # Above it, a score is unusual enough for an alert.
    limit: float
    version: str

    def score(self, row: list[float]) -> float:
        """`row` is what features.of() gives."""
        if len(row) != len(features.NAMES):
            raise ValueError(f"a row has {len(features.NAMES)} values, not {len(row)}")
        # Also false for "not a number", which would go to the right at every question.
        if not all(abs(value) <= LARGEST for value in row):
            raise ValueError("a value is not finite, or too large for 32 bits")
        values = [_as_32_bit(value) for value in row]
        mean = sum(_path_length(tree, values) for tree in self.trees) / len(self.trees)
        # A path of average length gives 0.5, and a shorter one gives more.
        return 2 ** (-mean / _average_path_length(self.samples))


def _path_length(tree: Tree, values: list[float]) -> float:
    """The number of questions to the leaf. The tree stopped early where several packs were left,
    so the questions that would have separated them are added as an average."""
    node = questions = 0
    while tree.left[node] != NO_CHILD:
        at_most = values[tree.feature[node]] <= tree.threshold[node]
        node = tree.left[node] if at_most else tree.right[node]
        questions += 1
    return questions + _average_path_length(tree.samples[node])


def _average_path_length(count: int) -> float:
    """c(n) in the paper on Isolation Forests (Liu, Ting and Zhou, 2008): how many questions it
    takes on average to separate one of `count` packs from the others."""
    if count <= 1:
        return 0.0
    if count == 2:
        return 1.0
    return 2 * (log(count - 1) + EULER_GAMMA) - 2 * (count - 1) / count


def _as_32_bit(value: float) -> float:
    """scikit-learn rounds each value to 32 bits before it compares. Without the same rounding, a
    value next to a threshold could go the other way."""
    return unpack("f", pack("f", value))[0]


# --- Reading the file ---


def load(path: Path) -> Forest:
    """Raises ValueError if the file is broken or made for other features. It is our own file, so
    this is against mistakes: a wrong model must not give scores that look right."""
    model = json.loads(path.read_text())
    try:
        _check(model["format"] == FORMAT, "another format")
        _check(model["features"] == list(features.NAMES), "made for other features")
        limit = model["limit"]
        _check(_is_number(limit) and 0 < limit < 1, "the limit is no score")
        _check(type(model["samples"]) is int and model["samples"] >= 2, "too few samples")
        _check(len(model["trees"]) >= 1, "no trees")
        trees = [Tree(**tree) for tree in model["trees"]]
        for tree in trees:
            _check_tree(tree, model["samples"])
    except (KeyError, TypeError) as error:
        raise ValueError(f"model: a part is missing or of another kind ({error})") from None
    return Forest(trees, model["samples"], limit, _version(model["trees"]))


def _check_tree(tree: Tree, most: int) -> None:
    size = len(tree.feature)
    _check(size >= 1, "a tree without nodes")
    lists = (tree.threshold, tree.left, tree.right, tree.samples)
    _check(all(len(values) == size for values in lists), "lists of unequal length")
    _check(all(map(_is_number, tree.threshold)), "a threshold is no number")
    whole = (tree.feature, tree.left, tree.right, tree.samples)
    _check(all(type(value) is int for values in whole for value in values), "no whole number")
    _check(all(1 <= count <= most for count in tree.samples), "an impossible number of samples")
    for node in range(size):
        left, right = tree.left[node], tree.right[node]
        if left == right == NO_CHILD:
            continue
        # Children come later in the lists, so every path ends.
        _check(node < left < size and node < right < size, "a child that is not further on")
        _check(0 <= tree.feature[node] < len(features.NAMES), "an unknown feature")


def _is_number(value: object) -> bool:
    return type(value) is float and isfinite(value)


def _check(holds: bool, otherwise: str) -> None:
    if not holds:
        raise ValueError(f"model: {otherwise}")


def _version(trees: Sequence[dict]) -> str:
    """Names the trees, so that a stored score can be traced to the model that gave it."""
    text = json.dumps(trees, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()[:12]
