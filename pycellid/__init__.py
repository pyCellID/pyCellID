# !/usr/bin/env python
# -*- coding: utf-8 -*-

# This file is part of the
#   PyCellID and darksideoftheshmoo Project (
#     https://github.com/pyCellID,
#     https://github.com/darksideoftheshmoo
# ).
# Copyright (c) 2021. Clemente Jose A, Ferreira Juan David, San Martín Victor
# License: MIT
#   Full Text: https://github.com/pyCellID/pyCellID/blob/main/LICENSE

# =============================================================================
# DOCS
# =============================================================================


"""
pyCellID.

An extension that analyze Cell-ID single-cell.
"""

# =============================================================================
# META
# =============================================================================

__version__ = "0.2.0"

# =============================================================================
# IMPORTS
# =============================================================================

from .core import *  # noqa
from .experiment import Experiment, segment  # noqa
from .images import *  # noqa
from .io import *  # noqa
