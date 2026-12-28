# SPDX-License-Identifier: GPL-3.0-or-later
"""GUI tests for New Part and Layout Sketch. Run them with run_gui.py."""

import os

import FreeCAD as App
import FreeCADGui as Gui
from FreeCAD import Placement, Rotation, Vector
from PySide import QtCore, QtGui, QtWidgets
from PySide6 import QtTest

import Part
import parts
import Sketcher
import test_gui
from freecad_incontext import commands, core, corner, create, session, settings, snapping
from test_gui import settle, wait_for_camera

setUpModule, tearDownModule = test_gui.setUpModule, test_gui.tearDownModule
UP = Vector(0, 0, 1)
CURVED = "That face of Bearing is curved. Pick a flat face or a plane."


def flat_face(body, z):
    """The flat face at this height, as the assembly calls it."""
    return next(
        f"{body.Tip.Name}.Face{i}" for i, f in enumerate(body.Shape.Faces, 1)
        if f.Surface.TypeId == "Part::GeomPlane" and abs(f.CenterOfMass.z - z) < 1e-6)


def plane(origin, role):
    found = next(o for o in origin.OriginFeatures if o.Role == role)
    return f"{origin.Name}.{found.Name}."


class Base(test_gui.GuiBase):
    def setUp(self):
        super().setUp()
        self.doc = self.asm.Document
        self.house = self.doc.HousingLink
        parts.ground(self.asm, self.house)
        self.doc.recompute()
        self.doc.clearUndos()
        self.asked = []
        self.answers = []
        self.prompt, create.prompt = create.prompt, self.answer

    def tearDown(self):
        create.prompt = self.prompt
        create.stop_picking()
        super().tearDown()

    def answer(self, text, name):
        """Stands in for the dialog. None is Cancel; without answers, OK."""
        self.asked.append(text)
        given = self.answers.pop(0) if self.answers else name
        return given or "", given is not None

    def select(self, *names):
        Gui.Selection.clearSelection()
        for name in names:
            Gui.Selection.addSelection(self.doc.Name, self.asm.Name, name)

    def new_part(self, *names):
        self.select(*names)
        Gui.runCommand("InContext_NewPart")
        settle(50)
        if session.current:
            wait_for_camera(self.view)
            return self.asm.getSubObject(session.current.path, retType=1)
        return None

    def open_file(self):
        """The file on screen."""
        return Gui.getDocument(self.doc.Name)

    def counts(self):
        return {d.Name: len(d.Objects) for d in App.listDocuments().values()}

    def on_house(self, x, y, z=15):
        return core.frame(self.asm, "HousingLink.").multVec(Vector(x, y, z))

    def assert_near(self, a, b, places=5):
        for i in range(3):
            self.assertAlmostEqual(a[i], b[i], places)

    def assert_same_place(self, a, b):
        self.assertTrue(core.same_placement(a, b), f"{a} is not {b}")


class OneFile(Base):
    # --- New Part

    def test_new_part_on_a_face(self):
        before = self.counts()
        link = self.new_part("HousingLink." + flat_face(self.box, 15))
        self.assertEqual(self.problems, [])
        body = session.current.body
        self.assertEqual(body.Label, "Part1")
        self.assertEqual(body.Document != self.doc, self.split)
        self.assertEqual(os.path.exists(os.path.join(self.folder, "Part1.FCStd")), self.split)
        self.assert_same_place(
            link.Placement, parts.HOUSING_AT.multiply(Placement(Vector(0, 0, 15), Rotation())))
        asm, path, sketch = session.edited_sketch()
        self.assertEqual((asm, path), (self.asm, session.current.path))
        self.assertEqual(core.body_of(sketch), body)
        # The sketch is seen from outside, along the edges of the housing.
        eye = self.view.getCameraOrientation()
        self.assert_near(eye.multVec(UP), UP)
        self.assert_near(
            eye.multVec(Vector(1, 0, 0)), self.house.Placement.Rotation.multVec(Vector(1, 0, 0)))
        self.assertEqual(self.doc.UndoNames, ["New Part"])
        self.close_sketch()
        session.leave()
        while "New Part" in self.doc.UndoNames:
            self.doc.undo()
        after = self.counts()
        after.pop("Part1", None)
        self.assertEqual(after, before)
        self.assertEqual(self.asm.solve(), 0)

    def test_a_side_face_is_the_right_way_up(self):
        for side in (Vector(0, -25, 7.5), Vector(25, 0, 7.5), Vector(-25, 0, 7.5)):
            face = min(range(1, 7), key=lambda i: (
                self.box.Shape.Faces[i - 1].CenterOfMass - side).Length)
            self.new_part(f"HousingLink.{self.box.Tip.Name}.Face{face}")
            eye = self.view.getCameraOrientation()
            self.assert_near(eye.multVec(Vector(0, 1, 0)), UP)
            out = self.house.Placement.Rotation.multVec(Vector(side.x, side.y, 0).normalize())
            self.assert_near(eye.multVec(UP), out)
            session.leave()

    def test_clicking_the_face_afterwards(self):
        self.new_part()
        self.assertIsNotNone(create.SpotPicker.active)
        self.click(self.on_ring(z=3.5, angle=-1.8))
        self.assertEqual(self.problems, [CURVED])
        self.assertIsNotNone(create.SpotPicker.active)
        self.assertEqual(self.asked, [])
        self.click(self.on_house(-15, -15))
        self.assertTrue(self.hover_text.startswith("New part on Housing, Face"))
        wait_for_camera(self.view)
        self.assertIsNone(create.SpotPicker.active)
        self.assertEqual(session.current.body.Label, "Part1")
        self.assertIsNotNone(session.edited_sketch())

    def test_empty_space_means_the_origin(self):
        self.new_part()
        surface = self.view.graphicsView().viewport()
        QtTest.QTest.mouseClick(
            surface, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, QtCore.QPoint(8, 300))
        settle(100)
        link = self.asm.getSubObject(session.current.path, retType=1)
        self.assert_same_place(link.Placement, Placement())
        grounded = [j.ObjectToGround for j in parts.joints(self.asm).Group]
        self.assertIn(link, grounded)

    def test_planes_from_the_tree(self):
        link = self.new_part(plane(self.asm.Origin, "XZ_Plane"))
        self.assert_near(link.Placement.Rotation.multVec(UP), Vector(0, -1, 0))
        session.leave()
        self.new_part()
        self.select("HousingLink." + plane(self.box.Origin, "XY_Plane"))
        settle(100)
        link = self.asm.getSubObject(session.current.path, retType=1)
        self.assert_same_place(link.Placement, self.house.Placement)
        joint = next(j for j in parts.joints(self.asm).Group if j.Name.startswith("InPlace"))
        self.assertEqual(joint.JointType, "Fixed")

    def test_escape_and_cancel_leave_nothing(self):
        before = self.counts()
        self.new_part()
        QtTest.QTest.keyClick(self.view.graphicsView().viewport(), QtCore.Qt.Key_Escape)
        settle()
        self.assertIsNone(create.SpotPicker.active)
        self.answers = [None]
        self.assertIsNone(self.new_part("HousingLink." + flat_face(self.box, 15)))
        self.assertEqual(self.counts(), before)
        self.assertEqual(self.doc.UndoNames, [])

    def test_a_curved_face_is_refused(self):
        self.new_part(f"BearingLink.{self.ring.Tip.Name}.Face1")
        self.assertEqual(self.problems, [CURVED])
        self.assertEqual(self.asked, [])

    def test_names(self):
        if self.split:
            open(os.path.join(self.folder, "Taken.FCStd"), "w").close()
            self.answers = ["", "HousingLink", "Taken", "a/b", " Größe 2 "]
        else:
            self.answers = ["", "HousingLink", "Housing", "Bearing", " Größe 2 "]
        self.new_part("HousingLink." + flat_face(self.box, 15))
        self.assertEqual(len(self.asked), 5)
        self.assertEqual(session.current.body.Label, "Größe 2")
        self.assertIn("Give the part a name", self.asked[1])
        self.assertIn("already", self.asked[2])
        self.assertIn("already", self.asked[3])
        session.leave()
        self.new_part("HousingLink." + flat_face(self.box, 15))
        session.leave()
        self.new_part("HousingLink." + flat_face(self.box, 15))
        self.assertEqual(session.current.body.Label, "Part2")
        self.assertEqual(self.problems, [])

    def test_the_real_dialog(self):
        create.prompt = self.prompt

        def fill():
            box = QtWidgets.QApplication.activeModalWidget()
            edit = box.findChild(QtWidgets.QLineEdit)
            self.asked.append(edit.text())
            edit.setText("Lid")
            box.accept()

        QtCore.QTimer.singleShot(300, fill)
        self.new_part("HousingLink." + flat_face(self.box, 15))
        self.assertEqual(self.asked, ["Part1"])
        self.assertEqual(session.current.body.Label, "Lid")

    def test_a_failure_leaves_nothing(self):
        before, files = self.counts(), sorted(os.listdir(self.folder))

        def fail(*_, **__):
            raise core.InContextError("no")

        for owner, name in ((create, "_hold"), (session, "enter"), (create, "_look_at")):
            real = getattr(owner, name)
            setattr(owner, name, fail)
            try:
                self.new_part("HousingLink." + flat_face(self.box, 15))
            finally:
                setattr(owner, name, real)
            self.assertEqual(self.problems.pop(), "no")
            self.assertIsNone(session.current)
            self.assertEqual(self.counts(), before)
            self.assertEqual(sorted(os.listdir(self.folder)), files)

    def test_no_external_references(self):
        """The part is put on the face, and nothing holds it there."""
        joints = len(parts.joints(self.asm).Group)
        settings.set_linking(False)
        self.addCleanup(settings.set_linking, True)
        link = self.new_part("HousingLink." + flat_face(self.box, 15))
        there = parts.HOUSING_AT.multiply(Placement(Vector(0, 0, 15), Rotation()))
        self.assert_same_place(link.Placement, there)
        self.assertIsNotNone(session.edited_sketch())
        self.assertEqual(core.references(session.current.body), [])
        session.leave()
        self.new_part(plane(self.asm.Origin, "XY_Plane"))
        session.leave()
        self.assertEqual(len(parts.joints(self.asm).Group), joints)
        self.house.Placement = Placement()
        self.doc.recompute()
        self.assert_same_place(link.Placement, there)

    def test_it_stays_on_the_face(self):
        link = self.new_part("HousingLink." + flat_face(self.box, 15))
        session.leave()

        def place():
            settle(300)
            return self.house.Placement.inverse().multiply(link.Placement)

        def at(z):
            return Placement(Vector(0, 0, z), Rotation())

        house = self.box.Document
        house.clearUndos()
        house.openTransaction("Thicker")
        house.BlockPad.Length = 25
        house.recompute()
        house.commitTransaction()
        self.assert_same_place(place(), at(25))
        house.undo()
        self.assert_same_place(place(), at(15))
        # A hole moves the centre of the face, but must not move the part.
        hole = parts.sketch_on_xy(self.box, "Hole")
        hole.addGeometry(Part.Circle(Vector(15, 10, 0), UP, 5))
        pocket = self.box.newObject("PartDesign::Pocket", "HolePocket")
        pocket.Profile, pocket.Type, pocket.Midplane = hole, "ThroughAll", True
        house.recompute()
        self.assertTrue(pocket.isValid())
        self.doc.recompute()
        self.assert_same_place(place(), at(15))
        # It goes along when the housing is moved.
        self.house.Placement = Placement(Vector(3, 4, 5), Rotation(Vector(1, 1, 0), 40))
        self.doc.recompute()
        self.assert_same_place(place(), at(15))

    def test_dragging_takes_it_along(self):
        link = self.new_part("BearingLink." + flat_face(self.ring, 7))
        session.edited_sketch()[2].addGeometry(Part.Circle(Vector(), UP, 12))
        body = session.current.body
        self.close_sketch()
        parts.pad(body, body.Group[0], 5, "Pad")
        commands.recompute(body)
        session.leave()
        self.open_file().setEdit(self.asm)
        self.view.viewTop()
        settle(200)
        for point, by in ((lambda: core.frame(self.asm, "Part1Link.").multVec(Vector(5, 5, 5)),
                           Vector(20, 10, 0)),
                          (lambda: self.on_ring(radius=14.5, angle=2), Vector(-15, -15, 0))):
            start = self.doc.BearingLink.Placement.Base
            self.drag(point(), point() + by)
            self.assertGreater((self.doc.BearingLink.Placement.Base - start).Length, 5)
            self.assert_same_place(
                self.doc.BearingLink.Placement.inverse().multiply(link.Placement),
                Placement(Vector(0, 0, 7), Rotation()))
        session.stop_editing(self.open_file())

    def drag(self, start, end):
        surface = self.view.graphicsView().viewport()
        start, end = self.on_screen(start), self.on_screen(end)
        left, none = QtCore.Qt.LeftButton, QtCore.Qt.NoButton
        steps = [(QtCore.QEvent.MouseMove, start, none, none),
                 (QtCore.QEvent.MouseButtonPress, start, left, left)]
        steps += [(QtCore.QEvent.MouseMove, start + (end - start) * i / 8, none, left)
                  for i in range(1, 9)]
        steps.append((QtCore.QEvent.MouseButtonRelease, end, left, none))
        for kind, where, button, buttons in steps:
            QtWidgets.QApplication.sendEvent(surface, QtGui.QMouseEvent(
                kind, QtCore.QPointF(where), QtCore.QPointF(surface.mapToGlobal(where)),
                button, buttons, QtCore.Qt.NoModifier))
            settle(30)
        settle(150)

    def test_undo_with_the_sketch_open(self):
        self.new_part("HousingLink." + flat_face(self.box, 15))
        Gui.runCommand("Std_Undo")
        settle(200)
        self.assertIsNone(session.current)
        self.assertIsNone(self.open_file().getInEdit())
        self.assertIsNone(self.doc.getObject("Part1Link"))
        self.doc.redo()
        self.doc.recompute()
        self.assertEqual(self.asm.getSubObject("Part1Link.", retType=1).Name, "Part1Link")
        self.assertEqual(self.asm.solve(), 0)

    def test_saving_and_reopening(self):
        self.new_part("HousingLink." + flat_face(self.box, 15))
        sketch = session.edited_sketch()[2]
        sketch.addGeometry(Part.Circle(Vector(), UP, 6))
        body = session.current.body
        self.close_sketch()
        parts.pad(body, sketch, 5, "Pad")
        commands.recompute(body)
        session.leave()
        if self.split:
            for doc in App.listDocuments().values():
                doc.save()
        else:
            self.doc.saveAs(os.path.join(self.folder, "Arm.FCStd"))
        path = self.doc.FileName
        for name in list(App.listDocuments()):
            App.closeDocument(name)
        self.doc = App.openDocument(path)
        settle(200)
        self.asm = self.doc.Assembly
        self.view = self.open_file().activeView()
        house, link = self.doc.HousingLink, self.doc.Part1Link
        body = house.getLinkedObject(True)
        body.Document.BlockPad.Length = 22
        body.Document.recompute()
        settle(300)
        self.assertEqual(self.asm.solve(), 0)
        self.assertAlmostEqual((house.Placement.inverse() * link.Placement).Base.z, 22, 5)
        self.edit("Part1Link.")
        self.assertEqual(session.current.body.Label, "Part1")
        self.open_sketch("Part1Link.Sketch.")
        self.assertIsNotNone(session.edited_sketch())

    def test_references_after_folding(self):
        link = self.new_part("HousingLink." + flat_face(self.box, 15))
        Gui.runCommand("InContext_Convert")
        self.click(self.on_ring())
        self.click(self.on_house(-25, -10))
        self.assertEqual(self.problems, [])
        body = session.current.body
        ring, box = core.references(body)
        sketch = session.edited_sketch()[2]
        self.close_sketch()
        self.doc.BearingLink.Placement = parts.HOUSING_AT.multiply(
            Placement(Vector(-4, 1, 15), Rotation()))
        self.house.Placement = Placement(Vector(1, 2, 3), Rotation(UP, 70)).multiply(
            self.house.Placement)
        self.doc.recompute()
        settle(200)
        self.assertEqual(core.state(box), core.UP_TO_DATE)  # it went along
        self.assertEqual(core.state(ring), core.MOVED)
        self.assertAlmostEqual(sketch.ExternalGeo[2].Center.x, 5, 5)
        Gui.runCommand("InContext_UpdatePosition")
        self.assertEqual(core.state(ring), core.UP_TO_DATE)
        spot = link.Placement.inverse() * self.doc.BearingLink.Placement.Base
        self.assertAlmostEqual(sketch.ExternalGeo[2].Center.x, spot.x, 4)

    def test_from_an_open_assembly(self):
        self.open_file().setEdit(self.asm)
        settle(100)
        self.new_part()
        self.view.viewIsometric()
        settle()
        self.click(self.on_house(-15, -15))
        wait_for_camera(self.view)
        self.assertIsNotNone(session.edited_sketch())
        self.close_sketch()
        # FreeCAD would open the assembly again here, in the middle of the context.
        self.assertIsNone(self.open_file().getInEdit())
        self.assertIsNotNone(session.current)

    def test_in_a_tilted_subassembly(self):
        doc = App.newDocument("SubFile") if self.split else self.doc
        sub = doc.addObject("Assembly::AssemblyObject", "Sub")
        if self.split:
            doc.saveAs(os.path.join(self.folder, "Sub.FCStd"))
        inner = parts.link(
            sub, self.box, "Inner", Placement(Vector(5, 6, 7), Rotation(Vector(1, 0, 0), 30)))
        parts.ground(sub, inner)
        sub.ViewObject.Visibility = False
        doc.recompute()
        App.setActiveDocument(self.doc.Name)
        Gui.setActiveDocument(self.doc.Name)
        at = Placement(Vector(0, 120, 0), Rotation(UP, 90))
        parts.link(self.asm, sub, "SubLink", at)
        stand_in = self.asm.newObject("Assembly::AssemblyLink", "SubAssembly")
        stand_in.LinkedObject = sub
        stand_in.Placement = Placement(Vector(-120, 0, 0), Rotation(UP, 180))
        self.doc.recompute()
        copy = next(o.Name for o in stand_in.Group if o.isDerivedFrom("App::Link"))
        for name in ("SubLink.Inner.", f"SubAssembly.{copy}."):
            self.new_part(name + flat_face(self.box, 15))
            self.assertEqual(self.problems, [])
            made = next(o for o in sub.Group if getattr(o, "LinkedObject", None)
                        == session.current.body)
            self.assert_near(made.Placement.Base, inner.Placement.multVec(Vector(0, 0, 15)))
            there = core.frame(self.asm, session.current.path)
            normal = core.frame(self.asm, name).Rotation.multVec(UP)
            self.assert_near(there.Rotation.multVec(UP), normal)
            self.assert_near(self.view.getCameraOrientation().multVec(UP), normal)
            session.leave()

    def test_a_part_deep_inside_another(self):
        """The joint has to be measured from the object with the face."""
        holder = self.asm.newObject("App::Part", "Holder")
        holder.Placement = Placement(Vector(0, -90, 0), Rotation(UP, 10))
        block = holder.newObject("Part::Box", "Block2")
        block.Placement = Placement(Vector(3, 3, 3), Rotation(Vector(1, 0, 0), 15))
        self.doc.recompute()
        link = self.new_part("Holder.Block2.Face6")
        corners = []
        for height in (10, 20):
            block.Height = height
            self.doc.recompute()
            settle(100)
            corner = holder.Placement * block.Placement * Vector(0, 0, height)
            corners.append(link.Placement.inverse() * corner)
        self.assertAlmostEqual(corners[0].z, 0, 5)
        self.assert_near(*corners)

    # --- Layout Sketch

    def layout(self, *names):
        self.select(*names)
        Gui.runCommand("InContext_Layout")
        wait_for_camera(self.view)
        self.assertEqual(self.problems, [])
        self.layout_path = self.open_file().InEditInfo[1]
        return core.resolve(self.asm, self.layout_path)

    def draw(self, sketch, width=60, height=40):
        corners = Vector(), Vector(width, 0), Vector(width, height), Vector(0, height)
        for i in range(4):
            sketch.addGeometry(Part.LineSegment(corners[i], corners[(i + 1) % 4]))
        for args in (("Coincident", 0, 2, 1, 1), ("Coincident", 1, 2, 2, 1),
                     ("Coincident", 2, 2, 3, 1), ("Coincident", 3, 2, 0, 1),
                     ("Coincident", 0, 1, -1, 1), ("Horizontal", 0), ("Vertical", 1),
                     ("Horizontal", 2), ("Vertical", 3), ("DistanceY", 1, 1, 1, 2, height)):
            sketch.addConstraint(Sketcher.Constraint(*args))
        index = sketch.addConstraint(Sketcher.Constraint("DistanceX", 0, 1, 0, 2, width))
        sketch.renameConstraint(index, "Width")

    def test_layout_drives_a_new_part(self):
        layout = self.layout()
        self.assertEqual(self.doc.UndoNames, ["Layout Sketch"])
        if self.split:  # a file of its own, so that no file refers back to the assembly's
            self.assertEqual(layout.Document.FileName, os.path.join(self.folder, "Layout.FCStd"))
        else:
            self.assertEqual(layout.getParentGeoFeatureGroup(), self.asm)
            self.assertTrue(create._watcher.faded)
        self.assertTrue(self.house.ViewObject.Visibility)
        self.draw(layout)
        self.close_sketch()
        self.assertEqual(create._watcher.faded, [])
        self.assertIsNone(session.current)
        link = self.new_part(self.layout_path + "Edge1")
        self.assert_same_place(link.Placement, Placement())
        Gui.runCommand("InContext_Convert")
        for point in (Vector(30, 0), Vector(60, 20), Vector(30, 40), Vector(0, 20)):
            self.click(point)
        self.assertEqual(self.problems, [])
        body, sketch = session.current.body, session.edited_sketch()[2]
        self.close_sketch()
        parts.pad(body, sketch, 10, "Pad")
        commands.recompute(body)
        session.leave()
        self.assertAlmostEqual(body.Shape.Volume, 60 * 40 * 10, 3)
        self.assertTrue(self.doc.getDependentDocuments(True))  # raises if they go in circles
        layout.setDatum("Width", App.Units.Quantity("90 mm"))
        layout.Document.recompute()
        self.doc.recompute()
        settle(300)
        self.assertAlmostEqual(body.Shape.Volume, 90 * 40 * 10, 3)
        # Open it again: the part that depends on it stays in view.
        self.assertEqual(self.layout(), layout)
        self.assertTrue(link.ViewObject.Visibility)
        self.close_sketch()
        self.assertTrue(link.ViewObject.Visibility)

    def test_layout_on_a_face(self):
        first = self.layout()
        self.close_sketch()
        second = self.layout("HousingLink." + flat_face(self.box, 15))
        self.assertNotEqual(first, second)
        there = parts.HOUSING_AT.multiply(Placement(Vector(0, 0, 15), Rotation()))
        path = self.layout_path
        self.assert_same_place(self.asm.getSubObject(path, retType=3), there)
        self.close_sketch()
        self.assertEqual(self.layout(path), second)
        self.close_sketch()
        # Parts follow it, so it does not follow them.
        self.house.Placement = Placement()
        self.doc.recompute()
        self.assert_same_place(self.asm.getSubObject(path, retType=3), there)

    def test_layout_keeps_the_parts_in_sight(self):
        self.layout()
        settle(300)
        surface = self.view.graphicsView().viewport()
        for part in (self.house, self.doc.BearingLink):
            self.assertTrue(surface.rect().contains(self.on_screen(part.Placement.Base)))
        self.assertEqual(corner._corner.button.text(), "Exit Sketch")
        self.assertIn("Layout in Assembly", corner._corner.label.text())
        corner._corner.button.click()
        settle(500)
        self.assertIsNone(session.edited_sketch())
        self.assertIsNone(corner._corner)

    def test_layout_cannot_link_to_parts(self):
        self.layout()
        Gui.runCommand("InContext_Convert")
        self.assertIsNone(commands.Convert.active)
        self.assertIn("cannot follow a part itself", self.problems[0])
        action, = Gui.Command.get("Sketcher_CreateLine").getAction()
        action.trigger()
        settle()
        self.assertIsNone(snapping.active)

    def test_undo_of_a_layout(self):
        before = self.counts()
        self.layout()
        self.doc.undo()
        settle(200)
        self.assertEqual({n: c for n, c in self.counts().items() if n in before}, before)
        self.assertIsNone(session.current)
        self.assertIsNone(self.open_file().getInEdit())
        self.assertEqual(create._watcher.faded, [])


class SeparateFiles(OneFile):
    split = True
