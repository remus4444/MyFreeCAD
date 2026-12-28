# SPDX-License-Identifier: GPL-3.0-or-later
"""freecadcmd tests/run_core.py"""

import os
import sys
import unittest

here = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [here, os.path.dirname(here)]

result = unittest.TextTestRunner(verbosity=2, stream=sys.stdout).run(
    unittest.defaultTestLoader.loadTestsFromNames(["test_core", "test_fourbar"]))
print("CORE TESTS", "PASSED" if result.wasSuccessful() else "FAILED")
sys.stdout.flush()
os._exit(0 if result.wasSuccessful() else 1)
