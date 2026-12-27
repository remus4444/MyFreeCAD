# SPDX-License-Identifier: GPL-3.0-or-later
"""Pads and pockets up to a face of another part, like SolidWorks' Up To Surface.

FreeCAD's "Up to face" takes faces of the part being edited only. While it waits
for one, a click on another part links that part and hands the dialog the same
face of the link.
"""

import contextlib

import FreeCADGui as Gui
from PySide import QtCore, QtWidgets

from . import core, picker, session, settings
from .dimension import say

_LEFT = QtCore.Qt.LeftButton
_explain = None
_active = None  # the running Helper, if any


def _waiting():
    """Whether a feature's dialog waits for a face right now."""
    window = Gui.getMainWindow()
    return any(
        button.isVisible() and button.isChecked()
        for name in ("buttonFace", "buttonFace2")
        for button in window.findChildren(QtWidgets.QAbstractButton, name))


class Helper(picker.Picker):
    kinds = ("Face",)

    def __init__(self, now):
        super().__init__(now.asm, now.path, None, None)
        self.now, self.links = now, []
        self.handled = False  # the button that is down was dealt with here

    def start(self):
        self.running = True
        QtWidgets.QApplication.instance().installEventFilter(self)

    def stop(self):
        """The dialog was closed. Links that it did not use go again."""
        self.running = False
        QtWidgets.QApplication.instance().removeEventFilter(self)
        idle = [ref for ref in self.links if core.exists(ref) and core.is_idle(ref)]
        if idle:
            doc = idle[0].Document
            with core.transaction("Remove unused links", doc):
                for ref in idle:
                    doc.removeObject(ref.Name)

    def eventFilter(self, watched, event):
        if watched is not self.surface:
            return False
        kind = event.type()
        if kind == QtCore.QEvent.MouseMove and not event.buttons():
            return self._hover(event.position())
        if kind == QtCore.QEvent.MouseButtonPress and event.button() == _LEFT:
            hit = self.find(event.position()) if _waiting() else None
            self.handled = bool(hit)
            if hit:
                QtCore.QTimer.singleShot(0, lambda: self.pick(hit["SubName"]))
            return self.handled
        if kind == QtCore.QEvent.MouseButtonRelease and event.button() == _LEFT:
            handled, self.handled = self.handled, False
            return handled
        return False

    def _hover(self, position):
        hit = self.find(position) if _waiting() else None
        name = hit["SubName"] if hit else None
        if name != self.hovered:
            if self.hovered:
                Gui.Selection.clearPreselection()
            self.hovered = name
            say(self._describe(name) if name else "")
        if hit:
            Gui.Selection.setPreselection(self.asm, name, hit["x"], hit["y"], hit["z"], 1)
        return bool(hit)

    def _source(self, subname):
        found = core.split_pick(self.asm, subname)
        if not found:
            raise core.InContextError("Pick a face of a part.")
        core.check_loop(self.now.body, found[1])
        if not settings.linking():
            raise core.InContextError(
                "No External References is on. Turn it off to link to other parts.")
        return found

    def _describe(self, subname):
        try:
            _, source, element = self._source(subname)
        except core.InContextError as error:
            return str(error)
        return f"Up to {core.name_of(source)}, {element}"

    def pick(self, subname):
        doc, known = self.now.body.Document, core.references(self.now.body)
        # The dialog may have an undo step open. Then this belongs to it.
        step = contextlib.nullcontext() if doc.getBookedTransactionID() else \
            core.transaction("Link for Up to face", doc)
        try:
            path, source, element = self._source(subname)
            with step:
                ref = core.add_reference(self.asm, self.now.body, self.now.path, source, path)
                element = core.match_element(ref, element)
        except core.InContextError as error:
            _explain(error)
            return
        if ref not in known:
            self.links.append(ref)
        Gui.Selection.addSelection(doc.Name, ref.Name, element)


def _check():
    """Follow the feature dialogs. FreeCAD does not announce them."""
    global _active
    now = session.current
    gui_doc = Gui.getDocument(now.asm_doc) if now and now.asm_doc else None
    try:
        open_ = bool(gui_doc and Gui.Control.activeDialog(gui_doc)) and not session.edited_sketch()
    except (ReferenceError, RuntimeError):
        open_ = False
    if _active and (not open_ or _active.now is not now):
        helper, _active = _active, None
        helper.stop()
    if open_ and not _active and _waiting():
        _active = Helper(now)
        _active.start()


_timer = None


def install(explain):
    global _explain, _timer
    _explain = explain
    _timer = QtCore.QTimer(Gui.getMainWindow())
    _timer.timeout.connect(_check)
    _timer.start(200)
