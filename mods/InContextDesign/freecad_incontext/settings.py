# SPDX-License-Identifier: GPL-3.0-or-later
"""Choices that FreeCAD remembers for the addon."""

import FreeCAD as App

GROUP = App.ParamGet("User parameter:BaseApp/Preferences/Mod/InContext")


def linking():
    """Whether geometry of other parts is linked. Off is SolidWorks' "No
    External References": it is only copied, and follows nothing."""
    return not GROUP.GetBool("NoExternalReferences", False)


def set_linking(on):
    GROUP.SetBool("NoExternalReferences", not on)


FADES = (("Solid", 0), ("Light fade", 50), ("Faded", 75), ("Very faint", 90))


def fade():
    """How see-through the other parts get, 0 to 1."""
    return min(max(GROUP.GetInt("Transparency", 75), 0), 100) / 100


def set_fade(percent):
    GROUP.SetInt("Transparency", percent)
