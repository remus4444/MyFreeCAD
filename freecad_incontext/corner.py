# SPDX-License-Identifier: GPL-3.0-or-later
"""A label in the corner of the 3D view that says what is being edited, with a
button to get out again, like SolidWorks' confirmation corner."""

import FreeCADGui as Gui
from PySide import QtCore, QtGui, QtWidgets

from . import session

MARGIN = 10

_STYLE = """
#InContextCorner { background: rgba(38, 42, 48, 225); border-radius: 6px; }
#InContextCorner QLabel { color: white; padding: 0 2px; }
#InContextCorner QToolButton {
    color: white; background: #1f7ae0; border: none; border-radius: 4px; padding: 4px 10px; }
#InContextCorner QToolButton:hover { background: #3b8ff0; }
"""


class Corner(QtWidgets.QFrame):
    def __init__(self, surface):
        super().__init__(surface)
        self.setObjectName("InContextCorner")
        self.setStyleSheet(_STYLE)
        self.setCursor(QtCore.Qt.ArrowCursor)
        row = QtWidgets.QHBoxLayout(self)
        row.setContentsMargins(8, 5, 5, 5)
        self.label = QtWidgets.QLabel()
        self.button = QtWidgets.QToolButton()
        self.button.clicked.connect(self.leave)
        row.addWidget(self.label)
        row.addWidget(self.button)
        self.shown = None
        self.refresh()
        # FreeCAD tells that a sketch closes before it is closed, so keep looking.
        timer = QtCore.QTimer(self)
        timer.timeout.connect(_refresh)
        timer.start(200)
        self.move(MARGIN, MARGIN)
        self.show()

    def refresh(self):
        now, sketch = session.current, session.edited_sketch()
        name = now.body.Label
        if sketch:
            name = f"{sketch[2].Label} in {name}"
        if self.shown == (name, bool(sketch)):
            return
        self.shown = name, bool(sketch)
        self.label.setText(f"Editing <b>{_plain(name)}</b>")
        self.button.setText("Exit Sketch" if sketch else "Exit Part")
        self.button.setToolTip(
            "Close the sketch and keep it" if sketch else "Go back to the assembly")
        self.adjustSize()

    def leave(self):
        # The button may be gone afterwards, so let its click finish first.
        if session.edited_sketch():
            QtCore.QTimer.singleShot(0, lambda: Gui.runCommand("Sketcher_LeaveSketch"))
        else:
            QtCore.QTimer.singleShot(0, lambda: Gui.runCommand("InContext_Exit"))


def _plain(text):
    return text.replace("&", "&amp;").replace("<", "&lt;")


_corner = None


def _drop():
    global _corner
    corner, _corner = _corner, None
    if corner:
        try:
            corner.hide()
            corner.deleteLater()
        except RuntimeError:
            pass  # went with its view


def _session_changed():
    global _corner
    _drop()
    if session.current:
        _corner = Corner(session.current.view.graphicsView())


def _refresh():
    if _corner and session.current:
        try:
            _corner.refresh()
        except (ReferenceError, RuntimeError):
            _drop()


def install():
    session.listeners.append(_session_changed)
