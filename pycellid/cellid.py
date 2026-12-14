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

"""Parameters of the Cell-ID segmentation engine.

Cell-ID reads its settings from a ``parameters.txt`` file, and it accepts
almost anything there without a warning: misspelt names, unreadable values
and unknown words are silently replaced by its own defaults (bugs B04,
B21-B23 of the `behaviour catalogue of cellid
<https://cellid.readthedocs.io/en/latest/developer/behavior.html>`_).
:class:`Parameters` holds validated values and writes that file itself, so
none of those pitfalls can be reached from Python.

The meaning of every parameter, with what to expect from it, is in the
`parameter reference of cellid
<https://cellid.readthedocs.io/en/latest/user/parameters.html>`_.
"""

# =============================================================================
# IMPORTS
# =============================================================================

import csv
import difflib
import math
import numbers
import os
import re
import shutil
import subprocess
import warnings
from pathlib import Path

import pandas as pd

from . import io
from .core import CellData

# =============================================================================
# THE 31 PARAMETERS
# =============================================================================

#: Parameters always written, with the values of rcell2 and of the tutorial
#: of cellid. Cell-ID's own defaults are never used: three differ, and its
#: ``background_reject_factor`` of 3.0 finds almost no cells (P10).
BASIC = {
    "max_split_over_minor": 0.5,
    "max_dist_over_waist": 8.0,
    "max_pixels_per_cell": 2000,
    "min_pixels_per_cell": 75,
    "background_reject_factor": 0.75,
    "tracking_comparison": 0.2,
    "image_type": "brightfield",
    "bf_fl_mapping": "list",
}

#: Radii, in pixels, of the six discs measured around the nucleus. The
#: nucleus is searched with the first one; ``f.nucl`` is the third (P13, P05).
NUCLEUS_RADII = {f"nucleus_radius_{i}": i + 1 for i in range(1, 7)}

#: Switches: written only when on.
SWITCHES = (
    "force_nucleus_in_center",
    "align_fl_to_bf",
    "align_fl_to_first",
    "align_individual_cells",
    "align_individual_cells_boundary",
    "do_recombination",
    "recombination_all_new_cells",
    "output_individual_cells",
    "treat_brightfield_as_fluorescence_also",
)

#: Optional values: not written unless given.
OPTIONAL = (
    "max_split_over_minor_t0",
    "max_dist_over_waist_t0",
    "third_image",
    "recombination_fl_per_a_nucleus",
    "recombination_is_a_cell_fl_per_a",
)

#: Parameters of Cell-ID that pyCellID does not accept, and why.
UNSUPPORTED = {
    "append_output": (
        "pyCellID writes each position to its own output folder and joins "
        "the tables itself; append_output only appends out_all (P21)"
    ),
    "paw_output": (
        "it replaces the table that pyCellID reads with the PAW format (C74)"
    ),
    "fret": "split FRET images are not verified (Q07)",
}

#: Allowed words for the parameters that take one.
CHOICES = {
    "image_type": (
        "brightfield",
        "confocal_transmission",
        "metamorph_deconvolution",
    ),
    "bf_fl_mapping": ("list",),
    "third_image": ("nuclear_label", "vacuole_label"),
}

#: Why some values of Cell-ID are not offered.
_CHOICE_NOTES = {
    ("bf_fl_mapping", "time"): (
        "pairing by acquisition time reads the dates of most images wrongly "
        "(B10, B11); pyCellID always pairs the images by list"
    ),
    ("image_type", "hexagonal_grid"): "it is not for cells and has no tests",
}

_FLOATS = (
    "max_split_over_minor",
    "max_dist_over_waist",
    "background_reject_factor",
    "tracking_comparison",
    "max_split_over_minor_t0",
    "max_dist_over_waist_t0",
)
_INTEGERS = ("max_pixels_per_cell", "min_pixels_per_cell") + tuple(
    NUCLEUS_RADII
)
_CUTS = ("recombination_fl_per_a_nucleus", "recombination_is_a_cell_fl_per_a")

#: Every name pyCellID accepts, in the order they are written.
NAMES = (
    *BASIC,
    "max_split_over_minor_t0",
    "max_dist_over_waist_t0",
    *NUCLEUS_RADII,
    "force_nucleus_in_center",
    "third_image",
    "align_fl_to_bf",
    "align_fl_to_first",
    "align_individual_cells",
    "align_individual_cells_boundary",
    "do_recombination",
    "recombination_all_new_cells",
    *_CUTS,
    "output_individual_cells",
    "treat_brightfield_as_fluorescence_also",
)

#: Regions under 75 pixels are dropped before the size limits (C12).
_SMALLEST_REGION = 75

_PLAIN_INTEGER = re.compile(r"[+-]?(0|[1-9][0-9]*)$")


# =============================================================================
# VALIDATION
# =============================================================================


class ParameterError(ValueError):
    """A parameter of Cell-ID has an unknown name or an invalid value."""


def _check_name(name):
    if name in NAMES:
        return
    if name in UNSUPPORTED:
        raise ParameterError(
            f"{name} is not supported by pyCellID: {UNSUPPORTED[name]}"
        )
    message = f"unknown parameter {name!r}"
    close = difflib.get_close_matches(name, NAMES, n=1)
    if close:
        message += f"; did you mean {close[0]!r}?"
    raise ParameterError(message)


def _to_float(name, value):
    if isinstance(value, bool):
        raise ParameterError(f"{name} must be a number, not {value!r}")
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ParameterError(
            f"{name} must be a number, not {value!r}"
        ) from None
    if not math.isfinite(number):
        raise ParameterError(f"{name} must be finite, not {value!r}")
    return number


def _to_int(name, value):
    if isinstance(value, bool):
        raise ParameterError(f"{name} must be a whole number, not {value!r}")
    if isinstance(value, numbers.Integral):
        return int(value)
    if isinstance(value, numbers.Real) and float(value).is_integer():
        return int(value)
    if isinstance(value, str) and _PLAIN_INTEGER.match(value.strip()):
        return int(value)
    raise ParameterError(
        f"{name} must be a whole number written as plain decimals, "
        f"not {value!r} (Cell-ID reads 075 as 61 and 8e3 as 8, B21)"
    )


def _to_bool(name, value):
    if isinstance(value, bool):
        return value
    raise ParameterError(f"{name} is a switch: use True or False")


def _to_choice(name, value):
    if not isinstance(value, str):
        raise ParameterError(f"{name} must be one of {CHOICES[name]}")
    if value in CHOICES[name]:
        return value
    note = _CHOICE_NOTES.get((name, value))
    if note:
        raise ParameterError(f"{name} {value} is not supported: {note}")
    raise ParameterError(
        f"{name} must be one of {CHOICES[name]}, not {value!r} "
        "(Cell-ID would use its default without a warning, B23)"
    )


def _to_cuts(name, value):
    """Return the cuts of a recombination criterion as (flag, cut) pairs.

    Accepts one pair or a sequence of pairs, one per channel.
    """
    if (
        isinstance(value, (tuple, list))
        and len(value) == 2
        and not isinstance(value[0], (tuple, list))
    ):
        value = [value]
    try:
        pairs = list(value)
    except TypeError:
        pairs = None
    if not pairs or any(
        not isinstance(p, (tuple, list)) or len(p) != 2 for p in pairs
    ):
        raise ParameterError(
            f"{name} takes (flag, cut) pairs, one per channel, for example "
            f"{name}=(0, 500); a single number would be read as the flag "
            "(P18)"
        )
    cuts = []
    for flag, cut in pairs:
        flag = _to_int(f"the flag of {name}", flag)
        if flag < 0:
            raise ParameterError(f"the flag of {name} must be 0 or more")
        cuts.append((flag, _to_float(f"the cut of {name}", cut)))
    return tuple(cuts)


def _convert(name, value):
    """Return the validated value of one parameter, or None if not set."""
    _check_name(name)
    if value is None:
        if name in BASIC or name in NUCLEUS_RADII:
            raise ParameterError(f"{name} must have a value")
        return False if name in SWITCHES else None
    if name in SWITCHES:
        return _to_bool(name, value)
    if name in CHOICES:
        return _to_choice(name, value)
    if name in _CUTS:
        return _to_cuts(name, value)
    if name in _INTEGERS:
        number = _to_int(name, value)
        least = 0 if name in NUCLEUS_RADII else 1
        if number < least:
            raise ParameterError(f"{name} must be {least} or more")
        return number
    number = _to_float(name, value)
    if name == "tracking_comparison" and not 0 <= number <= 1:
        raise ParameterError("tracking_comparison must be between 0 and 1")
    if number < 0 or (number == 0 and name != "background_reject_factor"):
        raise ParameterError(f"{name} must be positive")
    return number


def _check_together(values):
    """Check the combinations that Cell-ID resolves silently or wrongly."""
    if values["min_pixels_per_cell"] > values["max_pixels_per_cell"]:
        raise ParameterError(
            "min_pixels_per_cell is larger than max_pixels_per_cell: "
            "no cell would be kept"
        )
    if values["align_fl_to_bf"] and values["align_fl_to_first"]:
        raise ParameterError(
            "align_fl_to_bf and align_fl_to_first exclude each other "
            "(Cell-ID would use the last one written, P16)"
        )
    criteria = values["recombination_fl_per_a_nucleus"] or values[
        "recombination_is_a_cell_fl_per_a"
    ]
    if values["recombination_all_new_cells"]:
        criteria = True
    if criteria and not values["do_recombination"]:
        raise ParameterError(
            "the recombination criteria need do_recombination=True "
            "(without it they do nothing, P19)"
        )
    if values["do_recombination"] and not criteria:
        raise ParameterError(
            "do_recombination needs a criterion, such as "
            "recombination_fl_per_a_nucleus=(0, 500): alone it merges "
            "nothing (P19)"
        )
    if values["force_nucleus_in_center"] and values["third_image"]:
        raise ParameterError(
            "force_nucleus_in_center is ignored when there is a third "
            "image (B24): use one or the other"
        )
    if values["min_pixels_per_cell"] < _SMALLEST_REGION:
        warnings.warn(
            f"min_pixels_per_cell={values['min_pixels_per_cell']} has no "
            "effect below 75: smaller regions are always dropped (C12)",
            stacklevel=4,
        )


# =============================================================================
# PARAMETERS
# =============================================================================


class Parameters:
    """Validated parameters of a Cell-ID run.

    ``Parameters()`` holds the values of rcell2 and of the tutorial of
    cellid; any of them can be changed by name. Every value is converted and
    checked when the object is made, and the object cannot be changed
    afterwards: use :meth:`replace` to get a modified copy.

    Parameters
    ----------
    **values
        Any parameter of Cell-ID by its name. Switches take ``True`` or
        ``False``; the recombination criteria take ``(flag, cut)`` pairs,
        one per channel.

    Raises
    ------
    ParameterError
        For an unknown name (with a suggestion), an unsupported parameter,
        an invalid value or a combination that Cell-ID would resolve
        silently.

    Examples
    --------
    >>> from pycellid.cellid import Parameters
    >>> params = Parameters(max_pixels_per_cell=8000)
    >>> params.max_pixels_per_cell
    8000
    >>> params.background_reject_factor
    0.75
    >>> print(params.to_text())  # doctest: +ELLIPSIS
    max_split_over_minor 0.5
    ...
    """

    __slots__ = ("_values",)

    def __init__(self, **values):
        merged = dict(BASIC)
        merged.update(NUCLEUS_RADII)
        merged.update({name: False for name in SWITCHES})
        merged.update({name: None for name in OPTIONAL})
        for name, value in values.items():
            merged[name] = _convert(name, value)
        for name in BASIC.keys() | NUCLEUS_RADII.keys():
            merged[name] = _convert(name, merged[name])
        _check_together(merged)
        object.__setattr__(self, "_values", merged)

    # -------------------------------------------------------------------------
    # Reading the values
    # -------------------------------------------------------------------------

    def __getattr__(self, name):
        """Return the value of a parameter by its name."""
        values = object.__getattribute__(self, "_values")
        if name in values:
            return values[name]
        raise AttributeError(name)

    def __getitem__(self, name):
        """Return the value of a parameter by its name."""
        _check_name(name)
        return self._values[name]

    def __setattr__(self, name, value):
        """Refuse changes: the parameters cannot be modified."""
        raise AttributeError(
            "Parameters cannot be modified; use replace() to get a copy"
        )

    def __eq__(self, other):
        """Return True for two objects with the same values."""
        if not isinstance(other, Parameters):
            return NotImplemented
        return self._values == other._values

    def __hash__(self):
        """Return a hash of the values."""
        return hash(tuple(self._values[name] for name in NAMES))

    def __repr__(self):
        """Show the values that differ from Parameters()."""
        changed = self.changes()
        inside = ", ".join(f"{k}={v!r}" for k, v in changed.items())
        return f"Parameters({inside})"

    def to_dict(self):
        """Return every parameter and its value, in the order written.

        Returns
        -------
        dict
            Switches that are off are ``False``; optional values not set
            are ``None``.
        """
        return {name: self._values[name] for name in NAMES}

    def changes(self):
        """Return the values that differ from ``Parameters()``.

        Returns
        -------
        dict
        """
        default = _DEFAULT._values if _DEFAULT is not None else {}
        return {
            name: self._values[name]
            for name in NAMES
            if self._values[name] != default.get(name)
        }

    def replace(self, **changes):
        """Return a copy with some values changed.

        Parameters
        ----------
        **changes
            Parameters by name; ``None`` removes an optional value and turns
            a switch off.

        Returns
        -------
        pycellid.cellid.Parameters
        """
        values = self.changes()
        values.update(changes)
        return Parameters(**values)

    # -------------------------------------------------------------------------
    # The file Cell-ID reads
    # -------------------------------------------------------------------------

    def to_text(self):
        """Return the ``parameters.txt`` that Cell-ID will read.

        The basic parameters and the nucleus radii are always written;
        switches only when on, and optional values only when set.
        ``recombination_all_new_cells`` comes before the nucleus criterion,
        whose order Cell-ID would otherwise get wrong (B26).

        Returns
        -------
        str
        """
        lines = []
        for name in NAMES:
            value = self._values[name]
            if value is None or value is False:
                continue
            if value is True:
                lines.append(name)
            elif name in _CUTS:
                for flag, cut in value:
                    lines.append(f"{name} {flag} {_format(cut)}")
            else:
                lines.append(f"{name} {_format(value)}")
        return "\n".join(lines) + "\n"

    def to_file(self, path):
        """Write the ``parameters.txt`` that Cell-ID will read.

        Parameters
        ----------
        path : str or pathlib.Path

        Returns
        -------
        pathlib.Path
            The file written.
        """
        path = Path(path)
        path.write_text(self.to_text(), encoding="ascii")
        return path

    @classmethod
    def from_file(cls, path):
        """Read a ``parameters.txt`` file, such as those of rcell2.

        Unlike Cell-ID, every line is checked: an unknown name, a value
        that cannot be read or a repeated parameter is an error, with the
        line number. Parameters missing from the file keep the values of
        ``Parameters()``, not those of Cell-ID.

        Parameters
        ----------
        path : str or pathlib.Path

        Returns
        -------
        pycellid.cellid.Parameters

        Raises
        ------
        ParameterError
        """
        path = Path(path)
        values = {}
        for number, line in enumerate(
            path.read_text(encoding="utf-8").splitlines(), start=1
        ):
            words = line.split("#", 1)[0].split()
            if not words:
                continue
            name, rest = words[0], words[1:]
            try:
                _check_name(name)
                if name in _CUTS:
                    if len(rest) != 2:
                        raise ParameterError(
                            f"{name} takes two numbers, the flag and the "
                            "cut (P18)"
                        )
                    values[name] = values.get(name, ()) + _convert(
                        name, tuple(rest)
                    )
                    continue
                if name in values:
                    raise ParameterError(f"{name} is repeated")
                if name in SWITCHES:
                    if rest:
                        raise ParameterError(f"{name} is a switch: no value")
                    values[name] = True
                elif len(rest) != 1:
                    raise ParameterError(f"{name} takes one value")
                else:
                    values[name] = _convert(name, rest[0])
            except ParameterError as error:
                raise ParameterError(
                    f"{path}, line {number}: {error}"
                ) from None
        return cls(**values)


def _format(value):
    """Write a value as Cell-ID reads it: integers as plain decimals."""
    if isinstance(value, float):
        return repr(value)
    return str(value)


_DEFAULT = None
_DEFAULT = Parameters()


# =============================================================================
# THE PROGRAM
# =============================================================================

#: The versions of Cell-ID that pyCellID is written for: any 1.5.x, since the
#: patch releases of Cell-ID do not change its results.
REQUIRED_SERIES = "1.5"

_VERSION = re.compile(r"Cell_ID Version ([0-9]+(?:\.[0-9]+)+)")


class CellIDError(RuntimeError):
    """Cell-ID could not be found, is not the right version, or failed."""


def find_program(cellid=None):
    """Find the Cell-ID program and check its version.

    The program is looked for, in this order: the ``cellid`` argument, the
    environment variable ``CELLID_BIN``, and the ``PATH`` (as ``cell``).

    Parameters
    ----------
    cellid : str or pathlib.Path, optional
        The path to the program.

    Returns
    -------
    pathlib.Path
        The absolute path to the program.

    Raises
    ------
    CellIDError
        If the program is not found or is not the version pyCellID needs.
    """
    if cellid is not None:
        candidate, source = Path(cellid), "the cellid argument"
    elif os.environ.get("CELLID_BIN"):
        candidate, source = Path(os.environ["CELLID_BIN"]), "CELLID_BIN"
    else:
        found = shutil.which("cell")
        if found is None:
            raise CellIDError(
                "Cell-ID not found: install it and put the program 'cell' "
                "in the PATH, set CELLID_BIN, or pass cellid=<path>"
            )
        candidate, source = Path(found), "the PATH"
    candidate = candidate.expanduser().resolve()
    if not candidate.is_file():
        raise CellIDError(f"no program at {candidate} (from {source})")
    version = program_version(candidate)
    if version is None or not version.startswith(REQUIRED_SERIES + "."):
        raise CellIDError(
            f"{candidate} is Cell-ID {version}; pyCellID needs "
            f"{REQUIRED_SERIES}.x"
        )
    return candidate


def program_version(path):
    """Return the version that a Cell-ID program reports with ``-h``.

    Parameters
    ----------
    path : str or pathlib.Path

    Returns
    -------
    str or None
        ``None`` if the program does not say a version.
    """
    try:
        done = subprocess.run(
            [str(path), "-h"], capture_output=True, text=True,
            errors="replace", timeout=30, shell=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise CellIDError(f"{path} cannot be run ({error})") from None
    match = _VERSION.search(done.stdout + done.stderr)
    return match.group(1) if match else None


# =============================================================================
# RUNNING ONE POSITION
# =============================================================================

#: What the exit codes of Cell-ID mean (C06 of the behaviour catalogue).
EXIT_CODES = {
    2: "the parameters file is not valid",
    3: "the image lists have different lengths",
    4: "an image could not be opened",
    6: "the images have different sizes",
    7: "a list, the parameters file or an output file could not be opened",
    8: "an image list or a file name is beyond the limits of Cell-ID",
    9: "an internal error of Cell-ID (please report it with the log)",
}

#: Environment variables passed to Cell-ID; all others are left out.
_ENVIRONMENT = ("PATH", "SYSTEMROOT", "TEMP", "TMP", "HOME", "LANG")

_LOG_LINES = 15


def _link(source, target):
    """Make ``target`` show ``source``, never changing it.

    A hard link, a symbolic link or a copy, the first that works.
    """
    try:
        os.link(source, target)
        return
    except OSError:
        pass
    try:
        os.symlink(source, target)
        return
    except OSError:
        pass
    shutil.copyfile(source, target)


def _plan(images, position, channels, segment_with, nucleus_from):
    """Return the rows of the lists of one position, with generated names.

    One row per fluorescence image, ordered by time and then by channel:
    line *n* of every list goes with line *n* of the others.
    """
    rows = []
    here = images[images["position"] == position]
    by_key = {(r.time, r.channel): r.path for r in here.itertuples()}
    for frame, time in enumerate(sorted(here["time"].unique())):
        bright = f"bf_t{time:04d}.tif"
        third = f"nuc_t{time:04d}.tif" if nucleus_from else None
        for k, channel in enumerate(channels, start=1):
            rows.append({
                "time": int(time),
                "frame": frame,
                "channel": channel,
                "bright": bright,
                "bright_source": by_key[(time, segment_with)],
                "fluor": f"f{k:02d}_t{time:04d}.tif",
                "fluor_source": by_key[(time, channel)],
                "third": third,
                "third_source": (by_key[(time, nucleus_from)]
                                 if nucleus_from else None),
            })
    return rows


def run_position(experiment, position, output, *, cellid=None,
                 timeout=None, overwrite=False):
    """Run Cell-ID on one position of an experiment.

    Cell-ID runs as a separate process, without a shell, in a working
    folder where the images are linked with short names generated by
    pyCellID (``f01_t0001.tif``); it never sees the original paths. The
    folder ``output/PositionNN`` gets the tables of Cell-ID and what is
    needed to repeat the run::

        out_all, out_bf_fl_mapping   the tables of Cell-ID
        parameters.txt               the parameters used
        bf.txt, fl.txt, third.txt    the lists, with the generated names
        images.csv                   generated name -> channel, t_frame
                                     and original file
        log.txt                      everything Cell-ID printed
        images/                      the linked images and the annotated
                                     copies (.out.tif) written by Cell-ID

    The annotated images are also linked in ``output/annotated`` with the
    names that the plots of :class:`~pycellid.core.CellData` look for
    (``YFP_Position01_time01.tif.out.tif``).

    Parameters
    ----------
    experiment : pycellid.Experiment
        Without errors in its ``problems``.
    position : int
    output : str or pathlib.Path
        The folder of the results; it is created if needed.
    cellid : str or pathlib.Path, optional
        The program; see :func:`find_program`.
    timeout : float, optional
        Seconds before the run is stopped. No limit by default.
    overwrite : bool
        Replace the results of an earlier run of this position.

    Returns
    -------
    pathlib.Path
        The folder of this position, ``output/PositionNN``.

    Raises
    ------
    ValueError
        If the experiment has errors or no such position.
    FileExistsError
        If the position was already run and ``overwrite`` is false.
    CellIDError
        If the program is not found, or Cell-ID fails: the message says
        why, with the end of its log, in the names of the original files.
    """
    if experiment.errors:
        raise ValueError(
            "the experiment has errors; see its summary():\n"
            + "\n".join(str(p) for p in experiment.errors)
        )
    if position not in experiment.positions:
        raise ValueError(f"no position {position} in the experiment")
    program = find_program(cellid)

    folder = Path(output) / f"Position{position:02d}"
    if folder.exists():
        if not overwrite:
            raise FileExistsError(
                f"{folder} exists; use overwrite=True to replace it"
            )
        shutil.rmtree(folder)
    images_folder = folder / "images"
    images_folder.mkdir(parents=True)

    rows = _plan(experiment.images, position, experiment.channels,
                 experiment.segment_with, experiment.nucleus_from)
    channel_of = {"bright": experiment.segment_with,
                  "third": experiment.nucleus_from}
    links = {}
    entries = []
    for row in rows:
        for kind in ("bright", "fluor", "third"):
            if row[kind] and row[kind] not in links:
                links[row[kind]] = row[f"{kind}_source"]
                entries.append((row[kind], channel_of.get(kind) or
                                row["channel"], row["frame"],
                                row[f"{kind}_source"]))
    for name, source in links.items():
        _link(Path(source).resolve(), images_folder / name)

    (folder / "bf.txt").write_text(
        "".join(r["bright"] + "\n" for r in rows), encoding="ascii")
    (folder / "fl.txt").write_text(
        "".join(r["fluor"] + "\n" for r in rows), encoding="ascii")
    arguments = [str(program), "-p", "../parameters.txt",
                 "-b", "../bf.txt", "-f", "../fl.txt", "-o", "../out"]
    if experiment.nucleus_from:
        (folder / "third.txt").write_text(
            "".join(r["third"] + "\n" for r in rows), encoding="ascii")
        arguments += ["-g", "../third.txt"]
    experiment.parameters.to_file(folder / "parameters.txt")
    with open(folder / "images.csv", "w", newline="",
              encoding="utf-8") as table:
        writer = csv.writer(table)
        writer.writerow(["name", "channel", "t_frame", "source"])
        writer.writerows(entries)

    environment = {k: os.environ[k] for k in _ENVIRONMENT if k in os.environ}
    log_path = folder / "log.txt"
    try:
        with open(log_path, "w", encoding="utf-8",
                  errors="replace") as log:
            done = subprocess.run(
                arguments, cwd=images_folder, stdout=log,
                stderr=subprocess.STDOUT, timeout=timeout, shell=False,
                env=environment,
            )
    except subprocess.TimeoutExpired:
        raise CellIDError(
            f"Cell-ID did not finish Position {position} within {timeout} s"
        ) from None
    if done.returncode != 0:
        raise CellIDError(_failure(position, done.returncode, log_path,
                                   links))
    _link_annotated(entries, position, images_folder,
                    Path(output) / ANNOTATED)
    return folder


#: Folder of the results where the annotated images are linked with the
#: names that the plots of :class:`~pycellid.core.CellData` look for.
ANNOTATED = "annotated"


def _link_annotated(entries, position, images_folder, annotated):
    """Link the annotated images as ``YFP_Position01_time01.tif.out.tif``.

    ``t_frame`` 0 is ``time01``, as in :func:`pycellid.images.img_name`.
    """
    annotated.mkdir(parents=True, exist_ok=True)
    for name, channel, frame, _ in entries:
        source = images_folder / f"{name}.out.tif"
        if not source.exists():
            continue
        target = annotated / (
            f"{channel.upper()}_Position{position:02d}_"
            f"time{frame + 1:02d}.tif.out.tif"
        )
        if target.exists() or target.is_symlink():
            target.unlink()
        _link(source.resolve(), target)


def _failure(position, code, log_path, links):
    """Explain a failed run in the names of the original files."""
    if code < 0:
        why = f"Cell-ID crashed (signal {-code})"
    else:
        why = f"exit code {code}"
        if code in EXIT_CODES:
            why += f": {EXIT_CODES[code]}"
    lines = log_path.read_text(encoding="utf-8",
                               errors="replace").splitlines()
    tail = "\n".join(lines[-_LOG_LINES:])
    for name, source in links.items():
        tail = tail.replace(name, Path(source).name)
    return (
        f"Cell-ID failed on Position {position} ({why}). "
        f"End of {log_path}:\n{tail}"
    )


# =============================================================================
# READING THE RESULTS
# =============================================================================


def read_position(folder):
    """Read the table of one position run by :func:`run_position`.

    Parameters
    ----------
    folder : str or pathlib.Path
        A position folder, such as ``results/Position01``.

    Returns
    -------
    pandas.DataFrame
        In the format of :class:`~pycellid.core.CellData`: one row per cell
        and time point, ``pos``, ``t_frame``, ``ucid`` and ``cellID`` first,
        and the fluorescence columns of each channel named after it
        (``f_tot_yfp``). The rows of recombined buds (``xpos < 0``, C91)
        are dropped.

    Raises
    ------
    CellIDError
        If the tables are missing, or a channel did not get its own number
        in ``out_bf_fl_mapping`` (B02).
    """
    folder = Path(folder)
    match = re.fullmatch(r"Position([0-9]+)", folder.name)
    if not match:
        raise CellIDError(f"{folder} is not a position folder (PositionNN)")
    position = int(match.group(1))
    for needed in ("out_all", "out_bf_fl_mapping", "images.csv"):
        if not (folder / needed).is_file():
            raise CellIDError(f"no {needed} in {folder}")

    names = pd.read_csv(folder / "images.csv")
    channel_of = dict(zip(names["name"], names["channel"]))
    mapping = pd.read_table(folder / "out_bf_fl_mapping")
    mapping.columns = mapping.columns.str.strip()
    pairs = {(int(f), channel_of[n]) for f, n in
             zip(mapping["flag"], mapping["fluor"])}
    flags = {}
    for flag, channel in sorted(pairs):
        if flag in flags or channel in flags.values():
            raise CellIDError(
                f"{folder / 'out_bf_fl_mapping'}: the channels did not get "
                "one number each (B02)"
            )
        flags[flag] = channel

    table = io.read_df(folder / "out_all")
    table = table[table["xpos"] >= 0].reset_index(drop=True)
    table = io._create_ucid(table, position)
    table["pos"] = position
    return io._make_cols_chan(
        table, mapping, channels={f: c.lower() for f, c in flags.items()}
    )


def read_results(output, positions=None):
    """Read the results of :func:`run_position` into a ``CellData``.

    Parameters
    ----------
    output : str or pathlib.Path
        The folder given to :func:`run_position` or ``Experiment.run``.
    positions : list of int, optional
        The positions to read; all those found, by default.

    Returns
    -------
    pycellid.core.CellData
        Its path is ``output/annotated``, where the plots find the
        annotated images.
    """
    output = Path(output)
    if positions is None:
        folders = sorted(p for p in output.glob("Position*")
                         if (p / "out_all").is_file())
    else:
        folders = [output / f"Position{p:02d}" for p in positions]
    if not folders:
        raise CellIDError(f"no results in {output}")
    table = pd.concat([read_position(f) for f in folders],
                      ignore_index=True)
    annotated = output / ANNOTATED
    annotated.mkdir(parents=True, exist_ok=True)
    return CellData(path=annotated, df=table)
