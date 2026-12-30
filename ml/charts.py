"""Draws the charts of the evaluation, as SVG and as PNG. tables.py gives every number and every
text, from the same figures as its tables, so a chart and a table cannot differ. Nothing is worked
out here.

All charts have one form: a row for each system, a bar for the mean and a thin line for the spread.
Every bar has its name beside it, so no colour is needed to read them, on paper or on a screen.
"""

import io
import textwrap
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import matplotlib
from matplotlib import font_manager
from matplotlib.axes import Axes
from matplotlib.figure import Figure

# The width of the text on an A4 page with margins of 25 mm. The height follows from the rows.
WIDTH = 160 / 25.4
PNG_DOTS_PER_INCH = 300
# In points, at that width.
SMALL, LARGE = 9, 11

INK, GREY, GRID = "#191919", "#555555", "#dddddd"
# The two differ as much in grey as in colour.
STRONG, LIGHT = "#2370cd", "#84b9f3"

# In inches.
EDGE = 0.1
NAMES = 1.15
BAR_NAMES = 0.42
VALUES = 0.52
BETWEEN = 0.12
LINE = 0.165
ROW = 0.4
# Each bar, if a row has several.
STEP = 0.19

FONT = "The font that matplotlib brings along"


@dataclass(frozen=True)
class Bar:
    # The three are None if no run has a value.
    mean: float | None
    smallest: float | None
    largest: float | None
    # As in the table.
    text: str
    # Only needed if a row has several.
    name: str = ""
    strong: bool = True


@dataclass(frozen=True)
class Panel:
    title: str
    # For each row of the chart, one bar or several.
    rows: tuple[tuple[Bar, ...], ...]


@dataclass(frozen=True)
class Chart:
    # Without the ending.
    file: str
    title: str
    subtitle: str
    # The names of the rows, which all panels share.
    rows: tuple[str, ...]
    panels: tuple[Panel, ...]
    axis: str
    # The end of the axis. It always begins at 0.
    top: float
    note: str


def files(chart: Chart) -> dict[str, bytes]:
    """The same bytes each time on the same computer: no date, and no names made by chance."""
    with matplotlib.rc_context():
        # Not the settings of whoever runs it.
        matplotlib.rcdefaults()
        matplotlib.rcParams.update(
            {
                "font.family": own_font(),
                "font.size": SMALL,
                "text.color": INK,
                "svg.hashsalt": "medishield",
                # Letters as shapes, so that the SVG looks the same without the font.
                "svg.fonttype": "path",
            }
        )
        figure = draw(chart)
        return {
            f"{chart.file}.svg": saved(figure, format="svg", metadata={"Date": None}),
            f"{chart.file}.png": saved(figure, format="png", dpi=PNG_DOTS_PER_INCH),
        }


def saved(figure: Figure, **how) -> bytes:
    file = io.BytesIO()
    figure.savefig(file, **how)
    return file.getvalue()


def own_font() -> str:
    """The computer can have another version of the same font, so this one gets its own name."""
    fonts = font_manager.fontManager.ttflist
    if not any(each.name == FONT for each in fonts):
        folder = Path(matplotlib.get_data_path(), "fonts/ttf")
        for file, weight in (("DejaVuSans.ttf", 400), ("DejaVuSans-Bold.ttf", 700)):
            fonts.append(
                font_manager.FontEntry(
                    fname=str(folder / file),
                    name=FONT,
                    style="normal",
                    variant="normal",
                    weight=weight,
                    stretch="normal",
                    size="scalable",
                )
            )
    return FONT


def draw(chart: Chart) -> Figure:
    """Every place is worked out in inches from the top, so that no text can cover another."""
    title = textwrap.wrap(chart.title, 62)
    subtitle = textwrap.wrap(chart.subtitle, 88)
    note = textwrap.wrap(chart.note, 88)
    panel_titles = [textwrap.wrap(panel.title, 60 // len(chart.panels)) for panel in chart.panels]
    bars = max(len(row) for panel in chart.panels for row in panel.rows)
    row = max(ROW, STEP * bars + 0.12)

    head = EDGE + 0.2 * len(title) + LINE * len(subtitle) + 0.12
    head += LINE * max(map(len, panel_titles)) + 0.05
    plot = row * len(chart.rows)
    foot = 0.2 + LINE + 0.1 + LINE * len(note) + EDGE
    height = head + plot + foot
    figure = Figure(figsize=(WIDTH, height))

    def write(lines: Sequence[str], x: float, top: float, line: float = LINE, **how) -> None:
        for number, text in enumerate(lines):
            y = 1 - (top + number * line) / height
            figure.text(x / WIDTH, y, text, va="top", **how)

    write(title, EDGE, EDGE, 0.2, size=LARGE, weight="bold")
    write(subtitle, EDGE, EDGE + 0.2 * len(title), color=GREY)
    write(note, EDGE, height - EDGE - LINE * len(note), color=GREY)

    named = (
        BAR_NAMES if any(bar.name for panel in chart.panels for r in panel.rows for bar in r) else 0
    )
    room = (WIDTH - EDGE - NAMES - EDGE) / len(chart.panels)
    width = room - named - VALUES - BETWEEN
    for number, panel in enumerate(chart.panels):
        left = EDGE + NAMES + number * room + named
        write(
            panel_titles[number],
            left,
            head - 0.05 - LINE * len(panel_titles[number]),
            weight="bold",
        )
        axes = figure.add_axes((left / WIDTH, foot / height, width / WIDTH, plot / height))
        draw_panel(axes, panel, row, chart.top)
        if number == 0:
            for place, name in enumerate(chart.rows):
                y = 1 - (head + (place + 0.5) * row) / height
                figure.text(
                    EDGE / WIDTH, y, textwrap.fill(name, 16), va="center_baseline", linespacing=1.1
                )
    middle = EDGE + NAMES + (WIDTH - 2 * EDGE - NAMES) / 2
    write([chart.axis], middle, head + plot + 0.22, ha="center", color=GREY)
    return figure


def draw_panel(axes: Axes, panel: Panel, row: float, top: float) -> None:
    """The vertical axis is in inches from the top."""
    axes.set_xlim(0, top)
    axes.set_ylim(row * len(panel.rows), 0)
    axes.set_yticks([])
    axes.set_xticks([0, top / 2, top], [plain(each) for each in (0, top / 2, top)])
    axes.tick_params(axis="x", length=0, colors=GREY)
    axes.grid(axis="x", color=GRID, linewidth=0.6, clip_on=False)
    axes.set_axisbelow(True)
    for side in ("top", "right", "bottom"):
        axes.spines[side].set_visible(False)
    axes.spines["left"].set_color(GREY)

    for place, bars in enumerate(panel.rows):
        for number, bar in enumerate(bars):
            y = row * (place + 0.5) + STEP * (number - (len(bars) - 1) / 2)
            if bar.mean is not None:
                axes.barh(y, bar.mean, height=0.14, color=STRONG if bar.strong else LIGHT)
                spread(axes, bar, y)
            beside(axes, 1, 4, y, bar.text, ha="left")
            if bar.name:
                beside(axes, 0, -4, y, bar.name, ha="right", color=GREY)


def plain(value: float) -> str:
    """0.00001 and not 1e-05."""
    return f"{value:.10f}".rstrip("0").rstrip(".")


def spread(axes: Axes, bar: Bar, y: float) -> None:
    """From the smallest to the largest run. The white along it makes it visible on the bar. It has
    no ends, and is much lower than the bar, because it would hide a short one."""
    if bar.smallest == bar.largest:
        return
    ends = [bar.smallest, bar.largest]
    more = {"solid_capstyle": "butt", "clip_on": False}
    axes.plot(ends, [y, y], color="white", linewidth=2.6, zorder=3, **more)
    axes.plot(
        ends,
        [y, y],
        color=INK,
        linewidth=1.1,
        marker="|",
        markersize=6,
        markeredgewidth=1.1,
        zorder=4,
        **more,
    )


def beside(axes: Axes, side: float, points: float, y: float, text: str, **how) -> None:
    axes.annotate(
        text,
        (side, y),
        xycoords=("axes fraction", "data"),
        xytext=(points, 0),
        textcoords="offset points",
        **how,
        va="center_baseline",
        annotation_clip=False,
    )
