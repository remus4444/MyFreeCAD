# SPDX-License-Identifier: GPL-3.0-or-later
"""Sketch colours like SolidWorks: blue until a line is defined, then black.

FreeCAD already colours every line by whether it is defined, with the colours
of the theme. These take their place while a sketch is open. The theme's own
are put back when it closes, so the preferences do not change.
"""

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore

from . import session

VIEW = App.ParamGet("User parameter:BaseApp/Preferences/View")
OWN = App.ParamGet("User parameter:BaseApp/Preferences/Mod/InContext")
SWITCH = "SolidWorksSketchColors"  # false keeps the theme's colours

_UNDEFINED = ("EditedEdgeColor",)
_DEFINED = (
    "FullyConstrainedColor",  # the whole sketch is defined
    "FullyConstraintElementColor",  # this line is, others are not yet
    "FullyConstraintConstructionElementColor",
    "FullyConstraintInternalAlignmentColor",
)
_ON_LIGHT = 0x0000FFFF, 0x000000FF  # blue and black
_ON_DARK = 0x5CA8FFFF, 0xFFFFFFFF  # those would hardly show on a dark background


def _brightness(color):
    red, green, blue = color >> 24 & 255, color >> 16 & 255, color >> 8 & 255
    return 0.3 * red + 0.59 * green + 0.11 * blue


def _background_is_dark():
    names = ("BackgroundColor",)
    if VIEW.GetBool("Gradient", False) or VIEW.GetBool("RadialGradient", False):
        names = ("BackgroundColor2", "BackgroundColor3")  # from one to the other
    return sum(_brightness(VIEW.GetUnsigned(n, 0xFFFFFFFF)) for n in names) / len(names) < 128


def _wanted():
    undefined, defined = _ON_DARK if _background_is_dark() else _ON_LIGHT
    return {**dict.fromkeys(_UNDEFINED, undefined), **dict.fromkeys(_DEFINED, defined)}


def apply():
    if OWN.GetString("ThemeColors") or not switched_on():
        return
    known = {name: value for kind, name, value in VIEW.GetContents() or ()
             if kind == "Unsigned Long"}
    wanted = _wanted()
    # Kept in the preferences, so they come back even after a crash.
    OWN.SetString("ThemeColors", ";".join(
        f"{name}={known.get(name, '')}={color}" for name, color in wanted.items()))
    for name, color in wanted.items():
        VIEW.SetUnsigned(name, color)


def restore():
    kept = OWN.GetString("ThemeColors")
    for entry in filter(None, kept.split(";")):
        name, before, ours = entry.split("=")
        if VIEW.GetUnsigned(name, 0) != int(ours):
            continue  # changed meanwhile, by a theme or in the preferences
        if before:
            VIEW.SetUnsigned(name, int(before))
        else:
            VIEW.RemUnsigned(name)
    if kept:
        OWN.RemString("ThemeColors")


def refresh():
    if session.edited_sketch():
        apply()
    else:
        restore()


def switched_on():
    return OWN.GetBool(SWITCH, True)


def switch(on):
    OWN.SetBool(SWITCH, on)
    if on:
        refresh()
    else:
        restore()


class _GuiObserver:
    def slotInEdit(self, _):
        refresh()

    def slotResetEdit(self, _):
        QtCore.QTimer.singleShot(0, refresh)


_observer = _GuiObserver()


def install():
    restore()
    Gui.addDocumentObserver(_observer)
    Gui.getMainWindow().mainWindowClosed.connect(restore)
