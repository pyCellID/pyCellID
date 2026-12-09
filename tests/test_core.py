import copy
import os
import pickle
import random
import re

import matplotlib

import numpy as np
from numpy.testing import assert_allclose

import pandas as pd

from pycellid.core import CellData, CellsPloter

import pytest as pt


ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
base = os.path.dirname(ROOT_DIR)
file_path = os.path.join(base, "samples_cellid")


@pt.mark.xfail(raises=FileNotFoundError)
def test__check_path(invalid_pos_fail, create_test_object_minimum):
    valid_df = create_test_object_minimum
    CellData(path=invalid_pos_fail, df=valid_df)


def test_from_csv():
    synthetic_path_file = os.path.join(base, "tests", "pydata", "test")
    synthetic = CellData.from_csv(
        path=synthetic_path_file,
    )

    ch_crtl = [
        "f_tot_yfp",
        "f_tot_cfp",
        "f_tot_tfp",
        "f_local_bg_yfp",
        "f_local_bg_cfp",
        "f_local_bg_tfp",
        "f_nucl_yfp",
        "f_nucl_cfp",
        "f_nucl_tfp",
    ]

    ucid_crtl = {
        1100000000001,
        1100000000002,
        2200000000001,
        2200000000002,
        3300000000001,
        3300000000002,
    }

    ch_var = []

    for name in synthetic.columns:
        assert "." not in name
        assert " " not in name[0]
        assert " " not in name[-1]
        if name.startswith("f_"):
            ch_var.append(name)

    assert ch_var == ch_crtl
    assert set(synthetic["pos"]) == {11, 22, 33}
    assert set(synthetic["ucid"]) == ucid_crtl


def test_get_dataframe():
    df = CellData.from_csv(file_path)
    df_test = df.get_dataframe()
    assert isinstance(df_test, pd.DataFrame)


def test_repr(create_test_object_minimum):
    num = re.compile(r"-?\d+\.?\d*")
    df_repr = repr(create_test_object_minimum)
    parts = df_repr.split("\n")
    expected = [
        "   pos  t_frame  cellID  f_local2_bg_rfp  f_local2_bg_tfp",
        "0    1        0       0         241.2194         12523.05",
        "1    1        1       0         240.1235         12138.30",
        "2    1        2       0         242.0784         11993.09",
    ]
    assert len(parts) == len(expected)

    for i, val in enumerate(parts[1:]):
        n_parts = np.array([n for n in num.findall(val)][1:], dtype=float)
        n_spect = np.array(
            [n for n in num.findall(expected[i + 1])][1:], dtype=float
        )

        assert_allclose(n_parts, n_spect, rtol=1e-3, verbose=True)


def test_repr_html(create_test_object_minimum):
    num_rex = re.compile(r"\\-?\d+\.?\d*")
    idx_html_rex = re.compile(r"<th>\d+</th>")

    expected = (
        '<div class="PyCellID.core.CellData" id=140120093808240>'
        '<div class="PyCellID.core.CellData" id=140121229801216><div>\n'
        "<style scoped>\n"
        "    .dataframe tbody tr th:only-of-type {\n"
        "        vertical-align: middle;\n"
        "    }\n\n"
        ""
        "    .dataframe tbody tr th {\n"
        "        vertical-align: top;\n"
        "    }\n\n"
        ""
        "    .dataframe thead th {\n"
        "        text-align: right;\n"
        "    }\n"
        "</style>\n"
        '<table border="1" class="dataframe">\n'
        "  <thead>\n"
        '    <tr style="text-align: right;">\n'
        "      <th></th>\n"
        "      <th>pos</th>\n"
        "      <th>t_frame</th>\n"
        "      <th>cellID</th>\n"
        "      <th>f_local2_bg_rfp</th>\n"
        "      <th>f_local2_bg_tfp</th>\n"
        "    </tr>\n"
        "  </thead>\n"
        "  <tbody>\n"
        "    <tr>\n"
        "      <th>0</th>\n"
        "      <td>1</td>\n"
        "      <td>0</td>\n"
        "      <td>0</td>\n"
        "      <td>241.2194</td>\n"
        "      <td>12523.05</td>\n"
        "    </tr>\n"
        "    <tr>\n"
        "      <th>1</th>\n"
        "      <td>1</td>\n"
        "      <td>1</td>\n"
        "      <td>0</td>\n"
        "      <td>240.1235</td>\n"
        "      <td>12138.30</td>\n"
        "    </tr>\n"
        "    <tr>\n"
        "      <th>2</th>\n"
        "      <td>1</td>\n"
        "      <td>2</td>\n"
        "      <td>0</td>\n"
        "      <td>242.0784</td>\n"
        "      <td>11993.09</td>\n"
        "    </tr>\n"
        "  </tbody>\n"
        "</table>\n"
        "</div>PyCellID.core.CellData - 3 rows x 5 columns"
        "</div>PyCellID.core.CellData - 3 rows x 5 columns</div>"
    )

    repr_test = create_test_object_minimum._repr_html_()

    parts = idx_html_rex.split(repr_test)
    spect_part = idx_html_rex.split(expected)

    head = num_rex.split(parts[0])[0].split(" ")
    headers = [
        "<th>pos</th>\n",
        "<th>t_frame</th>\n",
        "<th>cellID</th>\n",
        "<th>f_local2_bg_rfp</th>\n",
        "<th>f_local2_bg_tfp</th>\n",
    ]

    assert len(parts) == len(spect_part)

    for h in headers:
        assert h in head

    for i, body in enumerate(parts[1:2]):
        test = num_rex.split(body)[0].split(" ")[1:]
        spect_repr = num_rex.split(spect_part[i + 1])[0].split(" ")[1:]
        assert set(test) == set(spect_repr)


def test_celldata_slicing():
    df = CellData.from_csv(file_path)
    cols = list(df.columns)
    df_test = df[random.choice(cols)]
    assert isinstance(df_test, pd.Series)


@pt.fixture
def small(tmp_path):
    table = pd.DataFrame({"a_tot": [100.0, 400.0, 900.0], "perim": [3, 4, 5]})
    return CellData(path=str(tmp_path), df=table)


def test_celldata_column_is_a_series(small):
    column = small["a_tot"]
    assert isinstance(column, pd.Series)
    assert (column * 2).tolist() == [200.0, 800.0, 1800.0]
    pd.testing.assert_series_equal(column, small.a_tot)


def test_celldata_tables_keep_the_path(small):
    for selected in (small[["a_tot", "perim"]], small[small.a_tot > 200],
                     small[small["a_tot"] > 200]):
        assert isinstance(selected, CellData)
        assert selected.path == small.path
    assert len(small[small["a_tot"] > 200]) == 2


def test_celldata_not_equal(small):
    expected = pd.DataFrame({"a_tot": [True, False, True],
                             "perim": [True, True, True]})
    pd.testing.assert_frame_equal(small != 400.0, expected)


def test_celldata_copy_and_pickle(small):
    for again in (copy.copy(small), copy.deepcopy(small),
                  pickle.loads(pickle.dumps(small))):
        pd.testing.assert_frame_equal(again.get_dataframe(),
                                      small.get_dataframe())
        assert again.path == small.path


def test_celldata_private_names_are_not_looked_up_in_the_table(small):
    with pt.raises(AttributeError):
        small._not_an_attribute
    assert small.head(1).a_tot.tolist() == [100.0]


def test_cellsploter_cells_image():
    df = CellData.from_csv(file_path)
    pp = CellsPloter(df)
    pp_ax = pp.cells_image()
    assertiony = isinstance(pp_ax.get_yaxis(), matplotlib.axis.YAxis)
    assertionx = isinstance(pp_ax.get_xaxis(), matplotlib.axis.XAxis)
    assert assertiony & assertionx


def test_cellsploter_cimage():
    df = CellData.from_csv(file_path)
    pp = CellsPloter(df)
    channel = random.choice(["BF", "CFP", "RFP", "YFP"])
    ucids = list(df["ucid"])
    ucid = random.choice(ucids)
    t_frames = list(df[df["ucid"] == ucid]["t_frame"])
    t_frame = random.choice(t_frames)
    dict_cimage = {
        "channel": channel,
        "ucid": ucid,
        "t_frame": t_frame,
    }
    pp_ax = pp.cimage(dict_cimage)
    assertiony = isinstance(pp_ax.get_yaxis(), matplotlib.axis.YAxis)
    assertionx = isinstance(pp_ax.get_xaxis(), matplotlib.axis.XAxis)
    assert assertiony & assertionx


def test_cellsploter_cimage_2(valid_picture):
    df = CellData.from_csv(file_path)
    pp = CellsPloter(df)
    pp_ax = pp.cimage(valid_picture)
    assertiony = isinstance(pp_ax.get_yaxis(), matplotlib.axis.YAxis)
    assertionx = isinstance(pp_ax.get_xaxis(), matplotlib.axis.XAxis)
    assert assertiony & assertionx


def test_cellsploter_cimage_warning():
    message = "not match ucid and t_frame. See picture!"
    with pt.warns(UserWarning, match=message):
        df = CellData.from_csv(file_path)
        pp = CellsPloter(df)

        ucids = df["ucid"].unique()
        ucid = random.choice(ucids)

        channel = random.choice(["BF", "CFP", "RFP", "YFP"])

        tframe_complete = set(range(13))
        tframe_sample = set(df[df["ucid"] == ucid]["t_frame"].unique())

        empty_tframe = tframe_complete - tframe_sample
        while not empty_tframe:
            ucid = random.choice(ucids)
            tframe_sample = set(df[df["ucid"] == ucid]["t_frame"].unique())
            empty_tframe = tframe_complete - tframe_sample
        t_frame = random.choice(list(empty_tframe))

        dict_cimage = {
            "channel": channel,
            "ucid": ucid,
            "t_frame": t_frame,
        }
        pp_ax = pp.cimage(dict_cimage)
        pp_ax


def test_cellploter_call():
    df = CellData.from_csv(file_path)
    pp = CellsPloter(df)
    pp_ax = pp()
    assertiony = isinstance(pp_ax.get_yaxis(), matplotlib.axis.YAxis)
    assertionx = isinstance(pp_ax.get_xaxis(), matplotlib.axis.XAxis)
    assert assertiony & assertionx


def test_cellploter_call_fail():
    df = CellData.from_csv(file_path)
    with pt.raises(AttributeError):
        df.plot(kind="_cimage")


def test_celldata_gt(create_test_object_minimum):
    assertion = (create_test_object_minimum > -1).all(axis=None)
    assert assertion


def test_celldata_ge(create_test_object_minimum):
    assertion = (create_test_object_minimum >= -1).all(axis=None)
    assert assertion


def test_celldata_lt(create_test_object_minimum):
    assertion = (create_test_object_minimum < 1e15).all(axis=None)
    assert assertion


def test_celldata_le(create_test_object_minimum):
    assertion = (create_test_object_minimum <= 1e15).all(axis=None)
    assert assertion


def test_check_path(fake_filepath):
    with pt.raises(FileNotFoundError):
        file = os.path.join(base, "samples_cellid", "pydata", "df.csv")
        df = pd.read_csv(file)
        cell_test = CellData(path=fake_filepath, df=df)
        cell_test.plot()


def test_call_plot(fake_filepath):
    df = CellData.from_csv(file_path)
    df_ax = df.plot()
    assertiony = isinstance(df_ax.get_yaxis(), matplotlib.axis.YAxis)
    assertionx = isinstance(df_ax.get_xaxis(), matplotlib.axis.XAxis)
    assert assertiony & assertionx


def test_invalid_plot_method(create_test_object_minimum):
    with pt.raises(AttributeError):
        pp = CellsPloter(create_test_object_minimum)
        pp("something")


def test_not_callable(create_test_object_minimum):
    with pt.raises(AttributeError):
        pp = CellsPloter(create_test_object_minimum)
        pp(create_test_object_minimum)


def test___ne__(create_test_object_minimum):
    df = create_test_object_minimum
    col = list(df[df.t_frame.__ne__(1)]["t_frame"])
    assert col == [0, 2]


def test___setitem__(create_test_object_minimum):
    df = create_test_object_minimum
    df["test"] = [1, 2.0, "3_test"]
    col = list(df.test)
    assert col == [1, 2.0, "3_test"]


def test_repr_html_2(create_test_object_minimum):
    num_rex = re.compile(r"\\-?\d+\.?\d*")
    idx_html_rex = re.compile(r"<th>\d+</th>")

    expected = (
        '<div class="PyCellID.core.CellData" id=140120093808240>'
        '<div class="PyCellID.core.CellData" id=140121229801216><div>\n'
        "<style scoped>\n"
        "    .dataframe tbody tr th:only-of-type {\n"
        "        vertical-align: middle;\n"
        "    }\n\n"
        ""
        "    .dataframe tbody tr th {\n"
        "        vertical-align: top;\n"
        "    }\n\n"
        ""
        "    .dataframe thead th {\n"
        "        text-align: right;\n"
        "    }\n"
        "</style>\n"
        '<table border="1" class="dataframe">\n'
        "  <thead>\n"
        '    <tr style="text-align: right;">\n'
        "      <th></th>\n"
        "      <th>pos</th>\n"
        "      <th>t_frame</th>\n"
        "      <th>cellID</th>\n"
        "      <th>f_local2_bg_rfp</th>\n"
        "      <th>f_local2_bg_tfp</th>\n"
        "    </tr>\n"
        "  </thead>\n"
        "  <tbody>\n"
        "    <tr>\n"
        "      <th>0</th>\n"
        "      <td>1</td>\n"
        "      <td>0</td>\n"
        "      <td>0</td>\n"
        "      <td>241.2194</td>\n"
        "      <td>12523.05</td>\n"
        "    </tr>\n"
        "    <tr>\n"
        "      <th>1</th>\n"
        "      <td>1</td>\n"
        "      <td>1</td>\n"
        "      <td>0</td>\n"
        "      <td>240.1235</td>\n"
        "      <td>12138.30</td>\n"
        "    </tr>\n"
        "    <tr>\n"
        "      <th>2</th>\n"
        "      <td>1</td>\n"
        "      <td>2</td>\n"
        "      <td>0</td>\n"
        "      <td>242.0784</td>\n"
        "      <td>11993.09</td>\n"
        "    </tr>\n"
        "  </tbody>\n"
        "</table>\n"
        "</div>PyCellID.core.CellData - 3 rows x 5 columns"
        "</div>PyCellID.core.CellData - 3 rows x 5 columns</div>"
    )
    obj_test = create_test_object_minimum
    repr_test = obj_test._df._repr_html_()

    parts = idx_html_rex.split(repr_test)
    spect_part = idx_html_rex.split(expected)

    head = num_rex.split(parts[0])[0].split(" ")
    headers = [
        "<th>pos</th>\n",
        "<th>t_frame</th>\n",
        "<th>cellID</th>\n",
        "<th>f_local2_bg_rfp</th>\n",
        "<th>f_local2_bg_tfp</th>\n",
    ]

    assert len(parts) == len(spect_part)

    for h in headers:
        assert h in head

    for i, body in enumerate(parts[1:2]):
        test = num_rex.split(body)[0].split(" ")[1:]
        spect_repr = num_rex.split(spect_part[i + 1])[0].split(" ")[1:]
        assert set(test) == set(spect_repr)


def test_celldata_loc_and_iloc_keep_the_path(small):
    for selected in (small.loc[small.a_tot > 200], small.loc[[0, 2]],
                     small.loc[small.a_tot > 200, ["a_tot"]],
                     small.iloc[:2], small.iloc[[0, 2], :]):
        assert isinstance(selected, CellData)
        assert selected.path == small.path
    assert small.loc[small.a_tot > 200].a_tot.tolist() == [400.0, 900.0]
    assert small.iloc[:2].a_tot.tolist() == [100.0, 400.0]


def test_celldata_loc_and_iloc_columns_and_values(small):
    assert isinstance(small.loc[:, "a_tot"], pd.Series)
    assert isinstance(small.iloc[:, 0], pd.Series)
    assert small.loc[1, "a_tot"] == 400.0
    assert small.iloc[2, 1] == 5


def test_celldata_loc_and_iloc_assign(small):
    small.loc[small.a_tot > 200, "perim"] = 0
    small.iloc[0, 0] = 1.0
    assert small.perim.tolist() == [3, 0, 0]
    assert small.a_tot.tolist() == [1.0, 400.0, 900.0]


def test_celldata_path(small, tmp_path):
    assert small.path == str(tmp_path)
    again = CellData(path=small.path, df=small.get_dataframe().head(1))
    assert len(again) == 1


def test_celldata_pipe(small):
    cells = small.pipe(lambda df: df[df.a_tot > 200])
    assert isinstance(cells, CellData)
    assert cells.path == small.path
    assert len(cells) == 2

    cells = small.pipe(pd.DataFrame.query, "a_tot > 500")
    assert isinstance(cells, CellData)
    assert cells.a_tot.tolist() == [900.0]

    def double(df, column, factor=2):
        return df[column] * factor

    result = small.pipe(double, "perim", factor=10)
    assert isinstance(result, pd.Series)
    assert result.tolist() == [30, 40, 50]
    assert small.pipe(len) == 3


def test_celldata_dropna(small):
    small["fft_stat"] = [0.1, np.nan, 0.3]
    cells = small.dropna(subset=["fft_stat"])
    assert isinstance(cells, CellData)
    assert cells.path == small.path
    assert cells.a_tot.tolist() == [100.0, 900.0]
    assert len(small) == 3

    assert small.dropna(subset=["fft_stat"], inplace=True) is None
    assert len(small) == 2
