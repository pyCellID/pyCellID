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

import matplotlib.pyplot as plt
from matplotlib.patches import Polygon
from matplotlib.path import Path as MplPath

import numpy as np

import pandas as pd

from .core import CellData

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
