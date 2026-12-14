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

"""Tests of finding Cell-ID and running it on one position.

Tests marked ``needs_cellid`` run the real program: it is found with
``CELLID_BIN`` or in the ``PATH`` (the CI builds it from the ``v1.5.1`` tag
of pyCellID/cellid); without it they are skipped. The other tests use small
scripts that behave like Cell-ID.
"""

import os
import shutil
import subprocess
from pathlib import Path

import numpy as np

import pandas as pd

import pycellid
from pycellid import cellid
from pycellid.cellid import CellIDError, find_program, run_position

import pytest

SAMPLES = Path(__file__).parent.parent / "samples_cellid"

pytestmark = pytest.mark.skipif(
    os.name == "nt", reason="the fake programs are shell scripts")


def real_program():
    try:
        return find_program()
    except CellIDError:
        return None


needs_cellid = pytest.mark.skipif(
    real_program() is None,
    reason="Cell-ID 1.5.x not found (set CELLID_BIN or put 'cell' in PATH)")


def fake_program(folder, body, version="1.5.1"):
    """Write a script that answers -h like Cell-ID and then runs body."""
    path = folder / "fake_cell"
    path.write_text(
        "#!/bin/sh\n"
        'if [ "$1" = "-h" ]; then\n'
        f'  echo "*** Cell_ID Version {version} ***** 2022 redistribution."\n'
        "  exit 0\n"
        "fi\n"
        f"{body}\n"
    )
    path.chmod(0o755)
    return path


def copy_samples(folder, times=(1, 2), channels=("BF", "YFP", "CFP"),
                 position=1):
    folder.mkdir(parents=True, exist_ok=True)
    for t in times:
        for c in channels:
            name = f"{c}_Position{position:02d}_time{t:02d}.tif"
            shutil.copy(SAMPLES / name, folder / name)
    return folder


@pytest.fixture
def small(tmp_path):
    """Position 1 of the samples, two time points, YFP and CFP."""
    folder = copy_samples(tmp_path / "images")
    return pycellid.Experiment.from_folder(folder, channels=["YFP", "CFP"])


# -----------------------------------------------------------------------------
# Finding the program
# -----------------------------------------------------------------------------


def test_the_argument_comes_first(tmp_path, monkeypatch):
    program = fake_program(tmp_path, "exit 0")
    monkeypatch.setenv("CELLID_BIN", str(tmp_path / "elsewhere"))
    assert find_program(program) == program.resolve()


def test_then_the_environment_variable(tmp_path, monkeypatch):
    program = fake_program(tmp_path, "exit 0")
    monkeypatch.setenv("CELLID_BIN", str(program))
    assert find_program() == program.resolve()


def test_then_the_path(tmp_path, monkeypatch):
    fake_program(tmp_path, "exit 0").rename(tmp_path / "cell")
    monkeypatch.delenv("CELLID_BIN", raising=False)
    monkeypatch.setenv("PATH", str(tmp_path))
    assert find_program() == (tmp_path / "cell").resolve()


def test_no_program_found(tmp_path, monkeypatch):
    monkeypatch.delenv("CELLID_BIN", raising=False)
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(CellIDError, match="Cell-ID not found"):
        find_program()


def test_a_missing_file_says_where_it_came_from(tmp_path, monkeypatch):
    monkeypatch.setenv("CELLID_BIN", str(tmp_path / "cell"))
    with pytest.raises(CellIDError, match=r"no program at .* CELLID_BIN"):
        find_program()


@pytest.mark.parametrize("version", ["1.5.0", "1.5.1", "1.5.12"])
def test_any_1_5_version_is_accepted(tmp_path, version):
    """Patch releases of Cell-ID do not change its results."""
    program = fake_program(tmp_path, "exit 0", version=version)
    assert find_program(program) == program.resolve()


@pytest.mark.parametrize("version", ["1.4.6", "1.6.0", "2.0.0", "1.50.0"])
def test_another_version_is_refused(tmp_path, version):
    program = fake_program(tmp_path, "exit 0", version=version)
    with pytest.raises(CellIDError, match=f"is Cell-ID {version}; pyCellID "
                                          r"needs 1\.5\.x"):
        find_program(program)


def test_a_program_that_is_not_cellid_is_refused(tmp_path):
    program = tmp_path / "other"
    program.write_text("#!/bin/sh\necho hello\n")
    program.chmod(0o755)
    with pytest.raises(CellIDError, match="is Cell-ID None"):
        find_program(program)


def test_a_file_that_cannot_run_is_refused(tmp_path):
    program = tmp_path / "cell"
    program.write_text("not a program")
    with pytest.raises(CellIDError, match="cannot be run"):
        find_program(program)


# -----------------------------------------------------------------------------
# Before running
# -----------------------------------------------------------------------------


def test_an_experiment_with_errors_is_not_run(tmp_path, small):
    folder = copy_samples(tmp_path / "other", times=(1, 2))
    (folder / "CFP_Position01_time01.tif").unlink()
    exp = pycellid.Experiment.from_folder(folder, channels=["YFP", "CFP"])
    with pytest.raises(ValueError, match="CFP image missing"):
        run_position(exp, 1, tmp_path / "results")


def test_an_unknown_position_is_an_error(tmp_path, small):
    with pytest.raises(ValueError, match="no position 7"):
        run_position(small, 7, tmp_path / "results")


def test_results_are_not_overwritten_by_default(tmp_path, small):
    program = fake_program(tmp_path, "exit 0")
    run_position(small, 1, tmp_path / "results", cellid=program)
    with pytest.raises(FileExistsError, match="overwrite=True"):
        run_position(small, 1, tmp_path / "results", cellid=program)
    run_position(small, 1, tmp_path / "results", cellid=program,
                 overwrite=True)


# -----------------------------------------------------------------------------
# What is given to Cell-ID
# -----------------------------------------------------------------------------


def test_cellid_sees_only_generated_names(tmp_path, small):
    program = fake_program(tmp_path, 'echo "$@" > ../arguments.txt; pwd')
    folder = run_position(small, 1, tmp_path / "results", cellid=program)
    assert folder == tmp_path / "results" / "Position01"
    assert (folder / "bf.txt").read_text().splitlines() == [
        "bf_t0001.tif", "bf_t0001.tif", "bf_t0002.tif", "bf_t0002.tif"]
    assert (folder / "fl.txt").read_text().splitlines() == [
        "f01_t0001.tif", "f02_t0001.tif", "f01_t0002.tif", "f02_t0002.tif"]
    assert not (folder / "third.txt").exists()
    assert sorted(p.name for p in (folder / "images").iterdir()) == [
        "bf_t0001.tif", "bf_t0002.tif", "f01_t0001.tif", "f01_t0002.tif",
        "f02_t0001.tif", "f02_t0002.tif"]
    arguments = (folder / "arguments.txt").read_text().split()
    assert arguments == ["-p", "../parameters.txt", "-b", "../bf.txt",
                         "-f", "../fl.txt", "-o", "../out"]
    assert (folder / "log.txt").read_text().strip() == str(
        (folder / "images").resolve())


def test_the_names_can_be_traced_to_the_originals(tmp_path, small):
    program = fake_program(tmp_path, "exit 0")
    folder = run_position(small, 1, tmp_path / "results", cellid=program)
    table = pd.read_csv(folder / "images.csv")
    sources = dict(zip(table["name"], table["source"].map(
        lambda s: Path(s).name)))
    assert sources["f02_t0002.tif"] == "CFP_Position01_time02.tif"
    assert sources["bf_t0001.tif"] == "BF_Position01_time01.tif"
    for name in sources:
        linked = (folder / "images" / name).read_bytes()
        original = (small.folder / sources[name]).read_bytes()
        assert linked == original


def test_the_parameters_are_written(tmp_path, small):
    program = fake_program(tmp_path, "exit 0")
    exp = pycellid.Experiment.from_folder(
        small.folder, channels=["YFP"],
        parameters=cellid.Parameters(max_pixels_per_cell=3000))
    folder = run_position(exp, 1, tmp_path / "results", cellid=program)
    assert (folder / "parameters.txt").read_text() == \
        exp.parameters.to_text()


def test_a_nuclear_marker_is_the_third_list(tmp_path):
    images = copy_samples(tmp_path / "images", channels=("BF", "YFP", "RFP"))
    exp = pycellid.Experiment.from_folder(images, channels=["YFP"],
                                          nucleus_from="RFP")
    program = fake_program(tmp_path, 'echo "$@" > ../arguments.txt')
    folder = run_position(exp, 1, tmp_path / "results", cellid=program)
    assert (folder / "third.txt").read_text().splitlines() == [
        "nuc_t0001.tif", "nuc_t0002.tif"]
    assert (folder / "arguments.txt").read_text().split()[-2:] == [
        "-g", "../third.txt"]
    assert "third_image nuclear_label" in \
        (folder / "parameters.txt").read_text()


def test_cellid_gets_a_minimal_environment(tmp_path, small, monkeypatch):
    monkeypatch.setenv("SECRET_TOKEN", "x")
    program = fake_program(tmp_path, "env")
    folder = run_position(small, 1, tmp_path / "results", cellid=program)
    log = (folder / "log.txt").read_text()
    assert "SECRET_TOKEN" not in log
    assert "PATH=" in log


# -----------------------------------------------------------------------------
# Failures
# -----------------------------------------------------------------------------


def test_a_failure_explains_itself_in_original_names(tmp_path, small):
    program = fake_program(
        tmp_path, 'echo "Couldnt open file f02_t0002.tif."; exit 4')
    with pytest.raises(CellIDError) as failure:
        run_position(small, 1, tmp_path / "results", cellid=program)
    message = str(failure.value)
    assert "Cell-ID failed on Position 1 (exit code 4: an image could not " \
           "be opened)" in message
    assert "Couldnt open file CFP_Position01_time02.tif." in message
    assert "f02_t0002.tif" not in message


@pytest.mark.parametrize("code, meaning", [
    (2, "the parameters file is not valid"),
    (8, "an image list or a file name is beyond the limits of Cell-ID"),
    (9, "an internal error of Cell-ID"),
])
def test_new_exit_codes_are_explained(tmp_path, small, code, meaning):
    program = fake_program(tmp_path, f"exit {code}")
    with pytest.raises(CellIDError, match=rf"\(exit code {code}: {meaning}"):
        run_position(small, 1, tmp_path / "results", cellid=program)


def test_an_unknown_exit_code_is_reported(tmp_path, small):
    program = fake_program(tmp_path, "exit 5")
    with pytest.raises(CellIDError, match=r"\(exit code 5\)"):
        run_position(small, 1, tmp_path / "results", cellid=program)


def test_a_crash_is_reported(tmp_path, small):
    program = fake_program(tmp_path, "kill -SEGV $$")
    with pytest.raises(CellIDError, match=r"Cell-ID crashed \(signal 11\)"):
        run_position(small, 1, tmp_path / "results", cellid=program)


def test_a_run_that_takes_too_long_is_stopped(tmp_path, small):
    program = fake_program(tmp_path, "sleep 5")
    with pytest.raises(CellIDError, match="did not finish Position 1 "
                                          "within 0.5 s"):
        run_position(small, 1, tmp_path / "results", cellid=program,
                     timeout=0.5)


# -----------------------------------------------------------------------------
# The real program
# -----------------------------------------------------------------------------


@needs_cellid
def test_results_equal_a_run_with_the_original_names(tmp_path, small):
    """Generated names do not change what Cell-ID measures."""
    folder = run_position(small, 1, tmp_path / "results")
    by_hand = tmp_path / "by_hand"
    shutil.copytree(small.folder, by_hand)
    lines = [(f"BF_Position01_time{t:02d}.tif",
              f"{c}_Position01_time{t:02d}.tif")
             for t in (1, 2) for c in ("YFP", "CFP")]
    (by_hand / "bf.txt").write_text("".join(b + "\n" for b, _ in lines))
    (by_hand / "fl.txt").write_text("".join(f + "\n" for _, f in lines))
    shutil.copy(folder / "parameters.txt", by_hand)
    subprocess.run([str(real_program()), "-p", "parameters.txt", "-b",
                    "bf.txt", "-f", "fl.txt", "-o", "out"], cwd=by_hand,
                   capture_output=True, check=True)
    ours = pd.read_csv(folder / "out_all", sep="\t")
    theirs = pd.read_csv(by_hand / "out_all", sep="\t")
    assert len(ours) > 1000
    assert ours.columns.equals(theirs.columns)
    assert np.array_equal(ours.values, theirs.values)


@needs_cellid
def test_each_channel_keeps_its_own_flag(tmp_path, small):
    folder = run_position(small, 1, tmp_path / "results")
    mapping = pd.read_csv(folder / "out_bf_fl_mapping", sep="\t")
    assert mapping["fluor"].tolist() == [
        "f01_t0001.tif", "f02_t0001.tif", "f01_t0002.tif", "f02_t0002.tif"]
    assert mapping["flag"].tolist() == [0, 1, 0, 1]
    assert mapping["t.frame"].tolist() == [0, 0, 1, 1]


@needs_cellid
def test_the_original_images_are_left_alone(tmp_path, small):
    before = sorted(p.name for p in small.folder.iterdir())
    folder = run_position(small, 1, tmp_path / "results")
    assert sorted(p.name for p in small.folder.iterdir()) == before
    annotated = sorted(p.name for p in (folder / "images").glob("*.out.tif"))
    assert annotated[:2] == ["bf_t0001.tif.out.tif", "bf_t0002.tif.out.tif"]


@needs_cellid
def test_a_nuclear_marker_reaches_cellid(tmp_path):
    images = copy_samples(tmp_path / "images", times=(1,),
                          channels=("BF", "YFP", "RFP"))
    exp = pycellid.Experiment.from_folder(images, channels=["YFP"],
                                          nucleus_from="RFP")
    folder = run_position(exp, 1, tmp_path / "results")
    assert "Third image will be used to label nucleus." in \
        (folder / "log.txt").read_text()


@pytest.mark.parametrize("broken", [("link",), ("link", "symlink")])
def test_images_are_linked_or_copied(tmp_path, small, monkeypatch, broken):
    """Hard links fail across drives and symbolic links may need
    privileges: the image is then linked another way or copied."""
    def refuse(*arguments):
        raise OSError("not here")

    for name in broken:
        monkeypatch.setattr(cellid.os, name, refuse)
    program = fake_program(tmp_path, "exit 0")
    folder = run_position(small, 1, tmp_path / "results", cellid=program)
    linked = folder / "images" / "f01_t0001.tif"
    assert linked.read_bytes() == (
        small.folder / "YFP_Position01_time01.tif").read_bytes()
    assert linked.is_symlink() == (broken == ("link",))
