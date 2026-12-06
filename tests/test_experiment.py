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

"""Tests of pycellid.experiment: finding and checking the images."""

from pathlib import Path

from PIL import Image

import numpy as np

import pycellid
from pycellid.cellid import ParameterError, Parameters
from pycellid.experiment import (
    DEFAULT_PATTERN,
    Experiment,
    compile_pattern,
    find_images,
)

import pytest

SAMPLES = Path(__file__).parent.parent / "samples_cellid"


def write_image(path, size=(40, 30), value=100):
    """Write a 16-bit TIFF of the given size (width, height)."""
    data = np.full((size[1], size[0]), value, dtype=np.uint16)
    Image.fromarray(data).save(path)


def make_folder(folder, positions=(1, 2), times=(1, 2, 3),
                channels=("BF", "YFP", "CFP"), size=(40, 30)):
    for p in positions:
        for t in times:
            for c in channels:
                write_image(folder / f"{c}_Position{p:02d}_time{t:02d}.tif",
                            size)
    return folder


def messages(experiment, level="error"):
    return [p.message for p in experiment.problems if p.level == level]


# -----------------------------------------------------------------------------
# Patterns
# -----------------------------------------------------------------------------


def test_default_pattern_reads_cellid_names():
    rex = compile_pattern(DEFAULT_PATTERN)
    match = rex.fullmatch("YFP_Position01_time03.tif")
    assert match.groupdict() == {"channel": "YFP", "position": "01",
                                 "time": "03"}


def test_the_whole_name_must_match():
    """The annotated images of Cell-ID are not taken for inputs."""
    rex = compile_pattern(DEFAULT_PATTERN)
    assert rex.fullmatch("BF_Position01_time01.tif.out.tif") is None
    assert rex.fullmatch("x_BF_Position01_time01.tif") is None


def test_other_fields_are_matched_and_ignored():
    rex = compile_pattern("exp_w{wave}{channel}_s{position}_t{time}.TIF")
    match = rex.fullmatch("exp_w1YFP_s3_t12.TIF")
    assert match["channel"] == "YFP"
    assert match["position"] == "3"
    assert match["time"] == "12"
    assert match["wave"] == "1"


def test_literal_text_is_not_a_regular_expression():
    rex = compile_pattern("{channel}.{position}.{time}(1).tif")
    assert rex.fullmatch("YFP.1.2(1).tif")
    assert rex.fullmatch("YFPx1x2(1).tif") is None


@pytest.mark.parametrize("pattern, message", [
    ("{channel}_{position}.tif", r"needs \{time\}"),
    ("img_{x}.tif", r"needs \{channel\}, \{position\}, \{time\}"),
    ("{channel}_{position}_{time}_{time}.tif", "repeats time"),
])
def test_patterns_need_their_fields_once(pattern, message):
    with pytest.raises(ValueError, match=message):
        compile_pattern(pattern)


def test_find_images_lists_matching_files(tmp_path):
    make_folder(tmp_path, positions=(1,), times=(1, 2))
    (tmp_path / "notes.txt").write_text("x")
    (tmp_path / "BF_Position01_time01.tif.out.tif").write_text("x")
    images = find_images(tmp_path)
    assert list(images.columns) == ["position", "time", "channel", "path"]
    assert len(images) == 6
    assert images["position"].tolist() == [1] * 6
    assert images["time"].tolist() == [1, 1, 1, 2, 2, 2]
    assert images["channel"].tolist() == ["BF", "CFP", "YFP"] * 2


def test_find_images_needs_a_folder(tmp_path):
    with pytest.raises(FileNotFoundError):
        find_images(tmp_path / "missing")


# -----------------------------------------------------------------------------
# A complete experiment
# -----------------------------------------------------------------------------


def test_the_sample_images_are_complete():
    exp = Experiment.from_folder(SAMPLES, channels=["YFP", "CFP"])
    assert exp.positions == [1, 2, 3]
    assert exp.times == list(range(1, 14))
    assert exp.errors == []
    assert messages(exp, "warning") == [
        "images of other channels are not used: RFP, TFP"]
    assert set(exp.images["channel"]) == {"BF", "YFP", "CFP"}
    assert (exp.images["width"] == 1392).all()
    assert (exp.images["height"] == 1040).all()


def test_experiment_is_available_from_the_package():
    assert pycellid.Experiment is Experiment


def test_summary_shows_what_will_be_processed(tmp_path, capsys):
    make_folder(tmp_path)
    exp = Experiment.from_folder(tmp_path, channels=["YFP", "CFP"])
    exp.summary()
    assert capsys.readouterr().out == (
        "2 positions, 3 time points, 2 fluorescence channels (YFP, CFP)\n"
        "Cells found in BF\n"
        "Images to process: 12 fluorescence images · engine cellid\n"
        "Parameters: Parameters()\n"
        "\n"
        "No problems found.\n"
    )


def test_summary_of_one_of_each(tmp_path, capsys):
    make_folder(tmp_path, positions=(1,), times=(1,), channels=("BF", "YFP"))
    Experiment.from_folder(tmp_path, channels="YFP").summary()
    assert capsys.readouterr().out.startswith(
        "1 position, 1 time point, 1 fluorescence channel (YFP)\n")


def test_repr(tmp_path):
    make_folder(tmp_path)
    exp = Experiment.from_folder(tmp_path, channels=["YFP"])
    assert repr(exp) == (f"<Experiment {tmp_path}: 2 positions, "
                         "3 time points, 0 errors>")


# -----------------------------------------------------------------------------
# Problems found in the images
# -----------------------------------------------------------------------------


def test_missing_images_are_errors(tmp_path, capsys):
    make_folder(tmp_path)
    (tmp_path / "CFP_Position02_time03.tif").unlink()
    exp = Experiment.from_folder(tmp_path, channels=["YFP", "CFP"])
    assert messages(exp) == ["Position 2, time 3: CFP image missing"]
    exp.summary()
    assert "! Position 2, time 3: CFP image missing" in capsys.readouterr().out


def test_a_channel_missing_everywhere_is_one_error(tmp_path):
    make_folder(tmp_path, channels=("BF", "YFP"))
    exp = Experiment.from_folder(tmp_path, channels=["YFP", "CFP"])
    assert messages(exp) == [f"no CFP images in {tmp_path}"]


def test_no_images_at_all(tmp_path):
    exp = Experiment.from_folder(tmp_path, channels=["YFP"])
    assert len(exp.errors) == 1
    assert "match the pattern" in exp.errors[0].message
    assert exp.positions == []


def test_unreadable_images_are_errors(tmp_path):
    make_folder(tmp_path, positions=(1,), times=(1,))
    (tmp_path / "YFP_Position01_time01.tif").write_bytes(b"not a tiff")
    exp = Experiment.from_folder(tmp_path, channels=["YFP", "CFP"])
    assert len(exp.errors) == 1
    assert exp.errors[0].message.startswith(
        "YFP_Position01_time01.tif cannot be read")


def test_truncated_images_are_errors(tmp_path):
    """A TIFF cut short is found in Python, not inside Cell-ID."""
    make_folder(tmp_path, positions=(1,), times=(1,))
    path = tmp_path / "YFP_Position01_time01.tif"
    path.write_bytes(path.read_bytes()[:-500])
    exp = Experiment.from_folder(tmp_path, channels=["YFP", "CFP"])
    assert [p.message.split(" (")[0] for p in exp.errors] == [
        "YFP_Position01_time01.tif cannot be read"]


def test_stacks_are_errors(tmp_path):
    make_folder(tmp_path, positions=(1,), times=(1,))
    frames = [Image.fromarray(np.zeros((30, 40), np.uint16))] * 3
    frames[0].save(tmp_path / "YFP_Position01_time01.tif", save_all=True,
                   append_images=frames[1:])
    exp = Experiment.from_folder(tmp_path, channels=["YFP"])
    assert messages(exp) == [
        "YFP_Position01_time01.tif has 3 pages; only single images are "
        "supported"]


def test_images_of_different_sizes_are_errors(tmp_path):
    make_folder(tmp_path, positions=(1, 2))
    write_image(tmp_path / "YFP_Position02_time02.tif", size=(50, 30))
    exp = Experiment.from_folder(tmp_path, channels=["YFP", "CFP"])
    assert messages(exp) == [
        "Position 2: images of different sizes; most are 40x30, not "
        "YFP_Position02_time02.tif"]


def test_positions_may_have_different_sizes(tmp_path):
    make_folder(tmp_path, positions=(1,), size=(40, 30))
    make_folder(tmp_path, positions=(2,), size=(64, 64))
    assert Experiment.from_folder(tmp_path, channels=["YFP"]).errors == []


def test_two_files_for_the_same_image_are_errors(tmp_path):
    make_folder(tmp_path, positions=(1,), times=(1,), channels=("BF", "YFP"))
    write_image(tmp_path / "exp_w1BF_s1_t1.tif")
    write_image(tmp_path / "exp_w2BF_s1_t1.tif")
    write_image(tmp_path / "exp_w1YFP_s1_t1.tif")
    exp = Experiment.from_folder(tmp_path, channels=["YFP"],
                                 pattern="exp_w{wave}{channel}_s{position}"
                                         "_t{time}.tif")
    assert messages(exp) == [
        "Position 1, time 1: several BF images (exp_w1BF_s1_t1.tif, "
        "exp_w2BF_s1_t1.tif); make the pattern more specific"]


def test_other_channels_are_a_warning(tmp_path):
    make_folder(tmp_path, channels=("BF", "YFP", "CFP", "RFP"))
    exp = Experiment.from_folder(tmp_path, channels=["YFP"])
    assert exp.errors == []
    assert messages(exp, "warning") == [
        "images of other channels are not used: CFP, RFP"]


# -----------------------------------------------------------------------------
# The nucleus channel and the parameters
# -----------------------------------------------------------------------------


def test_a_nuclear_marker_sets_the_third_image(tmp_path, capsys):
    make_folder(tmp_path, channels=("BF", "YFP", "CFP"))
    exp = Experiment.from_folder(tmp_path, channels=["YFP"],
                                 nucleus_from="CFP")
    assert exp.errors == []
    assert exp.parameters.third_image == "nuclear_label"
    assert set(exp.images["channel"]) == {"BF", "YFP", "CFP"}
    exp.summary()
    assert "Cells found in BF; nucleus placed with CFP" in \
        capsys.readouterr().out


def test_the_nuclear_marker_may_also_be_measured(tmp_path):
    make_folder(tmp_path, channels=("BF", "YFP", "CFP"))
    exp = Experiment.from_folder(tmp_path, channels=["YFP", "CFP"],
                                 nucleus_from="CFP")
    assert exp.errors == []


def test_a_missing_nuclear_marker_is_an_error(tmp_path):
    make_folder(tmp_path, channels=("BF", "YFP"))
    exp = Experiment.from_folder(tmp_path, channels=["YFP"],
                                 nucleus_from="CFP")
    assert messages(exp) == [f"no CFP images in {tmp_path}"]


def test_a_third_image_needs_a_nucleus_channel(tmp_path):
    make_folder(tmp_path)
    with pytest.raises(ValueError, match="nucleus_from"):
        Experiment.from_folder(
            tmp_path, channels=["YFP"],
            parameters=Parameters(third_image="nuclear_label"))


def test_force_nucleus_in_center_conflicts_with_a_nuclear_marker(tmp_path):
    make_folder(tmp_path)
    with pytest.raises(ParameterError, match="B24"):
        Experiment.from_folder(
            tmp_path, channels=["YFP"], nucleus_from="CFP",
            parameters=Parameters(force_nucleus_in_center=True))


def test_parameters_are_kept(tmp_path):
    make_folder(tmp_path)
    params = Parameters(max_pixels_per_cell=8000)
    exp = Experiment.from_folder(tmp_path, channels=["YFP"],
                                 parameters=params)
    assert exp.parameters is params


# -----------------------------------------------------------------------------
# Arguments that do not fit together
# -----------------------------------------------------------------------------


@pytest.mark.parametrize("arguments, error, message", [
    (dict(channels=["YFP"], engine="cellpose"), ValueError, "unknown engine"),
    (dict(channels=[]), ValueError, "at least one"),
    (dict(channels=["YFP", "YFP"]), ValueError, "repeated"),
    (dict(channels=["BF", "YFP"]), ValueError, "used to find the cells"),
    (dict(channels=["YFP"], nucleus_from="BF"), ValueError, "cannot mark"),
    (dict(channels=["YFP"], parameters={"max_pixels_per_cell": 8000}),
     TypeError, "must be pycellid.cellid.Parameters"),
])
def test_arguments_are_checked(tmp_path, arguments, error, message):
    make_folder(tmp_path)
    with pytest.raises(error, match=message):
        Experiment.from_folder(tmp_path, **arguments)


def test_problems_show_their_level(tmp_path):
    make_folder(tmp_path, channels=("BF", "YFP", "RFP"))
    exp = Experiment.from_folder(tmp_path, channels=["YFP"])
    assert repr(exp.problems[0]) == (
        "Problem('warning', 'images of other channels are not used: RFP')")
    assert str(exp.problems[0]).startswith("? ")
