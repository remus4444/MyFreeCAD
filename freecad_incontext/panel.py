# SPDX-License-Identifier: GPL-3.0-or-later
"""The References panel, and warnings about references that lost their edge."""

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtGui, QtWidgets

from . import commands, core, session

_COLORS = {core.MOVED: "#d08700", core.MISSING: "#d03a2b", core.FAILED: "#d03a2b"}


class Panel(QtWidgets.QDockWidget):
    def __init__(self):
        super().__init__("References", Gui.getMainWindow())
        self.setObjectName("InContextReferences")
        body = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(body)
        layout.setContentsMargins(6, 6, 6, 6)
        self.title = QtWidgets.QLabel()
        self.table = QtWidgets.QTreeWidget()
        self.table.setHeaderLabels(["Source", "State"])
        self.table.setRootIsDecorated(False)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.table.header().setSectionResizeMode(0, QtWidgets.QHeaderView.Stretch)
        self.table.header().setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeToContents)
        self.table.header().setStretchLastSection(False)
        self.table.itemSelectionChanged.connect(self.refresh_buttons)
        self.table.itemDoubleClicked.connect(self.show_source)
        row = QtWidgets.QHBoxLayout()
        self.update_button = self._button("Update", "Recapture the position", self.update_refs, row)
        self.freeze_button = self._button(
            "Freeze", "Stop following size changes for now", self.freeze_refs, row)
        self.break_button = self._button(
            "Break", "Remove the link and keep the geometry", self.break_refs, row)
        layout.addWidget(self.title)
        layout.addWidget(self.table)
        layout.addLayout(row)
        self.setWidget(body)
        self.timer = QtCore.QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(200)
        self.timer.timeout.connect(self.refresh)

    @staticmethod
    def _button(text, tip, action, layout):
        button = QtWidgets.QPushButton(text)
        button.setToolTip(tip)
        button.clicked.connect(action)
        layout.addWidget(button)
        return button

    # --- content

    def body(self):
        if session.current:
            return session.current.body
        found = session.selected_part()
        if found:
            return found[2]
        for obj in Gui.Selection.getSelection():
            body = obj if core.is_body(obj) else core.body_of(obj)
            if body:
                return body
        return None

    def refresh(self):
        if not self.isVisible():
            return
        chosen = {self._key(item) for item in self.table.selectedItems()}
        body = self.body()
        # Without a part to look at, list every part that depends on another.
        bodies = [body] if body else commands.bodies_in_scope()
        self.table.blockSignals(True)
        self.table.clear()
        self.table.setRootIsDecorated(not body)
        self.title.setText(body.Label if body else "All parts" if bodies else "No links to other parts")
        for part in bodies:
            parent = self.table.invisibleRootItem()
            if not body:
                parent = QtWidgets.QTreeWidgetItem(parent, [part.Label, ""])
                parent.setExpanded(True)
            for ref in core.references(part):
                item = self._row(ref)
                parent.addChild(item)
                item.setSelected(self._key(item) in chosen)
        self.table.blockSignals(False)
        self.refresh_buttons()

    @staticmethod
    def _row(ref):
        state = core.state(ref)
        color = _COLORS.get(state)
        lost = core.lost_geometry(ref)
        tip = ref.SourcePath.rstrip(".").replace(".", " / ") + "\nDouble-click to select it"
        if lost:
            state, color = "Edge lost", _COLORS[core.MISSING]
            tip = lost_message(ref, lost)
        source = core.source_of(ref)
        item = QtWidgets.QTreeWidgetItem([core.name_of(source) if source else ref.SourceLabel, state])
        item.setData(0, QtCore.Qt.UserRole, (ref.Document.Name, ref.Name))
        for column in (0, 1):
            item.setToolTip(column, tip)
        if color:
            item.setForeground(1, QtGui.QBrush(QtGui.QColor(color)))
        return item

    @staticmethod
    def _key(item):
        return item.data(0, QtCore.Qt.UserRole)

    def _all_rows(self):
        root = self.table.invisibleRootItem()
        rows = [root.child(i) for i in range(root.childCount())]
        return [r for row in rows for r in [row, *(row.child(i) for i in range(row.childCount()))]]

    def refs(self, only_selected=False):
        items = self.table.selectedItems()
        # A part's own row stands for all of its references.
        items = [r for item in items
                 for r in [item, *(item.child(i) for i in range(item.childCount()))]]
        if not items and not only_selected:
            items = self._all_rows()
        found = []
        for doc, name in dict.fromkeys(filter(None, map(self._key, items))):
            ref = App.listDocuments()[doc].getObject(name) if doc in App.listDocuments() else None
            if ref:
                found.append(ref)
        return found

    def show_source(self, item, _=0):
        """Select the part a reference points at, in the tree and the 3D view."""
        key = self._key(item)
        if not key or session.edited_sketch():
            return
        ref = App.getDocument(key[0]).getObject(key[1])
        asm = core.find_assembly(ref)
        if asm and asm.getSubObject(ref.SourcePath, retType=1):
            Gui.Selection.clearSelection()
            Gui.Selection.addSelection(asm.Document.Name, asm.Name, ref.SourcePath)

    def refresh_buttons(self):
        chosen = self.refs(only_selected=True)
        linked = [r for r in chosen if r.BindMode != "Detached"]
        self.update_button.setText("Update" if chosen else "Update all")
        self.update_button.setEnabled(bool(self.refs()))
        self.freeze_button.setEnabled(bool(linked))
        self.break_button.setEnabled(bool(linked))
        frozen = bool(linked) and all(r.BindMode == "Frozen" for r in linked)
        self.freeze_button.setText("Unfreeze" if frozen else "Freeze")

    # --- buttons

    def _change(self, name, action):
        refs = [r for r in self.refs(only_selected=True) if r.BindMode != "Detached"]
        for doc in dict.fromkeys(r.Document for r in refs):
            with core.transaction(name, doc):
                for ref in refs:
                    if ref.Document == doc:
                        action(ref)
                doc.recompute()
        commands.recompute(*(core.body_of(r) for r in refs))
        self.refresh()

    def update_refs(self):
        try:
            commands.update(self.refs())
        except core.InContextError as error:
            commands.explain(error)
        self.refresh()

    def freeze_refs(self):
        freeze = self.freeze_button.text() == "Freeze"
        self._change(self.freeze_button.text(), lambda ref: core.freeze(ref, freeze))

    def break_refs(self):
        self._change("Break", core.break_link)


def lost_message(ref, lost):
    where = ", ".join(sketch.Label for sketch in lost)
    return (
        f"{ref.SourceLabel} no longer has an edge used in {where}. "
        "The old shape is kept but follows nothing. Convert the new edge and delete the old one."
    )


# --- one shared panel ------------------------------------------------------

_panel = None
_opened_for_session = False


def _get():
    global _panel
    if _panel is None:
        _panel = Panel()
        Gui.getMainWindow().addDockWidget(QtCore.Qt.LeftDockWidgetArea, _panel)
        _panel.hide()
    return _panel


def toggle():
    global _opened_for_session
    panel = _get()
    _opened_for_session = False
    panel.setVisible(not panel.isVisible())
    panel.refresh()


def _session_changed():
    """Open with the context, and close again if it was opened for it."""
    global _opened_for_session
    panel = _get()
    if session.current and not panel.isVisible():
        panel.show()
        _opened_for_session = True
    elif not session.current and _opened_for_session:
        panel.hide()
        _opened_for_session = False
    panel.refresh()


def refresh_soon():
    if _panel and _panel.isVisible():
        _panel.timer.start()


class _DocObserver:
    """Keeps the panel current and reports lost edges once each."""

    known = set()

    def slotRecomputedDocument(self, doc):
        refresh_soon()
        for body in doc.findObjects("PartDesign::Body"):
            for ref in core.references(body):
                lost = core.lost_geometry(ref)
                key = (doc.Name, ref.Name)
                if lost and key not in self.known:
                    self.known.add(key)
                    App.Console.PrintWarning("In-Context: " + lost_message(ref, lost) + "\n")
                elif not lost:
                    self.known.discard(key)

    def slotChangedObject(self, obj, prop):
        if prop in ("Placement", "BindMode", "Support", "Group", "Label"):
            refresh_soon()

    def slotDeletedDocument(self, _):
        refresh_soon()

    def slotUndoDocument(self, _):
        refresh_soon()

    slotRedoDocument = slotUndoDocument


class _SelectionObserver:
    def addSelection(self, *_):
        if not session.current:
            refresh_soon()

    clearSelection = addSelection


_doc_observer = _DocObserver()
_selection_observer = _SelectionObserver()


def install():
    session.listeners.append(_session_changed)
    App.addDocumentObserver(_doc_observer)
    Gui.Selection.addObserver(_selection_observer)
