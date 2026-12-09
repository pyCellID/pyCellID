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

# =============================================================================
# DOCS
# =============================================================================

"""Choose the cells to keep with polygons drawn on plots of two columns.

A :class:`PolygonFilter` is a polygon on the plot of two columns of a table
(area against ``fft_stat``, for example) that keeps (``"include"``) or
discards (``"exclude"``) the cells inside it. :class:`Filters` holds a set of
them with the ``priority`` that composes them, applies them to a table and
saves them to a readable file, so the same cleaning can be repeated on
another experiment.

The tables are never modified: :meth:`Filters.apply` returns a boolean
``Series``, ``True`` for the cells to keep. This is the Python version of the
filters of the ``shinyCell`` app of rcell2; the design is in
``docs/source/design/filters.rst``.
"""

# =============================================================================
# IMPORTS
# =============================================================================

import json
import math
import numbers
import re
from pathlib import Path

import attr

import matplotlib
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon
from matplotlib.path import Path as MplPath
from matplotlib.widgets import (
    Button,
    PolygonSelector,
    RadioButtons,
    RangeSlider,
    TextBox,
)

import numpy as np

import pandas as pd

from .core import CellData
from .images import array_img

# =============================================================================
# CONSTANTS
# =============================================================================

#: The kinds of polygon: keep or discard the cells inside it.
KINDS = ("include", "exclude")

#: The kind that wins when the polygons overlap. ``"exclude"`` is
#: *Discard > Keep* in rcell2 (its default), ``"include"`` is
#: *Keep > Discard*.
PRIORITIES = ("exclude", "include")

#: Version of the format of the file written by :meth:`Filters.save`.
FORMAT = 1


class FilterError(ValueError):
    """A filter is invalid or cannot be applied to a table."""


# =============================================================================
# POLYGONS
# =============================================================================


def _is_number(value):
    return isinstance(value, numbers.Real) and not isinstance(value, bool)


def _to_vertices(value):
    try:
        pairs = [tuple(vertex) for vertex in value]
    except TypeError:
        pairs = None
    if pairs is None or not all(
        len(pair) == 2 and all(map(_is_number, pair)) for pair in pairs
    ):
        raise FilterError(
            f"the vertices must be (x, y) pairs of numbers, not {value!r}"
        )
    return tuple((float(x), float(y)) for x, y in pairs)


def _check_vertices(instance, attribute, value):
    if len(value) < 3:
        raise FilterError(
            f"a polygon needs at least three vertices, not {len(value)}"
        )
    for vertex in value:
        if not all(math.isfinite(v) for v in vertex):
            raise FilterError(
                f"vertex {vertex} is not a pair of finite numbers"
            )


def _check_column_name(instance, attribute, value):
    if not isinstance(value, str) or not value:
        raise FilterError(
            f"{attribute.name} must be a column name, not {value!r}"
        )


def _check_choice(choices):
    def check(instance, attribute, value):
        if value not in choices:
            options = " or ".join(repr(c) for c in choices)
            raise FilterError(
                f"{attribute.name} must be {options}, not {value!r}"
            )

    return check


@attr.s(frozen=True)
class PolygonFilter:
    """A polygon on the plot of two columns that keeps or discards cells.

    The object cannot be changed once made; every value is checked when it
    is created.

    Parameters
    ----------
    x, y : str
        The columns of the table on the horizontal and vertical axes. They
        must be different.
    vertices : sequence of (x, y) pairs
        The corners of the polygon, in the units of the columns; at least
        three. The polygon is closed from the last vertex to the first.
    kind : {"exclude", "include"}
        Whether the cells inside the polygon are discarded (the default) or
        kept.

    Raises
    ------
    FilterError
        For fewer than three vertices, a vertex that is not a pair of finite
        numbers, an unknown kind or ``x`` equal to ``y``.

    Examples
    --------
    >>> from pycellid.filters import PolygonFilter
    >>> debris = PolygonFilter(
    ...     x="a_tot", y="fft_stat", kind="exclude",
    ...     vertices=[(0, 0.45), (380, 0.45), (380, 1.4), (0, 1.4)])
    >>> debris.kind
    'exclude'
    """

    x = attr.ib(validator=_check_column_name)
    y = attr.ib(validator=_check_column_name)
    vertices = attr.ib(converter=_to_vertices, validator=_check_vertices)
    kind = attr.ib(default="exclude", validator=_check_choice(KINDS))

    def __attrs_post_init__(self):
        """Check that the two columns are different."""
        if self.x == self.y:
            raise FilterError(f"x and y are the same column: {self.x!r}")

    def contains(self, data):
        """Tell which cells of a table are inside the polygon.

        Parameters
        ----------
        data : CellData or pandas.DataFrame
            The table, with the columns ``x`` and ``y``.

        Returns
        -------
        pandas.Series
            Booleans with the index of the table: ``True`` for the cells
            inside the polygon. A point exactly on an edge may count as
            inside or outside.

        Raises
        ------
        FilterError
            If a column is not in the table, is not numeric, or has missing
            values.
        """
        df = _frame(data)
        _check_columns(df, [self.x, self.y])
        points = df[[self.x, self.y]].to_numpy(dtype=float)
        inside = MplPath(self.vertices).contains_points(points)
        return pd.Series(inside, index=df.index, name=None)

    def to_dict(self):
        """Return the filter as plain values, as it is saved in a file."""
        return {
            "x": self.x,
            "y": self.y,
            "kind": self.kind,
            "vertices": [list(vertex) for vertex in self.vertices],
        }


def _frame(data):
    if isinstance(data, CellData):
        return data._df
    if isinstance(data, pd.DataFrame):
        return data
    raise TypeError(
        f"expected a CellData or a pandas DataFrame, not {type(data).__name__}"
    )


def _check_columns(df, columns):
    """Fail on a missing or non-numeric column, or on missing values."""
    unknown = [c for c in columns if c not in df.columns]
    if unknown:
        raise FilterError(
            f"column(s) {', '.join(map(repr, unknown))} not in the table; "
            f"available: {', '.join(map(str, df.columns))}"
        )
    for column in columns:
        if not pd.api.types.is_numeric_dtype(df[column]):
            raise FilterError(f"column {column!r} is not numeric")
    missing = df[columns].isna().any(axis=1)
    if missing.any():
        with_missing = [c for c in columns if df[c].isna().any()]
        raise FilterError(
            f"{missing.sum()} cell(s) have missing values in "
            f"{', '.join(map(repr, with_missing))}. Decide what to do with "
            "them before filtering, for example with "
            f"data.dropna(subset={with_missing!r})."
        )


# =============================================================================
# SETS OF POLYGONS
# =============================================================================


def _to_polygons(value):
    polygons = tuple(value)
    for polygon in polygons:
        if not isinstance(polygon, PolygonFilter):
            raise FilterError(
                f"expected PolygonFilter objects, not {type(polygon).__name__}"
            )
    return polygons


@attr.s(frozen=True)
class Filters:
    """A set of polygon filters and the priority that composes them.

    The polygons and the priority always travel together: they are applied,
    saved and read as one object. The object cannot be changed once made;
    :meth:`add` returns a new one.

    Parameters
    ----------
    polygons : sequence of PolygonFilter, optional
        The polygons, on any pairs of columns. With none, every cell is
        kept.
    priority : {"exclude", "include"}
        The kind that wins where polygons overlap:

        * ``"exclude"`` (*Discard > Keep* in rcell2, the default): a cell is
          kept when it is inside some include polygon (or there are none)
          **and** inside no exclude polygon. As soon as there is an include
          polygon, only the cells inside it can be kept.
        * ``"include"`` (*Keep > Discard*): a cell is kept when it is
          inside some include polygon **or** inside no exclude polygon.
          Include polygons rescue cells from the exclude polygons.

    Raises
    ------
    FilterError
        For an object that is not a ``PolygonFilter`` or an unknown
        priority.

    Examples
    --------
    >>> from pycellid.filters import Filters, PolygonFilter
    >>> debris = PolygonFilter(
    ...     x="a_tot", y="fft_stat", kind="exclude",
    ...     vertices=[(0, 0.45), (380, 0.45), (380, 1.4), (0, 1.4)])
    >>> filters = Filters([debris], priority="exclude")
    >>> keep = filters.apply(data)  # doctest: +SKIP
    >>> cells = data[keep]  # doctest: +SKIP
    >>> filters.save("filters.json")  # doctest: +SKIP
    """

    polygons = attr.ib(default=(), converter=_to_polygons)
    priority = attr.ib(default="exclude", validator=_check_choice(PRIORITIES))

    def __len__(self):
        """Return the number of polygons."""
        return len(self.polygons)

    def __iter__(self):
        """Iterate over the polygons."""
        return iter(self.polygons)

    def add(self, polygon):
        """Return a new ``Filters`` with one more polygon.

        Parameters
        ----------
        polygon : PolygonFilter
            The polygon to add, after the others.

        Returns
        -------
        Filters
            The same priority, with the polygon added.
        """
        return attr.evolve(self, polygons=self.polygons + (polygon,))

    def apply(self, data):
        """Tell which cells of a table to keep.

        The table is not modified: select with the result
        (``data[keep]``), count with it (``keep.sum()``) or save it as a
        column.

        Parameters
        ----------
        data : CellData or pandas.DataFrame
            The table, with the columns of every polygon.

        Returns
        -------
        pandas.Series
            Booleans with the index of the table: ``True`` for the cells to
            keep.

        Raises
        ------
        FilterError
            If a column of a polygon is not in the table, is not numeric,
            or has missing values. Missing values are not handled: what to
            do with them depends on the experiment, and is decided with
            pandas before filtering.
        """
        df = _frame(data)
        pairs = ((p.x, p.y) for p in self.polygons)
        columns = list(dict.fromkeys(c for pair in pairs for c in pair))
        _check_columns(df, columns)

        in_include = pd.Series(False, index=df.index)
        in_exclude = pd.Series(False, index=df.index)
        for polygon in self.polygons:
            if polygon.kind == "include":
                in_include |= polygon.contains(df)
            else:
                in_exclude |= polygon.contains(df)

        if self.priority == "exclude":
            has_include = any(p.kind == "include" for p in self.polygons)
            keep = (in_include | (not has_include)) & ~in_exclude
        else:
            keep = in_include | ~in_exclude
        return keep

    def plot(self, data, keep=None, ax=None):
        """Draw the cells and the polygons, one plot per pair of columns.

        Each pair of columns used by the polygons gets its own plot: the
        cells as points and the polygons on top, include polygons with a
        solid green line and exclude polygons with a dashed black line.

        Parameters
        ----------
        data : CellData or pandas.DataFrame
            The table, with the columns of every polygon.
        keep : pandas.Series, optional
            The result of :meth:`apply`, or any boolean ``Series`` with the
            index of the table. When given, the cells kept are drawn in blue
            and those discarded in red, with their numbers in the legend.
        ax : matplotlib.axes.Axes or sequence of Axes, optional
            Where to draw, one ``Axes`` per pair of columns. By default a
            new figure is made.

        Returns
        -------
        list of matplotlib.axes.Axes
            One per pair of columns, in the order of the polygons.

        Raises
        ------
        FilterError
            If there are no polygons, if ``ax`` does not have one ``Axes``
            per pair of columns, or for the reasons of :meth:`apply`.
        """
        df = _frame(data)
        pairs = list(dict.fromkeys((p.x, p.y) for p in self.polygons))
        if not pairs:
            raise FilterError("there are no polygons to draw")
        _check_columns(df, [c for pair in pairs for c in pair])

        if ax is None:
            _, axes = plt.subplots(
                1, len(pairs), figsize=(5 * len(pairs), 4.5), squeeze=False
            )
            axes = list(axes[0])
        else:
            axes = list(np.atleast_1d(ax))
            if len(axes) != len(pairs):
                raise FilterError(
                    f"{len(pairs)} pair(s) of columns to draw, "
                    f"but {len(axes)} Axes given"
                )

        for axis, (x, y) in zip(axes, pairs):
            if keep is None:
                axis.scatter(df[x], df[y], s=4, alpha=0.5, color="0.4")
            else:
                kept = keep.reindex(df.index, fill_value=False).astype(bool)
                for mask, color, label in (
                    (~kept, "tab:red", "discarded"),
                    (kept, "tab:blue", "kept"),
                ):
                    axis.scatter(
                        df.loc[mask, x], df.loc[mask, y], s=4, alpha=0.5,
                        color=color, label=f"{label} ({mask.sum()})",
                    )
                axis.legend(loc="best", markerscale=3, framealpha=0.9)
            for polygon in self.polygons:
                if (polygon.x, polygon.y) != (x, y):
                    continue
                include = polygon.kind == "include"
                axis.add_patch(
                    Polygon(
                        polygon.vertices, closed=True, fill=False,
                        linewidth=1.5, linestyle="-" if include else "--",
                        color="tab:green" if include else "black",
                    )
                )
            axis.set_xlabel(x)
            axis.set_ylabel(y)
        return axes

    def to_dict(self):
        """Return the filters as plain values, as they are saved in a file."""
        return {
            "pycellid_filters": FORMAT,
            "priority": self.priority,
            "filters": [polygon.to_dict() for polygon in self.polygons],
        }

    def save(self, path):
        """Write the filters and their priority to a JSON file.

        The file is readable and small, with one vertex per line, so it can
        be kept next to the tables and under version control.

        Parameters
        ----------
        path : str or pathlib.Path
            The file to write; it is replaced if it exists.
        """
        text = json.dumps(self.to_dict(), indent=2)
        # One vertex per line: [x, y]
        text = re.sub(r"\[\s+(\S+),\s+(\S+)\s+\]", r"[\1, \2]", text)
        Path(path).write_text(text + "\n", encoding="utf-8")

    @classmethod
    def load(cls, path):
        """Read the filters written by :meth:`save`.

        Every field is checked.

        Parameters
        ----------
        path : str or pathlib.Path
            The file to read.

        Returns
        -------
        Filters

        Raises
        ------
        FilterError
            If the file is not a filters file of pyCellID, or a field is
            missing, unknown or invalid.
        """
        try:
            content = json.loads(Path(path).read_text(encoding="utf-8"))
        except json.JSONDecodeError as error:
            raise FilterError(f"{path}: not a JSON file ({error})") from None
        try:
            return cls._from_dict(content)
        except FilterError as error:
            raise FilterError(f"{path}: {error}") from None

    @classmethod
    def _from_dict(cls, content):
        if not isinstance(content, dict) or "pycellid_filters" not in content:
            raise FilterError("not a filters file of pyCellID")
        version = content["pycellid_filters"]
        if not _is_number(version) or version != FORMAT:
            raise FilterError(f"unknown version of the format: {version!r}")
        expected = {"pycellid_filters", "priority", "filters"}
        _check_keys(content, expected, "file")
        if not isinstance(content["filters"], list):
            raise FilterError("'filters' must be a list")
        polygons = []
        for number, item in enumerate(content["filters"], start=1):
            where = f"filter {number}"
            if not isinstance(item, dict):
                raise FilterError(f"{where} is not an object")
            _check_keys(item, {"x", "y", "kind", "vertices"}, where)
            try:
                polygons.append(PolygonFilter(**item))
            except FilterError as error:
                raise FilterError(f"{where}: {error}") from None
        return cls(polygons, priority=content["priority"])


def _check_keys(content, expected, where):
    missing = sorted(expected - set(content))
    unknown = sorted(set(content) - expected)
    if missing:
        raise FilterError(f"{where}: missing {', '.join(map(repr, missing))}")
    if unknown:
        raise FilterError(f"{where}: unknown {', '.join(map(repr, unknown))}")


# =============================================================================
# THE WINDOW
# =============================================================================

#: Backends that cannot open a window that waits for the user: those that
#: only write files, and those that draw inside a notebook or a browser.
_FILE_BACKENDS = ("agg", "cairo", "pdf", "pgf", "ps", "svg", "template")
_NOTEBOOK_BACKENDS = ("inline", "ipympl", "widget", "nbagg", "webagg")


def _opens_a_window(backend):
    name = backend.lower()
    if name in _FILE_BACKENDS:
        return False
    return not any(part in name for part in _NOTEBOOK_BACKENDS)


#: Colours of the cells, as in :meth:`Filters.plot`.
_KEPT, _DISCARDED, _OTHER = "tab:blue", "tab:red", "0.75"

#: Columns offered for the axes when ``columns`` is not given, besides ``x``
#: and ``y``: the measurements of shape that are in the table.
SHAPE_COLUMNS = ("a_tot", "num_pix", "fft_stat", "perim", "maj_axis",
                 "min_axis")

_HELP = (
    "Click to place the vertices of a polygon; click the first one to close "
    "it. Drag a vertex to move it, Esc to start again."
)


def explore(data, x, y, *, filters=None, columns=None, channel="BF", n=16,
            seed=None):
    """Look at the cells and draw filters in a window.

    The window shows, in the middle, the cells on the plot of two columns,
    coloured as kept or discarded by the filters, and on the right a sample
    of the cells inside the polygon being drawn, cropped from the annotated
    images. On the left, the columns of the axes, the channel of the images
    and the number of cells can be changed; under the cells, their levels of
    grey (brightness and contrast). The buttons turn the polygon into a
    filter, take another sample of cells, hide the discarded cells and
    change the priority. Several filters, on several pairs of columns, can
    be drawn before closing the window.

    The call waits until the window is closed and returns the filters: the
    ones given and the ones drawn. The data is not changed.

    Parameters
    ----------
    data : CellData or pandas.DataFrame
        The table. With a ``CellData`` (as returned by
        :func:`pycellid.cellid.read_results`) the cells are shown from its
        annotated images; a ``DataFrame`` has no images, and only the plot
        is shown.
    x, y : str
        The columns of the plot when the window opens. Any numeric column,
        including the ones created by the user.
    filters : Filters, optional
        Filters drawn before, on these or other columns. The cells they
        discard because of other columns are drawn in grey.
    columns : sequence of str, optional
        The columns offered for the axes. By default ``x``, ``y`` and the
        measurements of shape in the table (:data:`SHAPE_COLUMNS`); pass the
        columns created by the user here to choose them in the window.
    channel : str
        The image of the cells when the window opens: ``"BF"`` (the
        default) or a fluorescence channel. The window offers ``BF`` and
        the channels with a ``f_tot_*`` column.
    n : int
        How many cells to show at a time; it can be changed in the window.
    seed : int, optional
        Seed of the random samples of cells, to see the same ones again.

    Returns
    -------
    Filters
        The filters given plus the ones drawn, with the priority chosen in
        the window.

    Raises
    ------
    RuntimeError
        If matplotlib cannot open a window: in Jupyter, run
        ``%matplotlib tk`` (or ``qt``) first.
    FilterError
        For a column that is not in the table or is not numeric, or for
        missing values in ``x`` or ``y``.

    Examples
    --------
    >>> from pycellid.filters import explore
    >>> filters = explore(data, x="a_tot", y="fft_stat")  # doctest: +SKIP
    >>> filters = explore(data, x="el_perim", y="perim", filters=filters,
    ...                   columns=["el_perim", "perim", "a_tot"],
    ...                   )  # doctest: +SKIP
    >>> filters.save("filters.json")  # doctest: +SKIP
    """
    backend = matplotlib.get_backend()
    if not _opens_a_window(backend):
        raise RuntimeError(
            f"explore needs a window, and the matplotlib backend {backend!r} "
            "cannot open one. In Jupyter, run %matplotlib tk (or qt) first. "
            "In a script, Tk may be missing: on some Linux systems it is "
            "the package python3-tk."
        )
    window = _Explorer(
        data, x, y, filters=filters, columns=columns, channel=channel, n=n,
        seed=seed,
    )
    plt.show(block=True)
    return window.filters


def _channels(df, channel):
    """BF and the channels with a total fluorescence column."""
    found = [c[len("f_tot_"):].upper() for c in df.columns
             if c.startswith("f_tot_") and "_" not in c[len("f_tot_"):]]
    return list(dict.fromkeys(["BF", *found, channel]))


class _Explorer:
    """The window of :func:`explore`, without the waiting.

    Kept apart so it can be tested without a screen: the tests call the
    same methods the widgets call.
    """

    def __init__(self, data, x, y, *, filters=None, columns=None,
                 channel="BF", n=16, seed=None):
        self.df = _frame(data)
        self.path = data._path if isinstance(data, CellData) else None
        self.filters = Filters() if filters is None else filters
        if not isinstance(self.filters, Filters):
            raise FilterError(
                f"filters must be a Filters, not {type(filters).__name__}"
            )
        if columns is None:
            columns = [c for c in SHAPE_COLUMNS if c in self.df.columns]
        self.columns = list(dict.fromkeys([x, y, *columns]))
        _check_columns(self.df, [x, y])
        unknown = [c for c in self.columns if c not in self.df.columns]
        if unknown:
            _check_columns(self.df, unknown)
        for column in self.columns:
            if not pd.api.types.is_numeric_dtype(self.df[column]):
                raise FilterError(f"column {column!r} is not numeric")
        self.filters.apply(self.df)  # check the columns of the filters
        if isinstance(n, bool) or not isinstance(n, numbers.Integral) \
                or n < 1:
            raise FilterError(f"n must be a positive integer, not {n!r}")

        self.x, self.y = x, y
        self.channel, self.n = channel, int(n)
        self.channels = _channels(self.df, channel)
        self.rng = np.random.default_rng(seed)
        self.hide = False
        self.vertices = None
        self.inside = None
        self.sample = None
        self.levels = (0.0, 1.0)
        self._image = None
        self._patches = []

        self.figure = plt.figure(figsize=(14, 7.5))
        grid = self.figure.add_gridspec(
            1, 2, left=0.24, right=0.99, top=0.88, bottom=0.2, wspace=0.12
        )
        self.ax = self.figure.add_subplot(grid[0])
        self.cells_ax = self.figure.add_subplot(grid[1])
        self.cells_ax.set_axis_off()
        self.figure.text(0.24, 0.95, _HELP, fontsize=9, color="0.3")

        self.points = {
            name: self.ax.scatter([], [], s=4, alpha=0.6, color=color)
            for name, color in (
                ("other", _OTHER), ("discarded", _DISCARDED), ("kept", _KEPT)
            )
        }
        self._add_controls()
        self.selector = PolygonSelector(
            self.ax, self.on_polygon, useblit=True,
            props={"color": "tab:orange", "linewidth": 1.5},
        )
        self.update()
        self.message("Draw a polygon to see its cells.")

    def _add_controls(self):
        figure = self.figure
        self.buttons = {}
        labels = [
            ("exclude", "Exclude", lambda event: self.add("exclude")),
            ("include", "Include", lambda event: self.add("include")),
            ("other", "Other cells", lambda event: self.show_cells()),
            ("hide", "Hide discarded", lambda event: self.toggle_hide()),
            ("priority", "", lambda event: self.toggle_priority()),
        ]
        for number, (name, label, action) in enumerate(labels):
            left = 0.24 + number * 0.15
            button = Button(figure.add_axes([left, 0.05, 0.135, 0.065]),
                            label)
            button.on_clicked(action)
            self.buttons[name] = button

        # The columns of the axes and the channel, on the left.
        top = 0.88
        self.radios = {}
        for name, title, labels, active in (
            ("x", "x axis", self.columns, self.columns.index(self.x)),
            ("y", "y axis", self.columns, self.columns.index(self.y)),
            ("channel", "Channel of the cells", self.channels,
             self.channels.index(self.channel)),
        ):
            size = min(0.032 * len(labels) + 0.02, 0.26)
            axis = figure.add_axes([0.01, top - size, 0.15, size])
            axis.set_title(title, fontsize=9, loc="left")
            radio = RadioButtons(axis, labels, active=active)
            for text in radio.labels:
                text.set_fontsize(8)
            self.radios[name] = radio
            top -= size + 0.05
        self.radios["x"].on_clicked(lambda label: self.set_axes(x=label))
        self.radios["y"].on_clicked(lambda label: self.set_axes(y=label))
        self.radios["channel"].on_clicked(self.set_channel)

        # How many cells, and their levels of grey, under the cells.
        self.n_box = TextBox(
            figure.add_axes([0.70, 0.125, 0.04, 0.04]), "Cells shown ",
            initial=str(self.n),
        )
        self.n_box.label.set_fontsize(9)
        self.n_box.on_submit(self.set_n)
        self.levels_slider = RangeSlider(
            figure.add_axes([0.87, 0.13, 0.11, 0.03]), "Levels of grey",
            0.0, 1.0, valinit=self.levels,
        )
        self.levels_slider.label.set_fontsize(9)
        self.levels_slider.valtext.set_visible(False)
        self.levels_slider.on_changed(self.set_levels)

    # -------------------------------------------------------------------------
    # What the widgets and the selector call
    # -------------------------------------------------------------------------

    def on_polygon(self, vertices):
        """Show the cells inside a polygon just closed or changed."""
        self.vertices = [tuple(v) for v in vertices]
        if len(self.vertices) < 3:
            return
        candidates = self.df[self.keep] if self.hide else self.df
        inside = MplPath(self.vertices).contains_points(
            candidates[[self.x, self.y]].to_numpy(dtype=float)
        )
        self.inside = candidates[inside]
        self.show_cells()

    def show_cells(self):
        """Show a new random sample of the cells inside the polygon."""
        if self.inside is None:
            return self.message("Draw a polygon to see its cells.")
        total = len(self.inside)
        if total == 0:
            return self.message("No cells inside the polygon.")
        if self.path is None:
            return self.message(
                f"{total} cells inside the polygon.\n"
                "Images need a CellData, as read_results returns."
            )
        count = min(self.n, total)
        rows = self.rng.choice(total, size=count, replace=False)
        self.sample = self.inside.index[rows]
        self._draw_sample()

    def _draw_sample(self):
        sample = self.df.loc[self.sample]
        try:
            grid = array_img(
                sample, self.path, channel=self.channel, n=len(sample)
            )
        except OSError as error:  # no image of that channel
            return self.message(f"No images of {self.channel}:\n{error}")
        self.cells_ax.clear()
        self.cells_ax.set_axis_off()
        self._image = self.cells_ax.imshow(grid, cmap="Greys")
        self._apply_levels()
        self.cells_ax.set_title(
            f"{len(sample)} of {len(self.inside)} cells inside the polygon "
            f"({self.channel})",
            fontsize=10,
        )
        self.figure.canvas.draw_idle()

    def add(self, kind):
        """Turn the polygon drawn into a filter of the given kind."""
        if self.vertices is None or len(self.vertices) < 3:
            return self.message("Draw a polygon first.")
        polygon = PolygonFilter(
            x=self.x, y=self.y, vertices=self.vertices, kind=kind
        )
        self.filters = self.filters.add(polygon)
        self._forget_polygon()
        self.update()
        self.message(f"{kind.capitalize()} filter added.")

    def set_axes(self, x=None, y=None):
        """Plot another pair of columns."""
        x = self.x if x is None else x
        y = self.y if y is None else y
        if (x, y) == (self.x, self.y):
            return
        if x == y:
            return self._refuse_axes(f"x and y are both {x!r}.")
        try:
            _check_columns(self.df, [x, y])
        except FilterError as error:
            return self._refuse_axes(str(error))
        self.x, self.y = x, y
        self._forget_polygon()
        self.update()
        self.message("Draw a polygon to see its cells.")

    def _refuse_axes(self, reason):
        """Select again the columns plotted, and say why."""
        for name, column in (("x", self.x), ("y", self.y)):
            radio = self.radios[name]
            if radio.value_selected != column:
                radio.set_active(self.columns.index(column))
        self.message(reason)

    def set_channel(self, channel):
        """Show the same cells in another channel."""
        self.channel = channel
        if self.sample is not None:
            self._draw_sample()

    def set_n(self, text):
        """Change how many cells are shown, and show a new sample."""
        try:
            n = int(text)
        except ValueError:
            n = 0
        if n < 1:
            self.n_box.set_val(str(self.n))
            return self.message(f"{text!r} is not a number of cells.")
        self.n = n
        if self.inside is not None:
            self.show_cells()

    def set_levels(self, levels):
        """Set the levels of grey of the cells.

        ``levels`` are two fractions of the pixels: those below the first
        are drawn white, those above the second black.
        """
        self.levels = tuple(levels)
        self._apply_levels()
        self.figure.canvas.draw_idle()

    def toggle_hide(self):
        """Hide or show the discarded cells, rescaling the axes."""
        self.hide = not self.hide
        self.update()

    def toggle_priority(self):
        """Change which kind of polygon wins where they overlap."""
        other = "include" if self.filters.priority == "exclude" else "exclude"
        self.filters = attr.evolve(self.filters, priority=other)
        self.update()

    # -------------------------------------------------------------------------
    # Drawing
    # -------------------------------------------------------------------------

    def _forget_polygon(self):
        self.selector.clear()
        self.vertices = None
        self.inside = None
        self.sample = None

    def _apply_levels(self):
        if self._image is None:
            return
        values = self._image.get_array().compressed()
        low, high = np.quantile(values, self.levels)
        if high <= low:
            high = low + 1
        self._image.set_clim(low, high)

    def message(self, text):
        """Write a message where the cells are shown."""
        self.cells_ax.clear()
        self.cells_ax.set_axis_off()
        self._image = None
        self.cells_ax.text(
            0.5, 0.5, text, ha="center", va="center", color="0.3",
            wrap=True, transform=self.cells_ax.transAxes,
        )
        self.figure.canvas.draw_idle()

    def update(self):
        """Colour the cells and draw the polygons of these columns."""
        keep = self.filters.apply(self.df)
        others = Filters(
            [p for p in self.filters if (p.x, p.y) != (self.x, self.y)],
            priority=self.filters.priority,
        ).apply(self.df)
        self.keep = keep
        groups = {
            "kept": keep,
            "discarded": ~keep & others,
            "other": ~keep & ~others,
        }
        if self.hide:
            groups["discarded"] = groups["other"] = keep & False
        labels = {
            "kept": "kept",
            "discarded": "discarded",
            "other": "discarded by filters on other columns",
        }
        for name, mask in groups.items():
            points = self.df.loc[mask, [self.x, self.y]].to_numpy(dtype=float)
            self.points[name].set_offsets(
                points if len(points) else np.empty((0, 2))
            )
            self.points[name].set_label(f"{labels[name]} ({mask.sum()})")

        for patch in self._patches:
            patch.remove()
        self._patches = []
        for polygon in self.filters:
            if (polygon.x, polygon.y) != (self.x, self.y):
                continue
            include = polygon.kind == "include"
            self._patches.append(self.ax.add_patch(Polygon(
                polygon.vertices, closed=True, fill=False, linewidth=1.5,
                linestyle="-" if include else "--",
                color="tab:green" if include else "black",
            )))

        shown = self.df.loc[keep] if self.hide else self.df
        self._rescale(shown)
        legend = self.ax.get_legend()
        if legend is not None:
            legend.remove()
        handles = [p for n, p in self.points.items() if groups[n].any()]
        if handles:
            self.ax.legend(handles=handles[::-1], loc="best", markerscale=3,
                           framealpha=0.9, fontsize=9)
        self.ax.set_xlabel(self.x)
        self.ax.set_ylabel(self.y)
        self.ax.set_title(
            f"{keep.sum()} of {len(keep)} cells kept", fontsize=10
        )
        self.buttons["hide"].label.set_text(
            "Show discarded" if self.hide else "Hide discarded"
        )
        self.buttons["priority"].label.set_text(
            f"Priority: {self.filters.priority}"
        )
        self.figure.canvas.draw_idle()

    def _rescale(self, shown):
        if shown.empty:
            return
        for column, set_limits in ((self.x, self.ax.set_xlim),
                                   (self.y, self.ax.set_ylim)):
            low, high = shown[column].min(), shown[column].max()
            margin = 0.05 * (high - low) or 1.0
            set_limits(low - margin, high + margin)
