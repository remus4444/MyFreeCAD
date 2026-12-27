# SPDX-License-Identifier: GPL-3.0-or-later
"""Undo for a part that is in another file than the assembly.

FreeCAD's own undo only looks at the file whose window is in front. While a
part is edited in context that is the assembly, but the changes are in the
part's file. So the keys and the toolbar buttons act on the part, and fall back
to FreeCAD's undo when the part has nothing to undo.

Its commands have the same problem: Pad and the like open their undo step in the
assembly's file. Without help, Cancel would leave the new feature behind.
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
        # FreeCAD greys the buttons out when the assembly has nothing to undo.
        self.buttons = {}  # button: its command
        for button in Gui.getMainWindow().findChildren(QtWidgets.QToolButton):
            action = button.defaultAction()
            if action and action.data() in ("Std_Undo", "Std_Redo"):
                self.buttons[button] = action.data()
                action.changed.connect(self.wake)
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.wake)
        self.timer.start(200)

    def stop(self):
        self.timer.stop()
        for button, command in self.buttons.items():
            button.defaultAction().changed.disconnect(self.wake)
            button.defaultAction().setEnabled(Gui.isCommandActive(command))

    def wake(self):
        for button, command in self.buttons.items():
            action = button.defaultAction()
            if not action.isEnabled() and self.target(command == "Std_Redo"):
                action.setEnabled(True)

    def count(self):
        doc = App.listDocuments().get(self.name)
        return doc.UndoCount if doc else 0

    def slotInEdit(self, _):
        self.floor = self.count()

    def target(self, redo):
        """The part's file, if a step in it can be undone or redone now."""
        asm = Gui.getDocument(session.current.asm_doc) if session.current else None
        if not asm or Gui.activeDocument() != asm:
            return None
        if Gui.Control.activeDialog(asm) and not session.edited_sketch():
            return None  # a feature is being set up; FreeCAD blocks undo too
        doc = App.listDocuments().get(self.name)
        return doc if doc and (doc.RedoCount if redo else doc.UndoCount) else None

    def click(self, button, event):
        """A press on FreeCAD's own undo or redo button."""
        redo = self.buttons.get(button) == "Std_Redo"
        if event.button() != QtCore.Qt.LeftButton or not self.target(redo):
            return False
        QtCore.QTimer.singleShot(0, lambda: self.step(redo))
        return True

    def eventFilter(self, watched, event):
        kind = event.type()
        if kind in (QtCore.QEvent.MouseButtonPress, QtCore.QEvent.MouseButtonDblClick):
            return watched in self.buttons and self.click(watched, event)
        if kind not in (QtCore.QEvent.ShortcutOverride, QtCore.QEvent.KeyPress):
            return False
        redo = event.matches(QtGui.QKeySequence.Redo)
        if not redo and not event.matches(QtGui.QKeySequence.Undo):
            return False
        if isinstance(QtWidgets.QApplication.focusWidget(), _TEXT):
            return False
        if QtWidgets.QApplication.activeModalWidget():
            return False
        if not self.target(redo):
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


class Steps(QtCore.QObject):
    """Opens an undo step in the part's file whenever a command opened one in the
    assembly's file and then turns to the part.

    Nothing announces that moment. But FreeCAD's commands reach the part with
    App.getDocument, so that is where this listens while a part is edited.
    """

    def __init__(self, part):
        super().__init__()
        self.part, self.assembly = part.body_doc, part.asm_doc
        self.joined = self.own = 0  # the assembly's step, and the part's for it
        self.original = App.getDocument
        self.running = True

        def get_document(name):
            doc = self.original(name)
            if self.running and name == self.part:
                self.join(doc)
            return doc

        self.replacement = App.getDocument = get_document
        timer = QtCore.QTimer(self)
        timer.timeout.connect(self.check)
        timer.start(200)

    def booked(self):
        doc = App.listDocuments().get(self.assembly)
        return doc.getBookedTransactionID() if doc else 0

    def join(self, doc):
        step = self.booked()
        # Once per command: after OK the part's step is closed before the other.
        if not step or step == self.joined or doc.getBookedTransactionID():
            return
        name = App.getActiveTransaction()
        doc.openTransaction(name[0] if name else "Edit part")
        self.joined, self.own = step, doc.getBookedTransactionID()

    def check(self):
        """Close the part's step if the command is over and did not do so."""
        if not self.own or self.booked() == self.joined:
            return
        doc = App.listDocuments().get(self.part)
        if doc and doc.getBookedTransactionID() == self.own:
            doc.commitTransaction()
        self.own = 0

    def stop(self):
        self.joined = -1  # so that check() finds the command over
        self.check()
        self.running = False
        if App.getDocument is self.replacement:
            App.getDocument = self.original
        self.deleteLater()


_keys = None
_steps = None


def _session_changed():
    global _keys, _steps
    app = QtWidgets.QApplication.instance()
    if _keys:
        app.removeEventFilter(_keys)
        Gui.removeDocumentObserver(_keys)
        _keys.stop()
        _keys = None
    if _steps:
        _steps.stop()
        _steps = None
    part = session.current
    if part and part.body_doc != part.asm_doc:
        _steps = Steps(part)
        _keys = Keys(part)
        app.installEventFilter(_keys)
        Gui.addDocumentObserver(_keys)


def install():
    session.listeners.append(_session_changed)
