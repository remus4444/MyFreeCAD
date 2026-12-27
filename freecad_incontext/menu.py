# SPDX-License-Identifier: GPL-3.0-or-later
"""Entries in the menu of the right mouse button."""

import FreeCADGui as Gui

from . import session


class _Manipulator:
    def modifyContextMenu(self, _):
        names = []
        found = session.selected_part()
        if found and (session.current is None or found[2] != session.current.body):
            names.append("InContext_Edit")
        if session.current:
            names.append("InContext_Exit")
        return [{"insert": name, "menuItem": "Std_ToggleVisibility"} for name in names]


_manipulator = _Manipulator()


def install():
    Gui.addWorkbenchManipulator(_manipulator)
