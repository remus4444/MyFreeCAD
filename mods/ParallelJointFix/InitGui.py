# SPDX-License-Identifier: GPL-3.0-or-later
import importlib

import FreeCAD as App

# Remove a line when FreeCAD fixes that bug itself. `./myfreecad check` says when.
PARTS = (
    "parallel_fix",  # Parallel and Distance joints stuck at 90 degrees
    "solve_guard",  # a solve can rotate the assembly's Origin
    "overlap_status",  # agreeing mates shown as over-constrained
)

for _part in PARTS:
    try:
        importlib.import_module(_part).install()
        App.Console.PrintLog("ParallelJointFix: %s active\n" % _part)
    except Exception as err:
        App.Console.PrintError("ParallelJointFix: %s not active, %s\n" % (_part, err))
