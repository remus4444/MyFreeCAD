# SPDX-License-Identifier: GPL-3.0-or-later
"""One toolbar, shown in the workbenches where parts and assemblies are edited."""

import FreeCADGui as Gui
from PySide import QtCore, QtGui, QtWidgets

from . import commands

WORKBENCHES = {"PartDesignWorkbench", "SketcherWorkbench", "AssemblyWorkbench"}
_toolbar = None


class Toolbar(QtWidgets.QToolBar):
    """FreeCAD only makes actions for commands in its own menus and toolbars,
    so this makes its own and keeps them enabled or disabled itself."""

    def __init__(self, window):
        super().__init__("In-Context", window)
        self.setObjectName("InContextToolbar")
        self.buttons = {}
        for name in commands.COMMANDS:
            info = Gui.Command.get(name).getInfo()
            action = QtGui.QAction(QtGui.QIcon(info["pixmap"]), info["menuText"], self)
            action.setToolTip(f"<b>{info['menuText']}</b><br>{info['toolTip']}")
            action.setCheckable(name == "InContext_Convert")
            action.triggered.connect(lambda _=False, n=name: self.run(n))
            self.addAction(action)
            self.buttons[name] = action
        timer = QtCore.QTimer(self)
        timer.timeout.connect(self.refresh)
        timer.start(300)

    def run(self, name):
        if Gui.isCommandActive(name):
            Gui.runCommand(name)
        self.refresh()

    def refresh(self):
        if not self.isVisible():
            return
        for name, action in self.buttons.items():
            action.setEnabled(Gui.isCommandActive(name))
        self.buttons["InContext_Convert"].setChecked(commands.Convert.active is not None)


def _show():
    global _toolbar
    workbench = Gui.activeWorkbench()
    wanted = workbench is not None and workbench.name() in WORKBENCHES
    if _toolbar is None:
        if not wanted:
            return
        window = Gui.getMainWindow()
        _toolbar = Toolbar(window)
        window.addToolBar(QtCore.Qt.TopToolBarArea, _toolbar)
    _toolbar.setVisible(wanted)
    _toolbar.refresh()


def install():
    # FreeCAD arranges its own toolbars right after this signal, so wait for that.
    Gui.getMainWindow().workbenchActivated.connect(lambda *_: QtCore.QTimer.singleShot(0, _show))
    QtCore.QTimer.singleShot(0, _show)
