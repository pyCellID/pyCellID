# !/usr/bin/env python
# -*- coding: utf-8 -*-

# This file is part of the
#   PyCellID Project (
#     https://github.com/pyCellID,
#     https://github.com/darksideoftheshmoo
# ).
# Copyright (c) 2021. Clemente, Jose
# License: MIT
#   Full Text: https://github.com/pyCellID/pyCellID/blob/main/LICENSE

"""Tests of pycellid.filters: polygons that keep or discard cells."""

import json
from pathlib import Path

import attr

import matplotlib.pyplot as plt
from matplotlib.backend_bases import MouseEvent

import numpy as np

import pandas as pd

from pycellid import filters as filters_module
from pycellid.core import CellData
from pycellid.filters import (
    FORMAT,
    FilterError,
    Filters,
    PolygonFilter,
    _Explorer,
    _opens_a_window,
    explore,
)

import pytest

# =============================================================================
# DATA
# =============================================================================

#: A square from (0, 0) to (10, 10) and another from (20, 0) to (30, 10).
LEFT = [(0, 0), (10, 0), (10, 10), (0, 10)]
RIGHT = [(20, 0), (30, 0), (30, 10), (20, 10)]
#: A square that covers both, from (-5, -5) to (35, 15).
BIG = [(-5, -5), (35, -5), (35, 15), (-5, 15)]


@pytest.fixture
def table():
    """Four cells: one in LEFT, one in RIGHT, one in neither, one far."""
    return pd.DataFrame(
        {
            "a_tot": [5.0, 25.0, 15.0, 100.0],
            "fft_stat": [5.0, 5.0, 5.0, 100.0],
            "perim": [1.0, 2.0, 3.0, 4.0],
        },
        index=[10, 11, 12, 13],
    )


def polygon(vertices, kind="exclude", x="a_tot", y="fft_stat"):
    return PolygonFilter(x=x, y=y, vertices=vertices, kind=kind)


# =============================================================================
# PolygonFilter
# =============================================================================


def test_polygon_converts_vertices_to_tuples_of_floats():
    p = polygon([[0, 0], [1, 0], [1, 1]])
    assert p.vertices == ((0.0, 0.0), (1.0, 0.0), (1.0, 1.0))
    assert all(isinstance(v, float) for vertex in p.vertices for v in vertex)


def test_polygon_default_kind_is_exclude():
    assert PolygonFilter(x="a", y="b", vertices=LEFT).kind == "exclude"


def test_polygon_accepts_numpy_numbers():
    p = polygon(np.array(LEFT, dtype=np.int64))
    assert p.vertices[1] == (10.0, 0.0)


def test_polygon_is_immutable_and_comparable():
    p = polygon(LEFT)
    with pytest.raises(attr.exceptions.FrozenInstanceError):
        p.kind = "include"
    assert p == polygon(LEFT)
    assert p != polygon(LEFT, kind="include")
    assert hash(p) == hash(polygon(LEFT))


@pytest.mark.parametrize(
    "vertices, message",
    [
        ([(0, 0), (1, 1)], "at least three vertices"),
        ([], "at least three vertices"),
        ([(0, 0), (1, 0), (1, float("nan"))], "finite"),
        ([(0, 0), (1, 0), (float("inf"), 1)], "finite"),
        ([(0, 0), (1, 0), (1, 1, 1)], "pairs of numbers"),
        ([(0, 0), (1, 0), ("1", 1)], "pairs of numbers"),
        ([(0, 0), (1, 0), (True, 1)], "pairs of numbers"),
        ([0, 1, 2], "pairs of numbers"),
        (None, "pairs of numbers"),
    ],
)
def test_polygon_rejects_bad_vertices(vertices, message):
    with pytest.raises(FilterError, match=message):
        polygon(vertices)


def test_polygon_rejects_unknown_kind():
    message = "kind must be 'include' or 'exclude'"
    with pytest.raises(FilterError, match=message):
        polygon(LEFT, kind="keep")


def test_polygon_rejects_the_same_column_twice():
    with pytest.raises(FilterError, match="same column: 'a_tot'"):
        polygon(LEFT, x="a_tot", y="a_tot")


@pytest.mark.parametrize("name", ["", None, 3])
def test_polygon_rejects_bad_column_names(name):
    with pytest.raises(FilterError, match="must be a column name"):
        polygon(LEFT, x=name)


def test_contains(table):
    inside = polygon(LEFT).contains(table)
    assert inside.tolist() == [True, False, False, False]
    assert inside.index.tolist() == [10, 11, 12, 13]


def test_contains_with_celldata(table):
    data = CellData(path=".", df=table)
    inside = polygon(RIGHT).contains(data)
    assert inside.tolist() == [False, True, False, False]


def test_contains_rejects_other_objects():
    with pytest.raises(TypeError, match="CellData or a pandas DataFrame"):
        polygon(LEFT).contains([[1, 2]])


def test_to_dict():
    assert polygon(LEFT[:3], kind="include").to_dict() == {
        "x": "a_tot",
        "y": "fft_stat",
        "kind": "include",
        "vertices": [[0.0, 0.0], [10.0, 0.0], [10.0, 10.0]],
    }


# =============================================================================
# Columns and missing values
# =============================================================================


def test_unknown_column_lists_the_available_ones(table):
    filters = Filters([polygon(LEFT, x="area")])
    with pytest.raises(FilterError) as error:
        filters.apply(table)
    assert "'area' not in the table" in str(error.value)
    assert "available: a_tot, fft_stat, perim" in str(error.value)


def test_non_numeric_column(table):
    table["channel"] = "yfp"
    with pytest.raises(FilterError, match="'channel' is not numeric"):
        Filters([polygon(LEFT, x="channel")]).apply(table)


def test_missing_values_are_an_error(table):
    table.loc[11, "fft_stat"] = np.nan
    table.loc[12, "fft_stat"] = np.nan
    with pytest.raises(FilterError) as error:
        Filters([polygon(LEFT)]).apply(table)
    message = str(error.value)
    assert message.startswith("2 cell(s) have missing values in 'fft_stat'")
    assert "data.dropna(subset=['fft_stat'])" in message


def test_missing_values_in_other_columns_do_not_matter(table):
    table.loc[11, "perim"] = np.nan
    keep = Filters([polygon(LEFT)]).apply(table)
    assert keep.tolist() == [False, True, True, True]


def test_missing_values_after_dropna(table):
    table.loc[11, "fft_stat"] = np.nan
    clean = table.dropna(subset=["fft_stat"])
    keep = Filters([polygon(LEFT)]).apply(clean)
    assert keep.index.tolist() == [10, 12, 13]
    assert keep.tolist() == [False, True, True]


# =============================================================================
# Filters
# =============================================================================


def test_filters_defaults():
    filters = Filters()
    assert filters.polygons == ()
    assert filters.priority == "exclude"
    assert len(filters) == 0


def test_filters_rejects_other_objects():
    with pytest.raises(FilterError, match="PolygonFilter objects, not dict"):
        Filters([{"x": "a_tot"}])


def test_filters_rejects_unknown_priority():
    with pytest.raises(FilterError, match="priority must be"):
        Filters([polygon(LEFT)], priority="all")


def test_filters_is_immutable_and_add_returns_a_new_one():
    first = Filters([polygon(LEFT)], priority="include")
    second = first.add(polygon(RIGHT))
    assert len(first) == 1
    assert len(second) == 2
    assert second.priority == "include"
    assert list(second) == [polygon(LEFT), polygon(RIGHT)]
    with pytest.raises(attr.exceptions.FrozenInstanceError):
        first.priority = "exclude"


def test_no_polygons_keeps_everything(table):
    for priority in ("exclude", "include"):
        keep = Filters(priority=priority).apply(table)
        assert keep.all()
        assert keep.index.tolist() == table.index.tolist()


def test_apply_returns_a_series_for_selecting(table):
    keep = Filters([polygon(LEFT)]).apply(table)
    assert isinstance(keep, pd.Series)
    assert keep.dtype == bool
    assert table[keep]["a_tot"].tolist() == [25.0, 15.0, 100.0]


def test_apply_does_not_modify_the_table(table):
    before = table.copy()
    Filters([polygon(LEFT), polygon(RIGHT, kind="include")]).apply(table)
    pd.testing.assert_frame_equal(table, before)


def test_apply_with_celldata(table):
    data = CellData(path=".", df=table)
    keep = Filters([polygon(LEFT)]).apply(data)
    assert len(data[keep]) == 3


# The cells of ``table``: in LEFT, in RIGHT, in neither (inside BIG), far.
RULES = [
    # Only exclude polygons: the priority does not matter, and the cells
    # inside them are discarded (rcell2 keeps them all with "any").
    ([("exclude", LEFT)], "exclude", [False, True, True, True]),
    ([("exclude", LEFT)], "include", [False, True, True, True]),
    ([("exclude", LEFT), ("exclude", RIGHT)], "exclude",
     [False, False, True, True]),
    ([("exclude", LEFT), ("exclude", RIGHT)], "include",
     [False, False, True, True]),
    # Only include polygons: with "exclude" only the cells inside them are
    # kept; with "include" they only rescue, so everything is kept.
    ([("include", LEFT)], "exclude", [True, False, False, False]),
    ([("include", LEFT), ("include", RIGHT)], "exclude",
     [True, True, False, False]),
    ([("include", LEFT)], "include", [True, True, True, True]),
    # Both: an include polygon inside an exclude polygon.
    ([("exclude", BIG), ("include", LEFT)], "exclude",
     [False, False, False, False]),
    ([("exclude", BIG), ("include", LEFT)], "include",
     [True, False, False, True]),
    # Both: an exclude polygon inside an include polygon.
    ([("include", BIG), ("exclude", LEFT)], "exclude",
     [False, True, True, False]),
    ([("include", BIG), ("exclude", LEFT)], "include",
     [True, True, True, True]),
]


@pytest.mark.parametrize("polygons, priority, expected", RULES)
def test_priority_rules(table, polygons, priority, expected):
    filters = Filters(
        [polygon(vertices, kind=kind) for kind, vertices in polygons],
        priority=priority,
    )
    assert filters.apply(table).tolist() == expected


def test_polygons_on_different_columns(table):
    filters = Filters(
        [
            polygon(LEFT, kind="exclude"),
            polygon([(1.5, 0), (2.5, 0), (2.5, 1000), (1.5, 1000)],
                    x="perim", y="fft_stat"),
        ]
    )
    assert filters.apply(table).tolist() == [False, False, True, True]


def test_the_order_of_the_polygons_does_not_matter(table):
    polygons = [polygon(BIG), polygon(LEFT, kind="include"), polygon(RIGHT)]
    for priority in ("exclude", "include"):
        forward = Filters(polygons, priority=priority).apply(table)
        backward = Filters(polygons[::-1], priority=priority).apply(table)
        pd.testing.assert_series_equal(forward, backward)


# =============================================================================
# Files
# =============================================================================

FILE_TEXT = """\
{
  "pycellid_filters": 1,
  "priority": "include",
  "filters": [
    {
      "x": "a_tot",
      "y": "fft_stat",
      "kind": "exclude",
      "vertices": [
        [-5.0, -5.0],
        [35.0, -5.0],
        [35.0, 15.0],
        [-5.0, 15.0]
      ]
    },
    {
      "x": "a_tot",
      "y": "fft_stat",
      "kind": "include",
      "vertices": [
        [0.0, 0.0],
        [10.0, 0.0],
        [10.0, 10.0],
        [0.0, 10.0]
      ]
    }
  ]
}
"""


@pytest.fixture
def filters():
    return Filters(
        [polygon(BIG), polygon(LEFT, kind="include")], priority="include"
    )


def test_save_writes_a_readable_file(tmp_path, filters):
    path = tmp_path / "filters.json"
    filters.save(path)
    assert path.read_text(encoding="utf-8") == FILE_TEXT


def test_save_and_load_keep_the_polygons_and_the_priority(tmp_path, filters):
    path = tmp_path / "filters.json"
    filters.save(str(path))
    assert Filters.load(str(path)) == filters
    assert Filters.load(path).priority == "include"


def test_save_keeps_small_and_large_numbers(tmp_path):
    original = Filters([polygon([(1e-7, 0), (2.5e6, 0), (1, 0.333)])])
    original.save(tmp_path / "f.json")
    assert Filters.load(tmp_path / "f.json") == original


def test_save_and_load_no_polygons(tmp_path):
    Filters().save(tmp_path / "f.json")
    assert Filters.load(tmp_path / "f.json") == Filters()


def test_load_gives_the_same_selection(tmp_path, filters, table):
    filters.save(tmp_path / "f.json")
    loaded = Filters.load(tmp_path / "f.json")
    pd.testing.assert_series_equal(loaded.apply(table), filters.apply(table))


def write(tmp_path, content):
    path = tmp_path / "f.json"
    text = content if isinstance(content, str) else json.dumps(content)
    path.write_text(text, encoding="utf-8")
    return path


def good_content():
    return {
        "pycellid_filters": FORMAT,
        "priority": "exclude",
        "filters": [polygon(LEFT).to_dict()],
    }


def test_load_good_content(tmp_path):
    assert Filters.load(write(tmp_path, good_content())) == Filters(
        [polygon(LEFT)]
    )


def test_load_not_json(tmp_path):
    with pytest.raises(FilterError, match="f.json: not a JSON file"):
        Filters.load(write(tmp_path, "max_pixels_per_cell 2000\n"))


def test_load_other_json(tmp_path):
    with pytest.raises(FilterError, match="not a filters file of pyCellID"):
        Filters.load(write(tmp_path, {"name": "something"}))
    with pytest.raises(FilterError, match="not a filters file of pyCellID"):
        Filters.load(write(tmp_path, [1, 2, 3]))


@pytest.mark.parametrize("version", [2, "1", True, None])
def test_load_unknown_version(tmp_path, version):
    content = good_content()
    content["pycellid_filters"] = version
    with pytest.raises(FilterError, match="unknown version of the format"):
        Filters.load(write(tmp_path, content))


def test_load_missing_and_unknown_fields(tmp_path):
    content = good_content()
    del content["priority"]
    with pytest.raises(FilterError, match="file: missing 'priority'"):
        Filters.load(write(tmp_path, content))

    content = good_content()
    content["mode"] = "all"
    with pytest.raises(FilterError, match="file: unknown 'mode'"):
        Filters.load(write(tmp_path, content))

    content = good_content()
    del content["filters"][0]["kind"]
    with pytest.raises(FilterError, match="filter 1: missing 'kind'"):
        Filters.load(write(tmp_path, content))

    content = good_content()
    content["filters"][0]["xvar"] = "a_tot"
    with pytest.raises(FilterError, match="filter 1: unknown 'xvar'"):
        Filters.load(write(tmp_path, content))


def test_load_invalid_values(tmp_path):
    content = good_content()
    content["priority"] = "any"
    with pytest.raises(FilterError, match="priority must be"):
        Filters.load(write(tmp_path, content))

    content = good_content()
    content["filters"].append(polygon(RIGHT).to_dict())
    content["filters"][1]["vertices"] = [[0, 0], [1, 1]]
    with pytest.raises(FilterError, match="filter 2: a polygon needs at"):
        Filters.load(write(tmp_path, content))

    content = good_content()
    content["filters"] = {"x": "a_tot"}
    with pytest.raises(FilterError, match="'filters' must be a list"):
        Filters.load(write(tmp_path, content))

    content = good_content()
    content["filters"] = ["a_tot"]
    with pytest.raises(FilterError, match="filter 1 is not an object"):
        Filters.load(write(tmp_path, content))


# =============================================================================
# Drawing
# =============================================================================


@pytest.fixture
def close_figures():
    yield
    plt.close("all")


def test_plot_one_axes_per_pair_of_columns(table, close_figures):
    filters = Filters(
        [
            polygon(LEFT),
            polygon(RIGHT, kind="include"),
            polygon(LEFT, x="perim", y="fft_stat"),
        ]
    )
    axes = filters.plot(table)
    assert len(axes) == 2
    assert [(a.get_xlabel(), a.get_ylabel()) for a in axes] == [
        ("a_tot", "fft_stat"),
        ("perim", "fft_stat"),
    ]
    assert len(axes[0].patches) == 2
    assert len(axes[1].patches) == 1


def test_plot_draws_include_and_exclude_differently(table, close_figures):
    filters = Filters([polygon(LEFT), polygon(RIGHT, kind="include")])
    [axis] = filters.plot(table)
    exclude, include = axis.patches
    assert exclude.get_linestyle() == "--"
    assert include.get_linestyle() == "-"
    np.testing.assert_allclose(exclude.get_xy()[:4], LEFT)


def test_plot_without_keep_draws_every_cell(table, close_figures):
    [axis] = Filters([polygon(LEFT)]).plot(table)
    [points] = axis.collections
    assert len(points.get_offsets()) == len(table)
    assert axis.get_legend() is None


def test_plot_with_keep_counts_kept_and_discarded(table, close_figures):
    filters = Filters([polygon(LEFT)])
    [axis] = filters.plot(table, keep=filters.apply(table))
    discarded, kept = axis.collections
    assert len(discarded.get_offsets()) == 1
    assert len(kept.get_offsets()) == 3
    labels = [t.get_text() for t in axis.get_legend().get_texts()]
    assert labels == ["discarded (1)", "kept (3)"]


def test_plot_on_given_axes(table, close_figures):
    _, axis = plt.subplots()
    assert Filters([polygon(LEFT)]).plot(table, ax=axis) == [axis]

    _, axes = plt.subplots(1, 2)
    filters = Filters([polygon(LEFT), polygon(LEFT, x="perim")])
    assert filters.plot(table, ax=axes) == list(axes)


def test_plot_needs_one_axes_per_pair(table, close_figures):
    _, axis = plt.subplots()
    filters = Filters([polygon(LEFT), polygon(LEFT, x="perim")])
    with pytest.raises(FilterError, match="2 pair.* but 1 Axes given"):
        filters.plot(table, ax=axis)


def test_plot_needs_polygons(table):
    with pytest.raises(FilterError, match="no polygons to draw"):
        Filters().plot(table)


def test_plot_checks_the_columns(table):
    table.loc[11, "fft_stat"] = np.nan
    with pytest.raises(FilterError, match="missing values"):
        Filters([polygon(LEFT)]).plot(table)


# =============================================================================
# The window
# =============================================================================

SAMPLES = Path(__file__).parent.parent / "samples_cellid"


@pytest.fixture(scope="module")
def cells():
    """The sample experiment, with its annotated images."""
    return CellData.from_csv(str(SAMPLES))


@pytest.fixture
def window(cells):
    window = _Explorer(cells, "a_tot", "fft_stat", seed=1)
    window.figure.canvas.draw()
    yield window
    plt.close("all")


def click(axis, xy):
    """Move to a point of an Axes, in data units, and click."""
    for name in ("motion_notify_event", "button_press_event",
                 "button_release_event"):
        MouseEvent._from_ax_coords(name, axis, xy, 1)._process()


def draw(window, vertices):
    """Draw a polygon with the mouse, closing it on the first vertex."""
    for vertex in list(vertices) + [vertices[0]]:
        click(window.ax, vertex)


def press(window, name):
    click(window.buttons[name].ax, (0.5, 0.5))


def box(window, x=(0.1, 0.5), y=(0.1, 0.5)):
    """A rectangle between quantiles of the columns of the window."""
    df = window.df
    x0, x1 = df[window.x].quantile(list(x))
    y0, y1 = df[window.y].quantile(list(y))
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def message(window):
    return " ".join(t.get_text() for t in window.cells_ax.texts)


@pytest.mark.parametrize(
    "backend, expected",
    [
        ("TkAgg", True),
        ("QtAgg", True),
        ("MacOSX", True),
        ("Agg", False),
        ("pdf", False),
        ("module://matplotlib_inline.backend_inline", False),
        ("module://ipympl.backend_nbagg", False),
        ("widget", False),
        ("WebAgg", False),
    ],
)
def test_opens_a_window(backend, expected):
    assert _opens_a_window(backend) is expected


def test_explore_needs_a_window(cells, monkeypatch):
    monkeypatch.setattr(filters_module.matplotlib, "get_backend",
                        lambda: "module://matplotlib_inline.backend_inline")
    with pytest.raises(RuntimeError, match="%matplotlib tk"):
        explore(cells, "a_tot", "fft_stat")


def test_explore_waits_and_returns_the_filters(cells, monkeypatch):
    given = Filters([polygon(LEFT)], priority="include")
    shown = []
    monkeypatch.setattr(filters_module.matplotlib, "get_backend",
                        lambda: "TkAgg")
    monkeypatch.setattr(filters_module.plt, "show",
                        lambda block: shown.append(block))
    try:
        result = explore(cells, "a_tot", "fft_stat", filters=given)
    finally:
        plt.close("all")
    assert shown == [True]
    assert result == given


def test_window_starts_with_every_cell_kept(window, cells):
    kept = window.points["kept"].get_offsets()
    assert len(kept) == len(cells)
    assert window.ax.get_title() == f"{len(cells)} of {len(cells)} cells kept"
    assert "Draw a polygon" in message(window)
    assert window.buttons["priority"].label.get_text() == "Priority: exclude"


def test_drawing_a_polygon_shows_its_cells(window):
    vertices = box(window)
    draw(window, vertices)
    np.testing.assert_allclose(window.vertices, vertices)
    inside = PolygonFilter(x="a_tot", y="fft_stat", vertices=vertices)
    assert len(window.inside) == inside.contains(window.df).sum()
    assert len(window.sample) == 16
    assert set(window.sample) <= set(window.inside.index)
    assert window.cells_ax.images
    title = window.cells_ax.get_title()
    assert title == f"16 of {len(window.inside)} cells inside the polygon (BF)"


def test_other_cells_takes_another_sample(window):
    draw(window, box(window))
    first = list(window.sample)
    press(window, "other")
    assert list(window.sample) != first
    assert set(window.sample) <= set(window.inside.index)


def test_the_seed_repeats_the_sample(cells):
    samples = []
    for _ in range(2):
        window = _Explorer(cells, "a_tot", "fft_stat", seed=7)
        window.figure.canvas.draw()
        draw(window, box(window))
        samples.append(list(window.sample))
        plt.close(window.figure)
    assert samples[0] == samples[1]


def test_fewer_cells_than_n(window):
    draw(window, box(window, x=(0.0, 1.0), y=(0.9995, 1.0)))
    total = len(window.inside)
    assert 0 < total < 16
    assert len(window.sample) == total


def test_polygon_without_cells(window):
    x0, x1 = window.ax.get_xlim()
    y0, y1 = window.ax.get_ylim()
    corner = [(x1 - (x1 - x0) * f, y1 - (y1 - y0) * g)
              for f, g in ((0.02, 0.02), (0.01, 0.02), (0.01, 0.01))]
    draw(window, corner)
    assert len(window.inside) == 0
    assert message(window) == "No cells inside the polygon."


def test_exclude_adds_a_filter(window, cells):
    vertices = box(window)
    draw(window, vertices)
    press(window, "exclude")
    assert len(window.filters) == 1
    [added] = window.filters
    assert added.kind == "exclude"
    assert (added.x, added.y) == ("a_tot", "fft_stat")
    np.testing.assert_allclose(added.vertices, vertices)

    keep = window.filters.apply(cells)
    assert len(window.points["kept"].get_offsets()) == keep.sum()
    assert len(window.points["discarded"].get_offsets()) == (~keep).sum()
    assert len(window._patches) == 1
    assert window._patches[0].get_linestyle() == "--"
    assert window.vertices is None
    assert message(window) == "Exclude filter added."


def test_include_adds_a_filter(window):
    draw(window, box(window))
    press(window, "include")
    [added] = window.filters
    assert added.kind == "include"
    assert window._patches[0].get_linestyle() == "-"


def test_filters_add_up(window):
    draw(window, box(window, x=(0.0, 0.2)))
    press(window, "exclude")
    draw(window, box(window, x=(0.6, 0.9)))
    press(window, "exclude")
    assert len(window.filters) == 2
    assert len(window._patches) == 2


def test_a_filter_needs_a_polygon(window):
    press(window, "exclude")
    assert len(window.filters) == 0
    assert message(window) == "Draw a polygon first."


def test_hide_discarded_rescales_to_the_cells_kept(window):
    draw(window, box(window, x=(0.9, 1.0), y=(0.0, 1.0)))
    press(window, "exclude")
    before = window.ax.get_xlim()
    press(window, "hide")
    assert len(window.points["discarded"].get_offsets()) == 0
    assert window.ax.get_xlim()[1] < before[1]
    assert window.buttons["hide"].label.get_text() == "Show discarded"
    press(window, "hide")
    assert window.ax.get_xlim() == before


def test_cells_shown_are_only_the_kept_ones_when_hidden(window):
    vertices = box(window, x=(0.0, 0.5))
    draw(window, vertices)
    press(window, "exclude")
    press(window, "hide")
    draw(window, box(window, x=(0.0, 0.9)))
    assert window.keep[window.inside.index].all()


def test_priority_button(window):
    press(window, "priority")
    assert window.filters.priority == "include"
    assert window.buttons["priority"].label.get_text() == "Priority: include"
    press(window, "priority")
    assert window.filters.priority == "exclude"


def test_filters_on_other_columns_are_grey(cells):
    other = PolygonFilter(
        x="a_tot", y="perim", kind="exclude",
        vertices=[(0, 0), (300, 0), (300, 1000), (0, 1000)],
    )
    window = _Explorer(cells, "a_tot", "fft_stat", filters=Filters([other]))
    try:
        grey = window.points["other"]
        assert len(grey.get_offsets()) == other.contains(cells).sum()
        assert len(window.points["discarded"].get_offsets()) == 0
        assert grey.get_label().startswith("discarded by filters on other")
        assert window._patches == []
    finally:
        plt.close(window.figure)


def test_a_dataframe_has_no_images(cells):
    window = _Explorer(cells.get_dataframe(), "a_tot", "fft_stat")
    try:
        window.figure.canvas.draw()
        draw(window, box(window))
        assert "Images need a CellData" in message(window)
        assert window.sample is None
    finally:
        plt.close(window.figure)


def test_window_checks_its_arguments(cells):
    with pytest.raises(FilterError, match="'area' not in the table"):
        _Explorer(cells, "area", "fft_stat")
    with pytest.raises(FilterError, match="filters must be a Filters"):
        _Explorer(cells, "a_tot", "fft_stat", filters=[polygon(LEFT)])
    plt.close("all")


def test_other_cells_before_drawing(window):
    press(window, "other")
    assert "Draw a polygon" in message(window)


def test_an_open_polygon_is_ignored(window):
    window.on_polygon([(0, 0), (1, 1)])
    assert window.inside is None


def test_hide_when_every_cell_is_discarded(window):
    draw(window, box(window, x=(0.0, 1.0), y=(0.0, 1.0)))
    x0, x1 = window.ax.get_xlim()
    y0, y1 = window.ax.get_ylim()
    window.vertices = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    press(window, "exclude")
    assert window.keep.sum() == 0
    limits = window.ax.get_xlim()
    press(window, "hide")
    assert window.ax.get_xlim() == limits


# =============================================================================
# The controls of the window
# =============================================================================


def test_default_columns_are_x_y_and_the_shape_ones(window):
    assert window.columns == [
        "a_tot", "fft_stat", "num_pix", "perim", "maj_axis", "min_axis"
    ]
    assert [t.get_text() for t in window.radios["x"].labels] == window.columns
    assert window.radios["x"].value_selected == "a_tot"
    assert window.radios["y"].value_selected == "fft_stat"


def test_columns_of_ones_own(cells):
    cells = CellData(path=cells._path, df=cells.get_dataframe())
    cells["roughness"] = cells.perim / cells.maj_axis
    window = _Explorer(cells, "a_tot", "roughness", columns=["perim"])
    try:
        assert window.columns == ["a_tot", "roughness", "perim"]
    finally:
        plt.close(window.figure)


def test_columns_are_checked(cells):
    with pytest.raises(FilterError, match="'area' not in the table"):
        _Explorer(cells, "a_tot", "fft_stat", columns=["area"])
    table = cells.get_dataframe()
    table["name"] = "cell"
    with pytest.raises(FilterError, match="'name' is not numeric"):
        _Explorer(table, "a_tot", "fft_stat", columns=["name"])
    plt.close("all")


@pytest.mark.parametrize("n", [0, -3, 2.5, True, "16"])
def test_n_is_checked(cells, n):
    with pytest.raises(FilterError, match="n must be a positive integer"):
        _Explorer(cells, "a_tot", "fft_stat", n=n)
    plt.close("all")


def test_choosing_other_columns(window):
    draw(window, box(window))
    press(window, "exclude")
    draw(window, box(window, x=(0.5, 0.9)))   # left open: forgotten
    window.radios["x"].set_active(window.columns.index("perim"))
    assert (window.x, window.y) == ("perim", "fft_stat")
    assert window.ax.get_xlabel() == "perim"
    assert window.vertices is None and window.inside is None
    # The filter on a_tot and fft_stat is now on other columns: grey.
    assert window._patches == []
    assert len(window.points["discarded"].get_offsets()) == 0
    assert len(window.points["other"].get_offsets()) == (~window.keep).sum()

    window.radios["x"].set_active(window.columns.index("a_tot"))
    assert len(window._patches) == 1


def test_filters_on_two_pairs_in_one_window(window, cells):
    draw(window, box(window, x=(0.0, 0.1)))
    press(window, "exclude")
    window.radios["y"].set_active(window.columns.index("perim"))
    draw(window, box(window, y=(0.9, 1.0), x=(0.0, 1.0)))
    press(window, "exclude")
    pairs = [(p.x, p.y) for p in window.filters]
    assert pairs == [("a_tot", "fft_stat"), ("a_tot", "perim")]
    assert window.keep.sum() == window.filters.apply(cells).sum()


def test_x_and_y_must_differ(window):
    window.radios["x"].set_active(window.columns.index("fft_stat"))
    assert (window.x, window.y) == ("a_tot", "fft_stat")
    assert window.radios["x"].value_selected == "a_tot"
    assert "x and y are both 'fft_stat'" in message(window)


def test_a_column_with_missing_values_is_not_plotted(cells):
    table = cells.get_dataframe()
    table.loc[table.index[0], "perim"] = np.nan
    window = _Explorer(table, "a_tot", "fft_stat")
    try:
        window.radios["y"].set_active(window.columns.index("perim"))
        assert window.y == "fft_stat"
        assert window.radios["y"].value_selected == "fft_stat"
        assert "missing values in 'perim'" in message(window)
    finally:
        plt.close(window.figure)


def test_channels_come_from_the_table(window):
    assert window.channels == ["BF", "CFP", "RFP", "TFP", "YFP"]
    assert window.radios["channel"].value_selected == "BF"


def test_another_channel_shows_the_same_cells(window):
    draw(window, box(window))
    sample = list(window.sample)
    window.radios["channel"].set_active(window.channels.index("YFP"))
    assert window.channel == "YFP"
    assert list(window.sample) == sample
    assert window.cells_ax.get_title().endswith("(YFP)")


def test_a_channel_without_images(cells):
    window = _Explorer(cells, "a_tot", "fft_stat", channel="GFP", seed=1)
    try:
        window.figure.canvas.draw()
        assert window.channels[-1] == "GFP"
        draw(window, box(window))
        assert message(window).startswith("No images of GFP")
    finally:
        plt.close(window.figure)


def test_cells_shown(window):
    draw(window, box(window))
    window.n_box.set_val("4")
    assert window.n == 4
    assert len(window.sample) == 4
    assert window.cells_ax.get_title().startswith("4 of ")


def test_cells_shown_before_drawing(window):
    window.n_box.set_val("9")
    assert window.n == 9
    assert window.sample is None


@pytest.mark.parametrize("text", ["many", "0", "-2"])
def test_cells_shown_must_be_a_number(window, text):
    window.n_box.set_val(text)
    assert window.n == 16
    assert window.n_box.text == "16"
    assert f"{text!r} is not a number of cells" in message(window)


def test_levels_of_grey(window):
    draw(window, box(window))
    values = window._image.get_array().compressed()
    assert window._image.get_clim() == (values.min(), values.max())
    window.levels_slider.set_val((0.1, 0.9))
    low, high = np.quantile(values, [0.1, 0.9])
    assert window._image.get_clim() == pytest.approx((low, high))
    press(window, "other")   # a new sample keeps the levels
    values = window._image.get_array().compressed()
    low, high = np.quantile(values, [0.1, 0.9])
    assert window._image.get_clim() == pytest.approx((low, high))


def test_levels_before_drawing(window):
    window.levels_slider.set_val((0.2, 0.8))
    assert window.levels == (0.2, 0.8)


def test_levels_of_a_flat_image(window):
    draw(window, box(window))
    window._image.set_data(np.ones((10, 10)))
    window.set_levels((0.5, 0.5))
    assert window._image.get_clim() == (1.0, 2.0)
