# SPDX-License-Identifier: GPL-3.0-or-later
"""Prevents two crashes of FreeCAD 26.3.

The first comes after an assembly was open more than once. Each time an assembly
is opened for editing, FreeCAD has it listen for workbench switches, but when its
file is closed only the last of those listeners is removed. The others make the
next switch, such as opening a sketch, use memory that is already freed. Opening
a sketch from an open assembly is enough, because FreeCAD opens the assembly
again when the sketch closes.

Qt cannot remove one such listener without its handle, only all that belong to
the main window. Functions in Python that listen are among those, so this waits
until a crash would follow, and puts back the ones it knows. Listeners of other
addons stay off until FreeCAD is restarted. An assembly that is open in another
file keeps its solver panel in every workbench until it is opened again.

The second comes when the Dimension tool starts while a sketch line is selected
that is gone, such as a linked one after undo. FreeCAD keeps it selected.
"""

import sys

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore

from . import core, session, toolbar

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

    def slotChangedObject(self, obj, prop):
        if prop in ("Geometry", "ExternalGeo") and core.is_sketch(obj):
            self.slotUndoDocument(None)

    def slotUndoDocument(self, _):
        # Not now: the sketch on screen still has to follow, and FreeCAD
        # crashes if the selection changes before that.
        if not _timer.isActive():
            _timer.start(0)

    slotRedoDocument = slotUndoDocument


def forget_lost_lines():
    """Clear the selection if it has something that the open sketch no longer has."""
    found = session.edited_sketch()
    if not found:
        return
    sketch = found[2]
    for selected in Gui.Selection.getSelectionEx("*", 0):
        for name in selected.SubElementNames:
            path, _, element = name.rpartition(".")
            shown = core.resolve(selected.Object, path + ".") if path else selected.Object
            if sketch in (shown, selected.Object) and _is_lost(sketch, element.lower()):
                Gui.Selection.clearSelection()
                return


def _is_lost(sketch, element):
    kind = element.rstrip("0123456789")
    number = int(element[len(kind):] or 0)
    if kind == "vertex":
        return sketch.getGeoVertexIndex(number - 1)[0] < -len(sketch.ExternalGeo)
    counts = {"edge": sketch.GeometryCount, "externaledge": len(sketch.ExternalGeo) - 2}
    return number > counts.get(kind, number)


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
_timer = QtCore.QTimer()
_timer.setSingleShot(True)
_timer.timeout.connect(forget_lost_lines)


def install():
    Gui.addDocumentObserver(_observers[0])
    App.addDocumentObserver(_observers[1])
