# SPDX-License-Identifier: GPL-3.0-or-later
"""Replace the false "Over-constrained" message when overlapping joints agree.

FreeCAD's status box can't tell harmless overlap from a real conflict. This checks each
joint after a solve and rewrites the message. If any joint can't be judged, FreeCAD's
own message is left as it is.
"""
import FreeCAD as App
import FreeCADGui as Gui
import UtilsAssembly as U
from PySide import QtCore, QtWidgets

import mate_check
import solve_guard

BOX_CLASS = "AssemblyGui::TaskAssemblyMessages"
_watcher = None


def _names(joints, limit=2):
    names = [j.Label for j in joints[:limit]]
    if len(joints) > limit:
        names.append("%d more" % (len(joints) - limit))
    return ", ".join(names)


def _describe(assembly, stock_link):
    """Return (state, text, link text), or None to keep FreeCAD's message."""
    violated, unknown = mate_check.review(assembly)
    if violated:
        parts = set()
        for joint in violated:
            for ref in (joint.Reference1, joint.Reference2):
                part = U.getMovingPart(ref)
                if not part.isDerivedFrom("App::LocalCoordinateSystem"):
                    parts.add(part)
        rivals = [
            j
            for j in mate_check.active_joints(assembly)
            if j not in violated
            and parts & {U.getMovingPart(j.Reference1), U.getMovingPart(j.Reference2)}
        ]
        text = _names(violated)
        if rivals:
            text += " can't be met together with " + _names(rivals)
        else:
            text += " can't be met"
        return "conflicting_constraints", "Conflict: ", text
    if unknown or solve_guard.origin_moved(assembly):
        return None
    return "fully_constrained", "Solved. Overlapping mates agree: ", stock_link


class _Box(QtCore.QObject):
    """One status box. FreeCAD makes one for each assembly being edited."""

    EVENTS = (QtCore.QEvent.LayoutRequest, QtCore.QEvent.StyleChange, QtCore.QEvent.Show)

    def __init__(self, label, link, holder):
        super().__init__()
        self.label, self.link = label, link
        self.holder = holder  # must stay referenced, or Qt drops the labels
        self.written = None
        self.queued = False
        label.installEventFilter(self)
        holder.installEventFilter(self)

    def eventFilter(self, _widget, event):
        if event.type() in self.EVENTS and not self.queued:
            self.queued = True
            QtCore.QTimer.singleShot(0, self.refresh)
        return False

    def alive(self):
        try:
            self.label.text()
            return True
        except RuntimeError:
            return False

    def refresh(self):
        self.queued = False
        try:
            self._refresh()
        except RuntimeError:
            pass  # the box was closed
        except Exception as err:
            App.Console.PrintWarning("ParallelJointFix: overlap check failed, %s\n" % err)

    def _refresh(self):
        label, link = self.label, self.link
        if not label.isVisible():
            return  # another document's box; it refreshes when it is shown
        if link.property("url") != "#conflicting":
            self.written = None
            return
        if (label.text(), link.text()) == self.written:
            return
        assembly = U.activeAssembly()
        result = _describe(assembly, link.text()) if assembly else None
        if result is None:
            return
        state, text, link_text = result
        self.written = (text, link_text)
        label.setProperty("state", state)
        label.setText(text)
        link.setText(link_text)
        link.setToolTip("Selects the overlapping joints")


class _Watcher:
    """GUI document observer that finds the status boxes as they appear."""

    def __init__(self):
        self.boxes = []

    def slotInEdit(self, _view_provider):
        for delay in (0, 300, 1500):
            QtCore.QTimer.singleShot(delay, self.attach)

    def slotActivateDocument(self, _document):
        QtCore.QTimer.singleShot(0, self.attach)

    def attach(self):
        self.boxes = [box for box in self.boxes if box.alive()]
        for label in Gui.getMainWindow().findChildren(QtWidgets.QLabel, "labelStatus"):
            if any(box.label is label for box in self.boxes):
                continue
            holder = widget = label.parentWidget()
            chain = []
            while widget is not None and widget.metaObject().className() != BOX_CLASS:
                chain.append(widget)
                widget = widget.parentWidget()
            link = holder.findChild(QtWidgets.QLabel, "labelStatusLink") if widget else None
            if link is not None:
                self.boxes.append(_Box(label, link, holder))
        for box in self.boxes:
            box.refresh()


def install():
    global _watcher
    if _watcher is None:
        _watcher = _Watcher()
        Gui.addDocumentObserver(_watcher)
