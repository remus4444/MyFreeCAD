# SPDX-License-Identifier: GPL-3.0-or-later
"""Shows what a click would snap to, and finds the centres of round edges.

A centre has nothing in the 3D view that could be picked, so it is looked for
here: near the mouse, and only if some of its edge can be seen.
"""

import Part
from FreeCAD import Vector
from PySide import QtCore, QtGui, QtWidgets

from . import core

SNAP = 8  # screen points; a centre is harder to hit than an edge
MIDDLE = 10  # along an edge, so it can be more
NEAR = 60  # from here on, centres are marked
_SHOWN = 3  # centres marked at once
_SAMPLES = 12  # spots on an edge that are tried
_ORANGE = "#e8590c"


class Mark(QtWidgets.QWidget):
    """A small orange cross on top of the 3D view. With a text, a square and a label.

    Not in the scene: the markers of joints would cover it there, and those are
    often in the very same place.
    """

    def __init__(self, surface, text=""):
        super().__init__(surface)
        self.text = text
        self.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents)
        font = self.font()
        font.setBold(True)
        self.setFont(font)
        self.label = QtCore.QRect()
        if text:
            size = self.fontMetrics().size(0, text)
            # Above the mouse. FreeCAD writes the coordinates next to it.
            self.label = QtCore.QRect(14, 0, size.width() + 12, size.height() + 2)
        self.spot = QtCore.QPoint(7, self.label.height() + 10 if text else 7)
        self.resize(max(15, self.label.right() + 1), self.spot.y() + 8)

    def put(self, position):
        self.move(position.toPoint() - self.spot)
        self.show()

    def paintEvent(self, _):
        painter = QtGui.QPainter(self)
        painter.translate(self.spot)
        if not self.text:
            for color, width in ((QtCore.Qt.white, 4), (QtGui.QColor(_ORANGE), 2)):
                painter.setPen(QtGui.QPen(color, width))
                painter.drawLine(0, -6, 0, 6)
                painter.drawLine(-6, 0, 6, 0)
        else:
            painter.setRenderHint(QtGui.QPainter.Antialiasing)
            painter.setBrush(QtGui.QColor(_ORANGE))
            painter.setPen(QtGui.QPen(QtCore.Qt.white, 1.5))
            painter.drawRect(QtCore.QRectF(-4, -4, 8, 8))
            painter.translate(-self.spot)
            painter.setPen(QtCore.Qt.NoPen)
            painter.drawRoundedRect(self.label, 4, 4)
            painter.setPen(QtCore.Qt.white)
            painter.drawText(self.label, QtCore.Qt.AlignCenter, self.text)
        painter.end()


class Marks:
    """The centres near the mouse, and the spot a click would snap to."""

    def __init__(self, helper, near=NEAR):
        self.helper, self.near = helper, near
        self.asm, self.surface = helper.asm, helper.surface
        self.centers = None  # looked up when first needed
        self.names = {}  # centre: picked name of an edge around it
        self.camera, self.places, self.seen = None, [], {}
        self.touched = None  # (name, centre) of the round edge the mouse was on last
        self.crosses = {}  # centre: Mark
        self.target = None  # (point, Mark)
        self.timer = QtCore.QTimer(self.surface)  # the view can turn without the mouse
        self.timer.timeout.connect(self.place)

    # --- finding

    def _collect(self):
        """Every centre, with some spots on its edges, in the assembly's coordinates."""
        found = {}
        transform = self.helper.editing_transform()
        normal = transform.multVec(_Z) - transform.multVec(_O)
        for item in self.asm.Group:
            for edge in core.shown_edges(self.asm, item):
                circle = _circle(edge)
                first, last = edge.ParameterRange if circle else (0, 0)
                # A small rounding has its centre inside the part, where nobody looks
                # for one. Seen from the side there is no circle in the sketch.
                if last - first < 3.1 or abs(circle.Axis.dot(normal)) < 0.02:
                    continue
                spots = [edge.valueAt(first + (last - first) * (i + 0.5) / _SAMPLES)
                         for i in range(_SAMPLES)]
                around = found.setdefault(core.rounded(circle.Center), (circle.Center, []))[1]
                around.append((not edge.isClosed(), spots))
        for _, around in found.values():
            around.sort(key=lambda a: a[0])  # a hole before the rounded end around it
        self.centers = found

    def _look(self):
        """Where the centres are on the screen now."""
        if self.centers is None:
            self._collect()
        view = self.helper.view
        camera = view.getCamera(), view.getSize()
        if camera != self.camera:
            self.camera, self.seen = camera, {}
            self.places = [(key, center, self.helper.on_screen(center))
                           for key, (center, _) in self.centers.items()]

    def _name(self, key):
        """The picked name of an edge with this centre that can be seen, or None."""
        if key not in self.seen:
            self.seen[key] = self._find_name(key)
        return self.seen[key]

    def _find_name(self, key):
        area, outside = QtCore.QRectF(self.surface.rect()), True
        for _, spots in self.centers[key][1]:
            for spot in spots:
                position = self.helper.on_screen(spot)
                if not area.contains(position):
                    continue
                outside = False
                hit = self.helper.find(position)
                if hit and hit["Component"].startswith("Edge"):
                    circle = _circle(self.asm.getSubObject(hit["SubName"]))
                    if circle and core.rounded(circle.Center) == key:
                        self.names[key] = hit["SubName"]
                        return hit["SubName"]
        # Zoomed in so far that the whole edge is outside the view.
        return self.names.get(key) if outside else None

    def around(self, position, reach):
        """[(name, centre)] of the visible centres up to this far away, nearest first."""
        self._look()
        direction = self.helper.view.getViewDirection()
        close = []
        for key, center, place in self.places:
            off = QtCore.QLineF(place, position).length()
            if off <= reach:
                close.append((round(off), center.dot(direction), key, center))
        found, taken = [], []
        for _, _, key, center in sorted(close, key=lambda c: c[:2]):
            place = self.helper.on_screen(center)
            # Of centres behind each other, the one in front.
            if any(QtCore.QLineF(place, other).length() < 2 for other in taken):
                continue
            name = self._name(key)
            if name:
                found.append((name, center))
                taken.append(place)
                if len(found) == _SHOWN:
                    break
        return found

    def center_at(self, position):
        """A hit like the ones of Picker.find, or None."""
        found = self.around(position, SNAP)[:1]
        if found and self.touched:
            # Of round edges behind each other, the one that was pointed at.
            place, other = map(self.helper.on_screen, (found[0][1], self.touched[1]))
            if QtCore.QLineF(place, other).length() < 2:
                found = [self.touched]
        for name, center in found:
            return {"SubName": name, "Component": name.rpartition(".")[2], "point": "center",
                    "x": center.x, "y": center.y, "z": center.z}
        return None

    # --- showing

    def update(self, position, hit):
        """Mark the centres near the mouse and what would be snapped to."""
        if hit and not hit.get("point"):
            circle = _circle(self.asm.getSubObject(hit["SubName"]))
            if circle:
                self.touched = hit["SubName"], circle.Center
        wanted = {}
        if position is not None and self.near:
            wanted = {core.rounded(c): c for _, c in self.around(position, self.near)}
            if hit and self.near > SNAP and hit.get("point") != "middle":
                middle = middle_of(self.asm.getSubObject(hit["SubName"]))
                if middle:
                    wanted[core.rounded(middle)] = middle
        for key in [k for k in self.crosses if k not in wanted]:
            _drop(self.crosses.pop(key)[1])
        for key, center in wanted.items():
            if key not in self.crosses:
                self.crosses[key] = center, Mark(self.surface)
        text = _WORDS.get(hit.get("point"), "On edge") if hit else ""
        if self.target and self.target[1].text != text:
            _drop(self.target[1])
            self.target = None
        if hit:
            mark = self.target[1] if self.target else Mark(self.surface, text)
            self.target = Vector(hit["x"], hit["y"], hit["z"]), mark
        self.place()
        if self.crosses or self.target:
            self.timer.start(50)
        else:
            self.timer.stop()

    def place(self):
        for point, mark in (*self.crosses.values(), *([self.target] if self.target else ())):
            mark.put(self.helper.on_screen(point))

    def close(self):
        self.update(None, None)
        self.timer.deleteLater()


_WORDS = {"center": "Center", "middle": "Middle", "corner": "Corner", "line": "Collinear"}
_O, _Z = Vector(0, 0, 0), Vector(0, 0, 1)


def _drop(mark):
    mark.hide()
    mark.deleteLater()


def _circle(edge):
    curve = getattr(edge, "Curve", None)
    return curve if isinstance(curve, Part.Circle) else None


def middle_of(edge):
    """The middle of a straight edge, else None."""
    if not isinstance(getattr(edge, "Curve", None), Part.Line):
        return None
    return edge.valueAt(sum(edge.ParameterRange) / 2)
