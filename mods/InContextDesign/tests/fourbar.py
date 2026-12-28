# SPDX-License-Identifier: GPL-3.0-or-later
"""A four-bar whose parts all follow one driving sketch in the assembly.

Pivots: A and D on the ground, B between crank and coupler, C between coupler
and rocker.
"""

import math
import os

import FreeCAD as App
import Part
import parts
import Sketcher
from FreeCAD import Vector

START = {"Ground": 100, "Crank": 40, "Coupler": 90, "Rocker": 70, "Angle": 60, "Pin": 8}
# part: its two pivots, and the height it sits at
BARS = {"Ground": ("AD", 0), "Crank": ("AB", 5), "Rocker": ("DC", 5), "Coupler": ("BC", 10)}
THICK, END_RADIUS = 5, 9


def pivots(d):
    """Where the pivots should be, worked out without FreeCAD."""
    a, dd = Vector(), Vector(d["Ground"], 0, 0)
    t = math.radians(d["Angle"])
    b = Vector(d["Crank"] * math.cos(t), d["Crank"] * math.sin(t), 0)
    gap = dd - b
    along = (d["Coupler"] ** 2 - d["Rocker"] ** 2 + gap.Length ** 2) / (2 * gap.Length)
    up = math.sqrt(d["Coupler"] ** 2 - along ** 2)
    unit = gap / gap.Length
    c = b + unit * along + Vector(-unit.y, unit.x, 0) * up
    return {"A": a, "B": b, "C": c, "D": dd}


def driving_sketch(asm):
    """Lines Ground, Crank, Coupler, Rocker, then a pin circle on A, B, C, D."""
    p = pivots(START)
    s = asm.newObject("Sketcher::SketchObject", "Driving")
    for ends in ("AD", "AB", "BC", "DC"):
        s.addGeometry(Part.LineSegment(p[ends[0]], p[ends[1]]))
    for name in "ABCD":
        s.addGeometry(Part.Circle(p[name], Vector(0, 0, 1), START["Pin"] / 2))
    for args in (("Coincident", 0, 1, -1, 1), ("PointOnObject", 0, 2, -1),
                 ("Coincident", 1, 1, 0, 1), ("Coincident", 2, 1, 1, 2),
                 ("Coincident", 3, 1, 0, 2), ("Coincident", 3, 2, 2, 2),
                 ("Coincident", 4, 3, 0, 1), ("Coincident", 5, 3, 1, 2),
                 ("Coincident", 6, 3, 2, 2), ("Coincident", 7, 3, 0, 2),
                 ("Equal", 4, 5), ("Equal", 4, 6), ("Equal", 4, 7)):
        s.addConstraint(Sketcher.Constraint(*args))
    for i, name in enumerate(("Ground", "Crank", "Coupler", "Rocker")):
        s.renameConstraint(
            s.addConstraint(Sketcher.Constraint("Distance", i, START[name])), name)
    s.renameConstraint(s.addConstraint(Sketcher.Constraint(
        "Angle", 0, 1, 1, 1, math.radians(START["Angle"]))), "Angle")
    s.renameConstraint(
        s.addConstraint(Sketcher.Constraint("Diameter", 4, START["Pin"])), "Pin")
    return s


def set_dimension(asm, name, value):
    sketch = asm.getObject("Driving") or asm.Document.Driving
    unit = "deg" if name == "Angle" else "mm"
    sketch.setDatum(name, App.Units.Quantity(f"{value} {unit}"))


def start(folder=None):
    """The driving sketch and four empty parts, each with an empty sketch."""
    docs = {}
    for name in BARS:
        docs[name] = App.newDocument(name + "File") if folder else None
    top = App.newDocument("FourBar")
    bodies = {}
    for name, (_, z) in BARS.items():
        doc = docs[name] or top
        body = doc.addObject("PartDesign::Body", name + "Bar")
        parts.sketch_on_xy(body, "Profile", z)
        doc.recompute()
        if folder:
            doc.saveAs(os.path.join(folder, name + "Bar.FCStd"))
        bodies[name] = body
    asm = top.addObject("Assembly::AssemblyObject", "Assembly")
    if folder:
        top.saveAs(os.path.join(folder, "FourBar.FCStd"))
    driving_sketch(asm)
    for name, body in bodies.items():
        parts.link(asm, body, name + "Link")
    top.recompute()
    return asm, bodies


def profile(body):
    return next(o for o in body.Group if o.Name.startswith("Profile"))


def finish(body):
    """Draw the bar around the two converted pin circles and pad it."""
    s = profile(body)
    one, two = (g.Center for g in s.ExternalGeo[2:4])
    u = (two - one) / (two - one).Length
    n = Vector(-u.y, u.x, 0) * END_RADIUS
    base = s.GeometryCount
    turn = math.atan2(n.y, n.x)
    up = Vector(0, 0, 1)
    s.addGeometry(Part.ArcOfCircle(Part.Circle(one, up, END_RADIUS), turn, turn + math.pi))
    s.addGeometry(Part.LineSegment(one - n, two - n))
    s.addGeometry(
        Part.ArcOfCircle(Part.Circle(two, up, END_RADIUS), turn + math.pi, turn + 2 * math.pi))
    s.addGeometry(Part.LineSegment(two + n, one + n))
    a, low, b, high = range(base, base + 4)
    for args in (("Coincident", a, 3, -3, 3), ("Coincident", b, 3, -4, 3),
                 ("Tangent", a, 2, low, 1), ("Tangent", low, 2, b, 1),
                 ("Tangent", b, 2, high, 1), ("Tangent", high, 2, a, 1),
                 ("Equal", a, b), ("Radius", a, END_RADIUS)):
        s.addConstraint(Sketcher.Constraint(*args))
    if s.solve() or not s.FullyConstrained:
        raise AssertionError(f"{body.Label}: the outline is not fully constrained")
    parts.pad(body, s, THICK, "Bar")
    body.Document.recompute()


def _hole_edges(body, top):
    z = BARS[body.Name[:-3]][1] + (THICK if top else 0)
    return [
        (i, e) for i, e in enumerate(body.Shape.Edges, 1)
        if e.isClosed() and hasattr(e.Curve, "Radius") and abs(e.CenterOfMass.z - z) < 1e-6]


def join(asm, bodies):
    """Ground the ground bar and put a revolute joint on every pivot."""
    where = pivots(START)

    def edge(name, pivot, top):
        body = bodies[name]
        i, _ = min(_hole_edges(body, top), key=lambda x: (
            Vector(x[1].Curve.Center.x, x[1].Curve.Center.y, 0) - where[pivot]).Length)
        return f"{name}Link.{body.Tip.Name}.Edge{i}"

    parts.ground(asm, asm.Document.GroundLink)
    for low, high, pivot in (("Ground", "Crank", "A"), ("Ground", "Rocker", "D"),
                             ("Crank", "Coupler", "B"), ("Rocker", "Coupler", "C")):
        parts.revolute(asm, edge(low, pivot, True), edge(high, pivot, False))
    asm.Document.recompute()
    return asm.solve()


def measure(asm, bodies):
    """Pin distance and hole size of each bar, and the worst gap at a pivot."""
    size, placed = {}, {}
    for name, body in bodies.items():
        holes = [e for _, e in _hole_edges(body, False)]
        if len(holes) != 2:
            raise AssertionError(f"{name} has {len(holes)} holes")
        size[name] = (holes[0].Curve.Center - holes[1].Curve.Center).Length
        size[name + " hole"] = max(2 * h.Curve.Radius for h in holes)
        at = asm.Document.getObject(name + "Link").Placement
        placed[name] = [at * h.Curve.Center for h in holes]
    gap = 0
    for one, two in (("Ground", "Crank"), ("Ground", "Rocker"),
                     ("Crank", "Coupler"), ("Rocker", "Coupler")):
        gap = max(gap, min(
            math.hypot(p.x - q.x, p.y - q.y) for p in placed[one] for q in placed[two]))
    return size, gap
