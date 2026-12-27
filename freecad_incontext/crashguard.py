# SPDX-License-Identifier: GPL-3.0-or-later
"""Prevents a crash of FreeCAD 26.3 after an assembly was open more than once.

Each time an assembly is opened for editing, FreeCAD has it listen for workbench
switches, but when its file is closed only the last of those listeners is
removed. The others make the next switch, such as opening a sketch, use memory
that is already freed. Opening a sketch from an open assembly is enough, because
FreeCAD opens the assembly again when the sketch closes.

Qt cannot remove one such listener without its handle, only all that belong to
the main window. Functions in Python that listen are among those, so this waits
until a crash would follow, and puts back the ones it knows. Listeners of other
addons stay off until FreeCAD is restarted. An assembly that is open in another
file keeps its solver panel in every workbench until it is opened again.
"""

import sys

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore

from . import toolbar

SIGNAL = QtCore.SIGNAL("workbenchActivated(QString)")
ASSEMBLY = "Assembly::AssemblyObject"

_opened = {}  # (document, assembly): listeners it has


class _GuiObserver:
    def slotInEdit(self, view_provider):
        # Assemblies cannot be asked for their object, so look it up.
        for name, doc in App.listDocuments().items():
            for asm in doc.findObjects(ASSEMBLY):
                if asm.ViewObject == view_provider:
                    _opened[name, asm.Name] = _opened.get((name, asm.Name), 0) + 1


class _AppObserver:
    def slotDeletedObject(self, obj):
        _gone([(obj.Document.Name, obj.Name)])

    def slotDeletedDocument(self, doc):
        _gone([key for key in _opened if key[0] == doc.Name])


def _gone(assemblies):
    if max((_opened.pop(key, 0) for key in assemblies), default=0) > 1:
        _drop_listeners()


def _drop_listeners():
    window = Gui.getMainWindow()
    QtCore.QObject.disconnect(window, SIGNAL, window, None)
    _opened.clear()
    # Delayed for the same reason as in toolbar.install.
    window.workbenchActivated.connect(lambda *_: QtCore.QTimer.singleShot(0, toolbar._show))
    # The only one that comes with FreeCAD. It remembers where toolbars were put.
    persistent = sys.modules.get("PersistentToolbarsGui")
    if persistent:
        window.workbenchActivated.connect(persistent.onWorkbenchActivated)


_observers = _GuiObserver(), _AppObserver()


def install():
    Gui.addDocumentObserver(_observers[0])
    App.addDocumentObserver(_observers[1])
