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

from . import core, dimension, marks, picker, session, settings

_SHAPES = ("Sketcher_Create", "Sketcher_CompCreate", "Sketcher_CompLine", "Sketcher_CompSlot")
_NOT_SHAPES = ("Sketcher_CreateFillet", "Sketcher_CreateChamfer", "Sketcher_CompCreateFillets")
# These can be used halfway through a line. Anything else ends the tool.
_HARMLESS = ("Sketcher_ToggleConstruction", "Sketcher_Grid", "Sketcher_Snap",
             "Sketcher_RenderingOrder")
_TEXT = "Sketcher_CreateText"
_CONSTRAINTS = ("Sketcher_Constrain", "Sketcher_CompConstrain", "Sketcher_CompHorVer")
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
        hit = self.look(position)
        if hit and not hit.get("point"):
            middle = marks.middle_of(self.asm.getSubObject(hit["SubName"]))
            if middle:
                there = dict(hit, x=middle.x, y=middle.y, z=middle.z, point="middle")
                if self._off(there, position) <= picker.RADIUS:
                    return there
        return hit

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
        if not self.running or self._in_sketch():
            return False
        hit = self._find(event.position())
        if not hit:
            return False
        allowed, text = self._describe(hit)
        if not allowed:
            return self._refuse(text)
        self.busy, self.released = "link", None
        position, modifiers = event.position(), event.modifiers()
        # Let this event finish before changing the document.
        QtCore.QTimer.singleShot(0, lambda: self.click_linked(hit, position, modifiers))
        return True

    def _refuse(self, _):
        return False  # draw there without snapping


class Constrainer(Helper):
    """Lets the running constraint tool take geometry of the whole assembly."""

    step = "Link for constraint"
    verb = "Constrain to"
    near = marks.NEAR

    def __init__(self, *args):
        super().__init__(*args)
        self.hint = "Click sketch geometry, or an edge or point of any part. Esc: finish."

    def _find(self, position):
        return self.look(position)

    def _describe(self, hit):
        return dimension.Helper._describe(self, hit)

    def _refuse(self, text):
        QtCore.QTimer.singleShot(0, lambda: dimension.explain(core.InContextError(text)))
        return True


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
