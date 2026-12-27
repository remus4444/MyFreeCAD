# SPDX-License-Identifier: GPL-3.0-or-later
"""One toolbar, shown in the workbenches where parts and assemblies are edited."""

import FreeCADGui as Gui
from PySide import QtCore, QtGui, QtWidgets

from . import colors, commands, session, settings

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
            action.setCheckable(commands.COMMAND_OBJECTS[name].is_on() is not None)
            action.triggered.connect(lambda _=False, n=name: self.run(n))
            self.addAction(action)
            self.buttons[name] = action
        self._add_choices()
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
            if action.isCheckable():
                action.setChecked(commands.COMMAND_OBJECTS[name].is_on())

    def _add_choices(self):
        """The little arrow at Edit in Context: how things look meanwhile."""
        menu = QtWidgets.QMenu(self)
        menu.addAction("Other parts").setEnabled(False)  # macOS hides section titles
        group = QtGui.QActionGroup(menu)
        for text, percent in settings.FADES:
            choice = menu.addAction(text)
            choice.setCheckable(True)
            choice.setChecked(round(settings.fade() * 100) == percent)
            choice.triggered.connect(lambda _=False, p=percent: self._set_fade(p))
            group.addAction(choice)
        menu.addSeparator()
        menu.addAction("Sketches").setEnabled(False)
        choice = menu.addAction("Blue and black lines")
        choice.setToolTip("Blue until a line is fully defined, then black")
        choice.setCheckable(True)
        choice.setChecked(colors.switched_on())
        choice.triggered.connect(colors.switch)
        edit = self.buttons["InContext_Edit"]
        edit.setMenu(menu)
        button = self.widgetForAction(edit)
        button.setPopupMode(QtWidgets.QToolButton.MenuButtonPopup)
        # FreeCAD's themes make room for the arrow of buttons with this name.
        button.setObjectName("qt_toolbutton_menubutton")
        button.style().unpolish(button)
        button.style().polish(button)

    @staticmethod
    def _set_fade(percent):
        settings.set_fade(percent)
        if session.current:
            session.current.refade()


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
