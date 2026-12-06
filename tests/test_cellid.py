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

"""Tests of pycellid.cellid.Parameters (no Cell-ID program needed).

The codes in the docstrings (B04, P18...) point to the behaviour catalogue
of cellid, where the behaviour of Cell-ID that each check guards against is
shown.
"""

import numpy as np

from pycellid import cellid
from pycellid.cellid import ParameterError, Parameters

import pytest

DEFAULT_TEXT = """\
max_split_over_minor 0.5
max_dist_over_waist 8.0
max_pixels_per_cell 2000
min_pixels_per_cell 75
background_reject_factor 0.75
tracking_comparison 0.2
image_type brightfield
bf_fl_mapping list
nucleus_radius_1 2
nucleus_radius_2 3
nucleus_radius_3 4
nucleus_radius_4 5
nucleus_radius_5 6
nucleus_radius_6 7
"""

RECOMBINATION = dict(
    do_recombination=True, recombination_fl_per_a_nucleus=(0, 500)
)


# -----------------------------------------------------------------------------
# The 31 parameters and the defaults
# -----------------------------------------------------------------------------


def test_every_parameter_of_cellid_is_known():
    """The 31 parameters of Cell-ID: 28 accepted, 3 refused with a reason."""
    assert len(cellid.NAMES) == 28
    assert len(set(cellid.NAMES)) == 28
    assert len(cellid.UNSUPPORTED) == 3
    assert not set(cellid.NAMES) & set(cellid.UNSUPPORTED)


def test_default_values_are_those_of_rcell2():
    """Every basic parameter is written: Cell-ID's own defaults differ
    (P10)."""
    assert Parameters().to_text() == DEFAULT_TEXT


def test_cellid_defaults_are_never_used():
    """background_reject_factor 3.0 finds almost no cells (P03, P10)."""
    params = Parameters()
    assert params.background_reject_factor == 0.75
    assert params.max_pixels_per_cell == 2000
    assert params.max_dist_over_waist == 8.0


def test_values_can_be_read_by_attribute_and_by_name():
    params = Parameters(max_pixels_per_cell=8000)
    assert params.max_pixels_per_cell == 8000
    assert params["max_pixels_per_cell"] == 8000
    assert params.third_image is None
    assert params.do_recombination is False
    with pytest.raises(AttributeError):
        params.not_a_parameter
    with pytest.raises(ParameterError):
        params["not_a_parameter"]


# -----------------------------------------------------------------------------
# Names
# -----------------------------------------------------------------------------


def test_misspelt_names_are_errors_with_a_suggestion():
    """Cell-ID ignores a misspelt name without a message (B04)."""
    with pytest.raises(ParameterError, match="did you mean "
                       "'background_reject_factor'"):
        Parameters(backgroud_reject_factor=0.9)


def test_names_with_nothing_close_are_errors():
    with pytest.raises(ParameterError, match="unknown parameter 'zzz'$"):
        Parameters(zzz=1)


@pytest.mark.parametrize("name", ["append_output", "paw_output", "fret"])
def test_unsupported_parameters_say_why(name):
    with pytest.raises(ParameterError, match="not supported by pyCellID: "):
        Parameters(**{name: True})


# -----------------------------------------------------------------------------
# Values
# -----------------------------------------------------------------------------


@pytest.mark.parametrize("value", [3000, "3000", 3000.0, " 3000 ",
                                   np.int64(3000), np.float32(3000)])
def test_whole_numbers_are_accepted(value):
    params = Parameters(max_pixels_per_cell=value)
    assert params.max_pixels_per_cell == 3000
    assert type(params.max_pixels_per_cell) is int


@pytest.mark.parametrize("value", ["075", "8e3", "2000.7", 2000.7, True,
                                   "abc", None])
def test_whole_numbers_must_be_plain_decimals(value):
    """Cell-ID reads 075 as 61, 8e3 as 8 and 2000.7 as 2000 (B21)."""
    with pytest.raises(ParameterError):
        Parameters(max_pixels_per_cell=value)


@pytest.mark.parametrize("value", [0.9, "0.9", 1])
def test_decimal_numbers_are_converted(value):
    params = Parameters(background_reject_factor=value)
    assert params.background_reject_factor == float(value)
    assert isinstance(params.background_reject_factor, float)


@pytest.mark.parametrize("value", ["=0.75", "nan", float("inf"), True, None,
                                   "", [1]])
def test_decimal_numbers_must_be_readable(value):
    """Cell-ID turns an unreadable value into 0 without a message (B22)."""
    with pytest.raises(ParameterError):
        Parameters(background_reject_factor=value)


@pytest.mark.parametrize("name, value", [
    ("tracking_comparison", 1.5),
    ("tracking_comparison", -0.1),
    ("max_split_over_minor", 0),
    ("max_dist_over_waist", -1),
    ("background_reject_factor", -0.5),
    ("max_pixels_per_cell", 0),
    ("nucleus_radius_1", -1),
])
def test_values_out_of_range_are_errors(name, value):
    with pytest.raises(ParameterError):
        Parameters(**{name: value})


def test_a_radius_of_zero_is_allowed():
    """A radius of 0 measures the whole cell."""
    assert Parameters(nucleus_radius_6=0).nucleus_radius_6 == 0


def test_background_reject_factor_may_be_zero():
    assert Parameters(background_reject_factor=0).background_reject_factor == 0


@pytest.mark.parametrize("name, value", [
    ("image_type", "confocal_transmission"),
    ("image_type", "metamorph_deconvolution"),
    ("third_image", "nuclear_label"),
    ("third_image", "vacuole_label"),
])
def test_known_words_are_accepted(name, value):
    assert Parameters(**{name: value})[name] == value


@pytest.mark.parametrize("name, value", [
    ("image_type", "phase_contrast"),
    ("image_type", "Brightfield"),
    ("image_type", 3),
    ("bf_fl_mapping", "lista"),
    ("third_image", "nucleus"),
])
def test_unknown_words_are_errors(name, value):
    """Cell-ID searches words inside the value and falls back to its
    default without a message (P12, B23, P14)."""
    with pytest.raises(ParameterError, match="must be one of"):
        Parameters(**{name: value})


@pytest.mark.parametrize("name, value", [
    ("bf_fl_mapping", "time"),
    ("image_type", "hexagonal_grid"),
])
def test_some_words_of_cellid_are_refused_with_a_reason(name, value):
    with pytest.raises(ParameterError, match="is not supported: "):
        Parameters(**{name: value})


def test_switches_take_true_or_false():
    params = Parameters(align_fl_to_bf=True, output_individual_cells=False)
    assert params.align_fl_to_bf is True
    assert params.output_individual_cells is False
    with pytest.raises(ParameterError, match="is a switch"):
        Parameters(align_fl_to_bf="yes")


def test_basic_parameters_cannot_be_removed():
    with pytest.raises(ParameterError, match="must have a value"):
        Parameters(image_type=None)


# -----------------------------------------------------------------------------
# Recombination criteria
# -----------------------------------------------------------------------------


@pytest.mark.parametrize("value, expected", [
    ((0, 500), ((0, 500.0),)),
    ([0, "500"], ((0, 500.0),)),
    ([(0, 500), (1, 300)], ((0, 500.0), (1, 300.0))),
])
def test_recombination_cuts_are_flag_and_cut_pairs(value, expected):
    params = Parameters(do_recombination=True,
                        recombination_fl_per_a_nucleus=value)
    assert params.recombination_fl_per_a_nucleus == expected


@pytest.mark.parametrize("value", [500, (500,), (0, 500, 1), [], "0 500",
                                   [(0, 500), 3], [(-1, 500)]])
def test_a_single_number_is_not_a_cut(value):
    """Cell-ID reads a single number as the flag, with a cut of 0 (P18)."""
    with pytest.raises(ParameterError):
        Parameters(do_recombination=True,
                   recombination_fl_per_a_nucleus=value)


def test_each_cut_is_written_on_its_own_line():
    params = Parameters(
        do_recombination=True,
        recombination_fl_per_a_nucleus=[(0, 500), (1, 300.5)],
        recombination_is_a_cell_fl_per_a=(0, 800),
    )
    text = params.to_text()
    assert "recombination_fl_per_a_nucleus 0 500.0\n" in text
    assert "recombination_fl_per_a_nucleus 1 300.5\n" in text
    assert "recombination_is_a_cell_fl_per_a 0 800.0\n" in text


def test_all_new_cells_is_written_before_the_nucleus_criterion():
    """Written after it, Cell-ID ignores the nucleus criterion at the first
    time point (B26)."""
    text = Parameters(recombination_all_new_cells=True,
                      **RECOMBINATION).to_text()
    lines = text.splitlines()
    assert lines.index("recombination_all_new_cells") < lines.index(
        "recombination_fl_per_a_nucleus 0 500.0")


# -----------------------------------------------------------------------------
# Combinations that Cell-ID resolves silently
# -----------------------------------------------------------------------------


def test_size_limits_must_be_in_order():
    with pytest.raises(ParameterError, match="no cell would be kept"):
        Parameters(min_pixels_per_cell=3000, max_pixels_per_cell=2000)


def test_the_two_whole_image_alignments_exclude_each_other():
    """Cell-ID would use the last line written (P16)."""
    with pytest.raises(ParameterError, match="exclude each other"):
        Parameters(align_fl_to_bf=True, align_fl_to_first=True)


@pytest.mark.parametrize("criterion", [
    dict(recombination_fl_per_a_nucleus=(0, 500)),
    dict(recombination_is_a_cell_fl_per_a=(0, 800)),
    dict(recombination_all_new_cells=True),
])
def test_recombination_criteria_need_do_recombination(criterion):
    """Without do_recombination the criteria do nothing (P19)."""
    with pytest.raises(ParameterError, match="need do_recombination"):
        Parameters(**criterion)


def test_do_recombination_needs_a_criterion():
    """Alone it merges nothing (P19)."""
    with pytest.raises(ParameterError, match="needs a criterion"):
        Parameters(do_recombination=True)


def test_force_nucleus_in_center_is_not_combined_with_a_third_image():
    """Cell-ID ignores it, without a message, with a third image (B24)."""
    with pytest.raises(ParameterError, match="B24"):
        Parameters(force_nucleus_in_center=True, third_image="nuclear_label")


def test_minimum_size_under_75_warns():
    """Regions under 75 pixels are always dropped (C12)."""
    with pytest.warns(UserWarning, match="has no effect below 75"):
        Parameters(min_pixels_per_cell=50)


# -----------------------------------------------------------------------------
# The object
# -----------------------------------------------------------------------------


def test_parameters_cannot_be_modified():
    params = Parameters()
    with pytest.raises(AttributeError, match="replace"):
        params.max_pixels_per_cell = 3000


def test_replace_returns_a_modified_copy():
    params = Parameters(max_pixels_per_cell=3000)
    other = params.replace(background_reject_factor=0.9)
    assert other.max_pixels_per_cell == 3000
    assert other.background_reject_factor == 0.9
    assert params.background_reject_factor == 0.75


def test_replace_with_none_removes_an_option():
    params = Parameters(third_image="nuclear_label", align_fl_to_bf=True)
    other = params.replace(third_image=None, align_fl_to_bf=None)
    assert other == Parameters()


def test_replace_validates_the_result():
    with pytest.raises(ParameterError):
        Parameters().replace(do_recombination=True)


def test_equal_values_make_equal_objects():
    assert Parameters(max_pixels_per_cell=3000) == Parameters(
        max_pixels_per_cell="3000")
    assert hash(Parameters()) == hash(Parameters())
    assert Parameters() != Parameters(max_pixels_per_cell=3000)
    assert Parameters() != {"max_pixels_per_cell": 2000}


def test_repr_shows_what_differs_from_the_defaults():
    assert repr(Parameters()) == "Parameters()"
    assert repr(Parameters(max_pixels_per_cell=3000, align_fl_to_bf=True)) \
        == "Parameters(max_pixels_per_cell=3000, align_fl_to_bf=True)"


def test_to_dict_lists_every_accepted_parameter():
    values = Parameters().to_dict()
    assert tuple(values) == cellid.NAMES
    assert values["third_image"] is None
    assert values["do_recombination"] is False


def test_switches_and_options_are_written_only_when_set():
    text = Parameters(align_fl_to_bf=True, max_dist_over_waist_t0=6.5,
                      third_image="nuclear_label").to_text()
    assert text.startswith(DEFAULT_TEXT.split("nucleus_radius_1")[0])
    assert "align_fl_to_bf\n" in text
    assert "max_dist_over_waist_t0 6.5\n" in text
    assert "third_image nuclear_label\n" in text
    assert "align_fl_to_first" not in text
    assert "output_individual_cells" not in text


# -----------------------------------------------------------------------------
# Files
# -----------------------------------------------------------------------------


def test_files_written_are_read_back(tmp_path):
    params = Parameters(
        max_pixels_per_cell=3000, align_fl_to_bf=True,
        third_image="nuclear_label", nucleus_radius_3=5,
        recombination_all_new_cells=True,
        recombination_is_a_cell_fl_per_a=[(0, 800), (1, 600)],
        **RECOMBINATION,
    )
    path = params.to_file(tmp_path / "parameters.txt")
    assert path.read_text() == params.to_text()
    assert Parameters.from_file(path) == params


def test_a_file_of_rcell2_is_read(tmp_path):
    """Missing parameters keep the values of Parameters(), not those of
    Cell-ID; comments are allowed."""
    path = tmp_path / "parameters.txt"
    path.write_text(
        "# rcell2 parameters\n"
        "max_split_over_minor 0.50\n"
        "max_dist_over_waist 8.00\n"
        "background_reject_factor 0.9  # dim cells\n"
        "\n"
        "image_type brightfield\n"
        "align_fl_to_bf\n"
    )
    params = Parameters.from_file(path)
    assert params == Parameters(background_reject_factor=0.9,
                                align_fl_to_bf=True)


@pytest.mark.parametrize("text, message", [
    ("backgroud_reject_factor 0.9\n", "line 2: unknown parameter"),
    ("max_pixels_per_cell 075\n", "line 2: max_pixels_per_cell must be"),
    ("background_reject_factor=0.75\n", "line 2: unknown parameter"),
    ("background_reject_factor\n", "line 2: background_reject_factor takes "
                                   "one value"),
    ("min_pixels_per_cell 80\n", "line 2: min_pixels_per_cell is repeated"),
    ("align_fl_to_bf yes\n", "line 2: align_fl_to_bf is a switch"),
    ("recombination_fl_per_a_nucleus 500\n", "line 2: "
     "recombination_fl_per_a_nucleus takes two numbers"),
    ("fret bf_top_only\n", "line 2: fret is not supported"),
])
def test_files_are_checked_line_by_line(tmp_path, text, message):
    """Cell-ID reads all of these without a message (B04, B21, B22, P18)."""
    path = tmp_path / "parameters.txt"
    path.write_text("min_pixels_per_cell 75\n" + text)
    with pytest.raises(ParameterError, match=message):
        Parameters.from_file(path)


def test_combinations_are_checked_in_files(tmp_path):
    path = tmp_path / "parameters.txt"
    path.write_text("recombination_fl_per_a_nucleus 0 500\n")
    with pytest.raises(ParameterError, match="need do_recombination"):
        Parameters.from_file(path)
