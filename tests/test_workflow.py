# SPDX-License-Identifier: GPL-3.0-or-later
"""Whole jobs, from the first click to the finished parts. Run them with run_gui.py."""

import math

import FreeCAD as App
import FreeCADGui as Gui
from FreeCAD import Vector

import Part
import Sketcher
import test_create
import test_gui
from freecad_incontext import commands, core, session
from test_gui import settle

setUpModule, tearDownModule = test_gui.setUpModule, test_gui.tearDownModule
HALF = 8  # width of the bars


class OneFile(test_create.Base):
    draw = test_gui.OneFile.draw
    finish_drawing = test_gui.OneFile.finish_drawing
    up_to_face = test_gui.OneFile.up_to_face

    def layout(self):
        """A four-bar, drawn in a Layout Sketch, with a dimension for every bar."""
        for link in self.links():
            link.ViewObject.Visibility = False
        Gui.Selection.clearSelection()
        Gui.runCommand("InContext_Layout")
        settle(300)
        self.layout_path = self.open_file().InEditInfo[1]
        sketch = core.resolve(self.asm, self.layout_path)
        pins = [Vector(), Vector(20, 35), Vector(100, 60), Vector(100, 0)]
        for i in range(4):
            sketch.addGeometry(Part.LineSegment(pins[i], pins[(i + 1) % 4]))
        for args in (("Coincident", 0, 1, -1, 1), ("Coincident", 0, 2, 1, 1),
                     ("Coincident", 1, 2, 2, 1), ("Coincident", 2, 2, 3, 1),
                     ("Coincident", 3, 2, 0, 1), ("Horizontal", 3)):
            sketch.addConstraint(Sketcher.Constraint(*args))
        for name, *args in (("Crank", "Distance", 0, 40), ("Coupler", "Distance", 1, 90),
                            ("Rocker", "Distance", 2, 70), ("Ground", "Distance", 3, 100),
                            ("Angle", "Angle", 0, math.radians(60))):
            index = sketch.addConstraint(Sketcher.Constraint(*args))
            sketch.renameConstraint(index, name)
        self.doc.recompute()
        self.assertEqual(sketch.solve(), 0)
        self.close_sketch()
        return sketch

    def links(self):
        return [o for o in self.asm.Group if o.isDerivedFrom("App::Link")]

    def pins(self, layout):
        return [layout.getPoint(i, 1) for i in range(4)]

    def bar(self, layout, i):
        """Make one bar: New Part on the layout, a slot from pin to pin, a pad."""
        link = self.new_part(f"{self.layout_path}Edge{i + 1}")
        body, sketch = session.current.body, session.edited_sketch()[2]
        start, end = layout.getPoint(i, 1), layout.getPoint(i, 2)
        self.draw("Sketcher_CreateSlot", start, end, end + Vector(3, 7))
        self.finish_drawing()
        self.assertEqual(sketch.MalformedConstraints, [])
        arc = next(n for n, g in enumerate(sketch.Geometry) if hasattr(g, "Radius"))
        sketch.addConstraint(Sketcher.Constraint("Radius", arc, HALF))
        body.Document.recompute()
        self.assertEqual(sketch.solve(), 0)
        self.assertTrue(sketch.FullyConstrained, [c.Type for c in sketch.Constraints])
        self.close_sketch()
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(
            self.doc.Name, self.asm.Name, f"{session.current.path}{sketch.Name}.")
        Gui.runCommand("PartDesign_Pad")
        settle(400)
        self.press("OK")
        session.leave()
        settle(100)
        link.ViewObject.Visibility = False
        return body

    def check_bars(self, layout, bodies):
        lengths = [layout.getDatum(n).Value for n in ("Crank", "Coupler", "Rocker", "Ground")]
        for body, length in zip(bodies, lengths):
            height = body.Tip.Length.Value
            expected = (math.pi * HALF ** 2 + 2 * HALF * length) * height
            self.assertAlmostEqual(body.Shape.Volume, expected, 2, body.Label)
        for body, start in zip(bodies, self.pins(layout)):
            centers = [e.Curve.Center for e in body.Shape.Edges
                       if e.Curve.TypeId == "Part::GeomCircle"]
            self.assertLess(min((c - start).Length for c in centers), 1e-4, body.Label)

    def test_four_bar_from_scratch(self):
        layout = self.layout()
        bodies = [self.bar(layout, i) for i in range(4)]
        self.assertEqual(self.problems, [])
        self.check_bars(layout, bodies)
        for name, value in (("Crank", 30), ("Coupler", 100), ("Rocker", 80),
                            ("Ground", 110), ("Angle", 75), ("Crank", 45)):
            unit = "deg" if name == "Angle" else "mm"
            layout.setDatum(name, App.Units.Quantity(f"{value} {unit}"))
            commands.recompute(layout)
            settle(300)
            self.check_bars(layout, bodies)
        for body in bodies:
            for ref in core.references(body):
                self.assertEqual(core.state(ref), core.UP_TO_DATE)

    def test_a_ring_around_the_bearing(self):
        """New part on a face, a circle on a centre, undo, a pad up to a part."""
        link = self.new_part("HousingLink." + test_create.flat_face(self.box, 15))
        body, sketch = session.current.body, session.edited_sketch()[2]
        doc = body.Document
        self.draw("Sketcher_CreateCircle")
        self.hover(self.on_screen(self.on_ring()))  # that marks its center
        self.click(self.on_ring(radius=0))
        self.click(self.on_ring(radius=20, angle=2))
        self.finish_drawing()
        ref, = core.references(body)
        self.assertEqual(core.source_of(ref), self.ring)
        self.assertEqual([c.Type for c in sketch.Constraints], ["Coincident"])
        steps = len(doc.UndoNames)
        for step in (doc.undo, doc.undo):  # FreeCAD adds the constraint in a step of its own
            step()
            settle(200)
        self.assertEqual(sketch.Geometry, [])
        for step in (doc.redo, doc.redo):
            step()
            settle(200)
        self.assertEqual((len(sketch.Geometry), len(doc.UndoNames)), (1, steps))
        sketch.addConstraint(Sketcher.Constraint("Radius", 0, 20))
        doc.recompute()
        self.assertTrue(sketch.FullyConstrained)
        self.close_sketch()
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(
            self.doc.Name, self.asm.Name, f"{session.current.path}{sketch.Name}.")
        Gui.runCommand("PartDesign_Pad")
        settle(400)
        self.up_to_face()
        self.click(self.on_ring(radius=13, angle=0.5))
        self.press("OK")
        settle(400)
        session.leave()
        self.assertEqual(self.problems, [])
        self.check_ring(link, body, 7)
        # A new size is followed, a move is not.
        pad = next(o for o in self.ring.Group if o.TypeId == "PartDesign::Pad")
        pad.Length = 10
        commands.recompute(self.ring)
        settle(300)
        self.check_ring(link, body, 10)
        where = body.Shape.CenterOfMass
        self.doc.BearingLink.Placement.Base += Vector(0, 0, 4)
        self.doc.recompute()
        settle(300)
        self.assertLess((body.Shape.CenterOfMass - where).Length, 1e-6)
        self.assertEqual({core.state(r) for r in core.references(body)}, {core.MOVED})
        for ref in core.references(body):
            core.update_position(ref)
        commands.recompute(body)
        self.assertAlmostEqual(body.Shape.BoundBox.ZLength, 14, 5)

    def check_ring(self, link, body, height):
        self.assertAlmostEqual(body.Shape.BoundBox.ZLength, height, 5)
        self.assertAlmostEqual(body.Shape.Volume, math.pi * 20 ** 2 * height, 2)
        middle = link.Placement.multVec(body.Shape.CenterOfMass)
        self.assertLess((middle - self.on_ring(radius=0, z=height / 2)).Length, 1e-5)

    def test_everything_after_saving_and_reopening(self):
        layout = self.layout()
        bodies = [self.bar(layout, i) for i in range(2)]
        self.assertTrue(self.doc.getDependentDocuments(True))  # raises if files go in circles
        path = self.doc.FileName
        if not path:
            path = self.folder + "/All.FCStd"
            self.doc.saveAs(path)
        names = [(b.Document.Name, b.Document.FileName, b.Name) for b in bodies]
        for doc in App.listDocuments().values():
            doc.save()
        for name in list(App.listDocuments()):
            App.closeDocument(name)
        self.doc = App.openDocument(path)
        settle(500)
        asm = next(o for o in self.doc.Objects if o.isDerivedFrom("Assembly::AssemblyObject"))
        layout = core.resolve(asm, self.layout_path)
        files = {d.FileName: d for d in App.listDocuments().values()}
        bodies = [files[file].getObject(name) for _, file, name in names]
        self.check_bars(layout, bodies)
        layout.setDatum("Crank", App.Units.Quantity("33 mm"))
        commands.recompute(layout)
        settle(300)
        self.check_bars(layout, bodies)


class SeparateFiles(OneFile):
    split = True
