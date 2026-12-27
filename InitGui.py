# SPDX-License-Identifier: GPL-3.0-or-later
from freecad_incontext import (
    colors, commands, crashguard, follow, panel, session, toolbar, undo)

commands.install()
session.install()
panel.install()
colors.install()
undo.install()
follow.install()
toolbar.install()
crashguard.install()
