# SPDX-License-Identifier: GPL-3.0-or-later
"""Drawing and constraint tools that work with other parts.

FreeCAD's drawing tools snap to what is in the sketch and add the constraint
themselves. They do not see other parts. While such a tool runs in a sketch
opened from an assembly, a click on an edge or point of a part first adds a
guide linked to it, and then goes on to the tool. The snapping and the
constraint are all FreeCAD's. Constraint tools get their clicks the same way.
"""

import FreeCADGui as Gui
from PySide import QtCore, QtWidgets

from . import collinear, core, dimension, session, settings

_SHAPES = ("Sketcher_Create", "Sketcher_CompCreate", "Sketcher_CompLine", "Sketcher_CompSlot")
_NOT_SHAPES = ("Sketcher_CreateFillet", "Sketcher_CreateChamfer", "Sketcher_CompCreateFillets")
# These can be used halfway through a line. Anything else ends the tool.
_HARMLESS = ("Sketcher_ToggleConstruction", "Sketcher_Grid", "Sketcher_Snap",
             "Sketcher_RenderingOrder")
_TEXT = "Sketcher_CreateText"
_CONSTRAINTS = ("Sketcher_Constrain", "Sketcher_CompConstrain", "Sketcher_CompHorVer")
COINCIDENT = ("Sketcher_ConstrainCoincidentUnified", "Sketcher_ConstrainCoincident")
_NOT_CONSTRAINTS = ("Sketcher_ConstrainBlock", "Sketcher_ConstrainLock", "Sketcher_ConstrainGroup")

active = None  # the running Helper, if any


class Helper(dimension.Helper):
    """Lets the running drawing tool snap to the whole assembly."""

    step = "Link for snapping"
    verb = "Snap to"

    def __init__(self, asm, path, sketch, tool):
        super().__init__(asm, path, sketch)
        self.tool = tool
        self.hint = ""
        self.before = len(sketch.Constraints)
        self.lines = collinear.Tracker(self) if tool in collinear.TOOLS else None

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

    def eventFilter(self, watched, event):
        if self.lines and not self.busy:
            kind = event.type()
            if kind == QtCore.QEvent.KeyPress and event.key() == QtCore.Qt.Key_Escape or (
                    watched is self.surface and kind in dimension.PRESS
                    and event.button() == QtCore.Qt.RightButton):
                self.lines.cancelled()
            elif watched is self.surface and kind == QtCore.QEvent.MouseMove \
                    and not event.buttons() and self._move_in_line(event):
                return True
        return super().eventFilter(watched, event)

    def _move_in_line(self, event):
        """Show the tool the mouse on the edge's line instead. True if it is in line."""
        position = event.position()
        hit = self._aim(position)
        if not hit or hit.get("point") != "line":
            return False
        if self._in_sketch():
            Gui.Selection.clearPreselection()
        self.busy = "replay"
        try:
            self.send(QtCore.QEvent.MouseMove, self.on_screen(dimension.spot(hit)),
                      event.modifiers())
        finally:
            self.busy = False
        QtCore.QTimer.singleShot(0, lambda: self._hover(position))
        return True

    def check(self):
        if self.lines and self.running and not self.busy:
            self.lines.refresh()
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
        return self.with_middle(self.look(position), position)

    def _aim(self, position):
        under = self._in_sketch()
        if under and "Edge" not in under and "Axis" not in under:
            return None  # a point of the sketch
        hit = None if under else self._find(position)
        if not self.lines or hit and hit.get("point") or not self.sketch.ViewObject.Autoconstraints:
            return hit
        return self._in_line(hit, position) or hit

    def _in_line(self, hit, position):
        """A hit where the line being drawn is in line with an edge, or None."""
        found = self.lines.find(position)
        if not found:
            return None
        name, edge, end = found
        # It can end on an edge that it crosses, too.
        crossed = None
        if hit and hit["SubName"] != name:
            other = self.lines.straight(hit["SubName"])
            there = other.crossing(self.lines.start, edge.along) if other else None
            if there and (there - end).Length <= edge.length + (end - self.lines.start).Length \
                    and self.lines.apart(there, end) <= 2 * collinear.REACH:
                crossed, end = hit["SubName"], there
        spot = self.editing_transform().multVec(end)
        return {"SubName": name, "Component": name.rpartition(".")[2], "point": "line",
                "crossed": crossed, "x": spot.x, "y": spot.y, "z": spot.z}

    def _describe(self, hit):
        path, source, element = "", None, ""
        try:
            path, source, element = self._source(hit["SubName"])
        except core.InContextError:
            pass  # said below
        if path and not settings.linking():
            return True, f"{self.verb} {core.name_of(source)}, {element}, without a link"
        allowed, text = super()._describe(hit)
        return allowed, text if allowed else "No snapping here: " + text.replace("\n", " ")

    def _press(self, event):
        self.check()
        if not self.running:
            return False
        hit = self._aim(event.position())
        if not hit or hit.get("own") is not None:
            self._native_press(event.position())
            return False
        allowed, text = self._describe(hit)
        if not allowed:
            self._native_press(event.position())
            return self._refuse(text)
        self.busy, self.released = "link", None
        position, modifiers = event.position(), event.modifiers()
        # Let this event finish before changing the document.
        QtCore.QTimer.singleShot(0, lambda: self.click_linked(hit, position, modifiers))
        return True

    def _native_press(self, position):
        """The tool gets this click as it is."""
        if self.lines:
            self.lines.pressed(self._own_point() or self.on_sketch(position))

    def _own_point(self):
        """The point of the sketch under the mouse, or None."""
        name = self._in_sketch()
        if name == "RootPoint":
            return core.App.Vector()
        if not name.startswith("Vertex"):
            return None
        return self.sketch.getPoint(*self.sketch.getGeoVertexIndex(int(name[6:]) - 1))

    def _snapped(self, hit):
        if hit.get("point") != "line":
            return super()._snapped(hit)
        if hit["crossed"]:
            self.link(hit["crossed"])
        self.lines.pending = self.link(hit["SubName"])
        return self.on_screen(dimension.spot(hit))

    def replay(self, position, modifiers):
        if self.lines:
            self.lines.pressed(self.on_sketch(position))
        super().replay(position, modifiers)

    def clicked(self, hit):
        if self.lines and self.running:
            self.lines.refresh()

    def _refuse(self, _):
        return False  # draw there without snapping


class Constrainer(Helper):
    """Lets the running constraint tool take geometry of the whole assembly."""

    step = "Link for constraint"
    verb = "Constrain to"

    def __init__(self, *args):
        super().__init__(*args)
        self.hint = "Click sketch geometry, or an edge or point of any part. Esc: finish."
        self.middles = Middles(self) if self.tool in COINCIDENT else None

    def _aim(self, position):
        if self._in_sketch():
            return self.own_middle(position) if self.middles else None
        return self._find(position)

    def _find(self, position):
        hit = self.look(position)
        return self.with_middle(hit, position) if self.middles else hit

    def _describe(self, hit):
        return dimension.Helper._describe(self, hit)

    def _refuse(self, text):
        QtCore.QTimer.singleShot(0, lambda: dimension.explain(core.InContextError(text)))
        return True

    def _native_press(self, position):
        if self.middles:
            self.middles.note_own(position)

    def eventFilter(self, watched, event):
        if self.middles and watched is self.surface and not self.busy \
                and event.type() == QtCore.QEvent.MouseButtonRelease:
            QtCore.QTimer.singleShot(0, self.middles.settle)  # after the tool had it
        return super().eventFilter(watched, event)

    def clicked(self, hit):
        if self.middles:
            self.middles.note(hit)
            self.middles.settle()


class Middles:
    """Which lines were clicked at their middle, for the Coincident tool.

    The tool itself takes such a click for the line as a whole, and puts a point
    just anywhere on it.
    """

    def __init__(self, helper):
        self.helper = helper
        self.numbers = set()

    def note(self, hit):
        """A click on another part was handed on."""
        numbers = core.external_numbers(self.helper.sketch, *self.helper.linked) \
            if self.helper.linked else []
        self._note(numbers[0] if numbers else None, hit.get("point") == "middle")

    def note_own(self, position):
        """A click on the sketch itself."""
        self._note(core.edge_number(self.helper._in_sketch()),
                   self.helper.own_middle(position) is not None)

    def _note(self, number, at_middle):
        if number is not None:
            (self.numbers.add if at_middle else self.numbers.discard)(number)

    def settle(self):
        """Correct the constraint if the tool has made one."""
        try:
            if self.numbers and core.on_edge_to_middle(self.helper.sketch, self.numbers):
                self.numbers.clear()
        except (ReferenceError, RuntimeError):
            pass  # the file was closed


# --- starting --------------------------------------------------------------

_hooked = []  # keeps the actions alive
_stop_others = None


def constrains(name):
    """Whether a command is a constraint between shapes."""
    return name.startswith(_CONSTRAINTS) and name not in _NOT_CONSTRAINTS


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
    helper = (Constrainer if constrains(tool) else Helper)(asm, path, sketch, tool)
    if helper.tool_runs():
        active = helper
        helper.start()
    else:
        helper.marks.close()  # it was done at once, with what was selected


def stop():
    if active:
        active.stop()


def _end():
    stop()
    _stop_others()


def _used(name):
    if name in COINCIDENT:
        from . import selecting
        QtCore.QTimer.singleShot(0, selecting.settle)
    if draws(name) or constrains(name):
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
