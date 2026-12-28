"""The training: which packs it uses, and whether the stored model still fits them. Nothing here
says how well the model tells copied packs from others: that is measured with other seeds.
"""

import json
from importlib.metadata import version

import pytest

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
    train.main()
    rows = len(train.checked_packs(simulate.load(), train.SEEDS))
    model = forest.load(tmp_path / "model.json")
    assert capsys.readouterr().out == f"model {model.version}, trained on {rows} rows\n"
