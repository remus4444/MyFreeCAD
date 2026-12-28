# SPDX-License-Identifier: GPL-3.0-or-later
"""Makes the files in examples/. Run inside FreeCAD with its window open.

Arm: an elbow without a bearing seat, ready for the walkthrough in the README.
FourBar: finished, every bar linked to the sketch "Driving".
"""

import math
import os

import FreeCAD as App
import FreeCADGui as Gui
import fourbar
import Part
import parts
import Sketcher
import test_fourbar
from FreeCAD import Placement, Rotation, Vector

HINGE, SEAT = Vector(-19, -19, 0), Vector(5, 3, 0)


def circle_at(sketch, where, diameter):
    i = sketch.addGeometry(Part.Circle(where, Vector(0, 0, 1), diameter / 2))
    for args in (("DistanceX", -1, 1, i, 3, where.x), ("DistanceY", -1, 1, i, 3, where.y),
                 ("Diameter", i, diameter)):
        sketch.addConstraint(Sketcher.Constraint(*args))


def housing(doc):
    body = parts.housing(doc)
    circle_at(doc.Block, HINGE, 6)
    doc.removeObject("Seat")
    return body


def sleeve(doc):
    """An arm that turns on the housing and carries the bearing on a post."""
    body = doc.addObject("PartDesign::Body", "Sleeve")
    plate = parts.sketch_on_xy(body, "Plate", 17)
    n = Vector(-(SEAT - HINGE).y, (SEAT - HINGE).x, 0).normalize() * 12
    turn, up = math.atan2(n.y, n.x), Vector(0, 0, 1)
    plate.addGeometry(Part.ArcOfCircle(Part.Circle(HINGE, up, 12), turn, turn + math.pi))
    plate.addGeometry(Part.LineSegment(HINGE - n, SEAT - n))
    plate.addGeometry(
        Part.ArcOfCircle(Part.Circle(SEAT, up, 12), turn + math.pi, turn + 2 * math.pi))
    plate.addGeometry(Part.LineSegment(SEAT + n, HINGE + n))
    for i in range(4):
        plate.addConstraint(Sketcher.Constraint("Tangent", i, 2, (i + 1) % 4, 1))
    plate.addConstraint(Sketcher.Constraint("Equal", 0, 2))
    parts.pad(body, plate, 5, "PlatePad")
    for name, where, diameter, length in (("Pin", HINGE, 6, 2), ("Post", SEAT, 20, 8)):
        sketch = parts.sketch_on_xy(body, name, 17)
        circle_at(sketch, where, diameter)
        parts.pad(body, sketch, length, name + "Pad").Reversed = True
    return body


def rim(body, radius, z):
    """Name of the full circle with this radius at this height."""
    for i, edge in enumerate(body.Shape.Edges, 1):
        if (edge.isClosed() and abs(edge.Curve.Radius - radius) < 1e-6
                and abs(edge.CenterOfMass.z - z) < 1e-6):
            return f"{body.Tip.Name}.Edge{i}"
    raise ValueError(f"{body.Label} has no such circle")


def paint(body, color):
    body.ViewObject.ShapeAppearance = (App.Material(DiffuseColor=color),)


def save(asm):
    asm.recompute(True)
    App.setActiveDocument(asm.Document.Name)
    for doc in App.listDocuments().values():
        doc.recompute()
        for obj in doc.Objects:
            if obj.isDerivedFrom("Sketcher::SketchObject") and obj.Name != "Driving":
                obj.Visibility = False
        view = Gui.getDocument(doc.Name).activeView()
        view.viewIsometric()
        view.fitAll()
    Gui.setActiveDocument(asm.Document.Name)
    for doc in App.listDocuments().values():
        doc.save()


def arm(folder):
    bodies = {}
    for name, make, color in (("Bearing", parts.bearing, (.75, .77, .8)),
                              ("Sleeve", sleeve, (.85, .45, .2)),
                              ("Housing", housing, (.3, .5, .7))):
        doc = App.newDocument(name)
        bodies[name] = make(doc)
        doc.recompute()
        paint(bodies[name], color)
        doc.saveAs(os.path.join(folder, name + ".FCStd"))
    top = App.newDocument("Arm")
    asm = top.addObject("Assembly::AssemblyObject", "Assembly")
    top.saveAs(os.path.join(folder, "Arm.FCStd"))
    for name, body in bodies.items():
        at = Placement(SEAT + Vector(0, 0, 9), Rotation()) if name == "Bearing" else None
        parts.link(asm, body, name + "Link", at)
    top.recompute()
    parts.ground(asm, top.HousingLink)
    parts.revolute(asm, "HousingLink." + rim(bodies["Housing"], 3, 15),
                   "SleeveLink." + rim(bodies["Sleeve"], 3, 15)).Label = "Elbow"
    parts.revolute(asm, "SleeveLink." + rim(bodies["Sleeve"], 10, 9),
                   "BearingLink." + rim(bodies["Bearing"], 10, 0)).Label = "Bearing on post"
    if asm.solve():
        raise RuntimeError("The arm does not solve")
    save(asm)
    return asm, bodies


def four_bar(folder):
    asm, bodies = fourbar.start()
    asm.Document.saveAs(os.path.join(folder, "FourBar.FCStd"))
    colors = ((.45, .45, .5), (.85, .35, .2), (.2, .5, .85), (.9, .7, .2))
    for (name, body), color in zip(bodies.items(), colors):
        test_fourbar.convert(asm, body, name)
        body.Document.recompute()
        fourbar.finish(body)
        paint(body, color)
        body.Visibility = False  # only shown through its link
    if fourbar.join(asm, bodies):
        raise RuntimeError("The four-bar does not solve")
    save(asm)
    return asm, bodies


def build(root):
    for name, make in (("Arm", arm), ("FourBar", four_bar)):
        folder = os.path.join(root, name)
        os.makedirs(folder, exist_ok=True)
        asm, _ = make(folder)
        yield asm
        for doc in list(App.listDocuments()):
            App.closeDocument(doc)
