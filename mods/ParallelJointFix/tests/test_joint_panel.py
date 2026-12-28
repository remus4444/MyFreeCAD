# SPDX-License-Identifier: GPL-3.0-or-later
"""Joint fixes through FreeCAD's own joint panel and status box."""
import unittest

import FreeCAD as App
import FreeCADGui as Gui
import JointObject as JO
import mate_check
from PySide import QtCore, QtWidgets
from scene import R, V, Z, Scene


def wait(ms=250):
    loop = QtCore.QEventLoop()
    QtCore.QTimer.singleShot(ms, loop.quit)
    loop.exec()


class JointPanel(unittest.TestCase):
    def setUp(self):
        Gui.activateWorkbench("AssemblyWorkbench")
        self.s = Scene()
        self.edit()

    def tearDown(self):
        if JO.activeTask:
            JO.activeTask.reject()
        Gui.ActiveDocument.resetEdit()
        wait(100)
        self.s.close()

    def edit(self):
        Gui.ActiveDocument.setEdit(self.s.asm.Name)
        wait(500)

    def panel(self, kind, ref1, ref2, distance=None):
        Gui.Selection.clearSelection()
        panel = JO.TaskAssemblyCreateJoint(JO.JointTypes.index(kind))
        Gui.Control.showDialog(panel)
        for obj, subs in (ref1, ref2):
            name = "%s.%s" % (obj.Name, subs[0])
            Gui.Selection.addSelection(self.s.doc.Name, self.s.asm.Name, name)
        self.assertEqual(len(panel.refs), 2)
        if distance is not None:
            panel.jForm.distanceSpinbox.setProperty("rawValue", distance)
        wait()
        return panel

    def add(self, *args):
        self.panel(*args).accept()
        wait()

    def switch(self, panel, kind):
        panel.jForm.jointType.setCurrentIndex(JO.JointTypes.index(kind))
        wait()

    def message(self):
        for label in Gui.getMainWindow().findChildren(QtWidgets.QLabel, "labelStatus"):
            if label.isVisible():
                holder = label.parentWidget()
                return label.text() + holder.findChild(QtWidgets.QLabel, "labelStatusLink").text()
        self.fail("no status box is visible")

    def test_agreeing_mates_are_solved(self):
        s = self.s
        s.place(angle=90)
        self.add("Parallel", s.plane, s.top)
        self.add("Distance", s.plane, s.top, 40)
        self.add("Cylindrical", s.axis, s.bore)
        self.assertIn("Solved", self.message())
        self.assertAlmostEqual(s.height(), 40, 3)
        Gui.ActiveDocument.resetEdit()
        self.edit()
        self.assertIn("Solved", self.message())

    def test_conflict_is_named_and_undone(self):
        s = self.s
        s.place()
        self.add("Distance", s.plane, s.top, 40)
        self.add("Cylindrical", s.axis, s.bore)
        self.add("Distance", s.plane, s.top, 55)
        self.assertIn("Conflict", self.message())
        self.assertIn("Distance", self.message())
        s.doc.undo()
        wait()
        self.assertNotIn("Conflict", self.message())
        self.assertEqual(mate_check.review(s.asm)[0], [])

    def test_switching_the_type_updates_at_once(self):
        s = self.s
        s.place()
        self.add("Parallel", s.plane, s.top)
        self.add("Distance", s.plane, s.top, 40)
        panel = self.panel("Revolute", s.bore, s.axis)
        self.assertIn("Conflict", self.message())
        self.switch(panel, "Cylindrical")
        self.assertIn("Solved", self.message())
        panel.accept()
        wait()
        self.assertIn("Solved", self.message())

    def test_cancel_puts_the_part_back(self):
        s = self.s
        for start, end in (("Parallel", None), ("Perpendicular", "Parallel")):
            s.place(angle=90)
            before = s.part.Placement
            panel = self.panel(start, s.plane, s.top)
            if end:
                self.switch(panel, end)
            self.assertLess(s.tilt(), 1e-3)
            panel.reject()
            wait()
            self.assertTrue(before.isSame(s.part.Placement, 1e-6))

    def test_reverse(self):
        s = self.s
        s.place(angle=90)
        panel = self.panel("Parallel", s.plane, s.top)
        up = s.part.Placement.Rotation.multVec(Z).z
        panel.onReverseClicked()
        wait()
        self.assertAlmostEqual(up, -s.part.Placement.Rotation.multVec(Z).z, 6)
        panel.reject()

    def test_solve_button_frees_a_stuck_joint(self):
        s = self.s
        s.place()
        self.add("Parallel", s.plane, s.top)
        s.part.Placement = App.Placement(V(15, -10, 5), R(V(1, 0, 0), 90))
        Gui.runCommand("Assembly_SolveAssembly")
        wait()
        self.assertLess(s.tilt(), 1e-3)

    def test_second_open_assembly(self):
        first = self.s
        first.place()
        self.add("Distance", first.plane, first.top, 40)
        self.add("Parallel", first.plane, first.top)
        self.assertIn("Solved", self.message())
        self.s = Scene()
        try:
            self.edit()
            self.s.place()
            self.add("Distance", self.s.plane, self.s.top, 40)
            self.add("Distance", self.s.plane, self.s.top, 55)
            self.assertIn("Conflict", self.message())
        finally:
            Gui.ActiveDocument.resetEdit()
            self.s.close()
            self.s = first
            App.setActiveDocument(first.doc.Name)
            wait()

    def test_deleting_while_a_sketch_is_open(self):
        # FreeCAD closes the sketch and recomputes halfway through the deletion.
        # Asking the half-deleted assembly anything then crashed FreeCAD.
        for victim in ("part", "assembly"):
            with self.subTest(victim):
                s = Scene()
                holder = s.asm.newObject("App::Part", "Holder")
                sketch = holder.newObject("Sketcher::SketchObject", "Sketch")
                s.place()
                s.mate("D")
                s.mate("C")
                s.solve()
                gui_doc = Gui.getDocument(s.doc.Name)
                parent, path = (s.asm, "Holder.Sketch.")
                if victim == "part":
                    parent, path = holder, "Sketch."
                gui_doc.setEdit(parent, 0, path)
                wait(300)
                self.assertIsNotNone(gui_doc.getInEdit())
                s.part.touch()
                name = parent.Name
                s.doc.removeObject(name)
                wait(100)
                self.assertIsNone(s.doc.getObject(name))
                gui_doc.resetEdit()
                wait(100)
                App.closeDocument(s.doc.Name)
