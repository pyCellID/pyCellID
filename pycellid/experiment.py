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

"""Experiments: the images of a folder, found and checked before running.

:class:`Experiment` finds the images of an experiment by a readable pattern
of their names, and checks them before any segmentation runs: that every
channel is there at every position and time point, that every image can be
read, and that the images of a position have the same size. Its
:meth:`Experiment.summary` shows what will be processed and what is wrong.
"""

# =============================================================================
# IMPORTS
# =============================================================================

import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, UnidentifiedImageError

import pandas as pd

from . import cellid as _cellid
from .cellid import Parameters

# =============================================================================
# CONSTANTS
# =============================================================================

#: Default pattern of the image names: that of Cell-ID and rcell2.
DEFAULT_PATTERN = "{channel}_Position{position}_time{time}.tif"

#: Fields every pattern must have.
REQUIRED_FIELDS = ("channel", "position", "time")

#: Engines that can segment an experiment.
ENGINES = ("cellid",)

_FIELD = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")
_FIELD_REGEX = {
    "channel": r"[A-Za-z0-9]+?",
    "position": r"[0-9]+",
    "time": r"[0-9]+",
}
_OTHER_FIELD_REGEX = r".+?"

# =============================================================================
# PATTERNS
# =============================================================================


def compile_pattern(pattern):
    """Turn a pattern of image names into a regular expression.

    Names in braces are fields: ``{channel}`` (letters and digits),
    ``{position}`` and ``{time}`` (digits) are required; any other name, such
    as ``{wave}``, matches any text and is ignored. Everything else must
    appear as written, and the whole file name must match.

    Parameters
    ----------
    pattern : str
        For example ``"{channel}_Position{position}_time{time}.tif"``.

    Returns
    -------
    re.Pattern

    Raises
    ------
    ValueError
        If a required field is missing or a field appears twice.

    Examples
    --------
    >>> rex = compile_pattern("{channel}_Position{position}_time{time}.tif")
    >>> rex.fullmatch("YFP_Position01_time03.tif").groupdict()
    {'channel': 'YFP', 'position': '01', 'time': '03'}
    """
    names = _FIELD.findall(pattern)
    missing = [f for f in REQUIRED_FIELDS if f not in names]
    if missing:
        fields = ", ".join("{" + f + "}" for f in missing)
        raise ValueError(f"the pattern {pattern!r} needs {fields}")
    repeated = sorted({n for n in names if names.count(n) > 1})
    if repeated:
        raise ValueError(
            f"the pattern {pattern!r} repeats {', '.join(repeated)}"
        )
    parts = []
    end = 0
    for field in _FIELD.finditer(pattern):
        parts.append(re.escape(pattern[end:field.start()]))
        name = field.group(1)
        regex = _FIELD_REGEX.get(name, _OTHER_FIELD_REGEX)
        parts.append(f"(?P<{name}>{regex})")
        end = field.end()
    parts.append(re.escape(pattern[end:]))
    return re.compile("".join(parts))


def find_images(folder, pattern=DEFAULT_PATTERN):
    """List the images of a folder whose names match a pattern.

    Parameters
    ----------
    folder : str or pathlib.Path
    pattern : str
        See :func:`compile_pattern`.

    Returns
    -------
    pandas.DataFrame
        One row per image, sorted, with the columns ``position``, ``time``
        (integers), ``channel`` and ``path``. Files that do not match the
        pattern are left out.
    """
    folder = Path(folder)
    if not folder.is_dir():
        raise FileNotFoundError(f"no folder {folder}")
    rex = compile_pattern(pattern)
    rows = []
    for path in sorted(folder.iterdir()):
        match = rex.fullmatch(path.name)
        if match and path.is_file():
            rows.append({
                "position": int(match["position"]),
                "time": int(match["time"]),
                "channel": match["channel"],
                "path": path,
            })
    images = pd.DataFrame(rows, columns=["position", "time", "channel",
                                         "path"])
    return images.sort_values(["position", "time", "channel"],
                              ignore_index=True)


# =============================================================================
# PROBLEMS
# =============================================================================


class Problem:
    """Something wrong with the images of an experiment.

    Parameters
    ----------
    level : {"error", "warning"}
        Errors stop the segmentation; warnings do not.
    message : str
    """

    __slots__ = ("level", "message")

    def __init__(self, level, message):
        self.level = level
        self.message = message

    def __repr__(self):
        """Show the level and the message."""
        return f"Problem({self.level!r}, {self.message!r})"

    def __str__(self):
        """Show the message, marked "!" for errors and "?" for warnings."""
        mark = "!" if self.level == "error" else "?"
        return f"{mark} {self.message}"


def _read_size(path):
    """Read an image whole and return its size, or why it cannot be read."""
    try:
        with Image.open(path) as image:
            pages = getattr(image, "n_frames", 1)
            image.load()
            size = image.size
    except (OSError, UnidentifiedImageError, ValueError) as error:
        return None, f"cannot be read ({error})"
    if pages > 1:
        return None, f"has {pages} pages; only single images are supported"
    return size, None


# =============================================================================
# EXPERIMENT
# =============================================================================


class Experiment:
    """The images of an experiment, checked and ready to segment.

    Use :meth:`from_folder` to make one. Making it reads every image, so a
    damaged file is found before any segmentation runs.

    Attributes
    ----------
    images : pandas.DataFrame
        The images used, one row each: ``position``, ``time``, ``channel``,
        ``path``, ``width`` and ``height`` (``None`` if unreadable).
    folder : pathlib.Path
    segment_with : str
        The channel where cells are found (bright field).
    channels : tuple of str
        The fluorescence channels measured.
    nucleus_from : str or None
        The channel used to place the nucleus (a nuclear marker).
    parameters : pycellid.cellid.Parameters
    engine : str
    problems : list of Problem
    """

    def __init__(self, folder, images, *, segment_with, channels,
                 nucleus_from, parameters, engine, ignored):
        self.folder = Path(folder)
        self._unreadable = images.get("_unreadable")
        self.images = images.drop(columns="_unreadable", errors="ignore")
        self.segment_with = segment_with
        self.channels = tuple(channels)
        self.nucleus_from = nucleus_from
        self.parameters = parameters
        self.engine = engine
        self._ignored = ignored
        self.problems = self._check()

    @classmethod
    def from_folder(cls, folder, *, channels, engine="cellid",
                    segment_with="BF", nucleus_from=None, parameters=None,
                    pattern=DEFAULT_PATTERN):
        """Find and check the images of an experiment in a folder.

        Parameters
        ----------
        folder : str or pathlib.Path
            The folder with the images, as the microscope wrote them.
        channels : list of str
            The fluorescence channels to measure, as they appear in the
            image names (``["YFP", "CFP"]``).
        engine : {"cellid"}
            The segmentation engine.
        segment_with : str
            The channel where cells are found: the bright field.
        nucleus_from : str, optional
            A channel that marks the nucleus (a histone, say). The nucleus is
            then placed with it in every channel (``third_image
            nuclear_label``). It may also be one of ``channels``.
        parameters : pycellid.cellid.Parameters, optional
            ``Parameters()`` if not given.
        pattern : str
            The pattern of the image names, see :func:`compile_pattern`.

        Returns
        -------
        Experiment
            Check :attr:`problems`, or print :meth:`summary`, before running.

        Raises
        ------
        ValueError
            For arguments that do not fit together (an unknown engine, the
            same channel to segment and to measure, a channel repeated).
        TypeError
            If ``parameters`` is not a :class:`~pycellid.cellid.Parameters`.
        """
        if engine not in ENGINES:
            raise ValueError(
                f"unknown engine {engine!r}; available: {', '.join(ENGINES)}"
            )
        if isinstance(channels, str):
            channels = [channels]
        channels = list(channels)
        if not channels:
            raise ValueError("give at least one fluorescence channel")
        if len(set(channels)) != len(channels):
            raise ValueError(f"a channel is repeated in {channels}")
        if segment_with in channels:
            raise ValueError(
                f"{segment_with} is used to find the cells: it cannot also "
                "be a fluorescence channel"
            )
        if nucleus_from == segment_with:
            raise ValueError(
                f"{segment_with} is used to find the cells: it cannot mark "
                "the nucleus"
            )
        parameters = cls._parameters_for(parameters, nucleus_from)

        found = find_images(folder, pattern)
        wanted = {segment_with, *channels}
        if nucleus_from:
            wanted.add(nucleus_from)
        used = found[found["channel"].isin(wanted)].reset_index(drop=True)
        ignored = sorted(set(found["channel"]) - wanted)
        sizes = [_read_size(path) for path in used["path"]]
        used = used.assign(
            width=[s[0][0] if s[0] else None for s in sizes],
            height=[s[0][1] if s[0] else None for s in sizes],
            _unreadable=[s[1] for s in sizes],
        )
        return cls(folder, used, segment_with=segment_with,
                   channels=channels, nucleus_from=nucleus_from,
                   parameters=parameters, engine=engine, ignored=ignored)

    @staticmethod
    def _parameters_for(parameters, nucleus_from):
        if parameters is None:
            parameters = Parameters()
        if not isinstance(parameters, Parameters):
            raise TypeError(
                "parameters must be pycellid.cellid.Parameters, not "
                f"{type(parameters).__name__}"
            )
        if nucleus_from and parameters.third_image is None:
            return parameters.replace(third_image="nuclear_label")
        if parameters.third_image and not nucleus_from:
            raise ValueError(
                f"the parameters set third_image {parameters.third_image}: "
                "say which channel marks the nucleus with nucleus_from"
            )
        return parameters

    # -------------------------------------------------------------------------
    # Checks
    # -------------------------------------------------------------------------

    def _check(self):
        images = self.images
        problems = []
        if images.empty:
            problems.append(Problem(
                "error", f"no images of {self._all_channels()} in "
                f"{self.folder} match the pattern"))
            return problems

        for channel in self._all_channels():
            if channel not in set(images["channel"]):
                problems.append(Problem(
                    "error", f"no {channel} images in {self.folder}"))

        keys = ["position", "time", "channel"]
        repeated = images[images.duplicated(keys, keep=False)]
        for (position, time, channel), group in repeated.groupby(keys):
            names = ", ".join(p.name for p in group["path"])
            problems.append(Problem(
                "error", f"Position {position}, time {time}: several "
                f"{channel} images ({names}); make the pattern more "
                "specific"))

        present = set(images["channel"])
        for (position, time), group in images.groupby(["position", "time"]):
            missing = [c for c in self._all_channels()
                       if c in present and c not in set(group["channel"])]
            for channel in missing:
                problems.append(Problem(
                    "error", f"Position {position}, time {time}: {channel} "
                    "image missing"))

        if self._unreadable is not None:
            for path, why in zip(images["path"], self._unreadable):
                if isinstance(why, str):
                    problems.append(Problem("error", f"{path.name} {why}"))

        readable = images.dropna(subset=["width"])
        for position, group in readable.groupby("position"):
            sizes = group.groupby(["width", "height"]).size()
            if len(sizes) > 1:
                common = sizes.idxmax()
                odd = group[(group["width"] != common[0])
                            | (group["height"] != common[1])]
                names = ", ".join(p.name for p in odd["path"])
                problems.append(Problem(
                    "error", f"Position {position}: images of different "
                    f"sizes; most are {common[0]}x{common[1]}, not {names}"))

        if self._ignored:
            problems.append(Problem(
                "warning", "images of other channels are not used: "
                f"{', '.join(self._ignored)}"))
        return problems

    def _all_channels(self):
        channels = [self.segment_with, *self.channels]
        if self.nucleus_from and self.nucleus_from not in channels:
            channels.append(self.nucleus_from)
        return channels

    @property
    def errors(self):
        """Problems that stop the segmentation.

        Returns
        -------
        list of Problem
        """
        return [p for p in self.problems if p.level == "error"]

    @property
    def positions(self):
        """Positions found, sorted.

        Returns
        -------
        list of int
        """
        return sorted(self.images["position"].unique().tolist())

    @property
    def times(self):
        """Time points found, sorted.

        Returns
        -------
        list of int
        """
        return sorted(self.images["time"].unique().tolist())

    # -------------------------------------------------------------------------
    # Running
    # -------------------------------------------------------------------------

    def run(self, output, *, cellid=None, timeout=None, overwrite=False,
            workers=1):
        """Segment every position and read the results.

        Parameters
        ----------
        output : str or pathlib.Path
            The folder of the results: one ``PositionNN`` folder per
            position (see :func:`pycellid.cellid.run_position`) and
            ``annotated``, with the annotated images for the plots.
        cellid : str or pathlib.Path, optional
            The Cell-ID program; see :func:`pycellid.cellid.find_program`.
        timeout : float, optional
            Seconds allowed for each position.
        overwrite : bool
            Replace the results of earlier runs. Without it, nothing runs
            if any position already has results.
        workers : int
            Positions run at the same time.

        Returns
        -------
        pycellid.core.CellData
            The channels named as in ``channels``, without the rows of
            recombined buds.

        Raises
        ------
        ValueError
            If the experiment has errors (see :meth:`summary`).
        FileExistsError
            If a position already has results and ``overwrite`` is false.
        pycellid.cellid.CellIDError
            If Cell-ID is not found or fails on a position.
        """
        if self.errors:
            raise ValueError(
                "the experiment has errors; see its summary():\n"
                + "\n".join(str(p) for p in self.errors)
            )
        if not isinstance(workers, int) or isinstance(workers, bool) \
                or workers < 1:
            raise ValueError("workers must be a whole number, 1 or more")
        output = Path(output)
        done = [p for p in self.positions
                if (output / f"Position{p:02d}").exists()]
        if done and not overwrite:
            raise FileExistsError(
                f"{output} already has results for positions {done}; use "
                "overwrite=True to replace them"
            )
        program = _cellid.find_program(cellid)

        def one(position):
            return _cellid.run_position(
                self, position, output, cellid=program, timeout=timeout,
                overwrite=overwrite)

        if workers == 1:
            for position in self.positions:
                one(position)
        else:
            with ThreadPoolExecutor(max_workers=workers) as pool:
                list(pool.map(one, self.positions))
        return _cellid.read_results(output, self.positions)

    # -------------------------------------------------------------------------
    # Summary
    # -------------------------------------------------------------------------

    def summary(self):
        """Print what will be processed and what is wrong.

        Errors are marked ``!`` and warnings ``?``.
        """
        print(self._summary_text())

    def _summary_text(self):
        n_positions, n_times = len(self.positions), len(self.times)
        lines = [
            f"{_count(n_positions, 'position')}, "
            f"{_count(n_times, 'time point')}, "
            f"{_count(len(self.channels), 'fluorescence channel')} "
            f"({', '.join(self.channels)})",
        ]
        found_with = f"Cells found in {self.segment_with}"
        if self.nucleus_from:
            found_with += f"; nucleus placed with {self.nucleus_from}"
        lines.append(found_with)
        measured = self.images["channel"].isin(self.channels).sum()
        lines.append(
            f"Images to process: {measured} fluorescence images · "
            f"engine {self.engine}"
        )
        lines.append(f"Parameters: {self.parameters!r}")
        if self.problems:
            lines.append("")
            lines.extend(str(p) for p in self.problems)
        else:
            lines.append("")
            lines.append("No problems found.")
        return "\n".join(lines)

    def __repr__(self):
        """Show the folder, positions, time points and problems."""
        return (
            f"<Experiment {self.folder}: {len(self.positions)} positions, "
            f"{len(self.times)} time points, {len(self.errors)} errors>"
        )


def _count(n, word):
    return f"{n} {word}" + ("" if n == 1 else "s")


# =============================================================================
# ONE CALL
# =============================================================================


def segment(folder, *, channels, output="results", engine="cellid",
            segment_with="BF", nucleus_from=None, parameters=None,
            pattern=DEFAULT_PATTERN, cellid=None, timeout=None,
            overwrite=False, workers=1):
    """Segment the images of a folder and return the measurements.

    ``segment(...)`` is ``Experiment.from_folder(...).run(...)``: it stops
    with an error where :meth:`Experiment.summary` would show one. To look
    at the images before running, use :class:`Experiment`.

    Parameters
    ----------
    folder : str or pathlib.Path
        The folder with the images.
    channels : list of str
        The fluorescence channels to measure (``["YFP", "CFP"]``).
    output : str or pathlib.Path
        The folder of the results, ``results`` in the current folder by
        default.
    engine, segment_with, nucleus_from, parameters, pattern
        As in :meth:`Experiment.from_folder`.
    cellid, timeout, overwrite, workers
        As in :meth:`Experiment.run`.

    Returns
    -------
    pycellid.core.CellData

    Examples
    --------
    >>> import pycellid
    >>> data = pycellid.segment("experiment/", channels=["YFP", "CFP"])
    ... # doctest: +SKIP
    """
    experiment = Experiment.from_folder(
        folder, channels=channels, engine=engine, segment_with=segment_with,
        nucleus_from=nucleus_from, parameters=parameters, pattern=pattern)
    return experiment.run(output, cellid=cellid, timeout=timeout,
                          overwrite=overwrite, workers=workers)
