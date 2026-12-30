"""The charts: the same numbers as the tables, readable in grey, and the same bytes each time."""

import json
from itertools import combinations

import matplotlib
import pytest
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.colors import to_rgb
from matplotlib.text import Text

import charts
import tables
from charts import Bar, Chart, Panel


@pytest.fixture(scope="module")
def results(trial_files):
    return tables.Results(*trial_files)


@pytest.fixture(scope="module")
def made(results):
    return tables.all_charts(results)


def bars(chart):
    return [bar for panel in chart.panels for row in panel.rows for bar in row]


def example(**more):
    """A made-up chart with the longest texts that can come: the smallest mean of 30 runs, and
    figures that some runs do not have."""
    small = Bar(0.00002, 0, 0.0005, "0.00002")
    row = (small,)
    some = dict(
        file="example",
        title="TRIAL, no result: False alarm rate of the five systems, simulated packs",
        subtitle="Seeds 1010 to 1015, 6 runs of 2000 packs each. Present values.",
        rows=tuple(f"{name}: All rules and score" for name in "ABCDE"),
        panels=(Panel("Of all honest packs", (row,) * 5), Panel("Of the checked ones", (row,) * 5)),
        axis="Share",
        top=1,
        note="Runs with a value: " + "; ".join(f"precision of {name}: 0 of 30" for name in "ABCDE"),
    )
    return Chart(**some | more)


def test_every_chart_says_simulated_the_seeds_and_the_runs(made):
    for chart in made:
        assert "simulated" in chart.title and chart.title.startswith("TRIAL, no result: ")
        assert "Seeds 1010 to 1012, 3 runs" in chart.subtitle


def test_the_charts_have_the_numbers_of_the_file(made, trial_files):
    test = json.loads(trial_files[1])
    present = {name: each["all"]["spread"] for name, each in test["results"]["present"].items()}
    names = {
        "precision-and-recall": ["precision", "recall"],
        "false-alarm-rate": ["false_alarm_rate", "false_alarm_rate_if_checked"],
        "recall-by-attack": [f"recall_by_attack.{attack}" for attack in tables.ATTACKS],
    }
    by_file = {chart.file: chart for chart in made}
    for file, figures in names.items():
        for panel, name in zip(by_file[file].panels, figures, strict=True):
            for [bar], system in zip(panel.rows, "ABCDE", strict=True):
                spread = present[system][name]
                assert bar.mean == spread["mean"]
                assert (bar.smallest, bar.largest) == (spread["smallest"], spread["largest"])
                assert bar.text == tables.number(spread["mean"], 3)
    [copied, *_] = by_file["f1-by-assumption"].panels
    assert [bar.name for bar in copied.rows[4]] == ["1 %", "10 %", "20 %"]
    assert [bar.strong for bar in copied.rows[4]] == [False, False, True]
    varied = [test["variations"][n]["results"]["E"]["all"]["spread"] for n in (0, 1)]
    assert [bar.mean for bar in copied.rows[4]] == [
        *(each["f1"]["mean"] for each in varied),
        present["E"]["f1"]["mean"],
    ]


def test_every_number_of_a_chart_stands_in_the_tables(made, results):
    text = "\n".join(tables.page(results))
    for chart in made:
        assert all(f"| {bar.text}" in text for bar in bars(chart))


def test_what_is_drawn_is_what_was_given():
    three = (Bar(0.2, 0.1, 0.4, "0.200"), Bar(None, None, None, "none"), Bar(0.0, 0, 0, "0.000"))
    figure = charts.draw(
        example(panels=(Panel("One", tuple((bar,) for bar in three)),), rows=("a", "b", "c"))
    )
    [axes] = figure.axes
    assert axes.get_xlim() == (0, 1)
    assert [bar.get_width() for bar in axes.patches] == [0.2, 0.0]
    assert all(bar.get_x() == 0 for bar in axes.patches)
    assert {tuple(line.get_xdata()) for line in axes.lines} == {(0.1, 0.4)}
    assert [text.get_text() for text in axes.texts] == ["0.200", "none", "0.000"]
    # From the top to the bottom, in the order of the rows.
    ends = [text.get_window_extent().y0 for text in axes.texts]
    assert ends == sorted(ends, reverse=True)


def drawn(chart):
    with matplotlib.rc_context({"font.family": charts.own_font(), "font.size": charts.SMALL}):
        figure = charts.draw(chart)
        FigureCanvasAgg(figure).draw()
    texts = [each for each in figure.findobj(Text) if each.get_text() and each.get_visible()]
    return figure, texts


def test_all_texts_are_large_enough_and_cover_neither_each_other_nor_the_edge(made):
    for chart in [*made, example()]:
        figure, texts = drawn(chart)
        assert figure.get_figwidth() * 25.4 == pytest.approx(160)
        assert min(text.get_fontsize() for text in texts) >= 9
        places = [(text.get_text(), text.get_window_extent()) for text in texts]
        for name, place in places:
            assert place.x0 >= 0 and place.x1 <= figure.bbox.x1, name
            assert place.y0 >= 0 and place.y1 <= figure.bbox.y1, name
        for (name, one), (other, two) in combinations(places, 2):
            assert not one.overlaps(two), f"{name} and {other}"


def grey(color):
    red, green, blue = to_rgb(color)
    return 0.299 * red + 0.587 * green + 0.114 * blue


def test_the_shades_differ_in_grey_and_every_bar_has_its_name(made):
    assert grey(charts.LIGHT) - grey(charts.STRONG) > 0.2
    assert 1 - grey(charts.LIGHT) > 0.2 and grey(charts.STRONG) - grey(charts.INK) > 0.2
    for chart in made:
        assert len(chart.rows) == 5
        for panel in chart.panels:
            for row in panel.rows:
                assert len(row) == 1 or all(bar.name for bar in row)


@pytest.mark.parametrize(
    ("largest", "top"),
    [(0, 1), (0.0031, 0.005), (0.05, 0.05), (0.051, 0.1), (0.174, 0.2), (0.6, 1), (1, 1)],
)
def test_the_end_of_the_axis_is_a_round_number_that_is_large_enough(largest, top):
    assert tables.round_up(largest) == top


def test_the_same_bytes_each_time_without_a_date_and_with_its_own_font(monkeypatch):
    chart = example()
    first = charts.files(chart)
    assert set(first) == {"example.svg", "example.png"}
    # Neither the settings of the one who runs it nor the time.
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "1000000000")
    with matplotlib.rc_context({"font.size": 20, "svg.hashsalt": None, "axes.facecolor": "red"}):
        assert charts.files(chart) == first
        assert matplotlib.rcParams["font.size"] == 20
    assert b"<dc:date>" not in first["example.svg"] and b"<text" not in first["example.svg"]
    assert first["example.png"].startswith(b"\x89PNG")
    file = matplotlib.font_manager.findfont(charts.own_font())
    assert file.startswith(matplotlib.get_data_path())
    monkeypatch.setattr(charts, "own_font", lambda: "DejaVu Serif")
    assert charts.files(chart) != first
