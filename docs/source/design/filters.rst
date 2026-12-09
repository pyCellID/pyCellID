Design: filtering cells with polygons (``filters``)
===================================================

:Status: Implemented: parts 1 and 2.
:Scope: After the segmentation: choosing the cells to keep by drawing
        polygons on plots of two measurements, as the ``shinyCell`` app of
        rcell2 does.

After a segmentation, some of the objects in the table are not the cells to
study: debris, cells out of focus, two cells joined in one, bright
artefacts. They are easy to see on a plot of two measurements (area against
``fft_stat``, for example) and hard to describe with thresholds. In rcell2 the
``shinyCell`` app lets one draw polygons on such plots and keep or discard
the cells inside them.

This document designs the same idea for pyCellID in two parts: first **the
filters as data**, without any interface, and then **a window to explore the
data and draw them**. The first part is useful on its own: a filter can be
written by hand, saved, applied again to another experiment and reviewed in
a notebook.


Where filtering fits
--------------------

Every step of an analysis keeps its input unchanged, so that it can be
reviewed and repeated:

1. the images as the microscope wrote them;
2. the segmented images;
3. the tables of Cell-ID, unaltered;
4. **the cleaned tables**: without outliers, badly segmented objects and the
   evident cases that do not bias the results (which ones depends on the
   experiment: cells without fluorescence or saturated, physiological states
   not studied, and so on);
5. the analysis itself.

Step 4 is where the filters are used. It is done by going back and forth
between the measurements and the images: a group of points that stands apart
on a plot (very small cells, extreme roughness, area against the perimeter
of the ellipse) is looked at, literally, to decide whether it is an artefact.
Measurements are combined, new ones are created, and filters are added one
after the other until what remains is the population to study.

So the design follows three rules:

* **The tables are never modified.** A filter set gives a selection; the
  user applies it and saves the cleaned table as a new step.
* **The filters are the record of the cleaning.** They are saved in a
  readable file next to the tables, and the same file can be applied to
  other experiments, so that every experiment is cleaned in the same way.
* **Looking at the cells is part of drawing a filter.** The previous version,
  rcell, showed a sample of cells for a filter and a number of cells, one
  request at a time, which was slow even for small experiments. Selecting an
  area of a plot and seeing its cells at the same time is the point of the
  window of part 2.


What rcell2 does
----------------

The reference is the package ``rcell2.magick`` (files ``shinyCell.R`` and
``definitions_shiny.R``):

* A filter is a polygon on the plot of two columns (``xvar``, ``yvar``), of
  type **Include** or **Exclude**.
* Every filter gives each cell a true or false value: an Include filter is
  true for the cells inside the polygon, an Exclude filter for the cells
  outside.
* The values are combined in one of two modes, chosen in the app:

  - **Discard > Keep** (``truthMode = "all"``, the default): a cell is kept
    if it is inside some Include polygon **and** outside every Exclude
    polygon.
  - **Keep > Discard** (``truthMode = "any"``): a cell is kept if it is
    inside some Include polygon **or** outside every Exclude polygon.

  With no filter of a type, that part of the rule counts as true.
* The app returns the table with a logical ``filter`` column and the list of
  polygons, which ``apply_filters()`` applies again without the app and
  ``plot_filters()`` draws.
* A cell with a missing value in a filter's columns counts as false for that
  filter, so an Exclude filter discards it.


Part 1: the filters as data
---------------------------

.. code-block:: python

    from pycellid.filters import Filters, PolygonFilter

    debris = PolygonFilter(
        x="a_tot", y="fft_stat", kind="exclude",
        vertices=[(0, 0.45), (380, 0.45), (380, 1.4), (0, 1.4)],
    )
    clumps = PolygonFilter(
        x="a_tot", y="fft_stat", kind="exclude",
        vertices=[(850, 0), (1500, 0), (1500, 1.4), (850, 1.4)],
    )
    filters = Filters([debris, clumps], priority="exclude")

    keep = filters.apply(data)           # a boolean pandas Series
    cells = data[keep]
    filters.save("filters.json")

    filters = Filters.load("filters.json")   # later, or in another experiment

Two classes, both immutable and checked when they are created (``attrs``):

* **``PolygonFilter``**: the two column names, the vertices and the kind,
  ``"include"`` or ``"exclude"``. It needs at least three vertices, finite
  numbers, a known kind, and ``x`` different from ``y``.
* **``Filters``**: the polygons and the ``priority`` that composes them. The
  polygons and the priority always travel together, so a set of filters
  cannot be applied with the wrong priority. Adding a polygon returns a new
  ``Filters`` (``filters.add(polygon)``), as ``Parameters.replace`` does.

**Applying.** ``filters.apply(data)`` takes a ``CellData`` or a ``DataFrame``
and returns a boolean ``Series`` with the same index: ``True`` for the cells
to keep. Selecting with it is ordinary pandas (``data[keep]``), and so is
counting (``keep.sum()``) or saving it as a column. A column that is not in
the table is an error that lists the columns available.

**The priority** chooses between the two modes of rcell2, named by the kind
that wins:

.. list-table::
   :header-rows: 1
   :widths: 20 25 55

   * - ``priority``
     - In rcell2
     - A cell is kept when
   * - ``"exclude"``
     - Discard > Keep
     - it is inside some include polygon (or there are none) **and**
       inside no exclude polygon.
   * - ``"include"``
     - Keep > Discard
     - it is inside some include polygon **or** inside no exclude polygon.

With ``priority="exclude"``, as soon as there is an include polygon only the
cells inside it can be kept. With ``priority="include"``, include polygons
only rescue cells from the exclude polygons; with no exclude polygons every
cell is kept, as in rcell2. The documentation shows both with a figure.

**One difference with rcell2.** With ``priority="include"`` and only
exclude polygons, rcell2 keeps every cell: its empty group of include
filters counts as true, and ``true or ...`` is true. pyCellID discards the
cells inside the exclude polygons, which is what the user drew.

**Missing values are not handled.** A cell with a missing value in a
polygon's columns cannot be placed on the plot, and what to do with it
depends on the experiment. ``apply`` (and ``explore``) stop with an error
that names the columns and the number of cells, and the user decides with
pandas before filtering (``data.dropna(subset=[...])`` or ``fillna``).
Missing values can appear, for example, in a fluorescence column when a
channel was not measured for every cell, or in a measurement created by the
user (a division by zero). rcell2 discards such cells with any Exclude
filter, without a warning.

**Points on an edge.** The test is ``matplotlib.path.Path.contains_points``.
A point exactly on an edge may count as inside or outside; measurements
rarely fall exactly on a drawn edge, and the documentation says so.

**The file.** ``save`` and ``load`` use a small JSON file, readable and easy
to put under version control, one vertex per line:

.. code-block:: json

    {
      "pycellid_filters": 1,
      "priority": "exclude",
      "filters": [
        {
          "x": "a_tot",
          "y": "fft_stat",
          "kind": "exclude",
          "vertices": [
            [0.0, 0.45],
            [380.0, 0.45],
            [380.0, 1.4],
            [0.0, 1.4]
          ]
        }
      ]
    }

``pycellid_filters`` is the version of the format. Reading checks every
field, as ``Parameters.from_file`` does.

**Drawing.** ``filters.plot(data, keep=None, ax=None)`` draws one plot for
each pair of columns used by the filters: the cells as points (coloured as
kept or discarded when ``keep`` is given) and the polygons on top, include
polygons with a solid line and exclude polygons with a dashed line. It
returns the axes, so the figure can be changed or saved like any other
matplotlib figure.

No new dependency: the point-in-polygon test is ``matplotlib.path``, the file
is ``json`` from the standard library.


Part 2: a window to explore the data (``explore``)
--------------------------------------------------

.. code-block:: python

    from pycellid.filters import explore

    filters = explore(data, x="a_tot", y="fft_stat")      # opens a window
    filters = explore(data, x="el_perim", y="perim",      # later, with
                      filters=filters,                    # one's own columns
                      columns=["el_perim", "perim", "a_tot"])
    filters.save("filters.json")

``explore`` opens one matplotlib window and returns a ``Filters`` when it is
closed: the filters given plus those drawn, with their priority (a choice in
the window). It only creates ``PolygonFilter`` objects; selecting, saving and
drawing are part 1.

* **The plot.** In the middle, the cells on the plot of the two columns,
  coloured as kept or discarded by the filters given and by those drawn in
  the window. A button hides the discarded cells and rescales the axes to the
  cells that remain: extreme values often hide the shape of the
  populations.
* **The cells.** Drawing a polygon shows, on the right, a grid of up to 16
  cells taken at random from inside it, cropped from the annotated images
  (``images.array_img``), so the contour found by Cell-ID can be seen. A
  button takes another sample.
* **The controls**, in the order the maintainer asked for them, all from
  matplotlib's widgets:

  1. *The columns of the axes*: two groups of radio buttons on the left, one
     for ``x`` and one for ``y``. matplotlib has no drop-down list, and a
     table has more than a hundred columns, so the window offers a few:
     ``x``, ``y`` and the measurements of shape in the table (``a_tot``,
     ``num_pix``, ``fft_stat``, ``perim``, ``maj_axis``, ``min_axis``), or
     the ones given with ``columns=``, where one's own measurements go.
     Changing the pair forgets the polygon being drawn; the filters on the
     other pair stay, and the cells they discard are drawn in grey.
  2. *How many cells*: a text box under the cells (``n=16`` by default). In
     a large experiment, more cells and *Other cells* help to judge whether
     most of a group is to be discarded.
  3. *The channel*: radio buttons with ``BF`` and the channels with a
     ``f_tot_*`` column; changing it shows the same cells.
  4. *Brightness and contrast*: one range slider, *Levels of grey*: the
     fractions of the pixels drawn white and black. Moving both ends is
     brightness, bringing them closer is contrast. The contour of Cell-ID
     is the brightest value, so it stays visible.
* **Adding a filter.** Two buttons, *Exclude* and *Include*, turn the polygon
  into a filter and update the colours. Filters add up: one condition after
  another, on as many pairs of columns as needed. The cells discarded by
  filters on other columns are drawn in grey.
* **Only the filters are returned.** The data is not changed; the user
  applies the filters with ``Filters.apply``, now or later, to this
  experiment or to others.
* **Any column.** Measurements created by the user (``df["roughness"] =
  df.perim / df.maj_axis``) are added to the table before calling
  ``explore`` and are filtered like any other.

Users work in scripts, IPython, Spyder and Jupyter, so the window must open
in all of them without a browser:

* **matplotlib only**, with its widgets (``PolygonSelector``, ``Button``,
  ``RadioButtons``, ``TextBox``, ``RangeSlider``): no new dependency.
* From a script, IPython or Spyder, the window opens with the usual backend
  (Tk comes with Python; on some Linux systems the package ``python3-tk``
  must be installed).
* From Jupyter, ``%matplotlib tk`` (or ``qt``) opens the same window,
  separate from the notebook.
* ``explore`` waits until the window is closed (``plt.show(block=True)``),
  so it can return the filters. Backends that draw inside a notebook
  (``inline``, ``ipympl``) cannot wait, so ``explore`` stops with an error
  that says what to run instead. Showing the window inside a notebook would
  need another form of the function, returning an object to read later; it
  is left out until it is needed.

Discarded alternatives: plotly with ``ipywidgets`` and Shiny for Python both
need a browser and new dependencies.

Later, one at a time if they are needed: the crop of the cell under the
cursor, hexagonal bins or density instead of points, facets by position.


Out of scope
------------

* Filters on one column (thresholds): they are a line of pandas
  (``data[data.a_tot > 300]``).
* Reading the polygons saved by rcell2 (an RDS file of R).
* Logarithmic axes: the polygon is in the units of the columns.


Decisions
---------

Taken with the maintainer before writing the code:

* One object, ``Filters``, holds the polygons and the priority, and the
  file saves both: the priority is part of how the areas are composed.
* The modes are named ``priority="exclude"`` and ``priority="include"``.
* Missing values are an error; the user decides what to do with them.
* The window uses matplotlib only and opens without a browser.


Implementation order
--------------------

One pull request each, with its tests:

1. This design document.
2. ``PolygonFilter`` and ``Filters`` (``apply``, ``add``, ``save``,
   ``load``) in ``pycellid/filters.py``. *Done.*
3. ``Filters.plot`` and a tutorial that cleans the table of the
   segmentation example (``notes/filters.ipynb``). *Done.*
4. ``explore``. *Done.*
5. The controls of the window: columns, number of cells, channel and levels
   of grey. *Done.*
