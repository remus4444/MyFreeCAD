# SPDX-License-Identifier: GPL-3.0-or-later
from freecad_incontext import (
    colors, commands, corner, crashguard, follow, menu, panel, session, toolbar, undo)

commands.install()
session.install()
panel.install()
colors.install()
corner.install()
menu.install()
undo.install()
follow.install()
toolbar.install()
crashguard.install()
