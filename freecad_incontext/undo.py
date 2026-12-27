# SPDX-License-Identifier: GPL-3.0-or-later
"""Undo and redo keys for a part that is in another file than the assembly.

FreeCAD's own undo only looks at the file whose window is in front. While a
part is edited in context that is the assembly, but the changes are in the
part's file. So the keys act on the part, and fall back to FreeCAD's undo when
the part has nothing to undo.
"""

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtGui, QtWidgets

from . import commands, session

_TEXT = (QtWidgets.QLineEdit, QtWidgets.QTextEdit, QtWidgets.QPlainTextEdit,
         QtWidgets.QAbstractSpinBox)


class Keys(QtCore.QObject):
    def __init__(self, part):
        super().__init__()
        self.name = part.body_doc
        # Steps the part had before the open sketch was opened. Undoing one of
        # those could delete the sketch while it is being edited.
        self.floor = self.count()

    def count(self):
        doc = App.listDocuments().get(self.name)
        return doc.UndoCount if doc else 0

    def slotInEdit(self, _):
        self.floor = self.count()

    def eventFilter(self, _, event):
        kind = event.type()
        if kind not in (QtCore.QEvent.ShortcutOverride, QtCore.QEvent.KeyPress):
            return False
        redo = event.matches(QtGui.QKeySequence.Redo)
        if not redo and not event.matches(QtGui.QKeySequence.Undo):
            return False
        if isinstance(QtWidgets.QApplication.focusWidget(), _TEXT):
            return False
        if QtWidgets.QApplication.activeModalWidget():
            return False
        if Gui.Control.activeDialog(
                Gui.getDocument(session.current.asm_doc)) and not session.edited_sketch():
            return False  # a feature is being set up; FreeCAD blocks undo too
        doc = App.listDocuments().get(self.name)
        if doc is None or not (doc.RedoCount if redo else doc.UndoCount):
            return False
        if kind == QtCore.QEvent.KeyPress:
            QtCore.QTimer.singleShot(0, lambda: self.step(redo))
        event.accept()
        return True

    def step(self, redo):
        doc = App.listDocuments().get(self.name)
        if doc is None or session.current is None:
            return
        if not redo and session.edited_sketch() and doc.UndoCount <= self.floor:
            commands.Convert.stop()
            session.stop_editing(Gui.getDocument(session.current.asm_doc))
        names = doc.RedoNames if redo else doc.UndoNames
        name = names[0] if names else ""
        (doc.redo if redo else doc.undo)()
        commands.say(f"{'Redid' if redo else 'Undid'} {name} in {doc.Label}")


_keys = None


def _session_changed():
    global _keys
    app = QtWidgets.QApplication.instance()
    if _keys:
        app.removeEventFilter(_keys)
        Gui.removeDocumentObserver(_keys)
        _keys = None
    part = session.current
    if part and part.body_doc != part.asm_doc:
        _keys = Keys(part)
        app.installEventFilter(_keys)
        Gui.addDocumentObserver(_keys)


def install():
    session.listeners.append(_session_changed)
