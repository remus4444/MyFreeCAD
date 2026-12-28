# SPDX-License-Identifier: GPL-3.0-or-later
"""Core tests. Run with: freecadcmd tests/run_core.py"""

import itertools
import math
import os
import random
import shutil
import tempfile
import unittest

import FreeCAD as App
from FreeCAD import Placement, Rotation, Vector

import parts
from freecad_incontext import core

TARGET, SOURCE = "HousingLink.", "BearingLink."


def recompute_all():
    for _ in range(2):
        for doc in App.listDocuments().values():
            doc.recompute()


def circle(sketch, index=2):
    geo = sketch.ExternalGeo[index]
    return round(geo.Center.x, 4), round(geo.Center.y, 4), round(geo.Radius, 4)


class Base(unittest.TestCase):
    def setUp(self):
        self.folder = os.path.realpath(tempfile.mkdtemp(prefix="incontext_"))

    def tearDown(self):
        for name in list(App.listDocuments()):
            App.closeDocument(name)
        shutil.rmtree(self.folder)

    def reference(self, asm, target, source, element="Edge3"):
        with core.transaction("Convert", target.Document):
            ref = core.add_reference(asm, target, TARGET, source, SOURCE)
            seat = target.Document.getObject("Seat")
            core.add_to_sketch(seat, ref, element)
        recompute_all()
        return ref, seat


class TheOneRule(Base):
    """Size follows. Position waits for Update Position."""

    split = False

    def test_rule(self):
        asm, target, source = parts.arm(self.folder if self.split else None)
        ref, seat = self.reference(asm, target, source)
        self.assertEqual(circle(seat), (5, 3, 16))
        self.assertEqual(core.state(ref), core.UP_TO_DATE)

        parts.set_od(source, 35)
        recompute_all()
        self.assertEqual(circle(seat), (5, 3, 17.5))

        bearing = asm.Document.getObject("BearingLink")
        bearing.Placement = parts.HOUSING_AT.multiply(
            Placement(Vector(-4, 1, 15), Rotation(Vector(0, 0, 1), 40)))
        recompute_all()
        self.assertEqual(circle(seat), (5, 3, 17.5))
        self.assertEqual(core.state(ref), core.MOVED)

        self.assertTrue(core.update_position(ref))
        recompute_all()
        self.assertEqual(circle(seat), (-4, 1, 17.5))
        self.assertEqual(core.state(ref), core.UP_TO_DATE)
        self.assertFalse(core.update_position(ref))

    def test_save_close_reopen(self):
        asm, target, source = parts.arm(self.folder if self.split else None)
        ref, _ = self.reference(asm, target, source)
        names = ref.Document.Name, ref.Name
        if self.split:
            for doc in App.listDocuments().values():
                doc.save()
            path = asm.Document.FileName
        else:
            path = os.path.join(self.folder, "one.FCStd")
            asm.Document.saveAs(path)
        for name in list(App.listDocuments()):
            App.closeDocument(name)
        App.openDocument(path)
        docs = {os.path.basename(d.FileName): d for d in App.listDocuments().values()}
        doc = docs.get("Housing.FCStd") or docs["one.FCStd"]
        ref, seat = doc.getObject(names[1]), doc.getObject("Seat")
        self.assertTrue(core.is_reference(ref))
        self.assertEqual(core.state(ref), core.UP_TO_DATE)
        parts.set_od(core.source_of(ref), 40)
        recompute_all()
        self.assertEqual(circle(seat), (5, 3, 20))


class TheOneRuleAcrossFiles(TheOneRule):
    split = True


class Placements(Base):
    def test_exact_for_every_kind_of_nesting(self):
        rng = random.Random(7)

        def anywhere():
            return Placement(Vector(*(rng.uniform(-50, 50) for _ in range(3))),
                             Rotation(*(rng.uniform(-90, 90) for _ in range(3))))

        doc = App.newDocument("Nest")
        target, source = parts.housing(doc), parts.bearing(doc)
        doc.recompute()
        for shape, inner, outer, tgt in itertools.product(
                ("link", "sub"), (False, True), (False, True), (False, True)):
            with self.subTest(shape=shape, inner=inner, outer=outer, target=tgt):
                target.Placement, source.Placement = anywhere(), anywhere()
                asm = doc.addObject("App::Part", "Asm")
                asm.Placement = anywhere()
                if shape == "sub":
                    sub = doc.addObject("App::Part", "Sub")
                    sub.Placement = anywhere()
                    leaf = parts.link(sub, source, "S", anywhere(), inner)
                    top = parts.link(asm, sub, "SubLink", anywhere(), outer)
                    source_path = f"{top.Name}.{leaf.Name}."
                else:
                    source_path = parts.link(asm, source, "S", anywhere(), inner).Name + "."
                target_path = parts.link(asm, target, "T", anywhere(), tgt).Name + "."
                doc.recompute()
                self.assertEqual(
                    core.split_pick(asm, source_path + "Ring.Edge3"),
                    (source_path, source, "Edge3"))
                ref = core.add_reference(asm, target, target_path, source, source_path)
                doc.recompute()
                for i in range(1, len(source.Shape.Edges) + 1):
                    want = asm.getSubObject(f"{source_path}Edge{i}").CenterOfMass
                    got = asm.getSubObject(f"{target_path}{ref.Name}.Edge{i}").CenterOfMass
                    self.assertLess((want - got).Length, 1e-6)
                target.removeObject(ref)
                doc.removeObject(ref.Name)

    def test_two_instances_need_two_references(self):
        asm, target, source = parts.arm()
        parts.link(asm, source, "SecondLink", Placement(Vector(0, 0, 90), Rotation()))
        first = core.add_reference(asm, target, TARGET, source, SOURCE)
        second = core.add_reference(asm, target, TARGET, source, "SecondLink.")
        self.assertNotEqual(first, second)
        self.assertEqual(core.add_reference(asm, target, TARGET, source, SOURCE), first)
        self.assertEqual(len(core.references(target)), 2)

    def test_part_without_a_body(self):
        asm, target, _ = parts.arm()
        step = asm.Document.addObject("Part::Feature", "Step")
        step.Shape = App.ActiveDocument.Bearing.Shape
        parts.link(asm, step, "StepLink", Placement(Vector(1, 2, 3), Rotation(9, 8, 7)))
        recompute_all()
        path, source, element = core.split_pick(asm, "StepLink.Edge3")
        self.assertEqual((path, source, element), ("StepLink.", step, "Edge3"))
        ref = core.add_reference(asm, target, TARGET, source, path)
        recompute_all()
        want = asm.getSubObject("StepLink.Edge3").CenterOfMass
        got = asm.getSubObject(f"{TARGET}{ref.Name}.Edge3").CenterOfMass
        self.assertLess((want - got).Length, 1e-6)

    def test_scaled_part_is_refused(self):
        """It would link to the part's real size, next to what is on the screen."""
        asm, target, source = parts.arm()
        asm.Document.BearingLink.Scale = 0.5
        recompute_all()
        with self.assertRaises(core.InContextError):
            core.split_pick(asm, SOURCE + "Ring.Edge3")
        with self.assertRaises(core.InContextError):
            core.add_reference(asm, target, TARGET, source, SOURCE)
        self.assertEqual(core.references(target), [])

    def test_unfinished_shape_is_refused(self):
        asm, _, source = parts.arm()
        chamfer = source.newObject("PartDesign::Chamfer", "Chamfer")
        chamfer.Base = (asm.Document.Ring, ["Edge3"])
        recompute_all()
        with self.assertRaises(core.InContextError):
            core.split_pick(asm, SOURCE + "Ring.Edge3")
        self.assertIsNotNone(core.split_pick(asm, SOURCE + "Chamfer.Edge3"))


class LoopGuard(Base):
    def test_direct_loop(self):
        for folder in (None, self.folder):
            asm, target, source = parts.arm(folder)
            core.add_reference(asm, target, TARGET, source, SOURCE)
            before = len(source.Group)
            with self.assertRaises(core.CircularReferenceError) as caught:
                core.add_reference(asm, source, SOURCE, target, TARGET)
            self.assertIn("Housing depends on Bearing", str(caught.exception))
            self.assertEqual(len(source.Group), before)
            for name in list(App.listDocuments()):
                App.closeDocument(name)

    def test_loop_through_a_third_part(self):
        asm, a, b = parts.arm()
        c = parts.bearing(asm.Document, "Sleeve")
        parts.link(asm, c, "SleeveLink")
        recompute_all()
        core.add_reference(asm, a, TARGET, b, SOURCE)
        core.add_reference(asm, b, SOURCE, c, "SleeveLink.")
        with self.assertRaises(core.CircularReferenceError) as caught:
            core.add_reference(asm, c, "SleeveLink.", a, TARGET)
        self.assertIn("Housing depends on Bearing depends on Sleeve", str(caught.exception))

    def test_own_second_instance(self):
        asm, target, _ = parts.arm()
        parts.link(asm, target, "SecondLink")
        with self.assertRaises(core.CircularReferenceError):
            core.add_reference(asm, target, TARGET, target, "SecondLink.")

    def test_breaking_a_link_lifts_the_guard(self):
        asm, target, source = parts.arm()
        ref = core.add_reference(asm, target, TARGET, source, SOURCE)
        core.break_link(ref)
        recompute_all()
        core.add_reference(asm, source, SOURCE, target, TARGET)
        recompute_all()
        self.assertTrue(all(o.isValid() for o in asm.Document.Objects))


class FreezeAndBreak(Base):
    def test_freeze(self):
        asm, target, source = parts.arm()
        ref, seat = self.reference(asm, target, source)
        core.freeze(ref)
        parts.set_od(source, 40)
        asm.Document.BearingLink.Placement.Base.x += 3
        recompute_all()
        self.assertEqual(core.state(ref), core.FROZEN)
        with self.assertRaises(core.InContextError):
            core.update_position(ref)
        self.assertEqual(circle(seat), (5, 3, 16))
        core.freeze(ref, False)
        recompute_all()
        self.assertEqual(circle(seat), (5, 3, 20))

    def test_break(self):
        asm, target, source = parts.arm()
        ref, seat = self.reference(asm, target, source)
        core.break_link(ref)
        parts.set_od(source, 40)
        recompute_all()
        self.assertEqual(core.state(ref), core.BROKEN)
        self.assertEqual(circle(seat), (5, 3, 16))
        with self.assertRaises(core.InContextError):
            core.freeze(ref)


    def test_undo_restores_a_broken_link(self):
        for folder in (None, self.folder):
            for frozen in (False, True):
                with self.subTest(folder=folder, frozen=frozen):
                    asm, target, source = parts.arm(folder)
                    doc = target.Document
                    doc.UndoMode = 1
                    ref, seat = self.reference(asm, target, source)
                    core.freeze(ref, frozen)
                    with core.transaction("Break", doc):
                        core.break_link(ref)
                    self.assertEqual(core.state(ref), core.BROKEN)
                    self.assertEqual(circle(seat), (5, 3, 16))
                    doc.undo()
                    self.assertEqual(core.source_of(ref), source)
                    doc.redo()
                    self.assertEqual(core.state(ref), core.BROKEN)
                    doc.undo()
                    core.freeze(ref, False)
                    parts.set_od(source, 35)
                    recompute_all()
                    self.assertEqual(circle(seat), (5, 3, 17.5))
                    for name in list(App.listDocuments()):
                        App.closeDocument(name)


class SolverResidue(Base):
    """FreeCAD's joint solver leaves parts a hair off."""

    def tilted(self, angle, axis=Vector(1, 2, 0)):
        asm, target, source = parts.arm()
        ref, seat = self.reference(asm, target, source)
        link = asm.Document.BearingLink
        link.Placement = link.Placement.multiply(
            Placement(Vector(5e-4, 5e-4, 5e-4), Rotation(axis, angle)))
        recompute_all()
        return ref, seat

    def test_residue_is_not_a_move(self):
        ref, _ = self.tilted(1e-3)
        self.assertEqual(core.state(ref), core.UP_TO_DATE)

    def test_circles_stay_circles(self):
        for degrees in (1e-3, 5e-3):
            with self.subTest(degrees):
                ref, seat = self.tilted(degrees)
                core.update_position(ref)
                recompute_all()
                self.assertEqual(seat.ExternalGeo[2].TypeId, "Part::GeomCircle")
                self.assertAlmostEqual(seat.ExternalGeo[2].Radius, 16, 6)

    def test_a_real_tilt_is_kept(self):
        ref, seat = self.tilted(0.5)
        self.assertEqual(core.state(ref), core.MOVED)
        core.update_position(ref)
        recompute_all()
        self.assertEqual(seat.ExternalGeo[2].TypeId, "Part::GeomEllipse")
        self.assertAlmostEqual(ref.Placement.Rotation.Angle, math.radians(0.5), 9)

    def test_a_small_turn_about_the_axis_is_kept(self):
        ref, _ = self.tilted(0.02, Vector(0, 0, 1))
        self.assertEqual(core.state(ref), core.MOVED)
        core.update_position(ref)
        self.assertAlmostEqual(ref.Placement.Rotation.Angle, math.radians(0.02), 9)

    def test_square_in_any_direction(self):
        rng = random.Random(4)
        for _ in range(200):
            exact = Rotation(rng.choice((0, 90, 180, 270)), rng.choice((0, 90)),
                             rng.choice((0, 90, 180)))
            noise = Rotation(Vector(*(rng.uniform(-1, 1) for _ in range(3))), 3e-3)
            self.assertLess(
                core.squared(noise.multiply(exact)).inverted().multiply(exact).Angle, 1e-9)


class Trouble(Base):
    def test_lost_edge_is_reported(self):
        asm, target, source = parts.arm()
        ref, seat = self.reference(asm, target, source)
        self.assertEqual(core.lost_geometry(ref), {})
        chamfer = source.newObject("PartDesign::Chamfer", "Chamfer")
        chamfer.Base = (asm.Document.Ring, ["Edge3"])
        recompute_all()
        self.assertEqual(core.lost_geometry(ref), {seat: 1})
        source.Tip = asm.Document.Ring
        recompute_all()
        core.reconnect(ref)
        recompute_all()
        self.assertEqual(circle(seat), (5, 3, 16))
        self.assertEqual(core.lost_geometry(ref), {})

    def test_renumbered_edge_still_follows(self):
        asm, target, source = parts.arm()
        ref, seat = self.reference(asm, target, source, "Edge6")
        self.assertEqual(circle(seat), (5, 3, 10))
        chamfer = source.newObject("PartDesign::Chamfer", "Chamfer")
        chamfer.Base = (asm.Document.Ring, ["Edge3"])
        recompute_all()
        self.assertEqual(circle(seat), (5, 3, 10))
        self.assertEqual(core.lost_geometry(ref), {})

    def test_same_edge_twice(self):
        asm, target, source = parts.arm()
        ref, seat = self.reference(asm, target, source)
        self.assertFalse(core.add_to_sketch(seat, ref, "Edge3"))

    def test_source_link_deleted(self):
        asm, target, source = parts.arm()
        ref, _ = self.reference(asm, target, source)
        asm.Document.removeObject("BearingLink")
        recompute_all()
        self.assertEqual(core.state(ref), core.MISSING)

    def test_folder_moved(self):
        asm, target, source = parts.arm(self.folder)
        ref, _ = self.reference(asm, target, source)
        self.assertEqual(ref.AssemblyFile, "Arm.FCStd")
        for doc in App.listDocuments().values():
            doc.save()
        for name in list(App.listDocuments()):
            App.closeDocument(name)
        moved = os.path.join(self.folder, "moved")
        os.mkdir(moved)
        for name in ("Arm", "Bearing", "Housing"):
            os.rename(*(os.path.join(f, name + ".FCStd") for f in (self.folder, moved)))
        App.openDocument(os.path.join(moved, "Arm.FCStd"))
        doc = next(d for d in App.listDocuments().values()
                   if os.path.basename(d.FileName) == "Housing.FCStd")
        self.assertEqual(core.state(doc.Context), core.UP_TO_DATE)

    def test_saved_under_another_name(self):
        asm, target, source = parts.arm()
        for name in ("first", "second"):
            asm.Document.saveAs(os.path.join(self.folder, name + ".FCStd"))
            ref, _ = self.reference(asm, target, source, "Edge3")
        App.closeDocument(asm.Document.Name)
        os.remove(os.path.join(self.folder, "first.FCStd"))
        doc = App.openDocument(os.path.join(self.folder, "second.FCStd"))
        doc.saveAs(os.path.join(self.folder, "third.FCStd"))
        self.assertEqual(core.state(doc.Context), core.UP_TO_DATE)

    def test_assembly_renamed_outside_freecad(self):
        asm, target, source = parts.arm(self.folder)
        self.reference(asm, target, source)
        for doc in (source.Document, target.Document, asm.Document):
            doc.save()
        for name in list(App.listDocuments()):
            App.closeDocument(name)
        os.rename(os.path.join(self.folder, "Arm.FCStd"), os.path.join(self.folder, "New.FCStd"))
        asm = App.openDocument(os.path.join(self.folder, "New.FCStd")).Assembly
        ref, = core.references(App.getDocument("Housing").Housing)
        self.assertEqual(core.find_assembly(ref), asm)
        self.assertEqual(core.state(ref), core.UP_TO_DATE)

    def test_other_assembly_is_not_mistaken_for_a_closed_one(self):
        asm, target, source = parts.arm(self.folder)
        ref, _ = self.reference(asm, target, source)
        other = App.newDocument("Other")
        other.saveAs(os.path.join(self.folder, "Other.FCStd"))
        twin = other.addObject("Assembly::AssemblyObject", "Assembly")
        parts.link(twin, target, "HousingLink")
        parts.link(twin, source, "BearingLink")
        App.closeDocument(asm.Document.Name)
        self.assertEqual(core.state(ref), core.UNKNOWN)

    def test_copy_of_the_folder_is_not_mistaken_for_the_original(self):
        asm, target, source = parts.arm(self.folder)
        self.reference(asm, target, source)
        for doc in (source.Document, target.Document, asm.Document):
            doc.save()
        for name in list(App.listDocuments()):
            App.closeDocument(name)
        copy = shutil.copytree(self.folder, os.path.join(self.folder, "copy"))
        ref = App.openDocument(os.path.join(self.folder, "Housing.FCStd")).Context
        App.openDocument(os.path.join(copy, "Arm.FCStd"))
        self.assertEqual(core.state(ref), core.UNKNOWN)

    def test_source_with_an_error(self):
        """The reference keeps the last good shape. That is not up to date."""
        asm, target, source = parts.arm(self.folder)
        ref, _ = self.reference(asm, target, source)
        source.Document.Ring.Length = 0
        recompute_all()
        self.assertEqual(core.state(ref), core.FAILED)
        self.assertFalse(core.update_position(ref))
        source.Document.Ring.Length = 7
        recompute_all()
        self.assertEqual(core.state(ref), core.UP_TO_DATE)

    def test_assembly_closed(self):
        asm, target, source = parts.arm(self.folder)
        ref, _ = self.reference(asm, target, source)
        App.closeDocument(asm.Document.Name)
        self.assertEqual(core.state(ref), core.UNKNOWN)
        with self.assertRaises(core.InContextError):
            core.update_position(ref)

    def test_unsaved_files_are_explained(self):
        docs = [App.newDocument(n) for n in ("A", "B")]
        source, target = parts.bearing(docs[0]), parts.housing(docs[1])
        with self.assertRaises(core.InContextError) as caught:
            core.add_reference(None, target, TARGET, source, SOURCE)
        self.assertIn("Save", str(caught.exception))

    def test_failed_transaction_leaves_nothing(self):
        asm, target, source = parts.arm()
        asm.Document.UndoMode = 1
        count = len(asm.Document.Objects)
        with self.assertRaises(ZeroDivisionError):
            with core.transaction("x", asm.Document):
                core.add_reference(asm, target, TARGET, source, SOURCE)
                1 / 0
        self.assertEqual(len(asm.Document.Objects), count)

    def test_undo_is_one_step(self):
        for folder in (None, self.folder):
            with self.subTest(files=bool(folder)):
                asm, target, source = parts.arm(folder)
                for doc in App.listDocuments().values():
                    doc.UndoMode = 1
                    doc.clearUndos()
                _, seat = self.reference(asm, target, source)
                self.assertEqual(target.Document.UndoCount, 1)
                target.Document.undo()
                recompute_all()
                self.assertEqual(core.references(target), [])
                self.assertEqual(seat.ExternalGeometry, [])
                target.Document.redo()
                recompute_all()
                self.assertEqual(circle(seat), (5, 3, 16))
            for name in list(App.listDocuments()):
                App.closeDocument(name)


class OldShapes(Base):
    """Finding references that missed a change must not raise false alarms:
    each one recomputes a file and marks it as changed."""

    def sources(self, doc):
        import Part

        def feature(name, shape):
            obj = doc.addObject("Part::Feature", name)
            obj.Shape = shape
            return obj

        yield feature("Sphere", Part.makeSphere(5))
        yield feature("Cone", Part.makeCone(5, 0, 8))
        yield feature("Torus", Part.makeTorus(9, 2))
        boxes = [Part.makeBox(4, 4, 4, Vector(x, 0, 0)) for x in (0, 9, 30)]
        yield feature("Several", Part.makeCompound(boxes))
        yield feature("Turned", boxes[1].rotated(Vector(), Vector(1, 2, 3), 33))
        body = parts.bearing(doc)
        body.Placement = Placement(Vector(3, 4, 5), Rotation(20, 30, 40))
        yield body
        crossing = parts.triangle(doc.addObject("PartDesign::Body", "Lines"))
        crossing.addGeometry([
            Part.LineSegment(Vector(-10, 5, 0), Vector(120, 9, 0)),
            Part.Circle(Vector(40, 5, 0), Vector(0, 0, 1), 20)])
        yield crossing

    def test_no_false_alarms(self):
        doc = App.newDocument("Shapes")
        target = parts.housing(doc)
        for source in self.sources(doc):
            with self.subTest(source.Name):
                doc.recompute()
                ref = target.newObject("PartDesign::SubShapeBinder", "Ref")
                ref.Relative = ref.MakeFace = False
                ref.Support = [(source, ("",))]
                doc.recompute()
                self.assertFalse(core._missed_a_change(ref))


class SketchSources(Base):
    """A driving sketch in the assembly, referenced by the parts."""

    def layout(self, folder=None):
        asm, target, _ = parts.arm(folder)
        sketch = parts.triangle(asm)
        sketch.Placement = Placement(Vector(7, -2, 4), Rotation(25, 0, 0))
        recompute_all()
        if folder:
            asm.Document.save()
        return asm, target, sketch

    def test_every_line_and_point_is_the_one_picked(self):
        for folder in (None, self.folder):
            asm, target, sketch = self.layout(folder)
            seat = target.Document.getObject("Seat")
            ref = core.add_reference(asm, target, TARGET, sketch, "Layout.")
            recompute_all()
            for kind, shapes in (("Edge", sketch.Shape.Edges), ("Vertex", sketch.Shape.Vertexes)):
                for i, shape in enumerate(shapes, 1):
                    name = core.match_element(ref, f"{kind}{i}")
                    got = asm.getSubObject(f"{TARGET}{ref.Name}.{name}")
                    want = shape.CenterOfMass if kind == "Edge" else shape.Point
                    have = got.CenterOfMass if kind == "Edge" else got.Point
                    self.assertLess((want - have).Length, 1e-6)
            lengths = {}
            for i, name in enumerate(("Ground", "Crank", "Rocker"), 2):
                # The drawn shape is what gets clicked, and its order differs
                # from the order the lines were made in.
                drawn = next(j for j, e in enumerate(sketch.Shape.Edges, 1)
                             if abs(e.Length - sketch.getDatum(name).Value) < 1e-6)
                self.assertTrue(core.add_to_sketch(seat, ref, f"Edge{drawn}"))
                lengths[name] = i
            for name, value in (("Ground", 120), ("Crank", 45), ("Rocker", 110)):
                sketch.setDatum(name, App.Units.Quantity(f"{value} mm"))
                recompute_all()
                got = {n: round(self.length(seat.ExternalGeo[i]), 4) for n, i in lengths.items()}
                want = {n: round(sketch.getDatum(n).Value, 4) for n in lengths}
                self.assertEqual(got, want)
            self.assertEqual(core.lost_geometry(ref), {})
            for name in list(App.listDocuments()):
                App.closeDocument(name)

    @staticmethod
    def length(line):
        return (line.StartPoint - line.EndPoint).Length

    def test_sketch_inside_another_body(self):
        asm, target, source = parts.arm()
        rings = asm.Document.Rings
        path, found, element = core.split_pick(asm, "BearingLink.Rings.Edge1")
        self.assertEqual((path, found, element), ("BearingLink.Rings.", rings, "Edge1"))
        ref = core.add_reference(asm, target, TARGET, found, path)
        recompute_all()
        want = asm.getSubObject("BearingLink.Rings.Edge1").CenterOfMass
        got = asm.getSubObject(f"{TARGET}{ref.Name}.Edge1").CenterOfMass
        self.assertLess((want - got).Length, 1e-6)
