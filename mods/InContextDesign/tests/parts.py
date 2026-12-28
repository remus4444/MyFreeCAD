# SPDX-License-Identifier: GPL-3.0-or-later
"""Small models shared by the tests and the example builder."""

import os

import FreeCAD as App
import Part
import Sketcher
from FreeCAD import Placement, Rotation, Vector


def sketch_on_xy(body, name, z=0.0):
    sketch = body.newObject("Sketcher::SketchObject", name)
    plane = next(o for o in body.Origin.OriginFeatures if o.Role == "XY_Plane")
    sketch.AttachmentSupport = [(plane, "")]
    sketch.MapMode = "FlatFace"
    sketch.AttachmentOffset = Placement(Vector(0, 0, z), Rotation())
    return sketch


def add_circle(sketch, diameter, name=None):
    index = sketch.addGeometry(Part.Circle(Vector(), Vector(0, 0, 1), diameter / 2))
    sketch.addConstraint(Sketcher.Constraint("Coincident", index, 3, -1, 1))
    constraint = sketch.addConstraint(Sketcher.Constraint("Diameter", index, diameter))
    if name:
        sketch.renameConstraint(constraint, name)
    return index


def pad(body, sketch, length, name):
    feature = body.newObject("PartDesign::Pad", name)
    feature.Profile = sketch
    feature.Length = length
    sketch.Visibility = False
    return feature


def bearing(doc, name="Bearing", od=32, bore=20, width=7):
    """A 71804 ring. Edge3 is its outer edge at the top."""
    body = doc.addObject("PartDesign::Body", name)
    rings = sketch_on_xy(body, "Rings")
    add_circle(rings, od, "OD")
    add_circle(rings, bore, "Bore")
    pad(body, rings, width, "Ring")
    return body


def set_od(body, value):
    rings = next(o for o in body.Group if o.Name.startswith("Rings"))
    rings.setDatum("OD", App.Units.Quantity(f"{value} mm"))


def housing(doc, name="Housing", size=50, height=15):
    body = doc.addObject("PartDesign::Body", name)
    block = sketch_on_xy(body, "Block")
    h = size / 2
    corners = [Vector(-h, -h, 0), Vector(h, -h, 0), Vector(h, h, 0), Vector(-h, h, 0)]
    for i in range(4):
        block.addGeometry(Part.LineSegment(corners[i], corners[(i + 1) % 4]))
    pad(body, block, height, "BlockPad")
    sketch_on_xy(body, "Seat", height)
    return body


def triangle(parent, name="Layout", ground=100, crank=40, rocker=90):
    """A closed sketch with three named lengths, drawn in that order."""
    sketch = parent.newObject("Sketcher::SketchObject", name)
    a, b, c = Vector(), Vector(ground, 0, 0), Vector(15, 37, 0)
    for start, end in ((a, b), (a, c), (b, c)):
        sketch.addGeometry(Part.LineSegment(start, end))
    for args in (("Coincident", 0, 1, -1, 1), ("PointOnObject", 0, 2, -1),
                 ("Coincident", 1, 1, 0, 1), ("Coincident", 2, 1, 0, 2),
                 ("Coincident", 2, 2, 1, 2)):
        sketch.addConstraint(Sketcher.Constraint(*args))
    for i, (label, value) in enumerate(
            (("Ground", ground), ("Crank", crank), ("Rocker", rocker))):
        index = sketch.addConstraint(Sketcher.Constraint("Distance", i, value))
        sketch.renameConstraint(index, label)
    return sketch


def link(parent, obj, name, placement=None, transform=False):
    item = parent.newObject("App::Link", name)
    item.LinkedObject = obj
    item.LinkTransform = transform
    item.Placement = placement or Placement()
    return item


HOUSING_AT = Placement(Vector(100, 20, 0), Rotation(Vector(0, 0, 1), 30))
BEARING_IN_HOUSING = Placement(Vector(5, 3, 15), Rotation())


def arm(folder=None):
    """Assembly with a housing and a bearing 5, 3 off its centre.

    With a folder, every part goes in its own saved file.
    Returns (assembly, housing body, bearing body).
    """
    if folder:
        docs = [App.newDocument(n) for n in ("BearingFile", "HousingFile", "ArmFile")]
    else:
        docs = [App.newDocument("Arm")] * 3
    ring, box = bearing(docs[0]), housing(docs[1])
    asm = docs[2].addObject("Assembly::AssemblyObject", "Assembly")
    if folder:
        for doc, name in zip(docs, ("Bearing", "Housing", "Arm")):
            doc.recompute()
            doc.saveAs(os.path.join(folder, name + ".FCStd"))
    link(asm, box, "HousingLink", HOUSING_AT)
    link(asm, ring, "BearingLink", HOUSING_AT.multiply(BEARING_IN_HOUSING))
    for doc in docs:
        doc.recompute()
    if folder:
        docs[2].save()
    return asm, box, ring


# --- real joints -----------------------------------------------------------


def joints(asm):
    found = [o for o in asm.Group if o.isDerivedFrom("Assembly::JointGroup")]
    return found[0] if found else asm.newObject("Assembly::JointGroup", "Joints")


def ground(asm, item):
    import JointObject

    joint = joints(asm).newObject("App::FeaturePython", "GroundedJoint")
    JointObject.GroundedJoint(joint, item)
    if joint.ViewObject:
        JointObject.ViewProviderGroundedJoint(joint.ViewObject)
    return joint


def revolute(asm, first, second, offset2=None):
    """Joint two circular edges, given as assembly subnames."""
    import JointObject

    joint = joints(asm).newObject("App::FeaturePython", "Revolute")
    JointObject.Joint(joint, JointObject.JointTypes.index("Revolute"))
    if joint.ViewObject:
        JointObject.ViewProviderJoint(joint.ViewObject)
    if offset2:
        joint.Offset2 = offset2
    # The way FreeCAD's own joint tool does it. Other forms look the same but
    # make the file depend on itself, or jump to another edge later.
    import UtilsAssembly

    refs = []
    for name in (first, second):
        part, sub = UtilsAssembly.getComponentReference(asm, asm, name)
        refs.append([part, [sub, sub]])
    joint.Proxy.setJointConnectors(joint, refs)
    return joint
