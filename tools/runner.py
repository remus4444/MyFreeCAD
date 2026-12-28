# SPDX-License-Identifier: GPL-3.0-or-later
"""Runs inside FreeCAD, started by ./myfreecad. Writes one JSON file, then quits."""
import json
import os
import sys
import traceback
import unittest

import FreeCAD as App

job = json.loads(os.environ["MYFREECAD_JOB"])
sys.path[:0] = job["paths"]


def flatten(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from flatten(item)
        else:
            yield item


def note(name=""):
    """Say where we are, in case FreeCAD hangs or crashes."""
    with open(job["now"], "w", encoding="utf-8") as out:
        out.write("%d %s" % (os.getpid(), name))


class Result(unittest.TestResult):
    def startTest(self, test):
        note(test.id())
        super().startTest(test)


def run_probes():
    import probes

    found = {}
    for part, (title, probe) in probes.PROBES.items():
        note(part)
        try:
            found[part] = [title, bool(probe())]
        except Exception as err:
            found[part] = [title, "%s: %s" % (type(err).__name__, err)]
    return {"probes": found}


def run_tests():
    tests = list(flatten(unittest.defaultTestLoader.loadTestsFromNames(job["tests"])))
    part, parts = job["shard"]
    result = Result()
    unittest.TestSuite(tests[part - 1 :: parts]).run(result)
    bad = [[str(t).split(" ")[0], trace] for t, trace in result.failures + result.errors]
    bad += [[str(t).split(" ")[0], "passed, but was expected to fail"]
            for t in result.unexpectedSuccesses]
    return {"ran": result.testsRun, "skipped": len(result.skipped), "bad": bad}


def main():
    note()
    try:
        outcome = run_probes() if job.get("probes") else run_tests()
    except Exception:
        outcome = {"error": traceback.format_exc()}
    with open(job["result"], "w", encoding="utf-8") as out:
        json.dump(outcome, out)
    sys.stdout.flush()
    os._exit(0)


if App.GuiUp:
    from PySide import QtCore

    QtCore.QTimer.singleShot(1500, main)
else:
    main()
