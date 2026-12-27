# SPDX-License-Identifier: GPL-3.0-or-later
"""Selecting other parts' edges in an open sketch while no tool runs.

As in SolidWorks: click a line of the sketch and an edge of another part, then
press a constraint. FreeCAD's sketch only selects its own geometry, so a click
on another part first adds a guide linked to it, which is what gets selected. A
guide that nothing uses is taken out once it is no longer selected.
"""

import FreeCADGui as Gui
from PySide import QtCore, QtWidgets

from . import core, dimension, marks, session, snapping

active = None  # the Helper of the open sketch, if any


class Helper(dimension.Helper):
    step = "Link for selection"
    verb = "Select"
    near = marks.SNAP  # do not litter the view with centres while nothing is done

    def __init__(self, asm, path, sketch):
        super().__init__(asm, path, sketch)
        self.hint = ""
        self.down = None  # (hit, position, modifiers) of the button that is down
        self.chosen = _Chosen(self.own_path)
        self.middles = snapping.Middles(self)
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.clean_up)

    def start(self):
        super().start()
        Gui.Selection.addObserver(self.chosen, 0)

    def tool_runs(self):
        return True  # until the sketch is closed

    def forget(self):
        global active
        active = None
        self.timer.stop()
        Gui.Selection.removeObserver(self.chosen)

    def idle(self):
        """Whether no tool wants the mouse."""
        if _others_run() or dimension.is_tool_cursor(self.surface.cursor()):
            return False
        hint = Gui.getMainWindow().findChild(QtWidgets.QLabel, "hintLabel")
        return not (hint and hint.text())

    def _aim(self, position):
        return self.own_middle(position) if self._in_sketch() else self._find(position)

    def _find(self, position):
        return self.with_middle(self.look(position), position)

    def clicked(self, hit):
        self.middles.note(hit)

    def after_undo(self):
        """Nothing to end here. Lost lines are deselected by crashguard.py."""

    def eventFilter(self, watched, event):
        if self.busy:
            return super().eventFilter(watched, event)
        kind = event.type()
        if watched is not self.surface or kind not in (
                QtCore.QEvent.MouseMove, QtCore.QEvent.MouseButtonRelease,
                QtCore.QEvent.Leave, *dimension.PRESS):
            return False
        if self.down:
            return self._while_down(kind, event)
        if not self.idle():
            self.hovered = None
            if self.marks.target or self.marks.crosses:
                self.marks.update(None, None)
            return False
        if kind == QtCore.QEvent.MouseButtonDblClick:
            # The first click has selected it, the second would deselect it.
            self.handled = self._in_sketch().startswith("ExternalEdge") or (
                not self._in_sketch() and bool(self._find(event.position())))
            return self.handled
        return super().eventFilter(watched, event)

    def _press(self, event):
        if self._in_sketch():
            self.middles.note_own(event.position())
            return False
        hit = self._find(event.position())
        if not hit:
            return False
        allowed, text = self._describe(hit)
        if not allowed:
            dimension.say(text)
            return False
        self.down = hit, event.position(), event.modifiers()
        return True

    def _while_down(self, kind, event):
        hit, position, modifiers = self.down
        if kind == QtCore.QEvent.MouseMove:
            far = (event.position() - position).manhattanLength()
            if far > QtWidgets.QApplication.startDragDistance():
                # Not a click but the start of a selection box, or of turning the view.
                self.down, self.handled, self.released = None, False, None
                self.replay(position, modifiers)
                self.busy = False
                return False
        elif kind == QtCore.QEvent.MouseButtonRelease and event.button() == QtCore.Qt.LeftButton:
            self.down, self.handled = None, False
            self.busy, self.released = "link", event.modifiers()
            QtCore.QTimer.singleShot(0, lambda: self._select(hit, position, modifiers))
        return True

    def _select(self, hit, position, modifiers):
        self.click_linked(hit, position, modifiers)
        self.timer.start(300)

    def _selected(self):
        return any(name.startswith(self.own_path)
                   for selected in Gui.Selection.getSelectionEx(self.asm.Document.Name, 0)
                   if selected.Object == self.asm for name in selected.SubElementNames)

    def clean_up(self):
        """Take out the guides once they are neither selected nor used."""
        try:
            if self.busy or self._selected() or not self.idle() \
                    or self.sketch.Document.getBookedTransactionID():
                return
            self.timer.stop()
            self.clean()
        except (ReferenceError, RuntimeError):
            self.timer.stop()  # the file was closed
        self.guides, self.links, self.steps = [], [], 0


class _Chosen:
    """What is selected in the sketch, and what was just before it was cleared.

    A tool that starts takes the selection over and clears it.
    """

    def __init__(self, own_path):
        self.own_path = own_path
        self.now, self.before = set(), set()
        self.cleared = QtCore.QElapsedTimer()

    def addSelection(self, _doc, _obj, sub, _point):
        if sub.startswith(self.own_path):
            self.now.add(_plain(sub))

    def removeSelection(self, _doc, _obj, sub):
        self.now.discard(_plain(sub))

    def clearSelection(self, *_):
        if self.now:
            self.before, self.now = self.now, set()
            self.cleared.start()


def _plain(sub):
    return sub.rpartition(".")[2].replace("edge", "Edge").replace("vertex", "Vertex")


def just_selected():
    """What the tool that was started just now has taken over."""
    chosen = active.chosen if active else None
    if not chosen or not chosen.cleared.isValid() or chosen.cleared.elapsed() > 300:
        return set()
    return {name for name in chosen.before if not name.startswith("Constraint")}


def settle():
    """The Coincident command was used, maybe on what was selected."""
    if active:
        active.middles.numbers &= {core.edge_number(name) for name in just_selected()}
        active.middles.settle()
        active.middles.numbers.clear()


def _others_run():
    from . import commands
    return bool(snapping.active or dimension.active or commands.Convert.active)


def _begin():
    global active
    asm, path, sketch = session.edited_sketch() or (None, "", None)
    if active:
        if active.sketch == sketch:
            return
        active.stop()
    if asm is None or core.body_of(sketch) is None or core.is_layout(sketch):
        return  # not opened from an assembly
    active = Helper(asm, path, sketch)
    active.start()


def _end():
    if active:
        active.stop()


class _GuiObserver:
    def slotInEdit(self, _):
        QtCore.QTimer.singleShot(0, _begin)

    def slotResetEdit(self, _):
        QtCore.QTimer.singleShot(0, _end)


_observer = _GuiObserver()


def install():
    Gui.addDocumentObserver(_observer)
