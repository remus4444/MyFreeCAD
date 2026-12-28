# SPDX-License-Identifier: GPL-3.0-or-later
"""Is each bug still in FreeCAD? Run without any addon, by `./myfreecad check`.

Each probe returns True while the bug is there. False means FreeCAD fixed it and the
matching part of this addon can go.
"""
from PySide import QtCore, QtWidgets

import FreeCADGui as Gui
from scene import Scene


def _wait(ms):
    loop = QtCore.QEventLoop()
    QtCore.QTimer.singleShot(ms, loop.quit)
    loop.exec()


def parallel_fix():
    scene = Scene()
    try:
        scene.place(angle=90)
        scene.mate("P")
        scene.solve()
        return scene.tilt() > 1
    finally:
        scene.close()


def solve_guard():
    scene = Scene()
    try:
        # It depends on the start position, so try many before calling it fixed.
        for base in ((30, 20, 10), (15, -10, 5), (-25, 40, 60), (100, 5, -30)):
            for axis in ((1, 0, 0), (0, 1, 0), (1, 2, 3)):
                for angle in (88, 89, 91, 92):
                    scene.place(axis, angle, base)
                    scene.add("Distance", scene.plane, scene.top, 40)
                    scene.solve()
                    if scene.origin_angle() > 0.01:
                        return True
        return False
    finally:
        scene.close()


def overlap_status():
    scene = Scene()
    try:
        Gui.activateWorkbench("AssemblyWorkbench")
        Gui.ActiveDocument.setEdit(scene.asm.Name)
        _wait(500)
        scene.place(angle=30)
        scene.mate("P")
        scene.mate("C")
        scene.solve()
        _wait(500)
        links = Gui.getMainWindow().findChildren(QtWidgets.QLabel, "labelStatusLink")
        if not links:
            raise RuntimeError("the solver message box was not found")
        shown = any(link.property("url") == "#conflicting" for link in links)
        Gui.ActiveDocument.resetEdit()
        return shown
    finally:
        scene.close()


PROBES = {
    "parallel_fix": ("Parallel joint stuck at 90 degrees", parallel_fix),
    "solve_guard": ("Solving rotates the assembly's Origin", solve_guard),
    "overlap_status": ("Agreeing mates shown as over-constrained", overlap_status),
}
