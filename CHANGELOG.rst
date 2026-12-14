PyCellID Changelog
===================


Version 0.5.1
-------------

pyCellID works with Cell-ID 1.5.1, which fixes crashes and silent errors of
Cell-ID 1.5.0 without changing its results. pyCellID 0.5.0 refused it.

- pyCellID accepts any Cell-ID 1.5.x: the patch releases of Cell-ID do not
  change its results. Before, it accepted only 1.5.0, and refused 1.5.1.
- Failures of Cell-ID 1.5.1 are explained: exit code 2 (the parameters file
  is not valid), 8 (an image list or a file name beyond the limits of
  Cell-ID) and 9 (an internal error of Cell-ID). Code 7 also covers the
  parameters file.
- The CI builds Cell-ID 1.5.1.

Version 0.5.0
-------------

``CellData`` behaves more like the pandas table it holds, and keeps the path
to the images wherever a selection of cells is made. One change can affect
existing code: a single column, ``data["a_tot"]``, is now a pandas
``Series`` (as ``data.a_tot`` already was), not a ``CellData``.

- ``CellData`` indexing returns a ``CellData`` only for tables:
  ``data[keep]`` and ``data[["a_tot", "perim"]]`` keep the path to the
  images, while a single column, ``data["a_tot"]``, is a pandas ``Series``,
  as ``data.a_tot`` already was. Before, a column was a ``CellData`` that
  could not be used in arithmetic or plots.
- ``data != value`` returns the element-wise comparison, like the other
  comparisons; it raised ``ValueError``.
- A ``CellData`` can be copied and pickled; it recursed without end.
- ``CellData.loc`` and ``CellData.iloc`` select as in pandas and keep the
  path to the images: rows of cells come back as a ``CellData``, a column or
  a single value as pandas gives it. Before, they returned a plain
  ``DataFrame``.
- ``CellData.pipe`` applies any function of pandas, or one's own, to the
  table and returns a ``CellData`` with the same path to the images when
  the result is a table: ``data.pipe(pd.DataFrame.query, "a_tot > 200")``.
  ``CellData.path`` is the folder of the images, so a table of one's own
  becomes a ``CellData`` again with ``CellData(path=data.path, df=table)``.
- ``CellData.dropna`` keeps the path to the images:
  ``data.dropna(subset=["fft_stat"])``.
- README: the *issues* badge links to the issues of the project.


Version 0.4.0
-------------

Cleaning the table: pyCellID now chooses the cells to study with polygons
drawn on plots of two measurements, as the ``shinyCell`` app of rcell2 does.
The filters are data: they are applied to a table without changing it,
saved in a small JSON file and applied again to other experiments.
``explore`` opens a window to draw them while looking at the cells.

- Design document for filtering cells with polygons
  (``docs/source/design/filters.rst``).
- ``pycellid.filters``: ``PolygonFilter``, a polygon on the plot of two
  columns that keeps or discards the cells inside it, and ``Filters``, a set
  of them with the priority that composes them (the two modes of rcell2).
  ``Filters.apply`` returns a boolean ``Series`` and leaves the table
  unchanged; ``save`` and ``load`` write and read the polygons and the
  priority in a small JSON file. Missing values in the columns of a polygon
  are an error: the user decides what to do with them.
- ``Filters.plot`` draws the cells and the polygons, one plot per pair of
  columns, with the cells kept and discarded in two colours.
- Tutorial *From a table to the cells to study* (``notes/filters.ipynb``):
  looking at the measurements and at the cells, drawing filters on
  measurements of one's own, the priority, saving the filters and missing
  values.
- ``pycellid.filters.explore``: a matplotlib window to look at the cells and
  draw filters. On the left, the cells on the plot of two columns, coloured
  as kept or discarded; on the right, a sample of the cells inside the
  polygon being drawn, from the annotated images. Buttons add the polygon as
  an exclude or include filter, take another sample, hide the discarded
  cells and change the priority. It waits until the window is closed and
  returns the filters. No new dependency; in Jupyter it needs
  ``%matplotlib tk`` (or ``qt``).
- Controls in the window of ``explore``: the columns of the axes (``x``,
  ``y`` and the measurements of shape, or the ones given with ``columns=``),
  how many cells are shown, the channel of the images and their levels of
  grey (brightness and contrast). Filters on several pairs of columns can
  be drawn before closing the window.


Version 0.3.0
-------------

Segmentation from Python: pyCellID now finds and checks the images of an
experiment, runs Cell-ID 1.5.0 on them and reads the results into a
``CellData`` (``pycellid.segment``). Cell-ID is installed apart; reading
existing tables with ``CellData.from_csv`` does not need it.

- Design document for running a segmentation from Python
  (``docs/source/design/segment.rst``).
- ``pycellid.cellid.Parameters``: validated parameters of a Cell-ID run,
  with the values of rcell2 by default, any parameter by name,
  ``from_file`` to read a ``parameters.txt`` and ``to_text``/``to_file``
  to write it. Names, values and combinations that Cell-ID would accept
  silently are errors.
- ``pycellid.Experiment.from_folder``: finds the images of an experiment by
  a pattern of their names (``{channel}_Position{position}_time{time}.tif``
  by default) and checks them before running: every channel at every
  position and time point, every image readable, the same size within a
  position. ``summary()`` prints what will be processed and what is wrong.
- ``pillow`` is now an explicit dependency (it was already required by
  matplotlib).
- ``pycellid.cellid.find_program`` finds Cell-ID (argument, ``CELLID_BIN``
  or ``PATH``) and checks that it is version 1.5.0;
  ``pycellid.cellid.run_position`` runs it on one position of an
  ``Experiment``, as a separate process without a shell, on images linked
  with generated names, and writes the tables, the lists, the parameters
  and the log to ``output/PositionNN``. Failures are explained in the names
  of the original files.
- The CI builds Cell-ID from the ``v1.5.0`` tag of ``pyCellID/cellid`` to
  run the tests that need it; elsewhere they are skipped unless
  ``CELLID_BIN`` or ``PATH`` finds the program.
- ``Experiment.run`` and ``pycellid.segment``: segment every position (one
  at a time, or several with ``workers``) and return a ``CellData`` with
  the channels named as in ``channels`` and without the rows of recombined
  buds. ``pycellid.cellid.read_results`` reads a saved run again; the
  annotated images are linked in ``output/annotated`` with the names the
  plots look for.
- Tutorial *From images to a table*: the sample images segmented and
  measured from Python, executed with Cell-ID 1.5.0. The installation page
  says how to get Cell-ID.


Version (0.2.0)
------------------

- Packaging configuration moved to ``pyproject.toml`` (PEP 621);
  ``setup.py`` and ``requirements/`` removed. Development dependencies
  are now dependency groups (PEP 735): ``pip install -e . --group dev``.
- Supported Python versions: 3.11 to 3.15 (3.8, 3.9 and 3.10 dropped).
- Minimum dependencies: attrs 22.2, matplotlib 3.7, numpy 1.24, pandas 2.0.
- CI rewritten: Python 3.11 to 3.15 matrix without fail-fast, weekly
  scheduled run and manual trigger; style, manifest, coverage and docs
  checked in a separate job. Read the Docs moved to Ubuntu 24.04 and
  Python 3.12 with unpinned documentation dependencies.
- Releases are published to PyPI by GitHub Actions with Trusted
  Publishing (no API tokens); manual runs publish to TestPyPI.
- ``make_df``: avoid ``inplace=True`` in ``set_index`` (deprecated in
  pandas 3.1, to be removed in pandas 4).

Version 0.1.1
-------------

- Fix ``read_df`` with pandas >= 2.0: column-name normalization replaced
  every character with ``_`` (regex ``"."`` matched any character).
- Fix spurious ``ChainedAssignmentError`` warning in ``CellData.__setitem__``
  under pandas copy-on-write.
- Add regression test for column-name normalization.
