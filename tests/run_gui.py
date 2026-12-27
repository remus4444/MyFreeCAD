# SPDX-License-Identifier: GPL-3.0-or-later
"""FreeCAD tests/run_gui.py

INCONTEXT_RESULTS  write the results to this file, then quit
INCONTEXT_TESTS    names to run, such as "test_gui.OneFile"
INCONTEXT_SHARD    "1/3" runs the first third, to split the work between instances
"""

import io
import os
import sys
import unittest

import FreeCAD as App
from PySide import QtCore

here = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [p for p in (here, os.path.dirname(here)) if p not in sys.path]


def flatten(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from flatten(item)
        else:
            yield item


def run():
    target = os.environ.get("INCONTEXT_RESULTS")
    out = open(target, "w", encoding="utf-8", buffering=1) if target else io.StringIO()
    names = os.environ.get("INCONTEXT_TESTS", "test_gui test_create test_workflow").split()
    tests = list(flatten(unittest.defaultTestLoader.loadTestsFromNames(names)))
    part, parts = map(int, (os.environ.get("INCONTEXT_SHARD") or "1/1").split("/"))
    result = unittest.TextTestRunner(stream=out, verbosity=2).run(
        unittest.TestSuite(tests[part - 1::parts]))
    out.write("GUI TESTS " + ("PASSED\n" if result.wasSuccessful() else "FAILED\n"))
    if target:
        out.close()
        os._exit(0 if result.wasSuccessful() else 1)
    App.Console.PrintMessage(out.getvalue())


QtCore.QTimer.singleShot(1500, run)
