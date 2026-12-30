"""The training: which packs it uses, and whether the stored model still fits them. Nothing here
says how well the model tells copied packs from others: that is measured with other seeds.
"""

import json
from dataclasses import asdict, replace
from importlib.metadata import version

import pytest

import replay
import simulate
import train
from app.detection import features, forest


@pytest.fixture(scope="module")
def trained(tmp_path_factory):
    """The files of two trainings, one after the other."""
    folders = [tmp_path_factory.mktemp("trained") for _ in range(2)]
    for folder in folders:
        train.train(folder / "model.json", folder / "vectors.json")
    return folders


def test_only_training_seeds_are_taken():
    assert list(train.SEEDS) == [1000, 1001, 1002, 1003, 1004]
    for seeds in ([999], [1100], [1000, 2000], [3000]):
        with pytest.raises(ValueError, match="not for training"):
            train.checked_packs(simulate.load(), seeds)


def test_one_row_for_each_checked_pack_at_its_last_check():
    assumed = simulate.load()
    expected = [
        features.of(each.pack, each.pack.checks[-1].at)
        for each in simulate.run(assumed, 1000)
        if each.pack.checks
    ]
    packs = train.checked_packs(assumed, [1000])
    assert [train.row(each) for each in packs] == expected
    assert 0 < len(packs) < assumed.packs


def test_training_twice_gives_equal_files(trained):
    first, second = trained
    for name in ("model.json", "vectors.json"):
        assert (first / name).read_bytes() == (second / name).read_bytes()


def test_the_stored_model_fits_the_assumptions():
    # If this fails, the assumptions were changed after the training: run "bash app.sh train".
    stored = json.loads(train.MODEL.read_text())["training"]
    assert stored["assumptions_sha256"] == train.sha256(simulate.FILE)


def test_the_stored_model_is_what_training_gives_now(trained):
    # Fails if the simulator or the features were changed after the training. Not byte for byte:
    # another computer may round the last digit in another way.
    new = json.loads((trained[0] / "model.json").read_text())
    stored = json.loads(train.MODEL.read_text())
    assert stored["training"] == new["training"]
    assert stored["limit"] == pytest.approx(new["limit"], abs=1e-9)
    again = forest.load(trained[0] / "model.json")
    for vector in json.loads(train.VECTORS.read_text())["vectors"]:
        assert again.score(vector["row"]) == pytest.approx(vector["score"], abs=1e-9)


def test_the_model_says_what_it_was_made_from(trained):
    model = json.loads((trained[0] / "model.json").read_text())
    rows = len(train.checked_packs(simulate.load(), train.SEEDS))
    assert model["training"] == {
        "data": "simulated packs, no real ones",
        "seeds": [1000, 1001, 1002, 1003, 1004],
        "rows": rows,
        "scikit_learn": version("scikit-learn"),
        "random_state": 7,
        "assumptions_sha256": train.sha256(simulate.FILE),
    }
    assert version("scikit-learn") == "1.10.0"
    assert len(model["trees"]) == 100
    assert model["samples"] == 256


def test_the_limit_is_the_99th_percentile_of_the_honest_packs(trained):
    judge = forest.load(trained[0] / "model.json")
    packs = train.checked_packs(simulate.load(), train.SEEDS)
    honest = [judge.score(train.row(each)) for each in packs if not each.copied]
    above = sum(score > judge.limit for score in honest)
    assert above == pytest.approx(len(honest) / 100, abs=1)


def test_our_reader_gives_the_scores_of_scikit_learn(trained):
    judge = forest.load(trained[0] / "model.json")
    file = json.loads((trained[0] / "vectors.json").read_text())
    assert file["model"] == judge.version
    for vector in file["vectors"]:
        assert judge.score(vector["row"]) == pytest.approx(vector["score"], abs=1e-9)


def test_training_prints_the_version_and_the_number_of_rows_only(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(train, "MODEL", tmp_path / "model.json")
    monkeypatch.setattr(train, "VECTORS", tmp_path / "vectors.json")
    monkeypatch.setattr(train, "SCAN_ONLY_MODEL", tmp_path / "scan-only.json")
    train.main()
    rows = len(train.checked_packs(simulate.load(), train.SEEDS))
    model, other = (forest.load(tmp_path / name) for name in ("model.json", "scan-only.json"))
    assert capsys.readouterr().out == (
        f"model {model.version}, trained on {rows} rows\n"
        f"model without codes {other.version}, trained on {rows} rows\n"
    )


# --- The model for the systems that do not see codes ---


@pytest.fixture(scope="module")
def scan_only(tmp_path_factory):
    file = tmp_path_factory.mktemp("scan-only") / "model.json"
    train.train_scan_only(file)
    return file


def test_the_stored_scan_only_model_is_what_training_gives_now(scan_only):
    new, stored = (json.loads(file.read_text()) for file in (scan_only, replay.SCAN_ONLY_MODEL))
    assert stored["training"] == new["training"]
    assert stored["limit"] == pytest.approx(new["limit"], abs=1e-9)
    old, again = forest.load(replay.SCAN_ONLY_MODEL), forest.load(scan_only)
    for each in train.checked_packs(simulate.load(), [1000]):
        row = train.row(replace(each, pack=replay.without_codes(each.pack)))
        assert old.score(row) == pytest.approx(again.score(row), abs=1e-9)


def test_the_scan_only_model_is_made_as_the_other_one_but_without_codes():
    ours, other = (json.loads(f.read_text()) for f in (train.MODEL, replay.SCAN_ONLY_MODEL))
    assert "without codes" in other["training"].pop("data")
    ours["training"].pop("data")
    assert other["training"] == ours["training"]  # seeds, rows, version, random state, assumptions
    assert (len(other["trees"]), other["samples"]) == (len(ours["trees"]), ours["samples"])


def test_no_tree_of_the_scan_only_model_asks_about_codes_or_use():
    # Both are always 0 without codes, so the columns can stay and forest.load() reads the file.
    asked = {
        features.NAMES[feature]
        for tree in forest.load(replay.SCAN_ONLY_MODEL).trees
        for feature, left in zip(tree.feature, tree.left, strict=True)
        if left != forest.NO_CHILD
    }
    assert asked == set(features.NAMES) - {"wrong_codes", "scans_after_use"}


def honest_scores(model: replay.Model) -> list[float]:
    packs = train.seen(train.checked_packs(simulate.load(), train.SEEDS), model.sees_codes)
    return [model.forest.score(train.row(each)) for each in packs if not each.copied]


@pytest.mark.parametrize("sees_codes", [True, False])
def test_the_limit_for_each_percentile(sees_codes):
    model = replay.load_model(sees_codes)
    limits = train.limits(model, [90, 95, 99, 99.5])
    assert list(limits) == [90, 95, 99, 99.5]
    assert limits[99] == model.limit  # to the last digit: the present system is the same
    assert {limit.model for limit in limits.values()} == {model.forest.version}
    each = [limit.score for limit in limits.values()]
    assert each == sorted(set(each))
    # Many packs have the very same score, because a tree has few answers. So the share above a
    # limit can be smaller than its name says, but with those on it, it is not.
    honest = honest_scores(model)
    assert sum(score > each[0] for score in honest) <= len(honest) / 10 + 1
    assert sum(score >= each[0] for score in honest) >= len(honest) / 10 - 1


@pytest.mark.parametrize("sees_codes", [True, False])
def test_a_limit_survives_being_written_to_a_file_and_read_back(sees_codes):
    model = replay.load_model(sees_codes)
    limits = train.limits(model, [90, 95, 97, 99, 99.5])
    for limit in limits.values():
        assert replay.ScoreLimit(**json.loads(json.dumps(asdict(limit)))) == limit
    # Why it matters: packs lie exactly on this one, and a limit rounded down is below them all.
    assert limits[90].score in honest_scores(model)


def test_limits_for_a_model_of_other_packs_are_refused():
    model = replay.load_model(sees_codes=True)
    other = replay.Model(replace(model.forest, limit=0.7), sees_codes=True)
    with pytest.raises(ValueError, match="not made"):
        train.limits(other, [90])
