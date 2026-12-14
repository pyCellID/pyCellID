Installation
============

`PyCellID <https://pypi.org/project/pycellid/>`_ can be installed
using pip from `PyPI <https://pypi.org/>`_.

.. code-block:: bash

    $ pip install pycellid

Cell-ID
-------

To segment images from Python (:func:`pycellid.segment`, see
:doc:`segment`), pyCellID runs the program ``cell`` of
`Cell-ID <https://cellid.readthedocs.io>`_ **1.5.x** (1.5.1 recommended), which is installed
apart: its `tutorial <https://cellid.readthedocs.io/en/latest/user/tutorial.html>`_
explains how to build it on Linux, macOS and Windows. pyCellID looks for the
program in the ``cellid`` argument, then in the environment variable
``CELLID_BIN``, then in the ``PATH``:

.. code-block:: bash

    $ export CELLID_BIN=/path/to/cellid/cell

Reading tables that Cell-ID or rcell2 already wrote
(:meth:`pycellid.core.CellData.from_csv`) does not need it.

Development
-----------

We welcome all kinds of contributions. You can build the development environment
locally with the following commands:

.. code-block:: bash

    $ git clone git@github.com:pyCellID/pyCellID.git
    $ cd pyCellID
    $ python3 -m venv venv
    $ source venv/bin/activate
    $ pip install -e .
    $ pip install -r requirements/dev.txt

Run the tests with pytest:

.. code-block:: bash

    $ pytest -v tests/

Or run the full checks with tox:

.. code-block:: bash

    $ tox -r


Initialization
--------------

.. code-block:: bash

    >>> import pycellid
    >>> pycellid.__version__
    '0.0.18'
    >>> # Build or load your data, inspect your images and make plots.
    >>> from pycellid.core import CellData, CellsPloter
    >>> import pycellid.io as ld  # Build or load data frame.
    >>> from pycellid import images  # Get a 2-D aray representing your images.
