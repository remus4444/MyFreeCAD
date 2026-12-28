# SPDX-License-Identifier: GPL-3.0-or-later
"""Lines that snap to being in line with straight edges of any part.

FreeCAD makes a line horizontal if it is drawn within 2 degrees of that. This
does the same for edges: if the line starts on an edge, or where the edge would
go on, and runs within 2 degrees of it, it is laid along the edge.
"""

import contextlib
import math

import Part
import Sketcher
from FreeCAD import Vector
from PySide import QtCore

from . import core

TOOLS = ("Sketcher_CreateLine", "Sketcher_CreatePolyline", "Sketcher_CompLine")
ANGLE = math.radians(2)
REACH = 6  # screen points that the start can be off the edge
SHORTEST = 15  # screen points; below that, a line has no clear direction
_SPOTS = 8  # places on an edge that are tried, to see if it is hidden
STEP = "Make collinear"  # in the undo list


class Edge:
    """A straight edge as it lies in the sketch."""

    def __init__(self, ends, to_sketch):
        self.ends = ends  # in the assembly
        start, end = (_flat(to_sketch.multVec(p)) for p in ends)
        self.start, self.length = start, (end - start).Length
        self.along = (end - start) / self.length if self.length > 1e-6 else None

    def nearest(self, point):
        return self.start + self.along * (point - self.start).dot(self.along)

    def crossing(self, start, direction):
        """Where a line through start meets this edge's line, or None."""
        across = self.along.cross(direction).z
        if abs(across) < 0.05:
            return None  # nearly parallel
        return self.start + self.along * ((start - self.start).cross(direction).z / across)

    def key(self):
        return frozenset(core.rounded(p) for p in self.ends)


class Tracker:
    """Knows where the running line tool started its line, and what is in line."""

    def __init__(self, helper):
        self.helper, self.sketch = helper, helper.sketch
        self.edges = None  # looked up when first needed
        self.start = None  # of the line being drawn, in the sketch
        self.count = self.sketch.GeometryCount
        self.names, self.camera = {}, None
        self.pending = None  # (object, element) the next line gets in line with

    # --- following the tool

    def pressed(self, point):
        self.start = point

    def cancelled(self):
        self.start = self.pending = None

    def refresh(self):
        """Look whether the tool has finished a line meanwhile."""
        count = self.sketch.GeometryCount
        if count == self.count:
            return
        grown, self.count = count > self.count, count
        pending, self.start, self.pending = self.pending, None, None
        line = self.sketch.Geometry[-1] if grown and count else None
        if not isinstance(line, Part.LineSegment):
            return
        if self.sketch.Document.getBookedTransactionID():
            self.start = _flat(line.EndPoint)  # a polyline goes on from there
        if pending:
            align(self.sketch, count - 1, *pending)

    # --- finding

    def _collect(self):
        self.edges = []
        to_sketch = self.helper.editing_transform().inverse()
        for item in self.helper.asm.Group:
            for edge in core.shown_edges(self.helper.asm, item):
                if isinstance(getattr(edge, "Curve", None), Part.Line):
                    found = Edge((edge.valueAt(edge.FirstParameter),
                                  edge.valueAt(edge.LastParameter)), to_sketch)
                    if found.along:
                        self.edges.append(found)

    def find(self, position):
        """(picked name, edge, where the line should end), or None."""
        self.refresh()
        if self.start is None:
            return None
        end = self.helper.on_sketch(position)
        if end is None or self.apart(self.start, end) < SHORTEST:
            return None
        if self.edges is None:
            self._collect()
        direction = (end - self.start).normalize()
        close = []
        for edge in self.edges:
            turn = abs(edge.along.cross(direction).z)
            if turn > math.sin(ANGLE):
                continue
            off = self.apart(self.start, edge.nearest(self.start))
            if off <= REACH:
                close.append((round(off), round(turn, 3), edge))
        for _, _, edge in sorted(close, key=lambda c: c[:2]):
            name = self._name(edge)
            if name:
                return name, edge, edge.nearest(end)
        return None

    def straight(self, subname):
        """The Edge with this picked name, or None if it is round."""
        shape = self.helper.asm.getSubObject(subname)
        if not isinstance(getattr(shape, "Curve", None), Part.Line):
            return None
        edge = Edge((shape.valueAt(shape.FirstParameter), shape.valueAt(shape.LastParameter)),
                    self.helper.editing_transform().inverse())
        return edge if edge.along else None

    def apart(self, one, other):
        """In screen points."""
        to_view = self.helper.editing_transform()
        return QtCore.QLineF(*(self.helper.on_screen(to_view.multVec(p))
                               for p in (one, other))).length()

    def _name(self, edge):
        """The picked name of an edge if some of it can be seen."""
        camera = self.helper.view.getCamera(), self.helper.view.getSize()
        if camera != self.camera:
            self.camera, self.names = camera, {}
        if edge not in self.names:
            self.names[edge] = self._find_name(edge)
        return self.names[edge]

    def _find_name(self, edge):
        area = QtCore.QRectF(self.helper.surface.rect())
        one, other = edge.ends
        for i in range(_SPOTS):
            spot = one + (other - one) * ((i + 0.5) / _SPOTS)
            position = self.helper.on_screen(spot)
            hit = self.helper.find(position) if area.contains(position) else None
            if not hit or not hit["Component"].startswith("Edge"):
                continue
            shape = self.helper.asm.getSubObject(hit["SubName"])
            if edge.key() == frozenset(core.rounded(v.Point) for v in shape.Vertexes):
                allowed, _ = self.helper.allows(hit["SubName"])
                return hit["SubName"] if allowed else None
        return None


def align(sketch, line, obj, element):
    """Constrain a line that was just drawn to be in line with a guide."""
    numbers = core.external_numbers(sketch, obj, element)
    if not numbers:
        return
    guide = numbers[0]
    # Being horizontal, or having a point on the edge, follows from it. FreeCAD
    # would call the sketch redundant.
    implied = [i for i, c in enumerate(sketch.Constraints)
               if (c.Type in ("Horizontal", "Vertical") and (c.First, c.FirstPos) == (line, 0))
               or (c.Type == "PointOnObject" and (c.First, c.Second) == (line, guide))
               or (c.Type == "Parallel" and {c.First, c.Second} == {line, guide})]
    doc = sketch.Document
    # A polyline has its own undo step open.
    step = (contextlib.nullcontext() if doc.getBookedTransactionID()
            else core.transaction(STEP, doc))
    with step:
        if implied:
            sketch.delConstraints(implied)
        if not _add(sketch, "Tangent", line, guide):
            # One end is already tied to the edge, for example to its corner.
            for end in (1, 2):
                _add(sketch, "PointOnObject", line, end, guide)
        sketch.solve()
        doc.recompute()


def _add(sketch, *constraint):
    """Add a constraint, unless it says something the sketch already knows."""
    index = sketch.addConstraint(Sketcher.Constraint(*constraint))
    if sketch.solve() == 0 and not sketch.RedundantConstraints \
            and not sketch.PartiallyRedundantConstraints:
        return True
    sketch.delConstraint(index)
    sketch.solve()
    return False


def _flat(point):
    return Vector(point.x, point.y, 0)
