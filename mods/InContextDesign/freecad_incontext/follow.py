# SPDX-License-Identifier: GPL-3.0-or-later
"""Makes parts follow a size change in another file.

FreeCAD recomputes only the file that was changed. Parts in other files that
link to it are marked as outdated and wait for a refresh. This does that
refresh, for files with links made by this addon only. It also catches up when
a file is opened, and keeps links working when a file is saved elsewhere.
"""

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore

from . import core

_waiting = []
_undone = []
_opened = []
_saving = {}
_busy = False


class _Observer:
    def slotRecomputedDocument(self, doc):
        if _busy or doc.Name in _waiting:
            return
        if not _waiting:
            # Let FreeCAD finish what it is doing first.
            QtCore.QTimer.singleShot(0, _follow)
        _waiting.append(doc.Name)

    def slotUndoDocument(self, doc):
        # Undo puts old shapes back without marking the links as outdated.
        _undone.append(doc.Name)
        self.slotRecomputedDocument(doc)

    slotRedoDocument = slotUndoDocument

    def slotCreatedDocument(self, doc):
        if not _opened:
            QtCore.QTimer.singleShot(0, _catch_up)
        _opened.append(doc.Name)

    def slotBeforeChangeDocument(self, doc, prop):
        if prop == "FileName" and doc.FileName:
            _saving[doc.Name] = core.links_by_file(doc)

    def slotChangedDocument(self, doc, prop):
        if prop == "FileName":
            for ref, asm in _saving.pop(doc.Name, ()):
                core.store_file(ref, asm)


def _catch_up():
    """Follow sizes that changed while a file was closed."""
    docs = [d for name, d in App.listDocuments().items() if name in _opened]
    if any(doc.Restoring for doc in docs):
        QtCore.QTimer.singleShot(100, _catch_up)
        return
    _opened.clear()
    for doc in core.mark_missed(docs):
        _observer.slotRecomputedDocument(doc)


def _follow():
    global _busy
    changed = list(_waiting)
    _waiting.clear()
    undone = set(_undone)
    _undone.clear()
    _busy = True
    try:
        for name in undone & set(App.listDocuments()):
            doc = App.getDocument(name)
            if core.mark_old_shapes(doc):
                doc.recompute()
            core.mark_outdated(doc)
        done = set()  # once each is enough, and cannot go on forever
        while changed:  # a part that follows can have followers itself
            doc = App.listDocuments().get(changed.pop(0))
            for other in core.followers(doc) if doc else ():
                if other.Name not in done:
                    done.add(other.Name)
                    other.recompute()
                    changed.append(other.Name)
    finally:
        _busy = False


_observer = _Observer()


def install():
    App.addDocumentObserver(_observer)
