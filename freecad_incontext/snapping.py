# SPDX-License-Identifier: GPL-3.0-or-later
"""Drawing tools that snap to other parts.

FreeCAD's drawing tools snap to what is in the sketch and add the constraint
themselves. They do not see other parts. While such a tool runs in a sketch
opened from an assembly, a click on an edge or point of a part first adds a
guide linked to it, and then goes on to the tool. The snapping and the
constraint are all FreeCAD's.
"""

import FreeCADGui as Gui
import Part
from PySide import QtCore, QtGui, QtWidgets

from . import core, dimension, picker, session, settings

_SHAPES = ("Sketcher_Create", "Sketcher_CompCreate", "Sketcher_CompLine", "Sketcher_CompSlot")
_NOT_SHAPES = ("Sketcher_CreateFillet", "Sketcher_CreateChamfer", "Sketcher_CompCreateFillets")
# These can be used halfway through a line. Anything else ends the tool.
_HARMLESS = ("Sketcher_ToggleConstruction", "Sketcher_Grid", "Sketcher_Snap",
             "Sketcher_RenderingOrder")
_TEXT = "Sketcher_CreateText"

active = None  # the running Helper, if any


class _Mark(QtWidgets.QWidget):
    """A small orange cross on top of the 3D view.

    Not in the scene: the markers of joints would cover it there, and those are
    often in the very same place.
    """

    def __init__(self, surface):
        super().__init__(surface)
        self.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents)
        self.resize(15, 15)

    def paintEvent(self, _):
        painter = QtGui.QPainter(self)
        for color, width in ((QtCore.Qt.white, 4), (QtGui.QColor("#e8590c"), 2)):
            painter.setPen(QtGui.QPen(color, width))
            painter.drawLine(7, 1, 7, 13)
            painter.drawLine(1, 7, 13, 7)
        painter.end()


class Centers:
    """The centres of round edges the mouse was on lately, marked in the 3D view.

    Like in SolidWorks: rest on a round edge, and its centre can be snapped to.
    """

    KEEP = 3

    def __init__(self, surface, on_screen):
        self.surface, self.on_screen = surface, on_screen
        self.known = {}  # picked name of the edge: centre
        self.marks = {}
        self.timer = QtCore.QTimer(surface)  # the view can turn without the mouse
        self.timer.timeout.connect(self.place)

    def wake(self, asm, subname):
        if subname in self.known:
            return
        edge = asm.getSubObject(subname)
        curve = getattr(edge, "Curve", None)
        if not isinstance(curve, Part.Circle):
            return
        self.known[subname] = curve.Center
        self.marks[subname] = _Mark(self.surface)
        while len(self.known) > self.KEEP:
            oldest = next(iter(self.known))
            del self.known[oldest]
            self.marks.pop(oldest).deleteLater()
        self.place()
        self.timer.start(50)

    def place(self):
        for name, mark in self.marks.items():
            mark.move(self.on_screen(self.known[name]).toPoint() - QtCore.QPoint(7, 7))
            mark.show()

    def close(self):
        self.timer.stop()
        self.timer.deleteLater()
        for mark in self.marks.values():
            mark.hide()
            mark.deleteLater()


class Helper(dimension.Helper):
    """Lets the running drawing tool snap to the whole assembly."""

    step = "Link for snapping"

    def __init__(self, asm, path, sketch, tool):
        super().__init__(asm, path, sketch)
        self.tool = tool
        self.before = len(sketch.Constraints)
        self.can_snap = False  # to what is hovered
        self.at_center = False  # of the hovered edge
        self.busy = False  # a click is being linked, or handed on
        self.released = None  # the button came up meanwhile
        self.centers = Centers(self.surface, self._on_screen)

    def tool_runs(self):
        # The cursor changes with every constraint the tool suggests.
        hint = Gui.getMainWindow().findChild(QtWidgets.QLabel, "hintLabel")
        return dimension.is_tool_cursor(self.surface.cursor()) or bool(hint and hint.text())

    def start(self):
        super().start()
        if self.tool == _TEXT:
            # FreeCAD 26.3 looks for the sketch in the active file, which is the
            # assembly's. Only its Python name changes, not the active file.
            core.App.ActiveDocument = self.sketch.Document

    def forget(self):
        global active
        active = None
        if self.tool == _TEXT:
            core.App.ActiveDocument = core.App.activeDocument()
        try:
            self.centers.close()
        except RuntimeError:
            pass  # the view is gone

    def eventFilter(self, watched, event):
        if self.busy and watched is self.surface:
            if self.busy == "replay":
                return False
            if event.type() == QtCore.QEvent.MouseButtonRelease:
                self.released = event.modifiers()
                return True
            return event.type() in (QtCore.QEvent.MouseMove, *dimension.PRESS)
        return super().eventFilter(watched, event)

    def check(self):
        super().check()
        if self.running and not self.busy:
            self.tidy()

    def tidy(self):
        """FreeCAD suggests making an ellipse tangent to a circle, for example, and
        then says it cannot do that. Take such constraints back."""
        bad = self.sketch.MalformedConstraints  # counted from 1
        if not bad or self.sketch.Document.getBookedTransactionID():
            return
        bad = [n - 1 for n in bad if n > self.before]
        if bad:
            with core.transaction("Remove malformed constraint", self.sketch.Document):
                self.sketch.delConstraints(bad)
                self.sketch.solve()

    def _find(self, position):
        if not self.sketch.ViewObject.Autoconstraints:
            return None  # switched off in the sketch's panel
        return self.find(position) or self._find_center(position)

    def _find_center(self, position):
        for name, center in self.centers.known.items():
            off = self._on_screen(center) - position
            if off.manhattanLength() <= picker.RADIUS:
                return {"SubName": name, "x": center.x, "y": center.y, "z": center.z,
                        "center": True}
        return None

    def _on_screen(self, point):
        x, y = self.view.getPointOnViewport(point)
        ratio = self.surface.devicePixelRatioF()
        return QtCore.QPointF(x / ratio, (self.view.getSize()[1] - 1 - y) / ratio)

    def _hover(self, position):
        self.check()
        if not self.running or self.busy:
            return
        hit = None if self._in_sketch() else self._find(position)
        name = hit["SubName"] if hit else None
        at_center = bool(hit and hit.get("center"))
        if hit and not at_center:
            self.centers.wake(self.asm, name)
        if (name, at_center) != (self.hovered, self.at_center):
            if self.hovered and not self._in_sketch():
                Gui.Selection.clearPreselection()
            self.hovered, self.at_center = name, at_center
            self.can_snap, text = self._describe(name) if name else (False, "")
            if at_center and self.can_snap:
                text = text.replace("Snap to ", "Snap to the center of ", 1)
            dimension.say(text)
        if hit and self.can_snap:
            Gui.Selection.setPreselection(self.asm, name, hit["x"], hit["y"], hit["z"], 1)

    def _describe(self, subname):
        try:
            path, source, element = self._source(subname)
            if path and not settings.linking():
                return True, f"Snap to {core.name_of(source)}, {element}, without a link"
            self._check(path, source)
        except core.InContextError as error:
            return False, "No snapping here: " + str(error).replace("\n", " ")
        return True, f"Snap to {core.name_of(source)}, {element}"

    def _press(self, event):
        self.check()
        if not self.running or self._in_sketch():
            return False
        hit = self._find(event.position())
        if not hit or not self._describe(hit["SubName"])[0]:
            return False
        self.busy, self.released = "link", None
        position, modifiers = event.position(), event.modifiers()
        # Let this event finish before changing the document.
        QtCore.QTimer.singleShot(0, lambda: self._snap(hit, position, modifiers))
        return True

    def _snap(self, hit, position, modifiers):
        try:
            if not self.running:
                return
            try:
                position = self._snapped(hit)
            except core.InContextError as error:
                dimension.say(str(error))  # the click still counts, without snapping
            self.busy = "replay"
            Gui.Selection.clearPreselection()
            self._send(QtCore.QEvent.MouseMove, position, modifiers)  # the tool sees the guide
            self._send(QtCore.QEvent.MouseButtonPress, position, modifiers)
            if self.released is not None:
                self._send(QtCore.QEvent.MouseButtonRelease, position, self.released)
        finally:
            self.busy, self.hovered = False, None

    def _snapped(self, hit):
        """Link to what was hit. Returns where that is on the screen. In a tilted view
        that is not where the edge is, because the guide lies in the sketch."""
        to_view = Gui.getDocument(self.asm.Document.Name).EditingTransform
        point = to_view.inverse().multVec(core.App.Vector(hit["x"], hit["y"], hit["z"]))
        point.z = 0
        if settings.linking() or not self._source(hit["SubName"])[0]:
            geometry = core.external_geometry(self.sketch, *self.link(hit["SubName"]))
            if hit.get("center") and hasattr(geometry, "Center"):
                point = geometry.Center
            elif geometry.TypeId == "Part::GeomPoint":
                point = core.App.Vector(geometry.X, geometry.Y, 0)
            else:
                point = geometry.value(geometry.parameter(point))
        return self._on_screen(to_view.multVec(point))

    def _send(self, kind, position, modifiers):
        left, none = QtCore.Qt.LeftButton, QtCore.Qt.NoButton
        moving, up = kind == QtCore.QEvent.MouseMove, kind == QtCore.QEvent.MouseButtonRelease
        QtWidgets.QApplication.sendEvent(self.surface, QtGui.QMouseEvent(
            kind, position, QtCore.QPointF(self.surface.mapToGlobal(position)),
            none if moving else left, none if moving or up else left, modifiers))


# --- starting --------------------------------------------------------------

_hooked = []  # keeps the actions alive
_stop_others = None


def draws(name):
    """Whether a command draws a shape."""
    return name.startswith(_SHAPES) and name not in _NOT_SHAPES


def _begin(tool):
    """Called right after a drawing tool was started, by whatever button or key."""
    global active
    stop()
    asm, path, sketch = session.edited_sketch() or (None, "", None)
    if asm is None or core.body_of(sketch) is None or core.is_layout(sketch):
        return  # not opened from an assembly; the tools work as always
    _stop_others()
    helper = Helper(asm, path, sketch, tool)
    if helper.tool_runs():
        active = helper
        helper.start()


def stop():
    if active:
        active.stop()


def _end():
    stop()
    _stop_others()


def _used(name):
    if draws(name):
        QtCore.QTimer.singleShot(0, lambda: _begin(name))
    elif name in (dimension.TOOL, dimension.GROUP):
        QtCore.QTimer.singleShot(0, stop)  # dimension.py does the rest
    elif name not in _HARMLESS:
        QtCore.QTimer.singleShot(0, _end)


def hook():
    """Notice when one of FreeCAD's sketch tools is used."""
    actions = []
    for name in Gui.listCommands():
        if name.startswith("Sketcher_") and "_Comp" not in name:
            actions += [(name, action) for action in Gui.Command.get(name).getAction() or ()]
    # A toolbar button with a menu has an action of its own.
    for bar in Gui.getMainWindow().findChildren(QtWidgets.QToolBar):
        actions += [(action.objectName(), action) for action in bar.actions()
                    if action.objectName().startswith("Sketcher_Comp")]
    for name, action in actions:
        if action not in _hooked:
            action.triggered.connect(lambda *_, name=name: _used(name))
            _hooked.append(action)


class _GuiObserver:
    def slotInEdit(self, _):
        QtCore.QTimer.singleShot(0, hook)

    def slotResetEdit(self, _):
        if active:
            QtCore.QTimer.singleShot(0, stop)


_observer = _GuiObserver()


def install(stop_others):
    global _stop_others
    _stop_others = stop_others
    Gui.addDocumentObserver(_observer)
