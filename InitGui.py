# SPDX-License-Identifier: GPL-3.0-or-later
from freecad_incontext import (
    colors, commands, corner, crashguard, follow, menu, panel, selecting, session, toolbar,
    undo)

commands.install()
session.install()
panel.install()
colors.install()
corner.install()
menu.install()
undo.install()
follow.install()
selecting.install()
toolbar.install()
crashguard.install()
