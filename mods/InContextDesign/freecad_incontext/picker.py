# SPDX-License-Identifier: GPL-3.0-or-later
"""Picking other parts while a sketch is open.

An open sketch swallows clicks and hovering on everything else, so FreeCAD's
selection never hears about them. The mouse events do reach the 3D view, and
the view can still say what is under a point, so this does its own picking.
"""

import FreeCADGui as Gui
from PySide import QtCore, QtWidgets

RADIUS = 6  # screen points
_KINDS = ("Vertex", "Edge", "Face")


class Picker(QtCore.QObject):
    """Calls on_pick(subname, guide) for clicks on other parts of asm."""

    kinds = _KINDS  # what can be picked, best first

    def __init__(self, asm, own_path, on_pick, on_stop, on_hover=None):
        super().__init__()
        self.asm, self.own_path = asm, own_path
        self.on_pick, self.on_stop = on_pick, on_stop
        self.view = Gui.getDocument(asm.Document.Name).activeView()
        self.surface = self.view.graphicsView().viewport()
        self.on_hover, self.hovered = on_hover, None
        self.running = False

    def start(self):
        self.running = True
        QtWidgets.QApplication.instance().installEventFilter(self)
        self.surface.setCursor(QtCore.Qt.PointingHandCursor)

    def stop(self):
        if not self.running:
            return
        self.running = False
        QtWidgets.QApplication.instance().removeEventFilter(self)
        try:
            self.surface.unsetCursor()
            Gui.Selection.clearPreselection()
        except RuntimeError:
            pass  # the view is gone
        self.on_stop()

    def find(self, position):
        """The best hit near a point: vertex, then edge, then face."""
        ratio = self.surface.devicePixelRatioF()
        x = int(position.x() * ratio)
        y = int(self.view.getSize()[1] - 1 - position.y() * ratio)
        hits = self.view.getObjectsInfo((x, y), RADIUS * ratio) or []
        hits = [
            h for h in hits
            if h.get("ParentObject") == self.asm
            and h["Component"].startswith(_KINDS)
            and not h["SubName"].startswith(self.own_path)
        ]
        if not hits:
            return None
        front = hits[0]
        owner = front["SubName"].rpartition(".")[0]
        # Edges on the far side of the part are near the cursor too. Only
        # accept ones about as deep as the surface in front.
        slack = 4 * RADIUS * ratio * self._pixel()
        direction = self.view.getViewDirection()

        def depth(hit):
            return hit["x"] * direction.x + hit["y"] * direction.y + hit["z"] * direction.z

        near = [
            h for h in hits
            if h["SubName"].rpartition(".")[0] == owner and depth(h) - depth(front) < slack
            and h["Component"].startswith(self.kinds)
        ]
        return min(near, default=None, key=lambda h: next(
            i for i, kind in enumerate(self.kinds) if h["Component"].startswith(kind)))

    def _pixel(self):
        """Size of one pixel in mm at the focal point."""
        width = self.view.getSize()[0]
        return (self.view.getPoint(1, 0) - self.view.getPoint(0, 0)).Length if width else 0

    def eventFilter(self, watched, event):
        kind = event.type()
        if kind in (QtCore.QEvent.ShortcutOverride, QtCore.QEvent.KeyPress):
            if event.key() == QtCore.Qt.Key_Escape:
                if kind == QtCore.QEvent.KeyPress:
                    self.stop()
                event.accept()
                return True
            return False
        if watched is not self.surface:
            return False
        if kind == QtCore.QEvent.MouseMove and not event.buttons():
            hit = self.find(event.position())
            if hit:
                Gui.Selection.setPreselection(
                    self.asm, hit["SubName"], hit["x"], hit["y"], hit["z"])
            else:
                Gui.Selection.clearPreselection()
            name = hit["SubName"] if hit else None
            if self.on_hover and name != self.hovered:
                self.hovered = name
                self.on_hover(self.asm, name)
            return False
        if kind in (QtCore.QEvent.MouseButtonPress, QtCore.QEvent.MouseButtonDblClick,
                    QtCore.QEvent.MouseButtonRelease):
            if event.button() != QtCore.Qt.LeftButton:
                return False
            if kind == QtCore.QEvent.MouseButtonPress:
                hit = self.find(event.position())
                if hit:
                    guide = bool(event.modifiers() & QtCore.Qt.ShiftModifier)
                    # Let this event finish before changing the document.
                    QtCore.QTimer.singleShot(
                        0, lambda: self.running and self.on_pick(hit["SubName"], guide))
            return True  # or the sketch would start a selection box
        return False
