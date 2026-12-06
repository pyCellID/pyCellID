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

import difflib
import math
import numbers
import re
import warnings
from pathlib import Path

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
