# SPDX-License-Identifier: GPL-3.0-or-later
"""Entering and leaving a context: active body, fading, restoring."""

import functools

import FreeCAD as App
import FreeCADGui as Gui
from pivy import coin
from PySide import QtCore

from . import core, settings

current = None  # the open Session, if any
listeners = []  # called with no arguments when a session starts or ends


def _notify():
    for listener in list(listeners):
        listener()


def find_part(asm, subname):
    """(path, body) of the part that a selection inside an assembly is on."""
    path = ""
    for name in subname.split("."):
        if not name:
            continue
        path += name + "."
        obj = core.resolve(asm, path)
        if obj is None:
            break
        if core.is_body(obj):
            return path, obj
    return None


def selected_part():
    """(assembly, path, body) from the current selection."""
    for sel in Gui.Selection.getSelectionEx("", 0):
        for sub in sel.SubElementNames or ("",):
            found = find_part(sel.Object, sub)
            if found:
                return (sel.Object, *found)
    return None


def edited_sketch():
    """(assembly, path, sketch) being edited in place, or None.

    The assembly is None if the sketch was opened outside any assembly.
    """
    for name in App.listDocuments():
        doc = Gui.getDocument(name)
        editing = doc.getInEdit() if doc else None
        obj = getattr(editing, "Object", None)
        if not core.is_sketch(obj):
            continue
        parent, sub = doc.InEditInfo[:2]
        parts = sub.split(".")
        if parent == obj or len(parts) < 3:
            return None, "", obj
        return parent, ".".join(parts[:-2]) + ".", obj
    return None


def stop_editing(gui_doc):
    """Close whatever is open for editing, and its task panel.

    resetEdit leaves the panel behind when a sketch is in another file than the
    assembly, and then no other sketch can be opened.
    """
    asm, sub = (gui_doc.InEditInfo or (None, ""))[:2]
    gui_doc.resetEdit()
    if asm and not sub and asm.isDerivedFrom("Assembly::AssemblyObject"):
        # FreeCAD would open it again as soon as the next sketch is closed. It
        # forgets that when something else is opened twice; an origin has no panel.
        for _ in range(2):
            gui_doc.setEdit(asm.Origin)
        gui_doc.resetEdit()
    # Panels belong to a file. Without one, this asks about the active file.
    if Gui.Control.activeDialog(gui_doc):
        Gui.Control.closeDialog(gui_doc)


def fade_node():
    """Makes everything after it see-through and leaves colours alone."""
    node = coin.SoMaterial()
    node.transparency.setValue(settings.fade())
    for field in (node.ambientColor, node.diffuseColor, node.specularColor,
                  node.emissiveColor, node.shininess):
        field.setIgnored(True)
    node.setOverride(True)
    return node


class Session:
    """One part being edited in one assembly.

    Fading is done with extra scene nodes, not document properties, so it can
    never be saved into a file or mark one as changed.
    """

    def __init__(self, asm, path, body):
        self.asm, self.path, self.body = asm, path, body
        self.asm_doc, self.body_doc = asm.Document.Name, body.Document.Name
        self.view = Gui.getDocument(asm.Document.Name).activeView()
        names = path.split(".")[:-1]
        links = [asm.getSubObject(".".join(names[:i + 1]) + ".", retType=1)
                 for i in range(len(names))]
        self.needs = [asm, body, *links]  # there is no context without these
        self.faded = []
        self.shown = []
        self.previous_body = None
        self.previous_workbench = None
        self.assembly_was_open = False

    def assembly_is_open(self):
        editing = Gui.getDocument(self.asm_doc).getInEdit()
        return editing is not None and core.exists(self.asm) and editing == self.asm.ViewObject

    def enter(self, in_sketch):
        gui_doc = Gui.getDocument(self.asm_doc)
        self.assembly_was_open = self.assembly_is_open()
        if not in_sketch and gui_doc.getInEdit():
            stop_editing(gui_doc)
        self.previous_body = self.view.getActiveObject("pdbody", False)
        self.view.setActiveObject("pdbody", self.asm, self.path)
        self._show_part()
        self._fade_others()
        if not in_sketch:
            active = Gui.activeWorkbench().name()
            if active != "PartDesignWorkbench":
                self.previous_workbench = active
                Gui.activateWorkbench("PartDesignWorkbench")

    def _show_part(self):
        path = ""
        for name in self.path.split(".")[:-1]:
            path += name + "."
            obj = self.asm.getSubObject(path, retType=1)
            if obj and not obj.ViewObject.Visibility:
                self.shown.append((obj, obj.Document.isTouched()))
                obj.ViewObject.Visibility = True

    def _fade_others(self):
        container, path = self.asm, ""
        for name in self.path.split(".")[:-1]:
            path += name + "."
            keep = self.asm.getSubObject(path, retType=1)
            for obj in getattr(container, "Group", []):
                if obj != keep:
                    self._fade(obj)
            container = core.resolve(self.asm, path)
        for obj in self.asm.Document.RootObjects:
            if obj not in (self.asm, self.body) and obj.ViewObject and obj.ViewObject.Visibility:
                self._fade(obj)

    def _fade(self, obj):
        root = getattr(obj.ViewObject, "RootNode", None)
        if root is None or obj.isDerivedFrom("App::Origin"):
            return
        node = fade_node()
        root.insertChild(node, 0)
        self.faded.append((root, node))

    def refade(self):
        for _, node in self.faded:
            node.transparency.setValue(settings.fade())

    def leave(self):
        """Put everything back. Survives documents that are already gone."""
        for root, node in self.faded:
            root.removeChild(node)
        self.faded = []
        open_docs = App.listDocuments()
        if self.asm_doc not in open_docs:
            return
        gui_doc = Gui.getDocument(self.asm_doc)
        # The panel stays behind if the part or its file was deleted.
        if not self.assembly_is_open() and (
                gui_doc.getInEdit() or Gui.Control.activeDialog(gui_doc)):
            stop_editing(gui_doc)
        for obj, _ in self.shown:
            try:
                obj.ViewObject.Visibility = False
            except ReferenceError:
                pass
        self._restore_body()
        if self.previous_workbench:
            Gui.activateWorkbench(self.previous_workbench)
        if self.assembly_was_open and core.exists(self.asm) and not gui_doc.getInEdit():
            gui_doc.setEdit(self.asm)

    def _restore_body(self):
        try:
            if self.previous_body and self.previous_body[0]:
                body, parent, sub = self.previous_body
                self.view.setActiveObject("pdbody", parent or body, sub or "")
            else:
                self.view.setActiveObject("pdbody", None)
        except (ReferenceError, RuntimeError):
            pass  # the view or the old body was closed meanwhile

    def alive(self):
        docs = App.listDocuments()
        return self.asm_doc in docs and self.body_doc in docs


def enter(asm, path, body, in_sketch=False):
    global current
    if current:
        leave()
    session = Session(asm, path, body)
    try:
        session.enter(in_sketch)
    except BaseException:
        session.leave()
        raise
    current = session
    _notify()
    return session


def leave():
    global current
    session, current = current, None
    if session:
        try:
            session.leave()
        finally:
            _notify()


def show_dependents(sketch):
    """Bring back other parts that Sketcher hid because they need this sketch.

    They should be faded and pickable, not gone. Sketcher notes what it hid and
    still restores that when the sketch closes.
    """
    own = current.body if current else sketch  # a layout sketch is in no part
    hidden = getattr(getattr(sketch.ViewObject, "TempoVis", None), "data", None) or {}
    for key, detail in hidden.items():
        if key[0] != "SDVProperty" or getattr(detail, "data", None) is not True:
            continue
        name, _, prop = key[2].partition(".")
        doc = App.listDocuments().get(key[1])
        obj = doc.getObject(name) if doc else None
        if prop == "Visibility" and obj and obj != sketch and core.body_of(obj) != own:
            obj.ViewObject.Visibility = True


class _Eyes(QtCore.QObject):
    """Lets a sketch find its own geometry when its part is in another file.

    To see what is under the mouse, FreeCAD 26.3 takes the placement, the
    camera and the window size from the sketch's own file. Those are wrong
    while it is edited through an assembly, so they are copied over from there.
    """

    def __init__(self, asm, sketch):
        super().__init__()
        self.own = Gui.getDocument(sketch.Document.Name)
        self.edited = Gui.getDocument(asm.Document.Name)
        self.view = self.edited.activeView()
        self.surface = self.view.graphicsView().viewport()
        self.own.EditingTransform = self.edited.EditingTransform
        # Only there if the part is open in a tab of its own.
        self.tabs = [
            (view, view.getCamera(), coin.SbViewportRegion(self._scene(view).getViewportRegion()))
            for view in self.own.mdiViewsOfType("Gui::View3DInventor")
        ]
        self.copied = None
        if self.tabs:
            self.surface.installEventFilter(self)
            self._copy()

    @staticmethod
    def _scene(view):
        return view.getViewer().getSoRenderManager()

    def eventFilter(self, _, event):
        if event.type() in (QtCore.QEvent.MouseMove, QtCore.QEvent.MouseButtonPress):
            self._copy()
        return False

    def _copy(self):
        state = self.view.getCamera(), self.view.getSize()
        if state == self.copied:
            return
        self.copied = state
        for tab, _, _ in self.tabs:
            self._scene(tab).setViewportRegion(self._scene(self.view).getViewportRegion())
            tab.setCamera(state[0])
        # Has the sketch draw its axes again, now in the right length.
        self.view.getCameraNode().touch()

    def close(self):
        try:
            if self.tabs:
                self.surface.removeEventFilter(self)
            self.own.EditingTransform = App.Matrix()
            for tab, camera, region in self.tabs:
                self._scene(tab).setViewportRegion(region)
                tab.setCamera(camera)
        except (ReferenceError, RuntimeError):
            pass  # closed meanwhile


_eyes = None


def _close_eyes():
    global _eyes
    eyes, _eyes = _eyes, None
    if eyes:
        eyes.close()


def _open_eyes():
    global _eyes
    _close_eyes()
    asm, _, sketch = edited_sketch() or (None, "", None)
    if asm and asm.Document != sketch.Document:
        _eyes = _Eyes(asm, sketch)


def _assembly_opened(session, by_freecad):
    """The assembly was opened for editing while a part is edited in it."""
    if session != current or not session.assembly_is_open():
        return
    session.assembly_was_open = True
    if by_freecad:
        # It does that after a sketch if the assembly was open before. Parts
        # could then be dragged by accident. leave() opens it again.
        stop_editing(Gui.getDocument(session.asm_doc))
    else:
        leave()


class _GuiObserver:
    just_closed = False

    def slotResetEdit(self, _):
        _close_eyes()
        self.just_closed = True
        QtCore.QTimer.singleShot(0, self.closed)

    def closed(self):
        self.just_closed = False

    def slotInEdit(self, view_provider):
        if current and current.assembly_is_open():
            QtCore.QTimer.singleShot(
                0, functools.partial(_assembly_opened, current, self.just_closed))
        obj = getattr(view_provider, "Object", None)
        if core.is_sketch(obj):
            _open_eyes()
        if current and core.is_sketch(obj) and core.body_of(obj) == current.body:
            show_dependents(obj)

    def slotDeletedDocument(self, doc):
        name = doc.Document.Name
        if current and name in (current.asm_doc, current.body_doc):
            closing_assembly = name == current.asm_doc
            if closing_assembly:
                current.asm_doc = ""  # already on its way out
            leave()


_observer = _GuiObserver()


class _DocObserver:
    def slotDeletedObject(self, obj):
        if current and obj in current.needs:
            # Not in the middle of deleting.
            QtCore.QTimer.singleShot(0, lambda this=current: leave() if this == current else None)


_doc_observer = _DocObserver()


def _finish_feature():
    """Close a feature whose panel is already closed.

    OK in a feature's panel ends the edit in the part's file. The edit was
    opened in the assembly's file, and stays open there with the part hidden.
    """
    global _idle
    gui_doc = Gui.getDocument(current.asm_doc) if current and current.asm_doc else None
    stuck = (
        gui_doc and current.body_doc != current.asm_doc
        and gui_doc.getInEdit() and not Gui.Control.activeDialog(gui_doc))
    # Seen twice in a row, so that a panel about to open is left alone.
    if stuck and _idle:
        gui_doc.resetEdit()
    _idle = stuck and not _idle


_idle = False
_timer = None


def install():
    global _timer
    Gui.addDocumentObserver(_observer)
    App.addDocumentObserver(_doc_observer)
    _timer = QtCore.QTimer(Gui.getMainWindow())
    _timer.timeout.connect(_finish_feature)
    _timer.start(200)
