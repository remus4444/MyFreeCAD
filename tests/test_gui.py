# SPDX-License-Identifier: GPL-3.0-or-later
"""GUI tests. They send mouse events to the 3D view, so leave the mouse alone.

Run with: FreeCAD tests/run_gui.py
"""

import math
import os
import shutil
import tempfile
import unittest

import FreeCAD as App
import FreeCADGui as Gui
import Part
from FreeCAD import Placement, Rotation, Vector
from PySide import QtCore, QtGui, QtWidgets
from PySide6 import QtTest  # not in FreeCAD's PySide shim

import parts
from freecad_incontext import (
    colors, commands, core, corner, crashguard, dimension, marks, menu, panel, selecting,
    session, settings, snapping, toolbar)


def settle(ms=60):
    end = QtCore.QElapsedTimer()
    end.start()
    while end.elapsed() < ms:
        QtWidgets.QApplication.processEvents()


def wait_for_camera(view):
    """Opening a sketch swings the camera; wait until it has stopped."""
    last = None
    for _ in range(100):
        settle(50)
        now = view.getCamera()
        if now == last:
            return
        last = now


VIEW = App.ParamGet("User parameter:BaseApp/Preferences/View")


def setUpModule():
    global _animate
    _animate = VIEW.GetBool("UseNavigationAnimations", True)
    VIEW.SetBool("UseNavigationAnimations", False)


def tearDownModule():
    VIEW.SetBool("UseNavigationAnimations", _animate)


class GuiBase(unittest.TestCase):
    split = False

    def setUp(self):
        for name in list(App.listDocuments()):
            App.closeDocument(name)
        self.folder = tempfile.mkdtemp(prefix="incontext_gui_")
        self.problems = []
        self.explain, commands.explain = commands.explain, lambda e: self.problems.append(str(e))
        self.asm, self.box, self.ring = parts.arm(self.folder if self.split else None)
        if not self.split:
            self.box.ViewObject.Visibility = self.ring.ViewObject.Visibility = False
        for doc in App.listDocuments().values():
            doc.UndoMode = 1
            doc.clearUndos()
        Gui.setActiveDocument(self.asm.Document.Name)
        App.setActiveDocument(self.asm.Document.Name)
        Gui.activateWorkbench("AssemblyWorkbench")
        self.view = Gui.getDocument(self.asm.Document.Name).activeView()
        self.view.viewIsometric()
        Gui.SendMsgToActiveView("ViewFit")
        settle()

    def tearDown(self):
        commands.explain = self.explain
        commands.Convert.stop()
        session.leave()
        for name in list(App.listDocuments()):
            App.closeDocument(name)
        shutil.rmtree(self.folder)

    # --- steps a user takes

    def edit(self, path="HousingLink."):
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(self.asm.Document.Name, self.asm.Name, path)
        Gui.runCommand("InContext_Edit")
        settle()

    def open_sketch(self, path="HousingLink.Seat."):
        self.assertTrue(Gui.getDocument(self.asm.Document.Name).setEdit(self.asm, 0, path))
        wait_for_camera(self.view)

    def close_sketch(self):
        session.stop_editing(Gui.getDocument(self.asm.Document.Name))
        wait_for_camera(self.view)

    def press(self, text):
        """Press a button of the task panel."""
        for box in Gui.getMainWindow().findChildren(QtWidgets.QDialogButtonBox):
            for button in box.buttons():
                if button.isVisible() and button.text().replace("&", "") == text:
                    button.click()
                    settle(100)
                    return
        self.fail(f"No {text} button")

    def hover(self, where):
        """Send the event itself: QTest moves the real cursor instead."""
        surface = self.view.graphicsView().viewport()
        event = QtGui.QMouseEvent(
            QtCore.QEvent.MouseMove, QtCore.QPointF(where),
            QtCore.QPointF(surface.mapToGlobal(where)),
            QtCore.Qt.NoButton, QtCore.Qt.NoButton, QtCore.Qt.NoModifier)
        QtWidgets.QApplication.sendEvent(surface, event)
        settle(30)

    def on_screen(self, point):
        x, y = self.view.getPointOnViewport(point)
        ratio = self.view.graphicsView().viewport().devicePixelRatioF()
        return QtCore.QPoint(round(x / ratio), round((self.view.getSize()[1] - 1 - y) / ratio))

    def click(self, point, modifier=QtCore.Qt.NoModifier):
        surface = self.view.graphicsView().viewport()
        where = self.on_screen(point)
        self.hover(where)
        self.hover_text = Gui.getMainWindow().statusBar().currentMessage()
        QtTest.QTest.mouseClick(surface, QtCore.Qt.LeftButton, modifier, where)
        settle(80)

    def on_ring(self, radius=16, z=7, angle=1.0, link="BearingLink."):
        place = core.frame(self.asm, link)
        return place.multVec(Vector(radius * math.cos(angle), radius * math.sin(angle), z))

    def convert_edge(self):
        self.edit()
        self.open_sketch()
        Gui.runCommand("InContext_Convert")
        self.click(self.on_ring())
        self.assertEqual(self.problems, [])
        return core.references(self.box)[0]

    @property
    def seat(self):
        return self.box.Document.getObject("Seat")


class OneFile(GuiBase):
    def test_click_links_the_edge_and_keeps_the_sketch_open(self):
        ref = self.convert_edge()
        self.assertEqual(self.hover_text, "Link to Bearing, Edge3")
        self.assertEqual([(o, s) for o, s in self.seat.ExternalGeometry], [(ref, ("Edge3",))])
        circle = self.seat.ExternalGeo[2]
        self.assertAlmostEqual(circle.Radius, 16, 5)
        self.assertAlmostEqual(circle.Center.x, 5, 5)
        self.assertAlmostEqual(circle.Center.y, 3, 5)
        self.assertIsNotNone(session.edited_sketch())
        self.click(self.on_ring())  # the same edge again
        self.assertEqual(len(core.references(self.box)), 1)
        self.assertEqual(self.problems, [])
        self.click(self.on_ring(radius=10))
        self.assertEqual(len(core.references(self.box)), 1)
        self.assertAlmostEqual(self.seat.ExternalGeo[3].Radius, 10, 5)

    def test_pocket_follows_size(self):
        self.convert_edge()
        self.close_sketch()
        before = self.box.Shape.Volume
        pocket = self.box.newObject("PartDesign::Pocket", "SeatPocket")
        pocket.Profile, pocket.Length = self.seat, 7
        commands.recompute(self.box)
        self.assertAlmostEqual(before - self.box.Shape.Volume, math.pi * 16**2 * 7, 2)
        parts.set_od(self.ring, 35)
        commands.recompute(self.ring, self.box)
        self.assertAlmostEqual(before - self.box.Shape.Volume, math.pi * 17.5**2 * 7, 2)

    def test_shift_adds_a_guide_only(self):
        self.edit()
        self.open_sketch()
        Gui.runCommand("InContext_Convert")
        self.click(self.on_ring(), QtCore.Qt.ShiftModifier)
        self.assertEqual(len(self.seat.ExternalGeometry), 1)
        self.assertEqual(len(self.seat.Shape.Edges), 0)
        self.click(self.on_ring(radius=10))
        self.assertEqual(len(self.seat.Shape.Edges), 1)

    def test_copying_an_edge_twice_adds_no_undo_step(self):
        self.edit()
        self.open_sketch()
        settings.set_linking(False)
        try:
            Gui.runCommand("InContext_Convert")
            self.click(self.on_ring())
            self.click(self.on_ring())
        finally:
            settings.set_linking(True)
        self.assertEqual(len(self.seat.Geometry), 1)
        self.assertEqual(self.box.Document.UndoNames, ["Convert Entities"])
        self.assertEqual(self.problems, [])

    def test_escape_ends_picking_only(self):
        self.edit()
        self.open_sketch()
        Gui.runCommand("InContext_Convert")
        QtTest.QTest.keyClick(self.view.graphicsView().viewport(), QtCore.Qt.Key_Escape)
        settle()
        self.assertIsNone(commands.Convert.active)
        self.assertIsNotNone(session.edited_sketch())

    def test_another_tool_ends_picking(self):
        """Or it would take the clicks meant for that tool."""
        self.edit()
        self.open_sketch()
        for tool in ("Sketcher_Trimming", "Sketcher_ConstrainRadius", "Sketcher_CreateLine"):
            Gui.runCommand("InContext_Convert")
            self.assertIsNotNone(commands.Convert.active)
            Gui.Command.get(tool).getAction()[0].trigger()
            settle()
            self.assertIsNone(commands.Convert.active, tool)
            self.assertTrue(dimension.is_tool_cursor(
                self.view.graphicsView().viewport().cursor()), tool)

    def test_closing_the_sketch_ends_picking(self):
        self.edit()
        self.open_sketch()
        Gui.runCommand("InContext_Convert")
        self.close_sketch()
        self.assertIsNone(commands.Convert.active)

    def test_convert_without_edit_in_context_first(self):
        self.open_sketch()
        Gui.runCommand("InContext_Convert")
        self.assertIsNotNone(session.current)
        self.click(self.on_ring())
        self.assertEqual(len(core.references(self.box)), 1)

    def test_overlapping_lines_are_told_apart(self):
        """A sketch in another part can lie right on top of the picked line."""
        bar = Gui.getMainWindow().statusBar()
        cover = parts.sketch_on_xy(self.ring, "Cover", 9)
        parts.add_circle(cover, 32)
        self.ring.Document.recompute()
        self.edit()
        self.open_sketch()
        Gui.runCommand("InContext_Convert")
        for shown, name in ((True, "Cover in Bearing"), (False, "Bearing")):
            cover.ViewObject.Visibility = shown
            settle()
            self.hover(QtCore.QPoint(3, 3))
            self.click(self.on_ring())
            self.assertEqual(bar.currentMessage(), f"Linked to {name}")
        self.assertEqual(
            [r.SourceLabel for r in core.references(self.box)], ["Cover in Bearing", "Bearing"])

    def test_far_edge_is_not_picked_through_a_face(self):
        self.edit()
        self.open_sketch()
        Gui.runCommand("InContext_Convert")
        self.click(self.on_ring(radius=13))
        (_, elements), = self.seat.ExternalGeometry
        self.assertTrue(elements[0].startswith("Face"), elements)

    def test_loop_is_refused_and_leaves_nothing(self):
        self.convert_edge()
        session.leave()
        parts.sketch_on_xy(self.ring, "Probe", 7)
        self.ring.Document.recompute()
        self.edit("BearingLink.")
        self.open_sketch("BearingLink.Probe.")
        self.assertTrue(self.asm.Document.HousingLink.ViewObject.Visibility)
        Gui.runCommand("InContext_Convert")
        count = len(self.ring.Document.Objects)
        self.click(core.frame(self.asm, "HousingLink.").multVec(Vector(-25, -10, 15)))
        self.assertIn("Bearing cannot reference Housing", self.hover_text)
        self.assertEqual(len(self.problems), 1)
        self.assertIn("Housing depends on Bearing", self.problems[0])
        self.assertEqual(len(self.ring.Document.Objects), count)

    def test_update_position_button(self):
        ref = self.convert_edge()
        self.close_sketch()
        item = self.asm.Document.BearingLink
        item.Placement = parts.HOUSING_AT.multiply(Placement(Vector(-4, 1, 15), Rotation()))
        commands.recompute(self.box)
        self.assertEqual(core.state(ref), core.MOVED)
        self.assertAlmostEqual(self.seat.ExternalGeo[2].Center.x, 5, 5)
        Gui.runCommand("InContext_UpdatePosition")
        self.assertEqual(core.state(ref), core.UP_TO_DATE)
        self.assertAlmostEqual(self.seat.ExternalGeo[2].Center.x, -4, 5)

    def test_undo_and_redo(self):
        self.convert_edge()
        self.close_sketch()
        doc = self.box.Document
        self.assertEqual(doc.UndoNames[0], "Convert Entities")
        doc.undo()
        self.assertEqual(core.references(self.box), [])
        self.assertEqual(self.seat.ExternalGeometry, [])
        doc.redo()
        self.assertEqual(len(core.references(self.box)), 1)
        self.assertEqual(len(self.seat.ExternalGeometry), 1)

    def test_undo_keys_act_on_the_part(self):
        self.convert_edge()
        commands.Convert.stop()
        surface = self.view.graphicsView().viewport()
        surface.setFocus()
        for shift, left in ((QtCore.Qt.NoModifier, 0), (QtCore.Qt.ShiftModifier, 1)):
            if self.split:
                QtTest.QTest.keyClick(
                    surface, QtCore.Qt.Key_Z, QtCore.Qt.ControlModifier | shift)
            else:  # FreeCAD's own undo
                Gui.runCommand("Std_Redo" if left else "Std_Undo")
            settle()
            self.assertEqual(len(core.references(self.box)), left)
            self.assertIsNotNone(session.edited_sketch())

    def test_pocket_shows_after_ok(self):
        self.convert_edge()
        commands.Convert.stop()
        self.press("OK")
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(self.asm.Document.Name, "Assembly", "HousingLink.Seat.")
        Gui.runCommand("PartDesign_Pocket")
        settle(300)
        # Looking at another file meanwhile must not close the panel.
        mine = Gui.getDocument(self.asm.Document.Name)
        App.newDocument("Other")
        settle(700)
        self.assertTrue(Gui.Control.activeDialog(mine))
        self.assertIsNotNone(mine.getInEdit())
        App.closeDocument("Other")
        Gui.setActiveDocument(mine.Document.Name)
        settle(100)
        self.press("OK")
        settle(700)
        self.assertTrue(self.box.Tip.isDerivedFrom("PartDesign::Pocket"))
        self.assertTrue(self.box.Tip.ViewObject.Visibility)
        self.assertIsNone(Gui.getDocument(self.asm.Document.Name).getInEdit())
        self.assertIsNotNone(session.current)

    def test_size_follows_without_a_refresh(self):
        self.convert_edge()
        session.leave()
        parts.set_od(self.ring, 35)
        self.ring.Document.recompute()  # what closing its sketch does
        settle(300)
        self.assertAlmostEqual(self.seat.ExternalGeo[2].Radius, 17.5, 5)
        shown = self.asm.getSubObject("BearingLink.")
        self.assertAlmostEqual(shown.BoundBox.XLength, 35, 1)

    def test_undo_of_a_size_follows(self):
        self.convert_edge()
        session.leave()
        doc = self.ring.Document
        doc.openTransaction("Outer diameter")
        parts.set_od(self.ring, 35)
        doc.recompute()
        doc.commitTransaction()
        settle(300)
        self.assertAlmostEqual(self.seat.ExternalGeo[2].Radius, 17.5, 5)
        doc.undo()
        settle(300)
        self.assertAlmostEqual(self.seat.ExternalGeo[2].Radius, 16, 5)
        doc.redo()
        settle(300)
        self.assertAlmostEqual(self.seat.ExternalGeo[2].Radius, 17.5, 5)

    def test_undo_of_a_freeze_catches_up_with_the_size(self):
        ref = self.convert_edge()
        session.leave()
        doc = self.box.Document
        with core.transaction("Freeze", doc):
            core.freeze(ref)
        parts.set_od(self.ring, 36)
        self.ring.Document.recompute()
        settle(200)
        self.assertAlmostEqual(self.seat.ExternalGeo[2].Radius, 16, 5)
        doc.undo()
        settle(200)
        self.assertAlmostEqual(self.seat.ExternalGeo[2].Radius, 18, 5)
        self.assertEqual(core.state(ref), core.UP_TO_DATE)

    def test_undo_of_an_update_keeps_the_new_size(self):
        ref = self.convert_edge()
        session.leave()
        doc = self.box.Document
        self.asm.Document.BearingLink.Placement = parts.HOUSING_AT.multiply(
            Placement(Vector(-4, 1, 15), Rotation()))
        commands.update([ref])
        parts.set_od(self.ring, 36)
        self.ring.Document.recompute()
        settle(200)
        doc.undo()
        settle(200)
        circle = self.seat.ExternalGeo[2]
        self.assertAlmostEqual(circle.Center.x, 5, 5)
        self.assertAlmostEqual(circle.Radius, 18, 5)
        self.assertEqual(core.state(ref), core.MOVED)

    # --- dimensions to other parts

    def on_box(self, x, y, z=15):
        return core.frame(self.asm, "HousingLink.").multVec(Vector(x, y, z))

    def start_dimension(self, command="InContext_Dimension"):
        """An open sketch with a loose 8 mm circle, and the Dimension tool on."""
        self.seat.addGeometry(Part.Circle(Vector(-12, -10, 0), Vector(0, 0, 1), 4))
        self.box.Document.recompute()
        self.edit()
        self.open_sketch()
        Gui.runCommand(command)
        settle()
        self.assertIsNotNone(dimension.active)

    hole = (-16, -10)  # on the loose circle
    free = (-20, -20)  # nothing here, on the housing's face

    def place(self, value, at=free):
        """Click empty space and type the value in FreeCAD's box."""
        typed = []

        def answer(tries=100):
            box = QtWidgets.QApplication.activeModalWidget()
            if box is None:
                if tries and not typed:
                    QtCore.QTimer.singleShot(50, lambda: answer(tries - 1))
                return
            field = box.findChild(QtWidgets.QAbstractSpinBox).findChild(QtWidgets.QLineEdit)
            field.selectAll()
            QtTest.QTest.keyClicks(field, value)
            typed.append(box.windowTitle())
            box.accept()

        QtCore.QTimer.singleShot(50, answer)
        self.click(self.on_box(*at))
        settle(100)
        self.assertEqual(len(typed), 1, "no value box")

    def finish_dimension(self):
        surface = self.view.graphicsView().viewport()
        QtTest.QTest.keyClick(surface, QtCore.Qt.Key_Escape)
        settle()
        self.hover(QtCore.QPoint(5, 5))
        self.assertIsNone(dimension.active)
        self.assertIsNotNone(session.edited_sketch())

    def gap(self):
        """Between the loose circle and the bearing's outer edge, in the sketch."""
        circle, ring = self.seat.Geometry[0], self.seat.ExternalGeo[2]
        return circle.Center.distanceToPoint(ring.Center) - circle.Radius - ring.Radius

    def check_gap(self):
        rows = [(c.Type, round(c.Value, 5)) for c in self.seat.Constraints]
        self.assertEqual(rows, [("Distance", 3)])
        self.assertAlmostEqual(self.gap(), 3, 5)
        ref, = core.references(self.box)
        self.assertEqual(self.seat.ExternalGeometry, [(ref, ("Edge3",))])
        self.assertEqual(self.problems, [])
        return ref

    def test_dimension_to_another_part(self):
        self.start_dimension()
        self.click(self.on_box(*self.hole))
        self.click(self.on_ring())
        self.assertEqual(self.hover_text, "Dimension to Bearing, Edge3")
        self.place("3 mm")
        self.finish_dimension()
        self.check_gap()
        self.assertEqual(len(self.seat.Shape.Edges), 1)  # the guide is not in the profile

    def test_dimension_other_part_first(self):
        self.start_dimension()
        self.click(self.on_ring())
        self.click(self.on_box(*self.hole))
        self.place("3 mm")
        self.finish_dimension()
        self.check_gap()

    def test_dimension_follows_size_and_waits_for_moves(self):
        self.start_dimension()
        self.click(self.on_box(*self.hole))
        self.click(self.on_ring())
        self.place("3 mm")
        self.finish_dimension()
        ref = self.check_gap()
        self.close_sketch()
        parts.set_od(self.ring, 35)
        commands.recompute(self.ring, self.box)
        self.assertAlmostEqual(self.seat.ExternalGeo[2].Radius, 17.5, 5)
        self.assertAlmostEqual(self.gap(), 3, 5)
        item = self.asm.Document.BearingLink
        item.Placement = parts.HOUSING_AT.multiply(Placement(Vector(8, 1, 15), Rotation()))
        commands.recompute(self.box)
        self.assertEqual(core.state(ref), core.MOVED)
        self.assertAlmostEqual(self.seat.ExternalGeo[2].Center.x, 5, 5)
        Gui.runCommand("InContext_UpdatePosition")
        self.assertAlmostEqual(self.seat.ExternalGeo[2].Center.x, 8, 5)
        self.assertAlmostEqual(self.gap(), 3, 5)

    def test_dimension_with_the_native_tools(self):
        """FreeCAD's button, and the action behind its menu entry and D key."""
        self.edit()
        self.open_sketch()
        button = next(
            b for b in Gui.getMainWindow().findChildren(QtWidgets.QToolButton)
            if b.isVisible() and b.defaultAction()
            and b.defaultAction().objectName() == "Sketcher_CompDimensionTools")
        action, = Gui.Command.get("Sketcher_Dimension").getAction()
        self.assertEqual(action.shortcut().toString(), "D")
        for start in (button.click, action.trigger):
            start()
            settle()
            self.assertIsNotNone(dimension.active)
            self.finish_dimension()
        Gui.runCommand("Sketcher_CreateLine")  # another tool is left alone
        settle()
        self.assertIsNone(dimension.active)

    def test_two_dimensions_in_a_row(self):
        self.start_dimension()
        self.click(self.on_box(*self.hole))
        self.click(self.on_ring())
        self.place("3 mm")
        x, y = self.seat.Geometry[0].Center.x, self.seat.Geometry[0].Center.y
        self.click(self.on_box(x - self.seat.Geometry[0].Radius, y))
        self.click(self.on_box(-25, 5))  # the housing's own left edge
        self.assertIn("BlockPad in Housing, Edge", self.hover_text)
        self.place("5 mm", (-20, 12))
        self.finish_dimension()
        self.assertEqual(self.problems, [])
        self.assertEqual([round(c.Value, 5) for c in self.seat.Constraints], [3, 5])
        circle = self.seat.Geometry[0]
        self.assertAlmostEqual(self.gap(), 3, 5)
        self.assertAlmostEqual(circle.Center.x - circle.Radius, -20, 5)
        self.assertEqual(len(core.references(self.box)), 1)

    def test_dimension_to_a_point(self):
        """The seam of the ring's outer edge is a vertex."""
        self.start_dimension()
        self.click(self.on_box(-12, -10))  # the circle's centre
        self.click(self.on_ring(angle=0))
        self.assertIn("Bearing, Vertex", self.hover_text)
        self.place("40 mm", (5, -20))
        self.finish_dimension()
        self.assertEqual(self.problems, [])
        self.assertEqual([round(c.Value, 5) for c in self.seat.Constraints], [40])

    def test_dimension_to_an_edge_seen_end_on(self):
        """It is a dot in the sketch. FreeCAD's tool crashes if given one."""
        shape = self.box.Document.BlockPad.Shape
        upright = next(
            f"Edge{i + 1}" for i, e in enumerate(shape.Edges)
            if abs(e.tangentAt(e.FirstParameter).z) > 0.9 and e.BoundBox.XMax < 0 > e.BoundBox.YMax)
        self.start_dimension()
        self.click(self.on_box(-12, -10))
        dimension.active.pick({"SubName": "HousingLink.BlockPad." + upright})
        settle()
        self.place("20 mm", (-20, 5))
        self.finish_dimension()
        self.assertEqual(self.problems, [])
        self.assertEqual([round(c.Value, 5) for c in self.seat.Constraints], [20])
        (_, (corner,)), = self.seat.ExternalGeometry
        self.assertTrue(corner.startswith("Vertex"))

    def test_cancelled_dimension_leaves_nothing(self):
        self.start_dimension()
        self.click(self.on_box(*self.hole))
        self.click(self.on_ring())
        self.assertEqual(len(core.references(self.box)), 1)
        QtTest.QTest.keyClick(self.view.graphicsView().viewport(), QtCore.Qt.Key_Escape)
        settle()
        self.assertIsNotNone(dimension.active)  # the first Esc only drops the picks
        self.finish_dimension()
        self.assertEqual(self.seat.Constraints, [])
        self.assertEqual(self.seat.ExternalGeometry, [])
        self.assertEqual(core.references(self.box), [])
        doc = self.box.Document
        self.assertEqual((doc.UndoNames, doc.RedoNames), ([], []))

    def test_undo_with_the_dimension_tool_on(self):
        self.start_dimension()
        self.click(self.on_box(*self.hole))
        self.click(self.on_ring())
        doc = self.box.Document
        while doc.UndoNames:
            doc.undo()
        settle()
        self.assertIsNone(dimension.active)  # it had a guide that is gone now
        self.assertIsNotNone(session.edited_sketch())
        self.assertEqual(core.references(self.box), [])

    def test_closing_the_sketch_ends_dimensioning(self):
        self.start_dimension()
        self.click(self.on_box(*self.hole))
        self.click(self.on_ring())
        self.close_sketch()
        settle()
        self.assertIsNone(dimension.active)
        self.assertEqual(self.seat.Constraints, [])
        self.assertEqual(core.references(self.box), [])

    def test_dimension_after_undo_of_a_selected_line(self):
        """FreeCAD keeps such a line selected, and its tool crashes on that."""
        self.convert_edge()
        commands.Convert.stop()
        settle()
        self.click(self.on_ring())
        self.assertTrue(Gui.Selection.getSelectionEx("*", 0))
        self.box.Document.undo()
        settle()
        self.assertEqual(Gui.Selection.getSelectionEx("*", 0), [])
        self.box.Document.redo()
        self.seat.addGeometry(Part.LineSegment(Vector(-15, -10, 0), Vector(-5, -10, 0)))
        self.box.Document.recompute()
        self.click(self.on_box(-10, -10))
        self.assertTrue(Gui.Selection.getSelectionEx("*", 0))
        self.seat.delGeometry(0)
        settle()
        self.assertEqual(Gui.Selection.getSelectionEx("*", 0), [])
        Gui.runCommand("InContext_Dimension")
        settle()
        self.assertIsNotNone(dimension.active)
        self.finish_dimension()

    def test_undo_a_dimension(self):
        self.start_dimension()
        self.click(self.on_box(*self.hole))
        self.click(self.on_ring())
        self.place("3 mm")
        self.finish_dimension()
        doc = self.box.Document
        doc.undo()
        self.assertEqual(self.seat.Constraints, [])
        self.assertAlmostEqual(self.seat.Geometry[0].Center.x, -12, 5)
        doc.undo()
        self.assertEqual(core.references(self.box), [])
        self.assertEqual(self.seat.ExternalGeometry, [])
        doc.redo()
        doc.redo()
        settle()
        self.check_gap()

    def test_dimension_after_undoing_what_was_selected(self):
        """FreeCAD's tool crashed when it started with a line that is gone."""
        self.in_sketch()
        self.draw("Sketcher_CreateLine", self.on_box(-20, -20), self.on_box(-5, -18))
        self.finish_drawing()
        self.click(self.on_box(-12.5, -19))
        self.check_undone_selection("Edge1")
        Gui.runCommand("InContext_Convert")
        self.click(self.on_ring())
        commands.Convert.stop()
        Gui.Selection.addSelection(self.seat, "ExternalEdge1")
        self.check_undone_selection("ExternalEdge1")

    def check_undone_selection(self, name):
        picked, = Gui.Selection.getSelectionEx("*")
        self.assertEqual((picked.Object, picked.SubElementNames), (self.seat, (name,)))
        doc = self.box.Document
        while doc.UndoNames:
            doc.undo()
        settle()
        self.assertEqual(Gui.Selection.getSelectionEx("*"), [])
        Gui.Command.get("Sketcher_Dimension").getAction()[0].trigger()
        settle()
        self.assertIsNotNone(dimension.active)
        self.finish_dimension()

    def test_dimension_loop_is_refused(self):
        self.convert_edge()
        session.leave()
        probe = parts.sketch_on_xy(self.ring, "Probe", 7)
        probe.addGeometry(Part.Circle(Vector(0, 0, 0), Vector(0, 0, 1), 4))
        self.ring.Document.recompute()
        self.edit("BearingLink.")
        self.open_sketch("BearingLink.Probe.")
        Gui.runCommand("InContext_Dimension")
        settle()
        count = len(self.ring.Document.Objects)
        self.click(self.on_ring(radius=4))
        self.click(self.on_box(-25, -10))
        self.assertEqual(len(self.problems), 1)
        self.assertIn("Housing depends on Bearing", self.problems[0])
        self.assertEqual(len(self.ring.Document.Objects), count)
        self.assertIsNotNone(dimension.active)

    # --- entering, leaving and choices

    def test_edit_button_toggles(self):
        self.edit()
        button = toolbar._toolbar.buttons["InContext_Edit"]
        toolbar._toolbar.refresh()
        self.assertTrue(button.isChecked())
        self.edit("BearingLink.")  # another part: switch to it
        self.assertEqual(session.current.body, self.ring)
        self.edit("BearingLink.")
        self.assertIsNone(session.current)
        self.edit()
        Gui.Selection.clearSelection()
        Gui.runCommand("InContext_Edit")
        self.assertIsNone(session.current)
        toolbar._toolbar.refresh()
        self.assertFalse(button.isChecked())

    def test_corner_leaves_the_sketch_and_then_the_part(self):
        self.edit()
        self.assertEqual(corner._corner.button.text(), "Exit Part")
        self.assertIn("Housing", corner._corner.label.text())
        self.open_sketch()
        settle(300)
        self.assertEqual(corner._corner.button.text(), "Exit Sketch")
        corner._corner.button.click()
        settle(400)
        self.assertIsNone(session.edited_sketch())
        self.assertIsNotNone(session.current)
        self.assertEqual(corner._corner.button.text(), "Exit Part")
        corner._corner.button.click()
        settle(150)
        self.assertIsNone(session.current)
        self.assertIsNone(corner._corner)

    def test_right_click_entries(self):
        def entries():
            return [e["insert"] for e in menu._manipulator.modifyContextMenu("View")]

        Gui.Selection.clearSelection()
        self.assertEqual(entries(), [])
        Gui.Selection.addSelection(self.asm.Document.Name, self.asm.Name, "HousingLink.")
        self.assertEqual(entries(), ["InContext_Edit"])
        self.edit()
        self.assertEqual(entries(), ["InContext_Exit"])
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(self.asm.Document.Name, self.asm.Name, "BearingLink.")
        self.assertEqual(entries(), ["InContext_Edit", "InContext_Exit"])

    def test_colors_can_be_switched_off(self):
        view = App.ParamGet("User parameter:BaseApp/Preferences/View")
        before = view.GetUnsigned("EditedEdgeColor", 0)
        self.in_sketch()
        ours = view.GetUnsigned("EditedEdgeColor", 0)
        self.assertNotEqual(ours, before)
        menu_ = toolbar._toolbar.buttons["InContext_Edit"].menu()
        choice = next(a for a in menu_.actions() if a.text() == "Blue and black lines")
        choice.trigger()
        self.assertEqual(view.GetUnsigned("EditedEdgeColor", 0), before)
        choice.trigger()
        self.assertEqual(view.GetUnsigned("EditedEdgeColor", 0), ours)

    def test_transparency_choice(self):
        self.edit()
        node = session.current.faded[0][1]
        try:
            toolbar._toolbar._set_fade(50)
            self.assertAlmostEqual(node.transparency[0], 0.5, 5)
            self.edit()
            self.edit()
            self.assertAlmostEqual(session.current.faded[0][1].transparency[0], 0.5, 5)
        finally:
            toolbar._toolbar._set_fade(75)

    def test_no_external_references(self):
        self.in_sketch()
        Gui.runCommand("InContext_NoReferences")
        try:
            Gui.runCommand("InContext_Convert")
            self.click(self.on_ring())
            self.assertEqual(self.hover_text, "Copy from Bearing, Edge3")
            self.click(self.on_ring())  # not a second one on top
            commands.Convert.stop()
            self.assertEqual(self.seat.GeometryCount, 1)
            self.assertAlmostEqual(self.seat.Geometry[0].Radius, 16, 5)
            self.assertFalse(self.seat.getConstruction(0))
            self.draw("Sketcher_CreateLine", self.on_ring(radius=10, angle=2),
                      self.on_box(-20, -20))
            self.finish_drawing()
            start = self.seat.Geometry[1].StartPoint
            self.assertAlmostEqual(start.distanceToPoint(Vector(5, 3, 0)), 10, 0)
            self.assertEqual(self.seat.ExternalGeometry, [])
            self.assertEqual(core.references(self.box), [])
            Gui.runCommand("InContext_Dimension")
            settle()
            self.click(self.on_ring(radius=10))
            self.assertIn("No External References", self.problems.pop())
            self.assertEqual(core.references(self.box), [])
        finally:
            Gui.runCommand("InContext_NoReferences")
        self.assertTrue(settings.linking())

    def test_panel_lists_every_part(self):
        self.convert_edge()
        session.leave()
        Gui.Selection.clearSelection()
        view = panel._get()
        view.show()
        view.refresh()
        part, = (view.table.topLevelItem(i) for i in range(view.table.topLevelItemCount()))
        self.assertEqual((part.text(0), part.childCount()), ("Housing", 1))
        row = part.child(0)
        self.assertEqual((row.text(0), row.text(1)), ("Bearing", core.UP_TO_DATE))
        view.show_source(row)
        self.assertEqual(session.selected_part()[2], self.ring)
        view.hide()

    # --- features made in context

    def feature(self, command, element="Seat."):
        """Start a feature on something of the edited part. Returns its undo file."""
        doc = self.box.Document
        if not self.seat.Geometry:
            self.seat.addGeometry(Part.Circle(Vector(-15, -15, 0), Vector(0, 0, 1), 5))
            doc.recompute()
        self.edit()
        doc.clearUndos()
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(
            self.asm.Document.Name, self.asm.Name, "HousingLink." + element)
        Gui.runCommand(command)
        settle(400)
        return doc

    def up_to_face(self):
        """Set the open dialog to Up to face, and wait for a face."""
        mode = next(w for w in Gui.getMainWindow().findChildren(QtWidgets.QComboBox)
                    if w.objectName() == "changeMode" and w.isVisible())
        mode.setCurrentIndex(mode.findText("Up to face"))
        settle(500)
        self.view.viewIsometric()
        settle(150)

    def names(self):
        return [obj.Name for obj in self.box.Group]

    def test_cancel_removes_the_feature(self):
        before = self.names()
        for command, element in (("PartDesign_Pad", "Seat."), ("PartDesign_Fillet", "BlockPad.Edge5")):
            doc = self.feature(command, element)
            self.assertNotEqual(self.names(), before)
            self.press("Cancel")
            settle(500)
            self.assertEqual(self.names(), before)
            self.assertEqual(doc.UndoNames, [])
            session.leave()

    def test_leaving_with_a_feature_open_ends_its_step(self):
        doc = self.feature("PartDesign_Pad")
        session.leave()
        settle(300)
        self.assertEqual(doc.UndoNames, ["Make Pad"])
        self.assertEqual(doc.getBookedTransactionID(), 0)
        self.assertEqual(self.asm.Document.getBookedTransactionID(), 0)

    def test_undo_and_redo_buttons(self):
        self.convert_edge()
        commands.Convert.stop()
        settle(300)
        undo, redo = (
            next(b for b in Gui.getMainWindow().findChildren(QtWidgets.QToolButton)
                 if b.isVisible() and b.defaultAction() and b.defaultAction().data() == name)
            for name in ("Std_Undo", "Std_Redo"))
        for button, left in ((undo, 0), (redo, 1)):
            self.assertTrue(button.isEnabled())
            QtTest.QTest.mouseClick(button, QtCore.Qt.LeftButton)
            settle(300)
            self.assertEqual(len(self.seat.ExternalGeometry), left)

    def test_feature_is_one_undo_step(self):
        before = self.names()
        doc = self.feature("PartDesign_Pocket")
        self.press("OK")
        settle(500)
        self.assertEqual(doc.UndoNames, ["Make Pocket"])
        self.assertEqual(doc.getBookedTransactionID(), 0)
        doc.undo()
        settle()
        self.assertEqual(self.names(), before)
        doc.redo()
        settle()
        self.assertIn("Pocket", self.names())
        self.assertTrue(self.box.Tip.isValid())

    def test_pad_up_to_a_face_of_another_part(self):
        doc = self.feature("PartDesign_Pad")
        self.up_to_face()
        self.click(self.on_ring(radius=13, angle=0.5, z=7))
        self.assertEqual(self.hover_text, "Up to Bearing, Face4")
        self.press("OK")
        settle(500)
        self.assertEqual(doc.UndoNames, ["Make Pad"])
        self.assertAlmostEqual(self.box.Shape.BoundBox.ZMax, 22, 5)
        ring = next(o for o in self.ring.Group if o.TypeId == "PartDesign::Pad")
        ring.Length = 10
        commands.recompute(self.ring)
        settle(300)
        self.assertAlmostEqual(self.box.Shape.BoundBox.ZMax, 25, 5)
        doc.undo()

    def test_cancel_up_to_a_face_leaves_no_link(self):
        before = self.names()
        self.feature("PartDesign_Pad")
        self.up_to_face()
        self.click(self.on_ring(radius=13, angle=0.5, z=7))
        self.assertEqual(len(core.references(self.box)), 1)
        self.press("Cancel")
        settle(500)
        self.assertEqual(self.names(), before)
        self.assertEqual(core.references(self.box), [])

    def test_up_to_a_face_without_external_references(self):
        self.feature("PartDesign_Pad")
        self.up_to_face()
        settings.set_linking(False)
        try:
            self.click(self.on_ring(radius=13, angle=0.5, z=7))
            self.assertIn("No External References", self.problems.pop())
            self.assertEqual(core.references(self.box), [])
        finally:
            settings.set_linking(True)
            self.press("Cancel")
            settle(500)

    # --- drawing tools

    def draw(self, tool, *points):
        """Start one of FreeCAD's drawing tools like its button does, and click."""
        action, = Gui.Command.get(tool).getAction()
        action.trigger()
        settle()
        self.assertIsNotNone(snapping.active)
        for point in points:
            self.click(point)

    def finish_drawing(self):
        surface = self.view.graphicsView().viewport()
        for _ in range(3):  # the first can end the shape, the next the tool
            if snapping.active:
                QtTest.QTest.keyClick(surface, QtCore.Qt.Key_Escape)
                settle()
                self.hover(QtCore.QPoint(5, 5))
        self.assertIsNone(snapping.active)
        self.assertIsNotNone(session.edited_sketch())
        self.assertEqual(self.problems, [])

    def in_sketch(self):
        self.edit()
        self.open_sketch()

    def snaps(self):
        """Constraints between the drawing and the first guide."""
        return [(c.Type, c.First, c.FirstPos, c.SecondPos)
                for c in self.seat.Constraints if c.Second == -3]

    def check_untouched(self):
        self.assertEqual(self.seat.Geometry, [])
        self.assertEqual(self.seat.Constraints, [])
        self.assertEqual(self.seat.ExternalGeometry, [])
        self.assertEqual(core.references(self.box), [])

    def test_line_snaps_to_another_part(self):
        self.in_sketch()
        self.draw("Sketcher_CreateLine", self.on_ring())
        self.assertEqual(self.hover_text, "Snap to Bearing, Edge3")
        self.click(self.on_box(-20, -20))
        self.finish_drawing()
        self.assertEqual(self.snaps(), [("PointOnObject", 0, 1, 0)])
        ref, = core.references(self.box)
        self.assertEqual(self.seat.ExternalGeometry, [(ref, ("Edge3",))])
        line, ring = self.seat.Geometry[0], self.seat.ExternalGeo[2]
        self.assertAlmostEqual(line.StartPoint.distanceToPoint(ring.Center), 16, 5)
        self.close_sketch()
        parts.set_od(self.ring, 36)
        self.ring.Document.recompute()
        settle(100)
        line, ring = self.seat.Geometry[0], self.seat.ExternalGeo[2]
        self.assertAlmostEqual(line.StartPoint.distanceToPoint(ring.Center), 18, 5)

    def test_line_ends_on_another_part(self):
        self.in_sketch()
        self.draw("Sketcher_CreateLine", self.on_box(-20, -20), self.on_ring(angle=2))
        self.finish_drawing()
        (kind, line, end, _), = self.snaps()
        self.assertIn(kind, ("PointOnObject", "Tangent"))  # depends on the direction
        self.assertEqual((line, end), (0, 2))

    def test_line_snaps_by_dragging(self):
        self.in_sketch()
        self.draw("Sketcher_CreateLine")
        surface = self.view.graphicsView().viewport()
        start, end = self.on_screen(self.on_ring()), self.on_screen(self.on_box(-20, -20))
        left, none = QtCore.Qt.LeftButton, QtCore.Qt.NoButton
        self.hover(start)
        for kind, where, button, buttons in (
                (QtCore.QEvent.MouseButtonPress, start, left, left),
                (QtCore.QEvent.MouseMove, end, none, left),
                (QtCore.QEvent.MouseButtonRelease, end, left, none)):
            QtWidgets.QApplication.sendEvent(surface, QtGui.QMouseEvent(
                kind, QtCore.QPointF(where), QtCore.QPointF(surface.mapToGlobal(where)),
                button, buttons, QtCore.Qt.NoModifier))
            settle()
        if not self.seat.Geometry:
            self.click(self.on_box(-20, -20))
        self.finish_drawing()
        self.assertEqual(self.snaps(), [("PointOnObject", 0, 1, 0)])

    def test_line_snaps_in_a_tilted_view(self):
        self.in_sketch()
        self.view.viewIsometric()
        settle(100)
        self.draw("Sketcher_CreateLine", self.on_ring(angle=0.2), self.on_box(-20, -20))
        self.finish_drawing()
        self.assertEqual(self.snaps(), [("PointOnObject", 0, 1, 0)])
        start = core.frame(self.asm, "HousingLink.").multVec(
            self.seat.Geometry[0].StartPoint + Vector(0, 0, 15))
        aimed = self.on_ring(angle=0.2)
        self.assertLess(math.hypot(start.x - aimed.x, start.y - aimed.y), 0.5)

    def rail(self):
        """A 10 mm block on the housing, with straight edges at the top."""
        rail = parts.housing(self.box.Document, "Rail", size=10, height=5)
        self.box.Document.recompute()
        if not self.split:
            rail.ViewObject.Visibility = False
        place = core.frame(self.asm, "HousingLink.")
        spot = App.Placement(place.multVec(Vector(-15, -14, 15)), place.Rotation)
        parts.link(self.asm, rail, "RailLink", spot)
        self.asm.Document.recompute()

    def test_line_snaps_to_the_middle_and_to_a_corner(self):
        self.rail()
        self.in_sketch()
        self.draw("Sketcher_CreateLine", self.on_box(-15, -9, 20), self.on_box(-20, 9, 20))
        self.finish_drawing()
        middle, = (c for c in self.seat.Constraints if c.Type == "Symmetric")
        self.assertEqual((middle.First, middle.Second, middle.Third, middle.ThirdPos),
                         (-3, -3, 0, 1))
        self.draw("Sketcher_CreateLine", self.on_box(-10, -19, 20), self.on_box(8, -21, 20))
        self.finish_drawing()
        corner, = (c for c in self.seat.Constraints if c.Type == "Coincident")
        self.assertEqual((corner.First, corner.FirstPos), (1, 1))
        self.assertLess(corner.Second, -2)
        start = self.seat.Geometry[1].StartPoint
        self.assertLess(start.distanceToPoint(Vector(-10, -19, 0)), 1e-5)

    def test_circle_snaps_to_another_part(self):
        self.in_sketch()
        self.draw("Sketcher_CreateCircle", self.on_ring(), self.on_box(20, -15))
        self.finish_drawing()
        self.assertEqual(self.snaps(), [("PointOnObject", 0, 3, 0)])

    def test_circle_snaps_to_the_center_of_a_round_edge(self):
        self.in_sketch()
        middle = self.on_ring(radius=0)
        self.draw("Sketcher_CreateCircle")
        marks_ = snapping.active.marks
        self.hover(QtCore.QPoint(5, 5))
        self.assertEqual(marks_.crosses, {})
        self.hover(self.on_screen(middle) + QtCore.QPoint(20, 0))  # it shows from nearby
        (_, cross), = marks_.crosses.values()
        self.assertTrue(cross.isVisible())
        off = cross.pos() + cross.spot - self.on_screen(middle)
        self.assertLessEqual(off.manhattanLength(), 2)
        self.assertIsNone(marks_.target)
        self.hover(self.on_screen(middle))  # without touching its edge first
        self.assertEqual(marks_.target[1].text, "Center")
        self.click(middle)
        self.assertEqual(self.hover_text, "Snap to the center of Bearing, Edge3")
        self.click(self.on_box(20, -15))
        self.finish_drawing()
        self.assertIn(("Coincident", 0, 3, 3), self.snaps())
        surface = self.view.graphicsView().viewport()
        self.assertEqual([w for w in surface.children() if type(w) is marks.Mark], [])
        self.assertLess(self.seat.Geometry[0].Center.distanceToPoint(Vector(5, 3, 0)), 1e-5)

    def test_the_round_edge_touched_last_gives_the_center(self):
        self.in_sketch()
        self.draw("Sketcher_CreateCircle")
        for radius in (10, 16, 10):
            self.hover(self.on_screen(self.on_ring(radius=radius)))
            edge = Gui.getMainWindow().statusBar().currentMessage()[len("Snap to "):]
            self.hover(self.on_screen(self.on_ring(radius=0)))
            self.assertEqual(
                Gui.getMainWindow().statusBar().currentMessage(), "Snap to the center of " + edge)
        self.finish_drawing()

    def test_circle_snaps_to_corners_and_middles(self):
        self.rail()
        self.in_sketch()
        for spot, word, kind, rim in (((-10, -19, 20), "Corner", "Coincident", (-6, -21)),
                                      ((-15, -9, 20), "Middle", "Symmetric", (-16, -5)),
                                      ((-10, -12, 20), "On edge", "PointOnObject", (-7, -11))):
            self.draw("Sketcher_CreateCircle")
            self.hover(self.on_screen(self.on_box(*spot)))
            self.assertEqual(snapping.active.marks.target[1].text, word)
            before = len(self.seat.Constraints)
            self.click(self.on_box(*spot))
            self.click(self.on_box(*rim, 20))
            self.finish_drawing()
            self.assertIn(kind, [c.Type for c in self.seat.Constraints[before:]])
            self.assertLess(
                self.seat.Geometry[-1].Center.distanceToPoint(Vector(*spot[:2], 0)), 0.3)

    def test_hidden_center_is_not_offered(self):
        """A round edge covered by another part."""
        lid = parts.housing(self.box.Document, "Lid", size=50, height=5)
        self.box.Document.recompute()
        if not self.split:
            lid.ViewObject.Visibility = False
        place = core.frame(self.asm, "HousingLink.")
        spot = App.Placement(place.multVec(Vector(0, 0, 40)), place.Rotation)
        parts.link(self.asm, lid, "LidLink", spot)
        self.asm.Document.recompute()
        self.in_sketch()
        self.draw("Sketcher_CreateCircle")
        self.hover(self.on_screen(self.on_ring(radius=0)))
        self.assertIsNone(snapping.active.marks.target)
        self.assertEqual(snapping.active.marks.crosses, {})
        self.finish_drawing()

    # --- lines in line with an edge

    def line(self, *spots, tool="Sketcher_CreateLine"):
        """Draw over the rail's plane. Returns the constraints this makes."""
        before = len(self.seat.Constraints)
        self.draw(tool, *(self.on_box(x, y, 20) for x, y in spots))
        self.finish_drawing()
        self.assertEqual(self.seat.RedundantConstraints, [])
        self.assertEqual(self.seat.PartiallyRedundantConstraints, [])
        return [c.Type for c in self.seat.Constraints[before:]]

    def check_in_line(self, y=-9):
        line = self.seat.Geometry[-1]
        self.assertAlmostEqual(line.StartPoint.y, y, 5)
        self.assertAlmostEqual(line.EndPoint.y, y, 5)

    def test_line_gets_in_line_with_an_edge(self):
        self.rail()  # its upper edge goes from (-20, -9) to (-10, -9)
        self.in_sketch()
        for spots, wanted in (
                (((-17, -9), (10, -9.6)), ["Tangent"]),  # from the edge and past its end
                (((1, -9.1), (18, -9.4)), ["Tangent"]),  # where the edge would go on
                (((-10, -9), (10, -9.4)), ["Coincident", "PointOnObject"]),  # from its corner
                (((-17, -9), (24.9, -9.5)), ["PointOnObject", "Tangent"])):  # to another edge
            with self.subTest(spots):
                self.assertEqual(self.line(*spots), wanted)
                self.assertTrue(self.hover_text.startswith("Collinear with Rail, "))
                self.check_in_line()
                self.undo_all()

    def test_line_shows_that_it_is_in_line(self):
        self.rail()
        self.in_sketch()
        self.draw("Sketcher_CreateLine", self.on_box(-17, -9, 20))
        self.hover(self.on_screen(self.on_box(10, -9.6, 20)))
        point, mark = snapping.active.marks.target
        self.assertEqual(mark.text, "Collinear")
        self.assertAlmostEqual(
            core.frame(self.asm, "HousingLink.").inverse().multVec(point).y, -9, 4)
        self.finish_drawing()
        self.check_untouched()

    def test_line_that_is_not_in_line(self):
        self.rail()
        self.in_sketch()
        for spots in (((1, -9), (18, -7.8)),  # 4 degrees
                      ((1, -13), (18, -13.2))):  # parallel, but 4 mm off
            with self.subTest(spots):
                self.assertNotIn("Tangent", self.line(*spots))
                self.assertNotIn("Collinear", self.hover_text)
                self.undo_all()
        self.seat.ViewObject.Autoconstraints = False
        try:
            self.assertEqual(self.line((-17, -9), (10, -9.3)), [])
        finally:
            self.seat.ViewObject.Autoconstraints = True

    def test_polyline_gets_in_line(self):
        self.rail()
        self.in_sketch()
        kinds = self.line((18, 10), (18, -9.2), (1, -9.3), tool="Sketcher_CreatePolyline")
        self.assertIn("Tangent", kinds)
        self.assertEqual(len(self.seat.Geometry), 2)
        self.check_in_line()
        self.undo_all()

    def test_cancelled_line_is_forgotten(self):
        self.rail()
        self.in_sketch()
        self.draw("Sketcher_CreateLine", self.on_box(-17, -9, 20))
        lines = snapping.active.lines
        self.assertIsNotNone(lines.start)
        QtTest.QTest.keyClick(self.view.graphicsView().viewport(), QtCore.Qt.Key_Escape)
        settle()
        self.assertIsNone(lines.start)
        self.finish_drawing()
        self.check_untouched()

    def test_line_follows_the_edge(self):
        self.rail()
        self.in_sketch()
        self.line((-17, -9), (10, -9.3))
        self.close_sketch()
        link = self.asm.Document.RailLink
        link.Placement = link.Placement.multiply(Placement(Vector(0, 2, 0), Rotation()))
        commands.recompute(self.box)
        self.check_in_line()
        Gui.runCommand("InContext_UpdatePosition")
        self.check_in_line(y=-7)

    # --- constraints to other parts, without converting anything

    def with_shapes(self):
        """The open sketch with a loose line, 0, and a loose circle, 1."""
        self.seat.addGeometry([
            Part.LineSegment(Vector(-20, -20, 0), Vector(-5, -22, 0)),
            Part.Circle(Vector(18, -18, 0), Vector(0, 0, 1), 3)])
        self.seat.Document.recompute()
        self.seat.Document.clearUndos()
        self.in_sketch()
        return self.on_box(-12.5, -21), self.on_box(21, -18), self.on_box(18, -18)

    def constrain(self, tool):
        action, = Gui.Command.get(tool).getAction()
        action.trigger()
        settle(100)

    def made(self):
        return [(c.Type, c.First, c.FirstPos, c.Second, c.SecondPos)
                for c in self.seat.Constraints]

    def pairs(self):
        line, circle, center = self.with_shapes()
        ring, middle = self.on_ring(angle=4), self.on_ring(radius=0)
        return (
            ("Sketcher_ConstrainTangent", line, ring, ("Tangent", 0, 0, -3, 0)),
            ("Sketcher_ConstrainEqual", circle, ring, ("Equal", 1, 0, -3, 0)),
            ("Sketcher_ConstrainPerpendicular", line, ring, ("Perpendicular", -3, 0, 0, 0)),
            ("Sketcher_ConstrainCoincidentUnified", center, middle, ("Coincident", 1, 3, -3, 3)),
            ("Sketcher_ConstrainCoincidentUnified", center, ring, ("PointOnObject", 1, 3, -3, 0)),
            ("Sketcher_ConstrainHorizontal", center, middle, ("Horizontal", 1, 3, -3, 3)),
        )

    def undo_all(self):
        doc = self.seat.Document
        Gui.Selection.clearSelection()
        settle(400)
        while doc.UndoNames:
            doc.undo()
        settle(100)
        self.assertEqual(self.made(), [])
        self.assertEqual(self.seat.ExternalGeometry, [])
        self.assertEqual(core.references(self.box), [])

    def test_constraint_tool_takes_other_parts(self):
        for tool, first, second, wanted in self.pairs():
            with self.subTest(tool):
                self.constrain(tool)
                self.assertIsInstance(snapping.active, snapping.Constrainer)
                self.click(first)
                self.click(second)
                self.assertEqual(self.made(), [wanted])
                self.finish_drawing()
                self.assertEqual(len(self.seat.ExternalGeometry), 1)
                self.undo_all()

    def test_select_then_constrain(self):
        for tool, first, second, wanted in self.pairs():
            with self.subTest(tool):
                self.click(first)
                self.click(second)
                self.assertRegex(self.hover_text, "^Select .*Bearing, Edge3")
                self.constrain(tool)
                self.assertEqual(self.made(), [wanted])
                settle(400)
                self.assertEqual(len(self.seat.ExternalGeometry), 1)
                self.assertIsNone(snapping.active)
                self.undo_all()

    def test_a_tool_takes_over_the_label(self):
        self.in_sketch()
        self.click(self.on_ring())
        self.draw("Sketcher_CreateCircle")
        self.hover(self.on_screen(self.on_ring(radius=10)))
        surface = self.view.graphicsView().viewport()
        shown = [w.text for w in surface.children()
                 if type(w) is marks.Mark and w.isVisible() and w.text]
        self.assertEqual(shown, ["On edge"])
        self.finish_drawing()

    def test_coincident_with_a_middle(self):
        self.rail()
        line, _, center = self.with_shapes()
        middle = self.on_box(-15.4, -9, 20)  # near it is enough
        tool = "Sketcher_ConstrainCoincidentUnified"
        for spots, wanted, at in (
                ((center, middle), (-3, 1, -3, 2, 1, 3), (-15, -9)),
                ((middle, center), (-3, 1, -3, 2, 1, 3), (-15, -9)),
                ((center, line), (0, 1, 0, 2, 1, 3), None),  # of the sketch's own line
                ((line, self.on_ring(radius=0)), (0, 1, 0, 2, -3, 3), None)):
            for tool_first in (False, True):
                with self.subTest(wanted=wanted, tool_first=tool_first):
                    if tool_first:
                        self.constrain(tool)
                    texts = []
                    for spot in spots:
                        self.click(spot)
                        texts.append(self.hover_text)
                    if not tool_first:
                        self.constrain(tool)
                    settle(100)
                    row, = self.seat.Constraints
                    self.assertEqual(row.Type, "Symmetric")
                    self.assertEqual((row.First, row.FirstPos, row.Second, row.SecondPos,
                                      row.Third, row.ThirdPos), wanted)
                    self.assertTrue(any("the middle of" in text for text in texts), texts)
                    if at:
                        off = self.seat.Geometry[1].Center.distanceToPoint(Vector(*at, 0))
                        self.assertLess(off, 1e-5)
                    if tool_first:
                        self.finish_drawing()
                    self.seat.Document.undo()  # it is one step
                    settle(100)
                    self.assertEqual(self.made(), [])
                    self.undo_all()

    def test_coincident_away_from_the_middle(self):
        self.rail()
        _, _, center = self.with_shapes()
        tool = "Sketcher_ConstrainCoincidentUnified"
        self.click(center)
        self.click(self.on_box(-18, -9, 20))
        self.constrain(tool)
        settle(100)
        self.assertEqual(self.made(), [("PointOnObject", 1, 3, -3, 0)])
        self.undo_all()
        # Picked at the middle, given up, and picked again somewhere else.
        self.click(self.on_box(-15, -9, 20))
        self.click(self.on_box(-22, 20))
        settle(700)
        self.click(center)
        self.click(self.on_box(-18, -9, 20))
        self.constrain(tool)
        settle(100)
        self.assertEqual(self.made(), [("PointOnObject", 1, 3, -3, 0)])

    def test_other_constraints_take_the_whole_edge_at_its_middle(self):
        self.rail()
        line, _, _ = self.with_shapes()
        self.click(line)
        self.click(self.on_box(-15, -9, 20))
        self.constrain("Sketcher_ConstrainParallel")
        self.assertEqual(self.made(), [("Parallel", 0, 0, -3, 0)])

    def test_line_ends_on_a_middle(self):
        self.rail()
        self.in_sketch()
        self.draw("Sketcher_CreateLine", self.on_box(-20, 9, 20), self.on_box(-15.4, -9, 20))
        self.assertIn("the middle of Rail", self.hover_text)
        self.finish_drawing()
        self.assertIn("Symmetric", [c.Type for c in self.seat.Constraints])
        self.assertLess(self.seat.Geometry[0].EndPoint.distanceToPoint(Vector(-15, -9, 0)), 1e-5)

    def test_constraints_with_straight_edges_and_corners(self):
        self.rail()
        line, _, center = self.with_shapes()
        edge, corner = self.on_box(-12, -9, 20), self.on_box(-10, -19, 20)
        for tool, spots, kind in (
                ("Sketcher_ConstrainParallel", (line, edge), "Parallel"),
                ("Sketcher_ConstrainCoincidentUnified", (center, corner), "Coincident"),
                ("Sketcher_ConstrainSymmetric",
                 (self.on_box(-20, -20), self.on_box(-5, -22), corner), "Symmetric")):
            for tool_first in (False, True):
                with self.subTest(tool, tool_first=tool_first):
                    if tool_first:
                        self.constrain(tool)
                    for spot in spots:
                        self.click(spot)
                    if not tool_first:
                        self.constrain(tool)
                    row, = self.seat.Constraints
                    self.assertEqual(row.Type, kind)
                    ends = row.First, row.Second, row.Third
                    self.assertTrue(any(-1000 < n < -2 for n in ends), ends)  # another part
                    if tool_first:
                        self.finish_drawing()
                    self.undo_all()

    def test_select_other_part_first(self):
        line, _, _ = self.with_shapes()
        self.click(self.on_ring(angle=4))
        self.click(line)
        self.constrain("Sketcher_ConstrainTangent")
        self.assertEqual(self.made(), [("Tangent", -3, 0, 0, 0)])

    def test_constraint_follows_size_and_waits_for_moves(self):
        _, _, center = self.with_shapes()
        self.click(center)
        self.click(self.on_ring(angle=4))
        self.constrain("Sketcher_ConstrainCoincidentUnified")
        self.close_sketch()

        def off():
            circle, ring = self.seat.Geometry[1], self.seat.ExternalGeo[2]
            return circle.Center.distanceToPoint(ring.Center) - ring.Radius
        parts.set_od(self.ring, 36)
        commands.recompute(self.ring, self.box)
        self.assertAlmostEqual(self.seat.ExternalGeo[2].Radius, 18, 5)
        self.assertAlmostEqual(off(), 0, 5)
        item = self.asm.Document.BearingLink
        item.Placement = parts.HOUSING_AT.multiply(Placement(Vector(8, 1, 15), Rotation()))
        commands.recompute(self.box)
        self.assertAlmostEqual(self.seat.ExternalGeo[2].Center.x, 5, 5)
        Gui.runCommand("InContext_UpdatePosition")
        self.assertAlmostEqual(self.seat.ExternalGeo[2].Center.x, 8, 5)
        self.assertAlmostEqual(off(), 0, 5)

    def selected(self):
        return [n.rpartition(".")[2] for s in Gui.Selection.getSelectionEx("", 0)
                for n in s.SubElementNames]

    def test_deselecting_leaves_nothing(self):
        self.in_sketch()
        self.click(self.on_ring())
        self.assertEqual(self.selected(), ["ExternalEdge1"])
        settle(500)
        self.assertEqual(len(self.seat.ExternalGeometry), 1)  # as long as it is selected
        self.click(self.on_box(-22, 20))
        settle(700)
        self.assertEqual(self.selected(), [])
        self.check_untouched()
        self.assertEqual(self.box.Document.UndoNames, [])
        self.assertEqual(self.box.Document.RedoNames, [])

    def test_closing_with_something_selected_leaves_nothing(self):
        self.in_sketch()
        self.click(self.on_ring())
        self.close_sketch()
        settle(500)
        self.assertIsNone(selecting.active)
        self.check_untouched()

    def test_double_click_selects_once(self):
        self.in_sketch()
        surface = self.view.graphicsView().viewport()
        where = self.on_screen(self.on_ring())
        self.click(self.on_ring())
        left, none = QtCore.Qt.LeftButton, QtCore.Qt.NoButton
        for kind, buttons in ((QtCore.QEvent.MouseButtonDblClick, left),
                              (QtCore.QEvent.MouseButtonRelease, none)):
            QtWidgets.QApplication.sendEvent(surface, QtGui.QMouseEvent(
                kind, QtCore.QPointF(where), QtCore.QPointF(surface.mapToGlobal(where)),
                left, buttons, QtCore.Qt.NoModifier))
        settle(100)
        self.assertEqual(self.selected(), ["ExternalEdge1"])

    def test_selection_box_can_start_on_another_part(self):
        self.with_shapes()
        surface = self.view.graphicsView().viewport()
        start, end = self.on_screen(self.on_ring(angle=-0.5)), self.on_screen(self.on_box(12, -24))
        self.hover(start)
        left, none = QtCore.Qt.LeftButton, QtCore.Qt.NoButton
        steps = [(QtCore.QEvent.MouseButtonPress, start, left, left)]
        steps += [(QtCore.QEvent.MouseMove, start + (end - start) * i / 8, none, left)
                  for i in range(1, 9)]
        steps += [(QtCore.QEvent.MouseButtonRelease, end, left, none)]
        for kind, where, button, buttons in steps:
            QtWidgets.QApplication.sendEvent(surface, QtGui.QMouseEvent(
                kind, QtCore.QPointF(where), QtCore.QPointF(surface.mapToGlobal(where)),
                button, buttons, QtCore.Qt.NoModifier))
            settle(20)
        settle(100)
        self.assertTrue(self.selected())
        self.assertTrue(all("xternal" not in name for name in self.selected()))
        self.assertEqual(self.seat.ExternalGeometry, [])

    def test_constraint_that_would_make_a_loop(self):
        ref = core.add_reference(
            self.asm, self.ring, "BearingLink.", self.box, "HousingLink.")
        self.ring.Document.recompute()
        line, _, _ = self.with_shapes()
        self.click(self.on_ring())  # only the status bar tells why this selects nothing
        self.assertEqual(self.problems, [])
        self.assertEqual(self.selected(), [])
        self.constrain("Sketcher_ConstrainTangent")
        self.click(line)
        self.click(self.on_ring())
        self.assertIn("Bearing depends on Housing", self.problems.pop())
        self.finish_drawing()
        self.assertEqual(self.made(), [])
        self.assertEqual(self.seat.ExternalGeometry, [])
        self.assertEqual(core.references(self.ring), [ref])

    def test_constraints_without_external_references(self):
        line, _, _ = self.with_shapes()
        settings.set_linking(False)
        try:
            self.click(line)
            self.click(self.on_ring())
            settle(100)
            self.assertEqual(self.seat.ExternalGeometry, [])
            Gui.Selection.clearSelection()
            self.constrain("Sketcher_ConstrainTangent")
            self.click(line)
            self.click(self.on_ring())
            self.assertIn("No External References", self.problems.pop())
            self.finish_drawing()
            self.assertEqual(self.made(), [])
        finally:
            settings.set_linking(True)

    def dimension_to_center(self, swap):
        self.start_dimension()
        spots = [self.on_box(-12, -10), self.on_ring(radius=0)]
        for spot in reversed(spots) if swap else spots:
            self.click(spot)
        self.place("30 mm", at=(-22, 20))
        self.finish_dimension()
        row, = self.seat.Constraints
        self.assertAlmostEqual(row.Value, 30, 5)
        self.assertEqual((row.FirstPos, row.SecondPos), (3, 3))
        self.assertEqual({row.First, row.Second}, {0, -3})

    def test_dimension_to_a_center(self):
        self.dimension_to_center(swap=False)

    def test_dimension_from_a_center(self):
        self.dimension_to_center(swap=True)

    def test_dimension_with_what_is_selected(self):
        _, circle, _ = self.with_shapes()
        self.click(circle)
        self.click(self.on_ring())
        self.constrain("Sketcher_Dimension")
        self.assertEqual(dimension.active.picked, {"Edge2", "ExternalEdge1"})
        self.place("3 mm", at=(22, 20))
        self.finish_dimension()
        (kind, first, _, second, _), = self.made()
        self.assertEqual((kind, first, second), ("Distance", 1, -3))

    def test_undo_a_snapped_line(self):
        self.in_sketch()
        self.draw("Sketcher_CreateLine", self.on_ring(), self.on_box(-20, -20))
        self.finish_drawing()
        doc = self.box.Document
        while doc.UndoNames:
            doc.undo()
        settle()
        self.check_untouched()

    def test_undo_halfway_through_a_line(self):
        """The first click is undone, so the next must not finish the line."""
        self.in_sketch()
        self.draw("Sketcher_CreateLine", self.on_ring())
        self.box.Document.undo()
        settle()
        self.assertIsNone(snapping.active)
        self.click(self.on_box(-20, -20))
        self.assertIsNotNone(session.edited_sketch())
        self.check_untouched()

    def test_text_snaps_to_another_part(self):
        """FreeCAD writes the text into the active file, not the sketch's."""
        self.in_sketch()
        self.draw("Sketcher_CreateText", self.on_ring(), self.on_box(-20, -20))
        self.finish_drawing()
        self.assertGreater(len(self.seat.Geometry), 10)
        self.assertEqual(self.seat.MalformedConstraints, [])
        self.assertEqual(self.snaps(), [("PointOnObject", 0, 1, 0)])
        self.assertEqual(App.ActiveDocument, self.asm.Document)

    def test_undo_a_snapped_polyline(self):
        """The polyline tool keeps one undo step open. The link belongs to it."""
        self.in_sketch()
        self.draw("Sketcher_CreatePolyline", self.on_ring(), self.on_box(-20, -20),
                  self.on_box(20, -20))
        self.finish_drawing()
        self.assertEqual(len(self.seat.Geometry), 2)
        self.assertEqual(self.box.Document.UndoNames, ["Add sketch polyline"])
        self.box.Document.undo()
        self.check_untouched()

    def test_cancelled_shapes_leave_nothing(self):
        self.in_sketch()
        for tool in ("Sketcher_CreateLine", "Sketcher_CreatePolyline",
                     "Sketcher_CreateBSpline", "Sketcher_CreateRectangle"):
            with self.subTest(tool):
                self.draw(tool, self.on_ring())
                self.finish_drawing()
                self.check_untouched()
                doc = self.box.Document
                self.assertEqual((doc.UndoNames, doc.RedoNames), ([], []))

    def test_ellipse_leaves_no_malformed_constraint(self):
        self.in_sketch()
        self.draw("Sketcher_CreateEllipseByCenter", self.on_ring(), self.on_box(-20, -20),
                  self.on_ring(angle=2.6))
        self.finish_drawing()
        self.assertEqual(self.seat.MalformedConstraints, [])
        self.assertEqual(self.snaps(), [("PointOnObject", 0, 3, 0)])

    def test_malformed_constraint_to_own_geometry(self):
        """The same without another part. One that was there before stays."""
        self.seat.addGeometry(Part.Circle(Vector(14, -15, 0), Vector(0, 0, 1), 5))
        self.box.Document.recompute()
        self.in_sketch()
        self.draw("Sketcher_CreateEllipseByCenter", self.on_box(-12, -11.3),
                  self.on_box(19, -15), self.on_box(-14, -21))
        self.finish_drawing()
        self.assertGreater(len(self.seat.Geometry), 1)
        self.assertEqual(self.seat.MalformedConstraints, [])

    def test_polyline_after_a_cancelled_line(self):
        """The polyline tool has its undo step open while the line tool ends."""
        self.in_sketch()
        for points in ((), (self.on_box(-20, -20), self.on_box(20, -20))):
            self.draw("Sketcher_CreateLine", self.on_ring())
            self.draw("Sketcher_CreatePolyline", *points)
            self.finish_drawing()
            settle(300)
            self.assertEqual(core.references(self.box), [])
            self.assertEqual(self.seat.ExternalGeometry, [])
        self.assertEqual(len(self.seat.Geometry), 1)
        self.assertIn("Add sketch polyline", self.box.Document.UndoNames)

    def test_no_snapping_without_auto_constraints(self):
        self.in_sketch()
        self.seat.ViewObject.Autoconstraints = False
        self.draw("Sketcher_CreateLine", self.on_ring(), self.on_box(-20, -20))
        self.finish_drawing()
        self.assertEqual(len(self.seat.Geometry), 1)
        self.assertEqual(self.seat.ExternalGeometry, [])

    def test_snapping_survives_the_construction_button_only(self):
        self.in_sketch()
        self.draw("Sketcher_CreateLine", self.on_ring())
        Gui.Command.get("Sketcher_ToggleConstruction").getAction()[0].trigger()
        settle()
        self.assertIsNotNone(snapping.active)
        self.click(self.on_box(-20, -20))
        self.assertTrue(self.seat.getConstruction(0))
        self.assertEqual(self.snaps(), [("PointOnObject", 0, 1, 0)])
        Gui.Command.get("Sketcher_Trimming").getAction()[0].trigger()
        settle()
        self.assertIsNone(snapping.active)

    def test_snapping_would_make_a_loop(self):
        """The line is still drawn, without a link and without a message box."""
        ref = core.add_reference(
            self.asm, self.ring, "BearingLink.", self.box, "HousingLink.")
        self.ring.Document.recompute()
        self.in_sketch()
        self.draw("Sketcher_CreateLine", self.on_ring(), self.on_box(-20, -20))
        self.finish_drawing()
        self.assertEqual(len(self.seat.Geometry), 1)
        self.assertEqual(self.seat.ExternalGeometry, [])
        self.assertEqual(core.references(self.ring), [ref])

    def test_sketch_colors(self):
        names = ("EditedEdgeColor", "FullyConstrainedColor", "FullyConstraintElementColor",
                 "BackgroundColor")
        before = [VIEW.GetUnsigned(n, 0) for n in names]
        theme = [0x495057FF, 0x2F9E44FF, 0x2F9E44FF, 0xF7F7F7FF]
        try:
            for name, color in zip(names, theme):
                VIEW.SetUnsigned(name, color)
            self.in_sketch()
            self.assertEqual([VIEW.GetUnsigned(n, 0) for n in names[:3]],
                             [0x0000FFFF, 0x000000FF, 0x000000FF])
            self.close_sketch()
            self.assertEqual([VIEW.GetUnsigned(n, 0) for n in names], theme)
            colors.OWN.SetBool(colors.SWITCH, False)
            self.open_sketch()
            self.assertEqual([VIEW.GetUnsigned(n, 0) for n in names], theme)
        finally:
            colors.OWN.RemBool(colors.SWITCH)
            for name, color in zip(names, before):
                VIEW.SetUnsigned(name, color)

    def test_sketch_colors_on_a_gradient(self):
        """Then FreeCAD does not show the plain background colour."""
        values = {"BackgroundColor": 0x141414FF, "BackgroundColor2": 0xF0F0F0FF,
                  "BackgroundColor3": 0xD0D0D0FF}
        before = {n: VIEW.GetUnsigned(n, 0) for n in values}
        gradient = VIEW.GetBool("Gradient", False)
        try:
            for name, color in values.items():
                VIEW.SetUnsigned(name, color)
            for on, blue in ((False, 0x5CA8FFFF), (True, 0x0000FFFF)):
                VIEW.SetBool("Gradient", on)
                self.assertEqual(colors._wanted()["EditedEdgeColor"], blue)
        finally:
            VIEW.SetBool("Gradient", gradient)
            for name, color in before.items():
                VIEW.SetUnsigned(name, color)

    def test_convert_and_dimension_take_turns(self):
        self.start_dimension()
        Gui.runCommand("InContext_Convert")
        settle()
        self.assertIsNone(dimension.active)
        self.assertIsNotNone(commands.Convert.active)
        Gui.runCommand("Sketcher_Dimension")
        dimension.begin_soon()
        settle()
        self.assertIsNone(commands.Convert.active)
        self.assertIsNotNone(dimension.active)

    def test_guide_used_by_a_dimension_survives_saving(self):
        self.start_dimension()
        self.click(self.on_box(*self.hole))
        self.click(self.on_ring())
        self.place("3 mm")
        self.finish_dimension()
        self.close_sketch()
        doc = self.box.Document
        doc.saveAs(doc.FileName or os.path.join(self.folder, "one.FCStd"))
        copy = shutil.copy(doc.FileName, os.path.join(self.folder, "copy.FCStd"))
        again = App.openDocument(copy, hidden=True, temporary=True)
        self.assertEqual([c.Value for c in again.Seat.Constraints], [3])
        self.assertEqual(len(again.Seat.ExternalGeometry), 1)

    # --- leaving

    def look(self):
        """Everything Exit Context has to put back."""
        shown = {}
        for doc in App.listDocuments().values():
            for obj in doc.Objects:
                view = obj.ViewObject
                shown[doc.Name, obj.Name] = (
                    view.Visibility, view.RootNode.getNumChildren(),
                    getattr(view, "Transparency", None), getattr(view, "OverrideMaterial", None))
        return shown, self.view.getActiveObject("pdbody"), Gui.activeWorkbench().name()

    def test_exit_restores_everything(self):
        self.asm.Document.BearingLink.ViewObject.OverrideMaterial = True
        before = self.look()
        self.edit()
        self.assertEqual(self.view.getActiveObject("pdbody"), self.box)
        self.assertNotEqual(self.look()[0], before[0])
        self.open_sketch()
        Gui.runCommand("InContext_Convert")
        Gui.runCommand("InContext_Exit")
        settle()
        self.assertFalse(Gui.Control.activeDialog())
        self.assertEqual(self.look(), before)

    def test_exit_restores_a_hidden_part_and_the_old_body(self):
        self.asm.Document.HousingLink.ViewObject.Visibility = False
        self.view.setActiveObject("pdbody", self.asm, "BearingLink.")
        before = self.look()
        self.edit()
        self.assertTrue(self.asm.Document.HousingLink.ViewObject.Visibility)
        Gui.runCommand("InContext_Exit")
        settle()
        self.assertEqual(self.look(), before)

    def test_fading_does_not_mark_the_file_as_changed(self):
        path = os.path.join(self.folder, "saved.FCStd")
        self.asm.Document.saveAs(path)
        gui_doc = Gui.getDocument(self.asm.Document.Name)
        gui_doc.Modified = False
        self.edit()
        self.assertFalse(gui_doc.Modified)
        Gui.runCommand("InContext_Exit")
        self.assertFalse(gui_doc.Modified)

    def test_failed_entry_restores_everything(self):
        before = self.look()
        original = session.Session._fade_others

        def broken(this):
            original(this)
            raise RuntimeError("boom")

        session.Session._fade_others = broken
        try:
            with self.assertRaises(RuntimeError):
                session.enter(self.asm, "HousingLink.", self.box)
        finally:
            session.Session._fade_others = original
        self.assertIsNone(session.current)
        self.assertEqual(self.look()[0], before[0])

    def test_closing_the_document_while_editing(self):
        self.edit()
        self.open_sketch()
        Gui.runCommand("InContext_Convert")
        App.closeDocument(self.asm.Document.Name)
        settle(150)
        self.assertIsNone(session.current)
        self.assertIsNone(commands.Convert.active)

    def test_deleting_the_edited_part_ends_the_context(self):
        for name in ("HousingLink", "Assembly"):
            with self.subTest(name):
                self.edit()
                self.open_sketch()
                doc = self.asm.Document
                doc.openTransaction("Delete")
                doc.removeObject(name)
                doc.commitTransaction()
                settle(100)
                self.assertIsNone(session.current)
                self.assertFalse(Gui.Control.activeDialog(Gui.getDocument(doc.Name)))
                while doc.getObject(name) is None:  # closing the sketch is a step too
                    doc.undo()
                settle(100)

    def test_closing_the_parts_file_ends_the_context(self):
        self.edit()
        self.open_sketch()
        App.closeDocument(self.box.Document.Name)
        settle(100)
        self.assertIsNone(session.current)
        if self.split:  # else the assembly is gone too
            self.assertFalse(Gui.Control.activeDialog(Gui.getDocument(self.asm.Document.Name)))

    def test_an_open_assembly_is_closed_in_the_context_and_opened_after(self):
        gui_doc = Gui.getDocument(self.asm.Document.Name)
        gui_doc.setEdit(self.asm)
        self.edit()
        self.assertIsNotNone(session.current)
        self.assertIsNone(gui_doc.getInEdit())
        self.open_sketch()
        self.close_sketch()  # FreeCAD opens the assembly again here
        self.assertIsNone(gui_doc.getInEdit())
        self.assertIsNotNone(session.current)
        Gui.runCommand("InContext_Exit")
        settle()
        self.assertEqual(gui_doc.getInEdit(), self.asm.ViewObject)

    def test_opening_the_assembly_ends_the_context(self):
        gui_doc = Gui.getDocument(self.asm.Document.Name)
        self.edit()
        gui_doc.setEdit(self.asm)
        settle()
        self.assertIsNone(session.current)
        self.assertEqual(gui_doc.getInEdit(), self.asm.ViewObject)

    def test_an_open_sketch_stays_open(self):
        self.open_sketch()
        Gui.Selection.clearSelection()
        Gui.runCommand("InContext_Edit")
        settle()
        self.assertEqual(self.problems, [])
        self.assertEqual(session.current.path, "HousingLink.")
        self.assertIsNotNone(session.edited_sketch())

    def test_no_crash_after_an_assembly_was_open_twice(self):
        """FreeCAD 26.3 crashes by itself here, see crashguard.py."""
        window = Gui.getMainWindow()
        workbenches = "PartDesignWorkbench", "PartWorkbench", "AssemblyWorkbench"
        count = window.receivers(crashguard.SIGNAL)
        for _ in range(2):  # it must still work the second time
            doc = App.newDocument("Twice")
            asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
            sketch = doc.addObject("Sketcher::SketchObject", "Sketch")
            doc.recompute()
            gui_doc = Gui.getDocument(doc.Name)
            gui_doc.setEdit(asm)
            settle(100)
            self.assertTrue(self.solver_panel())
            gui_doc.setEdit(sketch)
            gui_doc.resetEdit()  # FreeCAD opens the assembly again
            settle(100)
            self.assertTrue(self.solver_panel())
            gui_doc.resetEdit()
            settle(100)
            self.assertFalse(self.solver_panel())
            self.assertEqual(window.receivers(crashguard.SIGNAL), count + 2)
            App.closeDocument(doc.Name)
            self.assertEqual(window.receivers(crashguard.SIGNAL), count)
            for name in workbenches:
                Gui.activateWorkbench(name)
                settle(100)
                self.assertEqual(
                    toolbar._toolbar.isVisible(), name in toolbar.WORKBENCHES)

    @staticmethod
    def solver_panel():
        # processEvents leaves out widgets that are waiting to be deleted.
        QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)
        return any(
            w.metaObject().className() == "AssemblyGui::TaskAssemblyMessages"
            for w in Gui.getMainWindow().findChildren(QtWidgets.QWidget))

    # --- panel

    def rows(self):
        settle(300)
        table = panel._panel.table
        return [(table.topLevelItem(i).text(0), table.topLevelItem(i).text(1))
                for i in range(table.topLevelItemCount())]

    def test_panel(self):
        ref = self.convert_edge()
        self.close_sketch()
        show = panel._panel
        self.assertTrue(show.isVisible())
        self.assertEqual(self.rows(), [("Bearing", core.UP_TO_DATE)])
        moved = self.asm.Document.BearingLink
        moved.Placement = Placement(moved.Placement.Base + Vector(3, 0, 0), moved.Placement.Rotation)
        commands.recompute(self.box)
        self.assertEqual(self.rows(), [("Bearing", core.MOVED)])
        show.table.topLevelItem(0).setSelected(True)
        show.update_button.click()
        self.assertEqual(self.rows(), [("Bearing", core.UP_TO_DATE)])
        show.freeze_button.click()
        self.assertEqual(self.rows(), [("Bearing", core.FROZEN)])
        self.assertEqual(show.freeze_button.text(), "Unfreeze")
        show.freeze_button.click()
        self.assertEqual(self.rows(), [("Bearing", core.UP_TO_DATE)])
        show.break_button.click()
        self.assertEqual(self.rows(), [("Bearing", core.BROKEN)])
        self.assertFalse(show.freeze_button.isEnabled())
        self.assertEqual(ref.Support, [])
        Gui.runCommand("InContext_Exit")
        settle()
        self.assertFalse(show.isVisible())

    def test_lost_edge_shows_in_the_panel(self):
        self.convert_edge()
        self.close_sketch()
        chamfer = self.ring.newObject("PartDesign::Chamfer", "Chamfer")
        ring = self.ring.Document.Ring
        chamfer.Base = (ring, ["Edge3"])
        commands.recompute(self.ring, self.box)
        self.assertEqual(self.rows(), [("Bearing", "Edge lost")])


class SeparateFiles(OneFile):
    split = True

    def test_fading_does_not_mark_the_file_as_changed(self):
        self.skipTest("same code as with one file")


    # --- files

    def save_and_close(self):
        for doc in (self.ring.Document, self.box.Document, self.asm.Document):
            doc.save()
        for name in list(App.listDocuments()):
            App.closeDocument(name)

    def file(self, name):
        return os.path.join(self.folder, name + ".FCStd")

    def test_size_changed_while_the_part_was_closed(self):
        self.convert_edge()
        session.leave()
        self.save_and_close()
        # FreeCAD only notices this by itself if Bearing is not opened first.
        for od, order in ((36, ["Arm"]), (40, ["Bearing", "Arm"]), (44, ["Housing"])):
            with self.subTest(order):
                settle(1100)  # FreeCAD compares the times of saving, in seconds
                doc = App.openDocument(self.file("Bearing"))
                parts.set_od(doc.Bearing, od)
                doc.recompute()
                doc.save()
                App.closeDocument(doc.Name)
                for name in order:
                    App.openDocument(self.file(name))
                seat = App.getDocument("Housing").Seat
                settle(300)
                self.assertAlmostEqual(seat.ExternalGeo[2].Radius, od / 2, 5)
                for name in list(App.listDocuments()):
                    App.closeDocument(name)

    def test_opening_unchanged_files_does_not_mark_them_as_changed(self):
        self.convert_edge()
        session.leave()
        self.save_and_close()
        App.openDocument(self.file("Arm"))
        settle(300)
        self.assertEqual([n for n in App.listDocuments() if Gui.getDocument(n).Modified], [])

    def test_links_survive_save_as(self):
        ref = self.convert_edge()
        session.leave()
        self.asm.Document.saveAs(self.file("Arm2"))
        self.assertEqual(ref.AssemblyFile, "Arm2.FCStd")
        self.assertEqual(core.state(ref), core.UP_TO_DATE)
        os.mkdir(os.path.join(self.folder, "parts"))
        self.box.Document.saveAs(self.file("parts/Housing2"))
        self.assertEqual(ref.AssemblyFile, "../Arm2.FCStd")
        self.assertEqual(core.state(ref), core.UP_TO_DATE)


class Nested(GuiBase):
    """The bearing sits in a sub-assembly that is itself moved."""

    def test_pick_inside_a_subassembly(self):
        doc = self.asm.Document
        doc.removeObject("BearingLink")
        sub = doc.addObject("Assembly::AssemblyObject", "Sub")
        parts.link(sub, self.ring, "Inner", Placement(Vector(1, 2, 3), Rotation()))
        outer = parts.link(self.asm, sub, "SubLink")
        outer.Placement = parts.HOUSING_AT.multiply(parts.BEARING_IN_HOUSING).multiply(
            Placement(Vector(1, 2, 3), Rotation()).inverse())
        sub.ViewObject.Visibility = False
        doc.recompute()
        self.edit()
        self.open_sketch()
        Gui.runCommand("InContext_Convert")
        self.click(self.on_ring(link="SubLink.Inner."))
        self.assertEqual(self.problems, [])
        ref, = core.references(self.box)
        self.assertEqual(ref.SourcePath, "SubLink.Inner.")
        circle = self.seat.ExternalGeo[2]
        self.assertAlmostEqual(circle.Center.x, 5, 5)
        self.assertAlmostEqual(circle.Center.y, 3, 5)
