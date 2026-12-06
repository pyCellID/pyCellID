Design: running a segmentation from Python (``segment``)
========================================================

:Status: Proposal, to be implemented in pyCellID 0.3.0. Steps 1
         (``pycellid.cellid.Parameters``), 2 (``Experiment.from_folder``),
         3 (``pycellid.cellid.run_position``) and 4 (``Experiment.run``,
         ``pycellid.segment``) are implemented.
:Scope: Phase 2 of the project: from a folder of microscope images to a
        ``CellData`` table, without leaving Python.

Today pyCellID starts where Cell-ID ends: it reads the ``out_all`` tables of
an experiment that was already segmented (``CellData.from_csv``). This
document designs the step before: running the segmentation. The behaviour of
Cell-ID that it relies on (bugs ``B``, characterized behaviour ``C``,
parameters ``P``) is documented in the `behaviour catalogue of cellid
<https://cellid.readthedocs.io/en/latest/developer/behavior.html>`_.


Users and their starting point
------------------------------

A biologist or a student with **a folder of images as the microscope wrote
them** (for example ``BF_Position01_time01.tif``, ``YFP_Position01_time01.tif``)
who wants single-cell measurements. They should not need to know about image
lists, ``parameters.txt`` or exit codes.


Three levels of use
-------------------

**1. One call.**

.. code-block:: python

    import pycellid

    data = pycellid.segment("experiment/", engine="cellid",
                            channels=["YFP", "CFP"])
    data.get_dataframe()

**2. Review before running.** This is the central level: it is where the
pitfalls found by the tests of cellid are caught.

.. code-block:: python

    exp = pycellid.Experiment.from_folder("experiment/", engine="cellid",
                                          segment_with="BF", channels=["YFP", "CFP"])
    exp.summary()

.. code-block:: text

    3 positions, 5 time points, 2 fluorescence channels (YFP, CFP)
    Cells found in BF
    Images to process: 30 fluorescence images · engine cellid
    Parameters: Parameters()

    ! Position 3, time 5: CFP image missing
    ? images of other channels are not used: RFP

    data = exp.run(output="results/")

**3. Full control:** explicit parameters, a nuclear marker as third image,
output folder, positions in parallel.

.. code-block:: python

    from pycellid.cellid import Parameters

    params = Parameters(max_pixels_per_cell=8000)
    exp = pycellid.Experiment.from_folder(
        "experiment/", engine="cellid", segment_with="BF",
        channels=["YFP", "RFP"], nucleus_from="CFP", parameters=params)
    data = exp.run(output="results/", workers=4)

``segment(...)`` is ``Experiment.from_folder(...).run(...)``: it stops with an
error where ``summary()`` would show one.


Interface
---------

Engines
~~~~~~~

``engine`` chooses the segmenter, as ``engine`` does in
``pandas.read_csv``. The first engine is ``"cellid"``; others can be added
later without changing ``segment()``.

* **The contract is what an engine returns**: a ``CellData`` with a common
  core of columns (cell identifier, position, time point, channel, cell
  position, area and total fluorescence), plus the columns specific to the
  engine. The exact core list is fixed when ``segment()`` is implemented.
* **Parameters belong to each engine**: those of Cell-ID live in
  ``pycellid.cellid.Parameters``.
* A future engine may only draw the contours and let Cell-ID measure and track
  the cells (improvement M23 of the catalogue).

Parameters of Cell-ID
~~~~~~~~~~~~~~~~~~~~~

``Parameters`` is an immutable object holding **validated values**; it is
not a file. pyCellID writes ``parameters.txt`` itself, in its working folder,
when it runs Cell-ID. When no parameters are given, ``segment()`` uses
``Parameters()``.

.. code-block:: python

    from pycellid.cellid import Parameters

    Parameters()                                   # the values of rcell2
    Parameters(max_pixels_per_cell=8000)           # any parameter by name
    Parameters.from_file("parameters.txt")         # a file of rcell2, checked
    params.replace(background_reject_factor=0.9)   # a modified copy
    params.to_text()                               # the file that will be written

* **The starting point is the values of rcell2**, also used by the tests and
  the tutorial of cellid. There are no presets: a named preset would suggest
  values validated for a kind of image, and we have no such validation yet.
  The documentation says that the size limits are in pixels and must follow
  the magnification (P08).
* **Every basic parameter and nucleus radius is always written.** Cell-ID's
  own defaults are never used: they differ from rcell2's, and its default
  ``background_reject_factor`` of 3.0 finds almost no cells (B04, P03, P10).
  Switches are written only when on, optional values only when set.
* **Any parameter of Cell-ID can be given by name**, and each value is
  converted and validated: whole numbers as plain decimals (B21), readable
  numbers within their range (B22), words from their list (B23, P14), the
  recombination criteria as ``(flag, cut)`` pairs (P18). An unknown name is
  an error with a suggestion (*"did you mean 'background_reject_factor'?"*).
* **Combinations that Cell-ID resolves silently are errors**: both
  whole-image alignments (P16), recombination criteria without
  ``do_recombination`` or the reverse (P19), ``force_nucleus_in_center`` with
  a third image (B24), size limits out of order. ``min_pixels_per_cell``
  under 75 gives a warning, since it has no effect (C12).
  ``recombination_all_new_cells`` is written before the nucleus criterion,
  whose order Cell-ID would get wrong (B26).
* **Three of the 31 parameters are refused, with the reason**:
  ``append_output`` (pyCellID writes each position to its own folder),
  ``paw_output`` (it replaces the table pyCellID reads) and ``fret`` (not
  verified). So are ``bf_fl_mapping time`` (B10, B11) and ``image_type
  hexagonal_grid`` (not for cells).
* ``Parameters.from_file`` reads a ``parameters.txt``, such as those of
  rcell2, checking every line: an unknown name, an unreadable value or a
  repeated parameter is an error with its line number.

Finding the images: ``pattern``
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Images are recognised by a readable pattern, with names in braces, so they
never have to be renamed:

.. code-block:: python

    pattern="{channel}_Position{position}_time{time}.tif"       # default (Cell-ID, rcell2)
    pattern="exp_w{wave}{channel}_s{position}_t{time}.TIF"     # MetaMorph multi-dimensional

``{channel}``, ``{position}`` and ``{time}`` are required; any other name
(``{wave}``) is matched and ignored. The pattern only identifies the images:
the names Cell-ID receives are generated by pyCellID (see Security).

Experiment metadata files (such as ``pdata.csv``) are not read; the
documentation shows how to merge them with pandas.

The Cell-ID program
~~~~~~~~~~~~~~~~~~~

Until it is distributed with pyCellID (Phase 3), the program ``cell`` is
looked for, in this order: the ``cellid`` argument, the environment variable
``CELLID_BIN``, and the ``PATH``. pyCellID resolves its absolute path, runs
``cell -h``, checks that it prints ``Cell_ID Version 1.5.0``, and shows the
path and version in ``summary()``.


Validations before running
--------------------------

``Experiment.from_folder`` reads every image and collects what is wrong in
``problems`` (``summary()`` prints them, ``!`` for errors and ``?`` for
warnings). These are checks of pyCellID's own inputs, not workarounds for
bugs of Cell-ID: those are fixed in cellid.

.. list-table::
   :header-rows: 1
   :widths: 60 15

   * - Check
     - Level
   * - Parameter names, values and combinations (``Parameters``)
     - error
   * - Every channel present at every position and time point
     - error
   * - A single file for each channel, position and time point
     - error
   * - Every image readable whole, and a single image (not a stack)
     - error
   * - All the images of a position have the same size
     - error
   * - Images of channels that are not used
     - warning

Arguments that do not fit together (an unknown engine, the bright field also
listed as a fluorescence channel, a repeated channel, ``third_image`` without
``nucleus_from``) raise an exception at once. ``nucleus_from`` sets
``third_image nuclear_label``.

The lists given to Cell-ID (one line per fluorescence image, the third-image
list as long as the fluorescence list) are generated by pyCellID, so they
need no check. A warning when the expected cell size falls outside the size
limits (P08) needs a first segmentation and is left for later.


Outputs
-------

For each position, the output folder holds the tables of Cell-ID and what is
needed to reproduce the run::

    results/
        annotated/              # the annotated images, linked with the
                                # names the plots look for
                                # (YFP_Position01_time01.tif.out.tif)
        Position01/
            out_all
            out_bf_fl_mapping
            parameters.txt      # the exact parameters used
            bf.txt, fl.txt      # the lists, with the generated image names
            third.txt           # with a nuclear marker
            images.csv          # generated name -> channel, t_frame,
                                # original file
            log.txt             # everything Cell-ID printed
            images/             # the linked images and the annotated
                                # copies (.out.tif) that Cell-ID writes

The generated names are ``bf_t0001.tif`` (bright field), ``f01_t0001.tif``,
``f02_t0001.tif``... (fluorescence, one number per channel, in the order of
``channels``) and ``nuc_t0001.tif`` (nuclear marker). With the same images,
the results are identical to a run with the original names. An existing
position folder is replaced only with ``overwrite=True``.

* ``run()`` returns ``read_results(output)``: a ``CellData`` with the columns
  of ``CellData.from_csv`` (one row per cell and time point, the
  fluorescence columns of each channel named after it, ``f_tot_yfp``), whose
  path is ``output/annotated``, so the plots find the annotated images. A
  saved run is read again with ``pycellid.cellid.read_results("results/")``;
  ``CellData.from_csv`` stays for the outputs of rcell2, whose image names
  carry the channel.
* Rows of recombined buds (``xpos < 0``, C91) are dropped from the table.
* Channels are named as declared in ``channels`` (from ``images.csv``), and
  ``out_bf_fl_mapping`` is checked so that every channel got its own number
  (B02).
* Nothing runs if a position already has results, unless ``overwrite=True``;
  ``workers`` runs positions at the same time.
* A failure explains itself: not *"exit status 4"*, but *"Cell-ID could not
  open YFP_Position02_time03.tif"*, with the end of the log.


Security
--------

Cell-ID is a C program with known memory errors (B06, B07, B15, B18, B20).
pyCellID calls it so that those errors cannot be reached from its interface,
and so that a crash cannot corrupt the Python process.

**Phase 2: a separate process.** Cell-ID runs as its own process. If it
crashes, Python only receives an exit code.

1. **No shell.** ``subprocess.run([path, "-p", ...], shell=False)``, with the
   arguments as a list: no file name is ever interpreted as a command.
2. **Cell-ID only sees names generated by pyCellID.** In a working folder, the
   images are linked with short fixed names (``img_0001.tif``), and Cell-ID
   runs in that folder. This also prevents paths with spaces (C05), paths
   over 500 characters (B15), and the files that Cell-ID writes to a path
   built from the image name: with a folder in it, the cell images of
   ``output_individual_cells`` are lost (B28) and recombination crashes
   (B29).
3. **Parameters are written only from validated values.** No free text from
   the user reaches ``parameters.txt``, where a line break could add another
   parameter.
4. **Inputs are validated before calling C**: list lengths (B07), dark and
   flat images always as lists (B06), and every image read in Python first.
   A malformed TIFF is the most dangerous input, since libtiff reads it inside
   Cell-ID.
5. **The right program runs**: absolute path and version check (see above).
6. **Limits**: an optional timeout per position, the working folder as
   current directory, and a minimal set of environment variables (``PATH``,
   ``HOME``, ``LANG`` and, on Windows, ``SYSTEMROOT``, ``TEMP``, ``TMP``).

Cell-ID runs with the permissions of the user. Processing one's own images
carries a low risk; processing images from others (for example in a web
service) requires isolating it, for instance in a container. The
documentation says so.

**Later: Cell-ID as a library.** Calling C functions from Python (``ctypes``,
``cffi`` or an extension) would allow using parts of Cell-ID on their own:
only the masks, some measurements, new filters. But a memory error would then
break or silently corrupt Python itself. It requires, first:

* fixing the memory errors of the catalogue;
* functions that receive their arrays with explicit sizes, without global
  variables (the reorganization planned for cellid 1.6.0);
* sanitizers in the CI of cellid (already there) and fuzzing of its inputs;
* validation in Python before every call.

The interface of ``segment()`` does not change between the two.


Out of scope for the first release
----------------------------------

* Pairing images by acquisition time (always by list: B10, B11).
* FRET split images.
* Recombination of buds as a default (it remains an explicit option).
* Reading experiment metadata files.


Open questions
--------------

* **Extending pandas.** Subclassing ``DataFrame`` is discouraged by pandas and
  is lost after ``merge``; a registered accessor (``df.cellid``) survives any
  pandas operation. Where the accessor finds the image folder (a column or an
  explicit argument) is to be decided. It changes the current interface, so it
  is discussed separately; it does not block ``segment()``.
* **Values for other images**, for example for 63x, once validated on real
  images: as documented examples or as presets.


Implementation order
--------------------

One pull request each, with its tests:

1. ``pycellid.cellid.Parameters``. Needs no Cell-ID program. *Done.*
2. ``pattern`` and ``Experiment.from_folder`` with ``summary()``: finding the
   images and validating them, without running anything. *Done.*
3. Finding and checking the ``cell`` program, the working folder with
   generated names, and running Cell-ID for one position. *Done.* The
   images are hard-linked, or symbolically linked, or copied: the first that
   works (hard links fail across drives, symbolic links may need
   privileges on Windows).
4. ``run()`` and ``segment()``: all positions, reading the results into
   ``CellData``, named channels, recombined buds dropped. *Done.*
5. Documentation: a tutorial from images to ``CellData``.

The CI builds Cell-ID from the ``v1.5.0`` tag of ``pyCellID/cellid`` (when it
exists) to run the tests of steps 3 and 4.
