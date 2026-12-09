![logo](https://raw.githubusercontent.com/pyCellID/pyCellID/main/docs/logo/PycellID_logo.jpg)

# PyCellID

[![Build status](https://github.com/pyCellID/pyCellID/actions/workflows/CI.yml/badge.svg?branch=main)](https://github.com/pyCellID/pyCellID/actions/workflows/CI.yml)
[![PyPI](https://img.shields.io/pypi/v/pycellid)](https://pypi.org/project/pycellid/)
[![codecov](https://codecov.io/gh/pyCellID/pyCellID/branch/main/graph/badge.svg?token=SXFRA6KCLV)](https://codecov.io/gh/pyCellID/pyCellID)
[![Documentation Status](https://readthedocs.org/projects/pycellid/badge/?version=latest)](https://pycellid.readthedocs.io/en/latest/?badge=latest)
[![issues](https://img.shields.io/github/issues/pyCellID/pyCellID)](https://img.shields.io/github/issues/pyCellID/pyCellID)
[![license](https://img.shields.io/github/license/pyCellID/pyCellID)](https://github.com/pyCellID/pyCellID/blob/main/LICENSE)
[![forks](https://img.shields.io/github/forks/pyCellID/pyCellID)](https://github.com/pyCellID/pyCellID/)
[![stars](https://img.shields.io/github/stars/pyCellID/pyCellID)](https://github.com/pyCellID/pyCellID/)

Functions to analyze Cell-ID single-cell cytometry data using python language.

## Motivation

Microscopy-based cytometry provides a powerful means to study cells with high throughput. Single cell measurements can reveal information hidden in the population. Some commercial software packages, as well as some open source projects, provide tools for working with microscopy images. However, either they do not fit the problem posed by cell-to-cell analysis, or they do not deliver a complete pipeline. 

Here, we present a set of tools that facilitate inspection and analysis of fluorescence microscopy images based on their segmentation data. 

Since version 0.3.0, pyCellID also segments the images: it finds and checks them, runs [Cell-ID](https://cellid.readthedocs.io) on every position and reads the measurements into a table, from the microscope folder to the analysis in a single call:

```python
import pycellid

data = pycellid.segment("experiment/", channels=["YFP", "CFP"])
```

Cell-ID 1.5.0 is installed apart ([how to build it](https://cellid.readthedocs.io/en/latest/user/tutorial.html)); reading tables that Cell-ID or rcell2 already wrote does not need it.

Since version 0.4.0, the table can be cleaned with polygons drawn on plots of two measurements, while looking at the cells inside them. The filters are saved and applied again, to this experiment or to others:

```python
from pycellid.filters import explore

filters = explore(data, x="a_tot", y="fft_stat")   # opens a window
cells = data[filters.apply(data)]
filters.save("filters.json")
```

## Requirements

Python 3.11+

## Dependencies

- [attrs(>=22.2)](https://www.attrs.org/en/stable/) for building the backend.
- [matplotlib(>=3.7)](https://matplotlib.org/) for plots management
- [pandas(>=2.0)](https://pandas.pydata.org/) for panel and dashboard management.
- [numpy(>=1.24)](https://numpy.org/) for numerical management.
- [pillow(>=9.1)](https://python-pillow.org/) for reading the images.

To segment images, the program `cell` of [Cell-ID](https://cellid.readthedocs.io) 1.5.0, found in the `PATH` or through the environment variable `CELLID_BIN`.

## Installation


PyCellID can be installed using ``pip`` from [PyPI](http://pypi.python.org/pypi/pycellid). Using [virtualenv](http://www.virtualenv.org/en/latest/) is recommended -- for no specific reason other than it being good practice. Installing is simple:

```cmd
    $> pip install pycellid
```
   

For development, clone the [official github repository](https://github.com/pyCellID/pyCellID) instead and use:

```
    $ git clone git@github.com:pyCellID/pyCellID.git
    $ cd pyCellID
    $ python3 -m venv venv
    $ source venv/bin/activate
    $ pip install --upgrade pip
    $ pip install -e . --group dev
```

Run the tests with pytest:

```
    $ pytest -v tests/
```

Or run the full checks with tox:

```
    $ tox -r
```

## Contact

You can contact us via [email](mailto:clemente.jac@gmail.com).

## Issues

Please submit bug reports, suggestions for improvements and patches via
the [issue tracker](https://github.com/pyCellID/pyCellID/issues).

## Links

- [Documentation](https://pycellid.readthedocs.io)
- [Tutorial: from images to a table](https://pycellid.readthedocs.io/en/latest/notes/segment.html)
- [Tutorial: from a table to the cells to study](https://pycellid.readthedocs.io/en/latest/notes/filters.html)
- [Example Application](https://github.com/pyCellID/pyCellID/blob/main/docs/source/notes/example.ipynb)
- [PyPI Releases](https://pypi.org/project/PyCellID/)
- [Changelog](https://github.com/pyCellID/pyCellID/blob/main/CHANGELOG.rst)


## Credits

Images are segmented with the open source software Cell-ID, whose code and documentation are maintained at [pyCellID/cellid](https://github.com/pyCellID/cellid) ([documentation](https://cellid.readthedocs.io)).

The cellID developers ([1](https://www.nature.com/articles/nmeth1008))([2](http://dx.doi.org/10.1002/0471142727.mb1418s100)).

Original source can be found at sourceforge ([link](https://sourceforge.net/projects/cell-id/)) and in the original publication ([link](https://www.nature.com/articles/nmeth1008#supplementary-information)).

You can also visit the official repository [ACL's Yeast Systems Biology Lab](https://github.com/darksideoftheshmoo/cellID-linux) 
for further details.

We have got inspiration from [rcell and rcell2](https://github.com/darksideoftheshmoo/rcell2).


## License

This project is licensed under the MIT License (see the
[LICENSE](https://github.com/pyCellID/pyCellID/blob/main/LICENSE) file for details).
