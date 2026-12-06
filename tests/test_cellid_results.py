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

"""Tests of running every position and reading the results.

A small script stands for Cell-ID: it writes tables in Cell-ID's format,
with two cells per image and a recombined bud. Tests marked ``needs_cellid``
run the real program (see tests/test_cellid_run.py).
"""

import os
import shutil
import sys
from pathlib import Path

import pandas as pd

import pycellid
from pycellid.cellid import CellIDError, read_position, read_results
from pycellid.core import CellData

import pytest

SAMPLES = Path(__file__).parent.parent / "samples_cellid"


def real_program():
    try:
        return pycellid.cellid.find_program()
    except CellIDError:
        return None


needs_cellid = pytest.mark.skipif(
    real_program() is None,
    reason="Cell-ID 1.5.0 not found (set CELLID_BIN or put 'cell' in PATH)")


def copy_samples(folder, times=(1, 2), channels=("BF", "YFP", "CFP"),
                 position=1):
    folder.mkdir(parents=True, exist_ok=True)
    for t in times:
        for c in channels:
            name = f"{c}_Position{position:02d}_time{t:02d}.tif"
            shutil.copy(SAMPLES / name, folder / name)
    return folder


pytestmark = pytest.mark.skipif(
    os.name == "nt", reason="the fake program is a shell script")

FAKE = '''#!{python}
import sys
from pathlib import Path

if sys.argv[1:] == ["-h"]:
    print("*** Cell_ID Version 1.5.0 *****")
    sys.exit(0)
bright = Path("../bf.txt").read_text().split()
fluor = Path("../fl.txt").read_text().split()
times = sorted({{name.split("_t")[1] for name in fluor}})
rows, mapping = [], []
for name, bf in zip(fluor, bright):
    flag = {flag_rule}
    frame = times.index(name.split("_t")[1])
    mapping.append(f"{{name}}\\t{{flag}}\\t{{frame}}\\t{{bf}}\\t0")
    for cell, x in ((0, 10), (1, 50), (2, -1000)):
        rows.append(f"{{cell}}\\t{{frame}}\\t0\\t{{x}}\\t20\\t"
                    f"{{100 * (flag + 1) + cell}}\\t300\\t{{flag}}")
    Path(name + ".out.tif").write_text("annotated")
    Path(bf + ".out.tif").write_text("annotated")
Path("../out_all").write_text(
    " cellID \\t t.frame \\t time \\t xpos \\t ypos \\t f.tot \\t a.tot \\t"
    " flag \\n" + "\\n".join(rows) + "\\n")
Path("../out_bf_fl_mapping").write_text(
    "fluor\\tflag\\tt.frame\\tbright\\tbf.as.fl\\n" + "\\n".join(mapping)
    + "\\n")
'''


def fake_cellid(folder, flag_rule="int(name[1:3]) - 1"):
    """A script that writes tables like Cell-ID; flag_rule gives the flag
    of each fluorescence image from its generated name."""
    path = folder / "fake_cell"
    path.write_text(FAKE.format(python=sys.executable, flag_rule=flag_rule))
    path.chmod(0o755)
    return path


@pytest.fixture
def two_positions(tmp_path):
    folder = tmp_path / "images"
    for position in (1, 2):
        copy_samples(folder, position=position)
    return pycellid.Experiment.from_folder(folder, channels=["YFP", "CFP"])


# -----------------------------------------------------------------------------
# Reading one position
# -----------------------------------------------------------------------------


def test_channels_are_named_and_buds_dropped(tmp_path, two_positions):
    program = fake_cellid(tmp_path)
    folder = pycellid.cellid.run_position(
        two_positions, 2, tmp_path / "results", cellid=program)
    table = read_position(folder)
    assert list(table.columns[:4]) == ["pos", "t_frame", "ucid", "cellID"]
    assert {"f_tot_yfp", "f_tot_cfp", "xpos", "a_tot"} <= set(table.columns)
    assert len(table) == 4                     # 2 cells x 2 time points
    assert (table["xpos"] >= 0).all()          # the bud (cell 2) is gone
    assert set(table["pos"]) == {2}
    assert sorted(table["ucid"].unique()) == [200000000000, 200000000001]
    first = table[(table["cellID"] == 1) & (table["t_frame"] == 0)].iloc[0]
    assert first["f_tot_yfp"] == 101
    assert first["f_tot_cfp"] == 201


def test_images_csv_says_the_channel_of_each_name(tmp_path, two_positions):
    program = fake_cellid(tmp_path)
    folder = pycellid.cellid.run_position(
        two_positions, 1, tmp_path / "results", cellid=program)
    names = pd.read_csv(folder / "images.csv")
    assert list(names.columns) == ["name", "channel", "t_frame", "source"]
    row = names.set_index("name").loc["f02_t0002.tif"]
    assert row["channel"] == "CFP"
    assert row["t_frame"] == 1
    assert Path(row["source"]).name == "CFP_Position01_time02.tif"
    assert names.set_index("name").loc["bf_t0001.tif", "channel"] == "BF"


def test_two_channels_with_one_number_are_an_error(tmp_path, two_positions):
    """B02: Cell-ID may give a channel the number of another one."""
    program = fake_cellid(tmp_path, flag_rule="0")
    folder = pycellid.cellid.run_position(
        two_positions, 1, tmp_path / "results", cellid=program)
    with pytest.raises(CellIDError, match="one number each"):
        read_position(folder)


def test_reading_needs_a_position_folder(tmp_path):
    with pytest.raises(CellIDError, match="not a position folder"):
        read_position(tmp_path)
    (tmp_path / "Position03").mkdir()
    with pytest.raises(CellIDError, match="no out_all in"):
        read_position(tmp_path / "Position03")


# -----------------------------------------------------------------------------
# Annotated images
# -----------------------------------------------------------------------------


def test_annotated_images_get_the_names_of_the_plots(tmp_path,
                                                     two_positions):
    program = fake_cellid(tmp_path)
    pycellid.cellid.run_position(two_positions, 1, tmp_path / "results",
                                 cellid=program)
    annotated = tmp_path / "results" / "annotated"
    assert sorted(p.name for p in annotated.iterdir()) == [
        "BF_Position01_time01.tif.out.tif",
        "BF_Position01_time02.tif.out.tif",
        "CFP_Position01_time01.tif.out.tif",
        "CFP_Position01_time02.tif.out.tif",
        "YFP_Position01_time01.tif.out.tif",
        "YFP_Position01_time02.tif.out.tif",
    ]


def test_annotated_images_are_replaced_with_the_results(tmp_path,
                                                        two_positions):
    program = fake_cellid(tmp_path)
    for _ in range(2):
        pycellid.cellid.run_position(two_positions, 1, tmp_path / "results",
                                     cellid=program, overwrite=True)
    annotated = tmp_path / "results" / "annotated"
    assert len(list(annotated.iterdir())) == 6


# -----------------------------------------------------------------------------
# Reading every position
# -----------------------------------------------------------------------------


def test_read_results_joins_the_positions(tmp_path, two_positions):
    program = fake_cellid(tmp_path)
    for position in (1, 2):
        pycellid.cellid.run_position(two_positions, position,
                                     tmp_path / "results", cellid=program)
    data = read_results(tmp_path / "results")
    assert isinstance(data, CellData)
    assert data._path == tmp_path / "results" / "annotated"
    table = data.get_dataframe()
    assert sorted(table["pos"].unique()) == [1, 2]
    assert len(table) == 8
    only_two = read_results(tmp_path / "results", positions=[2])
    assert set(only_two.get_dataframe()["pos"]) == {2}


def test_read_results_needs_results(tmp_path):
    with pytest.raises(CellIDError, match="no results in"):
        read_results(tmp_path)


# -----------------------------------------------------------------------------
# Experiment.run and segment
# -----------------------------------------------------------------------------


def test_run_segments_every_position(tmp_path, two_positions):
    program = fake_cellid(tmp_path)
    data = two_positions.run(tmp_path / "results", cellid=program)
    assert sorted(data.get_dataframe()["pos"].unique()) == [1, 2]
    assert (tmp_path / "results" / "Position02" / "log.txt").exists()


def test_positions_can_run_at_the_same_time(tmp_path, two_positions):
    program = fake_cellid(tmp_path)
    one = two_positions.run(tmp_path / "one", cellid=program)
    two = two_positions.run(tmp_path / "two", cellid=program, workers=2)
    pd.testing.assert_frame_equal(one.get_dataframe(), two.get_dataframe())


def test_nothing_runs_over_earlier_results(tmp_path, two_positions):
    program = fake_cellid(tmp_path)
    pycellid.cellid.run_position(two_positions, 2, tmp_path / "results",
                                 cellid=program)
    with pytest.raises(FileExistsError, match=r"positions \[2\]"):
        two_positions.run(tmp_path / "results", cellid=program)
    assert not (tmp_path / "results" / "Position01").exists()
    data = two_positions.run(tmp_path / "results", cellid=program,
                             overwrite=True)
    assert sorted(data.get_dataframe()["pos"].unique()) == [1, 2]


def test_run_refuses_an_experiment_with_errors(tmp_path):
    folder = copy_samples(tmp_path / "images")
    (folder / "YFP_Position01_time02.tif").unlink()
    exp = pycellid.Experiment.from_folder(folder, channels=["YFP", "CFP"])
    with pytest.raises(ValueError, match="YFP image missing"):
        exp.run(tmp_path / "results", cellid=fake_cellid(tmp_path))


@pytest.mark.parametrize("workers", [0, 1.5, True, "2"])
def test_workers_must_be_a_whole_number(tmp_path, two_positions, workers):
    with pytest.raises(ValueError, match="workers"):
        two_positions.run(tmp_path / "results", workers=workers)


def test_a_failure_stops_the_run(tmp_path, two_positions):
    program = tmp_path / "failing"
    program.write_text('#!/bin/sh\n[ "$1" = "-h" ] && '
                       'echo "Cell_ID Version 1.5.0" && exit 0\nexit 6\n')
    program.chmod(0o755)
    with pytest.raises(CellIDError, match="images have different sizes"):
        two_positions.run(tmp_path / "results", cellid=program)


def test_segment_is_one_call(tmp_path, two_positions, monkeypatch):
    program = fake_cellid(tmp_path)
    monkeypatch.chdir(tmp_path)
    data = pycellid.segment(two_positions.folder, channels=["YFP", "CFP"],
                            cellid=program)
    assert (tmp_path / "results" / "Position01" / "out_all").exists()
    assert len(data.get_dataframe()) == 8


def test_segment_stops_where_the_summary_shows_an_error(tmp_path):
    folder = copy_samples(tmp_path / "images", channels=("BF", "YFP"))
    with pytest.raises(ValueError, match="no CFP images"):
        pycellid.segment(folder, channels=["YFP", "CFP"],
                         output=tmp_path / "results",
                         cellid=fake_cellid(tmp_path))


# -----------------------------------------------------------------------------
# The real program
# -----------------------------------------------------------------------------


@needs_cellid
def test_real_results_match_cellid_tables(tmp_path):
    images = copy_samples(tmp_path / "images")
    data = pycellid.segment(images, channels=["YFP", "CFP"],
                            output=tmp_path / "results")
    table = data.get_dataframe()
    raw = pd.read_table(tmp_path / "results" / "Position01" / "out_all")
    raw.columns = raw.columns.str.strip()
    kept = raw[raw["xpos"] >= 0]
    for flag, channel in ((0, "yfp"), (1, "cfp")):
        ours = table.set_index(["cellID", "t_frame"])[f"f_tot_{channel}"]
        theirs = kept[kept["flag"] == flag].set_index(
            ["cellID", "t.frame"])["f.tot"]
        assert len(ours) == len(theirs) > 500
        assert (ours.sort_index().values == theirs.sort_index().values).all()


@needs_cellid
def test_plots_find_the_annotated_images(tmp_path):
    import matplotlib

    matplotlib.use("Agg")
    images = copy_samples(tmp_path / "images", times=(1,))
    data = pycellid.segment(images, channels=["YFP"],
                            output=tmp_path / "results",
                            cellid=real_program())
    row = data.get_dataframe().iloc[0]
    data.plot.cimage(dict(ucid=row["ucid"], channel="YFP",
                          t_frame=row["t_frame"]))
    shutil.rmtree(tmp_path / "results")
